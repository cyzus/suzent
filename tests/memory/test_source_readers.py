"""Readers go through whole conversations in parallel and report; they never write."""

import asyncio

import pytest

from suzent.core.dream_runner import DreamRunner
from suzent.memory import source_readers
from suzent.memory.experience import Lesson
from suzent.memory.source_chats import SourceChat, SourcePage
from suzent.memory.source_readers import OpenProblem, ReaderReport, read_chats

FAIL = "UnicodeDecodeError: 'gbk' codec can't decode byte 0xe2"
FIX = "python -X utf8 scripts/gen.py wrote slides.html"


def _lesson(**overrides) -> Lesson:
    values = {
        "situation": "running scripts on Windows",
        "attempt": "plain python",
        "outcome": "-X utf8 worked",
        "lesson": "Run Python scripts with -X utf8",
        "scope": "Windows shell",
        "evidence_fail": FAIL,
        "evidence_fix": FIX,
    }
    return Lesson(**values | overrides)


PROBLEM = OpenProblem(
    situation="generating slides",
    failed="plain python",
    scope="Windows shell",
    evidence=FAIL,
)


class _Source:
    """Conversations of one-turn pages, so carrying over pages is exercised."""

    def __init__(self, **chats: list[str]) -> None:
        self.chats = chats

    def read(self, chat_id, from_turn=1, through_turn=None):
        turns = self.chats[chat_id]
        end = min(through_turn or len(turns), len(turns))
        if from_turn > end:
            return SourcePage()
        text = f"### Turn {from_turn}\n{turns[from_turn - 1]}"
        return SourcePage(from_turn + 1 if from_turn < end else None, {from_turn: text})


class _Client:
    """Answers each page with the next report, or raises it."""

    def __init__(self, *reports) -> None:
        self.reports = list(reports)
        self.prompts: list[str] = []

    async def extract_with_schema(self, *, prompt, response_model, system):
        self.prompts.append(prompt)
        report = self.reports.pop(0) if self.reports else ReaderReport()
        if isinstance(report, Exception):
            raise report
        return report


def _chat(chat_id="c1", first=1, last=2) -> SourceChat:
    return SourceChat(chat_id, first, last, True, "2026-12-20")


FAILED_THEN_FIXED = [f"ACTION: run(gen) -> {FAIL}", f"ACTION: {FIX}"]


async def test_a_fix_pages_after_the_failure_makes_a_lesson():
    client = _Client(
        ReaderReport(open_problems=[PROBLEM]), ReaderReport(lessons=[_lesson()])
    )

    (found,) = await read_chats(client, [_chat()], source=_Source(c1=FAILED_THEN_FIXED))

    assert "Still open from earlier pages" in client.prompts[1]
    assert FAIL in client.prompts[1]
    assert [(f.failed_turn, f.fixed_turn) for f in found.lessons] == [(1, 2)]
    assert found.open_problems == [] and found.unread_from is None
    (line,) = found.render()
    assert "c1, 2026-12-20" in line and "scope:windows-shell" in line


async def test_an_unfixed_failure_is_reported_as_unresolved():
    client = _Client(ReaderReport(open_problems=[PROBLEM]))

    (found,) = await read_chats(
        client, [_chat(last=1)], source=_Source(c1=FAILED_THEN_FIXED)
    )

    (line,) = found.render()
    assert line.startswith("unresolved (c1")


@pytest.mark.parametrize(
    "overrides, rejected",
    [
        ({"evidence_fix": "all 200 tests passed in CI"}, []),
        ({"evidence_fail": "a crash nobody saw happen"}, []),
        ({"evidence_fail": FIX, "evidence_fix": FAIL}, []),
        ({}, ["run python scripts with -X utf8"]),
    ],
    ids=["invented-fix", "invented-failure", "fix-before-failure", "rejected"],
)
async def test_a_lesson_the_conversation_does_not_show_is_dropped(overrides, rejected):
    client = _Client(ReaderReport(), ReaderReport(lessons=[_lesson(**overrides)]))

    (found,) = await read_chats(
        client, [_chat()], source=_Source(c1=FAILED_THEN_FIXED), rejected=rejected
    )

    assert found.lessons == []


async def test_a_fix_read_on_an_earlier_day_is_not_reported_again():
    turns = [*FAILED_THEN_FIXED, "USER: thanks"]
    client = _Client(ReaderReport(), ReaderReport(), ReaderReport(lessons=[_lesson()]))

    (found,) = await read_chats(
        client, [_chat(first=3, last=3)], source=_Source(c1=turns)
    )

    assert len(client.prompts) == 3
    assert found.lessons == []


async def test_one_failing_reader_does_not_stop_the_others():
    source = _Source(c1=["USER: a", "USER: broken"], c2=["USER: c"])

    class _Flaky:
        async def extract_with_schema(self, *, prompt, **_):
            if "broken" in prompt:
                raise RuntimeError("rate limited")
            return ReaderReport()

    broken, fine = await read_chats(
        _Flaky(), [_chat(), _chat("c2", 1, 1)], source=source
    )

    assert (broken.unread_from, fine.unread_from) == (2, None)


async def test_conversations_are_read_at_the_same_time_up_to_a_limit(monkeypatch):
    monkeypatch.setattr(source_readers, "MAX_READERS", 2)
    running = peak = 0

    class _Slow:
        async def extract_with_schema(self, **_):
            nonlocal running, peak
            running += 1
            peak = max(peak, running)
            await asyncio.sleep(0.01)
            running -= 1
            return ReaderReport()

    chats = [_chat(f"c{i}", 1, 1) for i in range(5)]

    await read_chats(
        _Slow(), chats, source=_Source(**{c.chat_id: ["x"] for c in chats})
    )

    assert peak == 2


async def test_out_of_time_leaves_the_rest_marked_unread(monkeypatch):
    monkeypatch.setattr(source_readers, "READ_BUDGET_S", 0)
    client = _Client()

    (found,) = await read_chats(client, [_chat()], source=_Source(c1=["a", "b"]))

    assert client.prompts == [] and found.unread_from == 1


async def test_the_dream_is_given_the_reports_and_what_was_not_read(monkeypatch):
    quiet = SourceChat("quiet", 1, 1, False, "2026-12-20")
    source = _Source(c1=FAILED_THEN_FIXED, c2=["USER: x"], quiet=["USER: hi"])
    files = {"/f/1": _chat(), "/f/2": _chat("c2", 1, 1), "/f/3": quiet}
    monkeypatch.setattr(source_readers, "SourceChats", lambda: source)
    monkeypatch.setattr(source_readers, "MAX_READERS", 1)

    class _Store:
        def read_rejected(self):
            return []

    class _Mgr:
        markdown_store = _Store()
        llm_client = _Client(
            ReaderReport(), ReaderReport(lessons=[_lesson()]), RuntimeError("down")
        )

    found, listed = await DreamRunner._read_conversations(_Mgr(), files)

    assert len(found) == 1 and found[0].startswith("lesson (c1")
    assert listed[0].startswith("/f/2: c2 ") and "[not read from turn 1]" in listed[0]
    assert [line.split()[1] for line in listed[1:]] == ["c1", "quiet"]
    assert not any("USER: hi" in prompt for prompt in _Mgr.llm_client.prompts)
