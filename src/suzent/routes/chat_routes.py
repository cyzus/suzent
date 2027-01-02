"""
Chat-related API routes.

This module handles all chat endpoints including:
- Creating, reading, updating, and deleting chats
- Streaming chat responses
- Stopping active streams
"""

import asyncio
from collections.abc import AsyncGenerator
import hashlib
import json
import traceback
import uuid
from typing import Annotated, Any, Callable, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StrictStr,
    ValidationError,
)
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse

from suzent.config import CONFIG
from suzent.core.message_origin import MessageOrigin, message_origin
from suzent.core.focal_agent import (
    FOCAL_CHAT_ID,
    cancel_focal_wakeup,
    focal_status,
    focal_tools,
    focal_wakeups,
    get_or_create_focal_chat,
)
from suzent.core.prompt_row import display_name, prewrite_prompt
from suzent.database import get_database
from suzent.logger import get_logger
from suzent.streaming import stop_stream
from suzent.core.stream_registry import (
    attach_client_token,
    bind_producer_replay,
    defer_stop_to_pending_run,
    remember_stop_for_unregistered_run,
    get_background_queue,
    is_background_streaming,
    register_background_stream,
)

logger = get_logger(__name__)
_chat_send_tasks: set[asyncio.Task[None]] = set()
_worktree_cleanup_tasks: set[asyncio.Task[Any]] = set()
# Chats currently awaiting prompt persistence before registering a background
# stream. Maps chat_id -> (token, client_message_id) so concurrent /chat/send
# requests cannot both pass is_background_streaming() and overwrite each other.
_in_flight_chat_sends: dict[str, tuple[int, str | None]] = {}
# Shared per-chat pre-registration stream ownership token across /chat/send and
# /chat/steer-send. A newer steer bumps the token so an earlier send or steer
# finishing off-loop prewrite later cannot overwrite the newer owner's stream.
_in_flight_stream_tokens: dict[str, int] = {}
_stream_token_seq: int = 0


def _next_stream_token() -> int:
    global _stream_token_seq
    _stream_token_seq += 1
    return _stream_token_seq


def _schedule_worktree_cleanup(coro: Any) -> None:
    task = asyncio.create_task(coro)
    _worktree_cleanup_tasks.add(task)
    task.add_done_callback(_worktree_cleanup_tasks.discard)


def _resolve_chat_runtime(chat_id: str | None, config: dict) -> str:
    """Determine whether a chat uses the native processor or an ACP agent.

    Checks the request config first, then falls back to the persisted chat
    config.  Consolidates the detection that ``chat()``, ``chat_send()``,
    and the steer routes all need.
    """
    explicit = config.get("runtime")
    if explicit:
        return str(explicit).lower()
    # Config only: a full chat load here folded the whole log on every send.
    persisted = get_database().get_chat_config(chat_id) if chat_id else None
    return str((persisted or {}).get("runtime") or "native").lower()


class ForkChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = None
    message_index: Annotated[StrictInt, Field(ge=1)] | None = None
    target_runtime: str | None = None
    target_model: str | None = None
    target_acp_agent_id: str | None = None
    target_acp_agent_name: str | None = None


class PullRequestStatusLookupItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    owner: str = Field(min_length=1, max_length=100)
    repo: str = Field(min_length=1, max_length=100)
    number: Annotated[StrictInt, Field(ge=1)]


class PullRequestStatusBatchRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    pull_requests: list[PullRequestStatusLookupItem] = Field(
        default_factory=list, max_length=20
    )
    refresh: bool = False


async def get_chat_git_status_route(request: Request) -> JSONResponse:
    """GET /api/chats/{chat_id}/git-status."""
    from suzent.core.git_status import get_chat_git_status

    chat_id = request.path_params["chat_id"]
    refresh = request.query_params.get("refresh", "false").lower() in {"1", "true"}
    payload = await asyncio.to_thread(
        get_chat_git_status, chat_id, force_pr_refresh=refresh
    )
    return JSONResponse(payload)


async def get_pull_request_statuses_route(request: Request) -> JSONResponse:
    """POST /api/git/pull-requests/status."""
    from pydantic import ValidationError

    from suzent.core.git_pr_status import resolve_pr_statuses_async

    try:
        raw_body = await request.json()
    except Exception:
        return JSONResponse({"error": "Invalid JSON body"}, status_code=400)

    try:
        parsed = PullRequestStatusBatchRequest.model_validate(raw_body)
    except ValidationError:
        return JSONResponse(
            {"error": "Invalid pull_requests lookup payload"}, status_code=400
        )

    refs = [(item.owner, item.repo, item.number) for item in parsed.pull_requests]
    payload = await resolve_pr_statuses_async(refs, force_refresh=parsed.refresh)
    return JSONResponse(payload)


def _recoverable_response(
    chat_id: str,
    make_generator: Callable[[Any], AsyncGenerator[str, None]],
    client_token: str | None = None,
) -> StreamingResponse:
    # The turn is built after the queue exists, and from it: a producer that
    # has to find its own replay by chat_id can find someone else's.
    queue = register_background_stream(chat_id)
    attach_client_token(chat_id, queue.replay, client_token)
    generator = make_generator(queue.replay)

    async def produce() -> None:
        # Say which run this task is producing, so its turn binds its
        # cancellation control to this replay rather than to whatever replay
        # the chat holds by the time the turn gets going.
        bind_producer_replay(queue.replay)
        try:
            async for chunk in generator:
                await queue.put(chunk)
        except Exception as exc:
            logger.error("Background stream failed: {}", traceback.format_exc())
            await queue.put(
                f"data: {json.dumps({'type': 'RUN_ERROR', 'message': str(exc)})}\n\n"
            )
        finally:
            await queue.put(None)

    task = asyncio.create_task(produce())
    _chat_send_tasks.add(task)
    task.add_done_callback(_chat_send_tasks.discard)
    return StreamingResponse(
        queue.replay.subscribe(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _origin_metadata(origin: Any) -> dict[str, str] | None:
    """The display metadata for a prompt another program sent on someone's behalf.

    Only the ACP server sends one today, naming the client the prompt came from.
    """
    if not isinstance(origin, dict) or origin.get("kind") != "acp":
        return None
    client = display_name(origin.get("client"), "ACP client")
    metadata = {"source": "acp", "sender": client, "channel": "ACP"}
    # A client relaying someone else's words (a shared room, a team chat) names
    # them, so the transcript says who asked rather than which program carried it.
    author = display_name(origin.get("author"), "")
    if author:
        via = display_name(origin.get("via"), "")
        metadata["sender"] = author
        metadata["channel"] = f"{client} · {via}" if via else client
    return metadata


def _prompt_context(value: Any) -> list[str]:
    """Background an ACP client marked for the model alone, kept off the row."""
    if not isinstance(value, list):
        return []
    return [part for part in value if isinstance(part, str) and part.strip()]


def _is_text(value: Any) -> bool:
    """Whether a request sent text where this process will use text.

    A JSON client can put a list or a dict where a string belongs, and both
    names below become parts of registry keys -- an unhashable key raises, and
    the route reports that as a 500, on /chat/send after the user's row has
    already been written.
    """
    return value is None or isinstance(value, str)


def _names_a_run(value: Any) -> bool:
    """Whether a request's idea of a run's name is one this process can use.

    The empty string is not: it is a name the client sent, but every reader
    tests it for truth, so it would pass for having sent none -- and a stop with
    no name cancels whatever turn the chat is running, which is the protection
    naming a run exists to give.

    Both names -- the chat and the token the client minted for its turn --
    become parts of registry keys, and a JSON client can put a list or a dict
    where a string belongs. That reaches the registry as an unhashable key and
    raises, which the route would report as a 500 after it had already written
    the user's row. A malformed request is not a server fault: say so at the
    boundary, before anything has been stored.
    """
    return value is None or (isinstance(value, str) and value != "")


async def chat(request: Request) -> StreamingResponse:
    """
    Handle chat requests, stream agent responses, and manage the SSE stream.

    Accepts POST with JSON body or multipart form-data containing:
    - message: The user's message
    - reset: Optional boolean to reset agent memory
    - config: Optional agent configuration
    - chat_id: Optional chat identifier
    - stream: Optional boolean (default True, JSON only)
    - files: Optional image files (multipart only)
    """
    try:
        content_type = request.headers.get("content-type", "")

        if "multipart/form-data" in content_type:
            form = await request.form()
            message = form.get("message", "").strip()
            # reset = form.get("reset", "false").lower() == "true"
            config_str = form.get("config", "{}")
            chat_id = form.get("chat_id")
            stream = True  # Multipart always streams

            try:
                config = json.loads(config_str)
            except json.JSONDecodeError:
                config = {}

            resume_approvals_str = form.get("resume_approvals", "[]")
            try:
                resume_approvals = json.loads(resume_approvals_str)
            except json.JSONDecodeError:
                resume_approvals = []

            files_list = form.getlist("files")
            file_mentions_str = form.get("file_mentions", "[]")
            try:
                file_mentions = json.loads(file_mentions_str)
            except json.JSONDecodeError:
                file_mentions = []
            is_heartbeat = False
            recovery_protocol = form.get("protocol") == "1"
            client_run_token = form.get("client_run_token")
            origin = None
            prompt_context: list[str] = []
        else:
            data = await request.json()
            message = data.get("message", "").strip()
            # reset = data.get("reset", False)
            config = data.get("config", {})
            chat_id = data.get("chat_id")
            stream = data.get("stream", True)
            files_list = data.get("files", [])
            file_mentions = data.get("file_mentions", [])
            resume_approvals = data.get("resume_approvals", [])
            is_heartbeat = data.get("is_heartbeat", False)
            recovery_protocol = data.get("protocol") == 1
            client_run_token = data.get("client_run_token")
            origin = _origin_metadata(data.get("origin"))
            prompt_context = (
                _prompt_context(data.get("prompt_context")) if origin else []
            )

        if not message and not files_list and not resume_approvals and not is_heartbeat:
            return StreamingResponse(
                iter(
                    ['data: {"type": "error", "data": "Empty message received."}\n\n']
                ),
                media_type="text/event-stream",
                status_code=400,
            )

        if not _is_text(chat_id) or not _names_a_run(client_run_token):
            return JSONResponse(
                {"error": "chat_id and client_run_token must be strings"},
                status_code=400,
            )

        logger.info(
            f"Chat request received - chat_id: {chat_id}, "
            f"message_len: {len(message)}, files: {len(files_list)}"
        )

        from suzent.core.chat_processor import ChatProcessor
        from suzent.agent_manager import build_agent_config

        processor = ChatProcessor()
        config_override = build_agent_config(
            config, require_social_tool=False, from_client=True
        )
        effective_runtime = await asyncio.to_thread(
            _resolve_chat_runtime, chat_id, config
        )
        if origin is not None:
            config_override["permission_mode"] = (
                "full_access"
                if config.get("permission_mode") == "full_access"
                else "auto"
            )
            config_override["interaction_profile"] = "headless"

        # When the frontend initiates a heartbeat SSE stream, claim the pending slot and
        # update heartbeat_last_run_at so the backend deferred fallback doesn't double-run.
        if is_heartbeat and chat_id:
            try:
                from suzent.core.heartbeat import get_active_heartbeat
                from suzent.database import ChatModel
                from datetime import datetime, timezone
                from sqlmodel import Session
                from sqlalchemy.orm.attributes import flag_modified

                runner = get_active_heartbeat()
                if runner:
                    runner._pending_heartbeats.pop(chat_id, None)

                    # Apply heartbeat tool-approval policy from global config.
                    from suzent.routes.heartbeat_routes import _load_heartbeat_config

                    allowed = _load_heartbeat_config().get("allowed_tools") or []
                    if allowed:
                        hb_policy = {t: "always_allow" for t in allowed}
                        existing = config_override.get("tool_approval_policy") or {}
                        config_override["tool_approval_policy"] = {
                            **existing,
                            **hb_policy,
                        }
                    config_override["permission_mode"] = "auto"
                    config_override["interaction_profile"] = "headless"

                    # Update heartbeat_last_run_at so the deferred fallback doesn't double-run.
                    db = get_database()
                    with Session(db.engine) as _s:
                        _chat = _s.get(ChatModel, chat_id)
                        if _chat and _chat.config:
                            _chat.config["heartbeat_last_run_at"] = datetime.now(
                                timezone.utc
                            ).isoformat()
                            _chat.config.pop("heartbeat_last_result", None)
                            flag_modified(_chat, "config")
                            db.commit_chat_changes(_s, [chat_id])

                # Build prompt from file — frontend no longer needs to know the template.
                if runner:
                    message = runner.build_heartbeat_reminder(
                        chat_id, runner.read_instructions(chat_id)
                    )
            except Exception as _hb_err:
                logger.warning(f"Heartbeat pre-processing failed: {_hb_err}")

        # A prompt another program sent (the ACP server's) has no client of
        # ours to show it, so it is written to the transcript before the turn
        # starts, as /chat/send does for the desktop's own messages.
        prewritten: bool | None = False
        if (
            origin
            and stream
            and recovery_protocol
            and chat_id
            and not resume_approvals
            and not message.startswith("/")
        ):
            row_metadata = dict(origin)
            if prompt_context:
                # Kept with the row so the person can open what the model was
                # shown alongside it, without it standing in for their words.
                row_metadata["context"] = "\n\n".join(prompt_context)
            message, prewritten = prewrite_prompt(
                chat_id, message, files_list, metadata=row_metadata
            )

        def _make_generator(replay: Any | None = None) -> AsyncGenerator[str, None]:
            if effective_runtime == "acp":
                from suzent.acp.runtime import stream_acp_turn

                return stream_acp_turn(
                    chat_id,
                    message,
                    {**config, **config_override},
                    files=files_list or None,
                    file_mentions=file_mentions or None,
                    replay=replay,
                    prewritten=prewritten,
                    # The agent's prompt, not the row: the background stays off
                    # the transcript the way it does on the native runtime.
                    system_preamble="\n\n".join(prompt_context) or None,
                )
            return processor.process_turn(
                chat_id=chat_id,
                user_id=CONFIG.user_id,
                message_content=message,
                files=files_list,
                file_mentions=file_mentions,
                config_override=config_override,
                resume_approvals=resume_approvals,
                is_heartbeat=is_heartbeat,
                prompt_context=prompt_context or None,
                # The terminal and editors send here; the phone app does not.
                message_origin=None if is_heartbeat else MessageOrigin(),
            )

        if stream:
            if recovery_protocol and chat_id:
                if is_background_streaming(chat_id):
                    return JSONResponse(
                        {"error": "Chat is already streaming"}, status_code=409
                    )
                return _recoverable_response(chat_id, _make_generator, client_run_token)
            return StreamingResponse(
                _make_generator(),
                media_type="text/event-stream",
                headers={
                    "Content-Type": "text/event-stream",
                    "Cache-Control": "no-cache",
                    "Connection": "keep-alive",
                    "X-Accel-Buffering": "no",
                },
            )

        # Non-streaming: consume generator and return JSON
        full_response = ""
        async for chunk in _make_generator():
            try:
                if chunk.startswith("data: "):
                    json_str = chunk[6:].strip()
                    if json_str == "[DONE]":
                        continue
                    event_data = json.loads(json_str)

                    msg_type = event_data.get("type")
                    if msg_type == "TEXT_MESSAGE_CONTENT":
                        full_response += event_data.get("delta", "")
                    elif msg_type == "RUN_ERROR":
                        error_msg = event_data.get("message", "Unknown error")
                        return JSONResponse({"error": error_msg}, status_code=500)
            except Exception:
                pass

        return JSONResponse({"response": full_response})

    except Exception as e:
        logger.error(f"Error handling chat request: {e}")
        return JSONResponse(status_code=500, content={"error": str(e)})


async def chat_send(request: Request) -> JSONResponse:
    """
    POST /chat/send — Start a user chat turn as a background stream.

    Returns 202 immediately. The response streams through /chat/live
    and is observable via /events/stream, enabling the frontend to
    watch other chats while this one processes.

    Also accepts ``resume_approvals`` to resume a paused tool-approval stream
    without a direct SSE connection (reconnectable after page refresh).
    """
    try:
        data = await request.json()
    except Exception:
        return JSONResponse({"error": "Invalid JSON"}, status_code=400)

    chat_id = data.get("chat_id")
    message = data.get("message", "").strip()
    config = data.get("config", {})
    files_list = data.get("files", [])
    file_mentions = data.get("file_mentions", [])
    resume_approvals = data.get("resume_approvals", [])
    client_message_id = data.get("client_message_id")

    if not chat_id:
        return JSONResponse({"error": "chat_id is required"}, status_code=400)
    if not _names_a_run(chat_id) or not _names_a_run(data.get("client_run_token")):
        return JSONResponse(
            {"error": "chat_id and client_run_token must be strings"}, status_code=400
        )
    if client_message_id is not None and not _names_a_run(client_message_id):
        return JSONResponse(
            {"error": "client_message_id must be a string"}, status_code=400
        )
    if not message and not files_list and not resume_approvals:
        return JSONResponse({"error": "Empty message"}, status_code=400)
    from suzent.core.chat_processor import (
        ChatProcessor,
        _resolve_resume_approval_actions,
        encode_permission_resolutions,
    )
    from suzent.agent_manager import build_agent_config
    from suzent.streaming import remove_pending_approvals

    processor = ChatProcessor()
    config_override = build_agent_config(
        config, require_social_tool=False, from_client=True
    )
    effective_runtime = await asyncio.to_thread(_resolve_chat_runtime, chat_id, config)
    if chat_id in _in_flight_chat_sends:
        if (
            client_message_id is not None
            and _in_flight_chat_sends[chat_id][1] == client_message_id
        ):
            return JSONResponse(
                {"chat_id": chat_id, "client_message_id": client_message_id},
                status_code=202,
            )
        return JSONResponse({"error": "Chat is already streaming"}, status_code=409)
    if chat_id in _in_flight_stream_tokens:
        return JSONResponse({"error": "Chat is already streaming"}, status_code=409)
    if is_background_streaming(chat_id):
        if client_message_id is not None and await asyncio.to_thread(
            get_database().has_client_message, chat_id, client_message_id
        ):
            return JSONResponse(
                {"chat_id": chat_id, "client_message_id": client_message_id},
                status_code=202,
            )
        return JSONResponse({"error": "Chat is already streaming"}, status_code=409)

    # Reserve this chat synchronously before awaiting prompt persistence so a
    # second concurrent /chat/send gets 409 and a concurrent /chat/steer-send
    # supersedes this token instead of being clobbered when prewrite completes.
    send_token = _next_stream_token()
    _in_flight_chat_sends[chat_id] = (send_token, client_message_id)
    _in_flight_stream_tokens[chat_id] = send_token
    try:
        # Whether this route wrote the turn's user row, which the turn cannot infer:
        # a prompt sent again after being stopped looks exactly like the row the
        # stopped turn left behind.
        prewritten: bool | None = False
        if not resume_approvals and not message.startswith("/"):
            message, prewritten = await asyncio.to_thread(
                prewrite_prompt,
                chat_id,
                message,
                files_list,
                client_message_id=client_message_id,
            )
            if prewritten is None:
                return JSONResponse(
                    {"chat_id": chat_id, "client_message_id": client_message_id},
                    status_code=202,
                )
            if _in_flight_stream_tokens.get(chat_id) != send_token:
                return JSONResponse(
                    {"chat_id": chat_id, "client_message_id": client_message_id},
                    status_code=202,
                )

        stream_queue = register_background_stream(chat_id)
        attach_client_token(chat_id, stream_queue.replay, data.get("client_run_token"))
    finally:
        if _in_flight_chat_sends.get(chat_id, (None, None))[0] == send_token:
            _in_flight_chat_sends.pop(chat_id, None)
        if _in_flight_stream_tokens.get(chat_id) == send_token:
            _in_flight_stream_tokens.pop(chat_id, None)

    approvals_already_resolved = False
    if resume_approvals:
        # Resolve offered actions and clear _pending_approvals before returning
        # 202 so polling clients cannot re-read the just-decided approval while
        # process_turn is still restoring history and building prompts.
        try:
            resolved_approvals = await asyncio.to_thread(
                _resolve_resume_approval_actions, chat_id, resume_approvals
            )
            resolved_tool_call_ids = {
                str(app.get("tool_call_id") or app.get("request_id") or "")
                for app in resolved_approvals
                if app.get("tool_call_id") or app.get("request_id")
            }
            if resolved_tool_call_ids:
                await remove_pending_approvals(chat_id, resolved_tool_call_ids)
            if resolved_approvals:
                resume_approvals = resolved_approvals
                approvals_already_resolved = True
            for frame in encode_permission_resolutions(resume_approvals):
                await stream_queue.put(frame)
        except Exception:
            await stream_queue.put(None)
            raise

    async def _run() -> None:
        bind_producer_replay(stream_queue.replay)
        try:
            if effective_runtime == "acp":
                from suzent.acp.runtime import stream_acp_turn

                generator = stream_acp_turn(
                    chat_id,
                    message,
                    {**config, **config_override},
                    files=files_list or None,
                    file_mentions=file_mentions or None,
                    replay=stream_queue.replay,
                    prewritten=prewritten,
                )
            else:
                generator = processor.process_turn(
                    chat_id=chat_id,
                    user_id=CONFIG.user_id,
                    message_content=message,
                    files=files_list,
                    file_mentions=file_mentions,
                    config_override=config_override,
                    resume_approvals=resume_approvals or [],
                    approvals_already_resolved=approvals_already_resolved,
                    message_origin=message_origin(data.get("sent_from")),
                )
            async for chunk in generator:
                await stream_queue.put(chunk)
        except Exception as exc:
            logger.error(f"[chat_send] Background turn error for {chat_id}: {exc}")
            error_payload = (
                f'data: {{"type":"RUN_ERROR","message":{json.dumps(str(exc))}}}\n\n'
            )
            try:
                await stream_queue.put(error_payload)
            except Exception:
                pass
        finally:
            await stream_queue.put(None)

    task = asyncio.create_task(_run())
    _chat_send_tasks.add(task)
    task.add_done_callback(_chat_send_tasks.discard)
    return JSONResponse({"chat_id": chat_id}, status_code=202)


async def steer_chat_send(request: Request) -> JSONResponse:
    """
    POST /chat/steer-send — Interrupt the current agent run and redirect via background queue.

    Returns 202 immediately. The steer response streams through /chat/live so the
    frontend can reconnect after a page refresh, matching the behaviour of /chat/send.
    """
    try:
        data = await request.json()
    except Exception:
        return JSONResponse({"error": "Invalid JSON"}, status_code=400)

    chat_id = data.get("chat_id")
    message = data.get("message", "").strip()
    config = data.get("config", {})
    files_list = data.get("files") or []
    file_mentions = data.get("file_mentions") or []

    if not chat_id:
        return JSONResponse({"error": "chat_id is required"}, status_code=400)
    if not _names_a_run(chat_id) or not _names_a_run(data.get("client_run_token")):
        return JSONResponse(
            {"error": "chat_id and client_run_token must be strings"}, status_code=400
        )
    if not isinstance(files_list, list) or not isinstance(file_mentions, list):
        return JSONResponse(
            {"error": "files and file_mentions must be lists"}, status_code=400
        )
    if not message and not files_list:
        return JSONResponse({"error": "message is required"}, status_code=400)

    from suzent.core.chat_processor import ChatProcessor
    from suzent.agent_manager import build_agent_config

    processor = ChatProcessor()
    config_override = build_agent_config(
        config, require_social_tool=False, from_client=True
    )
    steer_token = _next_stream_token()
    _in_flight_stream_tokens[chat_id] = steer_token
    try:
        effective_runtime = await asyncio.to_thread(
            _resolve_chat_runtime, chat_id, config
        )
        if _in_flight_stream_tokens.get(chat_id) != steer_token:
            return JSONResponse({"chat_id": chat_id}, status_code=202)
        stop_stream(chat_id, reason="Steered by user")
        message, prewritten = await asyncio.to_thread(
            prewrite_prompt, chat_id, message, files_list
        )
        if _in_flight_stream_tokens.get(chat_id) != steer_token:
            return JSONResponse({"chat_id": chat_id}, status_code=202)

        stream_queue = register_background_stream(chat_id)
        attach_client_token(chat_id, stream_queue.replay, data.get("client_run_token"))
    finally:
        if _in_flight_stream_tokens.get(chat_id) == steer_token:
            _in_flight_stream_tokens.pop(chat_id, None)

    async def _run() -> None:
        bind_producer_replay(stream_queue.replay)
        try:
            if effective_runtime == "acp":
                from suzent.acp.runtime import stream_acp_steer

                generator = stream_acp_steer(
                    chat_id,
                    message,
                    {**config, **config_override},
                    files=files_list or None,
                    file_mentions=file_mentions or None,
                    replay=stream_queue.replay,
                    prewritten=prewritten,
                )
            else:
                generator = processor.process_steer(
                    chat_id=chat_id,
                    user_id=CONFIG.user_id,
                    steer_message=message,
                    config_override=config_override,
                    files=files_list or None,
                    file_mentions=file_mentions or None,
                    message_origin=message_origin(data.get("sent_from")),
                )
            async for chunk in generator:
                await stream_queue.put(chunk)
        except Exception as exc:
            logger.error(f"[steer_send] Background steer error for {chat_id}: {exc}")
            error_payload = (
                f'data: {{"type":"RUN_ERROR","message":{json.dumps(str(exc))}}}\n\n'
            )
            try:
                await stream_queue.put(error_payload)
            except Exception:
                pass
        finally:
            await stream_queue.put(None)

    task = asyncio.create_task(_run())
    _chat_send_tasks.add(task)
    task.add_done_callback(_chat_send_tasks.discard)
    return JSONResponse({"chat_id": chat_id}, status_code=202)


async def fork_chat_route(request: Request) -> JSONResponse:
    """POST /api/chats/{chat_id}/fork."""
    from suzent.core.fork import fork_chat

    try:
        body = await request.json()
    except json.JSONDecodeError:
        return JSONResponse({"error": "Invalid JSON body"}, status_code=400)
    try:
        payload = ForkChatRequest.model_validate(body)
    except ValidationError as exc:
        return JSONResponse(
            {
                "error": "Invalid fork request",
                "details": exc.errors(include_url=False),
            },
            status_code=422,
        )
    try:
        extra_kwargs: dict[str, Any] = {}
        if payload.target_runtime is not None:
            extra_kwargs["target_runtime"] = payload.target_runtime
        if payload.target_model is not None:
            extra_kwargs["target_model"] = payload.target_model
        if payload.target_acp_agent_id is not None:
            extra_kwargs["target_acp_agent_id"] = payload.target_acp_agent_id
        if payload.target_acp_agent_name is not None:
            extra_kwargs["target_acp_agent_name"] = payload.target_acp_agent_name
        new_chat_id, restored = await asyncio.to_thread(
            fork_chat,
            request.path_params["chat_id"],
            title=payload.title,
            message_index=payload.message_index,
            **extra_kwargs,
        )
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=409)

    response_payload: dict[str, Any] = {
        "new_chat_id": new_chat_id,
        "restored_files_count": len(restored),
    }

    def _load_fork_summary() -> tuple[dict[str, Any], dict[str, Any]] | None:
        db = get_database()
        if hasattr(db, "_load_chat_summary_and_config"):
            summary, config = db._load_chat_summary_and_config(new_chat_id)
        else:
            summary = db.get_chat_summary(new_chat_id)
            config = db.get_chat_config(new_chat_id) if summary is not None else None
        if summary is None:
            return None
        return (
            {
                **summary.model_dump(mode="json", by_alias=True),
                "isRunning": False,
            },
            dict(config or {}),
        )

    try:
        fork_meta = await asyncio.to_thread(_load_fork_summary)
    except Exception:
        logger.debug("Failed to load forked chat metadata for {}", new_chat_id)
        fork_meta = None

    if fork_meta is not None:
        summary_dict, config_dict = fork_meta
        response_payload["chat_summary"] = summary_dict
        response_payload["config"] = config_dict

    return JSONResponse(response_payload)


async def retry_chat(request: Request) -> StreamingResponse:
    """
    Restore the last retry checkpoint for a chat and re-run the original user message.

    POST /chat/retry  body: {"chat_id": "..."}
    Returns text/event-stream SSE (same format as /chat).
    """
    try:
        data = await request.json()
    except json.JSONDecodeError:
        return StreamingResponse(
            iter(['data: {"type": "error", "data": "Invalid JSON."}\n\n']),
            media_type="text/event-stream",
            status_code=400,
        )

    chat_id = data.get("chat_id")
    if not chat_id:
        return StreamingResponse(
            iter(['data: {"type": "error", "data": "chat_id is required"}\n\n']),
            media_type="text/event-stream",
            status_code=400,
        )

    from suzent.core.retry import apply_retry_checkpoint
    from suzent.core.chat_processor import ChatProcessor
    from suzent.agent_manager import build_agent_config

    checkpoint_data = apply_retry_checkpoint(chat_id)
    if checkpoint_data is None:
        return StreamingResponse(
            iter(['data: {"type": "error", "data": "No retry checkpoint found."}\n\n']),
            media_type="text/event-stream",
            status_code=404,
        )

    user_message = checkpoint_data["user_message"]
    user_files = checkpoint_data["user_files"] or []
    config_snapshot = checkpoint_data.get("config_snapshot") or {}
    turn_input = checkpoint_data.get("turn_input") or {}

    processor = ChatProcessor()
    config_override = build_agent_config(
        config_snapshot, require_social_tool=False, from_client=True
    )

    generator = processor.process_turn(
        chat_id=chat_id,
        user_id=CONFIG.user_id,
        message_content=user_message,
        files=user_files if user_files else None,
        system_reminders=turn_input.get("system_reminders"),
        incoming_citation_sources=turn_input.get("incoming_citation_sources"),
        file_mentions=turn_input.get("file_mentions"),
        config_override=config_override,
    )

    return StreamingResponse(
        generator,
        media_type="text/event-stream",
        headers={
            "Content-Type": "text/event-stream",
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


async def _append_notice_after_turn(chat_id: str, notice: str) -> None:
    """Append a notice once the stopped turn has finished persisting itself.

    `completed_event` only means the stream's own cleanup is done -- it is set
    before the post-processing it triggers has rewritten chat.messages. So wait
    for both, or the rebuild lands on top of the notice and deletes it.
    """
    from suzent.core.stream_registry import stream_controls
    from suzent.core.task_registry import wait_for_background_task_prefix

    control = stream_controls.get(chat_id)
    try:
        if control is not None:
            await asyncio.wait_for(control.completed_event.wait(), timeout=60.0)
        await wait_for_background_task_prefix(f"post_process_{chat_id}_", timeout=60.0)
    except Exception as exc:
        # A turn that never settles should not cost the user the notice.
        logger.debug(f"Proceeding with stop notice for {chat_id} after: {exc}")
    try:
        await asyncio.to_thread(
            get_database().append_chat_message,
            chat_id,
            {"role": "notice", "content": notice},
        )
    except Exception as exc:
        logger.debug(f"Failed to persist stopped sub-agent notice: {exc}")


class ExtendModelWaitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    chat_id: StrictStr = Field(min_length=1)
    run_id: StrictStr = Field(min_length=1)
    wait_id: StrictStr = Field(min_length=1)


async def extend_model_wait(request: Request) -> JSONResponse:
    from suzent.core.stream_registry import stream_controls

    try:
        data = ExtendModelWaitRequest.model_validate(await request.json())
    except (json.JSONDecodeError, ValidationError):
        return JSONResponse(
            {"error": "Invalid wait extension request"}, status_code=400
        )
    control = stream_controls.get(data.chat_id)
    queue = get_background_queue(data.chat_id)
    names = (queue.replay.run_id, queue.replay.client_token) if queue else ()
    if (
        control is None
        or control.cancel_event.is_set()
        or control.run_id != (queue.replay.run_id if queue else data.run_id)
        or (data.run_id not in names if queue else data.run_id != control.run_id)
    ):
        return JSONResponse({"error": "Run is no longer active"}, status_code=409)
    wait = control.model_wait
    if wait is None or wait.wait_id != data.wait_id or not wait.extend():
        return JSONResponse({"error": "Wait is no longer extendable"}, status_code=409)
    return JSONResponse({"status": "extended", "timeout_seconds": wait.timeout_seconds})


async def stop_chat(request: Request) -> JSONResponse:
    """Stop an active streaming session for the given chat."""
    try:
        data = await request.json()
    except json.JSONDecodeError:
        return JSONResponse({"error": "Invalid JSON."}, status_code=400)

    chat_id = data.get("chat_id")
    if not chat_id:
        return JSONResponse({"error": "chat_id is required"}, status_code=400)
    if not _names_a_run(chat_id) or not _names_a_run(data.get("run_id")):
        return JSONResponse(
            {"error": "chat_id and run_id must be strings"}, status_code=400
        )

    if not _is_text(data.get("reason")):
        # It becomes a frame's message, which is typed as a string. A list or a
        # number raises there instead, deep inside the producer, and the client
        # that asked to stop gets a generic failure in place of the tagged stop
        # and the clean ending this route promised it.
        return JSONResponse({"error": "reason must be a string"}, status_code=400)

    reason = data.get("reason") or "Stream stopped by user"

    # A stop names the run it meant to stop. Without that, a request still in
    # flight when the user redirects lands on whatever control is current and
    # cancels the replacement turn instead -- the client can retire its own
    # attempt, but it cannot call back a cancellation the server already
    # applied.
    #
    # Either name identifies the same run: `run_id` once the client has seen a
    # protocol frame, and before that the token it minted when it asked for the
    # turn, which is the window where the Stop button is already live. A client
    # that sends neither (or a chat with no replay to compare against) keeps the
    # old behaviour.
    run_id = data.get("run_id")
    queue = get_background_queue(chat_id)
    matched_run: str | None = None
    matched_replay = None
    names = (
        (queue.replay.run_id, queue.replay.client_token) if queue is not None else ()
    )
    if run_id and run_id not in names:
        if queue is not None and queue.producer_active:
            # Something else is producing under a different name, so this stop
            # is not for that run and applying it would stop a turn nobody asked
            # to stop. But it is not necessarily for a turn that is over: a
            # steer registers its replacement run only once its own request has
            # been read, and until then the run being replaced is still the one
            # producing. Keep the name so the replacement takes the stop when it
            # arrives, and still answer stale, because nothing was stopped here.
            remember_stop_for_unregistered_run(chat_id, run_id, reason)
            return JSONResponse(
                {"status": "stale_run", "run_id": queue.replay.run_id}, status_code=409
            )
        # Nothing of this run is here yet. The client names a turn from the
        # moment it asks for one, and the request carrying that ask still has
        # to be read and configured before it registers anything -- so this is
        # a stop for a run that is on its way, not a miss. Keep it under that
        # name and the run takes it as it registers.
        #
        # This is the only thing that reliably stops it. A recoverable turn is
        # built to outlive the connection that asked for it, so the browser
        # abandoning its own request leaves the turn running unwatched.
        remember_stop_for_unregistered_run(chat_id, run_id, reason)
        return JSONResponse({"status": "stopped", "stream_stopped": True})
    if run_id and queue is not None:
        matched_run = queue.replay.run_id
        matched_replay = queue.replay

    # Matching the replay says which run the stop meant; it does not say that
    # run is the one holding the chat's cancellation control. A steer registers
    # the replacement run's replay first and starts its turn after cancelling
    # the old one, so in that window the control still belongs to the turn being
    # replaced. Requiring the control to name the same run keeps the stop off
    # the wrong turn; the run that has yet to start takes it on arrival.
    success = stop_stream(chat_id, reason, expect_run=matched_run)
    # `AcpManager.cancel` cancels whatever prompt the chat's session is running
    # and knows nothing about runs, so it can only answer for the named run
    # once that run is the one producing. Before then -- an ACP steer that has
    # registered the replacement replay but not yet cancelled the old prompt --
    # it would cancel the turn being replaced and report the stop as applied.
    # And only while it is still producing: `producer_started` says the prompt
    # was dispatched, never that it came back, so a closed replay kept around
    # for a late subscriber still carries it. Cancelling on that name reaches
    # whatever the session is running now, which is some other turn. Nor is the
    # queue closing the first moment that becomes true: the prompt returns
    # first, and the turn is still writing its rows and awaiting its title while
    # the session sits idle -- or has taken somebody else's prompt.
    # A named run has to say it has a prompt there, not merely fail to deny it.
    # A chat that has used ACP keeps its session registered after it moves to
    # the native runtime, where nothing ever sets this -- and cancelling that
    # session answers success for a run it did not touch, while stopping
    # whatever the session is running for somebody else.
    named_run_is_live = matched_run is None or (
        queue is not None
        and queue.producer_active
        and queue.replay.producer_started
        and queue.replay.prompt_in_flight is True
    )
    if not success and named_run_is_live:
        try:
            from suzent.acp import get_acp_manager

            success = await get_acp_manager().cancel(chat_id)
        except Exception:
            success = False
    if (
        not success
        and matched_run
        and defer_stop_to_pending_run(chat_id, reason, matched_replay)
    ):
        # The run is real and still producing -- it just has not started yet, so
        # it has nothing that can be cancelled. Leaving the stop on its replay is
        # an acceptance, not a miss: the turn cancels the moment it starts and
        # the client still gets its STREAM_END. A run already producing is past
        # the points that read the mark, so it is refused there and a failed
        # cancellation of a live prompt stays a failed stop -- which the client
        # can act on, unlike a promise nothing will keep. The mark goes on the
        # replay this stop was matched against and nowhere else: the awaited
        # cancellation above gives a redirect room to register a replacement,
        # and that run never carried this stop's name.
        success = True

    # Stop reached a chat's blocking sub-agents only as collateral damage and
    # never its background ones. Make it mean the same thing for both, and name
    # what went with it rather than killing long-running work silently. The
    # same goes for background shell commands: left running, one that finishes
    # later wakes the agent with its result right after the user stopped it.
    from suzent.core.background_commands import get_background_commands
    from suzent.core.subagent_runner import get_task, stop_subagents_for_parent

    from suzent.tools.shell.host_process_registry import keep_background_processes

    stopped_subagents = await stop_subagents_for_parent(chat_id)
    # A one-shot run told to leave its background commands running is stopped
    # this way when its time budget runs out, and those commands are its result.
    # They still must not wake the stopped run when they finish.
    if keep_background_processes():
        get_background_commands().silence_for_chat(chat_id)
        stopped_commands: list[str] = []
    else:
        stopped_commands = await get_background_commands().stop_for_chat(chat_id)
    notices = []
    if stopped_subagents:
        named = []
        for task_id in stopped_subagents:
            task = get_task(task_id)
            description = (task.description or "").strip() if task else ""
            named.append(f"- {description or task_id}")
        notices.append(
            f"\u23f9 Also stopped {len(named)} sub-agent(s) this chat had running:\n"
            + "\n".join(named)
        )
    if stopped_commands:
        notices.append(
            f"\u23f9 Also stopped {len(stopped_commands)} background command(s)"
            " this chat had running:\n"
            + "\n".join(f"- {description}" for description in stopped_commands)
        )
    if notices:
        # Deliberately not written here. The turn being stopped is still tearing
        # down, and its post-processing rebuilds chat.messages wholesale from the
        # agent history -- a notice written now is missing from that rebuild's
        # snapshot and gets dropped, which is what happened in testing.
        asyncio.create_task(_append_notice_after_turn(chat_id, "\n\n".join(notices)))

    if not success and not stopped_subagents and not stopped_commands:
        return JSONResponse({"status": "no_active_stream"}, status_code=404)

    return JSONResponse(
        {
            "status": "stopping",
            "reason": reason,
            # Whether the turn's own stream took the cancellation, as opposed to
            # this being a 200 about sub-agents or commands alone. Only the
            # former ends in a STREAM_END the client can wait for.
            "stream_stopped": bool(success),
            "stopped_subagents": stopped_subagents,
            "stopped_commands": stopped_commands,
        }
    )


async def deactivate_tool(request: Request) -> JSONResponse:
    """Remove a specific agent-activated tool from the deferred toolset for a chat."""
    try:
        data = await request.json()
    except json.JSONDecodeError:
        return JSONResponse({"error": "Invalid JSON."}, status_code=400)

    chat_id = data.get("chat_id")
    tool_name = data.get("tool_name")
    if not chat_id or not tool_name:
        return JSONResponse(
            {"error": "chat_id and tool_name are required"}, status_code=400
        )

    from suzent.agent_manager import suppress_tool

    suppress_tool(chat_id, tool_name)
    return JSONResponse({"status": "ok", "tool_name": tool_name})


class LiveStreamRequest(BaseModel):
    chat_id: str = Field(min_length=1)
    wait_ms: int = Field(default=0, ge=0, le=30000)
    protocol: Literal[1] | None = None
    run_id: str | None = None
    after_seq: Annotated[StrictInt, Field(ge=0)] | None = None


async def live_stream(request: Request) -> StreamingResponse:
    """Subscribe to a live background stream for a chat (cron, heartbeat, social).

    Accepts POST with JSON body: {"chat_id": "...", "wait_ms": 25000}
    Returns text/event-stream SSE (same format as /chat) if active, 204 if not.
    If `wait_ms` is provided (>0), waits up to that long for a stream to appear.
    """
    from starlette.responses import Response

    try:
        data = LiveStreamRequest.model_validate(await request.json())
    except (ValueError, TypeError):
        return Response(status_code=400)
    chat_id, wait_ms = data.chat_id, data.wait_ms

    q = get_background_queue(chat_id)
    if q is None and wait_ms > 0:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + (wait_ms / 1000.0)
        while loop.time() < deadline:
            await asyncio.sleep(0.15)
            q = get_background_queue(chat_id)
            if q is not None:
                break

    if q is None or (data.protocol is None and not q.producer_active and q.empty()):
        return Response(status_code=204)

    if data.protocol == 1:
        # Fresh pages read completed history directly; existing cursors drain
        # their terminal events. Pending saves remain recoverable after reload.
        if q.replay.persisted and not data.run_id:
            return Response(status_code=204)
        return StreamingResponse(
            q.replay.subscribe(data.run_id, data.after_seq),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    async def generate():
        while True:
            try:
                chunk = await asyncio.wait_for(q.get(), timeout=60.0)
            except asyncio.TimeoutError:
                # Heartbeat to keep connection alive
                yield ": keep-alive\n\n"
                continue
            if chunk is None:
                return
            yield chunk

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Content-Type": "text/event-stream",
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


async def get_chats(request: Request) -> JSONResponse:
    """Return list of chat summaries with pagination and optional search.

    Query params:
        limit, offset: pagination
        search: substring match on title or message body
        project_id: filter to chats in this project
        platform: legacy filter; prefer ``project_id`` going forward
        archived: ``true`` lists only archived chats; otherwise they are hidden
            unless *search* is given
    """
    try:
        db = get_database()

        limit = int(request.query_params.get("limit", 50))
        offset = int(request.query_params.get("offset", 0))
        search = request.query_params.get("search", "").strip() or None
        platform = request.query_params.get("platform", "").strip() or None
        project_id = request.query_params.get("project_id", "").strip() or None
        # Search reaches archived chats too, so an archived chat can still be found.
        archived = (
            True
            if request.query_params.get("archived", "").lower() == "true"
            else None
            if search
            else False
        )

        # Listing, counting and the summary backfill are all synchronous
        # SQLite work; on the event loop they stall every stream in flight.
        def build() -> dict[str, Any]:
            chats = db.list_chats(
                limit=limit,
                offset=offset,
                search=search,
                platform=platform,
                project_id=project_id,
                archived=archived,
            )
            total = db.get_chat_count(
                search=search,
                platform=platform,
                project_id=project_id,
                archived=archived,
            )
            kind_counts = db.get_chat_kind_counts(
                search=search,
                platform=platform,
                project_id=project_id,
                archived=archived,
            )

            # Convert Pydantic models to dicts, annotating live background streams
            chats_data = [
                {
                    **c.model_dump(mode="json", by_alias=True),
                    "isRunning": is_background_streaming(c.id),
                }
                for c in chats
            ]

            return {
                "chats": chats_data,
                "pinnedChats": [
                    {
                        **chat.model_dump(mode="json", by_alias=True),
                        "isRunning": is_background_streaming(chat.id),
                    }
                    for chat in db.list_chats(limit=None, pinned=True, archived=False)
                ],
                "archivedCount": db.get_chat_count(
                    platform=platform, project_id=project_id, archived=True
                ),
                "total": total,
                "kindCounts": kind_counts,
                "limit": limit,
                "offset": offset,
                "search": search,
                "projectId": project_id,
            }

        return JSONResponse(await asyncio.to_thread(build))
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


def _get_chat_compat(
    db: Any,
    chat_id: str,
    *,
    include_agent_state: bool,
    copy_messages: bool = True,
) -> Any:
    """Call ``db.get_chat`` while tolerating simpler test doubles."""
    try:
        return db.get_chat(
            chat_id,
            include_agent_state=include_agent_state,
            copy_messages=copy_messages,
        )
    except TypeError:
        try:
            return db.get_chat(chat_id, include_agent_state=include_agent_state)
        except TypeError:
            return db.get_chat(chat_id)


def _etag_matches(header_value: str | None, etag: str) -> bool:
    if not header_value:
        return False
    target = etag.removeprefix("W/").strip()
    for candidate in header_value.split(","):
        token = candidate.strip()
        if token == "*" or token.removeprefix("W/").strip() == target:
            return True
    return False


def _parse_chat_pagination(
    request: Request,
) -> tuple[int | None, int | None]:
    """Parse optional ``limit`` and ``before`` query parameters for chat reads."""
    query_params = getattr(request, "query_params", None)
    if not query_params:
        return None, None
    raw_limit = query_params.get("limit")
    raw_before = query_params.get("before")
    limit: int | None = None
    before: int | None = None
    if raw_limit is not None and raw_limit != "":
        limit = int(raw_limit)
        if limit < 1 or limit > 500:
            raise ValueError("limit must be between 1 and 500")
    if raw_before is not None and raw_before != "":
        before = int(raw_before)
        if before < 0:
            raise ValueError("before must be >= 0")
    return limit, before


def _collect_earlier_citation_sources(
    messages: list[Any],
) -> list[dict[str, Any]]:
    """Collect deduplicated citation sources from messages before the current page."""
    seen: set[str] = set()
    sources: list[dict[str, Any]] = []
    for msg in messages:
        if not isinstance(msg, dict):
            continue
        parts = msg.get("parts")
        if not isinstance(parts, list):
            continue
        for part in parts:
            if not isinstance(part, dict) or part.get("type") != "citation-sources":
                continue
            items = part.get("citationSources")
            if not isinstance(items, list):
                continue
            for item in items:
                if not isinstance(item, dict):
                    continue
                sid = item.get("id")
                if isinstance(sid, str) and sid and sid not in seen:
                    seen.add(sid)
                    sources.append(item)
    return sources


_OUTLINE_TEXT_CHARS = 600


def _outline_text(message: dict[str, Any]) -> str:
    content = message.get("content")
    if isinstance(content, str):
        text = content
    elif isinstance(content, list):
        text = " ".join(
            item.get("text", "")
            for item in content
            if isinstance(item, dict) and isinstance(item.get("text"), str)
        )
    else:
        text = ""
    if not text.strip() and isinstance(parts := message.get("parts"), list):
        text = " ".join(
            part.get("text", "")
            for part in parts
            if isinstance(part, dict)
            and part.get("type") == "text"
            and isinstance(part.get("text"), str)
        )
    return text.strip()[:_OUTLINE_TEXT_CHARS]


def _build_earlier_outline(messages: list[Any]) -> list[dict[str, Any]]:
    """One light entry per minimap tick for the turns before the loaded page.

    The rail would otherwise only know the page it has, so anything older had
    no tick to aim at. ``index`` is the raw end index the client keys messages
    by, so a click can load history up to it and land there.
    """
    outline: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for position, message in enumerate(messages):
        if not isinstance(message, dict):
            continue
        role = message.get("role")
        text = _outline_text(message)
        entry: dict[str, Any] = {"index": position + 1, "text": text}
        if timestamp := message.get("timestamp"):
            entry["timestamp"] = timestamp
        if role == "user":
            files = len(message.get("files") or [])
            images = len(message.get("images") or [])
            if not text and not files and not images:
                continue
            entry["role"] = "user"
            if files:
                entry["files"] = files
            if images:
                entry["images"] = images
            outline.append(entry)
            current = entry
        elif role in ("system_triggered", "trigger"):
            entry["role"] = "trigger"
            outline.append(entry)
            current = entry
        elif role == "notice":
            entry["role"] = "notice"
            outline.append(entry)
            current = None
        elif role == "assistant" and text:
            if current is None:
                entry["role"] = "assistant"
                outline.append(entry)
                current = entry
            elif current["role"] in ("user", "trigger"):
                current["reply"] = text
                # Stored user messages are undated; their reply says when.
                if "timestamp" in entry:
                    current.setdefault("timestamp", entry["timestamp"])
    return outline


def _fast_desktop_chat_etag(
    chat_id: str,
    *,
    include_runtime: bool = True,
    message_limit: int | None = None,
    message_before: int | None = None,
) -> str | None:
    """Deterministic weak ETag from log stat + row metadata, skipping transcript reads on 304."""
    db = get_database()
    chat_log = getattr(db, "chat_log", None)
    if chat_log is None or not hasattr(db, "get_chat_row_metadata"):
        return None

    from suzent.core.live_turn import get_live_turns

    if get_live_turns().overlay(chat_id) is not None:
        return None

    log_stat = chat_log.stat(chat_id)
    if log_stat is None:
        return None

    row = db.get_chat_row_metadata(chat_id)
    if row is None:
        return None

    meta = row.model_dump(
        mode="json", by_alias=True, exclude={"messages", "agent_state"}
    )
    hb_stat: tuple[int, int] | None = None
    context_limit: int | None = None
    if include_runtime:
        try:
            hb_path = db.get_project_dir(chat_id) / "heartbeat.md"
            st = hb_path.stat()
            hb_stat = (st.st_size, st.st_mtime_ns)
        except OSError:
            hb_stat = None
        try:
            from suzent.core.context_compressor import resolve_context_limit
            from suzent.core.providers import get_default_chat_model

            chat_model = (row.config or {}).get("model") or get_default_chat_model()
            context_limit = resolve_context_limit(chat_model)
        except Exception:
            context_limit = None

    fingerprint = json.dumps(
        [
            "desktop-v1",
            include_runtime,
            chat_id,
            log_stat[0],
            log_stat[1],
            hb_stat,
            context_limit,
            is_background_streaming(chat_id),
            message_limit,
            message_before,
            meta,
        ],
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    digest = hashlib.sha256(fingerprint.encode("utf-8")).hexdigest()[:16]
    return f'W/"{digest}"'


def _chat_payload(
    chat_id: str,
    include_runtime: bool,
    *,
    message_limit: int | None = None,
    message_before: int | None = None,
) -> dict[str, Any] | None:
    """Build the GET /chats/{id} body, or None when the chat does not exist.

    Synchronous on purpose: folding the chat log and estimating runtime tokens
    must not block the event loop while other chats are streaming. Transcript
    reads skip the unused agent state and ``history.*`` log events, and when a
    pagination window is requested they slice before resolving ``$media`` blobs.
    """
    db = get_database()
    chat_log = getattr(db, "chat_log", None)
    paginated = message_limit is not None or message_before is not None

    if (
        not include_runtime
        and chat_log is not None
        and hasattr(chat_log, "logged_messages")
        and hasattr(db, "get_chat_titles")
    ):
        title = db.get_chat_titles([chat_id]).get(chat_id)
        if title is None and chat_id == FOCAL_CHAT_ID:
            focal = get_or_create_focal_chat()
            title = getattr(focal, "title", None)
        if title is None:
            return None
        with chat_log.lock(chat_id):
            raw_messages, run_ends = chat_log.logged_messages(chat_id)
        if raw_messages is not None:
            messages: list[Any] = list(raw_messages)
            from suzent.core.display_log import (
                merge_streamed_message,
                recover_logged_run_timing,
            )
            from suzent.core.live_turn import get_live_turns

            # The reply still streaming is held in memory, not in the row.
            if live := get_live_turns().overlay(chat_id):
                messages = merge_streamed_message(messages, live)

            window_meta: dict[str, Any] = {}
            if paginated:
                from suzent.mobile.compact import slice_messages_window

                all_logged = messages
                messages, offset, total, has_more = slice_messages_window(
                    messages, limit=message_limit, before=message_before
                )
                window_meta = {
                    "totalMessages": total,
                    "messageOffset": offset,
                    "hasMoreMessages": has_more,
                }
                if offset > 0 and message_before is None:
                    window_meta["earlierOutline"] = _build_earlier_outline(
                        all_logged[:offset]
                    )
            if messages:
                messages = chat_log.resolve_media(messages)
                messages = recover_logged_run_timing(messages, run_ends=run_ends)
                from suzent.core.chat_processor import _preserve_citation_sources

                messages = _preserve_citation_sources(messages, [])
            return {
                "id": chat_id,
                "title": title,
                "messages": messages,
                "isRunning": is_background_streaming(chat_id),
                **window_meta,
            }

    # Fast paginated runtime path: read row metadata + unresolved log messages,
    # slice the requested window BEFORE resolving externalized $media blobs.
    if (
        include_runtime
        and paginated
        and chat_log is not None
        and hasattr(chat_log, "logged_messages")
        and hasattr(db, "get_chat_row_metadata")
    ):
        row = db.get_chat_row_metadata(chat_id)
        if row is None and chat_id == FOCAL_CHAT_ID:
            row = get_or_create_focal_chat()
        if row is None:
            return None
        with chat_log.lock(chat_id):
            raw_messages, run_ends = chat_log.logged_messages(chat_id)
        if raw_messages is not None:
            all_messages: list[Any] = list(raw_messages)
            from suzent.core.display_log import (
                merge_streamed_message,
                recover_logged_run_timing,
            )
            from suzent.core.live_turn import get_live_turns
            from suzent.mobile.compact import slice_messages_window

            if live := get_live_turns().overlay(chat_id):
                all_messages = merge_streamed_message(all_messages, live)

            window, offset, total, has_more = slice_messages_window(
                all_messages, limit=message_limit, before=message_before
            )
            earlier_citations = (
                _collect_earlier_citation_sources(all_messages[:offset])
                if offset > 0 and message_before is None
                else []
            )
            if window:
                window = chat_log.resolve_media(window)
                window = recover_logged_run_timing(window, run_ends=run_ends)
                from suzent.core.chat_processor import _preserve_citation_sources

                window = _preserve_citation_sources(window, [])

            response_chat = row.model_dump(
                mode="json", by_alias=True, exclude={"messages", "agent_state"}
            )
            response_chat["messages"] = window
            response_chat["totalMessages"] = total
            response_chat["messageOffset"] = offset
            response_chat["hasMoreMessages"] = has_more
            if earlier_citations:
                response_chat["earlierCitationSources"] = earlier_citations
            if offset > 0 and message_before is None:
                response_chat["earlierOutline"] = _build_earlier_outline(
                    all_messages[:offset]
                )
            response_chat["projectId"] = db.get_chat_project_id(chat_id)
            return _attach_desktop_runtime_fields(
                db, chat_id, row, response_chat, has_messages=total > 0
            )

    chat = _get_chat_compat(db, chat_id, include_agent_state=False, copy_messages=False)
    if not chat and chat_id == FOCAL_CHAT_ID:
        chat = get_or_create_focal_chat()
    if not chat:
        return None

    if (
        not include_runtime
        and hasattr(chat, "id")
        and hasattr(chat, "title")
        and hasattr(chat, "messages")
    ):
        messages = list(chat.messages) if isinstance(chat.messages, list) else []
        from suzent.core.display_log import recover_logged_run_timing

        if chat_log is not None:
            if messages:
                if hasattr(chat_log, "logged_messages"):
                    with chat_log.lock(chat_id):
                        _, run_ends = chat_log.logged_messages(chat_id)
                    messages = recover_logged_run_timing(messages, run_ends=run_ends)
                else:
                    messages = recover_logged_run_timing(
                        messages,
                        chat_log.events(chat_id, resolve_media=False),
                    )
            from suzent.core.display_log import merge_streamed_message
            from suzent.core.live_turn import get_live_turns

            # The reply still streaming is held in memory, not in the row.
            if live := get_live_turns().overlay(chat_id):
                messages = merge_streamed_message(messages, live)
        if messages:
            from suzent.core.chat_processor import _preserve_citation_sources

            messages = _preserve_citation_sources(messages, [])
        return {
            "id": chat.id,
            "title": chat.title,
            "messages": messages,
            "isRunning": is_background_streaming(chat_id),
        }

    response_chat = chat.model_dump(mode="json", by_alias=True, exclude={"agent_state"})
    response_chat["projectId"] = db.get_chat_project_id(chat_id)
    if isinstance(response_chat.get("messages"), list):
        from suzent.core.display_log import recover_logged_run_timing

        chat_log = getattr(db, "chat_log", None)
        if chat_log is not None:
            if hasattr(chat_log, "logged_messages"):
                with chat_log.lock(chat_id):
                    _, run_ends = chat_log.logged_messages(chat_id)
                response_chat["messages"] = recover_logged_run_timing(
                    response_chat["messages"],
                    run_ends=run_ends,
                )
            else:
                response_chat["messages"] = recover_logged_run_timing(
                    response_chat["messages"],
                    chat_log.events(chat_id, resolve_media=False),
                )
            from suzent.core.display_log import merge_streamed_message
            from suzent.core.live_turn import get_live_turns

            # The reply still streaming is held in memory, not in the row.
            if live := get_live_turns().overlay(chat_id):
                response_chat["messages"] = merge_streamed_message(
                    response_chat["messages"], live
                )
        from suzent.core.chat_processor import _preserve_citation_sources

        response_chat["messages"] = _preserve_citation_sources(
            response_chat["messages"], []
        )
    if not include_runtime:
        return {
            "id": response_chat["id"],
            "title": response_chat["title"],
            "messages": response_chat.get("messages", []),
            "isRunning": is_background_streaming(chat_id),
        }
    total_messages = len(response_chat.get("messages") or [])
    if paginated and isinstance(response_chat.get("messages"), list):
        from suzent.mobile.compact import slice_messages_window

        all_msgs = response_chat["messages"]
        window, offset, total, has_more = slice_messages_window(
            all_msgs, limit=message_limit, before=message_before
        )
        earlier_citations = (
            _collect_earlier_citation_sources(all_msgs[:offset])
            if offset > 0 and message_before is None
            else []
        )
        response_chat["messages"] = window
        response_chat["totalMessages"] = total
        response_chat["messageOffset"] = offset
        response_chat["hasMoreMessages"] = has_more
        if earlier_citations:
            response_chat["earlierCitationSources"] = earlier_citations
        if offset > 0 and message_before is None:
            response_chat["earlierOutline"] = _build_earlier_outline(all_msgs[:offset])
    return _attach_desktop_runtime_fields(
        db, chat_id, chat, response_chat, has_messages=total_messages > 0
    )


def _attach_desktop_runtime_fields(
    db: Any,
    chat_id: str,
    chat: Any,
    response_chat: dict[str, Any],
    *,
    has_messages: bool,
) -> dict[str, Any]:
    """Attach desktop runtime fields (contextUsage, heartbeat_instructions) to a chat response."""
    context_usage = dict(chat.context_usage or {})

    is_native_runtime = (
        str((chat.config or {}).get("runtime", "native")).lower() != "acp"
    )
    if (
        context_usage.get("context_tokens") is None
        and is_native_runtime
        and has_messages
    ):
        agent_state = (
            chat.__dict__.get("agent_state")
            if hasattr(chat, "__dict__")
            else getattr(chat, "agent_state", None)
        )
        if agent_state is None and (
            not hasattr(chat, "__dict__") or "agent_state" not in chat.__dict__
        ):
            full_chat = _get_chat_compat(
                db, chat_id, include_agent_state=True, copy_messages=False
            )
            agent_state = getattr(full_chat, "agent_state", None) if full_chat else None
        if agent_state:
            try:
                from suzent.core.agent_serializer import deserialize_state
                from suzent.core.context_compressor import (
                    estimate_tokens,
                    resolve_context_limit,
                )

                state = deserialize_state(agent_state)
                if state and state.get("message_history"):
                    budget = estimate_tokens(
                        state["message_history"],
                        resolve_context_limit(state.get("model_id")),
                    )
                    response_chat["contextTokens"] = budget.estimated_tokens
                    context_usage["context_tokens"] = budget.estimated_tokens
            except Exception:
                pass

    # Every load reports the budget of the model this chat runs on, even when
    # the usage counters are older than the model it now uses: a stored limit
    # from a previous model (or none at all, on a chat that predates them)
    # would otherwise be what the panel drew its percentage against.
    try:
        from suzent.core.context_compressor import resolve_context_limit
        from suzent.core.providers import get_default_chat_model

        chat_model = (chat.config or {}).get("model") or get_default_chat_model()
        context_usage["context_limit"] = resolve_context_limit(chat_model)
    except Exception:
        pass

    response_chat.pop("context_usage", None)
    if context_usage:
        response_chat["contextUsage"] = context_usage

    hb_path = db.get_project_dir(chat_id) / "heartbeat.md"
    if hb_path.exists():
        try:
            if "config" not in response_chat:
                response_chat["config"] = {}
            response_chat["config"]["heartbeat_instructions"] = hb_path.read_text(
                encoding="utf-8"
            )
        except Exception:
            pass

    return response_chat


async def load_chat_payload(
    chat_id: str,
    *,
    include_runtime: bool = True,
    message_limit: int | None = None,
    message_before: int | None = None,
) -> dict[str, Any] | None:
    return await asyncio.to_thread(
        _chat_payload,
        chat_id,
        include_runtime,
        message_limit=message_limit,
        message_before=message_before,
    )


def _desktop_chat_response(payload: dict[str, Any]) -> JSONResponse:
    if isinstance(payload.get("messages"), list):
        from suzent.core.file_tool_contents import omit_file_contents

        payload = {**payload, "messages": omit_file_contents(payload["messages"])}
    return JSONResponse(payload)


async def get_chat(request: Request, *, include_runtime: bool = True) -> Response:
    """Return a specific chat by ID (excluding binary agent_state)."""
    try:
        chat_id = request.path_params["chat_id"]
        try:
            message_limit, message_before = _parse_chat_pagination(request)
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        headers = getattr(request, "headers", None)
        if_none_match = headers.get("if-none-match") if headers else None
        fast_etag = await asyncio.to_thread(
            _fast_desktop_chat_etag,
            chat_id,
            include_runtime=include_runtime,
            message_limit=message_limit,
            message_before=message_before,
        )
        if fast_etag and _etag_matches(if_none_match, fast_etag):
            return Response(
                status_code=304,
                headers={"ETag": fast_etag, "Cache-Control": "no-store"},
            )
        payload = await load_chat_payload(
            chat_id,
            include_runtime=include_runtime,
            message_limit=message_limit,
            message_before=message_before,
        )
        if payload is None:
            return JSONResponse({"error": "Chat not found"}, status_code=404)
        response = await asyncio.to_thread(_desktop_chat_response, payload)
        etag = fast_etag or f'W/"{hashlib.sha256(response.body).hexdigest()[:16]}"'
        if _etag_matches(if_none_match, etag):
            return Response(
                status_code=304,
                headers={"ETag": etag, "Cache-Control": "no-store"},
            )
        response.headers["ETag"] = etag
        response.headers["Cache-Control"] = "no-store"
        return response
    except Exception as e:
        logger.error(f"Error in get_chat: {e}")
        traceback.print_exc()
        return JSONResponse({"error": str(e)}, status_code=500)


async def post_presence(request: Request) -> JSONResponse:
    """The desktop says which chat, or the Mailbox, is on screen, if any."""
    from suzent.core import presence

    try:
        body = await request.json()
    except Exception:
        body = {}
    view = body.get("chatId") if isinstance(body, dict) else None
    presence.record_view(view if isinstance(view, str) else None)
    return JSONResponse({"ok": True})


async def get_focal_agent(request: Request) -> JSONResponse:
    """Ensure the Focal Agent chat exists and return its presence telemetry."""

    def build() -> dict:
        get_or_create_focal_chat()
        return focal_status()

    try:
        # Polled by every view showing Regent: keep its scans off the event loop.
        return JSONResponse(await asyncio.to_thread(build))
    except Exception as e:
        logger.error(f"Error in get_focal_agent: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)


async def get_focal_panel(request: Request) -> JSONResponse:
    """The Focal Agent's fixed tools and the wake-ups it has scheduled."""

    def build() -> dict:
        get_or_create_focal_chat()
        return {"tools": focal_tools(), "wakeups": focal_wakeups()}

    try:
        return JSONResponse(await asyncio.to_thread(build))
    except Exception as e:
        logger.error(f"Error in get_focal_panel: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)


async def get_chat_states(request: Request) -> JSONResponse:
    """Chats by where they stand for the user, for Regent's board."""
    from suzent.core.chat_status import count_states, list_chat_states
    from suzent.core.regent_todos import attach_todos

    try:
        # Polled, and refetched on every stream start and end: keep its
        # queries off the event loop the streams run on.
        rows = await asyncio.to_thread(
            list_chat_states,
            request.query_params.get("project_id") or None,
            request.query_params.get("chat_id") or None,
        )
        rows = await asyncio.to_thread(attach_todos, rows)
        payload = {"chats": rows, "counts": count_states(rows)}
        if not request.query_params.get("project_id") and not request.query_params.get(
            "chat_id"
        ):
            from suzent.a2ui.pending import chats_waiting
            from suzent.core.focal_agent import is_focal_chat_id
            from suzent.core.regent_next_steps import open_next_steps

            payload["nextSteps"] = await asyncio.to_thread(open_next_steps)

            def _question_and_approval_ids() -> tuple[list[str], list[str]]:
                db = get_database()
                q_ids: list[str] = []
                for cid in sorted(chats_waiting()):
                    if is_focal_chat_id(cid):
                        continue
                    chat = db.get_chat(cid, include_agent_state=False)
                    if chat is not None and chat.archived:
                        continue
                    q_ids.append(cid)
                return q_ids, db.pending_approval_chat_ids()

            (
                payload["questionChatIds"],
                payload["approvalChatIds"],
            ) = await asyncio.to_thread(_question_and_approval_ids)
        return JSONResponse(payload)
    except Exception as e:
        logger.error(f"Error in get_chat_states: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)


async def set_chat_resolved(request: Request) -> JSONResponse:
    """Resolve a chat for the user, or reopen it. Body: ``{"resolved": bool}``."""
    from suzent.core.chat_status import set_resolved

    try:
        body = await request.json()
    except Exception:
        body = None
    if not isinstance(body, dict) or not isinstance(body.get("resolved"), bool):
        return JSONResponse(
            {"error": "resolved must be true or false"}, status_code=400
        )
    if not set_resolved(request.path_params["chat_id"], body["resolved"]):
        return JSONResponse({"error": "Chat not found"}, status_code=404)
    return JSONResponse({"ok": True})


async def answer_todo(request: Request) -> JSONResponse:
    """Answer a to-do in its chat. Body: ``{"option": int}``, an index on the card.

    The to-do closes before the message goes out, so a second click cannot
    answer twice, and opens again if the chat did not take the message.
    """
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"error": "Unknown option"}, status_code=400)
    if not isinstance(body, dict) or type(body.get("option")) is not int:
        return JSONResponse({"error": "Unknown option"}, status_code=400)
    return await send_todo_answer(
        request, int(request.path_params["todo_id"]), body["option"], mobile=False
    )


async def send_todo_answer(
    request: Request, todo_id: int, option: int, *, mobile: bool
) -> JSONResponse:
    from suzent.api.access import authorize, forwarded
    from suzent.api.resources import send, turn_config

    db = get_database()
    item = await asyncio.to_thread(db.get_todo, todo_id)
    if item is None:
        return JSONResponse({"error": "To-do not found"}, status_code=404)
    if mobile:
        authorize(request, item.chat_id, "send")
    if not 0 <= option < len(item.options):
        return JSONResponse({"error": "Unknown option"}, status_code=400)
    chosen = item.options[option]
    if chosen.lstrip().startswith("/"):
        return JSONResponse(
            {"error": "Cannot send a command as a reply"}, status_code=400
        )
    if not await asyncio.to_thread(db.close_todo, todo_id, "answered", chosen):
        return JSONResponse(
            {"error": "Already answered"}, status_code=410 if mobile else 409
        )
    try:
        payload: dict[str, Any] = {"chat_id": item.chat_id, "message": chosen}
        if mobile:
            response = await send(forwarded(request, payload))
        else:
            payload["config"], _ = await asyncio.to_thread(
                turn_config, item.chat_id, None
            )
            response = await chat_send(forwarded(request, payload))
    except Exception:
        await asyncio.to_thread(db.reopen_todo, todo_id)
        raise
    if response.status_code != 202:
        await asyncio.to_thread(db.reopen_todo, todo_id)
    return response


async def dismiss_todo(request: Request) -> JSONResponse:
    """Take a to-do off the panel without answering it."""
    from suzent.core.chat_status import notify_chat_status_changed

    todo_id = int(request.path_params["todo_id"])
    db = get_database()
    item = await asyncio.to_thread(db.get_todo, todo_id)
    if item is None:
        return JSONResponse({"error": "To-do not found"}, status_code=404)
    await asyncio.to_thread(db.close_todo, todo_id, "dismissed")
    notify_chat_status_changed(item.chat_id)
    return JSONResponse({"ok": True})


async def start_next_step(request: Request) -> JSONResponse:
    return await start_step(request, int(request.path_params["step_id"]), mobile=False)


async def start_step(request: Request, step_id: int, *, mobile: bool) -> JSONResponse:
    """Have Regent take on a next step it suggested, as if the user had asked."""
    from suzent.api.access import forwarded
    from suzent.api.resources import send, turn_config
    from suzent.core.focal_agent import FOCAL_CHAT_ID, get_or_create_focal_chat
    from suzent.core.regent_next_steps import start_message

    db = get_database()
    step = await asyncio.to_thread(db.get_next_step, step_id)
    if step is None:
        return JSONResponse({"error": "Next step not found"}, status_code=404)
    project = (
        await asyncio.to_thread(db.get_project, step.project_id)
        if step.project_id
        else None
    )
    await asyncio.to_thread(get_or_create_focal_chat)
    if not await asyncio.to_thread(db.close_next_step, step_id, "started"):
        return JSONResponse(
            {"error": "Already started"}, status_code=410 if mobile else 409
        )
    try:
        payload = {
            "chat_id": FOCAL_CHAT_ID,
            "message": start_message(step, project.name if project else None),
        }
        if mobile:
            # Keep device attribution and the phone's command restrictions.
            response = await send(forwarded(request, payload))
        else:
            payload["config"], _ = await asyncio.to_thread(
                turn_config, FOCAL_CHAT_ID, None
            )
            response = await chat_send(forwarded(request, payload))
    except Exception:
        await asyncio.to_thread(db.reopen_next_step, step_id)
        raise
    if response.status_code != 202:
        await asyncio.to_thread(db.reopen_next_step, step_id)
    return response


async def dismiss_next_step(request: Request) -> JSONResponse:
    return await dismiss_step(int(request.path_params["step_id"]))


async def dismiss_step(step_id: int) -> JSONResponse:
    """Turn a suggested next step down; Regent will not bring it back soon."""
    from suzent.core.chat_status import notify_chat_status_changed
    from suzent.core.focal_agent import FOCAL_CHAT_ID

    db = get_database()
    if await asyncio.to_thread(db.get_next_step, step_id) is None:
        return JSONResponse({"error": "Next step not found"}, status_code=404)
    await asyncio.to_thread(db.close_next_step, step_id, "dismissed")
    notify_chat_status_changed(FOCAL_CHAT_ID)
    return JSONResponse({"ok": True})


async def delete_focal_wakeup(request: Request) -> JSONResponse:
    """Cancel one of the Focal Agent's wake-ups."""
    if not cancel_focal_wakeup(int(request.path_params["job_id"])):
        return JSONResponse({"error": "Wake-up not found"}, status_code=404)
    return JSONResponse({"ok": True})


async def create_chat(request: Request) -> JSONResponse:
    """Create a new chat. Optional ``project_id`` body field assigns to a project."""
    try:
        data = await request.json()
        title = data.get("title", "New Chat")
        config = data.get("config", {})
        instructions = (
            config.pop("heartbeat_instructions", None)
            if isinstance(config, dict)
            else None
        )
        messages = data.get("messages", [])
        project_id = data.get("project_id") or data.get("projectId")
        raw_isolation = data.get("isolation") or (
            config.get("isolation") if isinstance(config, dict) else None
        )
        isolation = str(raw_isolation or "none").strip().lower()
        if isolation not in {"none", "worktree"}:
            return JSONResponse(
                {"error": "isolation must be 'none' or 'worktree'"}, status_code=400
            )
        if isinstance(config, dict) and isolation == "none":
            config.pop("isolation", None)

        # Seed the configured default mode when the client did not pin an
        # explicit non-default mode. The frontend store always sends "default",
        # so treat that as "unset" and upgrade it to the user's preference.
        if isinstance(config, dict):
            from suzent.permissions.context import seed_default_permission_mode

            seed_default_permission_mode(config)

        db = get_database()
        # A client that handed out the id before the chat existed (an ACP
        # session opened before its first prompt) asks for it here.
        requested_id = data.get("id")
        if requested_id is not None:
            try:
                requested_id = str(uuid.UUID(str(requested_id)))
            except ValueError:
                return JSONResponse({"error": "Invalid chat id"}, status_code=400)
            if await asyncio.to_thread(db.get_chat, requested_id) is not None:
                return JSONResponse({"error": "Chat already exists"}, status_code=409)

        working_directory: str | None = None
        if isolation == "worktree":
            project = (
                await asyncio.to_thread(db.get_project, project_id)
                if project_id
                else await asyncio.to_thread(
                    db.get_project_by_slug, db.DEFAULT_PROJECT_SLUG
                )
            )
            target_dir = project.working_directory if project else None
            if not target_dir:
                return JSONResponse(
                    {
                        "error": (
                            "Project has no working directory configured for worktree isolation."
                        )
                    },
                    status_code=400,
                )
            from suzent.core.worktree_manager import create_worktree

            chat_uuid = requested_id or str(uuid.uuid4())
            requested_id = chat_uuid
            wt_info, wt_err = await create_worktree(
                target_dir,
                slug=f"wt-{chat_uuid[:8]}",
                branch_prefix="suzent",
            )
            if wt_err or wt_info is None:
                return JSONResponse(
                    {"error": wt_err or "Failed to create worktree"}, status_code=400
                )
            working_directory = wt_info.worktree_path
            if isinstance(config, dict):
                config["isolation"] = "worktree"
                config["worktree_path"] = wt_info.worktree_path
                config["worktree_branch"] = wt_info.branch
                config["worktree_repo_root"] = wt_info.repo_root
                config["worktree_base_commit"] = wt_info.base_commit
                config["worktree_created_at"] = wt_info.created_at
                if config.get("runtime") == "acp":
                    config["acp_cwd"] = wt_info.worktree_path

        # Creating a chat waits for SQLite's write lock and fsyncs its log, which
        # can take seconds while a turn is writing; off the loop, that wait no
        # longer stalls every other request and stream.
        chat_id = await asyncio.to_thread(
            db.create_chat,
            title,
            config,
            messages,
            chat_id=requested_id,
            working_directory=working_directory,
            project_id=project_id,
        )

        if instructions is not None:
            hb_path = db.get_project_dir(chat_id) / "heartbeat.md"
            try:
                hb_path.parent.mkdir(parents=True, exist_ok=True)
                hb_path.write_text(instructions, encoding="utf-8")
            except Exception as e:
                logger.error(f"Failed to write initial heartbeat.md: {e}")

        chat = await asyncio.to_thread(db.get_chat, chat_id)
        if not chat:
            return JSONResponse({"error": "Failed to create chat"}, status_code=500)

        response_chat = chat.model_dump(
            mode="json", by_alias=True, exclude={"agent_state"}
        )
        response_chat["projectId"] = await asyncio.to_thread(
            db.get_chat_project_id, chat_id
        )
        if instructions is not None:
            if "config" not in response_chat:
                response_chat["config"] = {}
            response_chat["config"]["heartbeat_instructions"] = instructions

        return JSONResponse(response_chat, status_code=201)
    except Exception as e:
        logger.error(f"Error in create_chat: {e}")
        traceback.print_exc()
        return JSONResponse({"error": str(e)}, status_code=500)


class ChatFlagsUpdate(BaseModel):
    pinned: StrictBool | None = None
    archived: StrictBool | None = None


async def update_chat(request: Request) -> Response:
    """Update an existing chat."""
    try:
        chat_id = request.path_params["chat_id"]
        data = await request.json()

        title = data.get("title")
        config = data.get("config")
        messages = data.get("messages")

        instructions = None
        if isinstance(config, dict) and "heartbeat_instructions" in config:
            instructions = config.pop("heartbeat_instructions")

        try:
            flags = ChatFlagsUpdate.model_validate(data)
        except ValidationError:
            return JSONResponse(
                {"error": "'pinned' and 'archived' must be booleans"}, status_code=400
            )

        minimal = request.headers.get("prefer", "").strip().lower() == "return=minimal"

        def apply() -> Response:
            db = get_database()
            updated_config = config
            renamed = isinstance(title, str) and bool(title.strip())
            if isinstance(updated_config, dict):
                # Frontend config snapshots must not overwrite or resurrect
                # server-owned title provenance; only explicit renames set it.
                updated_config = dict(updated_config)
                updated_config.pop("title_source", None)
                updated_config.pop("auto_title", None)
                if renamed:
                    updated_config["title_source"] = "user"

            success = db.update_chat(
                chat_id,
                title=title,
                config=updated_config,
                messages=messages,
                pinned=flags.pinned,
                archived=flags.archived,
            )
            if not success:
                return JSONResponse({"error": "Chat not found"}, status_code=404)

            if renamed and not isinstance(updated_config, dict):
                db.merge_chat_config(chat_id, {"title_source": "user"})

            if instructions is not None:
                hb_path = get_database().get_project_dir(chat_id) / "heartbeat.md"
                try:
                    hb_path.parent.mkdir(parents=True, exist_ok=True)
                    hb_path.write_text(instructions, encoding="utf-8")
                except Exception as e:
                    logger.error(f"Failed to write heartbeat.md during update: {e}")

            if minimal:
                return Response(
                    status_code=204, headers={"Preference-Applied": "return=minimal"}
                )

            if title is None and config is None and messages is None:
                # Echoing the whole conversation back for a pin or archive
                # cost seconds and megabytes on a long chat.
                result: dict[str, Any] = {"ok": True, "chat_id": chat_id}
                if flags.pinned is not None:
                    result["pinned"] = flags.pinned
                if flags.archived is not None:
                    result["archived"] = flags.archived
                    if flags.archived:
                        result["pinned"] = False
                return JSONResponse(result)

            chat = db.get_chat(chat_id)
            if not chat:
                return JSONResponse(
                    {"error": "Failed to retrieve updated chat"}, status_code=500
                )

            response_chat = chat.model_dump(
                mode="json", by_alias=True, exclude={"agent_state"}
            )

            hb_path = get_database().get_project_dir(chat_id) / "heartbeat.md"
            if hb_path.exists():
                try:
                    if "config" not in response_chat:
                        response_chat["config"] = {}
                    response_chat["config"]["heartbeat_instructions"] = (
                        hb_path.read_text(encoding="utf-8")
                    )
                except Exception:
                    pass

            return JSONResponse(response_chat)

        # SQLite work on the event loop stalls every chat stream in flight.
        response = await asyncio.to_thread(apply)
        if flags.archived is not None and response.status_code < 400:
            from suzent.core.chat_status import notify_chat_status_changed

            notify_chat_status_changed(chat_id)
            if flags.archived is True:
                from suzent.core.worktree_manager import cleanup_chat_worktree_if_safe

                _schedule_worktree_cleanup(
                    cleanup_chat_worktree_if_safe(chat_id, reason="archive")
                )
        return response
    except Exception as e:
        logger.error(f"Error in update_chat: {e}")
        traceback.print_exc()
        return JSONResponse({"error": str(e)}, status_code=500)


async def delete_chat(request: Request) -> JSONResponse:
    """Delete a chat. Pass ?cascade=true to also delete subagent children."""
    try:
        chat_id = request.path_params["chat_id"]
        cascade = request.query_params.get("cascade", "false").lower() == "true"
        db = get_database()

        def apply() -> tuple[
            bool, list[str], list[tuple[str, dict[str, Any], str | None]]
        ]:
            # Collect subagent child IDs and worktree metadata before deletion.
            child_ids = (
                db.get_subagent_chat_ids_for_parent_chat(chat_id) if cascade else []
            )
            worktree_targets: list[tuple[str, dict[str, Any], str | None]] = []
            for target_id in (chat_id, *child_ids):
                existing = db.get_chat(
                    target_id, include_agent_state=False, copy_messages=False
                )
                if existing is not None:
                    worktree_targets.append(
                        (
                            target_id,
                            dict(existing.config or {}),
                            existing.working_directory,
                        )
                    )
            return (
                db.delete_chat(chat_id, cascade_subagents=cascade),
                child_ids,
                worktree_targets,
            )

        # SQLite work on the event loop stalls every chat stream in flight.
        success, child_ids, worktree_targets = await asyncio.to_thread(apply)
        if not success:
            return JSONResponse({"error": "Chat not found"}, status_code=404)

        from suzent.agent_manager import clear_suppressed_tools
        from suzent.core.chat_status import notify_chat_status_changed
        from suzent.core.worktree_manager import cleanup_chat_worktree_if_safe
        from suzent.tools.shell import cleanup_shell_session

        cleanup_shell_session(chat_id)
        clear_suppressed_tools(chat_id)
        notify_chat_status_changed(chat_id)
        try:
            from suzent.acp import get_acp_manager

            await get_acp_manager().close(chat_id)
        except Exception:
            pass
        for child_id in child_ids:
            cleanup_shell_session(child_id)
            clear_suppressed_tools(child_id)
        for target_id, target_cfg, target_wd in worktree_targets:
            _schedule_worktree_cleanup(
                cleanup_chat_worktree_if_safe(
                    target_id,
                    config=target_cfg,
                    working_directory=target_wd,
                    reason="delete",
                    chat_deleted=True,
                )
            )
        return JSONResponse(
            {
                "message": "Chat deleted successfully",
                "deleted_subagents": len(child_ids),
            }
        )
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


async def start_chat_trace(request: Request) -> JSONResponse:
    """Record what the chat's runs do from now on (see ``suzent run --atif``)."""
    from suzent.core import run_trace

    run_trace.start(request.path_params["chat_id"])
    return JSONResponse({"success": True})


async def get_chat_trace(request: Request) -> JSONResponse:
    """The recorded messages of a traced chat and its sub-agents."""
    from suzent.core import run_trace
    from suzent.version import get_backend_version

    chats = await asyncio.to_thread(run_trace.export, request.path_params["chat_id"])
    if chats is None:
        return JSONResponse({"error": "This chat is not traced"}, status_code=404)
    return JSONResponse({"version": get_backend_version(), "chats": chats})


async def mark_chat_read(request: Request) -> JSONResponse:
    """POST /chats/{chat_id}/mark-read — reset unread counter for a chat."""
    try:
        chat_id = request.path_params["chat_id"]
        await asyncio.to_thread(get_database().mark_chat_read, chat_id)
        return JSONResponse({"ok": True})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


_PUBLIC_PERMISSION_MODES = {"default", "auto", "full_access"}
_LEGACY_PERMISSION_MODES = {"accept_edits", "plan", "strict_readonly"}
_PERMISSION_MODES = _PUBLIC_PERMISSION_MODES | _LEGACY_PERMISSION_MODES
_SETTABLE_PERMISSION_MODES = _PUBLIC_PERMISSION_MODES | {"plan"}


def _public_permission_mode(mode: str) -> str:
    return mode if mode in _PUBLIC_PERMISSION_MODES else "default"


async def get_permission_mode(request: Request) -> JSONResponse:
    chat_id = request.path_params["chat_id"]
    chat_config = await asyncio.to_thread(get_database().get_chat_config, chat_id)
    if chat_config is None:
        return JSONResponse({"error": "Chat not found"}, status_code=404)
    mode = str(chat_config.get("permission_mode") or "default")
    pre_plan_mode = str(chat_config.get("pre_plan_permission_mode") or "")
    mode = _public_permission_mode(mode)
    if pre_plan_mode not in _PERMISSION_MODES or pre_plan_mode == "plan":
        pre_plan_mode = ""
    elif pre_plan_mode:
        pre_plan_mode = _public_permission_mode(pre_plan_mode)
    return JSONResponse(
        {
            "mode": mode,
            "prePlanMode": pre_plan_mode or None,
            "availableModes": [
                "default",
                "auto",
                "full_access",
            ],
            "autoModeAvailable": True,
            "unavailableReasons": {},
        }
    )


async def set_permission_mode(request: Request) -> JSONResponse:
    chat_id = request.path_params["chat_id"]
    data = await request.json()
    mode = str(data.get("mode") or "").strip().lower()
    restore_previous = bool(data.get("restorePrevious"))
    db = get_database()
    chat_config = await asyncio.to_thread(db.get_chat_config, chat_id)
    if chat_config is None:
        return JSONResponse({"error": "Chat not found"}, status_code=404)

    current_mode = str(chat_config.get("permission_mode") or "default")
    pre_plan_mode = str(chat_config.get("pre_plan_permission_mode") or "")
    if restore_previous:
        if current_mode != "plan":
            return JSONResponse(
                {"error": "Previous mode can only be restored from Plan mode"},
                status_code=409,
            )
        mode = (
            pre_plan_mode
            if pre_plan_mode in _PERMISSION_MODES and pre_plan_mode != "plan"
            else "default"
        )

    accepted_modes = (
        _PERMISSION_MODES if restore_previous else _SETTABLE_PERMISSION_MODES
    )
    if mode not in accepted_modes:
        return JSONResponse(
            {
                "error": "Invalid permission mode",
                "validModes": sorted(_PUBLIC_PERMISSION_MODES),
            },
            status_code=400,
        )
    updates: dict[str, str | None] = {"permission_mode": mode}
    if mode == "plan" and current_mode != "plan":
        updates["pre_plan_permission_mode"] = (
            current_mode if current_mode in _PERMISSION_MODES else "default"
        )
    elif current_mode == "plan" and mode != "plan":
        updates["pre_plan_permission_mode"] = None
    await asyncio.to_thread(db.merge_chat_config, chat_id, updates)

    # Make the chosen mode the baseline for new chats. `plan` is intentionally
    # excluded: it is a transient per-task state (the code stashes the prior
    # mode to restore on exit), so entering it must not hijack the default. The
    # plan->restore transition is likewise skipped.
    if mode != "plan" and not restore_previous:
        try:
            from suzent.config import PROJECT_DIR, USER_CONFIG_DIR
            from suzent.permissions.loader import persist_default_permission_mode

            await asyncio.to_thread(
                persist_default_permission_mode,
                PROJECT_DIR,
                logger,
                mode,
                user_config_dir=USER_CONFIG_DIR,
            )
            CONFIG.default_permission_mode = mode
        except Exception as exc:
            logger.warning("Failed to persist default permission mode: {}", exc)

    return await get_permission_mode(request)


async def steer_chat(request: Request) -> StreamingResponse:
    """
    Interrupt the current agent run and redirect with a new message.

    POST /chat/steer
    {
      "chat_id": "...",
      "message": "Use Python instead",
      "config": {}           // optional
    }
    Returns SSE stream (same format as /chat).
    """
    try:
        data = await request.json()
        chat_id = data.get("chat_id")
        message = data.get("message", "").strip()
        config = data.get("config", {})

        if not chat_id:
            return JSONResponse({"error": "chat_id is required"}, status_code=400)
        if not message:
            return JSONResponse({"error": "message is required"}, status_code=400)

        from suzent.core.chat_processor import ChatProcessor
        from suzent.agent_manager import build_agent_config

        processor = ChatProcessor()
        config_override = build_agent_config(
            config, require_social_tool=False, from_client=True
        )
        effective_runtime = await asyncio.to_thread(
            _resolve_chat_runtime, chat_id, config
        )

        if effective_runtime == "acp":
            from suzent.acp.runtime import stream_acp_steer

            generator = stream_acp_steer(
                chat_id, message, {**config, **config_override}
            )
        else:
            generator = processor.process_steer(
                chat_id=chat_id,
                user_id=CONFIG.user_id,
                steer_message=message,
                config_override=config_override,
            )

        return StreamingResponse(
            generator,
            media_type="text/event-stream",
            headers={
                "Content-Type": "text/event-stream",
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    except Exception as e:
        logger.error(f"Error handling steer request: {e}")
        return JSONResponse(status_code=500, content={"error": str(e)})
