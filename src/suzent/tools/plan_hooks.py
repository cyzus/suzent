import hashlib
import re
from typing import Any, Iterable, Optional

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
    from suzent.core.system_reminder import run_provider_blocking, sent_fragments

    return await run_provider_blocking(
        _build_plan_reminder, chat_id, sent_fragments(deps)
    )


# Keep the tasks reminder compact enough to always fit inside the 6000-char
# system-reminder budget alongside a Regent dispatch trigger. Dumping every
# project task's full description can easily exceed 25k chars and cause the
# whole fragment to be dropped, hiding this session's own bound task.
_BOUND_TASK_DESC_CHARS = 300
_MAX_OTHER_PROJECT_TASKS = 12
_TASKS_SECTION_MAX_CHARS = 2200
_MAX_STEPS = 15
_STEP_TITLE_CHARS = 100

# First line of every full snapshot. A later turn whose plan has the same
# revision sends a short pointer to that snapshot instead of repeating it.
_REVISION_LINE_RE = re.compile(r"\[plan rev=([0-9a-f]{12})\]")
_COMPACT_GOAL_CHARS = 200
_MAX_CURRENT_TASKS = 3


def _last_sent_revision(sent: Iterable[str]) -> Optional[str]:
    found = None
    for fragment in sent:
        if match := _REVISION_LINE_RE.fullmatch(fragment.partition("\n")[0].strip()):
            found = match.group(1)
    return found


def _clip_line(text: Any, limit: int) -> str:
    cleaned = " ".join(str(text or "").split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1].rstrip() + "…"


def _format_task_header(task: Any, chat_id: str) -> str:
    assignee_str = (
        f" ({task.assignee})" if task.assignee and task.assignee != chat_id else ""
    )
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


def _step_lines(steps: list[Any]) -> list[str]:
    if not steps:
        return []
    lines = [
        "\n[CURRENT STEPS] (this chat's checklist)",
        "Finish one step and start the next in a single update_task call. If these "
        "no longer fit the request, replace them with create_tasks.",
    ]
    lines += [
        f"  [#{step.id}] {_clip_line(step.title, _STEP_TITLE_CHARS)} — {step.status}"
        for step in steps[:_MAX_STEPS]
    ]
    if len(steps) > _MAX_STEPS:
        lines.append(f"  … {len(steps) - _MAX_STEPS} more step(s) (use list_tasks)")
    return lines


def _goal_status(goal: Any) -> tuple[str, str]:
    """The turn count and the instruction that go with an active goal.

    Kept apart from the snapshot because the count moves every turn: hashing it
    would make every turn look like a changed plan.
    """
    instruction = (
        "Evaluate: if the goal is achieved call manage_goal(action='clear'). "
        "Otherwise keep working."
    )
    if not goal.max_turns:
        return "", instruction
    remaining = goal.max_turns - goal.turns_elapsed
    if remaining <= 0:
        instruction = (
            "**WARNING: turn budget exhausted.** You must stop working on this goal, "
            "call manage_goal(action='pause') immediately, and inform the user."
        )
    return (
        f" ({goal.turns_elapsed}/{goal.max_turns} turns used, {remaining} remaining)",
        instruction,
    )


def _build_plan_reminder(chat_id: str, sent: Iterable[str] = ()) -> Optional[str]:
    """The goal and open tasks: in full when changed, else a short pointer.

    *sent* is the reminder fragments still in the chat's history.
    """
    db = get_database()
    project_id = db.get_chat_project_id(chat_id)
    if not project_id:
        return None

    goal = db.get_goal(project_id, chat_id=chat_id)
    if goal and goal.status != "active":
        goal = None
    open_items = db.list_tasks(
        project_id=project_id,
        include_completed=False,
        include_cancelled=False,
        steps_for_chat=chat_id,
    )
    if not goal and not open_items:
        return None
    steps = [item for item in open_items if item.kind == "step"]
    tasks = [item for item in open_items if item.kind != "step"]

    own_tasks = [t for t in tasks if chat_id in (t.chat_id, t.assignee)]
    other_tasks = [t for t in tasks if chat_id not in (t.chat_id, t.assignee)]
    step_lines = _step_lines(steps)
    task_lines = _task_lines(chat_id, project_id, own_tasks, other_tasks)
    subgoals = [f"  - {sg}" for sg in goal.subgoals] if goal else []

    state = [goal.objective if goal else "", *subgoals, *step_lines, *task_lines]
    revision = hashlib.sha256("\n".join(state).encode("utf-8")).hexdigest()[:12]
    unchanged = _last_sent_revision(sent) == revision

    parts = [] if unchanged else [f"[plan rev={revision}]"]
    if goal:
        turns_info, instruction = _goal_status(goal)
        objective = (
            _clip_line(goal.objective, _COMPACT_GOAL_CHARS)
            if unchanged
            else goal.objective
        )
        parts.append(f"[ACTIVE GOAL] {objective}{turns_info}")
        if not unchanged:
            parts.extend(subgoals)
        parts.append(instruction)
    if not unchanged:
        return "\n".join([*parts, *step_lines, *task_lines])
    if steps:
        parts.append(_unchanged_line("CURRENT STEPS", steps))
    if tasks:
        parts.append(_unchanged_line("ACTIVE TASKS", own_tasks))
    return "\n".join(parts)


def _unchanged_line(section: str, items: list[Any]) -> str:
    line = f"[{section}] Unchanged since the last full list above."
    current = [t for t in items if t.status == "in_progress"] or items[:1]
    if current:
        line += " Current: " + "; ".join(
            f"[#{t.id}] {_clip_line(t.title, 80)} — {t.status}"
            for t in current[:_MAX_CURRENT_TASKS]
        )
    return line


def _task_lines(
    chat_id: str, project_id: str, own_tasks: list[Any], other_tasks: list[Any]
) -> list[str]:
    """The full task list, kept within ``_TASKS_SECTION_MAX_CHARS``."""
    if not own_tasks and not other_tasks:
        return []
    lines = [
        f"\n[ACTIVE TASKS] (project: {project_id})",
        "Keep these current with update_task.",
    ]
    used_chars = sum(len(line) + 1 for line in lines)

    if own_tasks:
        lines.append("Bound to this session:")
        used_chars += len(lines[-1]) + 1
        for index, task in enumerate(own_tasks):
            entry = [_format_task_header(task, chat_id)]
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
                entry.append(f"    Next action: {_clip_line(task.next_action, 180)}")
            lines.extend(entry)
            used_chars += sum(len(line) + 1 for line in entry)

    if other_tasks:
        header = "Other open project tasks (use list_tasks for details):"
        if _TASKS_SECTION_MAX_CHARS - used_chars - len(header) - 64 <= 0:
            lines.append(
                f"  … {len(other_tasks)} other open project task(s) (use list_tasks)"
            )
            return lines
        lines.append(header)
        used_chars += len(header) + 1
        shown = 0
        for task in other_tasks[:_MAX_OTHER_PROJECT_TASKS]:
            line = _format_task_header(task, chat_id)
            if task.waiting_reason:
                line += f" (waiting: {_clip_line(task.waiting_reason, 80)})"
            if used_chars + len(line) + 1 > _TASKS_SECTION_MAX_CHARS:
                break
            lines.append(line)
            used_chars += len(line) + 1
            shown += 1
        omitted = len(other_tasks) - shown
        if omitted > 0:
            lines.append(f"  … {omitted} more open project task(s) (use list_tasks)")
    return lines
