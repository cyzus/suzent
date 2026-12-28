import base64
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, List, Optional

from sqlalchemy import inspect, text
from sqlmodel import select

from .models import (
    ChatModel,
)


class DatabaseMigrationMixin:
    def _run_migrations(self):
        """Run database migrations for new columns."""
        inspector = inspect(self.engine)

        if "chats" in inspector.get_table_names():
            columns = {col["name"] for col in inspector.get_columns("chats")}
            if "pinned" not in columns:
                with self.engine.begin() as conn:
                    conn.execute(
                        text(
                            "ALTER TABLE chats ADD COLUMN pinned BOOLEAN NOT NULL DEFAULT 0"
                        )
                    )
                    conn.execute(
                        text(
                            "UPDATE projects SET name = 'Home' "
                            "WHERE slug = 'default' AND name = 'Default'"
                        )
                    )
            if "archived" not in columns:
                with self.engine.begin() as conn:
                    conn.execute(
                        text(
                            "ALTER TABLE chats ADD COLUMN archived BOOLEAN NOT NULL DEFAULT 0"
                        )
                    )

        # Migration: Add 'headers' column to 'mcp_servers' table
        if "mcp_servers" in inspector.get_table_names():
            columns = [col["name"] for col in inspector.get_columns("mcp_servers")]
            if "headers" not in columns:
                with self.engine.connect() as conn:
                    conn.execute(
                        text("ALTER TABLE mcp_servers ADD COLUMN headers TEXT")
                    )
                    conn.commit()

        # Migration: Add retry_count and drop legacy is_heartbeat from cron_jobs
        if "cron_jobs" in inspector.get_table_names():
            columns = [col["name"] for col in inspector.get_columns("cron_jobs")]
            with self.engine.connect() as conn:
                if "retry_count" not in columns:
                    conn.execute(
                        text(
                            "ALTER TABLE cron_jobs ADD COLUMN retry_count INTEGER DEFAULT 0"
                        )
                    )
                if "is_heartbeat" in columns:
                    conn.execute(text("ALTER TABLE cron_jobs DROP COLUMN is_heartbeat"))

                # Migration: cron_jobs becomes the unified scheduled-task table.
                # A task can now bind to an existing chat, run on a fixed
                # interval or once, and carry timezone/jitter/catch-up policy.
                # Defaults reproduce the previous cron-only behaviour exactly.
                for column, ddl in (
                    ("schedule_kind", "TEXT DEFAULT 'cron'"),
                    ("interval_minutes", "INTEGER"),
                    ("run_at", "DATETIME"),
                    ("timezone", "TEXT"),
                    ("jitter_seconds", "INTEGER DEFAULT 0"),
                    ("catch_up", "TEXT DEFAULT 'skip'"),
                    ("chat_id", "TEXT"),
                    ("context_mode", "TEXT DEFAULT 'isolated'"),
                    ("suppress_ok", "BOOLEAN DEFAULT 0"),
                    ("source", "TEXT DEFAULT 'user'"),
                    ("webhook_token_hash", "TEXT"),
                ):
                    if column not in columns:
                        conn.execute(
                            text(f"ALTER TABLE cron_jobs ADD COLUMN {column} {ddl}")
                        )
                if "chat_id" not in columns:
                    conn.execute(
                        text(
                            "CREATE INDEX IF NOT EXISTS ix_cron_jobs_chat_id "
                            "ON cron_jobs(chat_id)"
                        )
                    )
                if "webhook_token_hash" not in columns:
                    conn.execute(
                        text(
                            "CREATE INDEX IF NOT EXISTS ix_cron_jobs_webhook_token_hash "
                            "ON cron_jobs(webhook_token_hash)"
                        )
                    )
                conn.commit()

        # Migration: Mailbox rules gain delivery modes, project targets and a
        # prompt; items remember the rule that queued them for a digest.
        for table, additions in (
            (
                "mailbox_rules",
                (
                    ("delivery", "TEXT DEFAULT 'now'"),
                    ("digest_minutes", "INTEGER DEFAULT 60"),
                    ("target_project_id", "TEXT"),
                    ("prompt", "TEXT"),
                ),
            ),
            ("mailbox_items", (("rule_id", "INTEGER"), ("read_at", "DATETIME"))),
            (
                "background_notifications",
                (("chat_id", "TEXT"), ("mailbox_item_id", "INTEGER")),
            ),
            (
                "chat_status",
                (
                    ("user_words", "TEXT"),
                    ("user_words_at", "DATETIME"),
                    ("regent_told", "TEXT"),
                ),
            ),
        ):
            if table not in inspector.get_table_names():
                continue
            columns = [col["name"] for col in inspector.get_columns(table)]
            with self.engine.connect() as conn:
                for column, ddl in additions:
                    if column not in columns:
                        conn.execute(
                            text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
                        )
                if table == "mailbox_rules" and "destination" not in columns:
                    # Rules said where (a session or project) and how (wake,
                    # digest, notify) separately; "notify" was really a
                    # destination, and sessions are no longer a rule's target.
                    conn.execute(
                        text("ALTER TABLE mailbox_rules ADD COLUMN destination TEXT")
                    )
                    conn.execute(
                        text(
                            "UPDATE mailbox_rules SET destination = CASE "
                            "WHEN action = 'none' THEN 'none' "
                            "WHEN delivery = 'notify' THEN 'user' "
                            "WHEN target_project_id IS NOT NULL THEN 'project' "
                            "WHEN target_chat_id IS NULL "
                            "OR target_chat_id = 'focal-suzent' THEN 'regent' "
                            "ELSE 'session' END"
                        )
                    )
                    conn.execute(
                        text(
                            "UPDATE mailbox_rules SET delivery = 'now' "
                            "WHERE delivery IN ('wake', 'notify')"
                        )
                    )
                if table == "mailbox_items":
                    conn.execute(
                        text(
                            "CREATE INDEX IF NOT EXISTS ix_mailbox_items_route_status_id "
                            "ON mailbox_items(route_status, id DESC)"
                        )
                    )
                    conn.execute(
                        text(
                            "CREATE INDEX IF NOT EXISTS ix_mailbox_items_route_status_read_at "
                            "ON mailbox_items(route_status, read_at)"
                        )
                    )
                    conn.execute(
                        text(
                            "CREATE INDEX IF NOT EXISTS ix_mailbox_items_source_kind_id "
                            "ON mailbox_items(source_kind, id DESC)"
                        )
                    )
                conn.commit()

        # Migration: goals gain a generation counter so a replacement can be
        # told apart from the goal it replaced (same row id, possibly same text).
        if "goals" in inspector.get_table_names():
            columns = [col["name"] for col in inspector.get_columns("goals")]
            if "generation" not in columns:
                with self.engine.connect() as conn:
                    conn.execute(
                        text(
                            "ALTER TABLE goals ADD COLUMN generation INTEGER DEFAULT 0"
                        )
                    )
                    conn.commit()

        # Migration: Add session lifecycle columns to 'chats' table
        if "chats" in inspector.get_table_names():
            columns = [col["name"] for col in inspector.get_columns("chats")]
            with self.engine.connect() as conn:
                if "last_active_at" not in columns:
                    conn.execute(
                        text("ALTER TABLE chats ADD COLUMN last_active_at DATETIME")
                    )
                if "turn_count" not in columns:
                    conn.execute(
                        text(
                            "ALTER TABLE chats ADD COLUMN turn_count INTEGER DEFAULT 0"
                        )
                    )
                if "last_result_at" not in columns:
                    conn.execute(
                        text("ALTER TABLE chats ADD COLUMN last_result_at DATETIME")
                    )
                if "working_directory" not in columns:
                    conn.execute(
                        text("ALTER TABLE chats ADD COLUMN working_directory TEXT")
                    )
                if "state_revision" not in columns:
                    conn.execute(
                        text(
                            "ALTER TABLE chats ADD COLUMN state_revision INTEGER DEFAULT 0"
                        )
                    )
                if "finalized_revision" not in columns:
                    conn.execute(
                        text(
                            "ALTER TABLE chats ADD COLUMN finalized_revision INTEGER DEFAULT 0"
                        )
                    )
                if "state_stage" not in columns:
                    conn.execute(text("ALTER TABLE chats ADD COLUMN state_stage TEXT"))
                if "state_updated_at" not in columns:
                    conn.execute(
                        text("ALTER TABLE chats ADD COLUMN state_updated_at DATETIME")
                    )
                if "voice_log" not in columns:
                    conn.execute(text("ALTER TABLE chats ADD COLUMN voice_log JSON"))
                conn.commit()

        # Migration: Add file_snapshot columns to retry_checkpoints
        if "retry_checkpoints" in inspector.get_table_names():
            columns = [
                col["name"] for col in inspector.get_columns("retry_checkpoints")
            ]
            with self.engine.connect() as conn:
                if "has_file_snapshot" not in columns:
                    conn.execute(
                        text(
                            "ALTER TABLE retry_checkpoints ADD COLUMN has_file_snapshot BOOLEAN DEFAULT 0"
                        )
                    )
                if "file_snapshot" not in columns:
                    conn.execute(
                        text(
                            "ALTER TABLE retry_checkpoints ADD COLUMN file_snapshot TEXT"
                        )
                    )
                conn.commit()

        # Migration: Add cache token columns to cost_ledger and chat_cost_summary
        if "cost_ledger" in inspector.get_table_names():
            columns = [col["name"] for col in inspector.get_columns("cost_ledger")]
            with self.engine.connect() as conn:
                if "cache_write_tokens" not in columns:
                    conn.execute(
                        text(
                            "ALTER TABLE cost_ledger ADD COLUMN cache_write_tokens INTEGER DEFAULT 0"
                        )
                    )
                if "cache_read_tokens" not in columns:
                    conn.execute(
                        text(
                            "ALTER TABLE cost_ledger ADD COLUMN cache_read_tokens INTEGER DEFAULT 0"
                        )
                    )
                conn.commit()

        if "chat_cost_summary" in inspector.get_table_names():
            columns = [
                col["name"] for col in inspector.get_columns("chat_cost_summary")
            ]
            with self.engine.connect() as conn:
                if "total_cache_write_tokens" not in columns:
                    conn.execute(
                        text(
                            "ALTER TABLE chat_cost_summary ADD COLUMN total_cache_write_tokens INTEGER DEFAULT 0"
                        )
                    )
                if "total_cache_read_tokens" not in columns:
                    conn.execute(
                        text(
                            "ALTER TABLE chat_cost_summary ADD COLUMN total_cache_read_tokens INTEGER DEFAULT 0"
                        )
                    )
                conn.commit()

        # Migration: Persist the latest rich context/usage payload per chat for UI display.
        if "chats" in inspector.get_table_names():
            columns = [col["name"] for col in inspector.get_columns("chats")]
            with self.engine.connect() as conn:
                if "context_usage" not in columns:
                    conn.execute(
                        text("ALTER TABLE chats ADD COLUMN context_usage JSON")
                    )
                conn.commit()

        # Migration: Add projects table and chats.project_id FK.
        # projects table is created by SQLModel.metadata.create_all() above,
        # but chats.project_id needs an explicit ALTER on existing databases.
        if "chats" in inspector.get_table_names():
            columns = [col["name"] for col in inspector.get_columns("chats")]
            if "project_id" not in columns:
                with self.engine.connect() as conn:
                    conn.execute(
                        text(
                            "ALTER TABLE chats ADD COLUMN project_id TEXT REFERENCES projects(id)"
                        )
                    )
                    conn.execute(
                        text(
                            "CREATE INDEX IF NOT EXISTS ix_chats_project_id ON chats(project_id)"
                        )
                    )
                    conn.commit()

        # Migration: Add per-project default working directory.
        if "projects" in inspector.get_table_names():
            columns = [col["name"] for col in inspector.get_columns("projects")]
            with self.engine.connect() as conn:
                if "working_directory" not in columns:
                    conn.execute(
                        text("ALTER TABLE projects ADD COLUMN working_directory TEXT")
                    )
                if "extra_folders" not in columns:
                    conn.execute(
                        text("ALTER TABLE projects ADD COLUMN extra_folders JSON")
                    )
                conn.commit()

        # Migration: PlanningTool v2 — drop legacy plans/tasks tables and recreate
        # with new schema (tasks gets project_id FK; goals table is new).
        # create_all() already ran before _run_migrations(), so we call it again
        # after dropping to let SQLModel create the new table definitions.
        table_names = set(inspector.get_table_names())
        needs_recreate = False
        with self.engine.connect() as conn:
            if "plans" in table_names:
                conn.execute(text("DROP TABLE plans"))
                conn.commit()
                needs_recreate = True
            if "tasks" in table_names:
                task_cols = [col["name"] for col in inspector.get_columns("tasks")]
                if "project_id" not in task_cols:
                    conn.execute(text("DROP TABLE tasks"))
                    conn.commit()
                    needs_recreate = True
        if needs_recreate:
            from sqlmodel import SQLModel

            SQLModel.metadata.create_all(self.engine)

        # Migration: add chat_id column to goals and tasks (Option C ownership)
        refreshed_tables = set(inspect(self.engine).get_table_names())
        if "goals" in refreshed_tables:
            goal_cols = [
                col["name"] for col in inspect(self.engine).get_columns("goals")
            ]
            if "chat_id" not in goal_cols:
                with self.engine.connect() as conn:
                    conn.execute(text("ALTER TABLE goals ADD COLUMN chat_id TEXT"))
                    conn.execute(
                        text(
                            "CREATE INDEX IF NOT EXISTS ix_goals_chat_id ON goals(chat_id)"
                        )
                    )
                    conn.commit()
        if "tasks" in refreshed_tables:
            task_cols = [
                col["name"] for col in inspect(self.engine).get_columns("tasks")
            ]
            with self.engine.connect() as conn:
                if "chat_id" not in task_cols:
                    conn.execute(text("ALTER TABLE tasks ADD COLUMN chat_id TEXT"))
                    conn.execute(
                        text(
                            "CREATE INDEX IF NOT EXISTS ix_tasks_chat_id ON tasks(chat_id)"
                        )
                    )
                if "active_form" not in task_cols:
                    conn.execute(text("ALTER TABLE tasks ADD COLUMN active_form TEXT"))
                if "kind" not in task_cols:
                    conn.execute(
                        text(
                            "ALTER TABLE tasks ADD COLUMN kind TEXT NOT NULL "
                            "DEFAULT 'task'"
                        )
                    )
                for column in (
                    "waiting_kind",
                    "waiting_reason",
                    "next_action",
                    "result_summary",
                    "result_path",
                ):
                    if column not in task_cols:
                        conn.execute(
                            text(f"ALTER TABLE tasks ADD COLUMN {column} TEXT")
                        )
                conn.commit()

        # Migration: route durable agent messages through local or peer transports.
        if "agent_inbox_messages" in refreshed_tables:
            inbox_cols = [
                col["name"]
                for col in inspect(self.engine).get_columns("agent_inbox_messages")
            ]
            with self.engine.connect() as conn:
                if "transport" not in inbox_cols:
                    conn.execute(
                        text(
                            "ALTER TABLE agent_inbox_messages "
                            "ADD COLUMN transport TEXT DEFAULT 'local'"
                        )
                    )
                    conn.execute(
                        text(
                            "CREATE INDEX IF NOT EXISTS "
                            "ix_agent_inbox_messages_transport "
                            "ON agent_inbox_messages(transport)"
                        )
                    )
                if "destination_peer_id" not in inbox_cols:
                    conn.execute(
                        text(
                            "ALTER TABLE agent_inbox_messages "
                            "ADD COLUMN destination_peer_id TEXT"
                        )
                    )
                    conn.execute(
                        text(
                            "CREATE INDEX IF NOT EXISTS "
                            "ix_agent_inbox_messages_destination_peer_id "
                            "ON agent_inbox_messages(destination_peer_id)"
                        )
                    )
                conn.commit()

    def _migrate_static_config_from_db(self) -> None:
        inspector = inspect(self.engine)
        tables = set(inspector.get_table_names())
        legacy_tables = {"user_preferences", "memory_config", "api_keys"} & tables
        if not legacy_tables:
            return

        from suzent.core.user_config import UserConfigStore

        store = UserConfigStore()
        migrated = False
        drop_tables: set[str] = set()

        try:
            with self.engine.connect() as conn:
                did_migrate, can_drop = self._migrate_legacy_user_preferences(
                    conn, store, legacy_tables
                )
                migrated |= did_migrate
                if can_drop:
                    drop_tables.add("user_preferences")

                did_migrate, can_drop = self._migrate_legacy_memory_config(
                    conn, store, legacy_tables
                )
                migrated |= did_migrate
                if can_drop:
                    drop_tables.add("memory_config")

                did_migrate, can_drop = self._migrate_legacy_api_keys(
                    conn, store, legacy_tables
                )
                migrated |= did_migrate
                if can_drop:
                    drop_tables.add("api_keys")

                self._drop_legacy_static_tables(conn, drop_tables)
                conn.commit()

            if migrated:
                from suzent.logger import logger

                logger.info("Migrated legacy static config out of SQLite")
        except Exception as exc:
            from suzent.logger import logger

            logger.warning(
                "Failed to migrate legacy static config from SQLite: {}", exc
            )

    def _migrate_legacy_user_preferences(
        self, conn: Any, store: Any, legacy_tables: set[str]
    ) -> tuple[bool, bool]:
        if "user_preferences" not in legacy_tables:
            return False, False

        row = (
            conn.execute(
                text(
                    """
                    SELECT model, agent, tools, memory_enabled,
                           sandbox_enabled, sandbox_volumes
                    FROM user_preferences WHERE id = 1
                    """
                )
            )
            .mappings()
            .first()
        )
        if not row:
            return False, True
        if store._get_section("user_preferences"):
            from suzent.logger import logger

            logger.warning(
                "Keeping legacy user_preferences table because user config already exists"
            )
            return False, False

        store.save_user_preferences(
            {
                "model": row["model"],
                "agent": row["agent"],
                "tools": self._decode_json_value(row["tools"]),
                "memory_enabled": self._bool_or_none(row["memory_enabled"]),
                "sandbox_enabled": self._bool_or_none(row["sandbox_enabled"]),
                "sandbox_volumes": self._decode_json_value(row["sandbox_volumes"]),
            }
        )
        return True, True

    def _migrate_legacy_memory_config(
        self, conn: Any, store: Any, legacy_tables: set[str]
    ) -> tuple[bool, bool]:
        if "memory_config" not in legacy_tables:
            return False, False

        row = (
            conn.execute(
                text(
                    """
                    SELECT embedding_model, extraction_model
                    FROM memory_config WHERE id = 1
                    """
                )
            )
            .mappings()
            .first()
        )
        if not row:
            return False, True
        if store.get_memory_config():
            from suzent.logger import logger

            logger.warning(
                "Keeping legacy memory_config table because user config already exists"
            )
            return False, False

        store.save_memory_config(
            {
                "embedding_model": row["embedding_model"],
                "extraction_model": row["extraction_model"],
            }
        )
        return True, True

    def _migrate_legacy_api_keys(
        self, conn: Any, store: Any, legacy_tables: set[str]
    ) -> tuple[bool, bool]:
        if "api_keys" not in legacy_tables:
            return False, False

        migrated = False
        can_drop = True
        rows = conn.execute(text("SELECT key, value FROM api_keys")).mappings().all()
        for row in rows:
            key = row["key"]
            value = row["value"]
            if not key or not value:
                continue
            if key.startswith("_"):
                if store.get_config_blob(key) is None:
                    store.save_config_blob(key, value)
                    migrated = True
                else:
                    from suzent.logger import logger

                    logger.warning(
                        "Keeping legacy api_keys table because config blob '{}' already exists",
                        key,
                    )
                    can_drop = False
                continue
            secret_migrated, secret_can_drop = self._migrate_secret_to_backend(
                key, value
            )
            migrated |= secret_migrated
            can_drop &= secret_can_drop
        return migrated, can_drop

    @staticmethod
    def _drop_legacy_static_tables(conn: Any, legacy_tables: set[str]) -> None:
        for table in legacy_tables:
            conn.execute(text(f"DROP TABLE IF EXISTS {table}"))

    @staticmethod
    def _decode_json_value(value: Any) -> Any:
        if value is None or not isinstance(value, str):
            return value
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value

    @staticmethod
    def _bool_or_none(value: Any) -> Optional[bool]:
        if value is None:
            return None
        return bool(value)

    @staticmethod
    def _parse_config_datetime(value: Any) -> datetime:
        if isinstance(value, datetime):
            return value
        if isinstance(value, str):
            try:
                return datetime.fromisoformat(value)
            except ValueError:
                pass
        return datetime.now()

    def _migrate_secret_to_backend(self, key: str, value: str) -> tuple[bool, bool]:
        from suzent.core.secrets import get_secret_manager

        secret_manager = get_secret_manager()
        if secret_manager.has_backend_value(key):
            from suzent.logger import logger

            logger.warning(
                "Keeping legacy api_keys table because secret '{}' already exists",
                key,
            )
            return False, False

        secret = self._decrypt_legacy_secret(key, value)
        if secret is None:
            return False, False
        secret_manager.set_backend_only(key, secret)
        return True, True

    def _decrypt_legacy_secret(self, key: str, value: str) -> Optional[str]:
        try:
            from cryptography.fernet import Fernet, InvalidToken
            from suzent.config import DATA_DIR

            raw_keys = []
            if env_key := os.environ.get("SUZENT_SECRET_KEY"):
                raw_keys.append(env_key.encode())
            key_file = DATA_DIR / ".secret_key"
            if key_file.exists():
                raw_keys.append(key_file.read_bytes().strip())

            for raw_key in raw_keys:
                try:
                    return Fernet(raw_key).decrypt(value.encode()).decode()
                except InvalidToken:
                    continue
        except Exception:
            pass

        if self._looks_like_fernet_token(value):
            from suzent.logger import logger

            logger.warning(
                "Keeping legacy api_keys table because secret '{}' could not be decrypted",
                key,
            )
            return None
        return value

    @staticmethod
    def _looks_like_fernet_token(value: str) -> bool:
        try:
            token = base64.urlsafe_b64decode(value.encode())
        except Exception:
            return False
        return bool(token) and token[0] == 0x80

    # -------------------------------------------------------------------------
    # Project Operations
    # -------------------------------------------------------------------------

    def _migrate_legacy_session_dirs(self) -> None:
        """Flatten legacy per-chat directories into the project root.

        Handles three legacy shapes:

        1. ``sandbox_data_path/sessions/{chat_id}/...`` (pre-project layout)
        2. ``sandbox_data_path/projects/{slug}/chats/{chat_id}/...``
           (intermediate layout — earlier migration step)
        3. ``sandbox_data_path/shared/memory/sessions/{chat_id[:32]}/context.md``
           (legacy memory context location)

        After migration the project directory contains a flat layout::

            projects/{slug}/
              heartbeat.md
              context.md
              uploads/<files, prefixed with {chat_id[:8]}_ on collision>
              images/<files, prefixed with {chat_id[:8]}_ on collision>

        Each chat's files are merged into the project. On filename collision
        within ``uploads/`` or ``images/`` the moved file is prefixed with the
        short chat id so nothing is silently dropped. Single-file artifacts
        (heartbeat.md, context.md) follow first-wins: the first chat's file
        becomes the project's; subsequent chats' files are kept on disk under
        a ``.from-chat-{chat_id[:8]}`` suffix so they can be reviewed.

        Runs once per startup. Failures are logged but do not abort startup.
        """
        from suzent.logger import logger

        try:
            from suzent.config import CONFIG
        except Exception:
            return

        import shutil

        sandbox_root = Path(CONFIG.sandbox_data_path)
        projects_root = sandbox_root / "projects"

        # Phase 1: collect (chat_id, source_dir) pairs from legacy layouts.
        sources: List[tuple[str, Path]] = []

        # Legacy shape 1: sessions/{chat_id}/
        sessions_root = sandbox_root / "sessions"
        if sessions_root.exists() and sessions_root.is_dir():
            for d in sessions_root.iterdir():
                if d.is_dir():
                    sources.append((d.name, d))

        # Legacy shape 2: projects/{slug}/chats/{chat_id}/
        if projects_root.exists():
            for project_dir in projects_root.iterdir():
                chats_dir = project_dir / "chats"
                if chats_dir.exists() and chats_dir.is_dir():
                    for d in chats_dir.iterdir():
                        if d.is_dir():
                            sources.append((d.name, d))

        moved_chats = 0
        for chat_id, source_dir in sources:
            try:
                if self._flatten_chat_dir_into_project(chat_id, source_dir):
                    moved_chats += 1
            except Exception as e:
                logger.warning("Failed to flatten chat dir {}: {}", source_dir, e)

        if moved_chats:
            logger.info(
                "Flattened {} legacy chat dir(s) into project roots", moved_chats
            )

        # Legacy shape 3: shared/memory/sessions/{chat_id[:32]}/context.md
        mem_sessions = sandbox_root / "shared" / "memory" / "sessions"
        if mem_sessions.exists() and mem_sessions.is_dir():
            moved_ctx = 0
            for d in mem_sessions.iterdir():
                if not d.is_dir():
                    continue
                ctx = d / "context.md"
                if not ctx.exists():
                    continue
                # d.name is chat_id[:32] — find a chat whose id starts with it
                short_id = d.name
                chat_id = self._find_chat_id_by_prefix(short_id)
                if not chat_id:
                    logger.debug(
                        "No chat matches legacy memory dir {}; leaving in place",
                        short_id,
                    )
                    continue
                slug = self.get_chat_project_slug(chat_id)
                project_dir = projects_root / slug
                project_dir.mkdir(parents=True, exist_ok=True)
                dest = project_dir / "context.md"
                if dest.exists():
                    # First-wins; keep this chat's context under a backup name
                    backup = project_dir / f"context.from-chat-{chat_id[:8]}.md"
                    if not backup.exists():
                        shutil.move(str(ctx), str(backup))
                else:
                    shutil.move(str(ctx), str(dest))
                # Clean up the empty legacy dir
                try:
                    if not any(d.iterdir()):
                        d.rmdir()
                except Exception:
                    pass
                moved_ctx += 1
            if moved_ctx:
                logger.info("Migrated {} legacy memory context file(s)", moved_ctx)
            # Drop the empty sessions root
            try:
                if mem_sessions.exists() and not any(mem_sessions.iterdir()):
                    mem_sessions.rmdir()
            except Exception:
                pass

        # Drop empty top-level legacy dirs
        for empty_root in (sessions_root,):
            try:
                if empty_root.exists() and not any(empty_root.iterdir()):
                    empty_root.rmdir()
            except Exception:
                pass

        # Drop empty projects/{slug}/chats/ directories
        if projects_root.exists():
            for project_dir in projects_root.iterdir():
                chats_dir = project_dir / "chats"
                try:
                    if chats_dir.exists() and not any(chats_dir.iterdir()):
                        chats_dir.rmdir()
                except Exception:
                    pass

    def _flatten_chat_dir_into_project(self, chat_id: str, source_dir: Path) -> bool:
        """Move the contents of a legacy chat directory into its project root.

        Returns True if at least one file was moved. See _migrate_legacy_session_dirs
        for the collision/merge rules.
        """
        import shutil
        from suzent.logger import logger

        if not source_dir.exists():
            return False

        slug = self.get_chat_project_slug(chat_id)
        from suzent.config import CONFIG

        project_dir = Path(CONFIG.sandbox_data_path) / "projects" / slug
        project_dir.mkdir(parents=True, exist_ok=True)

        short = chat_id[:8]
        moved_any = False

        for entry in list(source_dir.iterdir()):
            try:
                if entry.is_dir() and entry.name in ("uploads", "images"):
                    # Merge contents file-by-file, prefixing collisions with chat id
                    dest_dir = project_dir / entry.name
                    dest_dir.mkdir(parents=True, exist_ok=True)
                    for f in list(entry.iterdir()):
                        target = dest_dir / f.name
                        if target.exists():
                            target = dest_dir / f"{short}_{f.name}"
                        if target.exists():
                            # Even the prefixed name exists; skip to avoid clobber
                            logger.debug(
                                "Skipping {} for chat {}: collision even after prefix",
                                f,
                                short,
                            )
                            continue
                        shutil.move(str(f), str(target))
                        moved_any = True
                    # Remove the empty source subdir
                    try:
                        if not any(entry.iterdir()):
                            entry.rmdir()
                    except Exception:
                        pass
                elif entry.is_file() and entry.name in ("heartbeat.md", "context.md"):
                    # Single-file artifacts: first-wins, keep extras as backup
                    dest = project_dir / entry.name
                    if dest.exists():
                        backup = (
                            project_dir
                            / f"{entry.stem}.from-chat-{short}{entry.suffix}"
                        )
                        if not backup.exists():
                            shutil.move(str(entry), str(backup))
                            moved_any = True
                    else:
                        shutil.move(str(entry), str(dest))
                        moved_any = True
                else:
                    # Unknown file/dir — move with prefix on collision
                    target = project_dir / entry.name
                    if target.exists():
                        target = project_dir / f"{short}_{entry.name}"
                    if not target.exists():
                        shutil.move(str(entry), str(target))
                        moved_any = True
            except Exception as e:
                logger.warning("Failed migrating {} from chat {}: {}", entry, short, e)

        # Remove the now-empty source dir
        try:
            if source_dir.exists() and not any(source_dir.iterdir()):
                source_dir.rmdir()
        except Exception:
            pass

        return moved_any

    def _find_chat_id_by_prefix(self, prefix: str) -> Optional[str]:
        """Resolve a chat id from its first 32 chars (used by legacy memory dirs)."""
        with self._session() as session:
            for chat in session.exec(
                select(ChatModel).where(ChatModel.id.startswith(prefix))
            ).all():
                return chat.id
        return None

    _FTS_NO_TOOLS_FLAG = "chat_fts_no_tools_v1"

    @staticmethod
    def _resolve_searchable_messages(
        chat_log: Any, raw_messages: List[dict]
    ) -> List[dict]:
        """Resolve ``$media`` refs only in user/assistant text fields for FTS indexing.

        Preserves the original message list indices so ``message_index`` in FTS
        matches incremental reindexing on subsequent writes, while avoiding
        disk reads for externalized tool-output blobs in ``.media/``.
        """
        resolved: List[dict] = []
        for msg in raw_messages:
            if not isinstance(msg, dict):
                resolved.append({})
                continue
            role = msg.get("role", "")
            if role == "tool":
                resolved.append({})
                continue
            parts = msg.get("parts")
            if isinstance(parts, list) and parts:
                new_parts = []
                for part in parts:
                    if isinstance(part, dict) and part.get("type") == "text":
                        text_val = part.get("text")
                        if isinstance(text_val, dict):
                            text_val = chat_log.resolve_media(text_val)
                        new_parts.append({"type": "text", "text": text_val})
                resolved.append({"role": role, "parts": new_parts} if new_parts else {})
                continue
            if role == "assistant":
                resolved.append({})
                continue
            content = msg.get("content")
            if isinstance(content, dict):
                content = chat_log.resolve_media(content)
            resolved.append({"role": role, "content": content})
        return resolved

    def _init_chat_search(self) -> None:
        """Create the FTS5 chat-message index and backfill any unindexed chats.

        Idempotent and resumable: the table is created with IF NOT EXISTS, and only
        chats with no rows in the index are (re)indexed — so an interrupted first
        backfill is completed on the next startup rather than left permanently
        partial. Failures are logged, never fatal — chat search degrading must not
        block startup.
        """
        from suzent.logger import logger
        from suzent.database.search import FTS_ROWS_TABLE, FTS_TABLE

        try:
            if not self._ensure_fts_table():
                return  # FTS5 unavailable; chat search falls back to LIKE.
        except Exception as exc:
            logger.warning("Failed to create chat FTS index: {}", exc)
            return

        needs_vacuum = False
        try:
            if self._get_schema_meta(self._FTS_NO_TOOLS_FLAG) != "1":
                with self.engine.connect() as conn:
                    has_existing = (
                        conn.exec_driver_sql(
                            f"SELECT 1 FROM {FTS_ROWS_TABLE} LIMIT 1"
                        ).first()
                        is not None
                    )
                    if has_existing:
                        # DROP TABLE drops the B-trees in milliseconds instead of
                        # deleting millions of trigram postings row-by-row.
                        conn.exec_driver_sql(f"DROP TABLE IF EXISTS {FTS_TABLE}")
                        conn.exec_driver_sql(f"DROP TABLE IF EXISTS {FTS_ROWS_TABLE}")
                        conn.commit()
                        needs_vacuum = True
                        logger.info(
                            "Rebuilding chat FTS index without tool inputs/outputs"
                        )
                if needs_vacuum:
                    self._fts_available_cache = None
                    if not self._ensure_fts_table():
                        return
                self._set_schema_meta(self._FTS_NO_TOOLS_FLAG, "1")
        except Exception as exc:
            logger.warning("Failed to reset chat FTS index for slimming: {}", exc)
            return

        try:
            with self.engine.connect() as conn:
                indexed_ids = {
                    cid
                    for (cid,) in conn.exec_driver_sql(
                        f"SELECT DISTINCT chat_id FROM {FTS_ROWS_TABLE}"
                    )
                }
        except Exception as exc:
            logger.warning("Failed to inspect chat FTS index: {}", exc)
            return

        backfilled = 0
        chat_log = getattr(self, "chat_log", None)
        try:
            with self._session() as session:
                chat_ids = list(session.exec(select(ChatModel.id)).all())
            for chat_id in chat_ids:
                if chat_id in indexed_ids:
                    continue  # Already indexed; resume only the rest.
                messages = None
                if chat_log is not None and hasattr(chat_log, "logged_messages"):
                    with chat_log.lock(chat_id):
                        raw_messages, _ = chat_log.logged_messages(chat_id)
                    if raw_messages is not None:
                        messages = self._resolve_searchable_messages(
                            chat_log, raw_messages
                        )
                if messages is None:
                    chat = self.get_chat(
                        chat_id, include_agent_state=False, copy_messages=False
                    )
                    messages = chat.messages if chat else None
                if messages:
                    self.reindex_chat(chat_id, messages)
                    backfilled += 1
        except Exception as exc:
            logger.warning("Chat FTS backfill failed: {}", exc)
            return

        if backfilled:
            logger.info("Backfilled chat FTS index for {} chat(s)", backfilled)

        if needs_vacuum:
            try:
                with self.engine.connect().execution_options(
                    isolation_level="AUTOCOMMIT"
                ) as conn:
                    conn.exec_driver_sql("VACUUM")
                logger.info("Compacted chats.db after FTS index rebuild")
            except Exception as exc:
                logger.warning("VACUUM after FTS rebuild skipped: {}", exc)

    _SUMMARY_REPAIR_FLAG = "chat_summary_repaired_v1"

    def _get_schema_meta(self, key: str) -> Optional[str]:
        """Read a value from the DB-local ``schema_meta`` key/value table.

        This marker store lives in chats.db (not the synced config.yaml), so one-time
        data repairs are tracked per-database — a marker set on one device never
        suppresses the repair on another device's independent chats.db.
        """
        with self.engine.connect() as conn:
            conn.exec_driver_sql(
                "CREATE TABLE IF NOT EXISTS schema_meta (key TEXT PRIMARY KEY, value TEXT)"
            )
            row = conn.exec_driver_sql(
                "SELECT value FROM schema_meta WHERE key = ?", (key,)
            ).fetchone()
            return row[0] if row else None

    def _set_schema_meta(self, key: str, value: str) -> None:
        with self.engine.connect() as conn:
            conn.exec_driver_sql(
                "CREATE TABLE IF NOT EXISTS schema_meta (key TEXT PRIMARY KEY, value TEXT)"
            )
            conn.exec_driver_sql(
                "INSERT INTO schema_meta (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
            conn.commit()

    def _repair_stale_chat_summaries(self) -> None:
        """One-time repair of sidebar summaries that drifted from chat.messages.

        Rollback paths (retry, heartbeat) historically rewrote ``chat.messages``
        without refreshing the cached summary, leaving stale visible-count/preview
        values that ``list_chats`` then trusted forever. Recompute every chat's
        summary once and persist any that differ. Guarded by a DB-local marker so it
        runs a single time per database; failures are logged, never fatal.
        """
        from suzent.logger import logger

        try:
            if self._get_schema_meta(self._SUMMARY_REPAIR_FLAG):
                return
        except Exception as exc:
            logger.warning("Could not check summary-repair marker: {}", exc)
            return

        from suzent.database.chats import (
            SUMMARY_LAST_MESSAGE_KEY,
            SUMMARY_VISIBLE_COUNT_KEY,
            _summarize_messages,
            _with_message_summary,
        )
        from sqlalchemy.orm.attributes import flag_modified

        repaired = 0
        try:
            with self._session() as session:
                chat_ids = [c.id for c in session.exec(select(ChatModel)).all()]
            for chat_id in chat_ids:
                chat = self.get_chat(chat_id)
                if not chat:
                    continue
                messages = chat.messages or []
                count, preview = _summarize_messages(messages)
                config = chat.config or {}
                if (
                    config.get(SUMMARY_VISIBLE_COUNT_KEY) != count
                    or config.get(SUMMARY_LAST_MESSAGE_KEY) != preview
                ):
                    with self._session() as session:
                        row = session.get(ChatModel, chat_id)
                        if row:
                            row.config = _with_message_summary(row.config, messages)
                            flag_modified(row, "config")
                            session.add(row)
                            session.commit()
                            repaired += 1
        except Exception as exc:
            logger.warning("Chat summary repair failed: {}", exc)
            return

        try:
            self._set_schema_meta(self._SUMMARY_REPAIR_FLAG, "1")
        except Exception as exc:
            logger.warning("Could not persist summary-repair marker: {}", exc)

        if repaired:
            logger.info("Repaired stale sidebar summaries for {} chat(s)", repaired)
