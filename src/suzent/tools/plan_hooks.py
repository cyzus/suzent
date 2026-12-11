from typing import Any, Optional

from suzent.database import get_database
from suzent.logger import get_logger

logger = get_logger(__name__)


def active_goal_identity(chat_id: str) -> Optional[tuple[int, int]]:
    """Identity of the goal active for *chat_id* right now, as (id, generation).

    Read at turn start so the charge can be pinned to it. Without that, a goal
    created during the turn is billed for its own setup, and at max_turns=1 it
    pauses before running a single autonomous step.

    Generation rather than objective text. Replacing a goal reuses the row and
    resets turns_elapsed, so the id is unchanged — and the objective can be
    re-set to the same string, for instance to change only max_turns, so that
    does not distinguish them either. The counter is bumped on replacement and
    nothing else, which is the property actually needed.
    """
    try:
        db = get_database()
        project_id = db.get_chat_project_id(chat_id)
        if not project_id:
            return None
        goal = db.get_goal(project_id, chat_id=chat_id)
        if goal and goal.status == "active":
            return (goal.id, goal.generation or 0)
    except Exception as e:
        logger.debug(f"Could not read active goal for chat {chat_id}: {e}")
    return None


def advance_goal_turn(
    chat_id: str, only_goal: Optional[tuple[int, int]] = None
) -> None:
    """Charge one turn against the active goal's budget.

    Called once per completed user turn from the chat lifecycle, not from the
    reminder hook. Building a prompt is a read, and this used to run inside it —
    so the budget was charged by every path that assembled a reminder, including
    heartbeats, approval resumes and tool continuations, none of which are a turn
    the user took. Retries charged again for work already paid for.

    Best-effort: a goal that misses one increment is better than a turn that
    fails because its bookkeeping did.
    """
    try:
        db = get_database()
        project_id = db.get_chat_project_id(chat_id)
        if not project_id:
            return
        goal = db.get_goal(project_id, chat_id=chat_id)
        if not goal or goal.status != "active":
            return
        # Only the goal that was already running when the turn began. One
        # created — or replaced — during the turn did not cost it anything.
        if only_goal is not None and (goal.id, goal.generation or 0) != only_goal:
            logger.debug(
                f"Not charging chat {chat_id}: the active goal changed during the turn"
            )
            return
        db.update_goal(goal.id, turns_elapsed=goal.turns_elapsed + 1)
    except Exception as e:
        logger.warning(f"Could not advance goal turn count for chat {chat_id}: {e}")


async def plan_reminder_hook(chat_id: str, deps: Any) -> Optional[str]:
    """Inject the active project Goal and open Tasks into the system reminder.

    Pure read, and deliberately so: reminder providers run on every path that
    assembles a prompt, so anything mutating here is charged to turns the user
    never took — see advance_goal_turn.

    The body is synchronous database access, which is why it runs on a worker
    thread. A provider that blocks the event loop cannot be timed out, because
    cancelling needs the loop to run, so a stalled database would otherwise hold
    the turn open past the provider deadline. Being read-only is what makes that
    safe: a thread that outlives its cancelled await changes nothing.
    """
    from suzent.core.system_reminder import run_provider_blocking

    return await run_provider_blocking(_build_plan_reminder, chat_id)


# Keep the tasks reminder compact enough to always fit inside the 6000-char
# system-reminder budget alongside a Regent dispatch trigger. Dumping every
# project task's full description can easily exceed 25k chars and cause the
# whole fragment to be dropped, hiding this session's own bound task.
_BOUND_TASK_DESC_CHARS = 300
_MAX_OTHER_PROJECT_TASKS = 12
_TASKS_SECTION_MAX_CHARS = 2200


def _clip_line(text: Any, limit: int) -> str:
    cleaned = " ".join(str(text or "").split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1].rstrip() + "…"


def _format_task_header(task: Any) -> str:
    assignee_str = f" ({task.assignee})" if task.assignee else ""
    blocks_str = (
        f" blocks: {', '.join(f'#{b}' for b in task.blocks)}" if task.blocks else ""
    )
    blocked_by_str = (
        f" blocked by: {', '.join(f'#{b}' for b in task.blocked_by)}"
        if task.blocked_by
        else ""
    )
    return (
        f"  [#{task.id}] {task.title}{assignee_str} — {task.status}"
        f"{blocks_str}{blocked_by_str}"
    )


def _build_plan_reminder(chat_id: str) -> Optional[str]:
    db = get_database()
    project_id = db.get_chat_project_id(chat_id)
    if not project_id:
        return None

    parts = []

    goal = db.get_goal(project_id, chat_id=chat_id)
    if goal and goal.status == "active":
        turns_info = ""
        over_budget = False
        if goal.max_turns:
            remaining = goal.max_turns - goal.turns_elapsed
            turns_info = f" ({goal.turns_elapsed}/{goal.max_turns} turns used, {remaining} remaining)"
            over_budget = remaining <= 0
        parts.append(f"[ACTIVE GOAL] {goal.objective}{turns_info}")
        for sg in goal.subgoals:
            parts.append(f"  - {sg}")
        if over_budget:
            parts.append(
                "**WARNING: turn budget exhausted.** You must stop working on this goal, "
                "call manage_goal(action='pause') immediately, and inform the user."
            )
        else:
            parts.append(
                "Evaluate: if the goal is achieved call manage_goal(action='clear'). Otherwise keep working."
            )

    active_tasks = db.list_tasks(
        project_id=project_id,
        include_completed=False,
        include_cancelled=False,
    )
    if active_tasks:
        own_tasks = [
            task
            for task in active_tasks
            if task.chat_id == chat_id or task.assignee == chat_id
        ]
        other_tasks = [
            task
            for task in active_tasks
            if task.chat_id != chat_id and task.assignee != chat_id
        ]

        task_lines = [
            f"\n[ACTIVE TASKS] (project: {project_id})",
            "Maintain task progress automatically with update_task. Use active_form for "
            "the current step. When pausing to wait for user decision, approval, or "
            "input, set status='blocked' with waiting_kind='user', waiting_reason, and "
            "next_action; never imply that execution continues while waiting for the "
            "user. On completion, record result_summary and result_path if a file was "
            "produced. If the user abandons a task, mark it cancelled. Reuse existing "
            "tasks rather than creating duplicates.",
        ]
        used_chars = sum(len(line) + 1 for line in task_lines)

        if own_tasks:
            task_lines.append("Bound to this session:")
            used_chars += len(task_lines[-1]) + 1
            for index, task in enumerate(own_tasks):
                entry = [_format_task_header(task)]
                if index < 5 and (
                    desc := _clip_line(task.description, _BOUND_TASK_DESC_CHARS)
                ):
                    entry.append(f"    {desc}")
                if task.waiting_reason:
                    entry.append(
                        f"    Waiting ({task.waiting_kind}): "
                        f"{_clip_line(task.waiting_reason, 180)}"
                    )
                if task.next_action:
                    entry.append(
                        f"    Next action: {_clip_line(task.next_action, 180)}"
                    )
                task_lines.extend(entry)
                used_chars += sum(len(line) + 1 for line in entry)

        if other_tasks:
            header = "Other open project tasks (use list_tasks for details):"
            remaining_budget = _TASKS_SECTION_MAX_CHARS - used_chars - len(header) - 64
            if remaining_budget > 0:
                task_lines.append(header)
                used_chars += len(header) + 1
                shown = 0
                for task in other_tasks[:_MAX_OTHER_PROJECT_TASKS]:
                    line = _format_task_header(task)
                    if task.waiting_reason:
                        line += f" (waiting: {_clip_line(task.waiting_reason, 80)})"
                    if used_chars + len(line) + 1 > _TASKS_SECTION_MAX_CHARS:
                        break
                    task_lines.append(line)
                    used_chars += len(line) + 1
                    shown += 1
                omitted = len(other_tasks) - shown
                if omitted > 0:
                    task_lines.append(
                        f"  … {omitted} more open project task(s) (use list_tasks)"
                    )
            else:
                task_lines.append(
                    f"  … {len(other_tasks)} other open project task(s) (use list_tasks)"
                )

        parts.extend(task_lines)

    return "\n".join(parts) if parts else None
