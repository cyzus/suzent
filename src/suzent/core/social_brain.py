"""
Social Brain: The bridge between Social Channels and the Suzent Agent.
"""

import asyncio
import functools
import json
from datetime import datetime, timezone
import secrets
import string
import time
from typing import AsyncIterator, Awaitable, Callable, Optional, Dict

from suzent.logger import get_logger
from suzent.channels.manager import ChannelManager
from suzent.channels.base import MESSAGE_BREAK, UnifiedMessage
from suzent.channels.claims import claims
from suzent.config import CONFIG
from suzent.core.base_brain import BaseBrain, get_active
from suzent.core.approval_manager import PendingApprovalSession
from suzent.core.prompt_row import display_name, prewrite_prompt
from suzent.channels.session_binding import SHARED_DIRECT_KEY, sender_key
from suzent.core.citation_codec import (
    CitationStreamRenderer,
    collect_citation_sources,
)
from suzent.core.focal_agent import FOCAL_CHAT_ID, get_or_create_focal_chat
from suzent.core.stream_parser import (
    ApprovalRequest,
    StreamParser,
    TextChunk,
    ToolOutput,
)
from suzent.core.run_state import ChatRunState
from suzent.database import get_database
from suzent.core.stream_registry import (
    bind_producer_replay,
    register_background_stream,
    unregister_background_stream,
)

logger = get_logger(__name__)

_TOKEN_CHARS = string.ascii_uppercase + string.digits


def _load_chat_citation_sources(chat_id: str) -> list[dict]:
    """Load persisted citation sources from earlier turns of ``chat_id``."""
    try:
        chat = get_database().get_chat(chat_id)
    except Exception:
        return []
    if chat is None or not chat.messages:
        return []
    return collect_citation_sources(chat.messages)


async def channel_text_stream(
    stream_queue: asyncio.Queue,
    on_reaction: Optional[Callable[[str], Awaitable[None]]] = None,
    initial_sources: Optional[list[dict]] = None,
) -> AsyncIterator[str | object]:
    """Yield the reply a social channel should show, from a turn's SSE queue.

    Text comes through the shared parser so what Regent sends with send_message
    reaches the channel too, each message on its own (split by MESSAGE_BREAK):
    its final answer is often empty by design. Regent's reactions go to
    ``on_reaction``.
    """
    parser = StreamParser()
    sources: list[dict] = list(initial_sources or [])
    renderer = CitationStreamRenderer()
    if sources:
        renderer.add_sources(sources)
    while True:
        chunk = await stream_queue.get()
        if chunk is None:
            break
        try:
            for event in parser.parse([chunk]):
                if isinstance(event, TextChunk) and event.regent_messages:
                    # The text so far ends here as its own message.
                    if pending := renderer.finish():
                        yield pending
                    renderer = CitationStreamRenderer()
                    renderer.add_sources(sources)
                    for text in event.regent_messages:
                        # Each bubble is its own message, so it carries its
                        # own source list, rendered with the turn's sources.
                        bubble = CitationStreamRenderer()
                        bubble.add_sources(sources)
                        yield MESSAGE_BREAK
                        yield bubble.feed(text) + bubble.finish()
                    yield MESSAGE_BREAK
                elif isinstance(event, TextChunk) and event.content:
                    if rendered := renderer.feed(event.content):
                        yield rendered
                elif (
                    isinstance(event, ToolOutput)
                    and event.tool_name == "react_to_message"
                    and on_reaction is not None
                ):
                    emoji = _regent_reaction(event.output)
                    if emoji is not None:
                        await on_reaction(emoji)
            if chunk.startswith("data: "):
                data = json.loads(chunk[6:].strip())
                if (
                    data.get("type") in {"CUSTOM", "CUSTOM_EVENT"}
                    and data.get("name") == "citation_sources"
                ):
                    new_sources = (data.get("value") or {}).get("sources", [])
                    sources.extend(new_sources)
                    renderer.add_sources(new_sources)
        except (ValueError, AttributeError, TypeError):
            continue
    if final := renderer.finish():
        yield final


def _regent_reaction(output: str) -> Optional[str]:
    """The emoji a successful react_to_message result set, or None."""
    try:
        result = json.loads(output)
    except ValueError:
        return None
    if not isinstance(result, dict) or result.get("success") is not True:
        return None
    emoji = (result.get("metadata") or {}).get("regent_reaction")
    return emoji if isinstance(emoji, str) else None


def _pending_approval_payload(req: ApprovalRequest) -> dict:
    return {
        "approvalId": req.request_id,
        "toolCallId": req.tool_call_id or req.request_id,
        "toolName": req.tool_name,
        "args": req.args,
        "decision": req.decision or {},
        "savedAt": datetime.now(timezone.utc).isoformat(),
    }


def _ensure_approval_decision(req: ApprovalRequest) -> ApprovalRequest:
    decision = req.decision if isinstance(req.decision, dict) else None
    if decision and isinstance(decision.get("actions"), list) and decision["actions"]:
        return req

    from suzent.permissions.actions import build_approval_decision

    req.decision = build_approval_decision(
        req.tool_name,
        req.args,
        reason="This restored social tool call requires approval",
        reason_code="social_approval_contract_restored",
    ).model_dump(mode="json", by_alias=True)
    return req


def _persist_pending_approval_session(
    chat_id: str,
    requests: list[ApprovalRequest],
) -> None:
    if not requests:
        return
    db = get_database()
    chat = db.get_chat(chat_id)
    if chat is None:
        return
    existing = (chat.config or {}).get("_pending_approvals") or []
    if not isinstance(existing, list):
        existing = []
    incoming = [
        _pending_approval_payload(_ensure_approval_decision(req)) for req in requests
    ]
    incoming_ids = {
        str(item.get("toolCallId") or item.get("approvalId") or "") for item in incoming
    }
    remaining = [
        item
        for item in existing
        if not isinstance(item, dict)
        or str(item.get("toolCallId") or item.get("approvalId") or "")
        not in incoming_ids
    ]
    db.merge_chat_config(chat_id, {"_pending_approvals": [*remaining, *incoming]})
    from suzent.core.chat_status import notify_chat_status_changed

    notify_chat_status_changed(chat_id)


def get_active_social_brain() -> Optional["SocialBrain"]:
    """Return the active SocialBrain instance, or None if not running."""
    return get_active(SocialBrain)


class SocialBrain(BaseBrain):
    """
    Consumer that processes messages from the ChannelManager queue
    and dispatches them to the AI Agent.
    """

    _brain_name = "SocialBrain"

    # Handshake states per sender key ("platform:sender_id")
    _HANDSHAKE_WAITING = "waiting"  # bot sent the greeting, awaiting user reply
    _HANDSHAKE_PENDING = "pending"  # user replied with intro; awaiting admin approval

    def __init__(
        self,
        channel_manager: ChannelManager,
        platform_allowlists: dict = None,
        model: str = None,
        memory_enabled: bool = True,
        tools: list = None,
        mcp_enabled: dict = None,
        handshake_enabled: bool = False,
        handshake_greeting: str = None,
        regent_direct_messages: bool = False,
    ):
        super().__init__()
        self.channel_manager = channel_manager
        self.platform_allowlists = (
            {k: set(v) for k, v in platform_allowlists.items()}
            if platform_allowlists
            else {}
        )
        self.model = model
        self.memory_enabled = memory_enabled
        self.tools = tools
        self.mcp_enabled = mcp_enabled
        # Direct messages from every chat app share one binding, Regent by default.
        self.regent_direct_messages = regent_direct_messages
        self._sessions: Dict[str, PendingApprovalSession] = {}  # chat_id -> session
        self._session_policies: Dict[
            str, Dict[str, str]
        ] = {}  # chat_id -> {tool -> policy} (non-bash, in-memory only)
        self._run_states: Dict[str, ChatRunState] = {}  # per social_chat_id
        self._cleanup_task: Optional[asyncio.Task] = None

        # Handshake protocol config
        self.handshake_enabled = handshake_enabled
        self.handshake_greeting = handshake_greeting or (
            "👋 Hi! I'm Suzent. To get access, please introduce yourself — "
            "who are you and what brings you here?"
        )
        # sender_key → {state, sender_id, sender_name, platform, intro, requested_at}
        # Only tracks the first "waiting" step (greeting sent, awaiting user intro).
        self._pending_pairings: Dict[str, dict] = {}

        # token → {sender_key, sender_id, sender_name, platform, intro, requested_at, expires_at}
        # Canonical pairing registry for admin approval; exposed via REST + CLI.
        self._pending_tokens: Dict[str, dict] = {}

    async def start(self):
        """Start the processing loop and cleanup task."""
        await super().start()
        # Start background cleanup task
        self._cleanup_task = asyncio.create_task(self._run_cleanup_loop())

    async def stop(self):
        """Stop the processing loop and cleanup task."""
        # Cancel cleanup task first
        if self._cleanup_task:
            self._cleanup_task.cancel()
            try:
                await self._cleanup_task
            except asyncio.CancelledError:
                pass
        # Then call parent stop
        await super().stop()

    async def _run_loop(self):
        """Delegate to the queue processor."""
        await self._process_queue()

    def _get_run_state(self, social_chat_id: str) -> ChatRunState:
        """Get or create the run state for a social chat."""
        import time

        if social_chat_id not in self._run_states:
            self._run_states[social_chat_id] = ChatRunState()
        else:
            # Update last activity timestamp
            self._run_states[social_chat_id].last_activity = time.time()
        return self._run_states[social_chat_id]

    def _is_steer(self, message: UnifiedMessage, state: ChatRunState) -> bool:
        """Determine if a message should steer (interrupt) the active run."""
        content_lower = message.content.strip().lower()
        # Explicit /steer or /redirect command always steers
        if content_lower.startswith("/steer") or content_lower.startswith("/redirect"):
            return True
        # Same sender as active run = implicit steer
        if message.sender_id == state.active_sender:
            return True
        return False

    async def _cancel_active(self, social_chat_id: str, state: ChatRunState):
        """Cancel the active task and wait for it to finish."""
        from suzent.core.run_state import cancel_and_wait

        await cancel_and_wait(social_chat_id)
        if state.active_task and not state.active_task.done():
            state.active_task.cancel()
            try:
                await state.active_task
            except (asyncio.CancelledError, Exception):
                pass
        state.active_task = None
        state.active_sender = None

    async def _process_queue(self):
        """Main loop consuming messages with managed run states."""
        while self._running:
            try:
                message: UnifiedMessage = await self.channel_manager.message_queue.get()
                # Route message through managed state instead of fire-and-forget
                asyncio.create_task(self._route_message(message))
                self.channel_manager.message_queue.task_done()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in SocialBrain loop: {e}")
                await asyncio.sleep(1)

    def _sender_key(self, message: UnifiedMessage) -> str:
        return f"{message.platform}:{message.sender_id}"

    def _conversation_route(self, message: UnifiedMessage) -> tuple[str, str]:
        """Return ``(binding_key, default_chat_id)`` for an inbound message."""
        from suzent.channels.utils import extract_target_id

        if self.regent_direct_messages and message.is_direct:
            return SHARED_DIRECT_KEY, FOCAL_CHAT_ID
        target_id = extract_target_id(message)
        return (
            sender_key(message.platform, message.sender_id),
            f"social-{message.platform}-{target_id}",
        )

    async def _route_message(self, message: UnifiedMessage):
        """Route a message through the run state manager: steer, queue, or process."""
        if self._redeem_claim(message):
            await self._allow_claimed_sender(message)
            return

        # Handshake protocol: intercept unauthorized users before the hard deny
        if self.handshake_enabled and not self._is_authorized(message):
            await self._handle_handshake(message)
            return

        # Auth and command dispatch happen before run state management
        if not self._is_authorized(message):
            logger.warning(
                f"Unauthorized social message from: {message.sender_name} ({message.sender_id}) on {message.platform}"
            )
            await self.channel_manager.send_message(
                message.platform,
                message.sender_id,
                "Access Denied. You are not authorized to use this bot.",
            )
            return

        binding_key, default_chat_id = self._conversation_route(message)

        # Unified slash command dispatch
        from suzent.core.commands import dispatch as dispatch_command, CommandContext
        from suzent.core.commands.sess import get_active_chat_id

        ctx = CommandContext(
            chat_id=default_chat_id,
            user_id="default-user",
            surface="social",
            platform=message.platform,
            sender_id=message.sender_id,
            channel_manager=self.channel_manager,
            binding_key=binding_key,
        )
        cmd_result = await dispatch_command(ctx, message.content)
        if cmd_result is not None:
            if cmd_result:  # empty string means handler sent its own reply
                await self.channel_manager.send_message(
                    message.platform, message.sender_id, cmd_result
                )
            return

        await self.channel_manager.prepare_incoming_message(message)

        # Resolve active chat (may have been switched via /sess)
        social_chat_id = get_active_chat_id(binding_key, default_chat_id)

        state = self._get_run_state(social_chat_id)

        # Check state under lock
        async with state.lock:
            if state.active_task and not state.active_task.done():
                # There IS an active run
                if self._is_steer(message, state):
                    # STEER: cancel current run, process this message
                    # Mark that we're steering (claim the slot before releasing lock)
                    task_to_cancel = state.active_task
                    state.active_task = (
                        None  # Prevent other messages from seeing active task
                    )
                    state.active_sender = None
                    self._sessions.pop(social_chat_id, None)
                else:
                    # QUEUE: hold until current run finishes
                    state.queued_messages.append(message)
                    return
            elif social_chat_id in self._sessions:
                # Pending approval session active
                if self._is_steer(message, state):
                    self._sessions.pop(social_chat_id)
                    task_to_cancel = None
                    # Fall through to process as new turn
                else:
                    state.queued_messages.append(message)
                    return
            else:
                task_to_cancel = None

        # Cancel outside the lock to prevent deadlock
        # (task's finally block also acquires the lock)
        if task_to_cancel:
            await self._cancel_active(social_chat_id, state)

        # Re-acquire lock to start new task atomically
        async with state.lock:
            # Double-check no one else started a task while we were canceling
            if state.active_task and not state.active_task.done():
                # Another message snuck in, queue this one
                state.queued_messages.append(message)
                return

            # Process this message (either fresh or post-steer)
            state.active_sender = message.sender_id
            state.active_task = asyncio.create_task(
                self._process_and_drain(social_chat_id, message, state)
            )

    async def _process_and_drain(
        self, social_chat_id: str, message: UnifiedMessage, state: ChatRunState
    ):
        """Process a message turn and then drain any queued messages."""
        try:
            await self._handle_message(message, social_chat_id=social_chat_id)
        except Exception as e:
            logger.error(f"Error handling social message in managed task: {e}")
        finally:
            async with state.lock:
                while state.queued_messages:
                    next_msg = state.queued_messages.pop(0)
                    state.active_sender = next_msg.sender_id
                    try:
                        await self._handle_message(
                            next_msg, social_chat_id=social_chat_id
                        )
                    except Exception as e:
                        logger.error(f"Error handling queued message: {e}")
                state.active_task = None
                state.active_sender = None

    async def _run_cleanup_loop(self):
        """Background task to periodically clean up stale run states."""
        cleanup_interval = 300  # 5 minutes
        ttl_seconds = 3600  # 1 hour

        while self._running:
            try:
                await asyncio.sleep(cleanup_interval)

                # Clean up local _run_states
                import time

                current_time = time.time()
                stale_chat_ids = []

                for chat_id, state in self._run_states.items():
                    # Don't clean up if there's an active task
                    if state.active_task and not state.active_task.done():
                        continue

                    # Check if state is stale
                    if current_time - state.last_activity > ttl_seconds:
                        stale_chat_ids.append(chat_id)

                # Remove stale states
                for chat_id in stale_chat_ids:
                    del self._run_states[chat_id]

                if stale_chat_ids:
                    logger.debug(
                        f"Cleaned up {len(stale_chat_ids)} stale run states "
                        f"(TTL: {ttl_seconds}s)"
                    )

                # Clean up expired pairing tokens and stale waiting entries
                self._cleanup_expired_tokens()
                stale_waiting_ttl = 86400  # 24 hours
                stale_keys = [
                    k
                    for k, e in self._pending_pairings.items()
                    if current_time - e["requested_at"] > stale_waiting_ttl
                ]
                for k in stale_keys:
                    del self._pending_pairings[k]

                # Also clean up global run states
                from suzent.core.run_state import cleanup_stale_states

                global_cleaned = cleanup_stale_states(ttl_seconds)
                if global_cleaned:
                    logger.debug(
                        f"Cleaned up {global_cleaned} global run states "
                        f"(TTL: {ttl_seconds}s)"
                    )

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in cleanup loop: {e}")

    # ------------------------------------------------------------------ #
    # Pairing / handshake protocol                                        #
    # ------------------------------------------------------------------ #

    def _generate_token(self) -> str:
        while True:
            token = "".join(secrets.choice(_TOKEN_CHARS) for _ in range(6))
            if token not in self._pending_tokens:
                return token

    def _cleanup_expired_tokens(self):
        now = time.time()
        expired = [t for t, e in self._pending_tokens.items() if e["expires_at"] < now]
        for t in expired:
            del self._pending_tokens[t]

    def _find_token_for_sender(self, sender_key: str) -> Optional[str]:
        now = time.time()
        return next(
            (
                t
                for t, e in self._pending_tokens.items()
                if e["sender_key"] == sender_key and e["expires_at"] > now
            ),
            None,
        )

    async def _handle_handshake(self, message: UnifiedMessage):
        """
        Two-step pairing flow for unknown users:
          1. First contact → send greeting, record state=waiting
          2. User replies with intro → generate token, reply with it; admin approves via token
        """
        key = self._sender_key(message)

        # If the user already has an active (unexpired) token, remind them.
        self._cleanup_expired_tokens()
        existing_token = self._find_token_for_sender(key)
        if existing_token:
            await self.channel_manager.send_message(
                message.platform,
                message.sender_id,
                f"⏳ Your request is still pending. Share this code with the admin: {existing_token}",
            )
            return

        entry = self._pending_pairings.get(key)
        content = message.content.strip()

        if entry is None:
            # First contact — send greeting and park in "waiting"
            self._pending_pairings[key] = {
                "state": self._HANDSHAKE_WAITING,
                "sender_id": message.sender_id,
                "sender_name": message.sender_name,
                "platform": message.platform,
                "intro": "",
                "requested_at": time.time(),
            }
            await self.channel_manager.send_message(
                message.platform, message.sender_id, self.handshake_greeting
            )
            return

        if entry["state"] == self._HANDSHAKE_WAITING:
            # User replied with their intro → generate token and move to pending_tokens
            token = self._generate_token()
            now = time.time()
            self._pending_tokens[token] = {
                "sender_key": key,
                "sender_id": message.sender_id,
                "sender_name": message.sender_name,
                "platform": message.platform,
                "intro": content,
                "requested_at": now,
                "expires_at": now + 600,  # 10-minute window
            }
            self._pending_pairings.pop(key, None)
            await self.channel_manager.send_message(
                message.platform,
                message.sender_id,
                f"✅ Thanks! Share this code with the admin to get approved: {token}",
            )
            return

        # Shouldn't normally be reached, but handle gracefully
        await self.channel_manager.send_message(
            message.platform,
            message.sender_id,
            "⏳ Your access request is pending admin approval.",
        )

    def _redeem_claim(self, message: UnifiedMessage) -> bool:
        """Use up the setup code in a direct message to the bot it was shown for."""
        if not message.is_direct:
            return False
        claim = claims.find(message.platform, message.content)
        if claim is None:
            return False
        channel = self.channel_manager.channels.get(message.platform)
        if channel is None or not claim.is_for(channel.config):
            return False
        claim.user_id = message.sender_id
        return True

    async def _allow_claimed_sender(self, message: UnifiedMessage) -> None:
        """Allow the person who sent the code shown on the settings page."""
        platform, sender_id = message.platform, message.sender_id
        self.platform_allowlists.setdefault(platform, set()).add(sender_id)
        await self._persist_approved_user(sender_id, platform)
        logger.info(f"Setup code confirmed on {platform}")
        await self.channel_manager.send_message(
            platform, sender_id, "✅ You're connected. Send me a message to start."
        )

    # -- Public API (called by REST routes and CLI) -- #

    def list_pairings(self) -> list[dict]:
        """Return all pending pairing requests awaiting admin action."""
        self._cleanup_expired_tokens()
        return [
            {
                "token": t,
                "sender_id": e["sender_id"],
                "sender_name": e["sender_name"],
                "platform": e["platform"],
                "intro": e["intro"],
                "state": "pending",
                "requested_at": e["requested_at"],
                "expires_at": e["expires_at"],
            }
            for t, e in self._pending_tokens.items()
        ]

    def _pop_token(self, token: str) -> dict | None:
        """Normalize, validate, and remove a token; returns its entry or None."""
        self._cleanup_expired_tokens()
        return self._pending_tokens.pop(token.upper().strip(), None)

    async def approve_by_token(self, token: str) -> bool:
        """Approve a pending pairing request by token."""
        entry = self._pop_token(token)
        if entry is None:
            return False

        sender_id = entry["sender_id"]
        platform = entry["platform"]
        self.platform_allowlists.setdefault(platform, set()).add(sender_id)
        await self._persist_approved_user(sender_id, platform)

        try:
            await self.channel_manager.send_message(
                entry["platform"],
                sender_id,
                "✅ Your access has been approved! You can now send messages.",
            )
        except Exception:
            pass
        logger.info(
            f"Pairing approved via token: {sender_id} ({entry['sender_name']}) on {entry['platform']}"
        )
        return True

    async def deny_by_token(self, token: str) -> bool:
        """Deny a pending pairing request by token."""
        entry = self._pop_token(token)
        if entry is None:
            return False

        try:
            await self.channel_manager.send_message(
                entry["platform"],
                entry["sender_id"],
                "❌ Your access request was not approved.",
            )
        except Exception:
            pass
        logger.info(
            f"Pairing denied via token: {entry['sender_id']} ({entry['sender_name']}) on {entry['platform']}"
        )
        return True

    async def _persist_approved_user(self, sender_id: str, platform: str):
        """Persist an approved sender_id to its platform allowlist in social.json.

        Approvals are scoped to the platform the request came in on: sender ids
        are namespaced per platform, so a global entry would grant access on
        surfaces the sender was never approved for.
        """
        try:
            import json as _json
            from suzent.config.paths import user_config_file

            config_path = user_config_file("social.json")
            if not config_path.exists():
                return
            with open(config_path, encoding="utf-8") as f:
                cfg = _json.load(f)
            platform_cfg = cfg.get(platform)
            if not isinstance(platform_cfg, dict):
                platform_cfg = {}
                cfg[platform] = platform_cfg
            users = platform_cfg.get("allowed_users") or []
            if sender_id not in users:
                users.append(sender_id)
            platform_cfg["allowed_users"] = users
            with open(config_path, "w", encoding="utf-8") as f:
                _json.dump(cfg, f, indent=2)
        except Exception as e:
            logger.warning(f"Pairing: could not persist approval: {e}")

    def _is_authorized(self, message: UnifiedMessage) -> bool:
        """Check if a message sender is authorized on the platform it wrote from.

        Matches on platform-issued sender IDs only. Display names are user-settable and
        unverified on every supported platform, so honouring them would let
        anyone reach the agent by renaming themselves to an approved user.
        """
        platform_allowed = self.platform_allowlists.get(message.platform)
        # Empty allowlist always denies — users must be approved via pairing or
        # pre-configured.
        if not platform_allowed:
            return False

        return not platform_allowed.isdisjoint(
            (message.sender_id, *message.sender_aliases)
        )

    async def _handle_message(
        self, message: UnifiedMessage, social_chat_id: str | None = None
    ):
        """
        Handle a single message using ChatProcessor.
        Auth and command dispatch are handled by _route_message before this is called.
        """
        target_id = message.sender_id
        typing_channel = None
        typing_started = False
        try:
            # 1. Resolve Chat ID and target
            from suzent.channels.utils import extract_target_id

            target_id = extract_target_id(message)
            if social_chat_id is None:
                social_chat_id = f"social-{message.platform}-{target_id}"
            self._ensure_chat_exists(social_chat_id, message, target_id)

            # Check if this is a steer (content may have been rewritten by /steer command)
            content_lower = message.content.strip().lower()
            is_steer = content_lower.startswith("/steer") or content_lower.startswith(
                "/redirect"
            )
            steer_text = message.content.strip()
            if is_steer:
                # Strip the command prefix
                if content_lower.startswith("/redirect"):
                    steer_text = steer_text[len("/redirect") :].strip()
                else:
                    steer_text = steer_text[len("/steer") :].strip()
                if not steer_text:
                    await self.channel_manager.send_message(
                        message.platform,
                        target_id,
                        "Usage: /steer <your redirection message>",
                    )
                    return

            logger.info(
                f"Processing social message for {social_chat_id}: {message.content}"
            )

            # 2. Slash command dispatch — runs on the raw content before envelope wrapping
            # so that dispatch() can detect the leading "/" and surface check works.
            if not is_steer and message.content.strip().startswith("/"):
                from suzent.core.commands import (
                    dispatch as _dispatch_command,
                    CommandContext as _CmdCtx,
                )
                from suzent.core.chat_processor import _append_command_messages

                cmd_result = await _dispatch_command(
                    _CmdCtx(
                        chat_id=social_chat_id,
                        user_id=CONFIG.user_id,
                        surface="social",
                        platform=message.platform,
                        sender_id=message.sender_id,
                        channel_manager=self.channel_manager,
                        binding_key=self._conversation_route(message)[0],
                    ),
                    message.content.strip(),
                )
                if cmd_result is not None:
                    if cmd_result:  # empty string = command sent its own reply
                        try:
                            from suzent.database import get_database as _get_db

                            _db = _get_db()
                            _chat = _db.get_chat(social_chat_id)
                            if _chat is not None:
                                updated = _append_command_messages(
                                    list(_chat.messages or []),
                                    message.content.strip(),
                                    cmd_result,
                                )
                                _db.update_chat(social_chat_id, messages=updated)
                        except Exception:
                            pass
                        await self.channel_manager.send_message(
                            message.platform, target_id, cmd_result
                        )
                    return

            # 3. Envelope header — prepend platform metadata to message
            envelope = f"[{message.platform.title()} {message.sender_name} id:{message.sender_id}]"
            enriched_content = (
                f"{envelope}\n{steer_text if is_steer else message.content}"
            )

            # 3. Setup Processor
            from suzent.core.chat_processor import ChatProcessor

            processor = ChatProcessor()

            # Capture the running event loop for sync-to-async bridging in tools
            event_loop = asyncio.get_running_loop()

            # Prepare config overrides with social context and runtime refs
            from suzent.agent_manager import build_agent_config

            base_config = {
                "mcp_enabled": self.mcp_enabled,
                "social_context": {
                    "platform": message.platform,
                    "sender_name": message.sender_name,
                    "sender_id": message.sender_id,
                    "target_id": target_id,
                },
                "_runtime": {
                    "channel_manager": self.channel_manager,
                    "event_loop": event_loop,
                },
            }
            # Prefer per-chat model override (set via /model), fall back to social brain default
            chat_model = None
            try:
                from suzent.database import get_database as _gdb

                _chat = _gdb().get_chat(social_chat_id)
                if _chat and _chat.config:
                    _raw = _chat.config.get("model")
                    if isinstance(_raw, str) and _raw:
                        chat_model = _raw
            except Exception:
                pass
            effective_model = chat_model or self.model
            if effective_model:
                base_config["model"] = effective_model
            if self.tools is not None:
                base_config["tools"] = self.tools
            else:
                # "All Tools" mode: pass the full registry list so build_agent_config
                # doesn't fall back to the narrower default_tools subset.
                tool_options = CONFIG.ensure_tool_options()
                if tool_options:
                    base_config["tools"] = list(tool_options)

            config_override = build_agent_config(base_config, require_social_tool=False)

            # Inject any session-level tool approval policies (non-bash tools)
            policies = self._session_policies.get(social_chat_id)
            if policies:
                config_override["tool_approval_policy"] = dict(policies)

            # 4. Process and Reply — collect all approval requests from the stream
            collected_approvals: list[ApprovalRequest] = []
            prior_citation_sources = await asyncio.to_thread(
                _load_chat_citation_sources, social_chat_id
            )
            social_citation_sources: list[dict] = list(prior_citation_sources)

            async def on_event(event):
                if isinstance(event, ApprovalRequest):
                    event = _ensure_approval_decision(event)
                    logger.info(
                        f"SocialBrain: Collected approval request for {event.tool_name}"
                    )
                    collected_approvals.append(event)

            # The transcript shows what was said and who said it; the envelope
            # above is for the model.
            await asyncio.to_thread(
                prewrite_prompt,
                social_chat_id,
                steer_text if is_steer else message.content,
                metadata={
                    "source": "social",
                    "sender": display_name(message.sender_name, "Unknown sender"),
                    "channel": message.platform.title(),
                },
            )
            stream_queue = register_background_stream(social_chat_id)
            # The frontend can attach to this queue and stop the turn by name;
            # a control that never learned its run refuses such a stop.
            bind_producer_replay(stream_queue.replay)

            channel = self.channel_manager.channels.get(message.platform)
            start_typing = getattr(channel, "start_typing", None)
            stop_typing = getattr(channel, "stop_typing", None)
            if callable(start_typing) and callable(stop_typing):
                typing_channel = channel
                try:
                    typing_started = await start_typing(target_id)
                except Exception as exc:
                    typing_channel = None
                    logger.warning(
                        "Failed to start typing indicator on {}: {}",
                        message.platform,
                        exc,
                    )

            if not is_steer:
                # Stream the reply while the turn runs; channels without live
                # editing get each message whole as it completes.
                process_task = asyncio.create_task(
                    processor.process_turn_text(
                        chat_id=social_chat_id,
                        user_id=CONFIG.user_id,
                        message_content=enriched_content,
                        files=message.attachments,
                        config_override=config_override,
                        on_event=on_event,
                        _stream_queue=stream_queue,
                        citation_sources_out=social_citation_sources,
                    )
                )

                try:
                    await self.channel_manager.send_stream(
                        message.platform,
                        target_id,
                        channel_text_stream(
                            stream_queue,
                            on_reaction=functools.partial(
                                self.channel_manager.set_reaction,
                                message.platform,
                                target_id,
                                message.id,
                            ),
                            initial_sources=prior_citation_sources,
                        ),
                    )
                    full_response = await process_task
                except Exception:
                    process_task.cancel()
                    raise
                finally:
                    bind_producer_replay(None)
                    unregister_background_stream(social_chat_id, stream_queue)
            else:
                try:
                    full_response = await processor.process_steer_text(
                        chat_id=social_chat_id,
                        user_id=CONFIG.user_id,
                        steer_message=enriched_content,
                        config_override=config_override,
                        on_event=on_event,
                        _stream_queue=stream_queue,
                        citation_sources_out=social_citation_sources,
                    )
                finally:
                    bind_producer_replay(None)
                    unregister_background_stream(social_chat_id, stream_queue)

            try:
                get_database().set_last_result_at(social_chat_id)
            except Exception:
                pass

            # If tools need approval, store the session and prompt the first one
            if collected_approvals:
                session = PendingApprovalSession(
                    requests=collected_approvals,
                    config_override=config_override,
                    platform=message.platform,
                    target_id=target_id,
                    sender_id=message.sender_id,
                    citation_sources=list(social_citation_sources),
                )
                self._sessions[social_chat_id] = session
                try:
                    _persist_pending_approval_session(
                        social_chat_id,
                        collected_approvals,
                    )
                except Exception as exc:
                    logger.warning(
                        "Failed to persist social pending approvals for {}: {}",
                        social_chat_id,
                        exc,
                    )
                await self._prompt_next_approval(session)

            # A steer's reply was not streamed, so it is sent whole here.
            if is_steer and full_response.strip():
                await self.channel_manager.send_message(
                    message.platform,
                    target_id,
                    full_response,
                    citation_sources=social_citation_sources,
                )

        except Exception as e:
            logger.exception("Failed to handle social message: {}", e)
            await self.channel_manager.send_message(
                message.platform,
                target_id,
                "❌ Failed to process your message. Please try again.",
            )
        finally:
            if typing_started and typing_channel is not None:
                try:
                    await typing_channel.stop_typing(target_id)
                except Exception as exc:
                    logger.warning(
                        "Failed to stop typing indicator on {}: {}",
                        message.platform,
                        exc,
                    )

    async def _prompt_next_approval(self, session: PendingApprovalSession):
        """Send the next approval prompt to the social channel."""
        req = session.next_request
        if not req:
            return

        counter = (
            f"({session.current_index + 1}/{session.total}) "
            if session.total > 1
            else ""
        )

        is_shell = req.tool_name in ("run_command", "start_command")
        if is_shell:
            # Show description and the command clearly
            description = req.args.get("description", "") if req.args else ""
            command = req.args.get("content", "") if req.args else ""
            from suzent.tools.shell.permissions.command_parser import parse_command

            base_cmd = parse_command(command).base_command if command else ""
            alert_parts = [f"⚠️ Approval Required {counter}"]
            if description:
                alert_parts.append(f"Action: {description}")
            if command:
                preview = command if len(command) <= 120 else command[:117] + "..."
                alert_parts.append(f"Command: {preview}")
            alert = "\n".join(alert_parts)
            always_allow_label = (
                f"✅ Always Allow `{base_cmd}...`" if base_cmd else "✅ Always Allow"
            )
        else:
            alert = f"⚠️ Approval Required {counter}\n{req.format_alert_text(markdown=False)}"
            always_allow_label = "✅ Always Allow"

        options = [
            ("✅ Allow", "/approve"),
            ("❌ Deny", "/deny"),
            (always_allow_label, "/ya"),
        ]
        channel = self.channel_manager.channels.get(session.platform)
        if channel:
            await channel.send_options(session.target_id, alert, options, columns=2)
        else:
            await self.channel_manager.send_message(
                session.platform,
                session.target_id,
                f"{alert}\n\n/y allow | /n deny | /ya always allow",
            )

    async def handle_approval_response(
        self,
        platform: str,
        target_id: str,
        approved: bool,
        sender_id: str = "",
        remember: bool = False,
    ):
        """Record a user's /y or /n and either prompt the next tool or resume the agent."""
        social_chat_id = f"social-{platform}-{target_id}"
        session = self._sessions.get(social_chat_id)

        if not session or session.all_decided:
            await self.channel_manager.send_message(
                platform, target_id, "No pending tool approval found for this chat."
            )
            return

        # In group chats, only the original requester may approve
        if session.sender_id and sender_id and session.sender_id != sender_id:
            await self.channel_manager.send_message(
                platform,
                target_id,
                "Only the original requester can approve or deny this tool call.",
            )
            return

        # Record this decision
        req = session.next_request
        session.record(approved, remember=remember)

        # Confirmation message
        tool_name = req.tool_name if req else "tool"
        status = "Approved" if approved else "Denied"

        remember_label = ""
        if remember and req:
            is_shell = req.tool_name in ("run_command", "start_command")
            if is_shell:
                command = req.args.get("content", "") if req.args else ""
                from suzent.tools.shell.permissions.command_parser import parse_command

                base_cmd = parse_command(command).base_command if command else ""
                if base_cmd:
                    remember_label = f" (remembered: always allow `{base_cmd}...`)"
                else:
                    remember_label = " (remembered for session)"
            else:
                remember_label = " (remembered for session)"

        await self.channel_manager.send_message(
            platform, target_id, f"{status} {tool_name}{remember_label}"
        )

        # Persist legacy "always" policy for this session. Modern approval
        # requests carry a decision contract; those are remembered by resuming
        # with action_id=allow_session so ChatProcessor applies permissionUpdates.
        if remember and req and not req.decision:
            is_shell = req.tool_name in ("run_command", "start_command")
            if is_shell and approved:
                # For shell commands, store a prefix rule on the base command in the chat DB
                # so it survives brain restarts and is scoped to this chat only.
                command = req.args.get("content", "") if req.args else ""
                from suzent.tools.shell.permissions.command_parser import parse_command
                from suzent.core.chat_processor import _upsert_command_rule

                base_cmd = parse_command(command).base_command if command else ""
                if base_cmd:
                    try:
                        _db = get_database()
                        _chat = _db.get_chat(social_chat_id)
                        _chat_cfg = dict((_chat.config or {}) if _chat else {})
                        _chat_perm = dict(_chat_cfg.get("permission_policies") or {})
                        _upsert_command_rule(
                            _chat_perm,
                            tool_name="ShellTool",
                            command_pattern=base_cmd,
                            action="allow",
                            match_type="prefix",
                        )
                        _chat_cfg["permission_policies"] = _chat_perm
                        _db.update_chat(social_chat_id, config=_chat_cfg)
                    except Exception as _exc:
                        logger.warning(f"Failed to persist shell session rule: {_exc}")
            else:
                policy = "always_allow" if approved else "always_deny"
                self._session_policies.setdefault(social_chat_id, {})[req.tool_name] = (
                    policy
                )

        logger.info(
            f"SocialBrain: Decision {session.current_index}/{session.total} "
            f"for {social_chat_id}: approved={approved} remember={remember}"
        )

        # More approvals to collect? Prompt the next one.
        if not session.all_decided:
            await self._prompt_next_approval(session)
            return

        # All decided — resume the agent with batched decisions
        session = self._sessions.pop(social_chat_id)
        await self._resume_after_approval(social_chat_id, session)

    async def _resume_after_approval(
        self, social_chat_id: str, session: PendingApprovalSession
    ):
        """Resume the agent turn after all approvals are collected."""
        try:
            from suzent.core.chat_processor import ChatProcessor
            from suzent.core.stream_parser import ApprovalRequest as _AR

            processor = ChatProcessor()

            # Build config: inject non-bash session policies; bash rules come
            # from the DB automatically via build_agent_deps.
            config = dict(session.config_override or {})
            policies = self._session_policies.get(social_chat_id)
            if policies:
                config["tool_approval_policy"] = dict(policies)

            # Collect any new approval requests that arise during resume
            new_approvals: list[_AR] = []
            resumed_citation_sources: list[dict] = [
                *(await asyncio.to_thread(_load_chat_citation_sources, social_chat_id)),
                *session.citation_sources,
            ]

            async def on_event(event):
                if isinstance(event, _AR):
                    event = _ensure_approval_decision(event)
                    logger.info(
                        f"SocialBrain: New approval request during resume for {event.tool_name}"
                    )
                    new_approvals.append(event)

            full_response = await processor.process_turn_text(
                chat_id=social_chat_id,
                user_id=CONFIG.user_id,
                message_content="",
                resume_approvals=session.to_resume_approvals(),
                config_override=config,
                is_social=True,
                on_event=on_event,
                citation_sources_out=resumed_citation_sources,
            )

            # If new approvals arose (e.g. second bash command), prompt them
            if new_approvals:
                new_session = PendingApprovalSession(
                    requests=new_approvals,
                    config_override=config,
                    platform=session.platform,
                    target_id=session.target_id,
                    sender_id=session.sender_id,
                    citation_sources=list(resumed_citation_sources),
                )
                self._sessions[social_chat_id] = new_session
                try:
                    _persist_pending_approval_session(
                        social_chat_id,
                        new_approvals,
                    )
                except Exception as exc:
                    logger.warning(
                        "Failed to persist resumed social pending approvals for {}: {}",
                        social_chat_id,
                        exc,
                    )
                await self._prompt_next_approval(new_session)
                return  # agent hasn't finished yet; response will come after approvals

            if full_response.strip():
                await self.channel_manager.send_message(
                    session.platform,
                    session.target_id,
                    full_response,
                    citation_sources=resumed_citation_sources,
                )
        except Exception as e:
            logger.error(f"Failed to resume social chat: {e}")
            await self.channel_manager.send_message(
                session.platform, session.target_id, f"❌ Failed to resume chat: {e}"
            )

    def _ensure_chat_exists(
        self, chat_id: str, message: UnifiedMessage, target_id: str
    ):
        """Ensure a record exists in the DB for this chat."""
        if chat_id == FOCAL_CHAT_ID:
            get_or_create_focal_chat()
            return
        db = get_database()
        is_group = target_id != message.sender_id
        if is_group:
            title = f"Group {target_id} ({message.platform})"
        else:
            title = f"Chat with {message.sender_name} ({message.platform})"
        created = db.ensure_channel_chat(
            chat_id,
            title=title,
            platform=message.platform,
            config_extra={
                "sender_id": message.sender_id,
                "target_id": target_id,
            },
        )
        if created:
            logger.info(f"Creating new social chat: {title} ({chat_id})")
