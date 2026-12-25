"""Persistence for the next steps Regent suggests to the user."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlmodel import col, select, update

from .models import NextStepModel

OPEN = "open"


class NextStepOperationsMixin:
    def replace_next_steps(self, steps: list[NextStepModel]) -> list[NextStepModel]:
        """Make *steps* the only open suggestions."""
        with self._session() as session:
            session.exec(
                update(NextStepModel)
                .where(NextStepModel.status == OPEN)
                .values(status="superseded", closed_at=datetime.now(timezone.utc))
            )
            session.add_all(steps)
            session.commit()
            for step in steps:
                session.refresh(step)
            return steps

    def next_steps_since(self, since: datetime) -> list[NextStepModel]:
        """Every suggestion made after *since*, whatever became of it."""
        with self._session() as session:
            return list(
                session.exec(
                    select(NextStepModel)
                    .where(NextStepModel.created_at >= since)
                    .order_by(col(NextStepModel.id))
                ).all()
            )

    def next_steps_dismissed_since(self, since: datetime) -> list[NextStepModel]:
        """Suggestions the user turned down after *since*, newest first."""
        with self._session() as session:
            return list(
                session.exec(
                    select(NextStepModel)
                    .where(
                        NextStepModel.status == "dismissed",
                        col(NextStepModel.closed_at) >= since,
                    )
                    .order_by(col(NextStepModel.closed_at).desc())
                ).all()
            )

    def get_next_step(self, step_id: int) -> NextStepModel | None:
        with self._session() as session:
            return session.get(NextStepModel, step_id)

    def close_next_step(self, step_id: int, status: str) -> bool:
        """Close one open suggestion. False when something else closed it first."""
        with self._session() as session:
            result = session.exec(
                update(NextStepModel)
                .where(NextStepModel.id == step_id, NextStepModel.status == OPEN)
                .values(status=status, closed_at=datetime.now(timezone.utc))
            )
            session.commit()
            return result.rowcount > 0

    def reopen_next_step(self, step_id: int) -> None:
        """Put back a suggestion Regent could not be told to start."""
        with self._session() as session:
            session.exec(
                update(NextStepModel)
                .where(NextStepModel.id == step_id)
                .values(status=OPEN, closed_at=None)
            )
            session.commit()
