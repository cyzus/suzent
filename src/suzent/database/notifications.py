"""Persistence operations for notifications created while the UI is closed."""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlmodel import col, delete, select

from suzent.core.citation_codec import strip_citation_markers

from .models import BackgroundNotificationModel

MAX_PENDING_NOTIFICATIONS = 1000


class BackgroundNotificationOperationsMixin:
    def create_background_notification(
        self,
        *,
        source: str,
        title: str,
        result: str,
        job_id: int | None = None,
        chat_id: str | None = None,
        mailbox_item_id: int | None = None,
        held_until: datetime | None = None,
    ) -> int:
        """Persist a bounded notification and return its database ID."""
        clean_title = strip_citation_markers(title)
        clean_result = strip_citation_markers(result)
        notification = BackgroundNotificationModel(
            source=source[:50],
            title=clean_title[:200],
            result=clean_result[:2000],
            job_id=job_id,
            chat_id=chat_id,
            mailbox_item_id=mailbox_item_id,
            held_until=held_until,
        )
        with self._session() as session:
            session.add(notification)
            # Delivered notifications are operational history, not permanent
            # chat data. Remove old rows during normal writes to bound storage.
            cutoff = datetime.now() - timedelta(days=30)
            session.exec(
                delete(BackgroundNotificationModel).where(
                    col(BackgroundNotificationModel.delivered_at).is_not(None),
                    BackgroundNotificationModel.delivered_at < cutoff,
                )
            )
            overflow_ids = list(
                session.exec(
                    select(BackgroundNotificationModel.id)
                    .where(col(BackgroundNotificationModel.delivered_at).is_(None))
                    .order_by(
                        BackgroundNotificationModel.created_at.desc(),
                        BackgroundNotificationModel.id.desc(),
                    )
                    .offset(MAX_PENDING_NOTIFICATIONS)
                ).all()
            )
            if overflow_ids:
                session.exec(
                    delete(BackgroundNotificationModel).where(
                        col(BackgroundNotificationModel.id).in_(overflow_ids)
                    )
                )
            session.commit()
            session.refresh(notification)
            return int(notification.id)

    def drain_background_notifications(
        self, limit: int = 50
    ) -> list[BackgroundNotificationModel]:
        """Atomically return and mark the oldest pending notifications delivered."""
        safe_limit = max(1, min(limit, 200))
        with self._session() as session:
            statement = (
                select(BackgroundNotificationModel)
                .where(
                    col(BackgroundNotificationModel.delivered_at).is_(None),
                    col(BackgroundNotificationModel.held_until).is_(None),
                )
                .order_by(
                    BackgroundNotificationModel.created_at.asc(),
                    BackgroundNotificationModel.id.asc(),
                )
                .limit(safe_limit)
            )
            notifications = list(session.exec(statement).all())
            delivered_at = datetime.now()
            for notification in notifications:
                notification.delivered_at = delivered_at
                session.add(notification)
            session.commit()
            for notification in notifications:
                session.refresh(notification)
            return notifications

    def list_held_notifications(
        self, *, due_by: datetime | None = None
    ) -> list[BackgroundNotificationModel]:
        """Undelivered notifications held back, oldest first; only due ones with *due_by*."""
        with self._session() as session:
            statement = select(BackgroundNotificationModel).where(
                col(BackgroundNotificationModel.delivered_at).is_(None),
                col(BackgroundNotificationModel.held_until).is_not(None),
            )
            if due_by is not None:
                statement = statement.where(
                    BackgroundNotificationModel.held_until <= due_by
                )
            return list(
                session.exec(
                    statement.order_by(
                        BackgroundNotificationModel.created_at.asc(),
                        BackgroundNotificationModel.id.asc(),
                    )
                ).all()
            )

    def release_held_notifications(self, ids: list[int], *, silently: bool) -> None:
        """Send held notifications on the next drain, or close them unseen.

        Closing them silently is for notifications whose news went out another
        way, such as one summary standing in for all of them.
        """
        if not ids:
            return
        with self._session() as session:
            rows = session.exec(
                select(BackgroundNotificationModel).where(
                    col(BackgroundNotificationModel.id).in_(ids)
                )
            ).all()
            now = datetime.now()
            for row in rows:
                if silently:
                    row.delivered_at = now
                row.held_until = None
                session.add(row)
            session.commit()
