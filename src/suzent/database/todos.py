"""Persistence for the matters on Regent's to-do panel."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlmodel import col, select, update

from .models import TodoItemModel, chat_exists

OPEN = "open"


class TodoOperationsMixin:
    def replace_chat_todo(self, item: TodoItemModel) -> TodoItemModel | None:
        """Make *item* its chat's only open to-do. None when the chat is gone."""
        with self._session() as session:
            if not chat_exists(session, item.chat_id):
                return None
            self._close_open(session, item.chat_id, "superseded")
            session.add(item)
            session.commit()
            session.refresh(item)
            return item

    def close_chat_todos(self, chat_id: str, status: str) -> int:
        with self._session() as session:
            closed = self._close_open(session, chat_id, status)
            session.commit()
            return closed

    @staticmethod
    def _close_open(session, chat_id: str, status: str) -> int:
        return session.exec(
            update(TodoItemModel)
            .where(TodoItemModel.chat_id == chat_id, TodoItemModel.status == OPEN)
            .values(status=status, closed_at=datetime.now(timezone.utc))
        ).rowcount

    def get_todo(self, todo_id: int) -> TodoItemModel | None:
        with self._session() as session:
            return session.get(TodoItemModel, todo_id)

    def open_todos(self, chat_ids: list[str]) -> dict[str, TodoItemModel]:
        """The open to-do of each chat that has one."""
        if not chat_ids:
            return {}
        with self._session() as session:
            rows = session.exec(
                select(TodoItemModel)
                .where(
                    TodoItemModel.status == OPEN,
                    col(TodoItemModel.chat_id).in_(chat_ids),
                )
                .order_by(col(TodoItemModel.id))
            ).all()
            return {row.chat_id: row for row in rows}

    def close_todo(self, todo_id: int, status: str, answer: str | None = None) -> bool:
        """Close one open to-do. False when something else closed it first."""
        with self._session() as session:
            result = session.exec(
                update(TodoItemModel)
                .where(TodoItemModel.id == todo_id, TodoItemModel.status == OPEN)
                .values(
                    status=status, answer=answer, closed_at=datetime.now(timezone.utc)
                )
            )
            session.commit()
            return result.rowcount > 0

    def reopen_todo(self, todo_id: int) -> None:
        """Put back a to-do whose answer could not be delivered."""
        with self._session() as session:
            session.exec(
                update(TodoItemModel)
                .where(TodoItemModel.id == todo_id)
                .values(status=OPEN, answer=None, closed_at=None)
            )
            session.commit()
