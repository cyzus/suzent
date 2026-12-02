"""Database package public API."""

import os

from .facade import ChatDatabase
from .models import (
    AgentInboxMessageModel,
    ApiKeyModel,
    ChatCostSummaryModel,
    ChatLogIndexModel,
    ChatLogPositionModel,
    ChatModel,
    ChatSummaryModel,
    CostLedgerModel,
    CronJobModel,
    CronRunModel,
    GoalModel,
    MCPServerModel,
    MailboxItemModel,
    MailboxRuleModel,
    MemoryConfigModel,
    PostprocessJobModel,
    PostProcessMetrics,
    PostProcessOutcome,
    PostProcessStatus,
    PostProcessStep,
    ProjectModel,
    StepStatus,
    TaskModel,
    UserPreferencesModel,
    VolumeMetadataModel,
    BackgroundNotificationModel,
)

__all__ = [
    "AgentInboxMessageModel",
    "BackgroundNotificationModel",
    "ApiKeyModel",
    "ChatCostSummaryModel",
    "ChatDatabase",
    "ChatLogIndexModel",
    "ChatLogPositionModel",
    "ChatModel",
    "ChatSummaryModel",
    "CostLedgerModel",
    "CronJobModel",
    "CronRunModel",
    "GoalModel",
    "MCPServerModel",
    "MailboxItemModel",
    "MailboxRuleModel",
    "MemoryConfigModel",
    "PostProcessMetrics",
    "PostProcessOutcome",
    "PostProcessStatus",
    "PostProcessStep",
    "PostprocessJobModel",
    "ProjectModel",
    "StepStatus",
    "TaskModel",
    "UserPreferencesModel",
    "VolumeMetadataModel",
    "generate_chat_title",
    "get_database",
]

_db_instance: ChatDatabase | None = None


def get_database() -> ChatDatabase:
    """Get the global database instance."""
    global _db_instance
    if _db_instance is None:
        db_path = os.getenv("CHATS_DB_PATH", None)
        _db_instance = ChatDatabase(db_path)
    return _db_instance


def generate_chat_title(first_message: str, max_length: int = 50) -> str:
    """Generate a chat title from the first user message."""
    if not first_message.strip():
        return "New Chat"

    # A message that opens with a quote is named after what the user wrote under it.
    lines = first_message.strip().splitlines()
    own_words = [line for line in lines if not line.lstrip().startswith(">")]
    if not "".join(own_words).strip():
        own_words = [line.lstrip().lstrip(">") for line in lines]
    title = " ".join(" ".join(own_words).split())

    if len(title) > max_length:
        title = title[: max_length - 3] + "..."

    return title
