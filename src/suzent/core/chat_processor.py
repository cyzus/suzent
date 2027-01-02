"""
Chat Processor: Unified logic for handling conversation turns.

Uses pydantic-ai Agent with async streaming, dependency injection via
AgentDeps, and message-history-based state persistence.
"""

import asyncio
import json
import mimetypes
import os
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import AsyncGenerator, List, Dict, Any, Optional

from ag_ui.core import (
    CustomEvent,
    RunErrorEvent,
    RunStartedEvent,
    RunFinishedEvent,
    TextMessageStartEvent,
    TextMessageContentEvent,
    TextMessageEndEvent,
)
from ag_ui.encoder import EventEncoder
from pydantic_ai import BinaryContent
from pydantic_ai.tools import ToolDenied

from suzent.core.chat_mentions import build_chat_mention_context
from suzent.logger import get_logger
from suzent.config import CONFIG, PROJECT_DIR, USER_CONFIG_DIR, get_effective_volumes
from suzent.agent_manager import get_or_create_agent
from suzent.permissions.loader import upsert_permission_rule
from suzent.permissions.actions import get_offered_action, resolve_action
from suzent.permissions.models import PermissionRule
from suzent.permissions.audit import record_permission_audit
from suzent.permissions.auto.precedents import record_approval_precedents

from suzent.core.context_injection import build_agent_deps
from suzent.core.heartbeat import is_quiet_reply
from suzent.core.message_origin import MessageOrigin
from suzent.core.prompt_cache import record_turn_config
from suzent.core.agent_serializer import deserialize_state, dump_state
from suzent.streaming import (
    MODEL_STALLED_CODE,
    remove_pending_approvals,
    stream_agent_responses,
)
from suzent.database import (
    get_database,
    PostProcessStep,
    PostProcessOutcome,
    StepStatus,
)
from suzent.tools.filesystem.path_resolver import PathResolver
from suzent.routes.sandbox_routes import sanitize_filename
from suzent.core.stream_parser import StreamParser, TextChunk, ErrorEvent
from suzent.core.stream_registry import (
    claim_pending_stop,
    current_run_replay,
    get_background_queue,
    pop_pending_auto_approvals,
    producing_run,
    register_background_stream,
)


logger = get_logger(__name__)
_event_encoder = EventEncoder()


def _encode_custom_event(name: str, value: dict[str, Any]) -> str:
    return _event_encoder.encode(CustomEvent(name=name, value=value))


def _merge_citation_sources_from_sse(chunk: str, target: list[dict]) -> None:
    """Merge ``citation_sources`` custom events from one encoded SSE chunk."""
    by_id = {
        str(source.get("id")): source
        for source in target
        if isinstance(source, dict) and source.get("id")
    }
    for line in chunk.splitlines():
        if not line.startswith("data: "):
            continue
        try:
            event = json.loads(line[6:].strip())
        except (json.JSONDecodeError, TypeError):
            continue
        if event.get("type") not in {"CUSTOM", "CUSTOM_EVENT"}:
            continue
        name = event.get("name")
        value = event.get("value") or {}
        if not name and isinstance(event.get("custom"), dict):
            name = event["custom"].get("name")
            value = event["custom"].get("value") or {}
        if name != "citation_sources" or not isinstance(value, dict):
            continue
        for source in value.get("sources") or []:
            if isinstance(source, dict) and source.get("id"):
                by_id[str(source["id"])] = dict(source)
    target[:] = by_id.values()


def _emit_notice_stream(
    chat_id: str,
    text: str,
    stopped: str | None = None,
    custom_events: list[tuple[str, dict[str, Any]]] | None = None,
) -> AsyncGenerator[str, None]:
    """Yield a minimal self-contained SSE run that shows ``text`` as a notice row.

    Used by terminal paths (slash commands, /retry errors) that need to surface
    a one-shot message and finish the stream without invoking the agent.

    *stopped* is a stop that was accepted for this run. It is reported the way
    every other path reports one -- tagged, so the client reads it as the stop
    it asked for rather than as a failure.

    *custom_events* are emitted ahead of the notice, for paths that also have
    to settle UI state the run would otherwise have updated.
    """

    async def _gen() -> AsyncGenerator[str, None]:
        enc = _event_encoder
        run_id = str(uuid.uuid4())
        msg_id = str(uuid.uuid4())
        yield enc.encode(RunStartedEvent(run_id=run_id, thread_id=chat_id))
        for name, value in custom_events or []:
            yield enc.encode(CustomEvent(name=name, value=value))
        yield enc.encode(
            CustomEvent(name="stream_display_role", value={"role": "notice"})
        )
        yield enc.encode(TextMessageStartEvent(message_id=msg_id, role="assistant"))
        yield enc.encode(TextMessageContentEvent(message_id=msg_id, delta=text))
        yield enc.encode(TextMessageEndEvent(message_id=msg_id))
        if stopped:
            yield enc.encode(RunErrorEvent(message=stopped, code="stream_stopped"))
        yield enc.encode(RunFinishedEvent(run_id=run_id, thread_id=chat_id))
        yield "data: [DONE]\n\n"

    return _gen()


def _resolve_target_path(host_path: Path, filename: str) -> Path:
    """
    Resolve a safe target path, appending a timestamp suffix on collision.
    """
    target = host_path / filename
    if target.exists():
        target = host_path / f"{target.stem}_{int(time.time() * 1000)}{target.suffix}"
    return target


def _append_command_messages(
    existing_messages: list[dict[str, Any]], user_content: str, assistant_content: str
) -> list[dict[str, Any]]:
    """Append a slash-command user/notice pair to display messages."""
    updated = list(existing_messages or [])
    if user_content and user_content.strip():
        updated.append({"role": "user", "content": user_content})
    if assistant_content and assistant_content.strip():
        updated.append({"role": "notice", "content": assistant_content})
    return updated


def _persist_command_pair(chat_id: str, user_content: str, notice: str) -> bool:
    """Store the command the user sent and the notice they were shown.

    A command turn writes its own rows: nothing prewrites a slash command, and
    the turn ends without the agent ever running. Skipping this leaves the
    stream claiming the reload is trustworthy while that reload comes back
    without the command or the answer to it.

    Returns whether the rows are really stored, so the caller can put that
    answer where the client will see it rather than let a failed write pass for
    a good one.
    """
    try:
        db = get_database()
        chat = db.get_chat(chat_id)
        if chat is None:
            return False
        # False when the chat disappeared between the lookup and this write:
        # nothing was stored, and saying otherwise sends the client to reload
        # over the rows it was just shown.
        return bool(
            db.update_chat(
                chat_id,
                messages=_append_command_messages(
                    list(chat.messages or []), user_content, notice
                ),
            )
        )
    except Exception as exc:
        # The type only. A database error carries its statement's bound
        # parameters, which here are the command the user typed and the whole
        # transcript it was appended to -- exactly what must not reach a log.
        logger.debug(
            f"Failed to persist slash command result for {chat_id}: "
            f"{type(exc).__name__}"
        )
        return False


def _report_command_persistence(persisted: bool) -> None:
    """Carry a command turn's write outcome into its replay contract.

    `persisted` on a replay with no persistence future means "nobody wrote
    anything, so there is nothing to wait for" -- true of a producer that never
    claimed the contract, and a lie for a turn that tried to write and failed.
    The client reads STREAM_END{persisted:true} as permission to reload; on a
    failed write that reload drops the command and the notice it just showed.
    """
    replay = current_run_replay.get()
    if replay is None:
        return
    future: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
    future.set_result(persisted)
    replay.persistence = future


def permission_resolution(app: dict[str, Any], tool_name: str = "") -> dict[str, Any]:
    """The ``tool_permission_resolution`` payload for one answered approval."""
    return {
        "toolCallId": str(app.get("tool_call_id") or app.get("request_id")),
        "toolName": tool_name or str(app.get("tool_name") or ""),
        "behavior": "allow" if app.get("approved") else "deny",
        "source": "user",
        "actionId": str(app.get("action_id") or "legacy"),
        "scope": str(app.get("remember") or "once"),
    }


def encode_permission_resolutions(approvals: list[dict[str, Any]]) -> list[str]:
    """SSE frames telling the client each approval is answered.

    Sent the moment a resume is accepted. The run sends the same events once
    it starts, but only after history, the agent and MCP servers are ready,
    and until then the call kept asking for the approval it already had.
    """
    return [
        _encode_custom_event("tool_permission_resolution", permission_resolution(app))
        for app in approvals
        if app.get("tool_call_id") or app.get("request_id")
    ]


def _coerce_approval_args(raw_args: Any) -> dict[str, Any]:
    if isinstance(raw_args, dict):
        return raw_args
    if isinstance(raw_args, str):
        try:
            parsed = json.loads(raw_args)
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {}
    return {}


def _resolve_resume_approval_actions(
    chat_id: str,
    resume_approvals: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Resolve backend-offered action IDs while retaining legacy payloads."""

    config = get_database().get_chat_config(chat_id)
    pending = (config or {}).get("_pending_approvals", [])
    pending_by_id: dict[str, dict[str, Any]] = {}
    for item in pending:
        if not isinstance(item, dict):
            continue
        if item.get("approvalId"):
            pending_by_id[str(item["approvalId"])] = item
        if item.get("toolCallId"):
            pending_by_id.setdefault(str(item["toolCallId"]), item)

    resolved: list[dict[str, Any]] = []
    for approval in resume_approvals:
        action_id = str(approval.get("action_id") or "").strip()
        approval_id = str(
            approval.get("approval_id")
            or approval.get("request_id")
            or approval.get("tool_call_id")
            or ""
        )
        pending_request = pending_by_id.get(approval_id)
        if not action_id:
            enriched = {**approval, "remember": ""}
            if pending_request is not None:
                if not enriched.get("tool_name") and pending_request.get("toolName"):
                    enriched["tool_name"] = pending_request["toolName"]
                if not enriched.get("args") and pending_request.get("args") is not None:
                    enriched["args"] = pending_request["args"]
                if not enriched.get("_decision") and isinstance(
                    pending_request.get("decision"), dict
                ):
                    enriched["_decision"] = pending_request["decision"]
            resolved.append(enriched)
            continue

        if pending_request is None:
            # Stale or duplicate resume (e.g. double-click, retry, or the
            # pending list was already cleared on stream completion). The
            # response is already a committed StreamingResponse, so raising
            # here would abort the connection mid-stream with no error event.
            # Skip the already-resolved approval instead.
            logger.info("Skipping unknown or stale approval request: {}", approval_id)
            continue

        decision = pending_request.get("decision")
        if not isinstance(decision, dict):
            logger.warning(
                "Approval request has no decision contract, skipping: {}",
                approval_id,
            )
            continue

        approved, remember = resolve_action(decision, action_id)
        offered_action = get_offered_action(decision, action_id)
        resolved.append(
            {
                **approval,
                "request_id": approval_id,
                "tool_call_id": approval.get("tool_call_id")
                or pending_request.get("toolCallId")
                or approval_id,
                "tool_name": approval.get("tool_name")
                or pending_request.get("toolName"),
                "args": pending_request.get("args") or {},
                "approved": approved,
                "remember": remember,
                "_permission_updates": offered_action.get("permissionUpdates", []),
                "_decision": decision,
            }
        )
    return resolved


def _enrich_approvals_for_precedents(
    resume_approvals: list[dict[str, Any]],
    approvals_dict: dict[str, Any],
    tool_calls_by_id: dict[str, Any],
) -> list[dict[str, Any]]:
    """Build normalized approval dicts for precedent recording, recovering
    missing tool_name/args from message history for legacy CLI payloads."""
    enriched: list[dict[str, Any]] = []
    for app in resume_approvals:
        tcid = app.get("tool_call_id") or app.get("request_id")
        if tcid not in approvals_dict:
            continue
        tc_part = tool_calls_by_id.get(str(tcid))
        coerced_args = _coerce_approval_args(app.get("args"))
        if not coerced_args and tc_part is not None:
            coerced_args = _coerce_approval_args(getattr(tc_part, "args", None))
        enriched.append(
            {
                **app,
                "tool_name": app.get("tool_name")
                or (getattr(tc_part, "tool_name", "") if tc_part is not None else ""),
                "args": coerced_args,
            }
        )
    return enriched


def _apply_permission_updates(
    chat_id: str,
    updates: list[dict[str, Any]],
    active_rules: list[Any] | None = None,
) -> None:
    for update in updates:
        if not isinstance(update, dict) or update.get("type") != "add_rule":
            continue
        payload = update.get("payload")
        if not isinstance(payload, dict):
            continue
        destination = "global" if update.get("destination") == "global" else "session"
        rule = PermissionRule.model_validate({**payload, "source": destination})
        upsert_permission_rule(
            rule,
            destination=destination,
            project_dir=PROJECT_DIR,
            logger=logger,
            config=CONFIG,
            database=get_database(),
            chat_id=chat_id,
            user_config_dir=USER_CONFIG_DIR,
        )
        if active_rules is not None:
            active_rules[:] = [
                existing
                for existing in active_rules
                if not isinstance(existing, dict) or existing.get("id") != rule.id
            ]
            active_rules.append(rule.model_dump(mode="json", by_alias=True))


def _collect_unprocessed_tool_call_ids(messages: list[Any]) -> set[str]:
    """Return tool_call_ids that still need a ToolReturnPart in history."""
    from pydantic_ai.messages import (
        ModelRequest,
        ModelResponse,
        RetryPromptPart,
        ToolCallPart,
        ToolReturnPart,
    )

    if not messages:
        return set()

    answered_ids: set[str] = set()
    for msg in messages:
        if isinstance(msg, ModelRequest):
            for part in msg.parts:
                if (
                    isinstance(part, ToolReturnPart)
                    or isinstance(part, RetryPromptPart)
                    and part.tool_name
                ) and part.tool_call_id:
                    answered_ids.add(part.tool_call_id)

    pending_ids: set[str] = set()
    for msg in messages:
        if isinstance(msg, ModelResponse):
            for part in msg.parts:
                if (
                    isinstance(part, ToolCallPart)
                    and part.tool_call_id
                    and part.tool_call_id not in answered_ids
                ):
                    pending_ids.add(part.tool_call_id)

    return pending_ids


def _cancel_unprocessed_tool_calls(
    messages: list[Any],
    reason: str,
) -> tuple[list[Any], set[str]]:
    """Add terminal denial results for tool calls abandoned by an interrupted run."""
    from pydantic_ai.messages import (
        ModelRequest,
        ModelResponse,
        ToolCallPart,
        ToolReturnPart,
    )

    pending_ids = _collect_unprocessed_tool_call_ids(messages)
    if not pending_ids:
        return messages, set()

    denial = f"The tool call was denied because {reason}."
    repaired: list[Any] = []
    cancelled_ids: set[str] = set()
    for message in messages:
        repaired.append(message)
        if not isinstance(message, ModelResponse):
            continue
        denial_parts = [
            ToolReturnPart(
                tool_name=part.tool_name,
                tool_call_id=part.tool_call_id,
                content=ToolDenied(message=denial),
            )
            for part in message.parts
            if isinstance(part, ToolCallPart) and part.tool_call_id in pending_ids
        ]
        if denial_parts:
            cancelled_ids.update(part.tool_call_id for part in denial_parts)
            repaired.append(ModelRequest(parts=denial_parts))
    return repaired, cancelled_ids


def _expire_display_tool_parts(
    messages: list[Any], tool_call_ids: set[str], notice: str
) -> list[Any]:
    """Mark stored tool cards still awaiting approval as settled with *notice*."""
    expired: list[Any] = []
    for message in messages:
        if not isinstance(message, dict) or message.get("role") != "assistant":
            expired.append(message)
            continue
        message = dict(message)
        parts = message.get("parts")
        if isinstance(parts, list):
            message["parts"] = [
                {
                    **{k: v for k, v in part.items() if k != "approvalId"},
                    "state": "error",
                    "output": notice,
                }
                if isinstance(part, dict)
                and part.get("type") == "tool"
                and part.get("toolCallId") in tool_call_ids
                and part.get("output") is None
                else part
                for part in parts
            ]
        content = message.get("content")
        if isinstance(content, str):
            for tool_call_id in tool_call_ids:
                content = re.sub(
                    rf'(<details[^>]*data-tool-call-id="{re.escape(tool_call_id)}"'
                    r'[^>]*data-approval-state=")pending(")',
                    r"\1denied\2",
                    content,
                )
            message["content"] = content
        expired.append(message)
    return expired


# Reasons worth handing back on a denial: a specific risk the reviewer or the
# shell policy found, rather than a generic "this tool needs approval".
_FLAGGED_REASON_CODES = frozenset(
    {"auto_classifier_high_risk", "shell_policy_high_risk"}
)


def _flagged_reason(approval: dict[str, Any]) -> str:
    decision = approval.get("_decision")
    if not isinstance(decision, dict):
        return ""
    if decision.get("reasonCode") not in _FLAGGED_REASON_CODES:
        return ""
    return str(decision.get("reason") or "").strip()


def _deferred_approval_result(approval: dict[str, Any]) -> bool | ToolDenied:
    """Build the pydantic-ai approval result, preserving why it was refused.

    Without the flagged reason the agent only learns that the call was denied,
    and tends to retry the same call or a near copy of it.
    """
    if approval.get("approved"):
        return True

    feedback = str(approval.get("feedback") or "").strip()
    flagged = _flagged_reason(approval)
    if not flagged:
        if not feedback:
            return ToolDenied()
        return ToolDenied(
            message=f"The user denied this tool call and provided guidance: {feedback}"
        )
    message = f"The user denied this tool call after it was flagged as risky: {flagged}"
    if feedback:
        message += f"\nThe user's guidance: {feedback}"
    message += (
        "\nDo not retry the same action. Address the concern another way, or ask "
        "the user how to proceed."
    )
    return ToolDenied(message=message)


def _preserve_partial_response(messages: list, full_response: str) -> list:
    """Append generated text as a ModelResponse when the stream didn't emit one.

    Some streams finish without handing off the final ``ModelResponse``.
    Preserve the visible assistant text so the next turn (and the display log)
    can continue from it. No-op when ``messages``
    already ends in a ``ModelResponse`` or there's nothing to preserve.
    """
    if not full_response.strip():
        return messages

    from pydantic_ai.messages import ModelResponse, TextPart

    messages = list(messages or [])
    if not messages or not isinstance(messages[-1], ModelResponse):
        logger.debug(
            "[ChatProcessor] Preserving partial assistant text for "
            "stream missing its final response: {} chars",
            len(full_response),
        )
        messages.append(ModelResponse(parts=[TextPart(content=full_response.strip())]))
    return messages


def _history_to_snapshot(messages: list, full_response: str, deps: Any) -> list:
    """The history a finished turn persists.

    A rolled-back heartbeat has nothing to preserve: re-attaching its
    HEARTBEAT_OK here is what used to leak it into the transcript.
    """
    if getattr(deps, "is_suspended", False) or getattr(
        deps, "heartbeat_rolled_back", False
    ):
        return messages
    return _preserve_partial_response(messages, full_response)


def _is_denied_tool_return(content: Any) -> bool:
    if isinstance(content, ToolDenied):
        return True
    if isinstance(content, dict) and content.get("kind") == "tool-denied":
        return True
    text = str(content or "").strip().lower()
    return text.startswith("the tool call was denied") or text.startswith(
        "the user denied this tool call"
    )


# User-facing notice when image(s) were dropped because the active model lacks
# vision. Deliberately free of tool jargon — the directive to actually call
# analyze_visual goes to the model via a hidden <system-reminder> built from
# ``STRIPPED_IMAGE_REMINDER_TEMPLATE`` (in suzent.prompts).
STRIPPED_IMAGE_NOTICE_TEMPLATE = """\
The current model ({model_id}) can't read images. {count} image(s) were not \
sent, but the assistant can still inspect them with analyze_visual."""

ATTACHMENT_PROCESSING_ERROR_NOTICE = (
    "Failed to process one or more attachments. Please upload them again."
)

APPROVAL_EXPIRED_NOTICE = (
    "This approval had already expired, so nothing was run. Send a message to continue."
)


def _stripped_image_notice(model_id: str | None, count: int) -> str:
    """Render the user-facing notice for image(s) dropped from a blind model.

    Shown as an in-chat ``notice`` row and as the ``image_not_supported``
    custom event's message (see :func:`_stripped_image_reminder` for the
    model-facing counterpart).
    """
    return STRIPPED_IMAGE_NOTICE_TEMPLATE.format(model_id=model_id, count=count)


def _stripped_image_reminder(agent_paths: list[str]) -> str | None:
    """Render the hidden model-only directive, or ``None`` if nothing stripped."""
    if not agent_paths:
        return None
    from suzent.prompts import STRIPPED_IMAGE_REMINDER_TEMPLATE

    return STRIPPED_IMAGE_REMINDER_TEMPLATE.format(
        count=len(agent_paths),
        paths=", ".join(agent_paths),
    )


def _upload_index_reminder(
    agent_paths: list[str], *, is_focal: bool = False
) -> str | None:
    """Ask the model to handle this turn's uploads, or ``None`` if there were none."""
    if not agent_paths:
        return None
    if is_focal:
        from suzent.prompts import FOCAL_UPLOAD_REMINDER_TEMPLATE

        return FOCAL_UPLOAD_REMINDER_TEMPLATE.format(
            count=len(agent_paths),
            paths=", ".join(agent_paths),
        )
    from suzent.prompts import UPLOAD_INDEX_REMINDER_TEMPLATE

    return UPLOAD_INDEX_REMINDER_TEMPLATE.format(
        count=len(agent_paths),
        paths=", ".join(agent_paths),
    )


def build_steering_text(steer_message: str) -> str:
    """Render an interruption into the prompt text appended to history.

    Steering re-enters ``process_turn`` with an empty ``message_content``, so the
    ingress sanitizer there never sees this string, and the tool-output processor
    deliberately skips ``UserPromptPart``. This is the only place it can be
    sanitized, which is why the wrapping lives in one testable function rather
    than inline at the call site.
    """
    from suzent.core.system_reminder import (
        sanitize_untrusted_text,
        wrap_in_system_reminder,
    )
    from suzent.prompts import STEER_REMINDER

    return (
        f"{wrap_in_system_reminder(STEER_REMINDER)}\n"
        f"{sanitize_untrusted_text(steer_message).strip()}"
    )


class ModelStalledError(RuntimeError):
    """The model went quiet or dropped the connection before the turn ended."""


class ChatProcessor:
    """Encapsulates the lifecycle of a single conversation turn."""

    @staticmethod
    async def _record_outside_vault_changes() -> None:
        from suzent.memory.vault_history import get_history

        if history := get_history():
            await history.record_outside_changes()

    @staticmethod
    async def _commit_vault_changes(chat_id: str) -> None:
        """One commit for what this turn changed in the vault, naming the chat."""
        from suzent.memory.vault_history import get_history

        history = get_history()
        if not history:
            return
        title = ""
        try:
            title = (
                get_database().get_chat_titles([chat_id]).get(chat_id) or ""
            ).strip()
        except Exception:
            pass
        await history.commit(
            f"Chat: {title}" if title else "Chat", trailers={"Chat": chat_id}
        )

    async def process_turn(
        self,
        chat_id: str,
        user_id: str,
        message_content: str,
        files: List[Any] = None,
        file_mentions: List[Any] = None,
        config_override: Dict = None,
        is_social: bool = False,
        resume_approvals: List[Dict] = None,
        is_heartbeat: bool = False,
        _message_history_override: list = None,
        _runtime_prompt_prefix: str = "",
        system_reminders: list[str] = None,
        incoming_citation_sources: list[dict] = None,
        counts_toward_goal: Optional[bool] = None,
        prompt_context: list[str] | None = None,
        approvals_already_resolved: bool = False,
        model_images: list[BinaryContent] | None = None,
        message_origin: MessageOrigin | None = None,
    ) -> AsyncGenerator[str, None]:
        """
        Process a user message turn:
        1. Context & Agent Setup
        2. Attachment Processing
        3. Response Streaming (pydantic-ai async)
        4. Background Tasks (Memory, Compression, Persistence)
        """

        replay_queue = get_background_queue(chat_id)

        # An explanation still being written for an approval card is no longer
        # needed once the chat moves on, the user's answer included.
        from suzent.permissions.auto.explanations import cancel_explanations

        cancel_explanations(chat_id)

        # 0. Wait for any pending post-processing from the previous turn to finish.
        # This prevents resuming with a stale message history from the DB if the user
        # approves/denies a tool call (or steers) very quickly.
        try:
            from suzent.core.task_registry import wait_for_background_task_prefix

            await wait_for_background_task_prefix(
                f"post_process_{chat_id}_", timeout=10.0
            )
        except Exception as e:
            logger.warning(f"Error waiting for previous post-processing: {e}")

        # What the user typed, before reminders are folded into the prompt:
        # a background turn starts with none, however much context it carries.
        typed_message = message_content or ""
        status_turn: Optional[int] = None
        if not is_heartbeat:
            from suzent.core.chat_status import begin_turn

            try:
                status_turn = begin_turn(chat_id, typed_message)
            except Exception as e:
                logger.debug(f"[chat_status] reopen skipped for {chat_id}: {e}")

        # 1. Configuration
        logger.debug(f"[ChatProcessor] Starting process_turn for chat_id={chat_id}")
        config = {
            "_user_id": user_id,
            "_chat_id": chat_id,
            "memory_enabled": CONFIG.memory_enabled,
        }
        if config_override:
            config.update(config_override)

        from suzent.core.focal_agent import apply_focal_tool_policy

        apply_focal_tool_policy(config, chat_id)

        # RepoContext is constructed with static filesystem roots, so include the
        # resolved project/working-tree identity in the stable agent config. This
        # prevents a cached agent from carrying one project's instructions into
        # another project that happens to use the same model and tools.
        from suzent.core.repository_context import (
            discover_skill_roots,
            resolve_repository_context,
        )

        repository_context = resolve_repository_context(
            chat_id,
            config.get("cwd"),
            custom_volumes=config.get("sandbox_volumes"),
        )
        config["_project_context_dir"] = str(repository_context.project_dir)
        config["_working_context_dir"] = str(repository_context.working_dir)
        config["_repository_root"] = (
            str(repository_context.repository_root)
            if repository_context.repository_root is not None
            else None
        )
        # SkillTool equipment is decided once, in create_agent. Without this in
        # the stable config, enabling a skill updates persistence but reuses a
        # cached agent that has no SkillTool — and the prompt would then point
        # at a tool the run does not actually have.
        #
        # Read through the same per-chat manager build_agent_deps uses, not the
        # global singleton: toggle_skill persists through a per-chat manager and
        # never reloads the singleton, so the singleton's answer can be stale
        # for the life of the process.
        skill_tool_denied = "SkillTool" in set(config.get("denied_tools") or [])
        if skill_tool_denied:
            config["_skills_enabled"] = False
            config["_has_discovered_skills"] = False
        else:
            try:
                from suzent.skills.manager import get_skill_manager_for_chat

                # Resolves skill folders on disk, some of them on synced
                # drives that took seconds to answer on the event loop.
                skill_manager = await asyncio.to_thread(
                    get_skill_manager_for_chat,
                    chat_id,
                    config.get("cwd"),
                    custom_volumes=config.get("sandbox_volumes"),
                    sandbox_enabled=config.get("sandbox_enabled", True),
                )
                config["_skills_enabled"] = bool(skill_manager.has_enabled_skills())
            except Exception as e:
                logger.debug(f"Could not read skill enablement for {chat_id}: {e}")
                config["_skills_enabled"] = False

            config["_has_discovered_skills"] = bool(
                await asyncio.to_thread(discover_skill_roots, repository_context)
            )

        if config.get("memory_enabled") and os.getenv("SUZENT_RUN_MODE") == "service":
            from suzent.memory.lifecycle import init_memory_system

            await init_memory_system()

        # 2. Get Agent
        logger.debug("[ChatProcessor] Calling get_or_create_agent")
        try:
            agent = await get_or_create_agent(config)
            logger.debug(f"[ChatProcessor] Agent obtained: {type(agent)}")
        except Exception as e:
            logger.error(f"[ChatProcessor] get_or_create_agent failed: {e}")
            raise
        record_turn_config(chat_id, config, getattr(agent, "_model_id", None))

        # 3. Build AgentDeps (replaces inject_chat_context)
        running_loop = asyncio.get_running_loop()
        deps = await asyncio.to_thread(
            build_agent_deps,
            chat_id=chat_id,
            user_id=user_id,
            config=config,
        )
        if (
            getattr(deps, "channel_manager", None) is not None
            and getattr(deps, "event_loop", None) is None
        ):
            # Desktop social fallback inside build_agent_deps cannot read
            # asyncio.get_running_loop() from the worker thread; restore the
            # owning loop here without changing build_agent_deps' call signature.
            deps.event_loop = running_loop
        deps.model_id = getattr(agent, "_model_id", None) or config.get("model")
        deps.incoming_citation_sources = list(incoming_citation_sources or [])
        deps.message_origin = None if resume_approvals else message_origin
        # System/forked chats never persist agent_state — they reset before each run.
        deps.stateless = self._is_system_chat(chat_id)
        if not deps.stateless:
            await self._record_outside_vault_changes()

        # 4. Restore message history from DB (or use override for steer)
        message_history = _message_history_override
        _agent_state_before: Optional[bytes] = None
        _messages_before: list = []
        if message_history is not None:
            # Reminder providers read what they already sent from here.
            deps.last_messages = message_history
        else:
            try:

                def _restore_history():
                    db = get_database()
                    # The state comes back as the log's JSON values, not bytes,
                    # and the restored messages become the base the turn's saves
                    # dump only their new tail against.
                    chat = db.get_chat(chat_id, dumped_state=True)
                    if not chat:
                        return None, [], [], None, False
                    agent_state_before = chat.agent_state
                    messages_before = list(chat.messages or [])
                    citation_sources = collect_citation_sources(messages_before)
                    restored_history = None
                    synthesized_used = False
                    if chat.agent_state:
                        state = deserialize_state(chat.agent_state, chat_id=chat_id)
                        if state and state.get("message_history"):
                            restored_history = _drop_unanswered_scheduled_triggers(
                                state["message_history"]
                            )
                    elif messages_before:
                        from suzent.core.fork import _state_from_display_messages

                        synthesized = _state_from_display_messages(messages_before)
                        if synthesized:
                            state = deserialize_state(synthesized)
                            if state and state.get("message_history"):
                                restored_history = _drop_unanswered_scheduled_triggers(
                                    state["message_history"]
                                )
                                synthesized_used = True
                    return (
                        agent_state_before,
                        messages_before,
                        citation_sources,
                        restored_history,
                        synthesized_used,
                    )

                (
                    _agent_state_before,
                    _messages_before,
                    _historical_citations,
                    _restored_history,
                    _synthesized_used,
                ) = await asyncio.to_thread(_restore_history)
                deps.historical_citation_sources = _historical_citations
                if _restored_history:
                    message_history = _restored_history
                    deps.last_messages = message_history
                    if _synthesized_used:
                        logger.debug(
                            f"Synthesized {len(message_history)} messages from display rows for chat {chat_id}"
                        )
                    else:
                        logger.debug(
                            f"Restored {len(message_history)} messages for chat {chat_id}"
                        )
            except Exception as e:
                logger.error(f"Error restoring message history: {e}")

        # Handle /retry and /retry-edit before anything else so they can restore
        # state and replay. Returns a replay generator, or None if not a retry cmd.
        retry_stream = self._handle_retry_command(
            chat_id=chat_id,
            user_id=user_id,
            message_content=message_content,
            config=config,
            is_social=is_social,
            resume_approvals=resume_approvals,
            is_heartbeat=is_heartbeat,
            message_origin=message_origin,
        )
        if retry_stream is not None:
            async for chunk in retry_stream:
                yield chunk
            return

        retry_checkpoint_id: str | None = None
        # Save retry checkpoint now that we have the pre-turn state.
        # Skip for resume/heartbeat/steer flows.
        if (
            not resume_approvals
            and not is_heartbeat
            and (message_content or files or system_reminders)
            and _message_history_override is None
        ):
            try:
                from suzent.core.retry import save_retry_checkpoint

                serializable_files = [f for f in (files or []) if isinstance(f, dict)]
                retry_checkpoint_id = save_retry_checkpoint(
                    chat_id=chat_id,
                    agent_state_before=_agent_state_before,
                    messages_before=_messages_before,
                    user_message=message_content,
                    user_files=serializable_files,
                    config_snapshot={
                        k: v for k, v in config.items() if not k.startswith("_")
                    },
                    turn_input={
                        "system_reminders": list(system_reminders or []),
                        "prompt_context": list(prompt_context or []),
                        "incoming_citation_sources": list(
                            incoming_citation_sources or []
                        ),
                        "file_mentions": list(file_mentions or []),
                    },
                )
            except Exception as _ckpt_err:
                logger.debug(f"[retry] checkpoint save skipped: {_ckpt_err}")

        # 5. Attachment Handling
        agent_images = []
        attachment_context = ""
        # Names of images stripped because the active model lacks vision. They
        # stay on disk and readable via analyze_visual (a separate vision-role
        # model), so we keep a note in the prompt and warn the UI afterwards.
        stripped_image_names: list[str] = []
        stripped_image_paths: list[str] = []
        uploaded_paths: list[str] = []

        from suzent.core.model_registry import get_model_registry

        _model_id = getattr(agent, "_model_id", None)
        _vision_ok = bool(_model_id) and get_model_registry().supports_vision(_model_id)

        if files:
            logger.debug(f"[ChatProcessor] Processing {len(files)} files")
            try:
                custom_volumes = get_effective_volumes([])
                sandbox_enabled = config.get("sandbox_enabled", CONFIG.sandbox_enabled)
                resolver = PathResolver(
                    chat_id=chat_id,
                    sandbox_enabled=sandbox_enabled,
                    custom_volumes=custom_volumes,
                )

                uploads_virtual_path = "/workspace/uploads"
                uploads_host_path = resolver.resolve(uploads_virtual_path)
                # What the agent is told, in the vocabulary of the filesystem it
                # actually has. In host mode the environment section tells it not
                # to use virtual paths, so handing it one here contradicts the
                # instruction and only works because PathResolver quietly
                # translates — shell tools have no such translation, so the same
                # path fails the moment the agent reaches for one.
                uploads_agent_path = (
                    uploads_virtual_path if sandbox_enabled else str(uploads_host_path)
                )
                uploads_host_path.mkdir(parents=True, exist_ok=True)

                for file_item in files:
                    if isinstance(file_item, dict):
                        if "source_path" in file_item:
                            # Forwarded attachment (e.g. Regent dispatch): copy into target uploads
                            result = self._process_forwarded_attachment(
                                file_item, uploads_host_path, uploads_agent_path
                            )
                        elif "mime_type" in file_item:
                            # It's an AG-UI pre-uploaded file
                            v_path = file_item.get("path")
                            _host = str(resolver.resolve(v_path)) if v_path else None
                            result = {
                                "final_path": _host,
                                # The client speaks virtual paths; the agent is
                                # told the one its own tools accept.
                                "agent_path": (
                                    v_path if (sandbox_enabled or not _host) else _host
                                ),
                                "filename": file_item.get("filename"),
                                "is_image": file_item.get("mime_type", "").startswith(
                                    "image/"
                                ),
                            }
                        else:
                            # It's a social tool attachment
                            result = self._process_social_attachment(
                                file_item, uploads_host_path, uploads_agent_path
                            )
                    else:
                        result = await self._process_upload_file(
                            file_item, uploads_host_path, uploads_agent_path
                        )

                    if result["agent_path"]:
                        uploaded_paths.append(result["agent_path"])

                    if result["is_image"] and not _vision_ok:
                        # Active model can't read images — don't ship raw bytes
                        # (the provider would reject them). Keep the file on disk
                        # and record the virtual path so we can tell the model, via
                        # a hidden system reminder, to inspect it with analyze_visual
                        # (the directive must not appear in the user's bubble).
                        name = result.get("filename") or result["agent_path"]
                        stripped_image_names.append(name)
                        stripped_image_paths.append(result["agent_path"])
                    elif result["is_image"]:
                        try:
                            with open(result["final_path"], "rb") as f:
                                image_data = f.read()
                            ext = Path(result["final_path"]).suffix.lstrip(".")
                            media_type = f"image/{ext}" if ext else "image/png"
                            agent_images.append(
                                BinaryContent(data=image_data, media_type=media_type)
                            )
                            attachment_context += (
                                f"\n[User attached an image: {result['agent_path']}]"
                            )
                        except Exception as e:
                            logger.error(f"Failed to load image: {e}")
                            attachment_context += f"\n[Failed to load attached image: {result.get('filename')}]"
                    elif result["agent_path"]:
                        attachment_context += (
                            f"\n[User attached a file: {result['agent_path']}]"
                        )

            except Exception as e:
                logger.error(f"Failed to process attachments: {e}")
                if chat_id:

                    def _persist_attachment_error() -> None:
                        db = get_database()
                        chat = db.get_chat(chat_id)
                        if chat is not None:
                            updated_messages = _append_command_messages(
                                list(chat.messages or []),
                                message_content,
                                ATTACHMENT_PROCESSING_ERROR_NOTICE,
                            )
                            db.update_chat(chat_id, messages=updated_messages)

                    try:
                        await asyncio.to_thread(_persist_attachment_error)
                    except Exception as persist_error:
                        logger.debug(
                            "Failed to persist attachment error notice for {}: {}",
                            chat_id,
                            persist_error,
                        )
                async for chunk in _emit_notice_stream(
                    chat_id, ATTACHMENT_PROCESSING_ERROR_NOTICE
                ):
                    yield chunk
                return

        if model_images:
            if _vision_ok:
                agent_images.extend(model_images)
            else:
                logger.debug(
                    "[ChatProcessor] Dropped {} model-only image(s): {} has no vision",
                    len(model_images),
                    _model_id,
                )

        attachment_context += build_chat_mention_context(message_content or "")

        if file_mentions:
            attachment_context += _build_file_mention_context(file_mentions)

        if stripped_image_names:
            _vision_notice = _stripped_image_notice(
                _model_id, len(stripped_image_names)
            )
            # Emit a live custom event so the notice shows immediately, AND
            # persist it to the chat's display log so it survives the post-stream
            # reload (loadChat force-replaces local state from the server
            # snapshot, which only contains messages written to the DB).
            yield _encode_custom_event(
                "image_not_supported",
                {
                    "chat_id": chat_id,
                    "model": _model_id,
                    "files": stripped_image_names,
                    "message": _vision_notice,
                },
            )
            if chat_id:
                try:
                    get_database().append_chat_message(
                        chat_id,
                        {"role": "notice", "content": f"⚠️ {_vision_notice}"},
                    )
                except Exception as _notice_err:
                    logger.debug(
                        f"Failed to persist image_not_supported notice: {_notice_err}"
                    )

        # 6. Prepare Prompt or Resume
        from pydantic_ai.messages import ModelRequest

        if message_history is None:
            message_history = []

        # Note: automatic context compaction now runs as a pydantic-ai history
        # processor (see make_compaction_history_processor), which fires before every
        # model request within the run — covering both turn-start and mid-run growth.
        # The processed (compacted) history flows back through result.all_messages(),
        # so turn-end persistence snapshots it. The old pre-turn compaction block was
        # removed as redundant.

        # `/skill <name> ...` runs the agent rather than answering the turn, so
        # it bypasses dispatch and rides in with that skill's instructions.
        invoked_skill_name: str | None = None
        skill_context = None
        if (
            message_content
            and message_content.lstrip().lower().startswith("/skill")
            and not resume_approvals
            and not is_heartbeat
        ):
            from suzent.core.commands.skill import resolve_skill_invocation

            resolved_skill = resolve_skill_invocation(
                message_content,
                deps.skill_manager,
                sandbox_enabled=deps.sandbox_enabled,
            )
            if resolved_skill is not None:
                invoked_skill_name, skill_context = resolved_skill

        # Universal slash command dispatch (before history is modified or agent runs)
        if (
            message_content
            and not resume_approvals
            and not files
            and not is_heartbeat
            and skill_context is None
        ):
            from suzent.core.commands import (
                dispatch as _dispatch_command,
                CommandContext as _CmdCtx,
            )

            # Determine surface origin
            origin_surface = "cli" if config.get("surface") == "cli" else "frontend"
            if is_social:
                origin_surface = "social"

            # A slash command answers the turn by itself: the agent never runs,
            # so nothing installs a cancellation control and a stop accepted for
            # this run would sit unread on the replay while a long command --
            # /compact, anything that reaches a remote node -- ran to the end.
            # Take it here instead. Before the command, declining to run it is
            # the stop; after it, the work is done and the ending is all that is
            # left to give, but the client is owed that either way.
            stopped = claim_pending_stop(current_run_replay.get())
            if stopped:
                notice = "⏹ Stopped before the command ran."
                # The same rows the command path writes. Without them the turn
                # still promises the reload is trustworthy, and that reload
                # comes back missing both the command and this notice.
                _report_command_persistence(
                    _persist_command_pair(chat_id, message_content, notice)
                )
                async for chunk in _emit_notice_stream(
                    chat_id, notice, stopped=stopped
                ):
                    yield chunk
                return

            # Past the point where a stop can be accepted for this run. The
            # command is a plain await with nothing watching it -- /compact, or
            # anything that reaches a remote node, holds it -- so a stop
            # deferred onto the replay now would be read only once the work was
            # already done, after the client had been told it was applied.
            # Refusing it there is the honest answer. `prompt_in_flight` is
            # False beside it because this run has no prompt at the agent, and
            # cancelling the chat's session for it would reach whatever else
            # that session is running.
            command_replay = current_run_replay.get()
            was_started = False
            was_in_flight: bool | None = None
            if command_replay is not None:
                was_started = command_replay.producer_started
                was_in_flight = command_replay.prompt_in_flight
                command_replay.producer_started = True
                command_replay.prompt_in_flight = False

            cmd_result = None
            try:
                cmd_result = await _dispatch_command(
                    _CmdCtx(chat_id=chat_id, user_id=user_id, surface=origin_surface),
                    message_content,
                )
            finally:
                # Only a command that answered the turn is unstoppable, and
                # every other message comes back through here: an ordinary
                # prompt, an unrecognized slash command. That turn goes on to
                # the agent, with reminders and a memory lookup before anything
                # installs a control -- a window a stop must still be able to
                # reach, or the client is answered 404 for a turn that runs.
                if command_replay is not None and cmd_result is None:
                    command_replay.producer_started = was_started
                    command_replay.prompt_in_flight = was_in_flight
            if cmd_result is not None:
                _report_command_persistence(
                    _persist_command_pair(chat_id, message_content, cmd_result)
                )

                async for chunk in _emit_notice_stream(
                    chat_id,
                    cmd_result,
                    stopped=claim_pending_stop(current_run_replay.get()),
                ):
                    yield chunk
                return

        # A new user or autonomous continuation turn supersedes unanswered tool
        # calls left by an interrupted stream. Give those calls terminal results
        # before appending the next prompt so restored history cannot keep
        # advertising stale approval.
        if (
            not resume_approvals
            and not is_heartbeat
            and _message_history_override is None
            and (message_content or files or system_reminders)
        ):
            message_history, cancelled_tool_call_ids = _cancel_unprocessed_tool_calls(
                message_history,
                "the conversation continued after the previous run was interrupted",
            )
            if cancelled_tool_call_ids:
                await remove_pending_approvals(chat_id, cancelled_tool_call_ids)
                logger.info(
                    "Cancelled {} abandoned tool call(s) before continuing chat {}",
                    len(cancelled_tool_call_ids),
                    chat_id,
                )

        # --- System Reminder Injection (includes per-turn RAG hook when memory enabled) ---
        from suzent.core.system_reminder import (
            build_combined_reminder,
            make_user_prompt_part,
            sanitize_untrusted_text,
            wrap_in_system_reminder,
        )

        # Neutralize reminder delimiters in everything we did not author, before
        # the genuine reminder is appended below. Otherwise a user message or an
        # attachment carrying its own delimiters would be indistinguishable from
        # runtime context once concatenated.
        message_content = sanitize_untrusted_text(message_content)
        attachment_context = sanitize_untrusted_text(attachment_context)

        # Pass the raw user message so per-turn hooks (e.g. dynamic RAG retrieval)
        # are invoked. Heartbeats and pure tool-resume turns pass None so those
        # hooks are skipped automatically.
        _turn_message = (
            message_content
            if (
                message_content
                and message_content.strip()
                and not is_heartbeat
                and not resume_approvals
            )
            else None
        )
        # Chargeable-turn test, kept separate from _turn_message. That value
        # answers "should per-turn retrieval hooks run", which needs query text;
        # this answers "did the user ask for work", which a file alone does. An
        # attachment-only prompt runs the agent and can trigger continuation, so
        # it has to spend a slot.
        _is_user_turn = bool(
            ((message_content and message_content.strip()) or files)
            and not is_heartbeat
            and not resume_approvals
        )
        _counts_toward_goal = (
            _is_user_turn if counts_toward_goal is None else counts_toward_goal
        )

        from suzent.tools.plan_hooks import active_goal_identity, advance_goal_turn

        # Pinned at turn start: a goal the agent creates mid-turn did not cost
        # this turn anything, and charging it can pause a max_turns=1 goal
        # before it runs a single step.
        _goal_at_start = (
            active_goal_identity(chat_id)
            if _counts_toward_goal and not is_heartbeat
            else None
        )

        pending_trigger_rows: list[dict] = []
        # Trigger rows written to the display log before the run starts. The
        # frontend reloads that log the moment the stream opens, which is before
        # they land, so the stream itself has to announce them.
        presaved_triggers: list[str] = []
        # Shared with the streaming layer so the draft row this run writes can
        # be told apart from a previous turn's answer when placing the trigger.
        stream_run_id = str(uuid.uuid4())
        deps.display_run_id = stream_run_id
        display_trigger = None
        if system_reminders and not (message_content and message_content.strip()):
            # The constituents, not a join. build_combined_reminder has to match
            # these against the same strings arriving as fragments, and a join
            # cannot be taken back apart once a reminder contains the separator.
            display_trigger = [r.strip() for r in system_reminders if r and r.strip()]
        # Stateless chats (dream, sub-agents) run a fixed, self-contained prompt and
        # must not receive skill-discovery / plan / RAG reminders — that ambient
        # chatter (e.g. the suzent-automation skill hint) is what made the dream agent
        # hallucinate "this scheduled task already fired, skip it" and no-op.
        # A non-vision model can't see the stripped image(s); tell it (invisibly
        # to the user) to inspect them via analyze_visual. Merge into the adhoc
        # reminders so it rides the normal hidden <system-reminder> channel.
        _adhoc_reminders = list(system_reminders or [])
        _vision_reminder = _stripped_image_reminder(stripped_image_paths)
        if _vision_reminder:
            _adhoc_reminders.append(_vision_reminder)
        from suzent.core.focal_agent import is_focal_chat_id

        _upload_reminder = _upload_index_reminder(
            uploaded_paths, is_focal=is_focal_chat_id(chat_id)
        )
        if _upload_reminder:
            _adhoc_reminders.append(_upload_reminder)
        visible_prompt = message_content
        reminder = await build_combined_reminder(
            chat_id,
            deps,
            adhoc_reminders=_adhoc_reminders,
            user_message=_turn_message,
            display_trigger=display_trigger,
        )
        if reminder:
            if message_content and message_content.strip():
                message_content = f"{message_content}\n\n{reminder}"
            else:
                message_content = reminder
        if prompt_context and message_content and message_content.strip():
            # Background a client sent for the model alone, such as the room an
            # editor or workspace is relaying from. It is the turn's input rather
            # than ambient chatter, so it bypasses the reminder budget that would
            # cut it, and it leads so the request reads as what follows it.
            background = "\n\n".join(
                part.strip() for part in prompt_context if part and part.strip()
            )
            if background:
                from suzent.core.context_usage import register_context_source

                register_context_source(
                    deps,
                    sanitize_untrusted_text(background),
                    "messages",
                    "client_prompt_context",
                )
                message_content = (
                    f"{wrap_in_system_reminder(background)}\n\n{message_content}"
                )
        if skill_context:
            # A block of its own, not an ad-hoc reminder: the reminder budget
            # would truncate a typical skill, and the user asked for all of it.
            from suzent.core.context_usage import register_context_source

            register_context_source(
                deps,
                sanitize_untrusted_text(skill_context).strip(),
                "skills",
                invoked_skill_name or "skill_invocation",
            )
            message_content = (
                f"{message_content}\n{wrap_in_system_reminder(skill_context)}"
            )

        # Only append a new user message if there's actual content or attachments
        # (For stateless resume, we might just be submitting tool results)
        full_prompt = ""
        if message_content or files or _runtime_prompt_prefix:
            full_prompt = message_content + attachment_context
            # Steering text authored (and sanitized) by process_steer. It shares
            # the attachments' request so the transcript shows one message with
            # its images, not the steer followed by an empty bubble holding them.
            prompt_text = "\n\n".join(
                text for text in (_runtime_prompt_prefix, full_prompt) if text
            )
            if agent_images:
                content = [prompt_text, *agent_images]
            else:
                content = prompt_text
            parts = [make_user_prompt_part(content, runtime_authored=True)]
            new_request = ModelRequest(
                parts=parts,
                metadata={"context_sources": dict(deps.context_sources)},
            )
            deps.turn_start_index = len(message_history)
            message_history.append(new_request)

            pending_trigger_rows.extend(
                trigger_rows_for_snapshot(full_prompt, is_heartbeat, parts[0])
            )

            # A turn started by a hidden message (another agent's request, a
            # wake-up) has nothing in the display log until it ends, so a session
            # Regent started showed its reply with no sign of what was asked.
            if self._is_subagent_chat(chat_id):
                await asyncio.to_thread(
                    _presave_turn_rows,
                    chat_id,
                    visible_prompt,
                    pending_trigger_rows,
                )
                presaved_triggers = [row["content"] for row in pending_trigger_rows]
            elif display_trigger and pending_trigger_rows:
                # Revisioned, unlike the sub-agent path: a stateful chat's
                # previous turn may still be finalizing, and would otherwise
                # replace the display log and drop this row mid-stream.
                await asyncio.to_thread(
                    get_database().append_display_rows,
                    chat_id,
                    pending_trigger_rows,
                )
                presaved_triggers = [row["content"] for row in pending_trigger_rows]

        # Handle stateless resume
        deferred_tool_results = None
        permission_resolutions: list[dict[str, Any]] = []
        if resume_approvals:
            from pydantic_ai.messages import ToolCallPart
            from pydantic_ai.tools import DeferredToolResults

            tool_calls_by_id = {
                part.tool_call_id: part
                for message in message_history or []
                for part in message.parts
                if isinstance(part, ToolCallPart) and part.tool_call_id
            }
            tool_names = {
                tcid: part.tool_name for tcid, part in tool_calls_by_id.items()
            }
            requested_tool_call_ids = [
                str(app.get("tool_call_id") or app.get("request_id"))
                for app in resume_approvals
                if app.get("tool_call_id") or app.get("request_id")
            ]
            if not approvals_already_resolved:
                resume_approvals = await asyncio.to_thread(
                    _resolve_resume_approval_actions, chat_id, resume_approvals
                )
                resolved_tool_call_ids = {
                    str(app.get("tool_call_id") or app.get("request_id") or "")
                    for app in resume_approvals
                    if app.get("tool_call_id") or app.get("request_id")
                }
                if resolved_tool_call_ids:
                    await remove_pending_approvals(chat_id, resolved_tool_call_ids)
            deps.permission_feedback = [
                str(app.get("feedback")).strip()
                for app in resume_approvals
                if not app.get("approved") and str(app.get("feedback") or "").strip()
            ]
            approvals_dict = {}
            # Include policy-decided approvals cached when a previous stream
            # paused with a mixed auto/user approval batch.
            cached_auto = pop_pending_auto_approvals(chat_id)
            if cached_auto:
                approvals_dict.update(cached_auto)
            for app in resume_approvals:
                tool_call_id = app.get("tool_call_id") or app.get("request_id")
                if tool_call_id:
                    approvals_dict[tool_call_id] = _deferred_approval_result(app)
                    permission_resolutions.append(
                        permission_resolution(app, tool_names.get(tool_call_id, ""))
                    )

            pending_tool_call_ids = _collect_unprocessed_tool_call_ids(message_history)
            if approvals_dict and pending_tool_call_ids:
                approvals_dict = {
                    tcid: approved
                    for tcid, approved in approvals_dict.items()
                    if tcid in pending_tool_call_ids
                }
            elif approvals_dict and not pending_tool_call_ids:
                logger.info(
                    "Ignoring stale resume approvals for chat {}: no unprocessed tool calls remain",
                    chat_id,
                )
                approvals_dict = {}

            if requested_tool_call_ids and not any(
                tcid in approvals_dict for tcid in requested_tool_call_ids
            ):
                # None of the user's decisions can be applied. Running anyway
                # would start a fresh turn in which the model re-issues the call
                # under a new id, where policy rather than the user decides it.
                logger.warning(
                    "Rejecting resume for chat {}: approvals expired: {}",
                    chat_id,
                    requested_tool_call_ids,
                )
                # Settle the calls durably, not just in this stream: the client
                # reloads from the database once the stream ends, and a stored
                # card still awaiting approval would come straight back.
                message_history, cancelled_tool_call_ids = (
                    _cancel_unprocessed_tool_calls(
                        message_history or [], "its approval expired"
                    )
                )

                def _persist_expired_approvals(
                    history: list, expired_ids: list[str], cancelled: bool
                ) -> None:
                    db = get_database()
                    chat = db.get_chat(chat_id)
                    display_messages = _expire_display_tool_parts(
                        list(chat.messages or []) if chat else [],
                        set(expired_ids),
                        APPROVAL_EXPIRED_NOTICE,
                    )
                    display_messages.append(
                        {"role": "notice", "content": APPROVAL_EXPIRED_NOTICE}
                    )
                    db.update_chat(
                        chat_id,
                        messages=display_messages,
                        agent_state=dump_state(
                            history,
                            model_id=getattr(agent, "_model_id", None),
                            tool_names=getattr(agent, "_tool_names", []),
                            chat_id=chat_id,
                        )
                        if cancelled
                        else None,
                    )

                try:
                    await asyncio.to_thread(
                        _persist_expired_approvals,
                        message_history,
                        list(requested_tool_call_ids),
                        bool(cancelled_tool_call_ids),
                    )
                    if cancelled_tool_call_ids:
                        await remove_pending_approvals(chat_id, cancelled_tool_call_ids)
                except Exception as persist_err:
                    logger.warning(
                        "Failed to persist expired approvals for {}: {}",
                        chat_id,
                        persist_err,
                    )
                expired_events = [
                    (
                        "tool_approval_result",
                        {
                            "toolCallId": tcid,
                            "toolName": tool_names.get(tcid, ""),
                            "status": "expired",
                            "output": APPROVAL_EXPIRED_NOTICE,
                        },
                    )
                    for tcid in requested_tool_call_ids
                ]
                async for chunk in _emit_notice_stream(
                    chat_id, APPROVAL_EXPIRED_NOTICE, custom_events=expired_events
                ):
                    yield chunk
                return

            if approvals_dict:
                deferred_tool_results = DeferredToolResults(approvals=approvals_dict)

                # Also handle remembered policy updates from approval UI.
                for app in resume_approvals:
                    await record_permission_audit(
                        chat_id=chat_id,
                        tool_call_id=str(app.get("tool_call_id") or ""),
                        tool_name=str(app.get("tool_name") or "unknown"),
                        args=_coerce_approval_args(app.get("args")),
                        decision="allow" if app.get("approved") else "deny",
                        reason="User resolved a pending permission request",
                        reason_code="user_permission_action",
                        mode=str(getattr(deps, "permission_mode", "default")),
                        user_action=str(app.get("action_id") or "legacy"),
                        feedback=str(app.get("feedback") or "") or None,
                    )
                    permission_updates = app.get("_permission_updates")
                    if isinstance(permission_updates, list) and permission_updates:
                        _apply_permission_updates(
                            chat_id,
                            permission_updates,
                            getattr(deps, "permission_rules", None),
                        )

                resolved_for_precedents = _enrich_approvals_for_precedents(
                    resume_approvals,
                    approvals_dict,
                    tool_calls_by_id,
                )
                if resolved_for_precedents:
                    try:
                        updated_precedents = await asyncio.to_thread(
                            record_approval_precedents,
                            chat_id,
                            resolved_for_precedents,
                            database=get_database(),
                            fallback_existing=getattr(
                                deps, "approval_precedents", None
                            ),
                        )
                        deps.approval_precedents = list(updated_precedents)
                    except Exception as prec_err:
                        logger.warning(
                            "Failed to record approval precedents for chat {}: {}",
                            chat_id,
                            prec_err,
                        )
        else:
            # New user turn (not resume): clear any stale cached auto approvals.
            pop_pending_auto_approvals(chat_id)

        logger.debug(
            f"[ChatProcessor] Prompt prepared. Length: {len(full_prompt)}. Streaming..."
        )

        # 7. Pre-send tool result trimming. The run returns this trimmed history and
        # it is persisted, so the trimmer keeps it stable from turn to turn.
        from suzent.core.context_compressor import (
            ToolResultTrimmer,
            estimate_tokens,
            resolve_context_limit,
        )

        _budget = await asyncio.to_thread(
            estimate_tokens, message_history or [], resolve_context_limit(_model_id)
        )
        if _budget.over_hard:
            message_history = ToolResultTrimmer.apply_hard_clear(
                message_history, _budget
            )
        elif _budget.over_soft:
            message_history = ToolResultTrimmer.apply_soft_trim(
                message_history, _budget
            )

        # Debug-only prompt trace. Metadata by default: section names and sizes
        # say what the prompt was made of, which is what this is actually useful
        # for, without writing persona, user.md, MEMORY.md, the project
        # context.md and repository instructions to disk. File logging records
        # DEBUG unconditionally, so the previous full-text line put all of that
        # in the log on every single turn (AGENTS.md: never log secrets or PII).
        #
        # There is deliberately no flag to print the text. AGENTS.md states the
        # prohibition without qualification, and the prompt carries core memory,
        # permission feedback, sender names and project instructions — an opt-in
        # does not make writing that to disk acceptable, it just moves who is
        # responsible. The sha is enough to tell two turns apart, and the section
        # sizes are what the log was actually useful for.
        try:
            if logger._core.min_level <= 10:  # DEBUG
                import asyncio as _asyncio
                from suzent.prompts import resolve_system_prompt_sections

                _sections = await _asyncio.wait_for(
                    resolve_system_prompt_sections(
                        agent,
                        deps,
                        user_prompt=full_prompt or None,
                        message_history=message_history,
                    ),
                    timeout=5.0,
                )
                # Sizes only — no digest. A short unsalted hash of the prompt is
                # a verifier for its contents: with the other sections known or
                # predictable, someone holding the logs can hash candidate sender
                # names or permission feedback until one matches, and it links
                # identical private prompts across runs. chat_id already
                # correlates lines within a conversation.
                logger.debug(
                    "[SystemPrompt] chat={} chars={} sections={}",
                    chat_id,
                    sum(len(text) for _, text in _sections),
                    ", ".join(f"{name}:{len(text)}" for name, text in _sections),
                )
        except Exception as e:
            logger.debug(f"[SystemPrompt] Failed to resolve debug prompt: {e}")

        # 8. Stream Response
        full_response = ""
        stream_failed = False
        run_error = ""

        # Lets the next start continue this run if the backend stops mid-turn.
        # Stateless and heartbeat turns restart from scratch anyway, and a chat
        # app's turn would continue with nowhere to deliver its reply.
        resumable_run = not (is_heartbeat or is_social or self._is_system_chat(chat_id))
        if resumable_run:
            from suzent.core import run_resume

            await asyncio.to_thread(
                run_resume.begin_run, chat_id, stream_run_id, user_id, config
            )

        try:
            async for chunk in stream_agent_responses(
                agent,
                None,
                deps=deps,
                message_history=message_history,
                chat_id=chat_id,
                deferred_tool_results=deferred_tool_results,
                permission_resolutions=permission_resolutions,
                is_heartbeat=is_heartbeat,
                run_id=stream_run_id,
                presaved_triggers=presaved_triggers,
            ):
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
                            stream_failed = True
                            run_error = str(event_data.get("message") or "")
                except Exception:
                    pass

                yield chunk
        finally:
            if resumable_run:
                from suzent.core import run_resume

                await asyncio.to_thread(run_resume.end_run, chat_id, stream_run_id)
            # Persist a lightweight state snapshot immediately so a fast-following
            # turn can restore recent history even before heavy post-processing ends.
            #
            # System/forked chats (dream consolidation, sub-agents) are stateless by
            # design: every run is reset to a clean slate (see DreamRunner._reset_dream_chat).
            # Persisting their agent_state lets a previous run's history survive — and,
            # worse, a late finalize from the prior run can resurrect it AFTER the next
            # run's reset (a race), so the dream agent wakes up carrying 40+ messages of
            # unrelated chatter and hallucinates "I already did this, skip" — never
            # consolidating. Skip all agent_state persistence for these chats.
            snapshot_revision: Optional[int] = None
            _stateless_chat = self._is_system_chat(chat_id)
            try:
                snapshot_messages = getattr(deps, "last_messages", None)
                if snapshot_messages is None:
                    snapshot_messages = getattr(agent, "_last_messages", None)
                if snapshot_messages is None:
                    snapshot_messages = message_history

                snapshot_messages = _history_to_snapshot(
                    snapshot_messages, full_response, deps
                )

                # Stateless chats never snapshot agent_state (see note above).
                if not _stateless_chat:
                    snapshot_revision = await self._persist_agent_state_snapshot(
                        chat_id=chat_id,
                        messages=snapshot_messages or [],
                        model_id=getattr(agent, "_model_id", None),
                        tool_names=getattr(agent, "_tool_names", []),
                        append_display_messages=pending_trigger_rows,
                        draft_run_id=stream_run_id,
                        streamed_message=getattr(deps, "streamed_message", None),
                    )
                    if (
                        retry_checkpoint_id is not None
                        and snapshot_revision is not None
                    ):
                        from suzent.core.retry import record_retry_checkpoint_revision

                        await asyncio.to_thread(
                            record_retry_checkpoint_revision,
                            chat_id,
                            retry_checkpoint_id,
                            snapshot_revision,
                        )
            except Exception as e:
                logger.warning(
                    f"Failed to persist pre-postprocess state snapshot for {chat_id}: {e}"
                )
            if (
                snapshot_revision is not None
                and getattr(deps, "streamed_message", None) is not None
            ):
                from suzent.core.live_turn import settle_turn

                # The reply is in the chat now; its live copy has done its job.
                await settle_turn(chat_id, stream_run_id, landed=True)

            # The turn's prompt is still in the provider's cache now, so the
            # next compaction summary is cheapest and costs the user no wait.
            if (
                not _stateless_chat
                and not stream_failed
                and not getattr(deps, "is_suspended", False)
                and snapshot_messages
            ):
                from suzent.core.context_compressor import schedule_precompaction

                try:
                    schedule_precompaction(
                        chat_id,
                        snapshot_messages,
                        model_id=getattr(agent, "_model_id", None),
                        fallback_overhead=getattr(deps, "context_overhead_estimate", 0)
                        or 0,
                    )
                except Exception as e:
                    logger.warning(f"Could not schedule background compaction: {e}")

            # 9. Post-Processing (Background)
            # We use a background task so the SSE stream can close immediately
            # while heavy extraction/persistence runs.
            from suzent.core.task_registry import register_background_task

            postprocess_job_id = uuid.uuid4().hex

            def _make_post_process_coro():
                return self._post_process_turn(
                    chat_id=chat_id,
                    user_id=user_id,
                    message_content=message_content,
                    full_response=full_response,
                    stream_failed=stream_failed,
                    snapshot_messages=snapshot_messages,
                    snapshot_revision=snapshot_revision,
                    is_heartbeat=is_heartbeat,
                    deps=deps,
                    agent=agent,
                    postprocess_job_id=postprocess_job_id,
                )

            task_id = f"post_process_{chat_id}_{postprocess_job_id}"
            try:
                persistence_task = await register_background_task(
                    _make_post_process_coro(),
                    task_id=task_id,
                    description=f"Post-processing for chat {chat_id}",
                )
            except RuntimeError as e:
                logger.warning(
                    f"Primary post-process registration failed for {chat_id} ({task_id}): {e}. "
                    "Retrying with overflow tracking."
                )
                try:
                    persistence_task = await register_background_task(
                        _make_post_process_coro(),
                        task_id=f"{task_id}_overflow",
                        description=f"Post-processing overflow for chat {chat_id}",
                        allow_overflow=True,
                    )
                except Exception as overflow_error:
                    logger.warning(
                        f"Overflow registration failed for {chat_id} ({task_id}): {overflow_error}. "
                        "Falling back to untracked task."
                    )
                    # Last-resort fallback. This path should be rare because overflow
                    # registration bypasses max_concurrent but still respects shutdown.
                    persistence_task = asyncio.create_task(_make_post_process_coro())

            if replay_queue is not None:
                # The snapshot already merged this run's streamed draft into the
                # display log, which is all the finalize writes there too, so a
                # reload now shows the finished turn. Waiting for the finalize
                # instead kept the turn looking live, and queued messages held,
                # for as long as post-processing took. The next turn still waits
                # for post-processing itself (see the top of process_turn), and
                # the finalize's revision check still loses to a newer turn.
                # A heartbeat is excluded: its caller may roll the rows back
                # after the turn ends, so the reload must wait for that.
                snapshot_reloadable = (
                    snapshot_revision is not None
                    and getattr(deps, "streamed_message", None) is not None
                    and not is_heartbeat
                )
                if snapshot_reloadable:
                    landed: asyncio.Future[bool] = (
                        asyncio.get_running_loop().create_future()
                    )
                    landed.set_result(True)
                    replay_queue.replay.persistence = landed
                else:
                    replay_queue.replay.persistence = persistence_task

            # Charge the goal before continuation is allowed to look at the
            # budget. Doing it inside the background post-process raced this
            # block: the judge could read the previous count, start one more
            # autonomous run, and take the goal past max_turns.
            if _counts_toward_goal and not stream_failed and _goal_at_start:
                advance_goal_turn(chat_id, only_goal=_goal_at_start)

            # 10. Goal-mode continuation. After a normal turn, let the judge decide
            # whether to auto-continue toward a standing goal. Cheap no-op (one
            # indexed DB read) when no goal is active; never fires for heartbeats.
            if not is_heartbeat:
                try:
                    from suzent.core.goals import resolve_goal

                    resolved_goal = resolve_goal(chat_id)
                    if resolved_goal and resolved_goal[1].status == "active":
                        from suzent.core.goals import maybe_continue_goal

                        was_cancelled = bool(
                            getattr(deps, "cancel_event", None)
                            and deps.cancel_event.is_set()
                        )
                        await register_background_task(
                            maybe_continue_goal(
                                chat_id,
                                user_id,
                                full_response.strip(),
                                was_cancelled,
                                streamed_message=getattr(
                                    deps, "streamed_message", None
                                ),
                            ),
                            task_id=f"goal_continue_{chat_id}_{uuid.uuid4().hex}",
                            description=f"Goal continuation for chat {chat_id}",
                        )
                except Exception as e:
                    logger.debug(f"[goal] continuation scheduling skipped: {e}")

            # 11. Read where the chat now stands for the user, off the hot path.
            was_cancelled = bool(
                getattr(deps, "cancel_event", None) and deps.cancel_event.is_set()
            )
            # A background run has nobody watching it fail but Regent.
            if (
                status_turn is not None
                and stream_failed
                and not was_cancelled
                and not typed_message.strip()
            ):
                try:
                    from suzent.core.focal_agent import notify_focal_of_failed_turn

                    notify_focal_of_failed_turn(chat_id, status_turn, run_error)
                except Exception as e:
                    logger.debug(f"[focal] failure notice skipped for {chat_id}: {e}")
            if status_turn is not None and not stream_failed and not was_cancelled:
                try:
                    from suzent.core.chat_status import schedule_judgement

                    await schedule_judgement(
                        chat_id,
                        message_content,
                        full_response,
                        status_turn,
                        typed_message=typed_message,
                    )
                except Exception as e:
                    logger.debug(f"[chat_status] judging skipped for {chat_id}: {e}")
                try:
                    from suzent.core import phone_alerts

                    if await asyncio.to_thread(
                        phone_alerts.reply_is_alertable, chat_id
                    ):
                        phone_alerts.reply_ready(chat_id)
                except Exception as e:
                    logger.debug(f"[phone] reply alert skipped for {chat_id}: {e}")

    async def _post_process_turn(
        self,
        chat_id: str,
        user_id: str,
        message_content: str,
        full_response: str,
        stream_failed: bool,
        snapshot_messages: Optional[list],
        snapshot_revision: Optional[int],
        is_heartbeat: bool,
        deps: Any,
        agent: Any,
        postprocess_job_id: str,
    ) -> bool:
        """Background post-processing for a completed turn.

        Runs display rebuild + state persistence, then schedules memory
        extraction independently, tracking each step against the
        post-process job. Designed to run as a background task so the SSE stream
        can close immediately while this finishes.
        """
        from suzent.core.task_registry import register_background_task

        db = get_database()
        job_id = postprocess_job_id

        try:
            job_data = await asyncio.to_thread(
                db.create_postprocess_job,
                job_id=job_id,
                chat_id=chat_id,
                assigned_revision=snapshot_revision or 0,
                max_attempts=3,
            )
            if job_data:
                await asyncio.to_thread(db.start_postprocess_job, job_id)
        except Exception as e:
            logger.warning(f"Failed to create postprocess job {job_id}: {e}")

        try:
            last_messages = snapshot_messages or []

            # Streamed text must survive even when a successful stream never
            # handed its final ModelResponse back to the history collector.
            if not getattr(deps, "is_suspended", False):
                last_messages = _preserve_partial_response(last_messages, full_response)

            msg_count = len(last_messages) if last_messages else 0
            logger.debug(
                f"[ChatProcessor] Starting background post-processing for {chat_id}. "
                f"History length: {msg_count}"
            )

            is_suspended = getattr(deps, "is_suspended", False)
            compressed_messages = last_messages

            try:
                if is_suspended:
                    logger.debug(
                        f"[ChatProcessor] Skipping memory extraction for suspended run {chat_id}."
                    )
                    await asyncio.to_thread(
                        db.update_job_step_status,
                        job_id,
                        PostProcessStep.MEMORY,
                        StepStatus.SUCCESS,
                    )
                await asyncio.to_thread(
                    db.update_job_step_status,
                    job_id,
                    PostProcessStep.COMPRESS,
                    StepStatus.SUCCESS,
                )
            except Exception:
                pass

            persisted = False
            # B4+B5: Display Rebuild + State Persistence (display is integrated in _persist_state)
            try:
                persisted = await self._persist_state(
                    chat_id=chat_id,
                    messages=compressed_messages,
                    model_id=getattr(agent, "_model_id", None),
                    tool_names=getattr(agent, "_tool_names", []),
                    user_content=message_content,
                    agent_content=full_response,
                    skip_messages=is_heartbeat,
                    expected_revision=snapshot_revision,
                    postprocess_job_id=postprocess_job_id,
                    inline_a2ui_surfaces=getattr(deps, "inline_a2ui_surfaces", None),
                    display_run_id=getattr(deps, "display_run_id", None),
                    streamed_message=getattr(deps, "streamed_message", None),
                )
                if not persisted:
                    await asyncio.to_thread(
                        db.finalize_postprocess_job,
                        job_id,
                        PostProcessOutcome.SKIPPED_STALE,
                    )
                    return False
                await asyncio.to_thread(
                    db.update_job_step_status,
                    job_id,
                    PostProcessStep.PERSIST,
                    StepStatus.SUCCESS,
                )
                await asyncio.to_thread(
                    db.update_job_step_status,
                    job_id,
                    PostProcessStep.DISPLAY,
                    StepStatus.SUCCESS,
                )

            except Exception as e:
                logger.error(f"State persistence failed: {e}")
                await asyncio.to_thread(
                    db.update_job_step_status,
                    job_id,
                    PostProcessStep.PERSIST,
                    StepStatus.FAILED,
                    error=str(e),
                )
                await asyncio.to_thread(
                    db.update_job_step_status,
                    job_id,
                    PostProcessStep.DISPLAY,
                    StepStatus.FAILED,
                    error=str(e),
                )

            if persisted and not await asyncio.to_thread(self._is_system_chat, chat_id):
                await self._commit_vault_changes(chat_id)

            if persisted and not is_suspended:
                # B2: Memory extraction reads the turn from the chat log just written,
                # in the background so it never holds up the turn.
                async def _run_memory_extraction() -> None:
                    memory_db = get_database()
                    try:
                        # The queue decides whether this is the moment to extract.
                        if not await asyncio.to_thread(self._is_system_chat, chat_id):
                            from suzent.memory.extraction_queue import (
                                get_extraction_queue,
                            )

                            queue = get_extraction_queue()
                            if CONFIG.memory_enabled:
                                await queue.note_turn(chat_id, user_id)
                            else:
                                # Turning memory on later must not sweep up
                                # what was said while it was off.
                                await queue.skip_pending(chat_id)
                        await asyncio.to_thread(
                            memory_db.update_job_step_status,
                            job_id,
                            PostProcessStep.MEMORY,
                            StepStatus.SUCCESS,
                        )
                    except Exception as e:
                        logger.warning(f"Memory extraction failed: {e}")
                        await asyncio.to_thread(
                            memory_db.update_job_step_status,
                            job_id,
                            PostProcessStep.MEMORY,
                            StepStatus.FAILED,
                            error=str(e),
                        )

                try:
                    memory_coro = _run_memory_extraction()
                    await register_background_task(
                        memory_coro,
                        task_id=f"memory_extract_{chat_id}_{job_id}",
                        description=f"Memory extraction for chat {chat_id}",
                    )
                except Exception as e:
                    try:
                        memory_coro.close()
                    except Exception:
                        pass
                    logger.warning(
                        f"Failed to schedule memory extraction for {chat_id}: {e}"
                    )
                    await asyncio.to_thread(
                        db.update_job_step_status,
                        job_id,
                        PostProcessStep.MEMORY,
                        StepStatus.FAILED,
                        error=str(e),
                    )

            logger.info(
                f"[ChatProcessor] Background post-processing complete for {chat_id}"
            )
            await asyncio.to_thread(
                db.finalize_postprocess_job,
                job_id,
                PostProcessOutcome.SUCCESS if persisted else PostProcessOutcome.FAILED,
            )
            return persisted
        except Exception as e:
            logger.error(f"Post-processing background task failed: {e}")
            await asyncio.to_thread(
                db.finalize_postprocess_job,
                job_id,
                PostProcessOutcome.FAILED,
                error_class=type(e).__name__,
                error_message=str(e),
            )
            return False
        finally:
            run_id = getattr(deps, "display_run_id", None)
            if run_id and getattr(deps, "streamed_message", None) is not None:
                from suzent.core.live_turn import settle_turn

                # Nothing writes this turn after here, so a reply that never
                # reached the chat is written back from its journal.
                await settle_turn(chat_id, run_id, landed=False, last_chance=True)

    def _handle_retry_command(
        self,
        chat_id: str,
        user_id: str,
        message_content: str,
        config: Dict,
        is_social: bool,
        resume_approvals: Optional[List[Dict]],
        is_heartbeat: bool,
        message_origin: MessageOrigin | None = None,
    ) -> Optional[AsyncGenerator[str, None]]:
        """Detect /retry or /retry-edit and return a replay stream, else None.

        /retry replays the original turn; /retry-edit replays with new user text.
        Both restore the pre-turn checkpoint and its files. Checkpoint config is
        used as a fallback, while config submitted with the retry takes precedence
        so changes made in the composer (notably the selected model) are honored.
        """
        if not message_content or resume_approvals or is_heartbeat:
            return None

        stripped = message_content.strip()
        lowered = stripped.lower()
        is_retry = lowered == "/retry"
        is_retry_edit = lowered.startswith("/retry-edit ")
        if not (is_retry or is_retry_edit):
            return None

        from suzent.core.retry import apply_retry_checkpoint

        expected_revision = config.pop("_retry_expected_revision", None)
        checkpoint_data = (
            apply_retry_checkpoint(chat_id, expected_revision=expected_revision)
            if expected_revision is not None
            else apply_retry_checkpoint(chat_id)
        )

        if is_retry_edit:
            edited_message = message_content.split(" ", 1)[1].strip()
            if checkpoint_data is None or not edited_message:
                err_msg = (
                    "Nothing to edit — send a message first."
                    if checkpoint_data is None
                    else "Edited message is empty."
                )
                return _emit_notice_stream(chat_id, err_msg)
            replay_message = edited_message
        else:
            if checkpoint_data is None:
                return _emit_notice_stream(
                    chat_id, "No retry checkpoint found. Send a message first."
                )
            replay_message = checkpoint_data["user_message"]

        # Both variants replay with the original turn's files. Preserve settings
        # that exist only in the original snapshot, but let the current request
        # override them so retrying after changing model/thinking/etc. uses the
        # newly selected values.
        replay_files = checkpoint_data["user_files"] or []
        turn_input = checkpoint_data.get("turn_input") or {}
        replay_config = checkpoint_data.get("config_snapshot") or {}
        merged_config = {
            **replay_config,
            **config,
            "_user_id": user_id,
            "_chat_id": chat_id,
        }
        return self.process_turn(
            chat_id=chat_id,
            user_id=user_id,
            message_content=replay_message,
            # Charged like any other turn. A retry is a second attempt that
            # does real work, and the checkpoint is written at turn start —
            # before the outcome is known — so there is no record of whether
            # the first attempt was charged. Forcing False meant a retry of a
            # *failed* turn went entirely uncounted, and a goal could then run
            # past max_turns. For a budget whose job is to stop runaway work,
            # over-charging pauses early and is recoverable with /goal resume;
            # under-charging removes the stop condition and is not.
            files=replay_files if replay_files else None,
            system_reminders=turn_input.get("system_reminders")
            if not is_retry_edit
            else None,
            prompt_context=turn_input.get("prompt_context"),
            incoming_citation_sources=turn_input.get("incoming_citation_sources"),
            file_mentions=turn_input.get("file_mentions"),
            config_override=merged_config,
            is_social=is_social,
            message_origin=message_origin,
        )

    async def process_steer(
        self,
        chat_id: str,
        user_id: str,
        steer_message: str,
        config_override: Dict = None,
        files: List[Any] = None,
        file_mentions: List[Any] = None,
        message_origin: MessageOrigin | None = None,
    ) -> AsyncGenerator[str, None]:
        """
        Interrupt the current run and redirect the agent.

        1. Cancel active stream (if any) and wait for state persistence
        2. Load persisted state (includes partial assistant output)
        3. If deferred approvals exist, auto-deny them
        4. Append steering user message
        5. Start new agent run
        """
        from suzent.core.run_state import cancel_and_wait
        from suzent.core.task_registry import wait_for_background_task_prefix

        # 1. Cancel and wait for cleanup
        await cancel_and_wait(chat_id)

        try:
            await wait_for_background_task_prefix(
                f"post_process_{chat_id}_", timeout=10.0
            )
        except Exception as e:
            logger.warning(f"Error waiting for previous post-processing in steer: {e}")

        # 2. Load persisted state from DB
        message_history = None

        def _restore_steer_history() -> Any:
            from suzent.core.agent_serializer import deserialize_state

            chat = get_database().get_chat(chat_id)
            if not (chat and chat.agent_state):
                return None
            state = deserialize_state(chat.agent_state)
            return state.get("message_history") if state else None

        try:
            message_history = await asyncio.to_thread(_restore_steer_history) or None
        except Exception as e:
            logger.error(f"Error restoring history for steer: {e}")

        if message_history is None:
            message_history = []

        # 3. Auto-deny any pending deferred tool approvals
        message_history, cancelled_tool_call_ids = _cancel_unprocessed_tool_calls(
            message_history,
            "the user redirected the conversation",
        )
        if cancelled_tool_call_ids:
            await remove_pending_approvals(chat_id, cancelled_tool_call_ids)

        # 4. Append steering message
        from pydantic_ai.messages import ModelRequest

        from suzent.core.system_reminder import make_user_prompt_part

        steering_text = build_steering_text(steer_message)
        carries_attachments = bool(files or file_mentions)
        if not carries_attachments:
            message_history.append(
                ModelRequest(
                    parts=[make_user_prompt_part(steering_text, runtime_authored=True)]
                )
            )

        # 5. Start new agent run via process_turn with pre-built history
        async for chunk in self.process_turn(
            chat_id=chat_id,
            user_id=user_id,
            message_content="",
            files=files,
            file_mentions=file_mentions,
            config_override=config_override,
            _message_history_override=message_history,
            _runtime_prompt_prefix=steering_text if carries_attachments else "",
            message_origin=message_origin,
            # The steering text goes straight into history, so message_content is
            # empty — but this is user-initiated work that can trigger another
            # continuation, so it spends a slot like any other turn.
            counts_toward_goal=True,
        ):
            yield chunk

    async def process_steer_text(
        self,
        chat_id: str,
        user_id: str,
        steer_message: str,
        config_override: Dict = None,
        on_event: Any = None,
        _stream_queue=None,
        citation_sources_out: list[dict] = None,
    ) -> str:
        """Run a steer and return only the final response text.

        If `_stream_queue` is an asyncio.Queue, each raw SSE chunk is also put
        on that queue so live subscribers can receive events in real time.
        A None sentinel is put at the end to signal completion.
        """
        full_response = ""
        parser = StreamParser()

        try:
            async for chunk in self.process_steer(
                chat_id=chat_id,
                user_id=user_id,
                steer_message=steer_message,
                config_override=config_override,
            ):
                if _stream_queue is not None:
                    await _stream_queue.put(chunk)
                if citation_sources_out is not None:
                    _merge_citation_sources_from_sse(chunk, citation_sources_out)
                for event in parser.parse([chunk]):
                    if on_event:
                        await on_event(event)
                    if isinstance(event, TextChunk):
                        full_response += event.content
                    elif isinstance(event, ErrorEvent):
                        if event.code == MODEL_STALLED_CODE:
                            raise ModelStalledError(event.message)
                        raise RuntimeError(event.message)
        finally:
            if _stream_queue is not None:
                await _stream_queue.put(None)  # sentinel: stream finished (or errored)

        return full_response.strip()

    async def process_turn_text(
        self,
        chat_id: str,
        user_id: str,
        message_content: str,
        files: List[Any] = None,
        config_override: Dict = None,
        on_event: Any = None,
        resume_approvals: List[Dict] = None,
        is_social: bool = False,
        is_heartbeat: bool = False,
        _stream_queue=None,
        system_reminders: list[str] = None,
        incoming_citation_sources: list[dict] = None,
        citation_sources_out: list[dict] = None,
        counts_toward_goal: Optional[bool] = None,
        message_history_override: Optional[list] = None,
    ) -> str:
        """Run a conversation turn and return only the final response text.

        Allows for an optional async 'on_event' callback to handle intermediate
        events (like tool approval requests) while draining the stream.

        If `_stream_queue` is an asyncio.Queue, each raw SSE chunk is also put
        on that queue so live subscribers can receive events in real time.
        A None sentinel is put at the end to signal completion.
        """
        full_response = ""
        parser = StreamParser()

        try:
            async for chunk in self.process_turn(
                chat_id=chat_id,
                user_id=user_id,
                message_content=message_content,
                files=files,
                config_override=config_override,
                resume_approvals=resume_approvals,
                is_social=is_social,
                is_heartbeat=is_heartbeat,
                system_reminders=system_reminders,
                incoming_citation_sources=incoming_citation_sources,
                counts_toward_goal=counts_toward_goal,
                _message_history_override=message_history_override,
            ):
                if _stream_queue is not None:
                    await _stream_queue.put(chunk)

                if citation_sources_out is not None:
                    _merge_citation_sources_from_sse(chunk, citation_sources_out)

                # Use the shared parser to turn raw SSE chunks into events
                for event in parser.parse([chunk]):
                    if on_event:
                        await on_event(event)

                    if isinstance(event, TextChunk):
                        full_response += event.content
                    elif isinstance(event, ErrorEvent):
                        if event.code == MODEL_STALLED_CODE:
                            raise ModelStalledError(event.message)
                        raise RuntimeError(event.message)
        finally:
            if _stream_queue is not None:
                await _stream_queue.put(None)  # sentinel: stream finished (or errored)

        return full_response.strip()

    async def process_background_turn(
        self,
        chat_id: str,
        user_id: str,
        message_content: str,
        files: List[Any] = None,
        config_override: Dict = None,
        is_heartbeat: bool = False,
        system_reminders: list[str] = None,
        incoming_citation_sources: list[dict] = None,
        counts_toward_goal: Optional[bool] = None,
        citation_sources_out: Optional[list[dict]] = None,
        message_history_override: Optional[list] = None,
    ) -> str:
        """Run a chat turn with an SSE background stream so the frontend can watch it.

        Registers a background stream for the duration of the turn, then tears it
        down on exit. Used by HeartbeatRunner and subagent wakeup — both need the
        same "invisible background turn that the frontend can subscribe to" pattern.
        """
        stream_queue = register_background_stream(chat_id)
        # Note: unregister_background_stream is NOT called here. The queue stays
        # registered until /chat/live drains the None sentinel, so late-arriving
        # frontend connections (e.g. after a fast wakeup turn) still find the queue.
        # If no subscriber ever connects, the next register_background_stream call
        # for the same chat_id replaces the stale queue.
        # Say which run this turn is producing: the frontend can attach to this
        # queue and stop it by name, and a control that never learned its run
        # refuses every stop that names one.
        with producing_run(stream_queue.replay):
            return await self.process_turn_text(
                chat_id=chat_id,
                user_id=user_id,
                message_content=message_content,
                files=files,
                config_override=config_override,
                is_heartbeat=is_heartbeat,
                _stream_queue=stream_queue,
                system_reminders=system_reminders,
                incoming_citation_sources=incoming_citation_sources,
                counts_toward_goal=counts_toward_goal,
                citation_sources_out=citation_sources_out,
                message_history_override=message_history_override,
            )

    async def _process_upload_file(
        self, file_obj, host_path: Path, agent_path_prefix: str
    ) -> Dict:
        """Handle Starlette UploadFile."""
        filename = getattr(file_obj, "filename", "unnamed")
        content_type = getattr(file_obj, "content_type", "")

        safe_name = sanitize_filename(filename)
        target_path = _resolve_target_path(host_path, safe_name)

        content = await file_obj.read()
        with open(target_path, "wb") as f:
            f.write(content)

        agent_path = f"{agent_path_prefix}/{target_path.name}"
        # Filename only. In host mode the prefix is a real home directory, so
        # logging the full path would put the account name in the log for every
        # attachment — and the directory is fixed per install, so it tells a
        # reader nothing the filename does not.
        logger.info(f"Saved uploaded file {target_path.name}")

        return {
            "final_path": str(target_path),
            "agent_path": agent_path,
            "filename": filename,
            "is_image": content_type.startswith("image/"),
        }

    def _process_social_attachment(
        self, att_dict: Dict, host_path: Path, agent_path_prefix: str
    ) -> Dict:
        """Handle social attachment dict."""
        src_path = att_dict.get("path")
        filename = att_dict.get("filename", "unnamed")
        att_type = att_dict.get("type")

        if not src_path or not os.path.exists(src_path):
            return {"final_path": None, "agent_path": None, "is_image": False}

        safe_name = sanitize_filename(filename)
        target_path = _resolve_target_path(host_path, safe_name)

        shutil.move(src_path, target_path)

        agent_path = f"{agent_path_prefix}/{target_path.name}"
        return {
            "final_path": str(target_path),
            "agent_path": agent_path,
            "filename": filename,
            "is_image": att_type == "image",
        }

    def _process_forwarded_attachment(
        self, att_dict: Dict, host_path: Path, agent_path_prefix: str
    ) -> Dict:
        """Copy a forwarded attachment (e.g. from Regent dispatch) into target uploads."""
        src_path = att_dict.get("source_path")
        filename = att_dict.get("filename") or (
            Path(src_path).name if src_path else "unnamed"
        )
        mime_type = (
            att_dict.get("mime_type")
            or mimetypes.guess_type(filename)[0]
            or "application/octet-stream"
        )

        if not src_path or not os.path.isfile(src_path):
            return {"final_path": None, "agent_path": None, "is_image": False}

        safe_name = sanitize_filename(filename)
        target_path = _resolve_target_path(host_path, safe_name)

        shutil.copy2(src_path, target_path)

        agent_path = f"{agent_path_prefix}/{target_path.name}"
        return {
            "final_path": str(target_path),
            "agent_path": agent_path,
            "filename": filename,
            "is_image": mime_type.startswith("image/"),
        }

    def _is_system_chat(self, chat_id: str) -> bool:
        """True for system/forked chats (dream consolidation, sub-agents) whose own
        turns must NOT feed memory extraction or transcript indexing — otherwise the
        consolidation agent's housekeeping chatter would re-enter memory (plan NEW-7).
        """
        # Config only: these run on the event loop several times a turn, and a
        # full get_chat projects and serializes the whole history (issue #1087).
        try:
            config = get_database().get_chat_config(chat_id) or {}
            return config.get("platform") in ("dream", "subagent", "subagent_wakeup")
        except Exception:
            return False

    def _is_subagent_chat(self, chat_id: str) -> bool:
        try:
            config = get_database().get_chat_config(chat_id)
            return config is not None and config.get("platform") == "subagent"
        except Exception:
            return False

    async def _persist_state(
        self,
        chat_id: str,
        messages: list,
        model_id: Optional[str],
        tool_names: List[str],
        user_content: str,
        agent_content: str,
        skip_messages: bool = False,
        expected_revision: Optional[int] = None,
        postprocess_job_id: Optional[str] = None,
        inline_a2ui_surfaces: Optional[dict] = None,
        display_run_id: Optional[str] = None,
        streamed_message: Optional[dict[str, Any]] = None,
    ) -> bool:
        """Persist conversation state to database."""

        # This stage serializes history, rebuilds display rows, updates SQLite/FTS
        # and writes the state mirror. Keep those synchronous operations off the
        # event loop so finishing one chat cannot pause another chat's tokens.
        def _sync() -> bool:
            try:
                db = get_database()
                # System/forked chats (dream, sub-agents) are stateless by design and are
                # reset to a clean slate before every run. Persisting their agent_state lets
                # a prior run's history survive into the next one — and a late finalize here
                # can resurrect it after the next run's reset. Keep agent_state empty so each
                # run starts clean (display messages are still rebuilt below for inspection).
                stateless = self._is_system_chat(chat_id)
                # The turn's last save dumps every message rather than reusing
                # earlier dumps, so a message a history processor changed in
                # place after it was checkpointed is recorded too.
                agent_state = (
                    b""
                    if stateless
                    else dump_state(
                        messages,
                        model_id=model_id,
                        tool_names=tool_names,
                        chat_id=chat_id,
                        reuse=False,
                    )
                )

                current_chat = db.get_chat(chat_id, include_agent_state=False)
                chat_messages = current_chat.messages if current_chat else []

                if skip_messages:
                    # Heartbeat: rollback already owns message state; only save agent_state.
                    target_messages = None
                elif display_run_id is not None:
                    from suzent.core.display_log import merge_streamed_message

                    # The stream owns the visible timeline. Compaction, retries,
                    # and model-history sanitizers cannot recreate that timeline.
                    target_messages = list(chat_messages)
                    if streamed_message is not None:
                        target_messages = merge_streamed_message(
                            target_messages, streamed_message
                        )
                else:
                    # 100% Backend Authored: rebuild the complete display log from the full agent history
                    # so chat.messages is always a faithful log of all exchanges, including tools and reasoning.
                    rebuilt = _rebuild_display_messages(messages, model_id=model_id)
                    rebuilt = _preserve_display_triggers(rebuilt, chat_messages)
                    rebuilt = _preserve_client_message_ids(rebuilt, chat_messages)
                    rebuilt = _preserve_permission_metadata(rebuilt, chat_messages)
                    rebuilt = _preserve_citation_sources(rebuilt, chat_messages)
                    rebuilt = _preserve_trailing_notices(rebuilt, chat_messages)
                    rebuilt = _append_inline_a2ui_surfaces(
                        rebuilt, inline_a2ui_surfaces
                    )

                    # Guard: if the agent produced no output and this is a social chat, the
                    # pre-save at turn start left an orphaned user message in chat_messages.
                    # Roll it back so the history doesn't show a user turn with no reply.
                    if (
                        not agent_content.strip()
                        and chat_id.startswith("social-")
                        and not rebuilt
                    ):
                        chat_messages = [
                            m
                            for m in chat_messages
                            if not (
                                m.get("role") == "user"
                                and m.get("content") == user_content
                            )
                        ]
                    # When the agent history has been compacted, the rebuild is a
                    # lossy subset: the original middle messages were dropped from
                    # the LLM context. The stored display log still holds them, so
                    # keep it as the base and append only this turn's new rows
                    # rather than overwriting (and losing) the originals.
                    if _agent_history_is_compacted(messages):
                        target_messages = _merge_rebuilt_after_compaction(
                            chat_messages, rebuilt
                        )
                    else:
                        target_messages = rebuilt or chat_messages
                    target_messages = _coalesce_unanswered_cron_triggers(
                        target_messages
                    )

                if expected_revision is not None:
                    finalized = db.finalize_state_if_revision_matches(
                        chat_id=chat_id,
                        expected_revision=expected_revision,
                        agent_state=agent_state,
                        messages=target_messages,
                        update_lifecycle=True,
                        count_unread=not is_quiet_reply(agent_content),
                    )
                    if not finalized:
                        logger.info(
                            "Skipping stale post-process finalize for chat {} (job_id={}, expected_revision={})",
                            chat_id,
                            postprocess_job_id or "n/a",
                            expected_revision,
                        )
                        return False
                else:
                    if target_messages is None:
                        db.update_chat(chat_id, agent_state=agent_state)
                    else:
                        db.update_chat(
                            chat_id, agent_state=agent_state, messages=target_messages
                        )

                logger.info(f"Persisted state for chat {chat_id}")
                return True

            except Exception as e:
                logger.error(f"Failed to persist state for {chat_id}: {e}")
                raise

        return await asyncio.to_thread(_sync)

    async def _persist_agent_state_snapshot(
        self,
        chat_id: str,
        messages: list,
        model_id: Optional[str],
        tool_names: List[str],
        append_display_messages: Optional[List[Dict[str, Any]]] = None,
        draft_run_id: Optional[str] = None,
        streamed_message: Optional[dict[str, Any]] = None,
    ) -> Optional[int]:
        """Commit model state and captured display output for fast-follow recovery.

        This intentionally avoids display-log rebuilding, memory extraction,
        compression, and lifecycle field updates. The one exception is
        *append_display_messages* and *streamed_message* become durable with
        the history rather than waiting for post-processing that may never run.
        """

        def _sync() -> Optional[int]:
            db = get_database()
            agent_state = dump_state(
                messages, model_id=model_id, tool_names=tool_names, chat_id=chat_id
            )
            revision = db.commit_snapshot_state(
                chat_id,
                agent_state,
                append_display_messages=append_display_messages,
                draft_run_id=draft_run_id,
                **({"streamed_message": streamed_message} if streamed_message else {}),
            )
            if revision is None:
                db.update_chat(chat_id, agent_state=agent_state)
                return None
            return revision

        try:
            revision = await asyncio.to_thread(_sync)
            logger.debug(
                f"Persisted fast agent_state snapshot for chat {chat_id}"
                + (
                    f" (revision={revision})"
                    if revision is not None
                    else " without revision"
                )
            )
            return revision
        except Exception as e:
            logger.error(f"Failed to persist fast state snapshot for {chat_id}: {e}")
            return None


# ─── Utility ───────────────────────────────────────────────────────────


_ATTACHMENT_PATTERN = re.compile(r"\n?\[User attached (?:an image|a file): ([^\]]+)\]")
_REFERENCE_PATTERN = re.compile(r"\n?\[User referenced (?:file|directory): ([^\]]+)\]")
_SAFE_REFERENCE_CHARS = r"[A-Za-z0-9._~!$&'()*+,;=:@%/\- ]"
# A virtual/POSIX path (`/workspace/foo`) or a Windows host path (`D:/work/foo`).
# Host paths are used for mentions in host mode, where the agent addresses real
# host paths rather than the virtual /workspace, /mnt aliases.
_SAFE_VIRTUAL_REFERENCE_PATTERN = re.compile(
    rf"^(?:/|[A-Za-z]:/){_SAFE_REFERENCE_CHARS}*$"
)


def _normalize_file_mention_path(value: Any) -> str | None:
    if not isinstance(value, str):
        return None

    path = value.strip().replace("\\", "/")
    if not (path.startswith("/") or re.match(r"^[A-Za-z]:/", path)):
        return None
    if not _SAFE_VIRTUAL_REFERENCE_PATTERN.fullmatch(path):
        return None
    # Reject parent-directory traversal in the reference annotation itself.
    if any(part == ".." for part in path.split("/")):
        return None
    return path


def _build_file_mention_context(file_mentions: list[Any]) -> str:
    mentioned_paths: list[tuple[str, str]] = []
    for item in file_mentions:
        if isinstance(item, dict):
            path = _normalize_file_mention_path(item.get("path"))
            raw_type = item.get("type")
        else:
            path = _normalize_file_mention_path(item)
            raw_type = None

        if not path:
            continue

        mention_type = "directory" if raw_type == "directory" else "file"
        mentioned_paths.append((mention_type, path))

    return "".join(
        f"\n[User referenced {mention_type}: {path}]"
        for mention_type, path in dict.fromkeys(mentioned_paths)
    )


def _extract_attachment_files(text: str) -> list:
    """Parse [User attached …] annotations into FileAttachment-like dicts."""
    from pathlib import PurePosixPath

    files = []
    for m in _ATTACHMENT_PATTERN.finditer(text):
        vpath = m.group(1).strip()
        name = PurePosixPath(vpath.replace("\\", "/")).name
        files.append(
            {
                "id": vpath,
                "filename": name,
                "path": vpath,
                "size": 0,
                "mime_type": mimetypes.guess_type(name)[0]
                or "application/octet-stream",
            }
        )
    return files


def _strip_attachment_annotations(text: str) -> str:
    """Remove [User attached …] annotations from display text."""
    text = _ATTACHMENT_PATTERN.sub("", text)
    return _REFERENCE_PATTERN.sub("", text).strip()


def _is_compaction_summary_message(msg: Any) -> bool:
    """True if `msg` is a synthetic compaction summary request/response.

    These are injected into the agent's message history after context
    compaction purely to keep the LLM oriented; they are not part of the
    user-visible conversation and must be excluded from the display log.
    """
    from suzent.core.context_compressor import is_compaction_summary_text

    for part in getattr(msg, "parts", []) or []:
        content = getattr(part, "content", None)
        if isinstance(content, str) and is_compaction_summary_text(content):
            return True
    return False


def _agent_history_is_compacted(messages: list) -> bool:
    """True if the agent message history contains a compaction summary marker."""
    for msg in messages or []:
        if _is_compaction_summary_message(msg):
            return True
    return False


def _last_turn_boundary_index(messages: list) -> int:
    """Index of the last user or system-triggered turn boundary (or -1)."""
    last = -1
    for idx, m in enumerate(messages):
        if m.get("role") in {"user", "system_triggered"}:
            last = idx
    return last


def _merge_rebuilt_after_compaction(chat_messages: list, rebuilt: list) -> list:
    """Preserve the stored display log across a compacted turn — idempotently.

    After compaction the rebuilt log only covers the surviving tail of the agent
    history plus this turn's new output; the original earlier messages are gone
    from the LLM context but still live in the stored ``chat_messages``. We keep
    the stored rows *before* this turn as the base, then splice in the freshly
    rebuilt current turn (from its last user or system-triggered message onward).

    Critically this must be idempotent: post-process can run more than once for a
    turn (retries, snapshot + finalize), and the turn's user row is pre-written to
    the display log at turn start. A naive ``stored + new_rows`` appends the
    assistant reply again on every pass, producing duplicate responses. Instead we
    truncate the stored log at *its* last turn boundary (this turn's pre-saved prompt)
    and replace everything from there with the rebuilt turn.
    """
    stored = list(chat_messages or [])
    rebuilt = list(rebuilt or [])
    if not rebuilt:
        return stored
    if not stored:
        # No prior display log to preserve — fall back to the rebuild, which at
        # least omits the synthetic summary rows.
        return rebuilt

    # This turn's rows in the rebuild: from its last user or system-triggered message onward.
    rb_user_idx = _last_turn_boundary_index(rebuilt)
    turn_rows = rebuilt[rb_user_idx:] if rb_user_idx >= 0 else rebuilt

    # Base = stored rows before this turn. The turn's user prompt was pre-written
    # to the display log, so the stored log's last turn boundary IS this turn's prompt;
    # drop it and anything after (a reply appended by an earlier persist pass) so
    # re-running yields the same result instead of appending duplicates.
    st_user_idx = _last_turn_boundary_index(stored)
    base = stored[:st_user_idx] if st_user_idx >= 0 else stored

    # Compaction can drop the current prompt from the agent history while tool
    # execution continues. In that case the stored prompt is the only durable
    # turn boundary; do not replace it with an older prompt or assistant row.
    if st_user_idx >= 0 and (
        rb_user_idx < 0
        or rebuilt[rb_user_idx].get("role") != stored[st_user_idx].get("role")
        or rebuilt[rb_user_idx].get("content") != stored[st_user_idx].get("content")
    ):
        turn_rows = list(rebuilt[rb_user_idx + 1 :] if rb_user_idx >= 0 else rebuilt)
        # A terminal answer from a history that no longer contains this prompt
        # cannot be attributed to the current turn. Keep tool activity and
        # progress, but do not present that answer as the turn's conclusion.
        if (
            turn_rows
            and turn_rows[-1].get("role") == "assistant"
            and turn_rows[-1].get("content")
            and not turn_rows[-1].get("tool_calls")
        ):
            turn_rows.pop()
        return base + [stored[st_user_idx]] + turn_rows

    return base + turn_rows


def _resolve_response_model(
    response_model_name: str | None,
    run_model_id: str | None,
    response_provider_name: str | None = None,
) -> str | None:
    """Resolve the display model id for a single assistant response.

    ``response_model_name`` is pydantic-ai's per-response ``model_name`` — the
    *bare* model (e.g. ``claude-opus-4-8``) with no provider prefix, because the
    prefix is stripped before the model is constructed (see
    ``create_pydantic_ai_model``). ``run_model_id`` is the LiteLLM-style
    ``provider/model`` id for the current run and ``response_provider_name`` is
    the response's own provider (pydantic-ai's ``provider_name``).

    The frontend derives the provider favicon from the user-facing
    ``provider/`` prefix (``getProviderVisualForModel``), so re-attach that
    prefix to the response's own model name. Pydantic-ai's ``provider_name`` is
    often an implementation transport rather than the configured provider
    (e.g. ``xiaomi_mimo/...`` uses the OpenAI provider internally and Gemini
    can report ``google-gla``), so we reuse the run's config prefix when that
    implementation provider matches the run provider. Otherwise the user
    switched providers mid-chat, and the response's own provider should win.
    When the response has no model name (older histories), fall back to the run
    id unchanged.
    """
    if not response_model_name:
        return run_model_id
    if "/" in response_model_name:
        response_prefix = response_model_name.split("/", 1)[0]
        try:
            from suzent.core.providers.catalog import PROVIDER_REGISTRY_BY_ID

            if response_prefix in PROVIDER_REGISTRY_BY_ID:
                return response_model_name
        except Exception:
            pass
    run_prefix = (
        run_model_id.split("/", 1)[0] if run_model_id and "/" in run_model_id else None
    )
    if run_prefix and _response_provider_matches_run(
        run_prefix, response_provider_name
    ):
        return f"{run_prefix}/{response_model_name}"
    if response_provider_name:
        return f"{response_provider_name}/{response_model_name}"
    return response_model_name


def _response_provider_matches_run(
    run_prefix: str, response_provider_name: str | None
) -> bool:
    """Return true when pydantic-ai's provider name belongs to ``run_prefix``."""
    if not response_provider_name:
        return True
    if response_provider_name == run_prefix:
        return True

    try:
        from suzent.core.providers.catalog import PROVIDER_REGISTRY_BY_ID

        spec = PROVIDER_REGISTRY_BY_ID.get(run_prefix)
    except Exception:
        spec = None

    if spec is None:
        return False

    implementation_names = {spec.id, *spec.aliases, spec.api_type}
    if spec.api_type == "google":
        implementation_names.update({"google-gla", "google-vertex"})
    if spec.api_type == "chatgpt_subscription":
        implementation_names.add("openai")
    if spec.native_provider:
        provider_class = str(spec.native_provider.get("class") or "")
        if provider_class:
            implementation_names.add(provider_class.removesuffix("Provider").lower())

    return response_provider_name in implementation_names


def _drop_unanswered_scheduled_triggers(messages: list) -> list:
    """Remove scheduled-task wake-ups the model never answered.

    A run that fails before producing anything still leaves its wake-up prompt
    in history. The display log collapses consecutive unanswered triggers, so
    those prompts lose their stamped display row; after a restart their
    reminder block can no longer be authenticated and they come back as plain
    ``[system trigger: ...]`` user messages, once per failed attempt, forever.
    The model gains nothing from them either -- the next wake-up repeats the
    same instruction.

    Called while loading history for a new turn, so a trailing wake-up counts
    as unanswered too: whatever runs now supersedes it.
    """
    from pydantic_ai.messages import ModelRequest, UserPromptPart
    from suzent.core.system_reminder import is_scheduled_trigger_only

    def is_wake_up(message: Any) -> bool:
        if not isinstance(message, ModelRequest) or not message.parts:
            return False
        for part in message.parts:
            if not isinstance(part, UserPromptPart):
                return False
            content = part.content
            if isinstance(content, (list, tuple)):
                if len(content) != 1:
                    return False
                content = content[0]
            if not isinstance(content, str) or not is_scheduled_trigger_only(content):
                return False
        return True

    kept = [
        message
        for index, message in enumerate(messages)
        if not (
            is_wake_up(message)
            and (
                index + 1 == len(messages)
                or isinstance(messages[index + 1], ModelRequest)
            )
        )
    ]
    if len(kept) != len(messages):
        logger.info(
            f"Dropped {len(messages) - len(kept)} unanswered scheduled-task "
            "wake-ups from history"
        )
    return kept


def _coalesce_unanswered_cron_triggers(messages: list[dict]) -> list[dict]:
    """Keep only the latest of consecutive cron triggers with no visible output."""
    from suzent.core.system_reminder import SCHEDULED_TASK_TRIGGER_PREFIX

    coalesced: list[dict] = []
    for message in messages:
        is_cron_trigger = message.get("role") == "system_triggered" and str(
            message.get("content", "")
        ).lstrip().startswith(SCHEDULED_TASK_TRIGGER_PREFIX)
        previous_is_cron_trigger = bool(
            coalesced
            and coalesced[-1].get("role") == "system_triggered"
            and str(coalesced[-1].get("content", ""))
            .lstrip()
            .startswith(SCHEDULED_TASK_TRIGGER_PREFIX)
        )
        if is_cron_trigger and previous_is_cron_trigger:
            coalesced[-1] = message
        else:
            coalesced.append(message)
    return coalesced


def _rebuild_display_messages(messages: list, model_id: str | None = None) -> list:
    """
    Reconstruct an OpenAI-like JSON display log from pydantic-ai message history.
    This ensures that tool calls and tool results are preserved in the database.
    """
    from pydantic_ai.messages import (
        ModelRequest,
        ModelResponse,
        RetryPromptPart,
        UserPromptPart,
        TextPart,
        ThinkingPart,
        ToolCallPart,
        ToolReturnPart,
    )
    import json
    from suzent.core.code_mode import (
        RUN_CODE_TOOL,
        code_mode_display_part,
        nested_calls,
    )
    from suzent.streaming import tool_call_outcome
    from suzent.core.system_reminder import (
        has_authenticated_block,
        strip_system_reminders,
        extract_system_reminder_content,
        extract_system_reminder_display_trigger,
    )

    def render_reasoning_block(text: str) -> str:
        text = text.strip()
        if not text:
            return ""
        return f'\n\n<details data-reasoning="true"><summary>Thinking</summary>\n\n{text}\n\n</details>\n\n'

    def stringify_tool_args(args: Any) -> str:
        if isinstance(args, dict):
            return json.dumps(args, ensure_ascii=False)
        return str(args)

    def truncate_display_text(text: str, limit: int) -> str:
        if len(text) <= limit:
            return text
        return text[:limit] + f"\n... [{len(text) - limit} chars truncated for display]"

    def format_tool_args_for_display(tool_name: str, args: str) -> str:
        if tool_name in {"edit_file", "write_file"} and len(args) <= 200 * 1024:
            return args
        return truncate_display_text(args, 6000)

    def normalize_tool_output_for_part(output: str) -> str:
        text = strip_system_reminders(output)
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict) and "message" in parsed:
                # Keep the full envelope so the frontend can access metadata
                # (e.g. returncode, cwd for bash) while still extracting message
                # for display via parseToolResultEnvelope.
                msg = parsed["message"]
                if isinstance(msg, str):
                    parsed["message"] = truncate_display_text(msg, 12000)
                return json.dumps(parsed, ensure_ascii=False)
        except Exception:
            pass
        return truncate_display_text(text, 12000)

    def serialize_tool_return_content(content: Any) -> str:
        if isinstance(content, dict):
            raw = json.dumps(content, ensure_ascii=False)
        elif hasattr(content, "model_dump"):
            try:
                dumped = content.model_dump(mode="json")
                raw = json.dumps(dumped, ensure_ascii=False)
            except Exception:
                raw = str(content)
        else:
            raw = str(content)
        return strip_system_reminders(raw)

    # First pass: find all tool returns so assistant rows can also carry
    # AG-UI-compatible parts for stable historical rendering.
    executed_tool_calls = set()
    denied_tool_calls = set()
    tool_returns_by_id: dict[str, str] = {}
    tool_outcomes_by_id: dict[str, str] = {}
    code_mode_calls_by_id: dict[str, list[tuple[Any, Any]]] = {}
    for msg in messages:
        if isinstance(msg, ModelRequest):
            for part in msg.parts:
                if isinstance(part, ToolReturnPart):
                    if part.tool_name == RUN_CODE_TOOL:
                        code_mode_calls_by_id[part.tool_call_id] = nested_calls(part)
                    executed_tool_calls.add(part.tool_call_id)
                    if _is_denied_tool_return(part.content):
                        denied_tool_calls.add(part.tool_call_id)
                    tool_returns_by_id[part.tool_call_id] = (
                        serialize_tool_return_content(part.content)
                    )
                elif isinstance(part, RetryPromptPart) and part.tool_name:
                    # A rejected call is answered by a retry prompt, not a
                    # return; without this it would replay as a pending one.
                    executed_tool_calls.add(part.tool_call_id)
                    tool_returns_by_id[part.tool_call_id] = strip_system_reminders(
                        part.model_response()
                    )
                if outcome := tool_call_outcome(part):
                    tool_outcomes_by_id[part.tool_call_id] = outcome

    result = []
    for msg in messages:
        # Synthetic compaction summary messages live only in the LLM context to
        # fit the model's window. They must never appear in the display log.
        if _is_compaction_summary_message(msg):
            continue
        if isinstance(msg, ModelRequest):
            has_tool_return = any(isinstance(p, ToolReturnPart) for p in msg.parts)
            for part in msg.parts:
                if isinstance(part, UserPromptPart):
                    # Companion UserPromptPart(s) generated by pydantic-ai for a
                    # tool's multimodal ToolReturn(content=[...]) belong to the
                    # tool result, never to a user message bubble.
                    if has_tool_return:
                        continue
                    if isinstance(part.content, str):
                        raw_text = part.content
                    elif isinstance(part.content, (list, tuple)):
                        raw_text = next(
                            (item for item in part.content if isinstance(item, str)), ""
                        )
                    else:
                        raw_text = str(part.content)

                    files = _extract_attachment_files(raw_text)
                    stripped_attachments = _strip_attachment_annotations(raw_text)
                    clean_text = strip_system_reminders(stripped_attachments)

                    ts = (
                        part.timestamp.isoformat()
                        if getattr(part, "timestamp", None)
                        else None
                    )
                    # When the visible user text is empty but the prompt carried a
                    # <system-reminder> (cron/heartbeat/agent trigger), persist it as a
                    # distinct 'trigger' row so the UI can show what fired (preserving
                    # any forwarded attachments alongside it).
                    if not clean_text:
                        display_trigger = extract_system_reminder_display_trigger(
                            stripped_attachments
                        )
                        if display_trigger:
                            entry: dict = {
                                "role": "system_triggered",
                                "content": display_trigger,
                            }
                            if files:
                                entry["files"] = files
                            # Record, at the only moment we can still tell, that
                            # this row came from a block the runtime authored.
                            # After a restart the block is gone and no amount of
                            # parsing recovers that fact; a forged block cannot
                            # manufacture it, because it cannot produce the token.
                            if has_authenticated_block(stripped_attachments):
                                entry["trigger_origin"] = "runtime"
                            if ts:
                                entry["timestamp"] = ts
                            result.append(entry)
                            continue
                        if not files:
                            if extract_system_reminder_content(stripped_attachments):
                                continue
                            # Empty text with no media: the "" prompt older resumes
                            # sent after automatic tool approvals. Nobody wrote it.
                            if isinstance(part.content, str):
                                continue

                    entry = {"role": "user", "content": clean_text}
                    if files:
                        entry["files"] = files
                    if ts:
                        entry["timestamp"] = ts
                    result.append(entry)
                elif isinstance(part, ToolReturnPart):
                    ts = (
                        part.timestamp.isoformat()
                        if getattr(part, "timestamp", None)
                        else None
                    )
                    entry = {
                        "role": "tool",
                        "tool_call_id": part.tool_call_id,
                        "name": part.tool_name,
                        "content": serialize_tool_return_content(part.content),
                    }
                    if ts:
                        entry["timestamp"] = ts
                    result.append(entry)
        elif isinstance(msg, ModelResponse):
            ordered_content_parts = []
            structured_parts = []
            tool_calls = []
            for part in msg.parts:
                if isinstance(part, TextPart):
                    ordered_content_parts.append(part.content)
                    structured_parts.append({"type": "text", "text": part.content})
                elif isinstance(part, ThinkingPart):
                    ordered_content_parts.append(render_reasoning_block(part.content))
                    if part.content.strip():
                        structured_parts.append(
                            {"type": "reasoning", "text": part.content}
                        )
                elif isinstance(part, ToolCallPart):
                    args_str = stringify_tool_args(part.args)
                    tool_output = tool_returns_by_id.get(part.tool_call_id)
                    was_executed = part.tool_call_id in executed_tool_calls
                    tool_state = (
                        "error"
                        if part.tool_call_id in denied_tool_calls
                        else "completed"
                        if was_executed
                        else "approval-requested"
                    )
                    structured_tool_part: dict[str, Any] = {
                        "type": "tool",
                        "toolCallId": part.tool_call_id,
                        "toolName": part.tool_name,
                        "args": format_tool_args_for_display(part.tool_name, args_str),
                        "state": tool_state,
                    }
                    if tool_output is not None:
                        structured_tool_part["output"] = normalize_tool_output_for_part(
                            tool_output
                        )
                    if outcome := tool_outcomes_by_id.get(part.tool_call_id):
                        structured_tool_part["outcome"] = outcome
                    structured_parts.append(structured_tool_part)
                    # A snippet's own calls are not in the history as parts;
                    # its return recorded them, so show them after it.
                    for nested_call, nested_return in code_mode_calls_by_id.get(
                        part.tool_call_id, []
                    ):
                        structured_parts.append(
                            code_mode_display_part(
                                nested_call,
                                nested_return,
                                parent_id=part.tool_call_id,
                                format_args=format_tool_args_for_display,
                                format_output=lambda content: (
                                    normalize_tool_output_for_part(
                                        serialize_tool_return_content(content)
                                    )
                                ),
                            )
                        )

                    tc_dict = {
                        "id": part.tool_call_id,
                        "type": "function",
                        "function": {"name": part.tool_name, "arguments": args_str},
                    }
                    if not was_executed:
                        tc_dict["state"] = "approval-requested"
                    tool_calls.append(tc_dict)

            ordered_content = (
                "".join(ordered_content_parts) if ordered_content_parts else None
            )
            if not ordered_content and not tool_calls and not structured_parts:
                continue

            ts = msg.timestamp.isoformat() if getattr(msg, "timestamp", None) else None
            entry = {"role": "assistant", "content": ordered_content}
            # Prefer the model that actually produced *this* response so the
            # per-message signature stays accurate when the user switches models
            # mid-chat. The run-level ``model_id`` is the agent's *current* model,
            # so stamping it on every message mislabels older turns. Fall back to
            # it only for responses that predate per-response model_name.
            response_model = _resolve_response_model(
                getattr(msg, "model_name", None),
                model_id,
                getattr(msg, "provider_name", None),
            )
            if response_model:
                entry["model"] = response_model
            if structured_parts:
                entry["parts"] = structured_parts
            if tool_calls:
                entry["tool_calls"] = tool_calls
            if ts:
                entry["timestamp"] = ts
            result.append(entry)

    return result


def _preserve_permission_metadata(rebuilt: list, existing: list | None) -> list:
    """Carry streamed permission decisions into finalized structured tool parts."""
    metadata_by_tool_call_id: dict[str, dict[str, dict]] = {}
    for message in existing or []:
        if not isinstance(message, dict):
            continue
        for part in message.get("parts") or []:
            if not isinstance(part, dict) or part.get("type") != "tool":
                continue
            tool_call_id = str(part.get("toolCallId") or "")
            if not tool_call_id:
                continue
            preserved = {
                key: dict(value)
                for key in ("permissionDecision", "permissionResolution")
                if isinstance((value := part.get(key)), dict)
            }
            if preserved:
                metadata_by_tool_call_id.setdefault(tool_call_id, {}).update(preserved)

    if not metadata_by_tool_call_id:
        return rebuilt

    for message in rebuilt:
        if not isinstance(message, dict):
            continue
        for part in message.get("parts") or []:
            if not isinstance(part, dict) or part.get("type") != "tool":
                continue
            metadata = metadata_by_tool_call_id.get(str(part.get("toolCallId") or ""))
            if metadata:
                part.update(metadata)
    return rebuilt


def _preserve_client_message_ids(rebuilt: list, existing: list | None) -> list:
    """Keep mobile idempotency receipts when agent history rebuilds display rows."""
    existing_ids = [
        message.get("_client_message_id")
        for message in existing or []
        if isinstance(message, dict) and message.get("role") == "user"
    ]
    user_messages = [
        message
        for message in rebuilt
        if isinstance(message, dict) and message.get("role") == "user"
    ]
    for message, client_message_id in zip(user_messages, existing_ids):
        if isinstance(client_message_id, str) and client_message_id:
            message["_client_message_id"] = client_message_id
    return rebuilt


_SOURCE_TURN_RE = re.compile(r"^t(\d+)_src_\d+$")


def _source_turn(source_id: str) -> int | None:
    """Turn index encoded in a ``t{turn}_src_{n}`` id, or None if unparseable."""
    match = _SOURCE_TURN_RE.match(str(source_id))
    return int(match.group(1)) if match else None


def _preserve_trailing_notices(rebuilt: list, existing: list | None) -> list:
    """Carry notice rows at the tail of the display log onto the rebuilt one.

    The rebuild reconstructs everything from pydantic-ai history, and a notice
    has no counterpart there -- it is something the server said about the run
    rather than something in it (images dropped for a blind model, sub-agents
    stopped along with the chat). So every rebuild silently deleted them.

    Only trailing notices are carried, and in their original order: those are
    the ones the rebuild is about to drop off the end. Re-appending a notice
    from the middle of an older turn would walk it to the bottom of the log a
    little further with every turn.
    """
    rows = list(existing or [])
    trailing: list = []
    for row in reversed(rows):
        if isinstance(row, dict) and row.get("role") == "notice":
            trailing.append(row)
            continue
        break
    if not trailing:
        return rebuilt
    return [*rebuilt, *reversed(trailing)]


def _trigger_placeholder_prefix() -> str:
    from suzent.core.system_reminder import TRIGGER_MARK

    return f"{TRIGGER_MARK}[system trigger: "


def trigger_rows_for_snapshot(
    rendered_prompt: str | None, is_heartbeat: bool, part: Any
) -> list[dict]:
    """Display rows that must become durable with the history they describe.

    Takes the rendered prompt, not the reminders that went into it: the row has
    to say what the model was shown, and the only thing that knows that is the
    text that was sent.

    A reminder-only turn has no user text, so its row cannot be rebuilt once the
    reminder block stops being authenticatable after a restart. The row is keyed
    to the prompt part's own timestamp so restoration can match the occurrence.

    Heartbeats return nothing, and that exclusion is the whole reason this is a
    function rather than a condition inline. ``_persist_state`` sets
    ``skip_messages=is_heartbeat`` deliberately, and ``_rollback_heartbeat_messages``
    only runs after a successful ``HEARTBEAT_OK`` — so a heartbeat row persisted
    here would survive every failure path and leave the internal prompt in
    someone's visible transcript. An earlier attempt at this shipped exactly that
    bug, so the rule is asserted by a test rather than trusted to a comment.
    """
    if not rendered_prompt or is_heartbeat:
        return []

    from suzent.core.system_reminder import extract_system_reminder_display_trigger

    # Read back out of the block that was just built, rather than derived from
    # the same inputs a second time. Every rule the builder applies — joining,
    # sanitizing, deduplicating, budgeting — is already baked into that text,
    # and each time this path recomputed one of them it reproduced some and
    # missed others: the transcript showed reminders twice after the model
    # stopped seeing them twice, then recorded reminders dropped by the budget
    # that the model never received at all. There is nothing here left to keep
    # in step.
    display_trigger = extract_system_reminder_display_trigger(rendered_prompt)
    if not display_trigger:
        return []

    stamp = getattr(part, "timestamp", None)
    files = _extract_attachment_files(rendered_prompt)
    row: dict = {
        "role": "system_triggered",
        # Already sanitized by canonical_display_trigger, which is the same
        # treatment wrap_in_system_reminder gives it. Scheduled prompts and
        # subagent results are user-influenced, and _preserve_display_triggers
        # prefers this stored content over the placeholder rebuilt from history
        # — so an unsanitized value would put delimiters back into the visible
        # transcript permanently.
        "content": display_trigger,
        "trigger_origin": "runtime",
    }
    if files:
        row["files"] = files
    if stamp:
        row["timestamp"] = stamp.isoformat()
    return [row]


def _presave_row_matches_tail(row: dict, tail: list[dict]) -> bool:
    """Match a pre-saved row against the transcript tail.

    ``prewrite_prompt`` writes the user's message with extra fields such as
    ``files``, ``metadata``, or ``client_message_id`` before ``process_turn``
    runs. Raw dict equality misses that row and appends a second copy without
    attachments, so user rows match on role + trimmed content.
    """
    if row in tail:
        return True
    if row.get("role") == "user":
        content = (row.get("content") or "").strip()
        return any(
            existing_row.get("role") == "user"
            and (existing_row.get("content") or "").strip() == content
            for existing_row in tail
        )
    return False


def _presave_turn_rows(
    chat_id: str, visible_prompt: str, trigger_rows: list[dict]
) -> None:
    """Show a sub-agent's prompt and reminders while its turn is still running.

    Sub-agent chats are stateless, so nothing reaches ``messages`` until
    post-processing rebuilds them from the finished history; anyone watching
    the child meanwhile saw only the streamed answer. The rebuild replaces
    these rows wholesale, and ``_preserve_display_triggers`` keeps the
    trigger rows' stored content, so writing them early duplicates nothing.
    """
    rows: list[dict] = []
    if visible_prompt and visible_prompt.strip():
        rows.append({"role": "user", "content": visible_prompt.strip()})
    rows.extend(trigger_rows)
    if not rows:
        return
    try:
        db = get_database()
        chat = db.get_chat(chat_id)
        if chat is None:
            return
        existing = list(chat.messages or [])
        # Only the tail: a resumed child may legitimately repeat an earlier prompt.
        tail = existing[-len(rows) :]
        added = [row for row in rows if not _presave_row_matches_tail(row, tail)]
        if added:
            db.update_chat(chat_id, messages=existing + added)
    except Exception as e:
        logger.warning(f"Could not pre-save turn rows for {chat_id}: {e}")


def _preserve_display_triggers(rebuilt: list, existing: list | None) -> list:
    """Restore ``system_triggered`` rows the rebuild can no longer reconstruct.

    A cron or heartbeat turn carries no user text: its whole visible record is
    the ``display_trigger`` nested inside the reminder block. That block is
    dropped on restart — text we cannot authenticate must not be trusted — so
    the turn rebuilds as a plain ``[system trigger: ...]`` line.

    Rows are matched on ``timestamp``, which pydantic-ai sets when the part is
    created and which survives in serialized state. That is a per-turn identity,
    and it is the whole point: matching on the *label* instead lets a forged
    block borrow the provenance of a genuine trigger that happens to share a
    label, because the label is exactly the part an attacker controls. Position
    is no good either — ``_coalesce_unanswered_cron_triggers`` collapses
    consecutive unanswered triggers, so rebuilt and stored rows do not line up.

    Restoration requires all three, and none substitutes for another:

    * the stored row carries ``trigger_origin="runtime"``, written when the turn
      ran from a block bearing this process's token. A display log predating
      ingress sanitizing can hold a forged trigger row, so an unstamped one
      proves nothing;
    * the two rows share a timestamp, which ties the proof to *this* occurrence
      rather than to some other turn with the same label;
    * the rebuilt row still looks like a placeholder this runtime emitted.

    A turn whose stored row was coalesced away keeps the plain text line. There
    is no evidence it was a trigger, and inventing some is how the previous four
    attempts at this went wrong.

    The stamped row is committed by ``commit_snapshot_state`` in the same
    transaction as the history it describes, so a process that snapshots and then
    exits still has both. Writing it separately was tried and withdrawn twice
    over: as a post-processing-only write it could be lost to an early exit, and
    as an eager write at turn start it bypassed ``skip_messages=is_heartbeat``
    and raced the previous turn's finalizer. See ``trigger_rows_for_snapshot``.
    """
    if not existing or not rebuilt:
        return rebuilt

    stamped_by_timestamp = {
        stored.get("timestamp"): stored
        for stored in existing
        if isinstance(stored, dict)
        and stored.get("role") == "system_triggered"
        and stored.get("trigger_origin") == "runtime"
        and stored.get("timestamp")
    }
    if not stamped_by_timestamp:
        return rebuilt

    prefix = _trigger_placeholder_prefix()
    for index, row in enumerate(rebuilt):
        if not isinstance(row, dict) or row.get("role") != "user":
            continue
        content = str(row.get("content") or "").strip()
        if not content.startswith(prefix) or not content.endswith("]"):
            continue
        stored = stamped_by_timestamp.get(row.get("timestamp"))
        if stored is None:
            continue
        restored = dict(row)
        restored["role"] = "system_triggered"
        restored["content"] = stored.get("content") or content[len(prefix) : -1].strip()
        if not restored.get("files") and stored.get("files"):
            restored["files"] = stored["files"]
        # Carry the stamp: the restored row is what the next save persists, and
        # without it the trigger degrades one turn later.
        restored["trigger_origin"] = "runtime"
        rebuilt[index] = restored

    return rebuilt


def _preserve_citation_sources(rebuilt: list, existing: list | None) -> list:
    """Carry citation metadata from draft display rows into rebuilt rows.

    A source belongs to the assistant message produced in its turn, whether or
    not the model emitted an inline ``[[cite:...]]`` marker for it — this mirrors
    the streaming path, which persists *every* registered source onto that turn's
    message. Association is by the turn index encoded in the source id
    (``t{turn}_src_n``): the k-th assistant message (0-based) in the rebuilt log
    is turn k, matching how ``CitationManager`` is seeded in streaming.py (turn =
    count of prior responses). Sources whose turn falls outside the rebuilt range
    (or have an unparseable id) are attached to the last assistant message so
    they are never silently dropped.
    """
    sources_by_id = _collect_citation_sources(existing or [])
    sources_by_id.update(_collect_citation_sources(rebuilt))

    if not sources_by_id:
        return rebuilt

    # assistant message index (0-based) -> its position in `rebuilt`.
    assistant_positions = [
        idx
        for idx, message in enumerate(rebuilt)
        if isinstance(message, dict) and message.get("role") == "assistant"
    ]
    if not assistant_positions:
        return rebuilt

    last_turn = len(assistant_positions) - 1
    # Group sources by the assistant-message index they belong to.
    sources_for_message: dict[int, list[dict]] = {}
    for source_id, source in sources_by_id.items():
        turn = _source_turn(source_id)
        if turn is None or turn < 0 or turn > last_turn:
            # Unparseable id or a turn outside the rebuilt range — fall back to
            # the final assistant message rather than dropping the source.
            turn = last_turn
        sources_for_message.setdefault(turn, []).append(source)

    result = list(rebuilt)
    for turn, matched in sources_for_message.items():
        pos = assistant_positions[turn]
        message = result[pos]
        raw_parts = message.get("parts")
        if raw_parts is None:
            parts: list = []
        elif isinstance(raw_parts, list):
            parts = list(raw_parts)
        else:
            continue

        existing_idx = next(
            (
                idx
                for idx, part in enumerate(parts)
                if isinstance(part, dict) and part.get("type") == "citation-sources"
            ),
            None,
        )
        if existing_idx is None:
            parts.append({"type": "citation-sources", "citationSources": matched})
            result[pos] = {**message, "parts": parts}
            continue

        part = parts[existing_idx]
        existing_sources = part.get("citationSources")
        if not isinstance(existing_sources, list):
            existing_sources = []
        merged = {
            str(source.get("id")): dict(source)
            for source in existing_sources
            if isinstance(source, dict) and source.get("id")
        }
        for source in matched:
            merged[str(source["id"])] = dict(source)
        parts[existing_idx] = {**part, "citationSources": list(merged.values())}
        result[pos] = {**message, "parts": parts}

    return result


def collect_citation_sources(messages: list) -> list[dict]:
    """Collect deduplicated citation sources persisted across chat messages."""
    from suzent.core.citation_codec import collect_citation_sources as _collect

    return _collect(messages)


def _collect_citation_sources(messages: list) -> dict[str, dict]:
    from suzent.core.citation_codec import collect_citation_sources_by_id

    return collect_citation_sources_by_id(messages)


def _append_inline_a2ui_surfaces(
    display_messages: list, inline_a2ui_surfaces: dict | None
) -> list:
    if not inline_a2ui_surfaces:
        return display_messages

    # Deferred surfaces (ask_question) are transient — the agent blocks on them
    # and the frontend removes them once answered. Writing one into the display
    # log makes the answered question reappear when the turn is reloaded.
    surfaces = [
        surface
        for surface in inline_a2ui_surfaces.values()
        if isinstance(surface, dict) and not surface.get("deferred")
    ]
    if not surfaces:
        return display_messages

    import json
    from urllib.parse import quote

    def render_inline_a2ui(surface: dict) -> str:
        encoded = quote(json.dumps(surface, ensure_ascii=False))
        return f'\n\n<div data-a2ui="{encoded}"></div>\n\n'

    target_entry = next(
        (m for m in reversed(display_messages) if m.get("role") == "assistant"), None
    )
    if target_entry is None:
        target_entry = {"role": "assistant", "content": ""}
        display_messages.append(target_entry)

    target_entry["content"] = (target_entry.get("content") or "") + "".join(
        render_inline_a2ui(surface) for surface in surfaces
    )
    target_parts = target_entry.setdefault("parts", [])
    if isinstance(target_parts, list):
        target_parts.extend(
            {"type": "a2ui", "surface": surface} for surface in surfaces
        )
    return display_messages
