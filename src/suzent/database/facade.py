"""Public database facade assembled from focused persistence mixins."""

from .base import ChatDatabaseBase
from .chat_status import ChatStatusOperationsMixin
from .chats import ChatOperationsMixin
from .cron import CronOperationsMixin
from .goals import GoalOperationsMixin
from .inbox import AgentInboxOperationsMixin
from .mailbox import MailboxOperationsMixin
from .memory_recalls import MemoryRecallOperationsMixin
from .migrations import DatabaseMigrationMixin
from .next_steps import NextStepOperationsMixin
from .notifications import BackgroundNotificationOperationsMixin
from .postprocess import PostprocessOperationsMixin
from .prepared_summaries import PreparedSummaryOperationsMixin
from .projects import ProjectOperationsMixin
from .search import ChatSearchMixin
from .settings import SettingsOperationsMixin
from .suggestions import InputSuggestionOperationsMixin
from .tasks import TaskOperationsMixin
from .todos import TodoOperationsMixin


class ChatDatabase(
    DatabaseMigrationMixin,
    AgentInboxOperationsMixin,
    MailboxOperationsMixin,
    ProjectOperationsMixin,
    GoalOperationsMixin,
    TaskOperationsMixin,
    ChatOperationsMixin,
    ChatSearchMixin,
    PostprocessOperationsMixin,
    SettingsOperationsMixin,
    InputSuggestionOperationsMixin,
    ChatStatusOperationsMixin,
    TodoOperationsMixin,
    NextStepOperationsMixin,
    MemoryRecallOperationsMixin,
    PreparedSummaryOperationsMixin,
    BackgroundNotificationOperationsMixin,
    CronOperationsMixin,
    ChatDatabaseBase,
):
    """Handles database operations for chat persistence using SQLModel."""
