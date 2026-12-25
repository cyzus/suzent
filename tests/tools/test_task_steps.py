"""Steps are a chat's own checklist; tasks are durable project work."""

from types import SimpleNamespace

import pytest
from sqlalchemy import text

from suzent.core.goals import _open_project_tasks
from suzent.routes.goal_task_routes import _project_kanban
from suzent.tools.plan_hooks import _build_plan_reminder
from suzent.tools.tasks import task_update_tool
from suzent.tools.tasks.task_create_tool import TaskCreateTool, TaskInput
from suzent.tools.tasks.task_list_tool import TaskListTool
from suzent.tools.tasks.task_update_tool import TaskUpdate, TaskUpdateTool


@pytest.fixture
def chat(temp_db, monkeypatch):
    for module in (
        "suzent.tools.tasks.task_create_tool",
        "suzent.tools.tasks.task_update_tool",
        "suzent.tools.tasks.task_list_tool",
        "suzent.tools.plan_hooks",
        "suzent.routes.goal_task_routes",
    ):
        monkeypatch.setattr(f"{module}.get_database", lambda: temp_db)
    monkeypatch.setattr("suzent.database.get_database", lambda: temp_db)
    notices: list[tuple[str, str]] = []
    monkeypatch.setattr(
        task_update_tool,
        "notify_focal_of_blocked_task",
        lambda task, chat_id: notices.append(("blocked", chat_id)),
    )
    monkeypatch.setattr(
        task_update_tool,
        "notify_focal_of_finished_session",
        lambda chat_id: notices.append(("finished", chat_id)),
    )
    project_id = temp_db.create_project("Steps", "steps")
    chat_id = temp_db.create_chat("Build", {}, project_id=project_id)
    other_id = temp_db.create_chat("Other", {}, project_id=project_id)
    return SimpleNamespace(
        db=temp_db,
        project_id=project_id,
        id=chat_id,
        other_id=other_id,
        ctx=SimpleNamespace(deps=SimpleNamespace(chat_id=chat_id)),
        other_ctx=SimpleNamespace(deps=SimpleNamespace(chat_id=other_id)),
        notices=notices,
    )


def _create(chat, *titles, kind="step", keep_steps=False):
    result = TaskCreateTool().forward(
        chat.ctx, [TaskInput(title=t, kind=kind) for t in titles], keep_steps
    )
    assert result.success, result.message
    return [
        next(i for i in reversed(_items(chat)) if i.title == title) for title in titles
    ]


def _items(chat):
    return chat.db.list_tasks(
        chat.project_id,
        include_completed=True,
        include_cancelled=True,
        steps_for_chat=chat.id,
    )


def test_steps_stay_out_of_everything_project_wide(chat) -> None:
    _create(chat, "Read the code")

    assert _open_project_tasks(chat.db, chat.project_id) == []
    assert _project_kanban(chat.project_id)["tasks"] == []
    assert _build_plan_reminder(chat.other_id) is None
    assert "Read the code" not in TaskListTool().forward(chat.other_ctx).message

    assert "Read the code" in _build_plan_reminder(chat.id)
    assert "Read the code" in TaskListTool().forward(chat.ctx).message


def test_a_new_step_list_replaces_the_old_one_but_not_tasks(chat) -> None:
    _create(chat, "Ship release", kind="task")
    _create(chat, "Old step")
    _create(chat, "New step")
    assert [i.title for i in _items(chat)] == ["Ship release", "New step"]

    _create(chat, "Extra step", keep_steps=True)
    assert [i.title for i in _items(chat)] == ["Ship release", "New step", "Extra step"]


def test_one_call_finishes_a_step_and_starts_the_next(chat) -> None:
    first, second = _create(chat, "Read", "Edit")

    result = TaskUpdateTool().forward(
        chat.ctx,
        [
            TaskUpdate(task_id=first.id, status="completed"),
            TaskUpdate(task_id=second.id, status="in_progress"),
        ],
    )

    assert result.success
    assert [i.status for i in _items(chat)] == ["completed", "in_progress"]
    assert chat.notices == []


def test_one_bad_entry_saves_nothing(chat) -> None:
    (step,) = _create(chat, "Read")

    result = TaskUpdateTool().forward(
        chat.ctx,
        [
            TaskUpdate(task_id=step.id, status="completed"),
            TaskUpdate(task_id=9999, status="completed"),
        ],
    )

    assert not result.success
    assert chat.db.get_task(step.id).status == "pending"


def test_the_same_task_twice_in_one_call_is_refused(chat) -> None:
    (step,) = _create(chat, "Read")
    update = TaskUpdate(task_id=step.id, status="completed")
    assert not TaskUpdateTool().forward(chat.ctx, [update, update]).success


def test_another_chats_step_cannot_be_updated(chat) -> None:
    (step,) = _create(chat, "Read")
    result = TaskUpdateTool().forward(
        chat.other_ctx, [TaskUpdate(task_id=step.id, status="completed")]
    )
    assert not result.success


def test_a_blocked_step_becomes_a_task_that_survives_replacement(chat) -> None:
    (step,) = _create(chat, "Confirm the palette")

    TaskUpdateTool().forward(
        chat.ctx,
        [TaskUpdate(task_id=step.id, status="blocked", waiting_kind="user")],
    )
    _create(chat, "Something else")

    assert chat.db.get_task(step.id).kind == "task"
    assert chat.notices == [("blocked", chat.id)]


def test_finishing_several_tasks_notifies_once(chat) -> None:
    tasks = _create(chat, "Draft", "Review", kind="task")
    result = TaskUpdateTool().forward(
        chat.ctx, [TaskUpdate(task_id=t.id, status="completed") for t in tasks]
    )
    assert chat.notices == [("finished", chat.id)]
    assert "All project tasks completed" in result.message


def test_steps_take_no_part_in_dependencies(chat) -> None:
    (step,) = _create(chat, "Read")
    (task,) = _create(chat, "Ship", kind="task")

    assert (
        not TaskCreateTool()
        .forward(chat.ctx, [TaskInput(title="Next", blocked_by=[task.id])])
        .success
    )
    assert (
        not TaskCreateTool()
        .forward(chat.ctx, [TaskInput(title="Next", kind="task", blocked_by=[step.id])])
        .success
    )
    assert (
        not TaskUpdateTool()
        .forward(chat.ctx, [TaskUpdate(task_id=task.id, add_blocked_by=[step.id])])
        .success
    )
    # A refused create must not have cleared the current checklist.
    assert chat.db.get_task(step.id) is not None


def test_a_long_checklist_is_capped_in_the_reminder(chat) -> None:
    _create(chat, *(f"Step {i} " + "x" * 300 for i in range(40)))
    reminder = _build_plan_reminder(chat.id)
    assert "25 more step(s)" in reminder
    assert len(reminder) < 2500


def test_unchanged_steps_are_not_repeated(chat) -> None:
    _create(chat, "Read the code", "Write the fix")
    full = _build_plan_reminder(chat.id)
    again = _build_plan_reminder(chat.id, [full])
    assert "Write the fix" in full and "Write the fix" not in again
    assert "[CURRENT STEPS] Unchanged" in again and "Read the code" in again

    chat.db.update_task(_items(chat)[0].id, status="completed")
    assert "Write the fix" in _build_plan_reminder(chat.id, [full])


def test_tasks_saved_before_kinds_existed_stay_tasks(chat) -> None:
    task = chat.db.create_task(chat.project_id, "Keep me", "")
    with chat.db.engine.begin() as connection:
        connection.execute(text("ALTER TABLE tasks DROP COLUMN kind"))
    chat.db._run_migrations()
    chat.db._run_migrations()
    assert chat.db.get_task(task.id).kind == "task"
    assert [t.id for t in chat.db.list_tasks(chat.project_id)] == [task.id]


def test_tasks_created_together_can_depend_on_each_other(chat) -> None:
    result = TaskCreateTool().forward(
        chat.ctx,
        [
            TaskInput(title="Interface", kind="task"),
            TaskInput(title="Core", kind="task", after=[1]),
        ],
    )
    assert result.success
    interface, core = _items(chat)
    assert core.blocked_by == [interface.id]


@pytest.mark.parametrize("position", [0, 2, 3])
def test_after_must_name_an_earlier_item(chat, position) -> None:
    result = TaskCreateTool().forward(
        chat.ctx,
        [
            TaskInput(title="Interface", kind="task"),
            TaskInput(title="Core", kind="task", after=[position]),
        ],
    )
    assert not result.success
    assert _items(chat) == []


def test_a_dependency_cannot_reach_into_another_project(chat) -> None:
    elsewhere = chat.db.create_project("Elsewhere", "elsewhere")
    foreign = chat.db.create_task(elsewhere, "Not yours", "")
    (task,) = _create(chat, "Ship", kind="task")

    for bad_id in (foreign.id, 9999):
        assert (
            not TaskCreateTool()
            .forward(
                chat.ctx, [TaskInput(title="Next", kind="task", blocked_by=[bad_id])]
            )
            .success
        )
        assert (
            not TaskUpdateTool()
            .forward(chat.ctx, [TaskUpdate(task_id=task.id, add_blocked_by=[bad_id])])
            .success
        )


def test_ordering_a_step_is_accepted_and_ignored(chat) -> None:
    result = TaskCreateTool().forward(
        chat.ctx,
        [
            TaskInput(title="Edit"),
            TaskInput(title="Test", after=[1]),
            TaskInput(title="Pick a currency", kind="task", after=[2]),
        ],
    )
    assert result.success
    assert [i.blocked_by for i in _items(chat)] == [[], [], []]
