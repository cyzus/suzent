from datetime import datetime, timezone
from typing import List, Optional

from sqlmodel import or_, select

from suzent.core.goal_task_events import emit_goal_task_changed

from .models import TaskKind, TaskModel


class TaskOperationsMixin:
    def create_task(
        self,
        project_id: str,
        title: str,
        description: str,
        chat_id: Optional[str] = None,
        active_form: Optional[str] = None,
        status: str = "pending",
        assignee: Optional[str] = None,
        blocks: Optional[List[int]] = None,
        blocked_by: Optional[List[int]] = None,
        kind: TaskKind = "task",
    ) -> TaskModel:
        """Create a new task for a project, optionally owned by a specific chat."""
        now = datetime.now(timezone.utc)
        task = TaskModel(
            project_id=project_id,
            chat_id=chat_id,
            title=title,
            description=description,
            active_form=active_form,
            status=status,
            kind=kind,
            assignee=assignee,
            blocks=blocks or [],
            blocked_by=blocked_by or [],
            created_at=now,
            updated_at=now,
        )
        with self._session() as session:
            session.add(task)
            session.commit()
            session.refresh(task)
            emit_goal_task_changed(
                entity="task",
                action="created",
                project_id=task.project_id,
                chat_id=task.chat_id,
                task_id=task.id,
            )
            return task

    def get_task(self, task_id: int) -> Optional[TaskModel]:
        """Return a task by id, or None."""
        with self._session() as session:
            return session.get(TaskModel, task_id)

    def list_tasks(
        self,
        project_id: str,
        chat_id: Optional[str] = None,
        status: Optional[str] = None,
        assignee: Optional[str] = None,
        include_completed: bool = False,
        include_cancelled: bool = False,
        steps_for_chat: Optional[str] = None,
    ) -> List[TaskModel]:
        """Return tasks for a project, optionally scoped to a chat.

        Checklist steps are left out unless *steps_for_chat* names the chat that
        owns them, so a caller has to ask before a step can count as project work.
        """
        with self._session() as session:
            stmt = select(TaskModel).where(TaskModel.project_id == project_id)
            if steps_for_chat is None:
                stmt = stmt.where(TaskModel.kind != "step")
            else:
                stmt = stmt.where(
                    or_(TaskModel.kind != "step", TaskModel.chat_id == steps_for_chat)
                )
            if chat_id is not None:
                stmt = stmt.where(TaskModel.chat_id == chat_id)
            if status:
                stmt = stmt.where(TaskModel.status == status)
            else:
                if not include_completed:
                    stmt = stmt.where(TaskModel.status != "completed")
                if not include_cancelled:
                    stmt = stmt.where(TaskModel.status != "cancelled")
            if assignee:
                stmt = stmt.where(TaskModel.assignee == assignee)
            stmt = stmt.order_by(TaskModel.created_at.asc())
            return list(session.exec(stmt).all())

    def update_task(self, task_id: int, **kwargs) -> Optional[TaskModel]:
        """Update arbitrary fields on a task."""
        with self._session() as session:
            task = session.get(TaskModel, task_id)
            if not task:
                return None
            if "status" in kwargs:
                kwargs["completed_at"] = (
                    datetime.now(timezone.utc)
                    if kwargs["status"] == "completed"
                    else None
                )
                if kwargs["status"] != "blocked":
                    kwargs.update(
                        waiting_kind=None, waiting_reason=None, next_action=None
                    )
            for key, value in kwargs.items():
                setattr(task, key, value)
            changed_dependents: list[TaskModel] = []
            if kwargs.get("status") == "completed":
                # Check all open tasks across projects so moving a session (and
                # its bound tasks) to another project never breaks dependency
                # unblocking for tasks left behind in the original project.
                dependents = session.exec(
                    select(TaskModel).where(
                        TaskModel.status.not_in(["completed", "cancelled"])
                    )
                ).all()
                for dependent in dependents:
                    if task_id in (dependent.blocked_by or []):
                        dependent.blocked_by = [
                            item for item in dependent.blocked_by if item != task_id
                        ]
                        if (
                            not dependent.blocked_by
                            and dependent.status == "blocked"
                            and dependent.waiting_kind == "dependency"
                        ):
                            dependent.status = "pending"
                            dependent.waiting_kind = None
                            dependent.waiting_reason = None
                            dependent.next_action = None
                        session.add(dependent)
                        dependent.updated_at = datetime.now(timezone.utc)
                        changed_dependents.append(dependent)
            task.updated_at = datetime.now(timezone.utc)
            session.add(task)
            session.commit()
            session.refresh(task)
            for dependent in changed_dependents:
                emit_goal_task_changed(
                    entity="task",
                    action="updated",
                    project_id=dependent.project_id,
                    chat_id=dependent.chat_id,
                    task_id=dependent.id,
                )
            emit_goal_task_changed(
                entity="task",
                action="updated",
                project_id=task.project_id,
                chat_id=task.chat_id,
                task_id=task.id,
            )
            return task

    def delete_chat_steps(self, project_id: str, chat_id: str) -> int:
        """Delete a chat's checklist steps, finished or not; return how many."""
        with self._session() as session:
            steps = session.exec(
                select(TaskModel)
                .where(TaskModel.chat_id == chat_id)
                .where(TaskModel.kind == "step")
            ).all()
            for step in steps:
                session.delete(step)
            session.commit()
        if steps:
            emit_goal_task_changed(
                entity="task",
                action="deleted",
                project_id=project_id,
                chat_id=chat_id,
            )
        return len(steps)

    def delete_task(self, task_id: int) -> bool:
        """Delete a task. Returns True if deleted, False if not found."""
        with self._session() as session:
            task = session.get(TaskModel, task_id)
            if not task:
                return False
            project_id = task.project_id
            chat_id = task.chat_id
            session.delete(task)
            session.commit()
            emit_goal_task_changed(
                entity="task",
                action="deleted",
                project_id=project_id,
                chat_id=chat_id,
                task_id=task_id,
            )
            return True
