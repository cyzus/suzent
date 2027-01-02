import copy
import json
import threading
import uuid
import weakref
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime, timezone
import re
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy import event, func, or_, text, update
from sqlalchemy import inspect as sa_inspect
from sqlalchemy import select as sa_select
from sqlalchemy.orm.attributes import flag_modified, set_committed_value
from sqlalchemy.orm import defer
from sqlmodel import Session, col, delete, select

from suzent.core.chat_source import ACP_SESSION_KEY, OWN_DEVICE_KEY, chat_source
from suzent.logger import get_logger

from .chat_log import (
    ChatEventLog,
    ChatLogError,
    DumpedState,
    PendingAppend,
    Projection,
    RetryCheckpoint,
    dumped_state,
    normalize_json,
    project_chat,
    project_meta,
    project_state,
    projection_differences,
    share_unchanged_items,
    state_bytes,
    visible_messages,
)
from .models import (
    ChatLogPositionModel,
    ChatModel,
    ChatStatusModel,
    TodoItemModel,
    ChatSummaryModel,
    InputSuggestionModel,
    MemoryRecallModel,
    PreparedSummaryModel,
    ProjectModel,
    _postprocess_metrics,
    messages_search_filter,
)

SUMMARY_LAST_MESSAGE_KEY = "_summary_last_message"
SUMMARY_VISIBLE_COUNT_KEY = "_summary_visible_assistant_count"
CHAT_SCOPED_CONFIG_KEYS = frozenset(
    {
        "tool_approval_policy",
        "permission_policies",
        "permission_mode",
        "platform",
        "runtime",
        "acp_agent_id",
        "acp_agent_name",
        "acp_session_id",
        "acp_cwd",
        "acp_config_options",
        "acp_fork_context",
        "sender_id",
        "target_id",
        "cron_job_id",
        "parent_chat_id",
        "forked_from_chat_id",
        "forked_from_chat_title",
        "forked_from_message_index",
        "unread_count",
        "isolation",
        "worktree_path",
        "worktree_branch",
        "worktree_repo_root",
        "worktree_base_commit",
        "worktree_created_at",
        "worktree_cleaned_at",
        "linked_prs",
        "linked_worktrees",
        "auto_title",
        "title_source",
    }
)

# Sentinel for rewrite_chat_messages(agent_state=...) so "omit" (leave stored state)
# is distinguishable from an explicit None (restore a NULL checkpoint state).
_UNSET = object()

# Platforms hidden from the user's chat list: the autonomous dream consolidation chat,
# and the Focal Agent, which has its own top-level sidebar slot instead of a row in a
# project. Sub-agent chats are intentionally kept visible (nested under their parent
# agent in the UI), so they are NOT excluded here.
HIDDEN_CHAT_PLATFORMS = ("dream", "focal")

logger = get_logger(__name__)

# The chat's log holds these; its ``chats`` row keeps only the empty values.
_CONVERSATION_FIELDS: tuple[tuple[str, Any], ...] = (
    ("messages", []),
    ("agent_state", None),
)
_HELD_KEY = "suzent_held_conversation"
_BASE_QUEUE_LOCK = threading.Lock()
_BASES_QUEUED: set[tuple[Any, str]] = set()
_BASE_EXECUTOR: Optional[ThreadPoolExecutor] = None


class _WeakLock:
    """Weak-referenceable mutex wrapper for per-chat read-modify-write ops."""

    __slots__ = ("lock", "__weakref__")

    def __init__(self) -> None:
        self.lock = threading.Lock()


_CHAT_APPEND_LOCKS_GUARD = threading.Lock()
_CHAT_APPEND_LOCKS: weakref.WeakValueDictionary[tuple[int, str], _WeakLock] = (
    weakref.WeakValueDictionary()
)


def _chat_append_lock(db: Any, chat_id: str) -> _WeakLock:
    key = (id(db), chat_id)
    with _CHAT_APPEND_LOCKS_GUARD:
        holder = _CHAT_APPEND_LOCKS.get(key)
        if holder is None:
            holder = _WeakLock()
            _CHAT_APPEND_LOCKS[key] = holder
        return holder


def _base_executor() -> ThreadPoolExecutor:
    """One worker for every database in the process: bases are rare and large."""
    global _BASE_EXECUTOR
    with _BASE_QUEUE_LOCK:
        if _BASE_EXECUTOR is None:
            _BASE_EXECUTOR = ThreadPoolExecutor(
                max_workers=1, thread_name_prefix="chat-log-base"
            )
        return _BASE_EXECUTOR


_RESTORE_KEY = "suzent_restore_conversation"
_ASSIGNED_KEY = "suzent_assigned_conversation"


def _note_assignment(field: str):
    # Assigning the value the row already has (``None`` over a slim row's
    # NULL state) is no change to SQLAlchemy, but it still has to be logged.
    def note(state: Any, value: Any, oldvalue: Any, initiator: Any) -> Any:
        state.info.setdefault(_ASSIGNED_KEY, set()).add(field)
        return value

    return note


for _field, _ in _CONVERSATION_FIELDS:
    event.listen(
        getattr(ChatModel, _field),
        "set",
        _note_assignment(_field),
        raw=True,
        retval=True,
    )


@event.listens_for(Session, "before_flush")
def _hold_conversation(session: Session, flush_context: Any, instances: Any) -> None:
    """Keep messages and agent state out of the ``chats`` row being flushed.

    Write paths assign them as before. What the flush would have written is
    held in ``session.info`` for :meth:`commit_chat_changes` to log, and the
    row gets the empty values. The objects show the assigned values again
    once the flush is done. A new row with empty values has nothing to hold.
    """
    held: Optional[dict[str, dict[str, Any]]] = None
    for obj in [*session.new, *session.dirty]:
        if not isinstance(obj, ChatModel):
            continue
        state = sa_inspect(obj)
        assigned = state.info.pop(_ASSIGNED_KEY, set())
        pending = obj in session.new
        for field, empty in _CONVERSATION_FIELDS:
            value = getattr(obj, field)
            if pending:
                if value == empty:
                    continue
            elif field not in assigned and not state.attrs[field].history.has_changes():
                continue
            if held is None:
                held = session.info.setdefault(_HELD_KEY, {})
            held.setdefault(obj.id, {})[field] = value
            session.info.setdefault(_RESTORE_KEY, []).append((obj, field, value))
            setattr(obj, field, copy.copy(empty))
            state.info.pop(_ASSIGNED_KEY, None)


@event.listens_for(Session, "after_flush_postexec")
def _show_held_conversation(session: Session, flush_context: Any) -> None:
    for obj, field, value in session.info.pop(_RESTORE_KEY, ()):
        set_committed_value(obj, field, value)


@event.listens_for(Session, "before_commit")
def _refuse_unlogged_conversation(session: Session) -> None:
    session.flush()
    held = session.info.get(_HELD_KEY)
    if held:
        raise RuntimeError(
            f"Chat messages or state for {sorted(held)} were written without "
            "commit_chat_changes; only the chat log can store them"
        )


@event.listens_for(Session, "after_rollback")
def _drop_held_conversation(session: Session) -> None:
    session.info.pop(_HELD_KEY, None)
    session.info.pop(_RESTORE_KEY, None)


def _json_column(raw: Any, default: Any) -> Any:
    """Decode a JSON column read with raw SQL, where it arrives as text."""
    if raw is None:
        return default
    return json.loads(raw) if isinstance(raw, (str, bytes)) else raw


def _reusable_chat_config(config: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Copy model/tool settings without inheriting source-session state."""
    return {
        key: value
        for key, value in (config or {}).items()
        if key not in CHAT_SCOPED_CONFIG_KEYS and not key.startswith("heartbeat_")
    }


def _build_chat_summary_model(
    *,
    chat_id: str,
    title: str,
    created_at: datetime,
    updated_at: datetime,
    config: Dict[str, Any],
    last_result_at: Optional[datetime],
    row_project_id: Optional[str],
    row_pinned: bool,
    row_archived: bool,
    project: Optional[ProjectModel],
    visible_count: Any,
    last_message: Optional[str],
) -> ChatSummaryModel:
    """Build a ChatSummaryModel consistent across list_chats and get_chat_summary."""
    return ChatSummaryModel(
        id=chat_id,
        pinned=row_pinned,
        archived=row_archived,
        title=title,
        createdAt=created_at.isoformat(),
        updatedAt=updated_at.isoformat(),
        messageCount=int(visible_count or 0),
        lastMessage=last_message,
        platform=config.get("platform"),
        heartbeatEnabled=config.get("heartbeat_enabled", False),
        lastResultAt=last_result_at.isoformat() if last_result_at else None,
        unreadCount=config.get("unread_count", 0),
        projectId=row_project_id,
        projectSlug=project.slug if project else None,
        projectName=project.name if project else None,
        parentChatId=config.get("parent_chat_id"),
        forkedFromChatId=config.get("forked_from_chat_id"),
        forkedFromChatTitle=config.get("forked_from_chat_title"),
        forkedFromMessageIndex=config.get("forked_from_message_index"),
        acpAgentId=config.get("acp_agent_id")
        if config.get("runtime") == "acp"
        else None,
        acpAgentName=config.get("acp_agent_name")
        if config.get("runtime") == "acp"
        else None,
        acpSessionId=config.get("acp_session_id")
        if config.get("runtime") == "acp"
        else None,
        source=source.model_dump() if (source := chat_source(config)) else None,
    )


def _apply_chat_filters(
    statement, search, platform, project_id, fts_ids=None, archived=None
):
    """Apply common search/platform/project filters to a ChatModel statement.

    The hidden dream consolidation chat is always excluded from listing — it is an
    internal background agent, not a user conversation (it surfacing in the sidebar
    is the bug this fixes). Sub-agent chats remain visible by design.

    When *fts_ids* is a list, message-content matching is served by the FTS index
    (``ChatModel.id IN fts_ids``) instead of the ``LIKE`` scan over the JSON column;
    title matching still uses ``LIKE``. ``fts_ids=None`` means FTS was unavailable or
    could not serve the query, so we fall back to the original ``LIKE`` message scan.
    """
    # SQLite json_extract returns the platform string or NULL; exclude the hidden set.
    placeholders = ", ".join(f"'{p}'" for p in HIDDEN_CHAT_PLATFORMS)
    statement = statement.where(
        text(
            "(json_extract(config, '$.platform') IS NULL "
            f"OR json_extract(config, '$.platform') NOT IN ({placeholders}))"
        )
    )
    if search:
        if fts_ids is None:
            message_match = messages_search_filter(search)
        elif fts_ids:
            message_match = ChatModel.id.in_(fts_ids)
        else:
            # FTS ran and matched nothing — no message hits possible.
            message_match = None
        title_match = ChatModel.title.contains(search)
        statement = statement.where(
            or_(title_match, message_match)
            if message_match is not None
            else title_match
        )
    if project_id is not None:
        statement = statement.where(ChatModel.project_id == project_id)
    if archived is not None:
        statement = statement.where(ChatModel.archived == archived)
    if platform == "social":
        statement = statement.where(
            text("json_extract(config, '$.platform') IS NOT NULL")
        )
    elif platform == "personal":
        statement = statement.where(text("json_extract(config, '$.platform') IS NULL"))
    return statement


def _message_content_text(content: Any) -> str:
    if isinstance(content, list):
        text_parts = []
        for part in content:
            if isinstance(part, dict) and part.get("type") == "text":
                text_parts.append(part.get("text", ""))
            elif isinstance(part, str):
                text_parts.append(part)
        return " ".join(text_parts)
    if isinstance(content, str):
        return content
    return str(content) if content is not None else ""


def _clean_message_preview(content: Any) -> str:
    from suzent.core.citation_codec import strip_citation_markers

    text_content = _message_content_text(content)
    clean_content = re.sub(
        r"<details\b[^>]*>.*?</details>", "", text_content, flags=re.DOTALL
    )
    clean_content = re.sub(r"<[^>]+>", "", clean_content)
    return strip_citation_markers(clean_content).strip()


def _summarize_messages(
    messages: Optional[List[Dict[str, Any]]],
) -> tuple[int, Optional[str]]:
    """Return sidebar summary data without leaking tool detail blocks."""
    safe_messages = messages or []
    last_message = None
    for message in reversed(safe_messages):
        if not isinstance(message, dict) or message.get("role") not in {
            "user",
            "assistant",
            "notice",
            "system_triggered",
        }:
            continue
        clean_content = _clean_message_preview(message.get("content"))
        if clean_content:
            last_message = clean_content[:100]
            if len(clean_content) > 100:
                last_message += "..."
            break

    visible_count = sum(
        1
        for message in safe_messages
        if isinstance(message, dict)
        and message.get("role") == "assistant"
        and isinstance(message.get("content"), str)
        and message["content"].strip()
    )
    return visible_count, last_message


def _is_draft_of_run(row: Any, run_id: Optional[str]) -> bool:
    """True when *row* is the live streaming draft written by *run_id*."""
    if not run_id or not isinstance(row, dict):
        return False
    return (
        row.get("role") == "assistant"
        and bool(row.get("_streaming_draft"))
        and row.get("_streaming_run_id") == run_id
    )


def _with_message_summary(
    config: Optional[Dict[str, Any]],
    messages: Optional[List[Dict[str, Any]]],
) -> Dict[str, Any]:
    next_config = dict(config or {})
    visible_count, last_message = _summarize_messages(messages)
    next_config[SUMMARY_VISIBLE_COUNT_KEY] = visible_count
    next_config[SUMMARY_LAST_MESSAGE_KEY] = last_message
    return next_config


def _message_summary(messages: Optional[List[Dict[str, Any]]]) -> Dict[str, Any]:
    visible_count, last_message = _summarize_messages(messages)
    return {
        SUMMARY_VISIBLE_COUNT_KEY: visible_count,
        SUMMARY_LAST_MESSAGE_KEY: last_message,
    }


def _config_path(key: str) -> str:
    return '$."' + key.replace('"', '\\"') + '"'


# Coerces a missing or non-object config to {} so json_set has an object to edit.
_STORED_CONFIG_SQL = "CASE WHEN json_type(config) = 'object' THEN config ELSE '{}' END"


def _set_config_keys(session: Any, chat_id: str, updates: Dict[str, Any]) -> None:
    """Write *updates* into the stored config without touching any other key.

    Copying the config out, editing it and writing the whole dict back loses
    every key another writer committed in between: a streaming draft that read
    the config just before a pending approval was saved would wipe that
    approval, and the user's decision on it would then be rejected as stale.
    ``json_set`` edits the row the UPDATE holds locked, so it cannot do that.
    """
    if not updates:
        return
    params: Dict[str, Any] = {"chat_id": chat_id}
    assignments = []
    for index, (key, value) in enumerate(updates.items()):
        params[f"path_{index}"] = _config_path(key)
        params[f"value_{index}"] = json.dumps(value, default=str)
        assignments.append(f":path_{index}, json(:value_{index})")
    session.execute(
        text(
            f"UPDATE chats SET config = json_set({_STORED_CONFIG_SQL}, "
            f"{', '.join(assignments)}) WHERE id = :chat_id"
        ),
        params,
    )


def _replace_config(
    session: Any, chat_id: str, config: Dict[str, Any], keep: List[str]
) -> None:
    """Replace the stored config, carrying the *keep* keys over from the row.

    The kept values are read inside the UPDATE itself, so a key committed by a
    concurrent writer is preserved rather than reverted to an earlier read.
    """
    params: Dict[str, Any] = {"chat_id": chat_id, "config": json.dumps(config)}
    kept = []
    for index, key in enumerate(keep):
        params[f"keep_{index}"] = key
        params[f"path_{index}"] = _config_path(key)
        kept.append(f":keep_{index}, json(({_STORED_CONFIG_SQL}) -> :path_{index})")
    expression = "json(:config)"
    if kept:
        # json_patch drops keys whose patch value is null, so a kept key that is
        # absent from the row stays absent instead of becoming null.
        expression = f"json_patch(json(:config), json_object({', '.join(kept)}))"
    session.execute(
        text(f"UPDATE chats SET config = {expression} WHERE id = :chat_id"), params
    )


class ChatOperationsMixin:
    def clone_chat_to_point(
        self,
        source_chat_id: str,
        new_title: Optional[str] = None,
        up_to_message_index: Optional[int] = None,
    ) -> str:
        """Clone a chat, optionally truncating its display messages."""
        source = self.get_chat(source_chat_id)
        if source is None:
            raise ValueError(f"Chat not found: {source_chat_id}")
        messages = list(source.messages or [])
        if up_to_message_index is not None:
            if not 0 <= up_to_message_index <= len(messages):
                raise ValueError("up_to_message_index is outside the message history")
            messages = messages[:up_to_message_index]
        return self.create_chat(
            title=new_title or f"{source.title} (fork)",
            config=_reusable_chat_config(source.config),
            messages=messages,
            agent_state=source.agent_state if up_to_message_index is None else None,
            working_directory=source.working_directory,
            context_usage=dict(source.context_usage or {}),
            project_id=source.project_id,
        )

    def create_chat(
        self,
        title: str,
        config: Dict[str, Any],
        messages: List[Dict[str, Any]] = None,
        agent_state: bytes | DumpedState | None = None,
        chat_id: str = None,
        working_directory: str = None,
        context_usage: Dict[str, Any] = None,
        project_id: str = None,
    ) -> str:
        """Create a new chat and return its ID."""
        now = datetime.now()
        chat_id = chat_id or str(uuid.uuid4())

        # Default to the default project if none specified; a session an ACP
        # client opens was started from outside, so it goes to Inbound.
        if project_id is None:
            slug = (
                self.SOCIAL_PROJECT_SLUG
                if isinstance((config or {}).get(ACP_SESSION_KEY), dict)
                else self.DEFAULT_PROJECT_SLUG
            )
            home = self.get_project_by_slug(slug)
            if home:
                project_id = home.id

        chat = ChatModel(
            id=chat_id,
            title=title,
            created_at=now,
            updated_at=now,
            config=_with_message_summary(config, messages),
            messages=messages or [],
            context_usage=context_usage or {},
            agent_state=agent_state,
            working_directory=working_directory,
            project_id=project_id,
        )

        with self._session() as session:
            session.add(chat)
            self._reindex_in_session(session, chat_id, messages or [])
            self.commit_chat_changes(session, [chat_id], created=True)
        if messages:
            try:
                from suzent.core.sent_snapshots import (
                    default_snapshot_root,
                    extract_snapshot_digests,
                    register_chat_snapshots,
                )

                digests = extract_snapshot_digests(messages)
                if digests:
                    register_chat_snapshots(
                        chat_id,
                        digests,
                        root=default_snapshot_root(self.chat_log.root),
                    )
            except Exception as exc:
                logger.warning(
                    "Failed to register sent snapshots for chat {}: {}", chat_id, exc
                )
        return chat_id

    def get_chat(
        self,
        chat_id: str,
        *,
        include_agent_state: bool = True,
        copy_messages: bool = True,
        dumped_state: bool = False,
    ) -> Optional[ChatModel]:
        """Get a chat, optionally excluding the agent state for transcript reads.

        With *dumped_state*, a chat whose state is JSON gets ``agent_state`` as a
        :class:`DumpedState` sharing the log's cached items instead of bytes,
        which saves encoding the whole history only for the caller to decode
        it. Callers must not mutate it.
        """
        with self._session() as session:
            return self._load_chat(
                session,
                chat_id,
                state=include_agent_state,
                copy_messages=copy_messages,
                dumped=dumped_state,
            )

    def _load_chat(
        self,
        session: Session,
        chat_id: str,
        *,
        state: bool = True,
        copy_messages: bool = True,
        dumped: bool = False,
    ) -> Optional[ChatModel]:
        """Load a chat with its messages (and state) read from its log."""
        options = [] if state else [defer(ChatModel.agent_state)]
        chat = session.get(ChatModel, chat_id, options=options)
        if chat is None:
            return None
        with self.chat_log.lock(chat_id):
            if not state:
                raw_messages, _ = self.chat_log.logged_messages(chat_id)
                if raw_messages is None:
                    # A chat from before logs, not imported yet: the row still
                    # holds its own messages.
                    return chat
                messages = self.chat_log.resolve_media(raw_messages)
                set_committed_value(chat, "messages", messages)
                return chat
            logged, _ = self.chat_log.logged(chat_id)
            if logged is None:
                # A chat from before logs, not imported yet: the row still
                # holds its own messages and state.
                return chat
            messages = (
                normalize_json(logged["messages"])
                if copy_messages
                else list(logged["messages"])
            )
            if not state:
                agent_state = None
            elif dumped:
                agent_state = dumped_state(logged["state"])
            else:
                agent_state = state_bytes(logged["state"])
        set_committed_value(chat, "messages", messages)
        if state:
            set_committed_value(chat, "agent_state", agent_state)
        return chat

    def get_chat_row_metadata(self, chat_id: str) -> Optional[ChatModel]:
        """Load a chat's SQLite metadata columns without reading messages or agent state."""
        with self._session() as session:
            return session.get(
                ChatModel,
                chat_id,
                options=[defer(ChatModel.messages), defer(ChatModel.agent_state)],
            )

    def get_chat_config(self, chat_id: str) -> Optional[Dict[str, Any]]:
        """The chat's config without its messages and state, or None when it is gone."""
        with self._session() as session:
            row = session.exec(
                select(ChatModel.id, ChatModel.config).where(ChatModel.id == chat_id)
            ).first()
        return None if row is None else (row[1] or {})

    def get_chat_titles(self, chat_ids: Iterable[str]) -> Dict[str, str]:
        """Map chat IDs to titles without loading messages or agent state."""
        unique_ids = list(dict.fromkeys(cid for cid in chat_ids if cid))
        if not unique_ids:
            return {}
        titles: Dict[str, str] = {}
        with self._session() as session:
            for start in range(0, len(unique_ids), 500):
                batch = unique_ids[start : start + 500]
                rows = session.exec(
                    select(ChatModel.id, ChatModel.title).where(
                        col(ChatModel.id).in_(batch)
                    )
                ).all()
                for chat_id, title in rows:
                    titles[chat_id] = title
        return titles

    def get_chat_access_info(self, chat_id: str) -> Optional[Dict[str, Any]]:
        """Lightweight metadata needed for path/volume resolution without messages or agent_state."""
        with self._session() as session:
            row = session.exec(
                select(
                    ChatModel.id,
                    ChatModel.config,
                    ChatModel.working_directory,
                    ChatModel.project_id,
                    ProjectModel.slug,
                    ProjectModel.working_directory,
                    ProjectModel.extra_folders,
                )
                .join(
                    ProjectModel,
                    ProjectModel.id == ChatModel.project_id,
                    isouter=True,
                )
                .where(ChatModel.id == chat_id)
            ).first()
        if row is None:
            return None
        return {
            "id": row[0],
            "config": row[1] or {},
            "working_directory": row[2],
            "project_id": row[3],
            "project_slug": row[4],
            "project_working_directory": row[5],
            "project_extra_folders": row[6] or [],
        }

    def _settle_chat_log(self, chat_id: str, *, fold: bool = True) -> None:
        """Do a write's slow log work before it takes SQLite's write lock.

        :meth:`commit_chat_changes` takes the chat's log lock while SQLite's
        write lock is already held, and then folds the log when it is not
        cached. A reader opening a long chat holds that log lock for the whole
        fold, so every writer in the process queued behind one chat being
        opened. Waiting for the reader and folding here, with no SQLite lock
        held, leaves the locked section a cache hit. *fold* is False for writes
        that change only meta and config, which never fold.
        """
        with self.chat_log.lock(chat_id):
            if fold:
                self.chat_log.logged(chat_id)

    def commit_chat_changes(
        self,
        session: Session,
        chat_ids: Iterable[str],
        *,
        created: bool = False,
        checkpoint_events: Optional[Dict[str, List[tuple[str, Any]]]] = None,
    ) -> None:
        """Commit *session*, recording what it changed in *chat_ids* logs first.

        Every write to a ``chats`` row ends here instead of ``session.commit()``.
        The uncommitted rows are projected, the difference from each chat's log
        is appended and fsynced, and only then does SQLite commit. A failed
        commit takes the appended events back out; a crash in between leaves
        the log ahead of SQLite, which :meth:`reconcile_chat_logs` replays.
        *checkpoint_events* adds log-only events per chat.
        """
        session.flush()
        # Take SQLite's write lock even when the session changed nothing (an
        # import, a checkpoint update) before any chat lock, so nothing ever
        # waits for SQLite while holding a chat lock another writer needs.
        session.execute(text("UPDATE chat_log_positions SET seq = seq WHERE 0"))
        ids = sorted(set(chat_ids))
        held = session.info.get(_HELD_KEY, {})
        assigned = {chat_id: held.pop(chat_id, {}) for chat_id in ids}
        pending: List[PendingAppend] = []
        with ExitStack() as locks:
            for chat_id in ids:
                locks.enter_context(self.chat_log.lock(chat_id))
            try:
                for chat_id in ids:
                    extra = tuple((checkpoint_events or {}).get(chat_id, ()))
                    if created or extra or assigned[chat_id]:
                        found = None
                    else:
                        found = self._logged_meta_only(session, chat_id)
                    if found is not None:
                        current, logged, seq = found
                        append = self.chat_log.prepare_meta(
                            chat_id, current, logged, seq
                        )
                    else:
                        append = self.chat_log.prepare(
                            chat_id,
                            self._project_in_session(
                                session, chat_id, assigned[chat_id]
                            ),
                            created=created,
                            extra=extra,
                        )
                    if append is not None:
                        pending.append(append)
                        self._index_in_session(
                            session,
                            chat_id,
                            None
                            if append.projection is None
                            else (append.seq, append.size, append.mtime_ns),
                        )
                # A row from before slim rows (an import, a legacy chat) still
                # holds the conversation the log now has.
                session.execute(
                    update(ChatModel)
                    .where(
                        ChatModel.id.in_(ids),
                        or_(
                            text("chats.messages != '[]'"),
                            ChatModel.agent_state.is_not(None),
                        ),
                    )
                    .values(messages=[], agent_state=None)
                    .execution_options(synchronize_session=False)
                )
                session.commit()
            except BaseException:
                session.rollback()
                for append in pending:
                    self.chat_log.undo(append)
                raise
            for append in pending:
                self.chat_log.confirm(append)
            from suzent.core.artifact_index import invalidate_artifact_index

            invalidate_artifact_index()
        for append in pending:
            if append.projection is not None and self.chat_log.base_due(append.chat_id):
                self._schedule_chat_base(append.chat_id)

    def _schedule_chat_base(self, chat_id: str) -> None:
        """Write the chat's next base on a worker, off this write's path."""
        with _BASE_QUEUE_LOCK:
            if (self, chat_id) in _BASES_QUEUED:
                return
            _BASES_QUEUED.add((self, chat_id))
        _base_executor().submit(self._write_chat_base, chat_id)

    def _write_chat_base(self, chat_id: str) -> bool:
        """Append a base to the chat's log if one is due, and index the new size.

        The base is written under the chat's log lock alone. The index is
        moved past it only if it still describes the log as the base found
        it, so a write that committed in between keeps its own entry; a crash
        before the update only makes the next start replay this log once.
        """
        with _BASE_QUEUE_LOCK:
            _BASES_QUEUED.discard((self, chat_id))
        try:
            written = self.chat_log.write_base_unlocked(chat_id)
            if written is None:
                return False
            (size_before, mtime_before), seq, size, mtime_ns = written
            with self.engine.begin() as connection:
                connection.execute(
                    update(ChatLogPositionModel)
                    .where(
                        ChatLogPositionModel.chat_id == chat_id,
                        ChatLogPositionModel.size == size_before,
                        ChatLogPositionModel.mtime_ns == mtime_before,
                    )
                    .values(seq=seq, size=size, mtime_ns=mtime_ns)
                )
            logger.debug("Wrote a base to the log of chat {} at seq {}", chat_id, seq)
            return True
        except Exception as exc:
            logger.warning("Could not write a base for chat {}: {}", chat_id, exc)
            return False

    def _logged_meta_only(
        self, session: Session, chat_id: str
    ) -> Optional[tuple[Dict[str, Any], Dict[str, Any], int]]:
        """The row's and the log's meta, when that is all this write can change.

        A write that assigned no messages or state to a slim row can only
        differ from the log in meta and config, and folding a long log to
        compare a pinned flag took seconds. Returns None to fold instead: the
        fold is cached, the row still holds a conversation, or the log cannot
        be read this way.
        """
        if self.chat_log.is_cached(chat_id):
            return None
        table = ChatModel.__table__
        row = (
            session.connection()
            .execute(sa_select(table).where(table.c.id == chat_id))
            .first()
        )
        if row is None or row.messages or row.agent_state is not None:
            return None
        found = self.chat_log.logged_meta(chat_id)
        if found is None:
            return None
        logged, seq = found
        return project_meta(row), logged, seq

    def _project_in_session(
        self,
        session: Session,
        chat_id: str,
        assigned: Optional[Dict[str, Any]] = None,
    ) -> Optional[Projection]:
        """Project the chat as *session* sees it, uncommitted changes included.

        The row gives everything but messages and state. Those are *assigned*
        when this write set them, else the log's, else (a chat from before
        logs) the row's own. The caller holds the chat's log lock.
        """
        table = ChatModel.__table__
        row = (
            session.connection()
            .execute(sa_select(table).where(table.c.id == chat_id))
            .first()
        )
        if row is None:
            return None
        assigned = assigned or {}
        logged, _ = self.chat_log.logged(chat_id)
        projection = project_meta(row)
        if "messages" in assigned:
            previous = logged["messages"] if logged is not None else []
            projection["messages"] = [
                previous[i]
                if i < len(previous) and previous[i] == message
                else normalize_json(message)
                for i, message in enumerate(visible_messages(assigned["messages"]))
            ]
        elif logged is not None:
            projection["messages"] = logged["messages"]
        else:
            projection["messages"] = visible_messages(row.messages)
        if "agent_state" in assigned:
            value = assigned["agent_state"]
            projection["state"] = project_state(value)
            if logged is not None and projection["state"]["kind"] == "json":
                history = projection["state"]["history"]
                share_unchanged_items(logged["state"]["history"], history)
                if isinstance(value, DumpedState):
                    # The writer's next dump starts from these items, so it
                    # compares against the log by identity too.
                    value.history[:] = history
        elif logged is not None:
            projection["state"] = logged["state"]
        else:
            projection["state"] = project_state(row.agent_state)
        return projection

    def _index_in_session(
        self, session: Session, chat_id: str, position: Optional[tuple[int, int, int]]
    ) -> None:
        if position is None:
            session.exec(
                delete(ChatLogPositionModel).where(
                    ChatLogPositionModel.chat_id == chat_id
                )
            )
            return
        seq, size, mtime_ns = position
        session.merge(
            ChatLogPositionModel(chat_id=chat_id, seq=seq, size=size, mtime_ns=mtime_ns)
        )

    def all_chat_ids(self) -> list[str]:
        with self._session() as session:
            return list(session.exec(select(ChatModel.id)).all())

    def reconcile_chat_logs(self, *, rebuild: bool = False) -> int:
        """Replay the logs SQLite has not caught up with. Returns chats changed.

        A log is replayed when its size or mtime differs from what the index
        recorded at the last commit: events a crash kept out of SQLite, a hand
        edit, or a ``chats.db`` that was deleted and recreated empty. With
        *rebuild*, every log is replayed.
        """
        with self._session() as session:
            index = {
                entry.chat_id: (entry.size, entry.mtime_ns)
                for entry in session.exec(select(ChatLogPositionModel)).all()
            }
        changed = 0
        for chat_id in self.chat_log.chat_ids():
            if not rebuild and index.get(chat_id) == self.chat_log.stat(chat_id):
                continue
            try:
                changed += self._restore_chat_from_log(chat_id)
            except Exception as exc:
                logger.warning("Could not replay the log of chat {}: {}", chat_id, exc)
        if changed:
            logger.info("Replayed {} chat logs into chats.db", changed)
        self.chat_log.purge_trash()
        return changed

    def _adopt_legacy_log_positions(self) -> None:
        """Take over the log positions an older version recorded.

        Only versions that stored full rows write ``chat_log_index``, so an
        entry there is always newer than the one in ``chat_log_positions``.
        """
        with self.engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT OR REPLACE INTO chat_log_positions "
                    "SELECT chat_id, seq, size, mtime_ns FROM chat_log_index"
                )
            )

    def _slim_logged_rows(self) -> None:
        """Empty the messages and state of rows whose log is fully applied.

        Rows written by versions that stored the conversation in SQLite keep a
        copy until here. Then ``chat_log_index`` is emptied, so an older
        version opening this database replays every log into full rows.
        """
        with self._session() as session:
            positions = {
                entry.chat_id: (entry.size, entry.mtime_ns)
                for entry in session.exec(select(ChatLogPositionModel)).all()
            }
        applied = [
            chat_id
            for chat_id, position in positions.items()
            if self.chat_log.stat(chat_id) == position
        ]
        slimmed = 0
        with self.engine.begin() as connection:
            for start in range(0, len(applied), 500):
                slimmed += connection.execute(
                    update(ChatModel)
                    .where(
                        ChatModel.id.in_(applied[start : start + 500]),
                        or_(
                            text("chats.messages != '[]'"),
                            ChatModel.agent_state.is_not(None),
                        ),
                    )
                    .values(messages=[], agent_state=None)
                ).rowcount
            connection.execute(text("DELETE FROM chat_log_index"))
        if slimmed:
            logger.info("Moved the messages of {} chats out of chats.db", slimmed)

    def _restore_chat_from_log(self, chat_id: str) -> int:
        """Make the row match its log. Returns 1 if the row changed."""
        with self.chat_log.lock(chat_id):
            self.chat_log.forget(chat_id)
            logged, seq = self.chat_log.logged(chat_id)
            if seq == 0:
                # Unreadable and set aside, or holding no complete event: the
                # row is the only copy, and its next write starts a new log.
                self.chat_log.path(chat_id).unlink(missing_ok=True)
                self.chat_log.forget(chat_id)
                return 0
        with self._session() as session:
            with self.chat_log.lock(chat_id):
                stored = self._project_in_session(session, chat_id)
            if logged is None:
                if stored is not None:
                    self._delete_chat_rows(session, [chat_id])
                self._index_in_session(session, chat_id, None)
                session.commit()
                self.chat_log.retire(chat_id)
                try:
                    from suzent.core.sent_snapshots import (
                        default_snapshot_root,
                        release_chat_snapshots,
                    )

                    release_chat_snapshots(
                        [chat_id], root=default_snapshot_root(self.chat_log.root)
                    )
                except Exception as exc:
                    logger.warning(
                        "Failed to release sent snapshots for retired chat {}: {}",
                        chat_id,
                        exc,
                    )
                return int(stored is not None)
            # Messages and state are read from the log either way, so only the
            # row's own fields can differ. The row is written regardless: the
            # search index and sidebar summary follow the replayed messages,
            # and a full row left by an older version is slimmed.
            differs = bool(projection_differences(logged, stored))
            self._write_projection(session, chat_id, logged)
            size, mtime_ns = self.chat_log.stat(chat_id)
            self._index_in_session(session, chat_id, (seq, size, mtime_ns))
            self.commit_chat_changes(session, [chat_id])
        return int(differs)

    def _write_projection(
        self, session: Session, chat_id: str, projection: Projection
    ) -> None:
        """Overwrite (or create) a chat's row from its logged projection."""
        chat = session.get(ChatModel, chat_id)
        created_at = datetime.fromisoformat(projection["created_at"])
        if chat is None:
            chat = ChatModel(
                id=chat_id, title="", created_at=created_at, updated_at=created_at
            )
        project_id = projection["project_id"]
        if project_id and session.get(ProjectModel, project_id) is None:
            # Projects live only in chats.db; a chat whose project is gone
            # lands in the default project, and the move is logged.
            default = self.get_project_by_slug(self.DEFAULT_PROJECT_SLUG)
            project_id = default.id if default else None
        last_active_at = projection["last_active_at"]
        chat.title = projection["title"]
        chat.pinned = projection["pinned"]
        chat.archived = projection["archived"]
        chat.project_id = project_id
        chat.working_directory = projection["working_directory"]
        chat.created_at = created_at
        chat.updated_at = datetime.fromisoformat(projection["updated_at"])
        chat.last_active_at = (
            datetime.fromisoformat(last_active_at) if last_active_at else None
        )
        chat.turn_count = projection["turn_count"]
        chat.context_usage = copy.deepcopy(projection["context_usage"])
        chat.config = copy.deepcopy(projection["config"])
        chat.messages = copy.deepcopy(projection["messages"])
        chat.agent_state = state_bytes(projection["state"])
        for column in ("context_usage", "config", "messages"):
            flag_modified(chat, column)
        session.add(chat)
        self._reindex_in_session(session, chat_id, chat.messages)

    def import_unlogged_chats(self) -> int:
        """Start a log for every chat without one. Returns how many were started.

        Chats written before logs existed get a ``chat.imported`` snapshot, and
        their retry checkpoints move out of the old ``retry_checkpoints`` table.
        """
        logged = set(self.chat_log.chat_ids())
        imported = 0
        for chat_id in self.all_chat_ids():
            if chat_id in logged:
                continue
            try:
                with self._session() as session:
                    self.commit_chat_changes(session, [chat_id])
                imported += 1
            except Exception as exc:
                logger.warning("Could not start a log for chat {}: {}", chat_id, exc)
        self._import_legacy_retry_checkpoints()
        if imported:
            logger.info("Started JSONL logs for {} existing chats", imported)
        return imported

    def _import_legacy_retry_checkpoints(self) -> None:
        with self.engine.connect() as connection:
            if not sa_inspect(connection).has_table("retry_checkpoints"):
                return
            rows = (
                connection.execute(text("SELECT * FROM retry_checkpoints"))
                .mappings()
                .all()
            )
        for row in rows:
            chat_id = row["chat_id"]
            if self.get_retry_checkpoint(chat_id) is not None:
                continue
            config_snapshot = _json_column(row["config_snapshot"], {})
            self.save_retry_checkpoint(
                chat_id,
                checkpoint_id=config_snapshot.get("_retry_checkpoint_id")
                or uuid.uuid4().hex,
                agent_state_before=row["agent_state_before"],
                messages_before=_json_column(row["messages_before"], []),
                user_message=row["user_message"] or "",
                user_files=_json_column(row["user_files"], []),
                config_snapshot=config_snapshot,
                file_snapshot=_json_column(row["file_snapshot"], [])
                if row["has_file_snapshot"]
                else None,
            )
        with self.engine.begin() as connection:
            connection.execute(text("DROP TABLE retry_checkpoints"))
        logger.info("Moved {} retry checkpoints into chat logs", len(rows))

    # -------------------------------------------------------------------------
    # Retry checkpoints
    # -------------------------------------------------------------------------

    def save_retry_checkpoint(
        self,
        chat_id: str,
        *,
        checkpoint_id: str,
        agent_state_before: Optional[bytes | DumpedState],
        messages_before: List[Dict[str, Any]],
        user_message: str,
        user_files: List[Any],
        config_snapshot: Dict[str, Any],
        file_snapshot: Optional[List[Any]] = None,
    ) -> bool:
        """Record the state a retry of the coming turn rewinds to.

        When that state is the chat as stored, the checkpoint names the log
        position instead of carrying a copy, so a checkpoint per turn costs a
        few hundred bytes rather than the whole conversation.
        """
        self._settle_chat_log(chat_id)
        with self._session() as session:
            # Hold SQLite's write lock so the row cannot move between the
            # comparison below and the checkpoint's position in the log.
            claimed = session.execute(
                update(ChatModel).where(ChatModel.id == chat_id).values(id=ChatModel.id)
            )
            if claimed.rowcount != 1:
                return False
            with self.chat_log.lock(chat_id):
                current = self._project_in_session(session, chat_id)
            before_messages = visible_messages(messages_before)
            before_state = project_state(agent_state_before)
            if before_messages == current["messages"] and (
                before_state == current["state"]
            ):
                before: Dict[str, Any] = {"seq": None}
            else:
                before = {"messages": before_messages, "state": before_state}
            checkpoint = normalize_json(
                {
                    "id": checkpoint_id,
                    "user_message": user_message,
                    "user_files": list(user_files),
                    "config_snapshot": dict(config_snapshot),
                    "has_file_snapshot": file_snapshot is not None,
                    "file_snapshot": list(file_snapshot or []),
                    "created_at": datetime.now(timezone.utc).isoformat(),
                }
            )
            checkpoint["before"] = before
            self.commit_chat_changes(
                session,
                [chat_id],
                checkpoint_events={chat_id: [("checkpoint.set", checkpoint)]},
            )
        return True

    def get_retry_checkpoint(self, chat_id: str) -> Optional[RetryCheckpoint]:
        with self.chat_log.lock(chat_id):
            projection, _ = self.chat_log.logged(chat_id)
            checkpoint = (projection or {}).get("checkpoint")
            if checkpoint is None:
                return None
            return RetryCheckpoint.from_logged(
                chat_id, copy.deepcopy(checkpoint), self.chat_log
            )

    def update_retry_checkpoint(
        self, chat_id: str, checkpoint_id: str, fields: Dict[str, Any]
    ) -> bool:
        """Change fields of the chat's checkpoint if it is still *checkpoint_id*."""
        checkpoint = self.get_retry_checkpoint(chat_id)
        if checkpoint is None or checkpoint.id != checkpoint_id:
            return False
        update_event = ("checkpoint.update", {"id": checkpoint_id, "set": fields})
        with self._session() as session:
            self.commit_chat_changes(
                session, [chat_id], checkpoint_events={chat_id: [update_event]}
            )
        return True

    def chat_log_differences(self, chat_log: ChatEventLog) -> dict[str, list[str]]:
        """Fold every log in *chat_log* and compare it with the stored row.

        Returns the chats that disagree, each with the fields that differ. A row
        with no log, or a log with no row, is reported too.
        """
        report: dict[str, list[str]] = {}
        table = ChatModel.__table__
        for chat_id in sorted(set(self.all_chat_ids()) | set(chat_log.chat_ids())):
            try:
                logged, _ = chat_log.fold(chat_id)
            except ChatLogError as exc:
                report[chat_id] = [f"<unreadable log: {exc}>"]
                continue
            with self.engine.connect() as connection:
                row = connection.execute(
                    sa_select(table).where(table.c.id == chat_id)
                ).first()
            stored = None
            if row is not None:
                # The row holds messages and state only for a chat without a
                # log; otherwise the log is their one copy.
                stored = project_chat(row)
                if logged is not None:
                    stored["messages"] = logged["messages"]
                    stored["state"] = logged["state"]
            differences = projection_differences(logged, stored)
            if differences:
                report[chat_id] = differences
        return report

    def ensure_channel_chat(
        self,
        chat_id: str,
        title: str,
        platform: str,
        config_extra: Optional[Dict[str, Any]] = None,
        own: bool = False,
    ) -> bool:
        """Create the chat row for an inbound channel session if missing.

        Channel chats (Telegram/Discord/Suzent peers) share the same shape: a
        ``platform`` tag so they classify as social, and placement in the
        Inbound project. A chat another of the user's own computers starts
        (``own``) is the user's work and stays with their chats instead.
        Callers pass their own title and any extra config (sender ids).
        Returns True if a row was created, False if it already existed.
        """
        if self.get_chat(chat_id) is not None:
            return False
        home = self.get_project_by_slug(
            self.DEFAULT_PROJECT_SLUG if own else self.SOCIAL_PROJECT_SLUG
        )
        config: Dict[str, Any] = {
            "platform": platform,
            "auto_title": False,
            "title_source": "channel",
        }
        if own:
            config[OWN_DEVICE_KEY] = True
        if config_extra:
            config.update(config_extra)
        self.create_chat(
            title=title,
            config=config,
            chat_id=chat_id,
            project_id=home.id if home else None,
        )
        return True

    def update_chat(
        self,
        chat_id: str,
        title: str = None,
        config: Dict[str, Any] = None,
        messages: List[Dict[str, Any]] = None,
        agent_state: bytes | DumpedState | None = None,
        working_directory: str = None,
        context_usage: Dict[str, Any] = None,
        reindex: bool = True,
        pinned: bool | None = None,
        archived: bool | None = None,
        updated_at: datetime | None = None,
    ) -> bool:
        """Update an existing chat.

        ``reindex=False`` skips the full-text reindex, which rewrites every FTS
        row for the chat. Use it only for writes a later write supersedes,
        never for content that must be findable.
        """
        self._settle_chat_log(
            chat_id, fold=messages is not None or agent_state is not None
        )
        msg_summary = _message_summary(messages) if messages is not None else None
        wanted_fts = (
            self._prepare_fts_rows(messages)
            if messages is not None and reindex and self.fts_available()
            else None
        )
        if messages is not None:
            self.chat_log.pre_externalize(messages[-4:])
        if isinstance(agent_state, DumpedState) and agent_state.history:
            self.chat_log.pre_externalize(agent_state.history[-4:])
        with self._session() as session:
            chat = session.get(ChatModel, chat_id)
            if not chat:
                return False

            if pinned is not None:
                chat.pinned = pinned

            if archived is not None:
                chat.archived = archived
                if archived:
                    # A pin would keep an archived chat in the sidebar, and an
                    # archived chat must not keep running or holding a heartbeat.
                    chat.pinned = False
                    if (chat.config or {}).get("heartbeat_enabled"):
                        _set_config_keys(session, chat_id, {"heartbeat_enabled": False})

            should_update_timestamp = False

            if title is not None and title != chat.title:
                chat.title = title
                should_update_timestamp = True

            if config is not None:
                next_config = dict(config)
                # UI config snapshots must not erase or resurrect server-owned approvals.
                next_config.pop("_pending_approvals", None)
                keep = ["_pending_approvals"]
                keep += [
                    key
                    for key in ("title_source", "auto_title")
                    if key not in next_config
                ]
                if messages is None:
                    keep += [
                        key
                        for key in (SUMMARY_VISIBLE_COUNT_KEY, SUMMARY_LAST_MESSAGE_KEY)
                        if key not in next_config
                    ]
                _replace_config(session, chat_id, next_config, keep)

            if messages is not None:
                chat.messages = messages
                _set_config_keys(session, chat_id, msg_summary)
                should_update_timestamp = True

            if context_usage is not None:
                chat.context_usage = context_usage
                flag_modified(chat, "context_usage")

            if agent_state is not None:
                chat.agent_state = agent_state
                should_update_timestamp = True

            if working_directory is not None:
                chat.working_directory = working_directory

            if updated_at is not None:
                chat.updated_at = updated_at
            elif should_update_timestamp:
                chat.updated_at = datetime.now()

            session.add(chat)
            if messages is not None and reindex:
                self._reindex_in_session(session, chat_id, messages, wanted=wanted_fts)
            self.commit_chat_changes(session, [chat_id])
        return True

    def append_chat_message(self, chat_id: str, message: Dict[str, Any]) -> bool:
        """Append one display message to a chat."""
        holder = _chat_append_lock(self, chat_id)
        with holder.lock:
            self._settle_chat_log(chat_id)
            with self._session() as session:
                chat = self._load_chat(session, chat_id, state=False)
                if not chat:
                    return False

                messages = list(chat.messages or [])
                messages.append(message)
                chat.messages = messages
                _set_config_keys(session, chat_id, _message_summary(messages))
                chat.updated_at = datetime.now()
                session.add(chat)
                self._reindex_in_session(session, chat_id, messages)
                self.commit_chat_changes(session, [chat_id])
            return True

    def merge_streamed_display_message(
        self, chat_id: str, message: Dict[str, Any]
    ) -> bool:
        """Upsert one run's assistant row, as the turn's own write would."""
        from suzent.core.display_log import merge_streamed_message

        holder = _chat_append_lock(self, chat_id)
        with holder.lock:
            self._settle_chat_log(chat_id)
            with self._session() as session:
                chat = self._load_chat(session, chat_id, state=False)
                if not chat:
                    return False

                messages = merge_streamed_message(list(chat.messages or []), message)
                chat.messages = messages
                _set_config_keys(session, chat_id, _message_summary(messages))
                chat.updated_at = datetime.now()
                session.add(chat)
                self._reindex_in_session(session, chat_id, messages)
                self.commit_chat_changes(session, [chat_id])
            return True

    def append_voice_log(
        self, chat_id: str, entries: List[Dict[str, Any]], limit: int = 1000
    ) -> bool:
        """Append realtime voice transcript rows, replacing rows with the same id."""
        if not entries:
            return True
        with self._session() as session:
            chat = session.get(ChatModel, chat_id)
            if not chat:
                return False
            log = [row for row in (chat.voice_log or []) if isinstance(row, dict)]
            index = {row.get("id"): i for i, row in enumerate(log)}
            for entry in entries:
                position = index.get(entry.get("id"))
                if position is None:
                    index[entry.get("id")] = len(log)
                    log.append(dict(entry))
                else:
                    log[position] = dict(entry)
            chat.voice_log = log[-limit:]
            session.add(chat)
            session.commit()
        return True

    def append_chat_message_once(
        self, chat_id: str, message: Dict[str, Any], client_message_id: str
    ) -> str:
        """Append a client-authored message once, returning its claim status."""
        holder = _chat_append_lock(self, chat_id)
        with holder.lock:
            self._settle_chat_log(chat_id)
            with self._session() as session:
                chat = self._load_chat(session, chat_id, state=False)
                if not chat:
                    return "missing"

                messages = list(chat.messages or [])
                if any(
                    isinstance(item, dict)
                    and item.get("_client_message_id") == client_message_id
                    for item in messages
                ):
                    return "duplicate"

                entry = dict(message)
                entry["_client_message_id"] = client_message_id
                messages.append(entry)
                chat.messages = messages
                _set_config_keys(session, chat_id, _message_summary(messages))
                chat.updated_at = datetime.now()
                session.add(chat)
                self._reindex_in_session(session, chat_id, messages)
                self.commit_chat_changes(session, [chat_id])
            return "created"

    def has_client_message(self, chat_id: str, client_message_id: str) -> bool:
        """Return whether a chat already contains a mobile send receipt."""
        with self._session() as session:
            chat = self._load_chat(session, chat_id, state=False)
            if not chat:
                return False
            return any(
                isinstance(item, dict)
                and item.get("_client_message_id") == client_message_id
                for item in (chat.messages or [])
            )

    def rewrite_chat_messages(
        self,
        chat_id: str,
        messages: List[Dict[str, Any]],
        agent_state: Any = _UNSET,
        turn_count_delta: int = 0,
        expected_revision: Optional[int] = None,
    ) -> bool:
        """Replace a chat's full message list, keeping derived state consistent.

        Unlike a raw ``chat.messages = ...`` assignment, this refreshes the sidebar
        summary (visible count + preview) and the FTS index so they never go stale —
        which is exactly what rollback paths (retry, heartbeat) previously skipped.

        Args:
            agent_state: When supplied, restored as-is — including ``None``, which is a
                legitimate value for a checkpoint taken before any state was serialized
                (e.g. the first turn). Omit it (the ``_UNSET`` default) to leave the
                stored state untouched, as the heartbeat rollback does.
            turn_count_delta: Added to ``turn_count`` (e.g. -1 for a heartbeat rollback).
        """
        self._settle_chat_log(chat_id)
        with self._session() as session:
            if agent_state is not _UNSET:
                claim = update(ChatModel).where(ChatModel.id == chat_id)
                if expected_revision is not None:
                    claim = claim.where(ChatModel.state_revision == expected_revision)
                result = session.execute(
                    claim.values(state_revision=ChatModel.state_revision + 1)
                )
                if result.rowcount != 1:
                    return False
            chat = session.get(ChatModel, chat_id)
            if not chat:
                return False

            chat.messages = messages
            _set_config_keys(session, chat_id, _message_summary(messages))
            flag_modified(chat, "messages")
            if agent_state is not _UNSET:
                chat.agent_state = agent_state
            if turn_count_delta:
                chat.turn_count = max(0, (chat.turn_count or 0) + turn_count_delta)
            self._reindex_in_session(session, chat_id, messages)
            session.add(chat)
            self.commit_chat_changes(session, [chat_id])
        return True

    def merge_chat_config(
        self,
        chat_id: str,
        updates: Dict[str, Any],
        *,
        updated_at: Optional[datetime] = None,
    ) -> bool:
        """Atomically merge top-level keys into a chat's config.

        Use this instead of ``update_chat(config=...)`` when only specific keys
        change, so concurrent writers to *other* config keys (e.g. one writing
        ``tool_approval_policy`` while another writes ``_pending_approvals``) don't
        clobber each other via a full-config replace.

        Like ``update_chat(config=...)``, config-only merges preserve ``chat.updated_at``
        unless an explicit ``updated_at`` is supplied.
        """
        self._settle_chat_log(chat_id, fold=False)
        with self._session() as session:
            chat = session.get(ChatModel, chat_id)
            if not chat:
                return False

            _set_config_keys(session, chat_id, updates)
            if updated_at is not None:
                chat.updated_at = updated_at
            session.add(chat)
            self.commit_chat_changes(session, [chat_id])
        return True

    def commit_snapshot_state(
        self,
        chat_id: str,
        agent_state: bytes | DumpedState,
        append_display_messages: Optional[List[Dict[str, Any]]] = None,
        draft_run_id: Optional[str] = None,
        streamed_message: Optional[dict[str, Any]] = None,
        expected_revision: Optional[int] = None,
    ) -> Optional[int]:
        """Commit fast snapshot state and increment revision atomically.

        *append_display_messages* are display rows that must become durable at
        the same instant as the history they describe. A reminder-only turn is
        the case that needs it: its provenance cannot be reconstructed later,
        because the reminder block stops being authenticatable once the process
        restarts. Writing those rows separately loses the race — either the
        process exits between the two writes, or a stale finalizer replaces
        `messages` wholesale afterwards. Inside this transaction, the row and
        the revision advance together, so a finalizer holding an older revision
        can no longer overwrite them.

        Returns:
            The new revision, or None if the chat is missing or the expected
            revision no longer matches.
        """
        now = datetime.now()
        self._settle_chat_log(chat_id)
        if append_display_messages:
            self.chat_log.pre_externalize(append_display_messages)
        if streamed_message is not None:
            self.chat_log.pre_externalize(streamed_message)
        if isinstance(agent_state, DumpedState) and agent_state.history:
            self.chat_log.pre_externalize(agent_state.history[-4:])
        with self._session() as session:
            if expected_revision is not None:
                claimed = session.execute(
                    update(ChatModel)
                    .where(
                        ChatModel.id == chat_id,
                        ChatModel.state_revision == expected_revision,
                    )
                    .values(state_revision=ChatModel.state_revision)
                )
                if claimed.rowcount != 1:
                    return None
            chat = self._load_chat(session, chat_id, state=False)
            if not chat:
                _postprocess_metrics.snapshot_failed += 1
                return None

            appended_messages: Optional[List[Dict[str, Any]]] = None
            if append_display_messages:
                existing = list(chat.messages or [])
                added = [
                    row
                    for row in append_display_messages
                    if row and row not in existing
                ]
                if added:
                    # Before any trailing assistant rows, not at the end. By the
                    # time this runs, streaming has already flushed the turn's
                    # draft as the last stored message, so appending would order
                    # the trigger after the answer it prompted — and in the exact
                    # recovery case this exists for, that ordering is what the
                    # reloaded transcript keeps.
                    # Step over the trailing row only when it is *this* run's
                    # streaming draft. A plain role check is not enough: a run
                    # cancelled or failed before emitting any draft leaves the
                    # previous turn's answer last, and inserting ahead of that
                    # corrupts the chronology this placement exists to fix. The
                    # draft records the run that wrote it, so ask rather than
                    # infer from position.
                    cut = len(existing)
                    if cut and _is_draft_of_run(existing[cut - 1], draft_run_id):
                        cut -= 1
                    appended_messages = existing[:cut] + added + existing[cut:]

            if streamed_message is not None:
                from suzent.core.display_log import merge_streamed_message

                base_messages = (
                    appended_messages
                    if appended_messages is not None
                    else list(chat.messages or [])
                )
                appended_messages = merge_streamed_message(
                    base_messages, streamed_message
                )

            # Compute derived summary and FTS payloads BEFORE the first UPDATE
            # acquires the process-wide SQLite write lock.
            if appended_messages is not None:
                msg_summary = _message_summary(appended_messages)
                wanted_fts = (
                    self._prepare_fts_rows(appended_messages)
                    if self.fts_available()
                    else None
                )
                chat.messages = appended_messages
                flag_modified(chat, "messages")
                _set_config_keys(session, chat_id, msg_summary)
            else:
                wanted_fts = None

            next_revision = (chat.state_revision or 0) + 1
            chat.agent_state = agent_state
            chat.state_revision = next_revision
            chat.state_stage = "snapshot"
            chat.state_updated_at = now
            chat.updated_at = now

            session.add(chat)
            if appended_messages is not None:
                self._reindex_in_session(
                    session, chat_id, appended_messages, wanted=wanted_fts
                )
            self.commit_chat_changes(session, [chat_id])
        _postprocess_metrics.snapshot_committed += 1
        return next_revision

    def append_display_rows(self, chat_id: str, rows: List[Dict[str, Any]]) -> bool:
        """Append rows the display log needs now, and advance the revision.

        For a turn's opening rows written before the turn ends. Advancing the
        revision in the same transaction stops the previous turn's finalizer,
        still holding the older revision, from replacing ``messages`` and
        deleting them. Rows already at the tail are skipped.

        Returns:
            True when the chat exists.
        """
        self._settle_chat_log(chat_id)
        self.chat_log.pre_externalize(rows)
        with self._session() as session:
            chat = self._load_chat(session, chat_id, state=False)
            if not chat:
                return False
            existing = list(chat.messages or [])
            added = [row for row in rows if row not in existing[-len(rows) :]]
            if not added:
                return True
            messages = existing + added
            msg_summary = _message_summary(messages)
            wanted_fts = (
                self._prepare_fts_rows(messages) if self.fts_available() else None
            )
            chat.messages = messages
            flag_modified(chat, "messages")
            _set_config_keys(session, chat_id, msg_summary)
            chat.state_revision = (chat.state_revision or 0) + 1
            chat.updated_at = datetime.now()
            session.add(chat)
            self._reindex_in_session(session, chat_id, messages, wanted=wanted_fts)
            self.commit_chat_changes(session, [chat_id])
        return True

    def finalize_state_if_revision_matches(
        self,
        chat_id: str,
        expected_revision: int,
        agent_state: bytes | DumpedState,
        messages: Optional[List[Dict[str, Any]]] = None,
        update_lifecycle: bool = True,
        count_unread: bool = True,
    ) -> bool:
        """Finalize chat state only when revision matches expected value.

        ``count_unread`` is False for a turn that reported nothing, which must
        not light up the unread badge.

        Returns:
            True when finalized commit succeeds, False when stale/not found.
        """
        now = datetime.now()
        self._settle_chat_log(chat_id)
        msg_summary = _message_summary(messages) if messages is not None else None
        wanted_fts = (
            self._prepare_fts_rows(messages)
            if messages is not None and self.fts_available()
            else None
        )
        if messages is not None:
            self.chat_log.pre_externalize(messages[-4:])
        if isinstance(agent_state, DumpedState) and agent_state.history:
            self.chat_log.pre_externalize(agent_state.history[-4:])
        with self._session() as session:
            # Claim the revision before reading so replay cannot race finalization.
            result = session.execute(
                update(ChatModel)
                .where(
                    ChatModel.id == chat_id,
                    ChatModel.state_revision == expected_revision,
                )
                .values(state_revision=expected_revision)
            )
            if result.rowcount != 1:
                return False
            chat = session.get(ChatModel, chat_id)
            if not chat:
                return False

            current_revision = chat.state_revision or 0
            if current_revision != expected_revision:
                return False

            chat.agent_state = agent_state
            if messages is not None:
                chat.messages = messages
                _set_config_keys(session, chat_id, msg_summary)
                self._reindex_in_session(session, chat_id, messages, wanted=wanted_fts)
            chat.finalized_revision = expected_revision
            chat.state_stage = "finalized"
            chat.state_updated_at = now
            chat.updated_at = now

            if update_lifecycle:
                chat.last_active_at = now
                chat.turn_count = (chat.turn_count or 0) + 1
            if update_lifecycle and count_unread:
                session.execute(
                    text(
                        "UPDATE chats SET config = json_set("
                        f"{_STORED_CONFIG_SQL}, '$.unread_count', "
                        "COALESCE(json_extract(config, '$.unread_count'), 0) + 1"
                        ") WHERE id = :chat_id"
                    ),
                    {"chat_id": chat_id},
                )

            session.add(chat)
            self.commit_chat_changes(session, [chat_id])
        return True

    def delete_chat(self, chat_id: str, cascade_subagents: bool = False) -> bool:
        """Delete a chat by ID. Optionally cascade-delete subagent children."""
        with self._session() as session:
            chat = session.get(ChatModel, chat_id)
            if not chat:
                return False

            deleted_ids = [chat_id]
            if cascade_subagents:
                deleted_ids += self.get_subagent_chat_ids_for_parent_chat(chat_id)

            self._delete_chat_rows(session, deleted_ids)
            self.commit_chat_changes(session, deleted_ids)
        try:
            from suzent.core.sent_snapshots import (
                default_snapshot_root,
                release_chat_snapshots,
            )

            release_chat_snapshots(
                deleted_ids, root=default_snapshot_root(self.chat_log.root)
            )
        except Exception as exc:
            logger.warning(
                "Failed to release sent snapshots for deleted chats {}: {}",
                deleted_ids,
                exc,
            )
        return True

    def _delete_chat_rows(self, session: Session, chat_ids: List[str]) -> None:
        """Delete chats with their suggestions, status, recall and search rows, uncommitted."""
        for chat_id in chat_ids:
            chat = session.get(ChatModel, chat_id)
            if chat is not None:
                session.delete(chat)
            self._remove_from_fts_in_session(session, chat_id)
        session.exec(
            delete(InputSuggestionModel).where(
                col(InputSuggestionModel.chat_id).in_(chat_ids)
            )
        )
        session.exec(
            delete(ChatStatusModel).where(col(ChatStatusModel.chat_id).in_(chat_ids))
        )
        session.exec(
            delete(TodoItemModel).where(col(TodoItemModel.chat_id).in_(chat_ids))
        )
        session.exec(
            delete(MemoryRecallModel).where(
                col(MemoryRecallModel.chat_id).in_(chat_ids)
            )
        )
        session.exec(
            delete(PreparedSummaryModel).where(
                col(PreparedSummaryModel.chat_id).in_(chat_ids)
            )
        )

    def _reindex_in_session(
        self,
        session,
        chat_id: str,
        messages,
        *,
        wanted: Optional[Dict[int, tuple[str, str, str]]] = None,
    ) -> None:
        """Reindex a chat's FTS rows inside an open SQLModel session/transaction.

        Runs on the session's SQLAlchemy Connection so it shares the chat write's
        transaction. No-op (logged) if FTS is unavailable — search must never break
        a chat write.
        """
        try:
            if not self.fts_available():
                return
            self._reindex_chat_fts(
                session.connection(), chat_id, messages or [], wanted=wanted
            )
        except Exception as exc:
            from suzent.logger import get_logger

            get_logger(__name__).warning(
                "Inline FTS reindex failed for chat {}: {}", chat_id, exc
            )

    def _search_fts_ids(self, search):
        """Return FTS-matched chat ids for a chat-list search, or None to use LIKE.

        None means the FTS ``MATCH`` can't serve the query (no search term, or
        shorter than a trigram); callers then scan the indexed text with LIKE
        (e.g. 2-char CJK substrings). Without the index, ``[]``: titles only.
        """
        if not search:
            return None
        if not self.fts_available():
            # Message text lives in the logs and the search index; without the
            # index, only titles can be searched.
            return []
        return self.fts_match_chat_ids(search)

    def _remove_from_fts_in_session(self, session, chat_id: str) -> None:
        """Delete a chat's FTS rows inside an open session/transaction."""
        try:
            if not self.fts_available():
                return
            from suzent.database.search import delete_chat_fts_rows

            delete_chat_fts_rows(session.connection(), chat_id)
        except Exception as exc:
            from suzent.logger import get_logger

            get_logger(__name__).warning(
                "Inline FTS delete failed for chat {}: {}", chat_id, exc
            )

    def set_last_result_at(self, chat_id: str) -> None:
        """Mark that a background executor just completed a turn for this chat."""
        with self._session() as session:
            chat = session.get(ChatModel, chat_id)
            if chat:
                chat.last_result_at = datetime.now(timezone.utc)
                session.add(chat)
                session.commit()

    def mark_chat_read(self, chat_id: str) -> None:
        """Reset unread count to zero when the user views a chat."""
        # The desktop acknowledges every selection. A redundant write can scan
        # the entire transcript under SQLite's writer lock, even with a warm UI.
        config = self.get_chat_config(chat_id)
        if not config or not config.get("unread_count"):
            return
        self._settle_chat_log(chat_id, fold=False)
        with self._session() as session:
            chat = session.get(ChatModel, chat_id)
            if not chat:
                return
            _set_config_keys(session, chat_id, {"unread_count": 0})
            self.commit_chat_changes(session, [chat_id])

    def get_chat_projects(
        self, chat_ids: list[str]
    ) -> dict[str, tuple[str | None, str | None]]:
        """Read navigation metadata only for already-authorized conversations."""
        if not chat_ids:
            return {}
        with self._session() as session:
            rows = session.exec(
                select(ChatModel.id, ChatModel.project_id, ProjectModel.name)
                .outerjoin(ProjectModel, ChatModel.project_id == ProjectModel.id)
                .where(ChatModel.id.in_(chat_ids))
            ).all()
            return {row[0]: (row[1], row[2]) for row in rows}

    def get_pinned_chat_ids(self, chat_ids: list[str]) -> set[str]:
        if not chat_ids:
            return set()
        with self._session() as session:
            statement = select(ChatModel.id).where(
                ChatModel.id.in_(chat_ids), ChatModel.pinned
            )
            return set(session.exec(statement).all())

    def mobile_chat_page(
        self,
        chat_ids: list[str] | None,
        *,
        kind: str = "recent",
        value: str = "",
        offset: int = 0,
        limit: int = 30,
    ) -> tuple[list[tuple[str, str]], int]:
        """Page authorized navigation columns without reading conversation bodies."""
        with self._session() as session:
            statement = select(
                ChatModel.id,
                ChatModel.title,
                ChatModel.config,
                ChatModel.project_id,
                ChatModel.pinned,
                ChatModel.updated_at,
            ).where(ChatModel.archived.is_(False), ChatModel.id != "focal-suzent")
            if chat_ids is not None:
                statement = statement.where(ChatModel.id.in_(chat_ids))
            else:
                statement = _apply_chat_filters(statement, None, None, None)
            if kind == "search":
                statement = statement.where(
                    ChatModel.title.icontains(value, autoescape=True)
                )
            elif kind != "status":
                platform = func.json_extract(ChatModel.config, "$.platform")
                statement = statement.where(or_(platform.is_(None), platform != "cron"))
                statement = statement.where(ChatModel.pinned == (kind == "pinned"))
                if kind == "project":
                    statement = statement.where(ChatModel.project_id == value)
            total = session.exec(
                select(func.count()).select_from(statement.subquery())
            ).one()
            rows = session.exec(
                statement.order_by(ChatModel.updated_at.desc(), ChatModel.id.desc())
                .offset(offset)
                .limit(limit)
            ).all()
            if kind == "status" or not rows:
                return [(row[0], row[1]) for row in rows], total
            expanded = self._expand_mobile_page_trees(
                session, rows, chat_ids, kind=kind
            )
            return [(row[0], row[1]) for row in expanded], total

    def _expand_mobile_page_trees(
        self,
        session: Any,
        primary_rows: list[Any],
        chat_ids: list[str] | None,
        *,
        kind: str,
        max_extra: int = 200,
    ) -> list[Any]:
        """Pull in missing ancestors and descendants so paged mobile trees stay intact."""

        def parent_ref(row: Any) -> tuple[str, str] | None:
            cfg = row[2] or {}
            if str(cfg.get("platform") or "").lower() == "subagent":
                parent = cfg.get("parent_chat_id")
                return (str(parent), "subagent") if parent else None
            if source := cfg.get("forked_from_chat_id"):
                return (str(source), "fork")
            return None

        def fork_projects_compatible(child: Any, parent: Any) -> bool:
            return child[3] is None or parent[3] is None or child[3] == parent[3]

        def base_query() -> Any:
            stmt = select(
                ChatModel.id,
                ChatModel.title,
                ChatModel.config,
                ChatModel.project_id,
                ChatModel.pinned,
                ChatModel.updated_at,
            ).where(ChatModel.archived.is_(False), ChatModel.id != "focal-suzent")
            if chat_ids is not None:
                stmt = stmt.where(ChatModel.id.in_(chat_ids))
            else:
                stmt = _apply_chat_filters(stmt, None, None, None)
            if kind != "search":
                platform = func.json_extract(ChatModel.config, "$.platform")
                stmt = stmt.where(or_(platform.is_(None), platform != "cron"))
            return stmt

        known: dict[str, Any] = {row[0]: row for row in primary_rows}
        extra_budget = max_extra

        # 1. Walk upward so children on this page keep their parent chain.
        upward_pool: dict[str, Any] = dict(known)
        parent_edges: dict[str, str] = {}
        frontier: list[Any] = list(primary_rows)
        for _ in range(16):
            if extra_budget <= 0 or not frontier:
                break
            wanted: dict[str, list[tuple[Any, str]]] = {}
            for node in frontier:
                ref = parent_ref(node)
                if not ref:
                    continue
                parent_id, rel = ref
                if parent_id == node[0]:
                    continue
                if parent_id in upward_pool:
                    parent_row = upward_pool[parent_id]
                    if rel == "subagent" or fork_projects_compatible(node, parent_row):
                        parent_edges[node[0]] = parent_id
                    continue
                wanted.setdefault(parent_id, []).append((node, rel))
            if not wanted:
                break
            fetched = session.exec(
                base_query().where(ChatModel.id.in_(list(wanted.keys())))
            ).all()
            next_frontier: list[Any] = []
            for parent_row in fetched:
                pid = parent_row[0]
                accepted = False
                for child_row, rel in wanted.get(pid, []):
                    if rel == "subagent" or fork_projects_compatible(
                        child_row, parent_row
                    ):
                        parent_edges[child_row[0]] = pid
                        accepted = True
                if accepted and pid not in upward_pool and extra_budget > 0:
                    upward_pool[pid] = parent_row
                    extra_budget -= 1
                    next_frontier.append(parent_row)
            frontier = next_frontier

        if kind == "pinned":
            # Only pull unpinned intermediate ancestors that connect to a pinned ancestor.
            primary_ids = {row[0] for row in primary_rows}
            for cid in primary_ids:
                chain: list[str] = []
                curr = parent_edges.get(cid)
                seen = {cid}
                while curr and curr not in seen:
                    seen.add(curr)
                    row = upward_pool.get(curr)
                    if row is None:
                        break
                    chain.append(curr)
                    if row[4]:  # pinned
                        for ancestor_id in chain:
                            known[ancestor_id] = upward_pool[ancestor_id]
                        break
                    curr = parent_edges.get(curr)
        else:
            known = upward_pool

        # 2. Walk downward so parents on this page include their full subtrees.
        if kind in ("recent", "pinned", "project"):
            down_frontier = list(known.keys())
            extra_budget = max(0, max_extra - (len(known) - len(primary_rows)))
            for _ in range(16):
                if extra_budget <= 0 or not down_frontier:
                    break
                parent_col = func.json_extract(ChatModel.config, "$.parent_chat_id")
                fork_col = func.json_extract(ChatModel.config, "$.forked_from_chat_id")
                fetched = session.exec(
                    base_query().where(
                        or_(
                            parent_col.in_(down_frontier),
                            fork_col.in_(down_frontier),
                        )
                    )
                ).all()
                frontier_set = set(down_frontier)
                next_down: list[str] = []
                for child_row in fetched:
                    cid = child_row[0]
                    if cid in known:
                        continue
                    ref = parent_ref(child_row)
                    if not ref:
                        continue
                    pid, rel = ref
                    if pid not in frontier_set or pid == cid:
                        continue
                    parent_row = known.get(pid)
                    if parent_row is None:
                        continue
                    if rel == "fork" and not fork_projects_compatible(
                        child_row, parent_row
                    ):
                        continue
                    if extra_budget <= 0:
                        break
                    known[cid] = child_row
                    extra_budget -= 1
                    next_down.append(cid)
                down_frontier = next_down

        if len(known) == len(primary_rows):
            return primary_rows

        def sort_key(row: Any) -> tuple[datetime, str]:
            ts = row[5]
            if ts is None:
                ts = datetime.min.replace(tzinfo=timezone.utc)
            elif ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            return (ts, row[0])

        return sorted(known.values(), key=sort_key, reverse=True)

    def mobile_project_counts(self, chat_ids: list[str] | None) -> dict[str, int]:
        with self._session() as session:
            platform = func.json_extract(ChatModel.config, "$.platform")
            statement = select(ChatModel.project_id, func.count()).where(
                ChatModel.archived.is_(False),
                ChatModel.id != "focal-suzent",
                ChatModel.pinned.is_(False),
                or_(platform.is_(None), platform != "cron"),
            )
            if chat_ids is not None:
                statement = statement.where(ChatModel.id.in_(chat_ids))
            else:
                statement = _apply_chat_filters(statement, None, None, None)
            return {
                project: count
                for project, count in session.exec(
                    statement.group_by(ChatModel.project_id)
                ).all()
                if project is not None
            }

    def list_chat_titles(
        self, chat_ids: list[str] | None = None, limit: int = 1000
    ) -> list[tuple[str, str]]:
        """Read a scoped title index without loading transcripts or checkpoints."""
        if chat_ids == []:
            return []
        with self._session() as session:
            statement = select(ChatModel.id, ChatModel.title).where(
                ChatModel.archived.is_(False)
            )
            if chat_ids is not None:
                statement = statement.where(ChatModel.id.in_(chat_ids))
            else:
                statement = _apply_chat_filters(statement, None, None, None)
            statement = statement.order_by(ChatModel.updated_at.desc()).limit(limit)
            return [(row[0], row[1]) for row in session.exec(statement).all()]

    def chat_headlines(
        self, chat_ids: list[str]
    ) -> dict[str, tuple[str, datetime, dict[str, Any]]]:
        """``id -> (title, updated_at, config)`` without loading transcripts or state."""
        if not chat_ids:
            return {}
        with self._session() as session:
            statement = select(
                ChatModel.id, ChatModel.title, ChatModel.updated_at, ChatModel.config
            ).where(ChatModel.id.in_(chat_ids))
            return {
                row[0]: (row[1], row[2], row[3] or {})
                for row in session.exec(statement).all()
            }

    def list_chat_revisions(
        self, project_ids: list[str]
    ) -> list[tuple[str, str, str, int | None]]:
        """``(id, title, project_id, log_seq)`` for unarchived chats in *project_ids*.

        ``log_seq`` advances with every committed change to the chat, so callers
        can tell which transcripts changed without reading them. It is ``None``
        for a chat without a log index.
        """
        if not project_ids:
            return []
        with self._session() as session:
            statement = (
                select(
                    ChatModel.id,
                    ChatModel.title,
                    ChatModel.project_id,
                    ChatLogPositionModel.seq,
                )
                .join(
                    ChatLogPositionModel,
                    ChatLogPositionModel.chat_id == ChatModel.id,
                    isouter=True,
                )
                .where(
                    ChatModel.archived.is_(False), ChatModel.project_id.in_(project_ids)
                )
            )
            return [
                (row[0], row[1], row[2], row[3])
                for row in session.exec(statement).all()
            ]

    def chat_messages(self, chat_ids: list[str]) -> dict[str, list]:
        """``id -> messages`` for *chat_ids*, without agent state."""
        if not chat_ids:
            return {}
        with self._session() as session:
            statement = select(ChatModel.id, ChatModel.messages).where(
                ChatModel.id.in_(chat_ids)
            )
            rows = session.exec(statement).all()
        found: dict[str, list] = {}
        for chat_id, stored in rows:
            with self.chat_log.lock(chat_id):
                messages, _ = self.chat_log.logged_messages(chat_id)
                found[chat_id] = (
                    self.chat_log.resolve_media(messages)
                    if messages is not None
                    else stored or []
                )
        return found

    def project_chat_ids(self, project_ids: list[str]) -> dict[str, str]:
        """One chat id per project in *project_ids*, archived chats included."""
        if not project_ids:
            return {}
        with self._session() as session:
            statement = select(ChatModel.project_id, ChatModel.id).where(
                ChatModel.project_id.in_(project_ids)
            )
            return {
                project_id: chat_id
                for project_id, chat_id in session.exec(statement).all()
            }

    def get_chat_navigation(
        self, chat_ids: list[str]
    ) -> dict[str, dict[str, str | int | None]]:
        if not chat_ids:
            return {}
        with self._session() as session:
            statement = select(
                ChatModel.id, ChatModel.config, ChatModel.updated_at
            ).where(ChatModel.id.in_(chat_ids))
            result: dict[str, dict[str, str | int | None]] = {}
            missing_fork_sources: set[str] = set()
            for chat_id, config, updated_at in session.exec(statement).all():
                cfg = config or {}
                if updated_at is not None and updated_at.tzinfo is None:
                    updated_at = updated_at.replace(tzinfo=timezone.utc)
                entry: dict[str, str | int | None] = {
                    "platform": cfg.get("platform"),
                    "parentChatId": cfg.get("parent_chat_id"),
                    "unreadCount": int(cfg.get("unread_count") or 0),
                    "updatedAt": updated_at.isoformat() if updated_at else None,
                }
                if last_message := cfg.get(SUMMARY_LAST_MESSAGE_KEY):
                    entry["lastMessage"] = last_message
                if str(cfg.get("runtime", "native")).lower() == "acp":
                    entry["runtime"] = "acp"
                    if acp_name := cfg.get("acp_agent_name") or cfg.get("acp_agent_id"):
                        entry["acpAgentName"] = str(acp_name)
                if source := cfg.get("forked_from_chat_id"):
                    entry["forkedFromChatId"] = source
                    if source_title := cfg.get("forked_from_chat_title"):
                        entry["forkedFromChatTitle"] = source_title
                    else:
                        missing_fork_sources.add(source)
                result[chat_id] = entry
            if missing_fork_sources:
                source_titles = {
                    row[0]: row[1]
                    for row in session.exec(
                        select(ChatModel.id, ChatModel.title).where(
                            ChatModel.id.in_(missing_fork_sources)
                        )
                    ).all()
                    if row[1]
                }
                for entry in result.values():
                    source = entry.get("forkedFromChatId")
                    if (
                        isinstance(source, str)
                        and not entry.get("forkedFromChatTitle")
                        and source in source_titles
                    ):
                        entry["forkedFromChatTitle"] = source_titles[source]
            return result

    def get_chat_summary(self, chat_id: str) -> Optional[ChatSummaryModel]:
        """Return a single chat's summary model without loading messages or state."""
        summary, _ = self._load_chat_summary_and_config(chat_id)
        return summary

    def _load_chat_summary_and_config(
        self, chat_id: str
    ) -> tuple[Optional[ChatSummaryModel], Optional[Dict[str, Any]]]:
        """Return ``(ChatSummaryModel, config)`` for *chat_id* without loading state."""
        with self._session() as session:
            row = session.exec(
                select(
                    ChatModel.id,
                    ChatModel.title,
                    ChatModel.created_at,
                    ChatModel.updated_at,
                    ChatModel.config,
                    ChatModel.last_result_at,
                    ChatModel.project_id,
                    ChatModel.pinned,
                    ChatModel.archived,
                ).where(ChatModel.id == chat_id)
            ).first()
            if row is None:
                return None, None
            (
                row_id,
                title,
                created_at,
                updated_at,
                config,
                last_result_at,
                row_project_id,
                row_pinned,
                row_archived,
            ) = row
            config = dict(config or {})
            visible_count = config.get(SUMMARY_VISIBLE_COUNT_KEY)
            last_message = config.get(SUMMARY_LAST_MESSAGE_KEY)
            if visible_count is None or SUMMARY_LAST_MESSAGE_KEY not in config:
                chat = self._load_chat(session, row_id, state=False)
                messages = chat.messages if chat else []
                visible_count, last_message = _summarize_messages(messages)
                if chat:
                    summary_updates = _message_summary(messages)
                    _set_config_keys(session, row_id, summary_updates)
                    config.update(summary_updates)
                    self.commit_chat_changes(session, [row_id])

            project = (
                session.get(ProjectModel, row_project_id) if row_project_id else None
            )
            summary = _build_chat_summary_model(
                chat_id=row_id,
                title=title,
                created_at=created_at,
                updated_at=updated_at,
                config=config,
                last_result_at=last_result_at,
                row_project_id=row_project_id,
                row_pinned=row_pinned,
                row_archived=row_archived,
                project=project,
                visible_count=visible_count,
                last_message=last_message,
            )
            return summary, config

    def list_chats(
        self,
        limit: int | None = 50,
        offset: int = 0,
        search: str = None,
        platform: str = None,
        project_id: str = None,
        pinned: bool | None = None,
        archived: bool | None = None,
    ) -> List[ChatSummaryModel]:
        """List chat summaries ordered by last updated.

        Args:
            project_id: Optional filter — only return chats in this project.
            archived: ``False`` hides archived chats, ``True`` lists only them,
                ``None`` lists both.
            platform: Optional ``"social"`` / ``"personal"`` filter on the legacy
                ``config.platform`` field. Retained for backward compatibility;
                new code should prefer ``project_id``.
        """
        with self._session() as session:
            statement = (
                select(
                    ChatModel.id,
                    ChatModel.title,
                    ChatModel.created_at,
                    ChatModel.updated_at,
                    ChatModel.config,
                    ChatModel.last_result_at,
                    ChatModel.project_id,
                    ChatModel.pinned,
                    ChatModel.archived,
                )
                .order_by(ChatModel.updated_at.desc())
                .offset(offset)
                .limit(limit)
            )

            if pinned is not None:
                statement = statement.where(ChatModel.pinned == pinned)

            statement = _apply_chat_filters(
                statement,
                search,
                platform,
                project_id,
                self._search_fts_ids(search),
                archived,
            )

            # Build a slug/name lookup so each summary row can carry project info
            # without a per-row query.
            project_lookup: Dict[str, ProjectModel] = {
                p.id: p for p in session.exec(select(ProjectModel)).all()
            }

            results = []
            backfilled_ids: List[str] = []

            for row in session.exec(statement).all():
                (
                    chat_id,
                    title,
                    created_at,
                    updated_at,
                    config,
                    last_result_at,
                    row_project_id,
                    row_pinned,
                    row_archived,
                ) = row
                config = config or {}
                visible_count = config.get(SUMMARY_VISIBLE_COUNT_KEY)
                last_message = config.get(SUMMARY_LAST_MESSAGE_KEY)
                if visible_count is None or SUMMARY_LAST_MESSAGE_KEY not in config:
                    chat = self._load_chat(session, chat_id, state=False)
                    messages = chat.messages if chat else []
                    visible_count, last_message = _summarize_messages(messages)
                    if chat:
                        _set_config_keys(session, chat_id, _message_summary(messages))
                        backfilled_ids.append(chat_id)

                project = project_lookup.get(row_project_id) if row_project_id else None
                results.append(
                    _build_chat_summary_model(
                        chat_id=chat_id,
                        title=title,
                        created_at=created_at,
                        updated_at=updated_at,
                        config=config,
                        last_result_at=last_result_at,
                        row_project_id=row_project_id,
                        row_pinned=row_pinned,
                        row_archived=row_archived,
                        project=project,
                        visible_count=visible_count,
                        last_message=last_message,
                    )
                )

            if backfilled_ids:
                self.commit_chat_changes(session, backfilled_ids)

            return results

    def list_chats_by_config(
        self, key: str, value: Any, limit: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        """Return ``{id, title, config}`` for chats whose ``config[key] == value``.

        Projects only the columns needed, so callers filtering on a config flag
        don't pull every chat's ``messages`` and ``agent_state`` blobs.
        """
        with self._session() as session:
            statement = (
                select(ChatModel.id, ChatModel.title, ChatModel.config)
                .where(ChatModel.config[key].as_string() == str(value))
                .order_by(ChatModel.updated_at.desc())
            )
            if limit is not None:
                statement = statement.limit(limit)
            return [
                {"id": row[0], "title": row[1], "config": row[2] or {}}
                for row in session.exec(statement).all()
            ]

    def get_chat_count(
        self,
        search: str = None,
        platform: str = None,
        project_id: str = None,
        archived: bool | None = None,
    ) -> int:
        """Get total number of chats."""
        with self._session() as session:
            statement = select(func.count()).select_from(ChatModel)
            statement = _apply_chat_filters(
                statement,
                search,
                platform,
                project_id,
                self._search_fts_ids(search),
                archived,
            )
            return session.exec(statement).one()

    def get_chat_kind_counts(
        self,
        search: str = None,
        platform: str = None,
        project_id: str = None,
        archived: bool | None = None,
    ) -> Dict[str, int]:
        """Get chat totals for the sidebar kind tabs."""
        fts_ids = self._search_fts_ids(search)

        def count(extra_filter=None) -> int:
            statement = select(func.count()).select_from(ChatModel)
            statement = _apply_chat_filters(
                statement, search, platform, project_id, fts_ids, archived
            )
            if extra_filter is not None:
                statement = statement.where(extra_filter)
            return session.exec(statement).one()

        with self._session() as session:
            scheduled_filter = text(
                "lower(json_extract(config, '$.platform')) = 'cron'"
            )
            you_filter = text(
                "(json_extract(config, '$.platform') IS NULL "
                "OR lower(json_extract(config, '$.platform')) NOT IN ('cron', 'subagent'))"
            )
            total = count()
            scheduled = count(scheduled_filter)
            return {
                "you": count(you_filter),
                "scheduled": scheduled,
                "all": total,
            }

    def count_chats_in_project(self, project_id: str) -> int:
        """Return the number of chats currently in this project."""
        with self._session() as session:
            return session.exec(
                select(func.count())
                .select_from(ChatModel)
                .where(ChatModel.project_id == project_id)
            ).one()

    def get_active_heartbeats(self) -> List[ChatModel]:
        """Get all non-archived chats that have heartbeat enabled in their config."""
        with self._session() as session:
            statement = (
                select(
                    ChatModel.id,
                    ChatModel.title,
                    ChatModel.created_at,
                    ChatModel.updated_at,
                    ChatModel.config,
                )
                .where(ChatModel.archived == False)  # noqa: E712
                .where(text("json_extract(config, '$.heartbeat_enabled') = 1"))
            )
            return [
                ChatModel(
                    id=chat_id,
                    title=title,
                    created_at=created_at,
                    updated_at=updated_at,
                    config=config or {},
                )
                for chat_id, title, created_at, updated_at, config in session.exec(
                    statement
                ).all()
            ]

    # -------------------------------------------------------------------------
    # PostProcess Job Operations
    # -------------------------------------------------------------------------
