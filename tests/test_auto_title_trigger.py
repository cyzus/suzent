from types import SimpleNamespace

from suzent.core.auto_title import should_generate_auto_title


def test_auto_title_runs_on_first_turn() -> None:
    chat = SimpleNamespace(title="New Chat", turn_count=0)

    assert should_generate_auto_title(chat) is True


def test_auto_title_retries_placeholder_title_after_first_turn() -> None:
    chat = SimpleNamespace(title="New Chat", turn_count=2)

    assert should_generate_auto_title(chat) is True


def test_auto_title_does_not_overwrite_custom_title_after_first_turn() -> None:
    chat = SimpleNamespace(title="Project Planning", turn_count=2)

    assert should_generate_auto_title(chat) is False


def test_auto_title_is_skipped_when_the_chat_opts_out() -> None:
    chat = SimpleNamespace(
        turn_count=0, title="[run] Fix the tests", config={"auto_title": False}
    )

    assert should_generate_auto_title(chat) is False


def test_auto_title_ignores_a_chat_config_without_the_setting() -> None:
    chat = SimpleNamespace(turn_count=0, title="New Chat", config={"model": "x"})

    assert should_generate_auto_title(chat) is True


def test_auto_title_runs_for_acp_session_placeholder() -> None:
    chat = SimpleNamespace(turn_count=0, title="ACP Session", config={})

    assert should_generate_auto_title(chat) is True


def test_auto_title_does_not_overwrite_explicit_title_on_first_turn() -> None:
    chat = SimpleNamespace(turn_count=0, title="⇄ MacBook", config={})

    assert should_generate_auto_title(chat) is False


def test_auto_title_refines_provisional_title_on_later_turn() -> None:
    chat = SimpleNamespace(
        turn_count=1,
        title="准备开始行动",
        config={"title_source": "auto_provisional"},
    )

    assert should_generate_auto_title(chat) is True


def test_auto_title_never_overwrites_protected_title_sources() -> None:
    for source in ("user", "dispatch", "channel", "cron", "subagent", "auto"):
        chat = SimpleNamespace(
            turn_count=0,
            title="New Chat",
            config={"title_source": source},
        )
        assert should_generate_auto_title(chat) is False


def test_channel_chat_keeps_sender_title_protected(temp_db) -> None:
    temp_db.ensure_channel_chat(
        "suzent:peer-1",
        title="⇄ MacBook",
        platform="suzent",
    )
    chat = temp_db.get_chat("suzent:peer-1")
    assert chat is not None
    assert chat.title == "⇄ MacBook"
    assert chat.config.get("auto_title") is False
    assert chat.config.get("title_source") == "channel"
    assert should_generate_auto_title(chat) is False


def test_subagent_chat_starts_without_prefix_and_is_provisional(
    temp_db, monkeypatch
) -> None:
    from suzent.core.subagent_runner import SubAgentTask, _ensure_task_chat

    monkeypatch.setattr("suzent.core.subagent_runner.get_database", lambda: temp_db)
    parent_id = temp_db.create_chat("Parent", {})
    task = SubAgentTask(
        task_id="sub-1",
        parent_chat_id=parent_id,
        chat_id="subagent-sub-1",
        description="Inspect sidebar truncation across desktop and mobile",
        tools_allowed=[],
    )
    _ensure_task_chat(task)
    chat = temp_db.get_chat("subagent-sub-1")
    assert chat is not None
    assert not chat.title.startswith("Sub-agent:")
    assert chat.config.get("title_source") == "auto_provisional"
    assert should_generate_auto_title(chat) is True


async def test_manual_rename_locks_title_source_to_user(temp_db, monkeypatch) -> None:
    import json
    from starlette.requests import Request
    from suzent.routes.chat_routes import update_chat

    monkeypatch.setattr("suzent.routes.chat_routes.get_database", lambda: temp_db)
    chat_id = temp_db.create_chat("New Chat", {})

    async def receive():
        return {
            "type": "http.request",
            "body": json.dumps({"title": "我的固定标题"}).encode(),
            "more_body": False,
        }

    req = Request(
        {
            "type": "http",
            "method": "PUT",
            "path": f"/chats/{chat_id}",
            "headers": [],
            "path_params": {"chat_id": chat_id},
        },
        receive,
    )
    resp = await update_chat(req)
    assert resp.status_code == 200
    chat = temp_db.get_chat(chat_id)
    assert chat is not None
    assert chat.title == "我的固定标题"
    assert chat.config.get("title_source") == "user"
    assert should_generate_auto_title(chat) is False
