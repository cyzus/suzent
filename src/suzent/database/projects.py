from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy import func, or_
from sqlalchemy import text
from sqlmodel import col, select

from suzent.core.chat_source import (
    ACP_SESSION_KEY,
    SOURCE_KEY,
    acp_source,
    acp_source_from_messages,
)
from suzent.core.goal_task_events import emit_goal_task_changed

from .models import (
    ChatModel,
    ProjectModel,
    TaskModel,
)


class ProjectOperationsMixin:
    DEFAULT_PROJECT_SLUG = "default"
    DEFAULT_PROJECT_NAME = "Home"
    SOCIAL_PROJECT_SLUG = "social"
    # Every chat started from outside lives here, not only chat apps.
    SOCIAL_PROJECT_NAME = "Inbound"
    LEGACY_SOCIAL_PROJECT_NAME = "Social"
    # The Focal Agent's own home: its heartbeat.md and context.md live here,
    # apart from every user project. Never listed alongside them.
    FOCAL_PROJECT_SLUG = "suzent-focal"
    FOCAL_PROJECT_NAME = "Regent"
    SYSTEM_PROJECT_SLUGS = {"default", "social", FOCAL_PROJECT_SLUG}
    HIDDEN_PROJECT_SLUGS = {FOCAL_PROJECT_SLUG}

    # Platforms that route a chat into the ``social`` project by default.
    # Internal platforms like ``subagent`` (lives with parent) and ``cron``
    # (scheduled task runner) are deliberately excluded — subagents inherit
    # their parent's project explicitly and cron chats stay in default.
    SOCIAL_PLATFORMS = {"telegram", "slack", "discord", "wechat", "whatsapp"}

    def get_project_unread_counts(self) -> dict[str, dict[str, int]]:
        counts: dict[str, dict[str, int]] = {}
        unread = func.json_extract(ChatModel.config, "$.unread_count")
        platform = func.json_extract(ChatModel.config, "$.platform")
        with self._session() as session:
            rows = session.exec(
                select(ChatModel.id, ChatModel.project_id, unread).where(
                    ChatModel.archived.is_(False),
                    ChatModel.project_id.is_not(None),
                    unread > 0,
                    func.coalesce(platform, "") != "focal",
                )
            )
            for chat_id, project_id, count in rows:
                if project_id and isinstance(count, int):
                    counts.setdefault(project_id, {})[chat_id] = count
        return counts

    def get_project_last_activity(self) -> dict[str, datetime]:
        """Return each project's most recent chat ``updated_at``."""
        with self._session() as session:
            rows = session.exec(
                select(ChatModel.project_id, func.max(ChatModel.updated_at))
                .where(ChatModel.project_id.is_not(None))
                .group_by(ChatModel.project_id)
            ).all()
        return {project_id: updated_at for project_id, updated_at in rows if updated_at}

    @classmethod
    def _is_social_platform(cls, config: Optional[Dict[str, Any]]) -> bool:
        if not config:
            return False
        platform = config.get("platform")
        if not platform:
            return False
        return platform.lower() in cls.SOCIAL_PLATFORMS

    def _label_acp_chats(self) -> None:
        """Give ACP chats made before sources existed their source and title.

        Such chats were titled "⇄ ACP <folder>"; the source is rebuilt from
        their first relayed prompt, or is a nameless client when no prompt
        recorded its origin. Runs once the chat logs are open, since
        titles and config are written through them.
        """
        with self._session() as session:
            ids = session.exec(
                select(ChatModel.id).where(
                    text(
                        f"json_extract(config, '$.{ACP_SESSION_KEY}') IS NOT NULL "
                        f"AND json_extract(config, '$.{SOURCE_KEY}') IS NULL"
                    )
                )
            ).all()
        for chat_id in ids:
            chat = self.get_chat(chat_id, include_agent_state=False)
            if chat is None:
                continue
            config = dict(chat.config or {})
            cwd = str((config.get(ACP_SESSION_KEY) or {}).get("cwd") or "")
            # Prompts from before origins were recorded name no client.
            source, title = acp_source_from_messages(
                list(chat.messages or []), cwd
            ) or acp_source("ACP", {}, cwd)
            self.update_chat(
                chat_id,
                title=title if chat.title.startswith("⇄ ACP") else None,
                config={**config, SOURCE_KEY: source.model_dump()},
                updated_at=chat.updated_at,
            )

    def _untag_peer_chats(self) -> None:
        """Drop the "⇄ " older peer chats carried in front of the peer's name.

        Their group in the sidebar already says they came from another Suzent
        or an A2A caller.
        """
        with self._session() as session:
            rows = session.exec(
                select(ChatModel.id, ChatModel.title, ChatModel.updated_at).where(
                    text(
                        "lower(json_extract(config, '$.platform')) IN ('suzent', 'a2a')"
                    ),
                    col(ChatModel.title).startswith("⇄ "),
                )
            ).all()
        for chat_id, title, updated_at in rows:
            if name := title.removeprefix("⇄ ").strip():
                self.update_chat(chat_id, title=name, updated_at=updated_at)

    def _ensure_default_project(self) -> None:
        """Create system projects (default + social) and backfill chats.

        - ``default``: catches chats with no platform set.
        - ``social``: catches chats with ``config.platform`` set (Telegram, etc.).

        Both system projects are created on first launch and any unassigned
        chats are routed to the appropriate one. Existing chats already in
        ``default`` that have a ``config.platform`` set are also moved to
        ``social`` (one-time migration).
        """
        from suzent.logger import logger

        with self._session() as session:
            # System projects
            default = session.exec(
                select(ProjectModel).where(
                    ProjectModel.slug == self.DEFAULT_PROJECT_SLUG
                )
            ).first()
            if not default:
                default = ProjectModel(
                    name=self.DEFAULT_PROJECT_NAME,
                    slug=self.DEFAULT_PROJECT_SLUG,
                )
                session.add(default)
                session.flush()
                logger.info(
                    "Created default project (slug='{}')", self.DEFAULT_PROJECT_SLUG
                )

            social = session.exec(
                select(ProjectModel).where(
                    ProjectModel.slug == self.SOCIAL_PROJECT_SLUG
                )
            ).first()
            if social and social.name == self.LEGACY_SOCIAL_PROJECT_NAME:
                social.name = self.SOCIAL_PROJECT_NAME
            if not social:
                social = ProjectModel(
                    name=self.SOCIAL_PROJECT_NAME,
                    slug=self.SOCIAL_PROJECT_SLUG,
                )
                session.add(social)
                session.flush()
                logger.info(
                    "Created social project (slug='{}')", self.SOCIAL_PROJECT_SLUG
                )

            # Backfill unassigned chats: route by config.platform presence
            unassigned = session.exec(
                select(ChatModel).where(ChatModel.project_id == None)  # noqa: E711
            ).all()
            backfilled_default = 0
            backfilled_social = 0
            for chat in unassigned:
                if self._is_social_platform(chat.config):
                    chat.project_id = social.id
                    backfilled_social += 1
                else:
                    chat.project_id = default.id
                    backfilled_default += 1
            if backfilled_default:
                logger.info(
                    "Backfilled {} chat(s) to default project", backfilled_default
                )
            if backfilled_social:
                logger.info(
                    "Backfilled {} chat(s) to social project", backfilled_social
                )

            # One-time migration: chats already in default that have a social
            # platform tag were placed there before the social project existed.
            # Subagent/cron chats are excluded — they stay where they were.
            misplaced = session.exec(
                select(ChatModel).where(ChatModel.project_id == default.id)
            ).all()
            moved_to_social = 0
            for chat in misplaced:
                if self._is_social_platform(chat.config):
                    chat.project_id = social.id
                    moved_to_social += 1
                elif isinstance((chat.config or {}).get(ACP_SESSION_KEY), dict):
                    # Started by an ACP client: from outside, like a chat app.
                    chat.project_id = social.id
                    moved_to_social += 1

            # One-time rescue: subagent/cron chats that landed in social in a
            # prior migration step need to move out. Subagents follow their
            # parent's project (falling back to default if parent is unknown);
            # cron chats go to default.
            misclassified = session.exec(
                select(ChatModel).where(ChatModel.project_id == social.id)
            ).all()
            rescued_subagent = 0
            rescued_cron = 0
            for chat in misclassified:
                if not chat.config:
                    continue
                platform = (chat.config.get("platform") or "").lower()
                if platform == "subagent":
                    parent_id = chat.config.get("parent_chat_id")
                    target_project_id = default.id
                    if parent_id:
                        parent = session.get(ChatModel, parent_id)
                        if parent and parent.project_id:
                            target_project_id = parent.project_id
                    chat.project_id = target_project_id
                    rescued_subagent += 1
                elif platform == "cron":
                    chat.project_id = default.id
                    rescued_cron += 1
            if rescued_subagent:
                logger.info(
                    "Moved {} subagent chat(s) out of social into parent project",
                    rescued_subagent,
                )
            if rescued_cron:
                logger.info(
                    "Moved {} cron chat(s) out of social into default", rescued_cron
                )
            if moved_to_social:
                logger.info(
                    "Migrated {} platform-tagged chat(s) from default to social",
                    moved_to_social,
                )

            session.commit()

    def create_project(self, name: str, slug: str) -> str:
        """Create a new project and return its id."""
        project = ProjectModel(name=name, slug=slug)
        with self._session() as session:
            session.add(project)
            session.commit()
            session.refresh(project)
            return project.id

    def get_project(self, project_id: str) -> Optional[ProjectModel]:
        """Return a project by id, or None if not found."""
        with self._session() as session:
            return session.get(ProjectModel, project_id)

    def get_project_by_slug(self, slug: str) -> Optional[ProjectModel]:
        """Return a project by slug, or None if not found."""
        with self._session() as session:
            return session.exec(
                select(ProjectModel).where(ProjectModel.slug == slug)
            ).first()

    def list_projects(
        self, include_archived: bool = False, include_hidden: bool = False
    ) -> List[ProjectModel]:
        """Return all projects ordered by creation time, without system-hidden ones."""
        with self._session() as session:
            stmt = select(ProjectModel)
            if not include_hidden:
                stmt = stmt.where(ProjectModel.slug.not_in(self.HIDDEN_PROJECT_SLUGS))
            if not include_archived:
                stmt = stmt.where(ProjectModel.archived == False)  # noqa: E712
            stmt = stmt.order_by(ProjectModel.created_at)
            return list(session.exec(stmt).all())

    @staticmethod
    def _is_subagent_child(chat: ChatModel, parent_chat_ids: set[str]) -> bool:
        """Return whether a chat is a direct subagent child of one of the parents."""
        config = chat.config or {}
        return (
            config.get("platform") == "subagent"
            and config.get("parent_chat_id") in parent_chat_ids
        )

    def get_subagent_chat_ids_for_parent_chat(self, chat_id: str) -> List[str]:
        """Return recursive subagent chat ids descended from the given chat.

        Follows only ``platform == 'subagent'`` + ``parent_chat_id`` edges so
        cascading deletes never remove independent forked conversations.
        """
        from sqlalchemy import func

        with self._session() as session:
            visited: set[str] = {chat_id}
            frontier: list[str] = [chat_id]
            descendants: list[str] = []
            platform_expr = func.lower(
                func.json_extract(ChatModel.config, "$.platform")
            )
            parent_expr = func.json_extract(ChatModel.config, "$.parent_chat_id")
            while frontier:
                rows = session.exec(
                    select(ChatModel.id).where(
                        platform_expr == "subagent",
                        parent_expr.in_(frontier),
                    )
                ).all()
                next_frontier = [row for row in rows if row not in visited]
                visited.update(next_frontier)
                descendants.extend(next_frontier)
                frontier = next_frontier
            return descendants

    def list_subagent_task_records(
        self,
        parent_chat_id: Optional[str] = None,
        task_id: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> List[dict]:
        """Return persisted subagent task records reconstructed from chat rows.

        Subagent runtime tasks are in memory, but their isolated chat rows are
        persisted. This lets the UI show historical subagents after restart and
        when the currently selected chat is the subagent chat itself.
        """
        statement = select(ChatModel).where(
            text("json_extract(config, '$.platform') = 'subagent'")
        )
        if parent_chat_id:
            statement = statement.where(
                or_(
                    ChatModel.id == parent_chat_id,
                    text(
                        "json_extract(config, '$.parent_chat_id') = :parent_chat_id"
                    ).bindparams(parent_chat_id=parent_chat_id),
                )
            )
        if task_id:
            statement = statement.where(
                or_(
                    ChatModel.id == f"subagent-{task_id}",
                    text(
                        "json_extract(config, '$.subagent_task_id') = :task_id"
                    ).bindparams(task_id=task_id),
                )
            )
        statement = statement.order_by(ChatModel.updated_at.desc())
        if limit is not None:
            statement = statement.limit(limit)

        with self._session() as session:
            chats = session.exec(statement).all()

        records = []
        for chat in chats:
            config = chat.config or {}
            task_id = config.get("subagent_task_id")
            if not task_id and chat.id.startswith("subagent-"):
                task_id = chat.id[len("subagent-") :]

            parent_id = config.get("parent_chat_id")

            if parent_chat_id and parent_chat_id not in {parent_id, chat.id}:
                continue

            description = chat.title
            prefix = "Sub-agent:"
            if description.startswith(prefix):
                description = description[len(prefix) :].strip()

            status = config.get("subagent_status", "completed")
            error = config.get("subagent_error")
            if status in {"queued", "running"}:
                # Runtime tasks are merged over these persisted records by the
                # caller. A persisted-only active state is an orphan from a
                # previous process and must not appear to still be executing.
                status = "cancelled"
                error = error or "Stopped when the server restarted"

            records.append(
                {
                    "task_id": task_id,
                    "parent_chat_id": parent_id or "",
                    "chat_id": chat.id,
                    "description": description,
                    "tools_allowed": config.get("tools") or [],
                    "status": status,
                    "result_summary": config.get("subagent_result_summary"),
                    "error": error,
                    "model_override": config.get("subagent_model")
                    or config.get("model"),
                    "started_at": config.get("subagent_started_at")
                    or (chat.created_at.isoformat() if chat.created_at else None),
                    "finished_at": config.get("subagent_finished_at")
                    or (
                        chat.last_result_at.isoformat()
                        if chat.last_result_at
                        else chat.updated_at.isoformat()
                        if chat.updated_at
                        else None
                    ),
                    "inherit_context": config.get("inherit_context", False),
                    "isolation": config.get("isolation", "none"),
                    "worktree_path": config.get("worktree_path"),
                    "worktree_branch": config.get("worktree_branch"),
                }
            )

        return sorted(
            records,
            key=lambda record: (
                record.get("finished_at") or record.get("started_at") or ""
            ),
            reverse=True,
        )

    def link_chat_to_project(self, chat_id: str, project_id: str) -> bool:
        """Move a chat, its direct subagent chats, and their bound tasks to a different project."""
        with self._session() as session:
            chat = session.get(ChatModel, chat_id)
            if not chat:
                return False
            chats = session.exec(select(ChatModel)).all()
            moved_chats = [
                candidate
                for candidate in chats
                if candidate.id == chat_id
                or self._is_subagent_child(candidate, {chat_id})
            ]
            moved_ids = [c.id for c in moved_chats]
            for moved_chat in moved_chats:
                moved_chat.project_id = project_id
                session.add(moved_chat)
            moved_tasks = list(
                session.exec(
                    select(TaskModel).where(col(TaskModel.chat_id).in_(moved_ids))
                ).all()
            )
            reassigned_tasks: list[
                tuple[Optional[str], Optional[str], Optional[int]]
            ] = []
            for task in moved_tasks:
                if task.project_id != project_id:
                    old_project_id = task.project_id
                    task.project_id = project_id
                    session.add(task)
                    reassigned_tasks.append((old_project_id, task.chat_id, task.id))
            self.commit_chat_changes(session, moved_ids)
        for old_project_id, task_chat_id, task_id in reassigned_tasks:
            if old_project_id:
                emit_goal_task_changed(
                    entity="task",
                    action="updated",
                    project_id=old_project_id,
                    chat_id=task_chat_id,
                    task_id=task_id,
                )
            emit_goal_task_changed(
                entity="task",
                action="updated",
                project_id=project_id,
                chat_id=task_chat_id,
                task_id=task_id,
            )
        return True

    def move_all_chats(self, from_project_id: str, to_project_id: str) -> int:
        """Reassign every chat from one project plus their subagents."""
        with self._session() as session:
            project_chats = session.exec(
                select(ChatModel).where(ChatModel.project_id == from_project_id)
            ).all()
            project_chat_ids = {chat.id for chat in project_chats}
            all_chats = session.exec(select(ChatModel)).all()
            moved_chats = [
                chat
                for chat in all_chats
                if chat.id in project_chat_ids
                or self._is_subagent_child(chat, project_chat_ids)
            ]
            for chat in moved_chats:
                chat.project_id = to_project_id
                session.add(chat)
            self.commit_chat_changes(session, [chat.id for chat in moved_chats])
            return len(moved_chats)

    def get_chat_ids_in_project(self, project_id: str) -> List[str]:
        """Return chat ids assigned to a project plus direct subagents of those chats."""
        with self._session() as session:
            project_chats = session.exec(
                select(ChatModel).where(ChatModel.project_id == project_id)
            ).all()
            project_chat_ids = {chat.id for chat in project_chats}
            all_chats = session.exec(select(ChatModel)).all()
            return [
                chat.id
                for chat in all_chats
                if chat.id in project_chat_ids
                or self._is_subagent_child(chat, project_chat_ids)
            ]

    def update_project(
        self,
        project_id: str,
        name: Optional[str] = None,
        archived: Optional[bool] = None,
        working_directory: Optional[str] = None,
        extra_folders: Optional[List[str]] = None,
    ) -> Optional[ProjectModel]:
        """Update a project's name, archived flag, working directory or folders.

        ``working_directory=""`` clears the project's working directory and
        ``extra_folders=[]`` clears its extra folders; ``None`` leaves either
        unchanged.
        """
        with self._session() as session:
            project = session.get(ProjectModel, project_id)
            if not project:
                return None
            if name is not None:
                project.name = name
            if archived is not None:
                project.archived = archived
            if working_directory is not None:
                project.working_directory = working_directory or None
            if extra_folders is not None:
                project.extra_folders = list(extra_folders)
            session.add(project)
            session.commit()
            session.refresh(project)
            return project

    def delete_project(self, project_id: str) -> tuple[bool, str]:
        """Delete a project. Refuses to delete system projects or non-empty projects.

        Returns ``(success, error_message)``. On success error_message is empty.
        """
        with self._session() as session:
            project = session.get(ProjectModel, project_id)
            if not project:
                return False, "Project not found"
            if project.slug in self.SYSTEM_PROJECT_SLUGS:
                return False, f"Cannot delete system project '{project.slug}'"
            chat_count = session.exec(
                select(func.count())
                .select_from(ChatModel)
                .where(ChatModel.project_id == project_id)
            ).one()
            if chat_count > 0:
                return (
                    False,
                    f"Project has {chat_count} chat(s); move them out first",
                )
            session.delete(project)
            session.commit()
            from suzent.core.artifact_index import invalidate_artifact_index

            invalidate_artifact_index()
            return True, ""

    def get_chat_project_id(self, chat_id: str) -> Optional[str]:
        """Return the project_id for a chat, or None if not found."""
        with self._session() as session:
            row = session.exec(
                select(ChatModel.project_id).where(ChatModel.id == chat_id)
            ).first()
            return row if isinstance(row, str) else (row[0] if row else None)

    def get_chat_project_slug(self, chat_id: str) -> str:
        """Return the project slug for a chat, falling back to the default project slug.

        Used by path resolution to map a chat to its on-disk project directory.
        """
        with self._session() as session:
            row = session.exec(
                select(ProjectModel.slug)
                .join(ChatModel, ChatModel.project_id == ProjectModel.id)
                .where(ChatModel.id == chat_id)
            ).first()
        slug = row if isinstance(row, str) else (row[0] if row else None)
        return slug or self.DEFAULT_PROJECT_SLUG

    def resolve_chat_working_directory(self, chat: Any) -> Optional[str]:
        """The working directory a chat runs in, if one is configured.

        The chat's own working directory wins, then the legacy ``cwd`` in its
        config, then the default set in its project's settings. Accepts a
        ``ChatModel`` or the dict form some callers hold.
        """
        if chat is None:
            return None
        if isinstance(chat, dict):
            own = chat.get("working_directory")
            config = chat.get("config") or {}
            project_id = chat.get("project_id")
            if own or config.get("cwd"):
                return own or config.get("cwd")
            if "project_working_directory" in chat:
                return chat.get("project_working_directory")
        else:
            own = getattr(chat, "working_directory", None)
            config = getattr(chat, "config", None) or {}
            project_id = getattr(chat, "project_id", None)
            if own or config.get("cwd"):
                return own or config.get("cwd")
        if not project_id:
            return None
        project = self.get_project(project_id)
        return project.working_directory if project else None

    def with_project_folders(
        self, chat: Any, volumes: Optional[List[str]]
    ) -> List[str]:
        """``volumes`` plus mounts for the extra folders of the chat's project.

        A folder the chat already mounts keeps the chat's mount.
        """
        from suzent.tools.filesystem.path_resolver import PathResolver

        merged = list(volumes or [])
        project_id = (
            chat.get("project_id")
            if isinstance(chat, dict)
            else getattr(chat, "project_id", None)
        )
        if not isinstance(project_id, str):
            return merged
        if isinstance(chat, dict) and "project_extra_folders" in chat:
            extra_folders = chat.get("project_extra_folders") or []
        else:
            project = self.get_project(project_id)
            extra_folders = project.extra_folders if project else []
        if not extra_folders:
            return merged

        def normalize(path: str) -> str:
            return str(path).replace("\\", "/").rstrip("/")

        mounted_hosts: set[str] = set()
        mount_points: set[str] = set()
        for volume in merged:
            parsed = PathResolver.parse_volume_string(str(volume))
            if parsed:
                mounted_hosts.add(normalize(parsed[0]))
                mount_points.add(parsed[1])
        for folder in extra_folders:
            if normalize(folder) in mounted_hosts:
                continue
            name = normalize(folder).split("/")[-1] or "data"
            mount_point, counter = f"/mnt/{name}", 1
            while mount_point in mount_points:
                mount_point, counter = f"/mnt/{name}-{counter}", counter + 1
            merged.append(f"{folder}:{mount_point}")
            mounted_hosts.add(normalize(folder))
            mount_points.add(mount_point)
        return merged

    def get_project_recent_folders(self, project_id: str, limit: int = 8) -> List[str]:
        """Host folders the project's chats worked in or mounted, newest first.

        Collects each chat's working directory and its mounted folders, skips
        folders that no longer exist, and returns at most ``limit`` paths.
        """
        from suzent.tools.filesystem.path_resolver import PathResolver

        with self._session() as session:
            rows = session.exec(
                select(ChatModel.working_directory, ChatModel.config)
                .where(ChatModel.project_id == project_id)
                .order_by(ChatModel.updated_at.desc())
            ).all()

        folders: List[str] = []
        for working_directory, config in rows:
            config = config or {}
            candidates = [working_directory, config.get("cwd")]
            for volume in config.get("sandbox_volumes") or []:
                parsed = PathResolver.parse_volume_string(str(volume))
                if parsed:
                    candidates.append(parsed[0])
            for candidate in candidates:
                if not candidate or candidate in folders:
                    continue
                if Path(candidate).expanduser().is_dir():
                    folders.append(candidate)
                    if len(folders) >= limit:
                        return folders
        return folders

    def get_project_dir(self, chat_id: str) -> Path:
        """Host path for the project a chat belongs to.

        This directory is the agent's cwd and contains all project-scoped state:
        heartbeat.md, context.md, plan.md, uploads/, images/, plus any files
        the agent creates. Shared across all chats in the project.
        """
        from suzent.config import CONFIG

        slug = self.get_chat_project_slug(chat_id)
        return Path(CONFIG.sandbox_data_path) / "projects" / slug

    def find_heartbeat_enabled_chat_in_project(
        self,
        project_id: str,
        exclude_chat_id: Optional[str] = None,
        exclude_chat_ids: Optional[set[str]] = None,
    ) -> Optional["ChatModel"]:
        """Return the chat in this project that already has heartbeat enabled.

        Used to enforce one-heartbeat-per-project. Returns None if no other chat
        in the project has heartbeat enabled.
        """
        excluded = set(exclude_chat_ids or set())
        if exclude_chat_id is not None:
            excluded.add(exclude_chat_id)

        with self._session() as session:
            stmt = (
                select(ChatModel)
                .where(ChatModel.project_id == project_id)
                .where(ChatModel.archived == False)  # noqa: E712
                .where(text("json_extract(config, '$.heartbeat_enabled') = 1"))
            )
            if excluded:
                stmt = stmt.where(ChatModel.id.not_in(excluded))
            return session.exec(stmt).first()

    # -------------------------------------------------------------------------
    # Chat Operations
    # -------------------------------------------------------------------------
