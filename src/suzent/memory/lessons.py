"""The lessons the tidy-up learned, read back out of the vault.

A lesson is one top-level bullet on a page whose frontmatter says `type: experience`.
When it was learned, and which conversations it came from, is read from the vault
history: the tidy-up ends each commit with a `Sources:` list. Nothing about a lesson is
stored anywhere else, so an edit or a deletion on the page is the whole truth.
"""

import asyncio
import hashlib
import re
import textwrap
from dataclasses import dataclass, field, replace
from typing import Iterable, Optional

from suzent.memory import capture
from suzent.memory.vault_history import SUZENT_AUTHOR, Commit, VaultHistory

# How alike two wordings must be for one to be an edit of the other.
SAME_LESSON = 0.6
# How much of a memory's vocabulary a turn must share to count as having used it.
USED_SHARE = 0.5
# A shorter command (`git`, `npm`) turns up in turns that owe the lesson nothing.
MIN_COMMAND_CHARS = 6

_FRONTMATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*(?:\n|\Z)", re.DOTALL)
_EXPERIENCE = re.compile(r"^type\s*:\s*['\"]?experience['\"]?\s*$", re.MULTILINE)
_HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*#*$")
_BULLET = re.compile(r"^[-*+]\s+(.+)$")
_NOT_LESSONS = re.compile(
    r"^(related|history|see also|sources?|相关|历史|来源)\b", re.IGNORECASE
)
_BOOKKEEPING = re.compile(r"\s*\((?:last )?confirmed[^)]*\)", re.IGNORECASE)
_WIKILINK = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]")
_SOURCE = re.compile(
    r"^\s*[-*]\s+(?P<chat>\S+?),?"
    r"(?:\s+turns?\s+(?P<turn>\d+)[^,:]*)?"
    r"(?:,?\s*(?P<date>\d{4}-\d{2}-\d{2}))?"
    r"\s*(?::\s*(?P<note>.*))?$"
)
_BARE = re.compile(r"\A---\s*\n[\s\S]*?\n---\s*(?:\n|\Z)|^#{1,6} .*$", re.MULTILINE)
_WORD = re.compile(r"[a-z0-9][a-z0-9_./-]+[a-z0-9]")
_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]+")
_CODE = re.compile(r"`([^`]+)`")
_COMMON = frozenset(
    "the and for with that this when then than from into not but are was were has have "
    "had its use using used before after because without instead first always never "
    "will would can cannot does did should must only any all one".split()
)


def is_experience_page(text: str) -> bool:
    front = _FRONTMATTER.match(text)
    return bool(front and _EXPERIENCE.search(front.group(1)))


def lesson_id(text: str) -> str:
    return hashlib.sha256(capture.normalize(text).encode("utf-8")).hexdigest()[:12]


@dataclass(frozen=True)
class PageLesson:
    """One lesson as it stands on a page."""

    id: str
    text: str
    detail: str
    heading: str
    # The lines it takes up, end excluded.
    start: int
    end: int


@dataclass(frozen=True)
class Source:
    """A conversation a lesson came from, as the commit names it."""

    chat: str
    turn: Optional[int] = None
    date: str = ""
    note: str = ""


@dataclass
class Lesson:
    """A lesson with its past: when it was learned and from which conversations."""

    id: str
    text: str
    page: str
    learned: str
    # False for one the user, a chat or another tool wrote.
    by_tidy_up: bool
    sources: list[Source] = field(default_factory=list)
    detail: str = ""


def _clean(line: str) -> str:
    line = _BOOKKEEPING.sub("", line)
    line = _WIKILINK.sub(lambda m: m.group(2) or m.group(1).split("/")[-1], line)
    return re.sub(r"\*\*|__", "", line).rstrip()


def page_lessons(text: str) -> list[PageLesson]:
    """The lessons on one page, in order; none unless it is an experience page."""
    if not is_experience_page(text):
        return []
    lines = text.splitlines()
    front = _FRONTMATTER.match(text)
    first = text[: front.end()].count("\n") if front else 0
    lessons: list[PageLesson] = []
    heading = ""
    fenced = False
    i = first
    while i < len(lines):
        line = lines[i]
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif not fenced and (found := _HEADING.match(line)):
            heading = found.group(1)
        elif not fenced and (bullet := _BULLET.match(line)):
            end = i + 1
            while end < len(lines) and (
                lines[end][:1] in (" ", "\t")
                or (
                    not lines[end].strip()
                    and end + 1 < len(lines)
                    and lines[end + 1][:1] in (" ", "\t")
                )
            ):
                end += 1
            body = _clean(bullet.group(1))
            if body and not _NOT_LESSONS.match(heading):
                detail = _clean(textwrap.dedent("\n".join(lines[i + 1 : end])))
                lessons.append(
                    PageLesson(lesson_id(body), body, detail, heading, i, end)
                )
            i = end
            continue
        i += 1
    return lessons


def without_lesson(text: str, wanted: str) -> Optional[str]:
    """*text* with one lesson taken out, or None when the page does not hold it."""
    lines = text.splitlines(keepends=True)
    for lesson in page_lessons(text):
        if lesson.id == wanted:
            return "".join(lines[: lesson.start] + lines[lesson.end :])
    return None


def split_for_index(text: str) -> tuple[str, list[str]]:
    """An experience page as its lessons, each under its heading, and the rest.

    Indexed one by one, a search brings back the lesson that fits and not whichever
    others share its paragraph.
    """
    lines = text.splitlines()
    chunks: list[str] = []
    taken: set[int] = set()
    for lesson in page_lessons(text):
        body = "\n".join(lines[lesson.start : lesson.end])
        chunks.append(f"{lesson.heading}\n{body}" if lesson.heading else body)
        taken.update(range(lesson.start, lesson.end))
    rest = "\n".join(line for i, line in enumerate(lines) if i not in taken)
    if chunks and not _BARE.sub("", rest).strip():
        # Headings whose lessons were taken out say nothing, yet would match a search.
        rest = ""
    return rest, chunks


def commit_sources(body: str) -> list[Source]:
    """The `Sources:` list a tidy-up commit ends with."""
    _, found, listed = body.rpartition("Sources:")
    if not found:
        return []
    sources = []
    for line in listed.splitlines():
        if not line.strip():
            if sources:
                break
            continue
        match = _SOURCE.match(line)
        if not match:
            break
        sources.append(
            Source(
                chat=match["chat"].strip("`").rstrip(":"),
                turn=int(match["turn"]) if match["turn"] else None,
                date=match["date"] or "",
                note=(match["note"] or "").strip(),
            )
        )
    return sources


def _is_tidy_up(commit: Commit) -> bool:
    return commit.author == SUZENT_AUTHOR[0] and not any(
        line.startswith("Chat: ") for line in commit.body.splitlines()
    )


class LessonBook:
    """Every lesson the vault history has seen, read once and then kept up to date."""

    def __init__(self, history: VaultHistory) -> None:
        self._history = history
        self._known: dict[str, Lesson] = {}
        self._read_to: Optional[str] = None
        self._lock = asyncio.Lock()

    @property
    def history(self) -> VaultHistory:
        return self._history

    async def current(self) -> list[Lesson]:
        """The lessons still on their page, newest first."""
        async with self._lock:
            head, changes = await self._history.markdown_changes(
                self._read_to, "experience"
            )
            for commit, first, pages in changes:
                self._apply(commit, first, pages)
            self._read_to = head
            return await asyncio.to_thread(self._on_pages)

    def _apply(
        self, commit: Commit, first: bool, pages: list[tuple[str, str, str]]
    ) -> None:
        gone: dict[str, PageLesson] = {}
        new: dict[str, tuple[str, PageLesson]] = {}
        for path, before, after in pages:
            old = {lesson.id: lesson for lesson in page_lessons(before)}
            now = {lesson.id: lesson for lesson in page_lessons(after)}
            gone.update({k: v for k, v in old.items() if k not in now})
            new.update({k: (path, v) for k, v in now.items() if k not in old})
        sources = commit_sources(commit.body)
        for key, (path, lesson) in new.items():
            if key in self._known:
                self._known[key].page = path
                continue
            earlier = max(
                (self._known[k] for k in gone if k in self._known),
                key=lambda known: capture.similarity(
                    capture.normalize(known.text), capture.normalize(lesson.text)
                ),
                default=None,
            )
            if (
                earlier
                and capture.similarity(
                    capture.normalize(earlier.text), capture.normalize(lesson.text)
                )
                >= SAME_LESSON
            ):
                self._known[key] = replace(
                    earlier,
                    id=key,
                    text=lesson.text,
                    page=path,
                    sources=list(dict.fromkeys([*earlier.sources, *sources])),
                )
                continue
            self._known[key] = Lesson(
                id=key,
                text=lesson.text,
                page=path,
                learned=commit.date,
                # The first commit holds whatever the vault had before history began.
                by_tidy_up=not first and _is_tidy_up(commit),
                sources=sources,
            )

    def _on_pages(self) -> list[Lesson]:
        by_page: dict[str, list[Lesson]] = {}
        for lesson in self._known.values():
            by_page.setdefault(lesson.page, []).append(lesson)
        found = []
        for page, lessons in by_page.items():
            try:
                text = (self._history.vault / page).read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            on_page = {lesson.id: lesson for lesson in page_lessons(text)}
            found += [
                replace(lesson, detail=on_page[lesson.id].detail)
                for lesson in lessons
                if lesson.id in on_page
            ]
        # Stable: lessons of one commit keep the order of their page.
        return sorted(found, key=lambda lesson: lesson.learned, reverse=True)


_book: Optional[LessonBook] = None


def get_lesson_book() -> Optional[LessonBook]:
    """The book of the open vault, or None while there is no vault history."""
    global _book
    from suzent.memory.vault_history import get_history

    history = get_history()
    if history is None:
        return None
    if _book is None or _book.history is not history:
        _book = LessonBook(history)
    return _book


async def tidy_up_lessons() -> list[Lesson]:
    book = get_lesson_book()
    if book is None:
        return []
    return [lesson for lesson in await book.current() if lesson.by_tidy_up]


def find_chat_id(named: str, chat_ids: Iterable[str]) -> Optional[str]:
    """The chat a commit means: its id, its file name, or an unambiguous start of it."""
    ids = list(chat_ids)
    if named in ids:
        return named
    stem = re.sub(r"^\d{3}-", "", named.removesuffix(".md"))
    matches = [
        chat_id
        for chat_id in ids
        if stem == re.sub(r"[^\w-]+", "-", chat_id)[:80]
        or (len(stem) >= 8 and chat_id.startswith(stem))
    ]
    return matches[0] if len(matches) == 1 else None


def _terms(text: str) -> set[str]:
    text = text.lower()
    words = {w for w in _WORD.findall(text) if len(w) > 2 and w not in _COMMON}
    for run in _CJK.findall(text):
        words.update(run[i : i + 2] for i in range(len(run) - 1))
    return words


def shows_in(memory: str, work: str) -> bool:
    """Whether *work*, what the agent said and ran in a turn, reflects a memory.

    Search hands the agent memories that merely share a word with the message, so being
    handed one is not using it. A command it names, or half its vocabulary, is a sign.
    """
    lowered = work.lower()
    commands = [c.strip().lower() for c in _CODE.findall(memory)]
    if any(len(c) >= MIN_COMMAND_CHARS and c in lowered for c in commands):
        return True
    terms = _terms(memory)
    return bool(terms) and len(terms & _terms(work)) / len(terms) >= USED_SHARE
