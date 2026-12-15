"""Auto-title generation for new chats using the RoleRouter."""

import asyncio
import re
from typing import Any

from suzent.logger import get_logger

logger = get_logger(__name__)

TITLE_TIMEOUT_SECONDS = 10.0
TITLE_SOURCE_KEY = "title_source"

_PLACEHOLDER_TITLES = frozenset({"", "new chat", "untitled", "acp session"})
_PROTECTED_TITLE_SOURCES = frozenset(
    {"user", "dispatch", "channel", "cron", "subagent", "auto"}
)
_SKIP_SENTINEL = "SKIP"

_MAX_CJK_TITLE_CHARS = 16
_MAX_LATIN_TITLE_CHARS = 44

_LOW_SIGNAL_OPENERS = frozenset(
    {
        "hi",
        "hello",
        "hey",
        "yo",
        "ok",
        "okay",
        "test",
        "testing",
        "start",
        "go",
        "continue",
        "help",
        "help me",
        "check this",
        "take a look",
        "你好",
        "您好",
        "嗨",
        "哈喽",
        "在吗",
        "在么",
        "在不在",
        "开始",
        "开始吧",
        "准备开始",
        "准备开始行动",
        "继续",
        "好的",
        "好",
        "测试",
        "帮我看看",
        "帮我看下",
        "帮我看一下",
        "帮我看看这个",
        "看看这个",
        "看一下",
    }
)

_PREFIX_RE = re.compile(r"^(?:title|标题)\s*[:：]\s*", re.IGNORECASE)
_EDGE_PUNCT_RE = re.compile(
    r"""^[\s"'`“”‘’「」『』《》【】\[\]()（）:：\-—·•]+|[\s"'`“”‘’「」『』《》【】.,!?;:。，！？；：\-—·•]+$"""
)
_NORMALIZE_OPENER_RE = re.compile(r"[\s.,!?;:。，！？；：~～…\-—_\"'`“”‘’]+")
_CJK_CHAR_RE = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")

AUTO_TITLE_SYSTEM_PROMPT = (
    "You name chat conversations for a narrow sidebar. You are not replying to the user. "
    "Write the title in the primary language of the user's message. "
    "Length: 6 to 12 Chinese characters (hard max 14), or 3 to 5 English words (max 30 chars). "
    "Lead with the concrete topic or noun phrase. "
    "Do not start with filler verbs like 询问, 讨论, 请求, 关于, 帮助, 准备, Ask about, Help with, or Discuss. "
    "Use plain user-facing wording; avoid internal code identifiers, file paths, or symbol names "
    "unless the user is explicitly debugging that symbol. "
    "Do not repeat the project name if one is given, and do not invent dates or timestamps. "
    "Output only the title with no punctuation or quotes. "
    "If the message is only a greeting, filler, or vague starter with no concrete topic yet "
    "(such as hi, 你好, 准备开始行动, 帮我看看), output exactly: SKIP"
)


def should_generate_auto_title(chat: Any) -> bool:
    """Generate when a chat still has a placeholder or provisional auto-title.

    Explicit non-placeholder titles (user-renamed, Regent-dispatched, channel,
    cron, forked) are never overwritten, even on turn 0.
    """
    if chat is None:
        return False
    from suzent.core.focal_agent import is_focal_chat

    # Regent keeps its name: it is one standing conversation, not a topic.
    if is_focal_chat(chat):
        return False
    config = getattr(chat, "config", None) or {}
    # A caller that names its own chats, such as `suzent run` or channel chats,
    # opts out: the title costs a model call that has no reader or would erase
    # the channel sender's identity.
    if config.get("auto_title") is False:
        return False
    title_source = str(config.get(TITLE_SOURCE_KEY) or "").strip().lower()
    if title_source in _PROTECTED_TITLE_SOURCES:
        return False
    title = str(getattr(chat, "title", "") or "").strip().lower()
    if title in _PLACEHOLDER_TITLES:
        return True
    return title_source == "auto_provisional"


def _clean_title_source(user_content: str) -> str:
    from suzent.core.system_reminder import strip_system_reminders

    return " ".join(strip_system_reminders(user_content).split())


def _is_low_signal_opener(text: str) -> bool:
    normalized = _NORMALIZE_OPENER_RE.sub(" ", text.strip()).strip().lower()
    if not normalized:
        return True
    compact = normalized.replace(" ", "")
    return normalized in _LOW_SIGNAL_OPENERS or compact in _LOW_SIGNAL_OPENERS


def _clean_generated_title(raw: str | None) -> str | None:
    if not raw:
        return None
    line = next((part.strip() for part in raw.splitlines() if part.strip()), "")
    if not line:
        return None
    line = _PREFIX_RE.sub("", line).strip()
    line = _EDGE_PUNCT_RE.sub("", line).strip()
    line = " ".join(line.split())
    if not line:
        return None
    if line.upper() == _SKIP_SENTINEL:
        return _SKIP_SENTINEL
    cjk_count = len(_CJK_CHAR_RE.findall(line))
    if cjk_count > 0 and cjk_count >= len(line) / 3:
        if len(line) > _MAX_CJK_TITLE_CHARS:
            line = line[:_MAX_CJK_TITLE_CHARS].rstrip()
    elif len(line) > _MAX_LATIN_TITLE_CHARS:
        trimmed = line[:_MAX_LATIN_TITLE_CHARS].rstrip()
        if " " in trimmed:
            trimmed = trimmed.rsplit(" ", 1)[0].rstrip() or trimmed
        line = trimmed
    return line or None


def _build_title_prompt(
    user_content: str,
    *,
    project_name: str | None = None,
    prior_user_content: str | None = None,
) -> str:
    parts: list[str] = ["Create a title for this user message:"]
    if project_name and project_name.strip():
        parts.append(f"<project>\n{project_name.strip()}\n</project>")
    if prior_user_content and prior_user_content.strip():
        parts.append(
            f"<earlier_message>\n{prior_user_content.strip()[:250]}\n</earlier_message>"
        )
    parts.append(f"<message>\n{user_content[:500]}\n</message>")
    parts.append("Title:")
    return "\n".join(parts)


async def _generate_title_with_model(
    model: str,
    user_content: str,
    *,
    project_name: str | None = None,
    prior_user_content: str | None = None,
) -> str | None:
    from suzent.llm import LLMClient

    client = LLMClient(model=model)
    title = await client.complete(
        prompt=_build_title_prompt(
            user_content,
            project_name=project_name,
            prior_user_content=prior_user_content,
        ),
        system=AUTO_TITLE_SYSTEM_PROMPT,
        max_tokens=512,
        reasoning_effort="none",
    )
    return _clean_generated_title(title)


def _extract_prior_user_content(chat: Any, current_source: str) -> str | None:
    """Return the first earlier user message when refining a provisional title."""
    messages = getattr(chat, "messages", None) or []
    for row in messages:
        if not isinstance(row, dict) or row.get("role") != "user":
            continue
        raw = row.get("content")
        if not isinstance(raw, str):
            continue
        cleaned = _clean_title_source(raw)
        if cleaned and cleaned != current_source:
            return cleaned
    return None


def _resolve_project_name(db: Any, chat: Any) -> str | None:
    project_id = getattr(chat, "project_id", None) if chat is not None else None
    if not project_id or not hasattr(db, "get_project"):
        return None
    try:
        project = db.get_project(project_id)
    except Exception:
        return None
    if project is None:
        return None
    slug = str(getattr(project, "slug", "") or "").strip().lower()
    if slug in {"default", "_regent", "home"}:
        return None
    name = str(getattr(project, "name", "") or "").strip()
    return name or None


async def generate_auto_title(
    chat_id: str,
    user_content: str,
    fallback_model: str | None = None,
    *,
    project_name: str | None = None,
    prior_user_content: str | None = None,
) -> str | None:
    """Generate a semantic title from the user's message.

    Uses the ``title`` role (lightweight model) via RoleRouter, falling back
    to the active chat model and then a local heuristic. Low-signal openers
    either stay as placeholders (when the model returns ``SKIP``) or are marked
    ``auto_provisional`` so the next substantive turn refines them once.
    """
    try:
        from suzent.core.role_router import get_role_router
        from suzent.core.stream_registry import emit_bus_event
        from suzent.database import generate_chat_title, get_database

        title_source = _clean_title_source(user_content)
        if not title_source:
            logger.warning(f"Auto-title skipped for {chat_id}: no user text")
            return None

        db = get_database()
        existing_chat = db.get_chat(chat_id) if hasattr(db, "get_chat") else None
        existing_config = (
            (getattr(existing_chat, "config", None) or {})
            if existing_chat is not None
            else {}
        )
        existing_source = (
            str(existing_config.get(TITLE_SOURCE_KEY) or "").strip().lower()
        )
        if existing_source in _PROTECTED_TITLE_SOURCES:
            logger.debug(
                f"Auto-title skipped for {chat_id}: protected title_source={existing_source!r}"
            )
            return None

        if project_name is None:
            project_name = _resolve_project_name(db, existing_chat)
        if prior_user_content is None and existing_source == "auto_provisional":
            prior_user_content = _extract_prior_user_content(
                existing_chat, title_source
            )

        router = get_role_router()
        model = router.get_model_id("title")
        logger.info(
            f"[AutoTitle] title role model={model!r}, fallback={fallback_model!r}"
        )

        candidate_models: list[str] = []
        for candidate in (model, fallback_model):
            if candidate and candidate not in candidate_models:
                candidate_models.append(candidate)

        if not candidate_models:
            # An ACP-only install has no native model to ask. Falling through to
            # the heuristic below still beats leaving the chat named "New Chat".
            logger.info(f"Auto-title for {chat_id}: no model configured")

        title: str | None = None
        skipped_by_model = False
        deadline = asyncio.get_running_loop().time() + TITLE_TIMEOUT_SECONDS
        for candidate_model in candidate_models:
            try:
                remaining = deadline - asyncio.get_running_loop().time()
                if remaining <= 0:
                    break
                from suzent.llm import llm_usage_context

                with llm_usage_context(role="title", chat_id=chat_id):
                    if project_name is not None or prior_user_content is not None:
                        call = _generate_title_with_model(
                            candidate_model,
                            title_source,
                            project_name=project_name,
                            prior_user_content=prior_user_content,
                        )
                    else:
                        call = _generate_title_with_model(candidate_model, title_source)
                    raw_title = await asyncio.wait_for(call, timeout=remaining)
                    title = _clean_generated_title(raw_title)
            except TimeoutError:
                logger.warning(f"Auto-title timed out for {chat_id}")
                break
            except Exception as e:
                logger.warning(
                    f"Auto-title model failed for {chat_id} "
                    f"(model={candidate_model!r}): {e}"
                )
                continue

            if title == _SKIP_SENTINEL:
                skipped_by_model = True
                title = None
                logger.info(f"Auto-title deferred for {chat_id}: low-signal opener")
                break

            if not title:
                logger.warning(
                    f"Auto-title model returned empty title for {chat_id} "
                    f"(model={candidate_model!r})"
                )
                continue

            break

        if skipped_by_model:
            return None

        used_fallback = False
        if not title:
            title = generate_chat_title(title_source)
            used_fallback = True
            if title == "New Chat":
                logger.warning(
                    f"Auto-title fallback skipped for {chat_id}: no user text"
                )
                return None

        # Guard against a user renaming the chat while the title call was in flight.
        if hasattr(db, "get_chat"):
            latest_chat = db.get_chat(chat_id)
            latest_config = (
                (getattr(latest_chat, "config", None) or {})
                if latest_chat is not None
                else {}
            )
            latest_source = (
                str(latest_config.get(TITLE_SOURCE_KEY) or "").strip().lower()
            )
            if latest_source in _PROTECTED_TITLE_SOURCES:
                logger.debug(
                    f"Auto-title aborted for {chat_id}: title became protected ({latest_source!r})"
                )
                return None

        if not db.update_chat(chat_id, title=title):
            logger.warning(f"Auto-title update failed for missing chat {chat_id}")
            return None

        new_source = (
            "auto_provisional"
            if (used_fallback or _is_low_signal_opener(title_source))
            and not prior_user_content
            else "auto"
        )
        if hasattr(db, "merge_chat_config"):
            db.merge_chat_config(chat_id, {TITLE_SOURCE_KEY: new_source})

        emit_bus_event(
            {"event": "chat_title_updated", "chat_id": chat_id, "title": title}
        )
        logger.info(f"Auto-title set for {chat_id} (source={new_source})")
        return title
    except Exception as e:
        logger.warning(f"Auto-title generation failed for {chat_id}: {e}")
    return None
