"""Regent's to-do cards: what a turn leaves for the user, and answering it."""

import json
from types import SimpleNamespace

import pytest
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from suzent.core import chat_status, focal_agent, regent_todos
from suzent.core.chat_status import begin_turn, judge_turn, set_resolved
from suzent.core.regent_todos import TodoDraft, attach_todos, note_surface
from suzent.database import ChatDatabase
from suzent.routes import chat_routes


@pytest.fixture
def db(temp_db: ChatDatabase, monkeypatch: pytest.MonkeyPatch) -> ChatDatabase:
    for module in (chat_status, focal_agent, regent_todos, chat_routes):
        monkeypatch.setattr(module, "get_database", lambda: temp_db)
    monkeypatch.setattr(focal_agent, "running_chat_ids", lambda: set())
    monkeypatch.setattr(chat_status, "_pending_question_chats", lambda: set())
    return temp_db


@pytest.fixture
def chat_id(db: ChatDatabase) -> str:
    project = db.create_project("Website", "website")
    return db.create_chat("Sidebar", {}, project_id=project)


@pytest.fixture
def judge(monkeypatch: pytest.MonkeyPatch):
    """Judge one turn of a chat with a canned Decision model answer."""
    from suzent.core import decisions, role_router
    from suzent import llm

    monkeypatch.setattr(decisions, "configured_decision_model", lambda: None)
    monkeypatch.setattr(
        role_router,
        "get_role_router",
        lambda: SimpleNamespace(get_model_id=lambda role: "cheap/model"),
    )

    async def run(chat_id: str, answer: dict, message: str = "") -> None:
        async def complete(self, **kwargs):
            return json.dumps(answer)

        monkeypatch.setattr(llm.LLMClient, "complete", complete)
        await judge_turn(chat_id, message, "Done.", typed_message=message)

    return run


def _todo(chat_id: str) -> dict | None:
    rows = attach_todos(chat_status.list_chat_states())
    return next(row for row in rows if row["chatId"] == chat_id).get("todo")


DECIDE = {
    "turn_outcome": "blocked_on_user",
    "reason": "Pick a layout",
    "summary": "Both layouts are ready",
    "todo": {
        "title": "Which sidebar layout?",
        "options": ["Use B", "Use A"],
        "outcome": "Only this screen changes.",
        "facts": [{"label": "iOS build", "value": "not run"}],
    },
}


async def test_a_turn_that_stops_for_the_user_leaves_a_card(chat_id, judge) -> None:
    await judge(chat_id, DECIDE)
    todo = _todo(chat_id)
    assert todo["kind"] == "decide"
    assert todo["title"] == "Which sidebar layout?"
    assert todo["options"] == ["Use B", "Use A"]
    assert todo["body"]["type"] == "kv"
    assert todo["body"]["entries"][0]["value"] == "not run"


async def test_finished_work_is_a_review_without_counting_as_waiting(
    chat_id, judge
) -> None:
    await judge(
        chat_id,
        {
            "turn_outcome": "optional_followup",
            "summary": "Fixed, not merged",
            "to_review": True,
            "todo": {"title": "Open a PR for the fix?", "options": ["Open the PR"]},
        },
    )
    row = chat_status.list_chat_states()[0]
    assert row["state"] == "idle"
    assert _todo(chat_id)["kind"] == "review"


async def test_an_ordinary_answer_leaves_nothing(chat_id, judge) -> None:
    await judge(chat_id, {"turn_outcome": "completed", "summary": "Explained it"})
    assert _todo(chat_id) is None


async def test_what_the_agent_rendered_becomes_the_body(chat_id, judge) -> None:
    turn = {"type": "image", "src": "a.png"}
    note_surface(chat_id, turn)
    note_surface(chat_id, {"type": "card", "children": [{"type": "button"}]})
    await judge(chat_id, DECIDE)
    assert _todo(chat_id)["body"] == turn


async def test_a_surface_from_an_earlier_turn_is_not_reused(chat_id, judge) -> None:
    note_surface(chat_id, {"type": "image", "src": "old.png"})
    begin_turn(chat_id)
    await judge(chat_id, DECIDE)
    assert _todo(chat_id)["body"]["type"] == "kv"


async def test_a_chat_blocked_on_a_user_task_still_shows_its_card(
    db, chat_id, judge
) -> None:
    project_id = db.get_chat(chat_id).project_id
    task = db.create_task(project_id, "Pick a layout", "", chat_id=chat_id)
    db.update_task(
        task.id, status="blocked", waiting_kind="user", waiting_reason="Which one?"
    )
    await judge(chat_id, DECIDE)
    assert chat_status.list_chat_states()[0]["waitingKind"] == "task"
    assert _todo(chat_id)["options"] == ["Use B", "Use A"]


async def test_replying_or_resolving_clears_the_card(db, chat_id, judge) -> None:
    await judge(chat_id, DECIDE)
    begin_turn(chat_id)
    assert db.open_todos([chat_id])
    # Closed as the turn starts, so one that fails cannot bring the card back.
    begin_turn(chat_id, "Use B")
    assert db.open_todos([chat_id]) == {}

    await judge(chat_id, DECIDE)
    assert set_resolved(chat_id, True)
    assert db.open_todos([chat_id]) == {}


async def test_a_background_turn_keeps_an_unanswered_card(db, chat_id, judge) -> None:
    await judge(chat_id, DECIDE)
    await judge(chat_id, {"turn_outcome": "completed", "summary": "Checked in"})
    assert db.open_todos([chat_id])[chat_id].title == "Which sidebar layout?"


def test_a_malformed_card_keeps_what_it_can() -> None:
    draft = TodoDraft.model_validate(
        {
            "title": 3,
            "options": ["Yes", "Yes", 7, "x" * 41, "No"],
            "facts": ["bad", {"label": "Tests"}, {"label": "Cost", "value": 3}],
        }
    )
    assert draft.title == ""
    assert draft.options == ["Yes", "7", "No"]
    assert [(f.label, f.value) for f in draft.facts] == [("Cost", "3")]


async def test_a_bad_card_does_not_cost_the_chat_its_judgement(chat_id, judge) -> None:
    await judge(chat_id, {**DECIDE, "todo": "nonsense"})
    row = chat_status.list_chat_states()[0]
    assert (row["state"], row["waitingReason"]) == ("waiting", "Pick a layout")
    assert _todo(chat_id)["title"] == "Pick a layout"


@pytest.fixture
def client(db, monkeypatch) -> TestClient:
    from suzent.api import resources

    monkeypatch.setattr(resources, "get_database", lambda: db)
    monkeypatch.setattr(resources, "turn_config", lambda chat_id, model: ({}, True))
    return TestClient(
        Starlette(
            routes=[
                Route(
                    "/focal/todos/{todo_id:int}/answer",
                    chat_routes.answer_todo,
                    methods=["POST"],
                ),
                Route(
                    "/focal/todos/{todo_id:int}/dismiss",
                    chat_routes.dismiss_todo,
                    methods=["POST"],
                ),
            ]
        )
    )


async def test_answering_sends_only_what_the_card_showed_and_only_once(
    db, chat_id, judge, client, monkeypatch
) -> None:
    await judge(chat_id, DECIDE)
    todo_id = _todo(chat_id)["id"]
    sent: list[dict] = []

    async def send(request):
        sent.append(await request.json())
        return JSONResponse({}, status_code=202)

    monkeypatch.setattr(chat_routes, "chat_send", send)
    url = f"/focal/todos/{todo_id}/answer"
    assert client.post(url, json={"option": 5}).status_code == 400
    assert client.post(url, json={"option": True}).status_code == 400
    assert client.post(url, json={"option": 0}).status_code == 202
    assert client.post(url, json={"option": 0}).status_code == 409
    assert [(s["chat_id"], s["message"]) for s in sent] == [
        (chat_id, "> Which sidebar layout?\n\nUse B")
    ]


async def test_an_answer_the_chat_refused_can_be_given_again(
    db, chat_id, judge, client, monkeypatch
) -> None:
    await judge(chat_id, DECIDE)
    todo_id = _todo(chat_id)["id"]

    async def busy(request):
        return JSONResponse({"error": "busy"}, status_code=409)

    monkeypatch.setattr(chat_routes, "chat_send", busy)
    assert (
        client.post(f"/focal/todos/{todo_id}/answer", json={"option": 0}).status_code
        == 409
    )
    assert db.open_todos([chat_id])[chat_id].id == todo_id


async def test_dismissing_takes_the_card_off(db, chat_id, judge, client) -> None:
    await judge(chat_id, DECIDE)
    todo_id = _todo(chat_id)["id"]
    assert client.post(f"/focal/todos/{todo_id}/dismiss").status_code == 200
    assert db.open_todos([chat_id]) == {}
    assert client.post("/focal/todos/999/dismiss").status_code == 404


async def test_deleting_a_chat_deletes_its_cards(db, chat_id, judge) -> None:
    await judge(chat_id, DECIDE)
    todo_id = _todo(chat_id)["id"]
    db.delete_chat(chat_id)
    assert db.get_todo(todo_id) is None
