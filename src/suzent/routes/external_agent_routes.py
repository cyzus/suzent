"""Routes behind `suzent mcp serve`: what other agents on this computer may use.

Each capability has its own switch in Settings > External Agents, and every
route here refuses until its switch is on. They only exist so the MCP server
has one narrow, gated surface; the app's own UI keeps using the full API.
"""

import re
import traceback
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from suzent.config import CONFIG
from suzent.logger import get_logger

logger = get_logger(__name__)

# Capability name -> CONFIG attribute that switches it on.
CAPABILITIES: dict[str, str] = {
    "memory_read": "external_agent_memory_read",
    "memory_write": "external_agent_memory_write",
    "chats_read": "external_agent_chats_read",
    "notify": "external_agent_notify",
}

PROFILE_BLOCKS = ("user", "facts")


class RememberRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fact: str = Field(min_length=1, max_length=1000)
    kind: Literal["user", "experience", "world"] = "user"
    category: Literal["personal", "preference", "goal", "context", "technical"] = (
        "context"
    )
    horizon: Literal["durable", "dated"] = "durable"
    evidence: str = Field(default="", max_length=300)
    agent: str = Field(default="", max_length=80)


class NotifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=2000)
    title: str = Field(default="", max_length=120)
    agent: str = Field(default="", max_length=80)


def agent_slug(name: str) -> str:
    """A tag-safe name for the calling agent, `agent` when unknown."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40].strip("-")
    return slug or "agent"


def access() -> dict[str, bool]:
    return {name: bool(getattr(CONFIG, attr)) for name, attr in CAPABILITIES.items()}


def _refused(capability: str) -> JSONResponse | None:
    if access()[capability]:
        return None
    return JSONResponse(
        {
            "error": (
                "Suzent has not allowed this for other agents. The user can turn it "
                "on in Suzent under Settings > External Agents > Other agents (MCP)."
            ),
            "reasonCode": "capability_disabled",
            "capability": capability,
        },
        status_code=403,
    )


async def _memory_manager():
    from suzent.memory.lifecycle import get_memory_manager, init_memory_system

    manager = get_memory_manager()
    if manager is None:
        await init_memory_system()
        manager = get_memory_manager()
    return manager


async def get_access(request: Request) -> JSONResponse:
    """GET /external-agents/access — which capabilities are switched on."""
    return JSONResponse(access())


async def save_access(request: Request) -> JSONResponse:
    """POST /external-agents/access — switch capabilities on or off."""
    from suzent.routes.config_routes import (
        _load_local_config_file,
        _save_local_config_file,
    )

    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"error": "Invalid JSON body"}, status_code=400)
    if not isinstance(payload, dict) or not payload:
        return JSONResponse({"error": "Expected an object"}, status_code=400)
    unknown = set(payload) - set(CAPABILITIES)
    if unknown or not all(isinstance(v, bool) for v in payload.values()):
        return JSONResponse(
            {"error": f"Expected booleans for: {', '.join(CAPABILITIES)}"},
            status_code=400,
        )

    cfg = _load_local_config_file()
    for name, value in payload.items():
        cfg[CAPABILITIES[name]] = value
        setattr(CONFIG, CAPABILITIES[name], value)
    _save_local_config_file(cfg)
    logger.info(f"External agent access changed: {payload}")
    return JSONResponse(access())


async def search_memory(request: Request) -> JSONResponse:
    """GET /external-agents/memory/search?query=&limit=&kind="""
    if refused := _refused("memory_read"):
        return refused
    query = request.query_params.get("query", "").strip()
    if not query:
        return JSONResponse({"error": "query is required"}, status_code=400)
    try:
        limit = min(max(int(request.query_params.get("limit", "10")), 1), 20)
    except ValueError:
        return JSONResponse({"error": "limit must be a number"}, status_code=400)
    kind = request.query_params.get("kind") or None
    if kind not in (None, "user", "experience", "world"):
        return JSONResponse({"error": "Unknown kind"}, status_code=400)
    manager = await _memory_manager()
    if not manager:
        return JSONResponse({"error": "Memory is not ready"}, status_code=503)
    memories = await manager.search_memories(
        query=query,
        limit=limit,
        chat_id=None,
        user_id=CONFIG.user_id,
        kinds=[kind] if kind else None,
    )
    return JSONResponse(
        {
            "memories": [
                {
                    "content": m.get("content"),
                    "created_at": str(m.get("created_at") or "")[:10],
                    "metadata": m.get("metadata")
                    if isinstance(m.get("metadata"), dict)
                    else {},
                }
                for m in memories
            ]
        }
    )


async def memory_profile(request: Request) -> JSONResponse:
    """GET /external-agents/memory/profile — the user and MEMORY.md blocks."""
    if refused := _refused("memory_read"):
        return refused
    manager = await _memory_manager()
    if not manager:
        return JSONResponse({"error": "Memory is not ready"}, status_code=503)
    blocks = await manager.get_core_memory(user_id=CONFIG.user_id)
    return JSONResponse({"blocks": {k: blocks.get(k, "") for k in PROFILE_BLOCKS}})


async def remember(request: Request) -> JSONResponse:
    """POST /external-agents/memory/remember — add one fact, tagged with the agent.

    The fact goes to today's log and the dream files it like any other
    candidate; nothing here can retract or edit an existing memory.
    """
    if refused := _refused("memory_write"):
        return refused
    try:
        body = RememberRequest.model_validate(await request.json())
    except (ValidationError, ValueError) as e:
        return JSONResponse({"error": f"Invalid request: {e}"}, status_code=400)
    fact = " ".join(body.fact.split())
    if not fact:
        return JSONResponse({"error": "fact is empty"}, status_code=400)
    manager = await _memory_manager()
    if not manager:
        return JSONResponse({"error": "Memory is not ready"}, status_code=503)
    try:
        result = await manager.apply_memory_update(
            user_id=CONFIG.user_id,
            chat_id="",
            fact=fact,
            kind=body.kind,
            category=body.category,
            horizon=body.horizon,
            evidence=" ".join(body.evidence.split()),
            via=agent_slug(body.agent),
        )
    except Exception:
        logger.error(f"External memory write failed: {traceback.format_exc()}")
        return JSONResponse({"error": "Could not write the memory"}, status_code=500)
    return JSONResponse({"written": result["written"]})


async def search_chats(request: Request) -> JSONResponse:
    """GET /external-agents/chats/search?query=&limit= — past chats as text."""
    if refused := _refused("chats_read"):
        return refused
    from suzent.database import get_database
    from suzent.tools.recall.session_search_tool import (
        DEFAULT_ROLES,
        SessionSearchTool,
    )

    query = request.query_params.get("query", "").strip()
    if not query:
        return JSONResponse({"error": "query is required"}, status_code=400)
    try:
        limit = min(max(int(request.query_params.get("limit", "3")), 1), 10)
    except ValueError:
        return JSONResponse({"error": "limit must be a number"}, status_code=400)
    result = SessionSearchTool()._discover(
        get_database(), query, limit, DEFAULT_ROLES, None
    )
    return JSONResponse({"text": result.message})


async def read_chat(request: Request) -> JSONResponse:
    """GET /external-agents/chats/{chat_id}?offset= — one past chat as text."""
    if refused := _refused("chats_read"):
        return refused
    from suzent.database import get_database
    from suzent.tools.recall.session_search_tool import (
        DEFAULT_ROLES,
        SessionSearchTool,
    )

    raw_offset = request.query_params.get("offset")
    try:
        offset = int(raw_offset) if raw_offset else None
    except ValueError:
        return JSONResponse({"error": "offset must be a number"}, status_code=400)
    result = SessionSearchTool()._read(
        get_database(), request.path_params["chat_id"], DEFAULT_ROLES, offset=offset
    )
    if not result.success:
        return JSONResponse({"error": result.message}, status_code=404)
    return JSONResponse({"text": result.message})


async def notify(request: Request) -> JSONResponse:
    """POST /external-agents/notify — tell the user something through Suzent.

    It shows as a Suzent notification and stays in the Mailbox, marked with the
    agent that sent it. No agent is woken.
    """
    if refused := _refused("notify"):
        return refused
    from suzent.core.mailbox import InboundEnvelope, notify_user

    try:
        body = NotifyRequest.model_validate(await request.json())
    except (ValidationError, ValueError) as e:
        return JSONResponse({"error": f"Invalid request: {e}"}, status_code=400)
    agent = agent_slug(body.agent)
    message = body.message.strip()
    # The notification reads "<agent> · <title>" over the message's first line.
    envelope = InboundEnvelope(
        source_kind="external_agent",
        source_name=agent,
        event_type=body.title.strip() or "message",
        signature=f"external_agent:{agent}",
        summary=message.splitlines()[0][:240],
        payload=message,
    )
    try:
        item = notify_user(
            envelope, reason=f"Sent by {agent} through Suzent's MCP server."
        )
    except Exception:
        logger.error(f"External agent notification failed: {traceback.format_exc()}")
        return JSONResponse(
            {"error": "Could not send the notification"}, status_code=500
        )
    return JSONResponse({"sent": True, "mailbox_item_id": item.id})


def external_agent_routes() -> list[Route]:
    return [
        Route("/external-agents/access", get_access, methods=["GET"]),
        Route("/external-agents/access", save_access, methods=["POST"]),
        Route("/external-agents/memory/search", search_memory, methods=["GET"]),
        Route("/external-agents/memory/profile", memory_profile, methods=["GET"]),
        Route("/external-agents/memory/remember", remember, methods=["POST"]),
        Route("/external-agents/chats/search", search_chats, methods=["GET"]),
        Route("/external-agents/chats/{chat_id}", read_chat, methods=["GET"]),
        Route("/external-agents/notify", notify, methods=["POST"]),
    ]
