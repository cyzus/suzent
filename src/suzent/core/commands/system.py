import typer
from suzent.core.commands.base import register_command, CommandContext
from suzent.logger import get_logger

logger = get_logger(__name__)

_EMPTY_CONTEXT_USAGE = {
    "input_tokens": 0,
    "output_tokens": 0,
    "total_tokens": 0,
    "context_tokens": 0,
    "cache_read_tokens": 0,
    "cache_write_tokens": 0,
    "requests": 0,
}


@register_command(
    ["/status", "/stat"],
    description="Show server status, memory usage, and background health",
    usage="/status",
    surfaces=["cli", "frontend", "social"],
    category="session",
    menu_hidden_on=["frontend"],
    max_words=0,
)
def handle_status(ctx: typer.Context):
    async def _impl():
        cmd_ctx: CommandContext = ctx.obj
        import os
        import platform
        import psutil

        process = psutil.Process(os.getpid())
        mem_info = process.memory_info()
        mem_mb = mem_info.rss / 1024 / 1024

        status = [
            "🟢 **Suzent Status**",
            f"  System: {platform.system()} {platform.release()}",
            f"  Memory: {mem_mb:.1f} MB",
            f"  Python: {platform.python_version()}",
        ]

        if cmd_ctx and cmd_ctx.chat_id:
            from suzent.database import get_database
            from suzent.core.agent_serializer import deserialize_state
            from suzent.core.context_compressor import (
                estimate_tokens,
                resolve_context_limit,
            )
            from suzent.core.cost_tracker import get_cost_tracker

            db = get_database()
            chat = db.get_chat(cmd_ctx.chat_id)
            if chat:
                status.append("")
                status.append("**Session**")
                status.append(f"  Turns: {chat.turn_count}")

                if chat.agent_state:
                    state = deserialize_state(chat.agent_state)
                    if state:
                        model_id = state.get("model_id") or "unknown"
                        msg_history = state.get("message_history") or []
                        status.append(f"  Model: {model_id}")

                        budget = estimate_tokens(
                            msg_history, resolve_context_limit(state.get("model_id"))
                        )
                        pct = budget.estimated_tokens / budget.limit * 100
                        bar_filled = int(pct / 5)
                        bar = "█" * bar_filled + "░" * (20 - bar_filled)
                        status.append("")
                        status.append("**Context**")
                        status.append(f"  [{bar}] {pct:.1f}%")
                        status.append(
                            f"  ~{budget.estimated_tokens:,} / {budget.limit:,} tokens (est.)"
                        )

                tracker = get_cost_tracker()
                cost = await tracker.get_chat_cost(cmd_ctx.chat_id)
                total_in = cost.get("total_input_tokens", 0)
                total_out = cost.get("total_output_tokens", 0)
                cache_write = cost.get("total_cache_write_tokens", 0)
                cache_read = cost.get("total_cache_read_tokens", 0)
                total_cost = cost.get("total_cost_usd", 0.0)
                if total_in or total_out:
                    status.append("")
                    status.append("**Usage (this chat)**")
                    status.append(f"  Input:  {total_in:,} tokens")
                    status.append(f"  Output: {total_out:,} tokens")
                    if cache_write or cache_read:
                        status.append(f"  Cache write: {cache_write:,} tokens")
                        status.append(f"  Cache read:  {cache_read:,} tokens")
                    if total_cost > 0:
                        status.append(f"  Cost:   ${total_cost:.4f}")

        return "\n".join(status)

    return _impl


@register_command(
    ["/clear", "/reset"],
    description="Truncate the current conversation history",
    usage="/clear",
    surfaces=["cli", "frontend"],
    category="session",
    max_words=0,
)
def handle_clear(ctx: typer.Context):
    async def _impl():
        cmd_ctx: CommandContext = ctx.obj
        from suzent.core.agent_serializer import serialize_state
        from suzent.core.retry import discard_retry_checkpoint
        from suzent.core.task_registry import wait_for_background_task_prefix
        from suzent.database import get_database
        from suzent.streaming import remove_pending_approvals

        chat_id = cmd_ctx.chat_id
        # The previous turn's post-processing would write its history back.
        try:
            await wait_for_background_task_prefix(
                f"post_process_{chat_id}_", timeout=10.0
            )
        except Exception as e:
            logger.warning("[/clear] error waiting for previous post-processing: {}", e)

        db = get_database()
        # An empty state rather than None: without a state, the next turn would
        # rebuild history from the display rows, which include this command.
        # The rewrite also bumps the revision, so a late save is rejected.
        if not db.rewrite_chat_messages(chat_id, [], agent_state=serialize_state([])):
            return "No active session to clear."
        # Zeros rather than {}: clients keep their last count for missing fields.
        db.update_chat(chat_id, context_usage=dict(_EMPTY_CONTEXT_USAGE))
        discard_retry_checkpoint(chat_id)
        await remove_pending_approvals(chat_id)
        return "🧹 Conversation history cleared. New messages will start with an empty context."

    return _impl
