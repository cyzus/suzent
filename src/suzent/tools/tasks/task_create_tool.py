from typing import Annotated, List, Literal, Optional

from pydantic import BaseModel, Field
from pydantic_ai import RunContext

from suzent.core.agent_deps import AgentDeps
from suzent.database import get_database
from suzent.database.models import TaskKind
from suzent.logger import get_logger
from suzent.tools.base import Tool, ToolErrorCode, ToolGroup, ToolResult
from suzent.tools.tasks.project_scope import (
    reject_bad_dependencies,
    require_project_id,
)

logger = get_logger(__name__)


class TaskInput(BaseModel):
    title: str = Field(description="Short task title")
    kind: TaskKind = Field(
        default="step",
        description=(
            "step: an item on this chat's own checklist. task: durable project work "
            "that spans turns, is delegated, has dependencies, or waits on someone."
        ),
    )
    status: Literal["pending", "in_progress"] = Field(
        default="pending", description="in_progress for the one you are starting now"
    )
    description: str = Field(
        default="", description="Detail for kind='task'; steps rarely need it"
    )
    active_form: Optional[str] = Field(
        default=None,
        description="Present-continuous display text shown while in progress, e.g. 'Setting up environment'",
    )
    blocks: Optional[List[int]] = Field(
        default=None, description="IDs of existing tasks this task blocks"
    )
    blocked_by: Optional[List[int]] = Field(
        default=None, description="IDs of existing tasks that block this task"
    )
    after: Optional[List[int]] = Field(
        default=None,
        description=(
            "Earlier items in this same call that block this task, by position: "
            "1 is the first item"
        ),
    )


class TaskCreateTool(Tool):
    name: str = "TaskCreateTool"
    tool_name: str = "create_tasks"
    group: ToolGroup = ToolGroup.TASKS
    session_guidance: str = (
        "Before long work, list its steps with create_tasks so the user can follow "
        "along: building something with several modules, changes across many files, "
        "or parts that each need their own investigation. Skip it when a handful of "
        "tool calls will finish the job; one small change plus its tests and docs is "
        "a small job. Whatever the size, record a part you must leave until the user "
        "decides something as a blocked kind='task'. On a long job, complete each "
        "step when it is done rather than all at the end, and send that update_task "
        "in the same response as the next step's first tool call."
    )

    def forward(
        self,
        ctx: RunContext[AgentDeps],
        tasks: Annotated[
            List[TaskInput],
            Field(description="Everything to create, in order."),
        ],
        keep_steps: Annotated[
            bool,
            Field(
                description=(
                    "New steps replace this chat's previous steps. Set true to add "
                    "to them instead."
                )
            ),
        ] = False,
    ) -> ToolResult:
        project_id, no_project = require_project_id(ctx)
        if no_project:
            return no_project
        if not tasks:
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                "tasks list cannot be empty.",
            )

        if any(t.kind == "step" and (t.blocks or t.blocked_by) for t in tasks):
            return ToolResult.error_result(
                ToolErrorCode.INVALID_ARGUMENT,
                "Steps run in order and take no dependencies. "
                "Use kind='task' for work with dependencies.",
            )
        for index, t in enumerate(tasks):
            for position in t.after or []:
                if not 1 <= position <= index:
                    return ToolResult.error_result(
                        ToolErrorCode.INVALID_ARGUMENT,
                        f"'after' on item {index + 1} must name an earlier item, "
                        f"not {position}.",
                    )

        db = get_database()
        linked = [i for t in tasks for i in (*(t.blocks or []), *(t.blocked_by or []))]
        if refused := reject_bad_dependencies(db, project_id, linked):
            return refused

        replaced = 0
        if not keep_steps and any(t.kind == "step" for t in tasks):
            replaced = db.delete_chat_steps(project_id, ctx.deps.chat_id)

        created = []
        created_ids: list[int] = []
        for t in tasks:
            task = db.create_task(
                project_id=project_id,
                chat_id=ctx.deps.chat_id,
                title=t.title,
                description=t.description,
                active_form=t.active_form,
                status=t.status,
                kind=t.kind,
                assignee=ctx.deps.chat_id or "human",
                blocks=t.blocks or [],
                blocked_by=[
                    *(t.blocked_by or []),
                    # Steps already run in list order, so naming one adds nothing.
                    *(
                        created_ids[position - 1]
                        for position in t.after or []
                        if t.kind == "task" and tasks[position - 1].kind == "task"
                    ),
                ],
            )
            created_ids.append(task.id)
            created.append(f"[#{task.id}] {task.title}")

        lines = "\n".join(f"  {c}" for c in created)
        note = f" (replaced {replaced} earlier step(s))" if replaced else ""
        return ToolResult.success_result(
            f"Created {len(created)} item(s){note}:\n{lines}"
        )
