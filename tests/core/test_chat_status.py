import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient
from sqlmodel import select

from suzent.core import chat_status, focal_agent
from suzent.core.chat_status import (
    chat_state,
    judge_turn,
    list_chat_states,
    reopen_on_turn_start,
    set_resolved,
)
from suzent.database import ChatDatabase
from suzent.database.models import ChatModel
from suzent.routes.chat_routes import get_chat_states, set_chat_resolved


@pytest.fixture
def db(temp_db: ChatDatabase, monkeypatch: pytest.MonkeyPatch) -> ChatDatabase:
    for module in (chat_status, focal_agent):
        monkeypatch.setattr(module, "get_database", lambda: temp_db)
    monkeypatch.setattr(focal_agent, "running_chat_ids", lambda: set())
    monkeypatch.setattr(chat_status, "_pending_question_chats", lambda: set())
    return temp_db


@pytest.fixture
def project(db: ChatDatabase) -> str:
    return db.create_project("Website", "website")


def _states(project_id: str) -> dict[str, dict]:
    return {row["title"]: row for row in list_chat_states(project_id)}


async def test_question_changes_notify_with_current_wait_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from suzent.a2ui import pending

    waiting: list[bool] = []

    def record_wait(chat_id: str) -> None:
        waiting.append(chat_id in pending.chats_waiting())

    monkeypatch.setattr(pending, "notify_chat_status_changed", record_wait)
    first = pending.create("chat", "first")
    second = pending.create("chat", "second")
    assert pending.resolve("chat", "first", {"answer": "yes"})
    assert await first == {"answer": "yes"}
    second.cancel()
    await asyncio.sleep(0)
    assert waiting == [True, True, True, False]
    assert not pending.resolve("chat", "second", {})


def test_a_held_question_or_approval_beats_running_and_resolving() -> None:
    resolved = SimpleNamespace(resolved_at=datetime.now(timezone.utc))
    assert chat_state(
        running=True,
        holds_question=True,
        holds_approval=False,
        blocked_task=None,
        status=resolved,
    ) == ("waiting", "question", None)
    assert chat_state(
        running=True,
        holds_question=False,
        holds_approval=True,
        blocked_task=None,
        status=None,
    ) == ("waiting", "approval", None)
    assert chat_state(
        running=True,
        holds_question=False,
        holds_approval=False,
        blocked_task=None,
        status=resolved,
    ) == ("running", None, None)


def test_resolving_outranks_waits_read_from_tasks_and_replies() -> None:
    task = SimpleNamespace(waiting_reason="Pick a palette")
    judged = SimpleNamespace(
        resolved_at=None, waiting_on_user=True, waiting_reason="Wants a go-ahead"
    )
    kwargs = dict(running=False, holds_question=False, holds_approval=False)

    assert chat_state(**kwargs, blocked_task=task, status=judged) == (
        "waiting",
        "task",
        "Pick a palette",
    )
    assert chat_state(**kwargs, blocked_task=None, status=judged) == (
        "waiting",
        "reply",
        "Wants a go-ahead",
    )
    resolved = SimpleNamespace(
        resolved_at=datetime.now(timezone.utc), waiting_on_user=True
    )
    assert chat_state(**kwargs, blocked_task=task, status=resolved)[0] == "resolved"
    assert chat_state(**kwargs, blocked_task=None, status=None)[0] == "idle"


def test_board_rows_read_tasks_approvals_and_the_judged_reply(db, project) -> None:
    blocked = db.create_chat("Blocked", {}, project_id=project)
    task = db.create_task(project, "Pick", "", chat_id=blocked)
    db.update_task(
        task.id, status="blocked", waiting_kind="user", waiting_reason="Two palettes"
    )
    approval = db.create_chat(
        "Approval", {"_pending_approvals": [{"approvalId": "a"}]}, project_id=project
    )
    asked = db.create_chat("Asked", {}, project_id=project)
    db.update_chat_status(
        asked, waiting_on_user=True, waiting_reason="Go ahead?", summary="Plan ready"
    )
    db.create_chat("Quiet", {}, project_id=project)

    states = _states(project)

    assert states["Blocked"]["state"] == "waiting"
    assert states["Blocked"]["waitingKind"] == "task"
    assert states["Blocked"]["waitingReason"] == "Two palettes"
    assert states["Blocked"]["openTasks"] == 1
    assert states["Approval"]["waitingKind"] == "approval"
    assert states["Asked"]["waitingKind"] == "reply"
    assert states["Asked"]["summary"] == "Plan ready"
    assert states["Quiet"]["state"] == "idle"
    assert approval in {row["chatId"] for row in list_chat_states(project)}


def test_board_leaves_out_regent_sub_agents_and_long_quiet_chats(db, project) -> None:
    focal_agent.get_or_create_focal_chat()
    db.create_chat("Helper", {"platform": "subagent"}, project_id=project)
    old = db.create_chat("Old", {}, project_id=project)
    long_ago = datetime.now(timezone.utc) - timedelta(days=30)
    with db._session() as session:
        chat = session.get(ChatModel, old)
        chat.updated_at = long_ago
        session.add(chat)
        session.commit()

    titles = set(_states(project))

    assert titles == set()


def test_resolving_holds_until_a_new_turn_reopens_the_chat(db, project) -> None:
    chat_id = db.create_chat("Done", {}, project_id=project)
    db.update_chat_status(chat_id, waiting_on_user=True, waiting_reason="Go ahead?")

    assert set_resolved(chat_id, True)
    assert _states(project)["Done"]["state"] == "resolved"
    assert db.get_chat_status(chat_id).waiting_on_user is False

    reopen_on_turn_start(chat_id)

    assert _states(project)["Done"]["state"] == "idle"
    assert set_resolved("missing", True) is False


def _patch_judge(monkeypatch, model, complete, *, decision_model=None):
    class _Router:
        def get_model_id(self, role):
            if role == "decision_model":
                return decision_model
            assert role == "decision"
            return model

    class _Client:
        def __init__(self, model):
            pass

        async def complete(self, **kwargs):
            return await complete(**kwargs)

    monkeypatch.setattr("suzent.core.role_router.get_role_router", lambda: _Router())
    monkeypatch.setattr("suzent.llm.LLMClient", _Client)


def test_judging_a_turn_records_the_wait_and_a_summary(
    db, project, monkeypatch
) -> None:
    chat_id = db.create_chat("Plan", {}, project_id=project)
    set_resolved(chat_id, True)

    async def answer(**kwargs):
        assert "Which palette?" in kwargs["prompt"]
        return '{"waiting_on_user": true, "reason": "Pick a palette", "summary": "Two palettes ready"}'

    _patch_judge(monkeypatch, "cheap/model", answer)
    asyncio.run(judge_turn(chat_id, "Draft palettes", "Which palette?"))

    row = db.get_chat_status(chat_id)
    assert row.waiting_on_user is True
    assert row.waiting_reason == "Pick a palette"
    assert row.summary == "Two palettes ready"
    assert row.resolved_at is None


def test_a_failed_or_unreadable_judgement_keeps_the_last_record(
    db, project, monkeypatch
) -> None:
    chat_id = db.create_chat("Plan", {}, project_id=project)
    db.update_chat_status(chat_id, summary="Earlier")

    async def garbled(**kwargs):
        return "not json"

    _patch_judge(monkeypatch, "cheap/model", garbled)
    asyncio.run(judge_turn(chat_id, "hi", "reply"))
    assert db.get_chat_status(chat_id).summary == "Earlier"

    async def never(**kwargs):
        raise AssertionError("no model, no call")

    _patch_judge(monkeypatch, None, never)
    asyncio.run(judge_turn(chat_id, "hi", "reply"))
    assert db.get_chat_status(chat_id).summary == "Earlier"


def test_global_states_include_approvals_outside_regent_board(
    db: ChatDatabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    from suzent.routes import chat_routes

    monkeypatch.setattr(chat_routes, "get_database", lambda: db)
    chat_id = db.create_chat("Review", {"_pending_approvals": [{"toolCallId": "a"}]})
    client = TestClient(Starlette(routes=[Route("/focal/chats", get_chat_states)]))
    assert chat_id in client.get("/focal/chats").json()["approvalChatIds"]
    db.merge_chat_config(chat_id, {"_pending_approvals": []})
    assert chat_id not in client.get("/focal/chats").json()["approvalChatIds"]


def test_routes_list_states_and_resolve_chats(db, project) -> None:
    chat_id = db.create_chat("Plan", {}, project_id=project)
    app = Starlette(
        routes=[
            Route("/focal/chats", get_chat_states, methods=["GET"]),
            Route("/chats/{chat_id}/resolved", set_chat_resolved, methods=["POST"]),
        ]
    )
    client = TestClient(app)

    assert client.post(f"/chats/{chat_id}/resolved", json={}).status_code == 400
    assert (
        client.post("/chats/missing/resolved", json={"resolved": True}).status_code
        == 404
    )
    assert (
        client.post(f"/chats/{chat_id}/resolved", json={"resolved": True}).status_code
        == 200
    )

    body = client.get("/focal/chats", params={"project_id": project}).json()
    assert body["counts"]["resolved"] == 1
    assert body["chats"][0]["chatId"] == chat_id


def test_a_judgement_overtaken_by_a_newer_turn_is_dropped(
    db, project, monkeypatch
) -> None:
    chat_id = db.create_chat("Plan", {}, project_id=project)

    async def waiting(**kwargs):
        return '{"waiting_on_user": true, "reason": "Old question", "summary": "Old"}'

    _patch_judge(monkeypatch, "cheap/model", waiting)
    first = chat_status.begin_turn(chat_id)
    chat_status.begin_turn(chat_id)
    asyncio.run(judge_turn(chat_id, "hi", "reply", turn=first))

    assert db.get_chat_status(chat_id) is None


def test_a_string_where_the_boolean_belongs_is_unreadable(
    db, project, monkeypatch
) -> None:
    chat_id = db.create_chat("Plan", {}, project_id=project)

    async def stringly(**kwargs):
        return '{"waiting_on_user": "false", "summary": "Done"}'

    _patch_judge(monkeypatch, "cheap/model", stringly)
    asyncio.run(judge_turn(chat_id, "hi", "reply"))

    assert db.get_chat_status(chat_id) is None


def test_old_chats_still_waiting_stay_on_the_board(db, project) -> None:
    long_ago = datetime.now(timezone.utc) - timedelta(days=30)
    judged = db.create_chat("Judged", {}, project_id=project)
    db.update_chat_status(judged, waiting_on_user=True, waiting_reason="Go ahead?")
    approval = db.create_chat(
        "Approval", {"_pending_approvals": [{"approvalId": "a"}]}, project_id=project
    )
    db.create_chat("Old", {}, project_id=project)
    with db._session() as session:
        for chat in session.exec(select(ChatModel)).all():
            chat.updated_at = long_ago
            session.add(chat)
        session.commit()

    states = _states(project)

    assert set(states) == {"Judged", "Approval"}
    assert states["Judged"]["waitingKind"] == "reply"
    assert approval == states["Approval"]["chatId"]


def test_acp_turns_reopen_the_chat_and_get_judged(db, project, monkeypatch) -> None:
    from suzent.acp import runtime

    chat_id = db.create_chat("Agent", {}, project_id=project)
    set_resolved(chat_id, True)
    judged: list[tuple] = []

    async def fake_turn(*args, **kwargs):
        yield runtime._sse({"type": "TEXT_MESSAGE_CONTENT", "delta": "Which one?"})

    async def record(chat_id, message, reply, turn, typed_message=None):
        judged.append((message, reply, turn, typed_message))

    monkeypatch.setattr(runtime, "_run_acp_turn", fake_turn)
    monkeypatch.setattr(chat_status, "schedule_judgement", record)

    async def run() -> None:
        async for _ in runtime.stream_acp_turn(chat_id, "Pick a palette"):
            pass

    asyncio.run(run())

    assert db.get_chat_status(chat_id).resolved_at is None
    assert judged == [
        ("Pick a palette", "Which one?", chat_status._turns[chat_id], "Pick a palette")
    ]


def test_one_chat_can_be_asked_for_however_quiet_it_is(db, project) -> None:
    quiet = db.create_chat("Quiet", {}, project_id=project)
    db.create_chat("Other", {}, project_id=project)
    with db._session() as session:
        chat = session.get(ChatModel, quiet)
        chat.updated_at = datetime.now(timezone.utc) - timedelta(days=30)
        session.add(chat)
        session.commit()
    set_resolved(quiet, True)

    rows = list_chat_states(chat_id=quiet)

    assert [(row["title"], row["state"]) for row in rows] == [("Quiet", "resolved")]
    assert "Quiet" not in _states(project)


def test_quiet_chats_with_finished_tasks_leave_the_board(db, project) -> None:
    done = db.create_chat("Done", {}, project_id=project)
    db.create_task(project, "Ship", "", chat_id=done, status="completed")
    with db._session() as session:
        chat = session.get(ChatModel, done)
        chat.updated_at = datetime.now(timezone.utc) - timedelta(days=30)
        session.add(chat)
        session.commit()

    assert _states(project) == {}
    assert [row["chatId"] for row in list_chat_states(chat_id=done)] == [done]


def test_board_reads_configs_not_whole_chats(db, project, monkeypatch) -> None:
    db.create_chat("Plan", {}, project_id=project)

    def loads_whole_chat(_chat_id):
        raise AssertionError("the board loaded a whole chat")

    monkeypatch.setattr(db, "get_chat", loads_whole_chat)

    assert set(_states(project)) == {"Plan"}


def test_focal_chats_are_recognised_from_their_config(db, project) -> None:
    helper = db.create_chat("Regent copy", {"is_focal_agent": True}, project_id=project)
    plain = db.create_chat("Plan", {}, project_id=project)

    assert focal_agent.is_focal_chat_id(helper)
    assert not focal_agent.is_focal_chat_id(plain)
    assert not focal_agent.is_focal_chat_id("missing")
    assert db.get_chat_config("missing") is None


def test_pending_approval_chat_ids_excludes_archived_focal_and_cron(
    db, project
) -> None:
    active = db.create_chat(
        "Active", {"_pending_approvals": [{"id": "a1"}]}, project_id=project
    )
    archived = db.create_chat(
        "Archived", {"_pending_approvals": [{"id": "a2"}]}, project_id=project
    )
    db.update_chat(archived, archived=True)
    db.create_chat(
        "Focal",
        {"platform": focal_agent.FOCAL_PLATFORM, "_pending_approvals": [{"id": "a3"}]},
        chat_id=focal_agent.FOCAL_CHAT_ID,
        project_id=project,
    )
    db.create_chat(
        "FocalHelper",
        {"is_focal_agent": True, "_pending_approvals": [{"id": "a5"}]},
        project_id=project,
    )
    db.create_chat(
        "Cron",
        {"platform": "cron", "_pending_approvals": [{"id": "a4"}]},
        project_id=project,
    )

    assert db.pending_approval_chat_ids() == [active]
    assert [row["chatId"] for row in list_chat_states()] == [active]
    assert [row["chatId"] for row in list_chat_states(chat_id=archived)] == [archived]


def test_judging_keeps_the_users_words_and_passes_cross_chat_asks_to_regent(
    db, project, monkeypatch
) -> None:
    told: list[tuple] = []
    monkeypatch.setattr(
        focal_agent,
        "notify_focal_of_user_words",
        lambda *args: told.append(("words", *args)),
    )
    monkeypatch.setattr(
        focal_agent,
        "notify_focal_of_waiting_session",
        lambda *args: told.append(("waiting", *args)),
    )
    chat_id = db.create_chat("Plan", {}, project_id=project)

    async def answer(**kwargs):
        return (
            '{"waiting_on_user": false, "reason": "", "summary": "Paused", '
            '"for_regent": "Stop the deploy chat"}'
        )

    _patch_judge(monkeypatch, "cheap/model", answer)
    asyncio.run(judge_turn(chat_id, "这边先停，部署那个也停一下", "OK"))

    assert told == [
        ("words", chat_id, "这边先停，部署那个也停一下", "Stop the deploy chat")
    ]


def test_a_background_turn_left_waiting_tells_regent(db, project, monkeypatch) -> None:
    told: list[tuple] = []
    monkeypatch.setattr(
        focal_agent,
        "notify_focal_of_waiting_session",
        lambda *args: told.append(args),
    )
    chat_id = db.create_chat("Plan", {}, project_id=project)

    async def answer(**kwargs):
        return (
            '{"waiting_on_user": true, "reason": "Pick a region", "summary": "Ready"}'
        )

    _patch_judge(monkeypatch, "cheap/model", answer)
    asyncio.run(judge_turn(chat_id, "", "Which region?"))

    assert told == [(chat_id, "Pick a region", "Ready")]


def test_scheduling_a_judgement_keeps_the_users_words_first(db, project) -> None:
    chat_id = db.create_chat("Plan", {}, project_id=project)

    asyncio.run(chat_status.schedule_judgement(chat_id, "  ship it  now ", "", 1))

    row = db.get_chat_status(chat_id)
    assert row.user_words == "ship it now"
    assert row.user_words_at is not None


def test_injected_context_is_not_taken_for_the_users_words(
    db, project, monkeypatch
) -> None:
    told: list[tuple] = []
    monkeypatch.setattr(
        focal_agent,
        "notify_focal_of_waiting_session",
        lambda *args: told.append(args),
    )
    chat_id = db.create_chat("Plan", {}, project_id=project)

    async def answer(**kwargs):
        assert "Regent asked: ship it" in kwargs["prompt"]
        return '{"waiting_on_user": true, "reason": "Pick a region", "summary": ""}'

    _patch_judge(monkeypatch, "cheap/model", answer)
    asyncio.run(
        judge_turn(chat_id, "Regent asked: ship it", "Which region?", typed_message="")
    )
    asyncio.run(
        chat_status.schedule_judgement(chat_id, "Regent asked: ship it", "", 2, "")
    )

    assert told == [(chat_id, "Pick a region", None)]
    assert db.get_chat_status(chat_id).user_words is None


def test_a_wait_that_ends_lets_the_same_wait_be_told_again(
    db, project, monkeypatch
) -> None:
    chat_id = db.create_chat("Plan", {}, project_id=project)
    db.update_chat_status(chat_id, regent_told="waiting:Pick a region")

    async def answer(**kwargs):
        return '{"waiting_on_user": false, "reason": "", "summary": "Going"}'

    _patch_judge(monkeypatch, "cheap/model", answer)
    asyncio.run(judge_turn(chat_id, "us-east", "Deploying"))

    assert db.get_chat_status(chat_id).regent_told is None


def test_turn_outcome_classification_rejects_optional_followups_and_uses_headroom(
    db, project, monkeypatch
) -> None:
    chat_id = db.create_chat("Paper", {}, project_id=project)
    captured: list[dict] = []

    async def optional_answer(**kwargs):
        captured.append(kwargs)
        return (
            '{"turn_outcome": "optional_followup", "waiting_on_user": true, '
            '"reason": "Push to Overleaf?", "summary": "Split and compiled cleanly."}'
        )

    _patch_judge(monkeypatch, "gemini/gemini-4-hydrogen", optional_answer)
    asyncio.run(
        judge_turn(
            chat_id,
            "Split main.tex into sections",
            "Done and compiled cleanly. Want me to push to Overleaf?",
        )
    )

    assert captured[0]["max_tokens"] == chat_status.JUDGE_MAX_TOKENS
    assert captured[0]["max_tokens"] >= 1024
    row = db.get_chat_status(chat_id)
    assert row.waiting_on_user is False
    assert row.waiting_reason is None
    assert row.summary == "Split and compiled cleanly."


def test_regent_dispatch_judge_prompt_strips_reminder_shell_and_includes_bound_task(
    db, project, monkeypatch
) -> None:
    from suzent.core.system_reminder import wrap_in_system_reminder

    chat_id = db.create_chat(
        "Color alignment",
        {"spawned_by_focal": True, "parent_chat_id": focal_agent.FOCAL_CHAT_ID},
        project_id=project,
    )
    task = db.create_task(
        project,
        "Align Regent status colors",
        "Check all indicators",
        chat_id=chat_id,
        status="in_progress",
    )
    raw_trigger = (
        "[Agent message from Regent (focal-suzent)]\n"
        "<!-- suzent-agent-inbox:msg_abc123 -->\n"
        "[The user's own words to Regent]\nAlign colors?\n\n"
        "[Regent's note]\nReport options A/B first."
    )
    wrapped = wrap_in_system_reminder(raw_trigger, display_trigger=raw_trigger)
    prompts: list[str] = []

    async def blocked_answer(**kwargs):
        prompts.append(kwargs["prompt"])
        return (
            '{"turn_outcome": "blocked_on_user", "reason": "Choose Option A or B", '
            '"summary": "Options A/B ready for sign-off."}'
        )

    _patch_judge(monkeypatch, "cheap/model", blocked_answer)
    asyncio.run(
        judge_turn(
            chat_id,
            wrapped,
            "Please confirm Option A or Option B before I edit code.",
            typed_message="",
        )
    )

    assert len(prompts) == 1
    assert "Origin: regent_dispatch" in prompts[0]
    assert f"#{task.id} [in_progress] Align Regent status colors" in prompts[0]
    assert "DISPATCH / TRIGGER MESSAGE:" in prompts[0]
    assert "suzent-agent-inbox" not in prompts[0]
    assert "<system-reminder" not in prompts[0]
    row = db.get_chat_status(chat_id)
    assert row.waiting_on_user is True
    assert row.waiting_reason == "Choose Option A or B"


def test_decision_model_gates_waiting_on_confidence_and_recovers_failed_chat_judge(
    db, project, monkeypatch
) -> None:
    from suzent.core.decisions import Decided

    chat_id = db.create_chat("Design", {}, project_id=project)

    async def chat_says_waiting(**kwargs):
        return (
            '{"turn_outcome": "blocked_on_user", "reason": "Want more?", '
            '"summary": "Answered the question."}'
        )

    # Low-confidence decision model verdict rejects soft waiting.
    async def low_conf_decide(output_type, state, *, instructions, model=None):
        return Decided(
            output=output_type(turn_outcome="blocked_on_user"),
            confidence={"turn_outcome": 0.52},
            model_id="gemini/gemini-decision-1",
        )

    _patch_judge(
        monkeypatch,
        "cheap/model",
        chat_says_waiting,
        decision_model="gemini/gemini-decision-1",
    )
    monkeypatch.setattr("suzent.core.decisions.decide", low_conf_decide)
    asyncio.run(judge_turn(chat_id, "Explain X", "Here is X. Want to explore Y?"))

    row = db.get_chat_status(chat_id)
    assert row.waiting_on_user is False
    assert row.waiting_reason is None
    assert row.summary == "Answered the question."

    # High-confidence decision model still marks waiting even if chat judge returns None.
    async def broken_chat(**kwargs):
        return None

    async def high_conf_decide(output_type, state, *, instructions, model=None):
        return Decided(
            output=output_type(turn_outcome="blocked_on_user"),
            confidence={"turn_outcome": 0.91},
            model_id="gemini/gemini-decision-1",
        )

    _patch_judge(
        monkeypatch,
        "cheap/model",
        broken_chat,
        decision_model="gemini/gemini-decision-1",
    )
    monkeypatch.setattr("suzent.core.decisions.decide", high_conf_decide)
    asyncio.run(judge_turn(chat_id, "", "Pick Option A or B", typed_message=""))

    row = db.get_chat_status(chat_id)
    assert row.waiting_on_user is True
    assert row.summary == "Answered the question."


def test_reply_wait_decays_after_ttl_while_hard_waits_persist(db, project) -> None:
    now = datetime.now(timezone.utc)
    expired_recent = db.create_chat("ExpiredRecent", {}, project_id=project)
    expired_old = db.create_chat("ExpiredOld", {}, project_id=project)
    fresh_reply = db.create_chat("FreshReply", {}, project_id=project)
    old_task_chat = db.create_chat("OldBlockedTask", {}, project_id=project)
    old_approval = db.create_chat(
        "OldApproval", {"_pending_approvals": [{"approvalId": "a"}]}, project_id=project
    )

    task = db.create_task(project, "Sign off", "", chat_id=old_task_chat)
    db.update_task(
        task.id, status="blocked", waiting_kind="user", waiting_reason="Need choice"
    )
    db.update_chat_status(
        expired_recent,
        waiting_on_user=True,
        waiting_reason="Push?",
        judged_at=now - chat_status.REPLY_WAIT_TTL - timedelta(hours=2),
    )
    db.update_chat_status(
        expired_old,
        waiting_on_user=True,
        waiting_reason="Paste file?",
        judged_at=now - timedelta(days=12),
    )
    db.update_chat_status(
        fresh_reply,
        waiting_on_user=True,
        waiting_reason="Choose A or B",
        judged_at=now - timedelta(hours=6),
    )

    with db._session() as session:
        for cid, age in (
            (expired_recent, timedelta(days=3)),
            (expired_old, timedelta(days=12)),
            (old_task_chat, timedelta(days=20)),
            (old_approval, timedelta(days=20)),
        ):
            chat = session.get(ChatModel, cid)
            chat.updated_at = now - age
            session.add(chat)
        session.commit()

    states = _states(project)

    # Fresh reply wait stays in WAITING ON YOU.
    assert states["FreshReply"]["state"] == "waiting"
    assert states["FreshReply"]["waitingKind"] == "reply"
    # Expired (< 7d) reply wait decays to idle instead of sitting in WAITING ON YOU.
    assert states["ExpiredRecent"]["state"] == "idle"
    assert states["ExpiredRecent"]["waitingKind"] is None
    # Expired (> 7d) reply wait drops off the board completely.
    assert "ExpiredOld" not in states
    # Hard waits (blocked task, approval) never expire.
    assert states["OldBlockedTask"]["state"] == "waiting"
    assert states["OldBlockedTask"]["waitingKind"] == "task"
    assert states["OldApproval"]["state"] == "waiting"
    assert states["OldApproval"]["waitingKind"] == "approval"


def test_judge_turn_requests_headroom_and_parses_long_cjk_json(
    db, project, monkeypatch
) -> None:
    chat_id = db.create_chat("PR Review", {}, project_id=project)
    captured: dict = {}

    async def answer(**kwargs):
        captured.update(kwargs)
        return (
            '{"waiting_on_user": false, "reason": "", '
            '"summary": "已创建 PR #1049 并通过本地检查，正在等待 GitHub Actions CI 与 Codex Review 完成后向用户汇报结果。", '
            '"for_regent": ""}'
        )

    _patch_judge(monkeypatch, "gemini/gemini-3-flash-preview", answer)
    asyncio.run(judge_turn(chat_id, "修好并提 PR", "已创建 PR #1049，等待 CI。"))

    assert captured["max_tokens"] == chat_status.JUDGE_MAX_TOKENS
    assert captured["max_tokens"] >= 512
    assert captured["reasoning_effort"] == "none"
    row = db.get_chat_status(chat_id)
    assert row is not None
    assert row.waiting_on_user is False
    assert "PR #1049" in row.summary
    assert "Codex Review" in row.summary
