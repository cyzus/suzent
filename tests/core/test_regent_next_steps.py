"""Next steps Regent suggests: making, starting and turning them down."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from suzent.core import (
    chat_status,
    focal_agent,
    heartbeat,
    regent_next_steps,
    regent_todos,
)
from suzent.core.focal_agent import (
    DEFAULT_FOCAL_HEARTBEAT,
    FOCAL_CHAT_ID,
    build_focal_board,
    focal_check_in_guidance,
    get_or_create_focal_chat,
    record_focal_heartbeat_done,
    should_run_focal_heartbeat,
)
from suzent.core.heartbeat import HeartbeatRunner
from suzent.core.regent_next_steps import open_next_steps
from suzent.database import ChatDatabase
from suzent.database.models import NextStepModel, TodoItemModel
from suzent.routes import chat_routes
from suzent.tools.base import ToolErrorCode
from suzent.tools.focal import board
from suzent.tools.focal.board import FocalBoardTool, NextStep


@pytest.fixture
def db(
    temp_db: ChatDatabase, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> ChatDatabase:
    from suzent.config import CONFIG

    monkeypatch.setattr(CONFIG, "sandbox_data_path", str(tmp_path))
    for module in (
        chat_status,
        focal_agent,
        board,
        heartbeat,
        regent_next_steps,
        regent_todos,
        chat_routes,
    ):
        monkeypatch.setattr(module, "get_database", lambda: temp_db)
    monkeypatch.setattr("suzent.database.get_database", lambda: temp_db)
    monkeypatch.setattr(focal_agent, "running_chat_ids", lambda: set())
    monkeypatch.setattr(chat_status, "_pending_question_chats", lambda: set())
    get_or_create_focal_chat()
    return temp_db


def _suggest(*steps: NextStep, chat_id: str = FOCAL_CHAT_ID):
    ctx = SimpleNamespace(deps=SimpleNamespace(chat_id=chat_id))
    return FocalBoardTool().forward(
        ctx, action="suggest_next_steps", next_steps=list(steps)
    )


IOS = NextStep(title="Run the iOS build", why="It was skipped", project="app")


def test_each_call_replaces_what_is_on_the_panel(db) -> None:
    db.create_project("App", "app")
    assert _suggest(IOS).success
    assert _suggest(NextStep(title="Write the notes", why="Release is due")).success
    assert [step["title"] for step in open_next_steps()] == ["Write the notes"]
    assert _suggest().success
    assert open_next_steps() == []


def test_only_regent_suggests_and_only_for_projects_it_can_see(db) -> None:
    assert _suggest(IOS, chat_id="other").error_code == ToolErrorCode.PERMISSION_DENIED
    assert _suggest(IOS).error_code == ToolErrorCode.NOT_FOUND


def test_old_suggestions_leave_the_panel(db) -> None:
    old = datetime.now(timezone.utc) - timedelta(days=3)
    db.replace_next_steps([NextStepModel(title="Old", why="Then", created_at=old)])
    assert open_next_steps() == []


def test_a_check_in_looks_for_next_steps_when_there_is_work(db) -> None:
    assert should_run_focal_heartbeat(DEFAULT_FOCAL_HEARTBEAT) is False
    project = db.create_project("App", "app")
    db.create_chat("Approvals", {}, project_id=project)
    assert should_run_focal_heartbeat(DEFAULT_FOCAL_HEARTBEAT) is True

    # Nothing worth suggesting: not asked again while nothing moves.
    assert "suggest_next_steps" in focal_check_in_guidance()
    record_focal_heartbeat_done(FOCAL_CHAT_ID)
    assert should_run_focal_heartbeat(DEFAULT_FOCAL_HEARTBEAT) is False

    _suggest(IOS)
    assert focal_agent._heartbeat_findings(datetime.now(timezone.utc)) == []


def test_next_steps_are_due_again_once_work_moves_on(db) -> None:
    def due(now: datetime, active: datetime, state: str = "idle") -> bool:
        chats = [{"state": state, "lastActiveAt": active.isoformat()}]
        return regent_next_steps.suggestions_due(now, chats, looked)

    looked = datetime.now(timezone.utc)
    soon, later = looked + timedelta(hours=1), looked + timedelta(hours=4)
    assert due(later, active=soon)
    assert not due(later, active=soon, state="running")
    assert not due(later, active=looked - timedelta(minutes=5))
    assert not due(looked + timedelta(hours=2), active=soon)

    # A suggestion still on the panel is not replaced by a check-in.
    _suggest(NextStep(title="Write the notes", why="Release is due"))
    assert not due(later, active=soon)
    db.close_next_step(open_next_steps()[0]["id"], "started")
    assert due(later, active=soon)


def test_looking_for_next_steps_does_not_raise_other_findings_again(
    db, monkeypatch
) -> None:
    project = db.create_project("App", "app")
    chat_id = db.create_chat("Approvals", {}, project_id=project)
    db.create_task(project, "Ship", "", chat_id=chat_id)
    monkeypatch.setattr(focal_agent, "STALL_AFTER", timedelta(0))
    findings = focal_agent._heartbeat_findings(datetime.now(timezone.utc))
    assert findings == ["next-steps", f"stalled:{chat_id}"]

    focal_check_in_guidance()
    record_focal_heartbeat_done(FOCAL_CHAT_ID)
    assert should_run_focal_heartbeat(DEFAULT_FOCAL_HEARTBEAT) is False


def test_work_that_moves_on_during_a_check_in_still_counts(db) -> None:
    assert focal_check_in_guidance() == ""
    project = db.create_project("App", "app")
    db.create_chat("Approvals", {}, project_id=project)

    # The check-in was not asked for next steps, so it has not looked for them.
    record_focal_heartbeat_done(FOCAL_CHAT_ID)
    assert should_run_focal_heartbeat(DEFAULT_FOCAL_HEARTBEAT) is True


def test_an_edited_checklist_is_asked_for_next_steps_too(db) -> None:
    path = db.get_project_dir(FOCAL_CHAT_ID) / "heartbeat.md"
    path.write_text("# mine\n- check email\n", encoding="utf-8")
    project = db.create_project("App", "app")
    db.create_chat("Approvals", {}, project_id=project)
    runner = HeartbeatRunner()

    def prompt(chat_id: str = FOCAL_CHAT_ID) -> str:
        return runner.build_heartbeat_reminder(
            chat_id, runner.read_instructions(FOCAL_CHAT_ID)
        )

    asked = prompt()
    # The user's list comes last and is told to win.
    assert asked.index("suggest_next_steps") < asked.index("- check email")
    assert "suggest_next_steps" not in prompt("another-chat")

    # An edited list runs at every check-in, but is asked only once.
    record_focal_heartbeat_done(FOCAL_CHAT_ID)
    assert "suggest_next_steps" not in prompt()
    assert "- check email" in prompt()
    assert path.read_text(encoding="utf-8") == "# mine\n- check email\n"


def test_the_checklist_file_holds_none_of_our_own_guidance() -> None:
    assert "suggest_next_steps" not in DEFAULT_FOCAL_HEARTBEAT
    assert "LEFT TO REVIEW" not in DEFAULT_FOCAL_HEARTBEAT


def test_finished_work_nobody_looked_at_is_raised_after_a_while(
    db, monkeypatch
) -> None:
    project = db.create_project("App", "app")
    chat_id = db.create_chat("Approvals", {}, project_id=project)
    _suggest(IOS)
    item = db.replace_chat_todo(
        TodoItemModel(chat_id=chat_id, kind="review", title="Open a PR?")
    )
    now = datetime.now(timezone.utc)
    assert focal_agent._heartbeat_findings(now) == []
    later = now + focal_agent.REMIND_REVIEW_AFTER + timedelta(minutes=1)
    assert focal_agent._heartbeat_findings(later) == [f"review:{item.id}"]
    assert "LEFT TO REVIEW: Open a PR?" in build_focal_board()

    monkeypatch.setattr(focal_agent, "REMIND_REVIEW_AFTER", timedelta(0))
    assert "LEFT TO REVIEW" in focal_check_in_guidance()
    record_focal_heartbeat_done(FOCAL_CHAT_ID)
    assert focal_check_in_guidance() == ""


def test_a_dismissal_lasts_two_weeks_from_when_it_was_made(db) -> None:
    long_ago = datetime.now(timezone.utc) - timedelta(days=15)
    db.replace_next_steps([NextStepModel(title="Old", why="Then", created_at=long_ago)])
    step_id = db.next_steps_since(long_ago)[0].id
    db.close_next_step(step_id, "dismissed")
    assert regent_next_steps.dismissed_titles() == ["Old"]


@pytest.fixture
def client(db, monkeypatch) -> TestClient:
    from suzent.api import resources

    monkeypatch.setattr(resources, "turn_config", lambda chat_id, model: ({}, True))
    return TestClient(
        Starlette(
            routes=[
                Route(
                    "/focal/next-steps/{step_id:int}/start",
                    chat_routes.start_next_step,
                    methods=["POST"],
                ),
                Route(
                    "/focal/next-steps/{step_id:int}/dismiss",
                    chat_routes.dismiss_next_step,
                    methods=["POST"],
                ),
            ]
        )
    )


def test_starting_tells_regent_once_in_the_words_on_the_card(
    db, client, monkeypatch
) -> None:
    db.create_project("App", "app")
    _suggest(IOS)
    step_id = open_next_steps()[0]["id"]
    sent: list[dict] = []
    status = 409

    async def send(request):
        sent.append(await request.json())
        return JSONResponse({}, status_code=status)

    monkeypatch.setattr(chat_routes, "chat_send", send)
    url = f"/focal/next-steps/{step_id}/start"
    assert client.post(url).status_code == 409
    assert [step["id"] for step in open_next_steps()] == [step_id]

    status = 202
    assert client.post(url).status_code == 202
    assert client.post(url).status_code == 409
    assert len(sent) == 2
    assert (sent[-1]["chat_id"], sent[-1]["message"]) == (
        FOCAL_CHAT_ID,
        "Run the iOS build\n\n> App: It was skipped",
    )
    assert open_next_steps() == []


def test_a_next_step_turned_down_is_not_suggested_again(db, client) -> None:
    db.create_project("App", "app")
    _suggest(IOS)
    step_id = open_next_steps()[0]["id"]
    assert client.post(f"/focal/next-steps/{step_id}/dismiss").status_code == 200
    assert _suggest(IOS).error_code == ToolErrorCode.INVALID_ARGUMENT
    assert "Turned down: Run the iOS build" in build_focal_board()
    assert client.post("/focal/next-steps/999/dismiss").status_code == 404
