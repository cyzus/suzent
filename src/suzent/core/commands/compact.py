import asyncio

import typer
from suzent.config import CONFIG
from suzent.core.commands.base import register_command, CommandContext
from suzent.logger import get_logger

logger = get_logger(__name__)


@register_command(
    ["/compact"],
    description="Summarise and compress conversation context",
    usage="/compact [focus text]",
    category="tools",
    free_text=True,
)
def handle_compact(
    ctx: typer.Context,
    focus: list[str] = typer.Argument(
        None, help="Optional text to focus the compression on"
    ),
):
    """Summarise and compress the agent's message history. Always runs (manual override)."""

    async def _impl():
        from suzent.database import get_database
        from suzent.core.agent_serializer import serialize_state, deserialize_state
        from suzent.core.context_compressor import (
            ContextCompressor,
            emit_compaction_event,
            estimate_tokens,
            resolve_context_limit,
        )

        cmd_ctx: CommandContext = ctx.obj
        focus_text = " ".join(focus).strip() if focus else None
        event_source = "manual" if cmd_ctx.surface == "manual" else "slash"

        # Wait for any in-flight post-processing from the previous turn to finish
        # before reading state. Otherwise a stale post-process job (which holds the
        # current state_revision as its expected_revision) can finalize AFTER we
        # write the compacted state and overwrite it with the full history, because
        # a plain update_chat doesn't bump the revision. We both wait here and
        # persist via commit_snapshot_state below (which bumps the revision) so any
        # late finalize no longer matches.
        try:
            from suzent.core.task_registry import wait_for_background_task_prefix

            await wait_for_background_task_prefix(
                f"post_process_{cmd_ctx.chat_id}_", timeout=10.0
            )
        except Exception as e:
            logger.warning(
                f"[/compact] error waiting for previous post-processing: {e}"
            )

        db = get_database()
        chat = db.get_chat(cmd_ctx.chat_id)
        if not chat or not chat.agent_state:
            emit_compaction_event(
                chat_id=cmd_ctx.chat_id,
                stage="skipped",
                source=event_source,
                message="No conversation history to compact.",
                persist_result=True,
            )
            return "ℹ No conversation history to compact."

        state = deserialize_state(chat.agent_state)
        if not state or not state.get("message_history"):
            emit_compaction_event(
                chat_id=cmd_ctx.chat_id,
                stage="skipped",
                source=event_source,
                message="No message history found.",
                persist_result=True,
            )
            return "ℹ No message history found."

        messages = state["message_history"]
        model_id = state.get("model_id")
        tool_names = state.get("tool_names", [])

        context_limit = resolve_context_limit(model_id)
        tokens_before = estimate_tokens(messages, context_limit).estimated_tokens
        messages_before = len(messages)

        compressor = ContextCompressor(
            chat_id=cmd_ctx.chat_id, user_id=cmd_ctx.user_id, model_id=model_id
        )
        emit_compaction_event(
            chat_id=cmd_ctx.chat_id,
            stage="start",
            source=event_source,
            messages_before=messages_before,
            tokens_before=tokens_before,
        )
        try:
            compressed = await asyncio.wait_for(
                compressor._perform_compression(messages, focus=focus_text),
                timeout=CONFIG.compaction_timeout_seconds,
            )
        except Exception as e:
            detail = (
                "Compaction timed out. Original history preserved."
                if isinstance(e, TimeoutError)
                else "Compaction failed. Original history preserved."
            )
            logger.warning("[/compact] {}: {}", cmd_ctx.chat_id, type(e).__name__)
            emit_compaction_event(
                chat_id=cmd_ctx.chat_id,
                stage="error",
                source=event_source,
                messages_before=messages_before,
                tokens_before=tokens_before,
                message=detail,
                persist_result=True,
            )
            return f"⚠ {detail}"

        if compressed is messages:
            emit_compaction_event(
                chat_id=cmd_ctx.chat_id,
                stage="skipped",
                source=event_source,
                message="Compaction did not reduce context. Original history preserved.",
                persist_result=True,
            )
            return "ℹ Compaction did not reduce context. Original history preserved."

        agent_state_bytes = serialize_state(
            compressed, model_id=model_id, tool_names=tool_names
        )
        # Persist via commit_snapshot_state so the state_revision is bumped. A late
        # post-process finalize from a prior turn checks expected_revision and will
        # now be rejected as stale instead of clobbering the compacted state.
        # Compare the revision read before summarization to protect newer writes.
        revision = db.commit_snapshot_state(
            cmd_ctx.chat_id,
            agent_state_bytes,
            expected_revision=chat.state_revision or 0,
        )
        if revision is None:
            emit_compaction_event(
                chat_id=cmd_ctx.chat_id,
                stage="skipped",
                source=event_source,
                message="Conversation changed during compaction. Newer history preserved.",
                persist_result=True,
            )
            return "ℹ Conversation changed during compaction. Please retry."

        tokens_after = estimate_tokens(compressed, context_limit).estimated_tokens
        emit_compaction_event(
            chat_id=cmd_ctx.chat_id,
            stage="complete",
            source=event_source,
            messages_before=messages_before,
            messages_after=len(compressed),
            tokens_before=tokens_before,
            tokens_after=tokens_after,
            persist_result=True,
            context_limit=context_limit,
            summary=compressor.last_summary,
        )
        before_k = round(tokens_before / 1000)
        after_k = round(tokens_after / 1000)

        logger.info(
            f"[/compact] {cmd_ctx.chat_id}: {messages_before}→{len(compressed)} msgs, ~{before_k}k→~{after_k}k tokens"
        )
        return f"✓ Context compacted: ~{before_k}k → ~{after_k}k tokens ({messages_before} → {len(compressed)} messages)"

    return _impl
