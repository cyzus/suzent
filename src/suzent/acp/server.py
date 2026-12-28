"""Serve Suzent itself as an Agent Client Protocol (ACP) agent over stdio.

Suzent already speaks ACP as a *client*: ``suzent.acp.client`` drives Claude
Code, Codex, and friends as subagents. This module is the other direction. It
turns Suzent into an ACP **agent**, so any ACP client — Zed, enoxian, an editor
that implements the protocol — can drive the local geist inside its own
workspace::

    client -> agent:  initialize
    client -> agent:  session/new       (cwd = the client's workspace)
    client -> agent:  session/prompt
    agent  -> client: session/update    (message chunks, thoughts, tool calls)
    client -> agent:  session/cancel

The process is a translator, not a second agent. Every turn runs on the
already-running Suzent backend over the loopback API, so an ACP session is a
real chat: it shows up in the desktop UI, shares the same memory, skills, model
config, and permission rules, and one process stays the owner of the database.

The client's ``cwd`` is bound to the session as a sandbox volume mounted at
``/mnt/workspace``, so file tools act on the client's real workspace instead of
a private project directory — which is also what makes an ACP client's own
change tracking see the edits.

See <https://agentclientprotocol.com/protocol/schema>.
"""

from __future__ import annotations

import asyncio
import json
import sys
import uuid
from collections.abc import AsyncIterator, Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from suzent.core.citation_codec import (
    CitationStreamRenderer,
    collect_citation_sources_by_id,
    render_citations_plain_text,
)
from suzent.core.chat_source import ACP_SESSION_KEY, SOURCE_KEY, acp_source
from suzent.core.prompt_row import display_name
from suzent.logger import get_logger

logger = get_logger(__name__)

# The ACP major version this agent implements.
PROTOCOL_VERSION = 1

# Where the client's workspace is mounted for the agent's file tools. Sandbox
# mode needs a container path; host mode uses the real cwd (see _session_config).
WORKSPACE_MOUNT = "/mnt/workspace"

# Chat config key marking a chat as owned by this surface. session/load refuses
# anything else, so a client cannot address an arbitrary local conversation by
# guessing an id.
SESSION_MARKER = ACP_SESSION_KEY

# JSON-RPC 2.0 error codes.
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603
AUTH_REQUIRED = -32000
TERMINAL_AUTH_ID = "suzent-terminal"
AGENT_AUTH_ID = "suzent-pair"

# `_meta` keys on session/prompt under which a client relaying someone else's
# words names them: {"author": ..., "via": ...}. ACP leaves _meta to extensions
# namespaced by the producer's domain, so each relaying client is listed here.
ORIGIN_META_KEYS = ("com.enoxian/origin",)

# Suzent tool name -> ACP tool-call kind. Anything unlisted is "other", which is
# what a client renders for a tool it has no special affordance for.
_TOOL_KINDS: dict[str, str] = {
    "read_file": "read",
    "glob_search": "search",
    "grep_search": "search",
    "session_search": "search",
    "memory_search": "search",
    "write_file": "edit",
    "edit_file": "edit",
    "run_command": "execute",
    "start_command": "execute",
    "check_command": "execute",
    "stop_command": "execute",
    "skill_execute": "execute",
    "web_search": "fetch",
    "webpage_fetch": "fetch",
    "browser_action": "fetch",
}


def _new_session_id() -> str:
    """The id of a new session and of the chat its first prompt creates."""
    return str(uuid.uuid4())


def tool_kind(tool_name: str) -> str:
    """Return the ACP tool-call kind for a Suzent tool name."""
    return _TOOL_KINDS.get(tool_name, "other")


class ACPServerError(Exception):
    """A failure to report to the client as a JSON-RPC error."""

    def __init__(self, message: str, code: int = INTERNAL_ERROR):
        super().__init__(message)
        self.code = code


# ── Backend ───────────────────────────────────────────────────────────────────


class SuzentBackend:
    """The loopback backend surface one ACP session needs.

    Thin on purpose: the ACP layer should own protocol translation and nothing
    else, and every call here is a request to the running daemon.
    """

    def __init__(self, base_url: str | None = None):
        from suzent.client.api import SuzentAsyncClient

        self._client = SuzentAsyncClient(base_url)

    @property
    def base_url(self) -> str:
        return self._client.base_url

    async def sandbox_enabled(self) -> bool:
        """Whether turns execute in the Docker sandbox rather than on the host."""
        data = await self._client.config.get()
        preference = (data.get("userPreferences") or {}).get("sandbox_enabled")
        if isinstance(preference, bool):
            return preference
        return bool(data.get("sandboxEnabled"))

    async def verify_token(self, token: str) -> str | None:
        import httpx
        from suzent.client.base import ClientError, ServerUnavailableError

        try:
            data = await self._client.post(
                "/acp/auth/verify", headers={"Authorization": f"Bearer {token}"}
            )
        except ServerUnavailableError as exc:
            raise ACPServerError(
                "Cannot connect to Suzent server. Start Suzent (or run `suzent serve`) and try again.",
                INTERNAL_ERROR,
            ) from exc
        except httpx.TimeoutException as exc:
            raise ACPServerError(
                "Timed out connecting to Suzent server. Start Suzent (or run `suzent serve`) and try again.",
                INTERNAL_ERROR,
            ) from exc
        except (ClientError, httpx.HTTPError):
            return None
        if (
            isinstance(data, dict)
            and data.get("authenticated") is True
            and isinstance(data.get("grant_id"), str)
        ):
            return data["grant_id"] or None
        return None

    async def create_chat(
        self, title: str, config: dict[str, Any], chat_id: str | None = None
    ) -> str:
        payload: dict[str, Any] = {"title": title, "config": config, "messages": []}
        if chat_id:
            payload["id"] = chat_id
        chat = await self._client.chat.create_chat(payload)
        chat_id = str(chat.get("id") or "")
        if not chat_id:
            raise ACPServerError("the backend returned a chat without an id")
        return chat_id

    async def get_chat(self, chat_id: str) -> dict[str, Any] | None:
        import httpx
        from suzent.client.base import ClientError, ServerUnavailableError

        try:
            return await self._client.chat.get_chat(chat_id)
        except ServerUnavailableError as exc:
            raise ACPServerError(
                "Cannot connect to Suzent server. Start Suzent (or run `suzent serve`) and try again.",
                INTERNAL_ERROR,
            ) from exc
        except httpx.TimeoutException as exc:
            raise ACPServerError(
                "Timed out connecting to Suzent server. Start Suzent (or run `suzent serve`) and try again.",
                INTERNAL_ERROR,
            ) from exc
        except ClientError as exc:
            logger.debug(f"[acp-server] chat {chat_id} unavailable: {exc}")
            return None

    def stream_turn(self, payload: dict[str, Any]) -> AsyncIterator[bytes]:
        # No read timeout: a turn is as long as the model needs, and the client
        # cancels through session/cancel rather than by us giving up.
        return self._client.chat.stream_message(payload, timeout=None)

    async def stop_turn(self, chat_id: str) -> None:
        from suzent.client.base import ClientError

        try:
            await self._client.chat.stop(chat_id, "cancelled by the ACP client")
        except ClientError as exc:
            # A finished stream has nothing to stop; that is not an error here.
            logger.debug(f"[acp-server] stop for {chat_id} was a no-op: {exc}")

    async def aclose(self) -> None:
        await self._client.aclose()


# ── Turn translation ──────────────────────────────────────────────────────────


@dataclass
class Update:
    """A ``session/update`` payload to forward to the client."""

    payload: dict[str, Any]


@dataclass
class Approval:
    """The backend suspended the turn awaiting a tool-call decision."""

    info: dict[str, Any]


@dataclass
class TurnError:
    """The backend reported the turn as failed."""

    message: str


TurnItem = Update | Approval | TurnError


def _text_block(text: str) -> dict[str, Any]:
    return {"type": "text", "text": text}


def _stringify(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, default=str)


class TurnTranslator:
    """Translate one Suzent AG-UI SSE turn into ACP session updates.

    Stateful across chunks: SSE frames arrive split at arbitrary byte
    boundaries, and tool-call arguments stream in as deltas that only become a
    ``rawInput`` once the call is closed.
    """

    def __init__(self, citations: CitationStreamRenderer | None = None) -> None:
        self._citations = (
            citations if citations is not None else CitationStreamRenderer()
        )
        self._buffer = ""
        self._tool_args: dict[str, str] = {}
        self._announced: set[str] = set()

    def feed(self, chunk: bytes | str) -> Iterator[TurnItem]:
        text = chunk if isinstance(chunk, str) else chunk.decode("utf-8", "replace")
        self._buffer += text
        while "\n\n" in self._buffer:
            block, self._buffer = self._buffer.split("\n\n", 1)
            for line in block.splitlines():
                if not line.startswith("data: "):
                    continue
                raw = line[6:].strip()
                if not raw or raw == "[DONE]":
                    continue
                try:
                    event = json.loads(raw)
                except ValueError:
                    logger.debug(f"[acp-server] unparseable SSE payload: {raw[:120]}")
                    continue
                if isinstance(event, dict):
                    yield from self._unwrap(event)

    def _unwrap(self, frame: dict[str, Any]) -> Iterator[TurnItem]:
        """Translate the turn events inside one recoverable-stream frame.

        Turns run on the recoverable stream so the desktop can watch them, and
        that stream wraps every event: a snapshot of the run so far first, then
        one envelope per event, then an end marker carrying nothing to show.
        """
        match frame.get("type"):
            case "STREAM_SNAPSHOT":
                for event in frame.get("events") or []:
                    if isinstance(event, dict):
                        yield from self._translate(event)
            case "STREAM_EVENT":
                event = frame.get("event")
                if isinstance(event, dict):
                    yield from self._translate(event)
            case "STREAM_END":
                return
            case _:
                yield from self._translate(frame)

    def finish(self) -> Iterator[Update]:
        """Append portable source references after all stream events arrive."""
        if delta := self._citations.finish():
            yield Update(
                {
                    "sessionUpdate": "agent_message_chunk",
                    "content": _text_block(delta),
                }
            )

    def _translate(self, event: dict[str, Any]) -> Iterator[TurnItem]:
        kind = str(event.get("type") or "")

        if kind == "TEXT_MESSAGE_CONTENT":
            if delta := self._citations.feed(str(event.get("delta") or "")):
                yield Update(
                    {
                        "sessionUpdate": "agent_message_chunk",
                        "content": _text_block(delta),
                    }
                )

        # ag-ui-protocol 0.1.13 renamed the thinking family to REASONING_*, so
        # an ACP client sees this agent's thoughts only if both are translated.
        elif kind in {
            "THINKING_TEXT_MESSAGE_CONTENT",
            "REASONING_MESSAGE_CONTENT",
            "REASONING_MESSAGE_CHUNK",
        }:
            if delta := str(event.get("delta") or ""):
                yield Update(
                    {
                        "sessionUpdate": "agent_thought_chunk",
                        "content": _text_block(delta),
                    }
                )

        elif kind == "TOOL_CALL_START":
            tool_call_id = str(event.get("toolCallId") or "")
            if not tool_call_id:
                return
            name = str(event.get("toolCallName") or "tool")
            self._tool_args[tool_call_id] = ""
            if tool_call_id in self._announced:
                # Resuming after an approval replays the start for a call the
                # client already knows about — that is an update, not a new call.
                yield Update(
                    {
                        "sessionUpdate": "tool_call_update",
                        "toolCallId": tool_call_id,
                        "status": "in_progress",
                    }
                )
            else:
                self._announced.add(tool_call_id)
                yield Update(
                    {
                        "sessionUpdate": "tool_call",
                        "toolCallId": tool_call_id,
                        "title": name,
                        "kind": tool_kind(name),
                        "status": "in_progress",
                    }
                )

        elif kind == "TOOL_CALL_ARGS":
            tool_call_id = str(event.get("toolCallId") or "")
            if tool_call_id:
                self._tool_args[tool_call_id] = self._tool_args.get(
                    tool_call_id, ""
                ) + str(event.get("delta") or "")

        elif kind == "TOOL_CALL_END":
            tool_call_id = str(event.get("toolCallId") or "")
            arguments = self._decode_args(tool_call_id)
            if tool_call_id and arguments is not None:
                yield Update(
                    {
                        "sessionUpdate": "tool_call_update",
                        "toolCallId": tool_call_id,
                        "rawInput": arguments,
                    }
                )

        elif kind == "TOOL_CALL_RESULT":
            tool_call_id = str(event.get("toolCallId") or "")
            if not tool_call_id:
                return
            output = _stringify(
                event.get("content")
                if event.get("content") is not None
                else event.get("output")
            )
            update: dict[str, Any] = {
                "sessionUpdate": "tool_call_update",
                "toolCallId": tool_call_id,
                "status": "completed",
            }
            if output:
                update["content"] = [
                    {"type": "content", "content": _text_block(output)}
                ]
            yield Update(update)

        elif kind in ("CUSTOM", "CUSTOM_EVENT"):
            yield from self._translate_custom(event)

        elif kind == "RUN_ERROR":
            yield TurnError(str(event.get("message") or "the turn failed"))

    def _translate_custom(self, event: dict[str, Any]) -> Iterator[TurnItem]:
        name = event.get("name")
        value = event.get("value")
        if not name and isinstance(event.get("custom"), dict):
            custom = event["custom"]
            name = custom.get("name")
            value = custom.get("value")
        if name == "citation_sources" and isinstance(value, dict):
            sources = value.get("sources")
            if isinstance(sources, list):
                self._citations.add_sources(
                    source for source in sources if isinstance(source, dict)
                )
        elif name == "tool_approval_request" and isinstance(value, dict):
            yield Approval(value)

    def _decode_args(self, tool_call_id: str) -> dict[str, Any] | None:
        raw = self._tool_args.get(tool_call_id, "").strip()
        if not raw:
            return None
        try:
            parsed = json.loads(raw)
        except ValueError:
            return None
        return parsed if isinstance(parsed, dict) else None


# ── Sessions ──────────────────────────────────────────────────────────────────


@dataclass
class Session:
    """One ACP session, backed by a Suzent chat."""

    chat_id: str
    cwd: str
    config: dict[str, Any]
    # A new session's chat is created on its first prompt: clients open a
    # session as soon as their agent panel shows, often without ever prompting.
    created: bool = True
    running: bool = False
    cancelled: bool = False
    seen_tool_calls: set[str] = field(default_factory=set)
    # Chat-wide citation sources accumulated across turns (and restored on
    # session/load) so later turns citing an earlier turn's t{turn}_src_n id
    # resolve to its real title/URL instead of being dropped.
    citation_sources: dict[str, dict[str, Any]] = field(default_factory=dict)


class ACPAgentServer:
    """Dispatch ACP JSON-RPC messages against a Suzent backend.

    Transport-free by design: ``dispatch`` takes decoded messages and ``send``
    delivers them, so the stdio loop in :func:`serve_stdio` is a thin shell and
    the protocol is testable without a subprocess.
    """

    def __init__(
        self,
        backend: SuzentBackend,
        send: Any,
        *,
        permission_mode: str = "auto",
        require_auth: bool = False,
        token_loader: Callable[[str], str] | None = None,
    ):
        self._backend = backend
        self._send = send
        self._permission_mode = (
            "full_access" if permission_mode == "full_access" else "auto"
        )
        self._require_auth = require_auth
        self._token_loader = token_loader
        self._token = ""
        self._grant_id = ""
        self._client_name = "ACP client"
        self._sessions: dict[str, Session] = {}
        self._tasks: set[asyncio.Task] = set()
        self._client_capabilities: dict[str, Any] = {}
        self._sandbox: bool | None = None

    # ── inbound ──────────────────────────────────────────────────────────────

    async def dispatch(self, message: dict[str, Any]) -> None:
        """Handle one decoded JSON-RPC message from the client."""
        method = message.get("method")
        if method is None:
            return

        params = message.get("params")
        params = params if isinstance(params, dict) else {}
        message_id = message.get("id")

        if message_id is None:
            await self._notification(str(method), params)
            return

        # A prompt turn runs for minutes and must not block the read loop —
        # session/cancel arrives on the same connection while it is in flight.
        if method == "session/prompt":
            self._spawn(self._prompt(message_id, params))
            return

        try:
            result = await self._request(str(method), params)
        except ACPServerError as exc:
            await self._error(message_id, exc.code, str(exc))
        except Exception as exc:  # noqa: BLE001 — protocol must not die on one call
            logger.error(f"[acp-server] {method} failed: {exc}")
            await self._error(
                message_id, INTERNAL_ERROR, f"{type(exc).__name__}: {exc}"
            )
        else:
            await self._reply(message_id, result)

    async def _request(self, method: str, params: dict[str, Any]) -> Any:
        match method:
            case "initialize":
                return await self._initialize(params)
            case "authenticate":
                if self._require_auth:
                    await self._authenticate(params)
                return {}
            case "session/new":
                return await self._new_session(params)
            case "session/load":
                return await self._load_session(params)
            case _:
                raise ACPServerError(f"unknown method '{method}'", METHOD_NOT_FOUND)

    async def _notification(self, method: str, params: dict[str, Any]) -> None:
        if method == "session/cancel":
            session = self._sessions.get(str(params.get("sessionId") or ""))
            if session and session.running:
                try:
                    await self._authorize(session)
                except ACPServerError:
                    return
                session.cancelled = True
                await self._backend.stop_turn(session.chat_id)
            return
        logger.debug(f"[acp-server] ignoring notification '{method}'")

    async def _initialize(self, params: dict[str, Any]) -> dict[str, Any]:
        capabilities = params.get("clientCapabilities")
        self._client_capabilities = (
            capabilities if isinstance(capabilities, dict) else {}
        )
        info = params.get("clientInfo") or {}
        client_name = display_name(
            info.get("name") if isinstance(info, dict) else None, "ACP client"
        )
        if self._require_auth and self._token_loader:
            self._token = self._token_loader(client_name)
        self._client_name = client_name
        auth_capabilities = self._client_capabilities.get("auth") or {}
        terminal = (
            isinstance(auth_capabilities, dict)
            and auth_capabilities.get("terminal") is True
        )
        return {
            "protocolVersion": PROTOCOL_VERSION,
            "agentCapabilities": {
                # A session id is a chat id, so resuming is just addressing the
                # same conversation again.
                "loadSession": True,
                "promptCapabilities": {
                    "image": False,
                    "audio": False,
                    "embeddedContext": True,
                },
            },
            "authMethods": (
                (
                    [
                        {
                            "id": TERMINAL_AUTH_ID,
                            "type": "terminal",
                            "name": "Pair in a terminal",
                            "description": "Shows a pairing code in a terminal and opens a Suzent approval page in your browser.",
                            "args": ["--login", "--client-name", client_name],
                        }
                    ]
                    if terminal
                    else []
                )
                + [
                    {
                        "id": AGENT_AUTH_ID,
                        "name": "Approve in your browser",
                        "description": "Opens a Suzent approval page in your browser. You can also approve it in Settings → External Agents → Editor connections.",
                    }
                ]
            )
            if self._require_auth
            else [],
            "agentInfo": {"name": "suzent", "version": _version()},
        }

    async def _authenticate(self, params: dict[str, Any]) -> None:
        if any(session.running for session in self._sessions.values()):
            raise ACPServerError(
                "Finish or cancel the active turn before signing in", INVALID_REQUEST
            )
        if params.get("methodId") != AGENT_AUTH_ID:
            raise ACPServerError(
                "Unknown protocol-driven authentication method; terminal login runs separately",
                INVALID_PARAMS,
            )
        from suzent.acp.login import terminal_login

        if self._token_loader:
            self._token = self._token_loader(self._client_name)
        if self._token and await self._backend.verify_token(self._token):
            return
        result = await terminal_login(
            self._backend.base_url,
            self._client_name,
            report=lambda message: print(message, file=sys.stderr),
        )
        if result or not self._token_loader:
            raise ACPServerError("Suzent pairing was not completed", AUTH_REQUIRED)
        self._token = self._token_loader(self._client_name)
        await self._authorize()

    async def _authorize(self, session: Session | None = None) -> None:
        if not self._require_auth:
            return
        grant_id = (
            await self._backend.verify_token(self._token) if self._token else None
        )
        if not grant_id:
            raise ACPServerError(
                "Suzent authorization required. Sign in from your editor and approve the request in your browser or in Settings → External Agents.",
                AUTH_REQUIRED,
            )
        if (
            session is not None
            and (session.config.get(SESSION_MARKER) or {}).get("grant_id") != grant_id
        ):
            raise ACPServerError(
                "This authorization cannot access the requested session", AUTH_REQUIRED
            )
        self._grant_id = grant_id

    async def _new_session(self, params: dict[str, Any]) -> dict[str, Any]:
        await self._authorize()
        cwd = self._require_cwd(params)
        config = await self._session_config(cwd)
        chat_id = _new_session_id()
        self._sessions[chat_id] = Session(
            chat_id=chat_id, cwd=cwd, config=config, created=False
        )
        logger.info(f"[acp-server] session {chat_id} opened (cwd={cwd})")
        return {"sessionId": chat_id}

    async def _load_session(self, params: dict[str, Any]) -> None:
        await self._authorize()
        session_id = str(params.get("sessionId") or "")
        if not session_id:
            raise ACPServerError("session/load requires a sessionId", INVALID_PARAMS)
        opened = self._sessions.get(session_id)
        if opened is not None and not opened.created:
            # Opened in this process and never prompted: nothing to replay.
            return None
        chat = await self._backend.get_chat(session_id)
        if chat is None:
            raise ACPServerError(f"no such session '{session_id}'", INVALID_PARAMS)
        if not (chat.get("config") or {}).get(SESSION_MARKER):
            # Only conversations this surface created are ACP sessions. Local
            # chats belong to the user, not to whoever spawned this process.
            raise ACPServerError(
                f"'{session_id}' is not an ACP session", INVALID_PARAMS
            )

        if (
            self._require_auth
            and (chat["config"][SESSION_MARKER]).get("grant_id") != self._grant_id
        ):
            raise ACPServerError(
                "This authorization cannot access the requested session", AUTH_REQUIRED
            )

        cwd = self._require_cwd(params) if params.get("cwd") else ""
        stored = (chat.get("config") or {}).get(SESSION_MARKER) or {}
        cwd = cwd or str(stored.get("cwd") or "")
        config = await self._session_config(cwd) if cwd else dict(chat["config"])
        messages = chat.get("messages") or []
        self._sessions[session_id] = Session(
            chat_id=session_id,
            cwd=cwd,
            config=config,
            citation_sources=collect_citation_sources_by_id(messages),
        )

        for update in _history_updates(messages):
            await self._update(session_id, update)
        logger.info(f"[acp-server] session {session_id} loaded (cwd={cwd})")
        return None

    # ── the turn ─────────────────────────────────────────────────────────────

    async def _prompt(self, message_id: Any, params: dict[str, Any]) -> None:
        session_id = str(params.get("sessionId") or "")
        session = self._sessions.get(session_id)
        if session is None:
            await self._error(
                message_id, INVALID_PARAMS, f"no such session '{session_id}'"
            )
            return
        if session.running:
            await self._error(
                message_id, INVALID_REQUEST, "a turn is already running in this session"
            )
            return

        prompt = _prompt_parts(params.get("prompt"))
        if not prompt.text:
            await self._error(message_id, INVALID_PARAMS, "the prompt carries no text")
            return
        author = _prompt_author(params.get("_meta"))

        session.running = True
        session.cancelled = False
        try:
            if not session.created:
                await self._authorize(session)
                source, title = acp_source(
                    self._client_name, _prompt_origin(params.get("_meta")), session.cwd
                )
                await self._backend.create_chat(
                    title,
                    {**session.config, SOURCE_KEY: source.model_dump()},
                    session.chat_id,
                )
                session.created = True
                logger.info(f"[acp-server] session {session.chat_id} created")
            stop_reason = await self._run_authorized_turn(session, prompt, author)
        except ACPServerError as exc:
            await self._error(message_id, exc.code, str(exc))
        except Exception as exc:  # noqa: BLE001
            logger.error(f"[acp-server] turn failed in {session_id}: {exc}")
            await self._error(
                message_id, INTERNAL_ERROR, f"{type(exc).__name__}: {exc}"
            )
        else:
            await self._reply(message_id, {"stopReason": stop_reason})
        finally:
            session.running = False

    async def _run_authorized_turn(
        self, session: Session, prompt: PromptParts, author: dict[str, str]
    ) -> str:
        await self._authorize(session)
        if not self._require_auth:
            return await self._run_turn(session, prompt, author)

        async def watch() -> None:
            while True:
                await asyncio.sleep(1)
                await self._authorize(session)

        turn = asyncio.create_task(self._run_turn(session, prompt, author))
        watcher = asyncio.create_task(watch())
        try:
            await asyncio.wait([turn, watcher], return_when=asyncio.FIRST_COMPLETED)
            if watcher.done():
                await watcher
            return await turn
        finally:
            try:
                if not turn.done():
                    await self._backend.stop_turn(session.chat_id)
            finally:
                turn.cancel()
                watcher.cancel()
                await asyncio.gather(turn, watcher, return_exceptions=True)

    async def _run_turn(
        self, session: Session, prompt: PromptParts, author: dict[str, str]
    ) -> str:
        """Stream a headless turn, declining any legacy approval requests."""
        message = prompt.text
        resume_approvals: list[dict[str, Any]] = []
        failure: str | None = None
        citations = CitationStreamRenderer()
        citations.add_sources(session.citation_sources.values())

        try:
            while True:
                await self._authorize(session)
                # The recoverable protocol registers the turn as the chat's live
                # stream, which is what lets the desktop follow it, and the origin
                # has the prompt written to the transcript before the turn starts,
                # labelled with the client that sent it.
                payload: dict[str, Any] = {
                    "message": message,
                    "chat_id": session.chat_id,
                    "stream": True,
                    "config": {
                        **session.config,
                        "permission_mode": self._permission_mode,
                        "interaction_profile": "headless",
                    },
                    "protocol": 1,
                    "client_run_token": uuid.uuid4().hex,
                    "origin": {"kind": "acp", "client": self._client_name, **author},
                }
                if resume_approvals:
                    payload["resume_approvals"] = resume_approvals
                elif prompt.context:
                    payload["prompt_context"] = prompt.context

                translator = TurnTranslator(citations)
                pending: list[dict[str, Any]] = []
                async for chunk in self._backend.stream_turn(payload):
                    if session.cancelled:
                        break
                    for item in translator.feed(chunk):
                        match item:
                            case Update(payload=update):
                                await self._update(session.chat_id, update)
                            case Approval(info=info):
                                pending.append(info)
                            case TurnError(message=error):
                                failure = error

                if session.cancelled:
                    return "cancelled"
                if failure:
                    raise ACPServerError(failure)
                if not pending:
                    for item in translator.finish():
                        await self._update(session.chat_id, item.payload)
                    return "end_turn"

                resume_approvals = [
                    {
                        "request_id": request.get("approvalId")
                        or request.get("toolCallId"),
                        "tool_call_id": request.get("toolCallId")
                        or request.get("approvalId"),
                        "approved": False,
                        "feedback": "The ACP turn runs without human approval.",
                    }
                    for request in pending
                ]
                # Resuming carries decisions, not a new user message.
                message = ""
        finally:
            for source in citations.sources:
                source_id = str(source.get("id") or "")
                if source_id:
                    session.citation_sources[source_id] = source

    # ── config ───────────────────────────────────────────────────────────────

    def _require_cwd(self, params: dict[str, Any]) -> str:
        raw = str(params.get("cwd") or "")
        if not raw:
            raise ACPServerError("an absolute cwd is required", INVALID_PARAMS)
        path = Path(raw)
        if not path.is_absolute():
            raise ACPServerError(f"cwd '{raw}' is not absolute", INVALID_PARAMS)
        if not path.is_dir():
            raise ACPServerError(f"cwd '{raw}' is not a directory", INVALID_PARAMS)
        return str(path.resolve())

    async def _session_config(self, cwd: str) -> dict[str, Any]:
        """Build the per-turn config that binds a session to the client's cwd.

        Sent with every prompt, exactly as the desktop UI sends a chat's config
        on every turn, so a rebind on ``session/load`` takes effect immediately.
        """
        if self._sandbox is None:
            self._sandbox = await self._backend.sandbox_enabled()
        return {
            "sandbox_volumes": [f"{cwd}:{WORKSPACE_MOUNT}"],
            # Name the path the active execution mode can actually chdir into.
            "cwd": WORKSPACE_MOUNT if self._sandbox else cwd,
            "permission_mode": self._permission_mode,
            SESSION_MARKER: {
                "cwd": cwd,
                "mount": WORKSPACE_MOUNT,
                **({"grant_id": self._grant_id} if self._require_auth else {}),
            },
        }

    # ── outbound ─────────────────────────────────────────────────────────────

    async def _update(self, session_id: str, update: dict[str, Any]) -> None:
        await self._send(
            {
                "jsonrpc": "2.0",
                "method": "session/update",
                "params": {"sessionId": session_id, "update": update},
            }
        )

    async def _reply(self, message_id: Any, result: Any) -> None:
        await self._send({"jsonrpc": "2.0", "id": message_id, "result": result})

    async def _error(self, message_id: Any, code: int, message: str) -> None:
        await self._send(
            {
                "jsonrpc": "2.0",
                "id": message_id,
                "error": {"code": code, "message": message},
            }
        )

    def _spawn(self, coro: Any) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def drain(self) -> None:
        """Await in-flight turns so a closing client does not truncate one."""
        if self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)


# ── prompt and history helpers ────────────────────────────────────────────────


@dataclass
class PromptParts:
    """A prompt split by who each block is for.

    ``text`` is what the person wrote, shown in the transcript and sent to the
    model; ``context`` is what the client marked for the model alone.
    """

    text: str
    context: list[str] = field(default_factory=list)


def _model_only(block: dict[str, Any]) -> bool:
    """Whether a block's annotations address it to the model and not the user."""
    annotations = block.get("annotations")
    if not isinstance(annotations, dict):
        return False
    audience = annotations.get("audience")
    return isinstance(audience, list) and bool(audience) and "user" not in audience


def _block_text(block: Any) -> str:
    """The text one ACP content block contributes to a user message."""
    if isinstance(block, str):
        return block
    if not isinstance(block, dict):
        return ""
    match block.get("type"):
        case "text":
            return str(block.get("text") or "")
        case "resource_link":
            uri = str(block.get("uri") or block.get("name") or "")
            return f"@{uri}" if uri else ""
        case "resource":
            resource = block.get("resource")
            if not isinstance(resource, dict):
                return ""
            uri = str(resource.get("uri") or "")
            text = str(resource.get("text") or "")
            if text:
                return f"{uri}\n{text}" if uri else text
            return f"@{uri}" if uri else ""
        case _:
            # image/audio are not advertised in promptCapabilities, so a
            # client should not send them; note it rather than drop it.
            return f"[unsupported {block.get('type')} content]"


def _prompt_parts(blocks: Any) -> PromptParts:
    """Split ACP prompt content blocks into the person's message and background."""
    if isinstance(blocks, str):
        return PromptParts(blocks.strip())
    if not isinstance(blocks, list):
        return PromptParts("")

    shown: list[str] = []
    hidden: list[str] = []
    for block in blocks:
        text = _block_text(block)
        if not text.strip():
            continue
        if isinstance(block, dict) and _model_only(block):
            hidden.append(text.strip())
        else:
            shown.append(text)
    text = "\n\n".join(part for part in shown if part).strip()
    if not text:
        # Nothing addressed to the person: the background is the whole prompt,
        # and hiding it would leave an empty row for a turn that did run.
        return PromptParts("\n\n".join(hidden))
    return PromptParts(text, hidden)


def _prompt_origin(meta: Any) -> dict[str, Any]:
    """The origin a relaying client attached to a prompt's ``_meta``, if any."""
    if not isinstance(meta, dict):
        return {}
    for key in ORIGIN_META_KEYS:
        origin = meta.get(key)
        if isinstance(origin, dict):
            return origin
    return {}


def _prompt_author(meta: Any) -> dict[str, str]:
    """Who a relaying client says wrote the prompt, from its ``_meta`` origin."""
    if not isinstance(meta, dict):
        return {}
    for key in ORIGIN_META_KEYS:
        origin = meta.get(key)
        if not isinstance(origin, dict):
            continue
        author = display_name(origin.get("author"), "")
        if not author:
            continue
        via = display_name(origin.get("via"), "")
        return {"author": author, **({"via": via} if via else {})}
    return {}


def _history_updates(messages: list[Any]) -> Iterator[dict[str, Any]]:
    """Replay a chat transcript as ACP message-chunk updates."""
    sources = list(collect_citation_sources_by_id(messages).values())
    for message in messages:
        if not isinstance(message, dict):
            continue
        content = str(message.get("content") or "").strip()
        if not content:
            continue
        role = str(message.get("role") or "")
        if role == "user":
            yield {
                "sessionUpdate": "user_message_chunk",
                "content": _text_block(content),
            }
        elif role == "assistant":
            rendered = render_citations_plain_text(content, sources)
            if rendered:
                yield {
                    "sessionUpdate": "agent_message_chunk",
                    "content": _text_block(rendered),
                }


def _version() -> str:
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version("suzent")
    except PackageNotFoundError:
        return "0"


# ── stdio transport ───────────────────────────────────────────────────────────


def redirect_logs_to_stderr(level: str = "WARNING") -> None:
    """Keep stdout for protocol traffic only.

    Suzent's default loguru sink is stdout; one log line there would corrupt the
    JSON-RPC stream, so this must run before anything else can log.
    """
    from loguru import logger as loguru_logger

    import suzent.logger as suzent_logger

    loguru_logger.remove()
    loguru_logger.add(
        sys.stderr,
        level=level.upper(),
        format=suzent_logger.FILE_FORMAT,
        diagnose=False,
    )
    suzent_logger._logging_configured = True


async def serve_stdio(
    *,
    base_url: str | None = None,
    permission_mode: str = "auto",
    require_auth: bool = True,
) -> int:
    """Run the ACP agent over stdin/stdout until the client closes the pipe."""
    backend = SuzentBackend(base_url)
    from suzent.client.base import _is_loopback_url
    from suzent.acp.login import load_credential

    if require_auth and not _is_loopback_url(backend.base_url):
        await backend.aclose()
        print("ACP pairing requires a local Suzent backend", file=sys.stderr)
        return 1
    write_lock = asyncio.Lock()
    # ACP frames are UTF-8 whatever the locale. Text streams follow the
    # console code page on Windows, which cannot carry a non-Latin prompt in
    # or the "→" in a sign-in description out, so use the byte streams.
    stdin = sys.stdin.buffer
    stdout = sys.stdout.buffer

    async def send(message: dict[str, Any]) -> None:
        line = json.dumps(message, ensure_ascii=False, separators=(",", ":"))
        async with write_lock:
            stdout.write((line + "\n").encode("utf-8"))
            stdout.flush()

    server = ACPAgentServer(
        backend,
        send,
        permission_mode=permission_mode,
        require_auth=require_auth,
        token_loader=lambda name: load_credential(backend.base_url, name),
    )
    logger.info(f"[acp-server] serving ACP over stdio against {backend.base_url}")

    try:
        while True:
            # A thread read keeps this portable: connect_read_pipe on stdin is
            # unavailable on Windows' proactor loop.
            raw = await asyncio.to_thread(stdin.readline)
            if raw == b"":
                break
            line = raw.decode("utf-8", "replace").strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except ValueError:
                logger.warning(
                    f"[acp-server] unparseable line from client: {line[:120]}"
                )
                continue
            if isinstance(message, dict):
                await server.dispatch(message)
    finally:
        await server.drain()
        await backend.aclose()
    return 0
