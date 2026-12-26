"""Database models and query helpers for Suzent persistence."""

import uuid
from datetime import datetime, timezone
from typing import Any, List, Literal, Optional

from pydantic import BaseModel
from sqlalchemy import Index, desc, literal_column
from sqlalchemy import table as sa_table
from sqlmodel import Column, Field, JSON, Relationship, Session, SQLModel, select


def messages_search_filter(search: str) -> Any:
    """Match chats whose indexed message text contains *search*.

    For queries the FTS ``MATCH`` cannot serve (shorter than a trigram). The
    ``chats`` row no longer holds messages, so the scan reads the text the
    search index already extracted from each chat's log.
    """
    escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return ChatModel.id.in_(
        select(literal_column("chat_id"))
        .select_from(sa_table("chat_messages_fts"))
        .where(literal_column("text").like(f"%{escaped}%", escape="\\"))
    )


class ChatSummaryModel(BaseModel):
    """Bail-out model for chat listing."""

    id: str
    title: str
    createdAt: str
    updatedAt: str
    pinned: bool = False
    archived: bool = False
    messageCount: int
    lastMessage: Optional[str] = None
    platform: Optional[str] = None
    heartbeatEnabled: bool = False
    lastResultAt: Optional[str] = None
    unreadCount: int = 0
    projectId: Optional[str] = None
    projectSlug: Optional[str] = None
    projectName: Optional[str] = None
    parentChatId: Optional[str] = None
    forkedFromChatId: Optional[str] = None
    forkedFromChatTitle: Optional[str] = None
    forkedFromMessageIndex: Optional[int] = None
    acpAgentId: Optional[str] = None
    acpAgentName: Optional[str] = None
    acpSessionId: Optional[str] = None
    # Who started the chat, for chats started from outside ({kind, group,
    # group_id}, see core/chat_source.py); None for the user's own chats.
    source: Optional[dict] = None


class ProjectModel(SQLModel, table=True):
    """Project groups multiple chat sessions and owns a shared plan."""

    __tablename__ = "projects"

    id: str = Field(primary_key=True, default_factory=lambda: str(uuid.uuid4()))
    name: str
    slug: str = Field(unique=True, index=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    archived: bool = Field(default=False)
    # Default working directory for every chat in the project. A chat's own
    # working directory still wins; see resolve_chat_working_directory().
    working_directory: Optional[str] = None
    # More folders every chat in the project can reach, mounted alongside the
    # chat's own. Host paths.
    extra_folders: list = Field(default_factory=list, sa_column=Column(JSON))

    chats: List["ChatModel"] = Relationship(back_populates="project")
    goals: List["GoalModel"] = Relationship(
        back_populates="project",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"},
    )
    tasks: List["TaskModel"] = Relationship(
        back_populates="project",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"},
    )


class ChatModel(SQLModel, table=True):
    """Chat session with messages and configuration."""

    __tablename__ = "chats"

    id: str = Field(primary_key=True)
    title: str
    pinned: bool = Field(default=False)
    archived: bool = Field(default=False)
    created_at: datetime = Field(serialization_alias="createdAt")
    updated_at: datetime = Field(serialization_alias="updatedAt")
    config: dict = Field(default_factory=dict, sa_column=Column(JSON))
    messages: list = Field(default_factory=list, sa_column=Column(JSON))
    context_usage: dict = Field(default_factory=dict, sa_column=Column(JSON))
    # What was said in realtime voice sessions, for display only. Kept apart
    # from `messages`, which every turn rebuilds from the agent history: these
    # rows have no counterpart there and never reach a model's context.
    voice_log: Optional[list] = Field(default=None, sa_column=Column(JSON))
    agent_state: Optional[bytes] = None

    # Session lifecycle fields
    last_active_at: Optional[datetime] = None
    turn_count: int = Field(default=0)

    # Two-phase post-process state tracking
    state_revision: int = Field(default=0)
    finalized_revision: int = Field(default=0)
    state_stage: Optional[str] = None  # snapshot | finalized
    state_updated_at: Optional[datetime] = None

    # Background execution tracking - written only by background executors
    last_result_at: Optional[datetime] = None

    # Working directory binding (S2O Phase 1)
    working_directory: Optional[str] = None

    # Project association
    project_id: Optional[str] = Field(
        default=None, foreign_key="projects.id", index=True
    )
    project: Optional[ProjectModel] = Relationship(back_populates="chats")


def chat_exists(session: Session, chat_id: str) -> bool:
    """Whether the chat exists, without loading its messages and state."""
    return (
        session.exec(select(ChatModel.id).where(ChatModel.id == chat_id)).first()
        is not None
    )


class InputSuggestionModel(SQLModel, table=True):
    """The guessed next message for a chat, kept so every device can show it."""

    __tablename__ = "input_suggestions"

    chat_id: str = Field(primary_key=True)
    # Identifies the reply the guess was made from; the client only shows the
    # guess while that reply is still the chat's last message.
    reply_key: str
    text: str
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ChatStatusModel(SQLModel, table=True):
    """Where a chat stands for the user: resolved by them, or waiting on them."""

    __tablename__ = "chat_status"

    chat_id: str = Field(primary_key=True)
    # Set by the user; cleared when a new turn starts or the chat needs them again.
    resolved_at: Optional[datetime] = None
    # The Decision model's read of the chat's latest turn.
    waiting_on_user: bool = Field(default=False)
    waiting_reason: Optional[str] = None
    summary: Optional[str] = None
    judged_at: Optional[datetime] = None
    # The user's own latest words in the chat, for Regent's view of every chat.
    user_words: Optional[str] = None
    user_words_at: Optional[datetime] = None
    # The last wait or failure Regent was told about, so it hears each once.
    regent_told: Optional[str] = None
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class TodoItemModel(SQLModel, table=True):
    """One matter for the user on Regent's to-do panel."""

    __tablename__ = "todo_items"

    id: Optional[int] = Field(default=None, primary_key=True)
    chat_id: str = Field(index=True)
    # "decide": the chat is stopped until the user answers. "review": it
    # finished something the user should look at.
    kind: str
    title: str
    # What follows once the user picks the first option.
    outcome: Optional[str] = None
    # Replies the user can send with one click, in their own words.
    options: list = Field(default_factory=list, sa_column=Column(JSON))
    # A display-only A2UI component: what the user needs to see to decide.
    body: Optional[dict] = Field(default=None, sa_column=Column(JSON))
    status: str = Field(default="open", index=True)
    answer: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    closed_at: Optional[datetime] = None


class NextStepModel(SQLModel, table=True):
    """Work Regent suggests the user start, on its to-do panel."""

    __tablename__ = "regent_next_steps"

    id: Optional[int] = Field(default=None, primary_key=True)
    title: str
    why: str
    project_id: Optional[str] = None
    status: str = Field(default="open", index=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    closed_at: Optional[datetime] = None


class MemoryRecallModel(SQLModel, table=True):
    """The memories retrieved for a chat's latest turn, kept for display only."""

    __tablename__ = "memory_recalls"

    chat_id: str = Field(primary_key=True)
    items: list = Field(default_factory=list, sa_column=Column(JSON))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class PreparedSummaryModel(SQLModel, table=True):
    """A compaction summary written ahead of time, kept so a restart does not
    lose it before the history it covers is folded."""

    __tablename__ = "prepared_summaries"

    chat_id: str = Field(primary_key=True)
    end_index: int
    fingerprint: str
    summary: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class AgentInboxMessageModel(SQLModel, table=True):
    """Durable local or cross-device message awaiting agent delivery."""

    __tablename__ = "agent_inbox_messages"

    message_id: str = Field(primary_key=True)
    transport: str = Field(default="local", index=True)
    destination_peer_id: Optional[str] = Field(default=None, index=True)
    sender_chat_id: Optional[str] = Field(default=None, index=True)
    target_chat_id: str = Field(index=True)
    kind: str = Field(default="agent_message", index=True)
    content: str
    payload: dict = Field(default_factory=dict, sa_column=Column(JSON))
    status: str = Field(default="pending", index=True)
    attempts: int = Field(default=0)
    max_attempts: int = Field(default=5)
    available_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc), index=True
    )
    lease_owner: Optional[str] = None
    lease_until: Optional[datetime] = Field(default=None, index=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    delivered_at: Optional[datetime] = None
    last_error: Optional[str] = None


class ChatLogPositionModel(SQLModel, table=True):
    """How far each chat's JSONL log has been applied to SQLite.

    Written in the same transaction as the row, so a log whose size or mtime
    no longer matches has events SQLite never committed (a crash between the
    append and the commit), was edited by hand, or was written by an older
    version, and is replayed on start.
    """

    __tablename__ = "chat_log_positions"

    chat_id: str = Field(primary_key=True)
    seq: int
    size: int
    mtime_ns: int


class ChatLogIndexModel(SQLModel, table=True):
    """The log positions kept by versions that stored full rows.

    Read once on upgrade, then emptied. An older version that opens this
    database later finds no position for any chat and replays every log back
    into full ``messages`` and ``agent_state`` instead of showing them empty.
    """

    __tablename__ = "chat_log_index"

    chat_id: str = Field(primary_key=True)
    seq: int
    size: int
    mtime_ns: int


class GoalModel(SQLModel, table=True):
    """Project-level persistent goal for Agent's Ralph Loop."""

    __tablename__ = "goals"

    id: Optional[int] = Field(default=None, primary_key=True)
    project_id: str = Field(foreign_key="projects.id", index=True)
    chat_id: Optional[str] = Field(default=None, index=True)  # owning chat session
    objective: str
    status: str = Field(default="active")  # active | paused | completed | cancelled
    subgoals: list = Field(default_factory=list, sa_column=Column(JSON))
    max_turns: Optional[int] = None
    turns_elapsed: int = Field(default=0)
    # Bumped whenever `set` replaces this goal in place. The row id survives a
    # replacement and the objective may be re-set unchanged, so neither
    # identifies *which* goal a turn was working on; this does.
    generation: int = Field(default=0)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: Optional[datetime] = None

    project: Optional[ProjectModel] = Relationship(back_populates="goals")


TaskKind = Literal["step", "task"]
"""``step``: a chat's own checklist item, invisible to the rest of the project.
``task``: durable project work that other sessions, goals and Regent act on."""


class TaskModel(SQLModel, table=True):
    """Project-level task supporting multi-agent collaboration."""

    __tablename__ = "tasks"

    id: Optional[int] = Field(default=None, primary_key=True)
    project_id: str = Field(foreign_key="projects.id", index=True)
    chat_id: Optional[str] = Field(default=None, index=True)  # owning chat session
    title: str
    description: str
    active_form: Optional[str] = (
        None  # present-continuous display text, e.g. "Setting up environment"
    )
    status: str = Field(
        default="pending"
    )  # pending | in_progress | blocked | completed | cancelled
    kind: str = Field(
        default="task", sa_column_kwargs={"server_default": "task"}
    )  # TaskKind
    assignee: Optional[str] = None
    waiting_kind: Optional[str] = None
    waiting_reason: Optional[str] = None
    next_action: Optional[str] = None
    result_summary: Optional[str] = None
    result_path: Optional[str] = None
    blocks: list = Field(default_factory=list, sa_column=Column(JSON))
    blocked_by: list = Field(default_factory=list, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: Optional[datetime] = None

    project: Optional[ProjectModel] = Relationship(back_populates="tasks")


class UserPreferencesModel(SQLModel):
    """Singleton table for global user preferences."""

    id: int = Field(default=1, primary_key=True)
    model: Optional[str] = None
    agent: Optional[str] = None
    tools: Optional[list] = Field(default=None, sa_column=Column(JSON))
    memory_enabled: bool = Field(default=False)
    # "auto" (or None) leaves each model's own reasoning default alone; "off"
    # disables thinking; otherwise one of model_factory.THINKING_EFFORTS.
    thinking: Optional[str] = None
    sandbox_enabled: bool = Field(default=True)
    sandbox_volumes: Optional[list] = Field(default=None, sa_column=Column(JSON))
    code_mode: bool = Field(default=False)
    updated_at: datetime = Field(serialization_alias="updatedAt")


class VolumeMetadataModel(SQLModel, table=True):
    """Cached metadata for configured custom volumes."""

    __tablename__ = "volume_metadata"

    volume: str = Field(primary_key=True)
    host_path: str
    mount_point: str
    kind: str = Field(default="generic")
    exists: bool = Field(default=False)
    is_git_repo: Optional[bool] = None
    git_root: Optional[str] = None
    status: str = Field(default="unknown")
    error: Optional[str] = None
    checked_at: datetime = Field(serialization_alias="checkedAt")


class MCPServerModel(SQLModel, table=True):
    """MCP server configuration."""

    __tablename__ = "mcp_servers"

    name: str = Field(primary_key=True)
    type: str  # "url" or "stdio"
    url: Optional[str] = None
    headers: Optional[dict] = Field(default=None, sa_column=Column(JSON))
    command: Optional[str] = None
    args: Optional[list] = Field(default=None, sa_column=Column(JSON))
    env: Optional[dict] = Field(default=None, sa_column=Column(JSON))
    enabled: bool = Field(default=True)
    created_at: datetime = Field(serialization_alias="createdAt")
    updated_at: datetime = Field(serialization_alias="updatedAt")


class ApiKeyModel(SQLModel):
    """Compatibility model for API key-shaped config values."""

    key: str = Field(primary_key=True)
    value: str
    updated_at: datetime = Field(serialization_alias="updatedAt")


class CostLedgerModel(SQLModel, table=True):
    """Global cost ledger - every LLM call is recorded here.

    Entries survive chat deletion so lifetime spend is always accurate.
    """

    __tablename__ = "cost_ledger"

    id: Optional[int] = Field(default=None, primary_key=True)
    chat_id: Optional[str] = None
    model: str
    role: str = "primary"
    input_tokens: int = 0
    output_tokens: int = 0
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0
    cost_usd: float = 0.0
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ChatCostSummaryModel(SQLModel, table=True):
    """Per-chat cost summary - denormalized for fast per-chat queries.

    Can be rebuilt from ``cost_ledger`` if needed.
    """

    __tablename__ = "chat_cost_summary"

    chat_id: str = Field(primary_key=True)
    total_cost_usd: float = 0.0
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    total_cache_write_tokens: int = 0
    total_cache_read_tokens: int = 0
    last_updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )


class MemoryConfigModel(SQLModel):
    """Singleton table for memory system configuration."""

    id: int = Field(default=1, primary_key=True)
    embedding_model: Optional[str] = None
    extraction_model: Optional[str] = None
    updated_at: datetime = Field(serialization_alias="updatedAt")


class CronJobModel(SQLModel, table=True):
    """A scheduled task: cron, fixed interval, or one-shot.

    The table keeps its legacy ``cron_jobs`` name, but a row is no longer
    necessarily cron-shaped. ``schedule_kind`` picks how ``next_run_at`` is
    computed, and ``context_mode`` picks where the turn runs:

    * ``isolated`` -- a dedicated ``cron-{id}`` chat, the original behaviour.
    * ``bound``    -- an existing chat, so the task sees that conversation.

    Heartbeats are rows too: ``schedule_kind="interval"``, ``context_mode="bound"``,
    ``suppress_ok=True``, ``source="heartbeat"``.
    """

    __tablename__ = "cron_jobs"

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    # Empty for non-cron kinds; the column is NOT NULL from the original schema.
    cron_expr: str = Field(default="")
    prompt: str
    active: bool = Field(default=True)
    delivery_mode: str = Field(default="announce")  # "announce" | "none"
    model_override: Optional[str] = None
    retry_count: int = Field(default=0)

    # -- Scheduling ---------------------------------------------------------
    schedule_kind: str = Field(
        default="cron"
    )  # "cron" | "interval" | "once" | "webhook"
    interval_minutes: Optional[int] = None  # schedule_kind == "interval"
    run_at: Optional[datetime] = None  # schedule_kind == "once"
    timezone: Optional[str] = None  # IANA name; None = machine local time
    jitter_seconds: int = Field(default=0)  # random 0..n spread
    catch_up: str = Field(default="skip")  # "skip" | "run_once" after downtime

    # -- Execution target ---------------------------------------------------
    chat_id: Optional[str] = Field(default=None, index=True)
    context_mode: str = Field(default="isolated")  # "isolated" | "bound"
    suppress_ok: bool = Field(default=False)  # roll back a no-op turn (heartbeat)
    source: str = Field(default="user")  # "user" | "agent" | "preset" | "heartbeat"
    # SHA-256 of the webhook URL token; the token itself is shown only once.
    webhook_token_hash: Optional[str] = Field(default=None, index=True)
    last_run_at: Optional[datetime] = None
    next_run_at: Optional[datetime] = None
    last_result: Optional[str] = None
    last_error: Optional[str] = None
    created_at: datetime = Field(serialization_alias="createdAt")
    updated_at: datetime = Field(serialization_alias="updatedAt")


class CronRunModel(SQLModel, table=True):
    """History record for a single cron job execution."""

    __tablename__ = "cron_runs"

    id: Optional[int] = Field(default=None, primary_key=True)
    job_id: int = Field(index=True)
    started_at: datetime
    finished_at: Optional[datetime] = None
    status: str = Field(default="running")  # "running" | "success" | "error"
    result: Optional[str] = None
    error: Optional[str] = None


class BackgroundNotificationModel(SQLModel, table=True):
    """Durable notification produced while the desktop UI may be closed."""

    __tablename__ = "background_notifications"

    id: Optional[int] = Field(default=None, primary_key=True)
    source: str = Field(index=True)
    title: str
    result: str
    job_id: Optional[int] = Field(default=None, index=True)
    # The chat a click on the notification opens.
    chat_id: Optional[str] = Field(default=None)
    # The Mailbox item a click on a Mailbox notification focuses, when specific to one thread.
    mailbox_item_id: Optional[int] = Field(default=None)
    created_at: datetime = Field(default_factory=lambda: datetime.now())
    delivered_at: Optional[datetime] = Field(default=None, index=True)


class MailboxRuleModel(SQLModel, table=True):
    """Dynamic routing rule for inbound Mailbox events (auto-learned or user-pinned)."""

    __tablename__ = "mailbox_rules"

    id: Optional[int] = Field(default=None, primary_key=True)
    signature: str = Field(index=True, unique=True)
    name: str
    source_kind: str = Field(default="webhook", index=True)
    action: str = Field(default="route")  # "route" | "none"
    target_chat_id: Optional[str] = Field(default=None, index=True)
    target_label: Optional[str] = Field(default=None)
    origin: str = Field(default="learned")  # "learned" | "pinned"
    reason: Optional[str] = None
    # Where events go: "regent", "project" (a new session there per delivery),
    # "user" (a notification only), "none" (kept in the Mailbox), or "session"
    # (a specific session; only rules made before projects were the unit).
    destination: str = Field(default="regent")
    # "now" delivers each event as it arrives; "digest" batches them every
    # digest_minutes.
    delivery: str = Field(default="now")
    digest_minutes: int = Field(default=60)
    # The project of a "project" destination.
    target_project_id: Optional[str] = Field(default=None)
    # Instructions sent along with each delivery to an agent.
    prompt: Optional[str] = None
    hit_count: int = Field(default=0)
    created_at: datetime = Field(default_factory=lambda: datetime.now())
    updated_at: datetime = Field(default_factory=lambda: datetime.now())


class MailboxItemModel(SQLModel, table=True):
    """Inbound event stored in the unified Mailbox (webhook, email, peer, or schedule)."""

    __tablename__ = "mailbox_items"
    __table_args__ = (
        Index("ix_mailbox_items_route_status_id", "route_status", desc("id")),
        Index("ix_mailbox_items_route_status_read_at", "route_status", "read_at"),
        Index("ix_mailbox_items_source_kind_id", "source_kind", desc("id")),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    source_kind: str = Field(default="webhook", index=True)
    source_name: str = Field(default="webhook")
    event_type: str = Field(default="event")
    signature: str = Field(index=True)
    summary: str
    headers_json: str = Field(default="{}")
    payload: str = Field(default="")
    route_status: str = Field(
        default="routed", index=True
    )  # "routed" | "unrouted" | "error"
    target_chat_id: Optional[str] = Field(default=None, index=True)
    target_label: Optional[str] = Field(default=None)
    rule_origin: str = Field(default="learned")  # "learned" | "pinned" | "manual"
    reason: Optional[str] = None
    inbox_message_id: Optional[str] = Field(default=None, index=True)
    # The rule that queued it for a digest.
    rule_id: Optional[int] = Field(default=None, index=True)
    # When the user saw a notification; unset means unread.
    read_at: Optional[datetime] = Field(default=None, index=True)
    spooled_at: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(), index=True)


class PostprocessJobModel(SQLModel, table=True):
    """Postprocess job tracking for chat turn completion.

    Tracks the full lifecycle of a postprocess job from snapshot through finalize,
    including per-step status (B1..B7) and retry attempts.
    """

    __tablename__ = "postprocess_jobs"

    id: Optional[int] = Field(default=None, primary_key=True)
    job_id: str = Field(index=True, unique=True)  # UUID-based unique ID
    chat_id: str = Field(foreign_key="chats.id", index=True)
    assigned_revision: int  # Revision from A phase snapshot
    current_revision: Optional[int] = None  # Latest revision (for guard check)
    status: str = Field(
        default="pending"
    )  # pending | running | success | failed | skipped_stale
    outcome: Optional[str] = None  # success | failed | skipped_stale
    attempt: int = Field(default=1)
    max_attempts: int = Field(default=3)

    # Step status tracking (B1..B7)
    step_status_json: Optional[str] = (
        None  # JSON dict of {step: {status, error, duration_ms}}
    )

    # Timing
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    duration_ms: Optional[int] = None

    # Error tracking
    error_class: Optional[str] = None
    error_message: Optional[str] = None

    # Metadata
    created_at: datetime = Field(default_factory=lambda: datetime.now())
    updated_at: datetime = Field(default_factory=lambda: datetime.now())


class PostProcessStep:
    """Constant definitions for postprocess steps B2..B7."""

    MEMORY = "B2_memory"
    COMPRESS = "B3_compress"
    DISPLAY = "B4_display"
    PERSIST = "B5_persist"
    LIFECYCLE = "B6_lifecycle"
    MIRROR = "B7_mirror"

    ALL = [MEMORY, COMPRESS, DISPLAY, PERSIST, LIFECYCLE, MIRROR]


class PostProcessStatus:
    """Constant definitions for postprocess job statuses."""

    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    SKIPPED_STALE = "skipped_stale"


class PostProcessOutcome:
    """Constant definitions for postprocess job outcomes."""

    SUCCESS = "success"
    FAILED = "failed"
    SKIPPED_STALE = "skipped_stale"


class StepStatus:
    """Constant definitions for individual step status."""

    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"


class PostProcessMetrics:
    """Container for postprocess metrics."""

    def __init__(self):
        self.snapshot_committed = 0
        self.snapshot_failed = 0
        self.job_started = 0
        self.job_success = 0
        self.job_failed = 0
        self.job_skipped_stale = 0
        self.total_duration_ms = 0


_postprocess_metrics = PostProcessMetrics()
