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


def test_auto_title_runs_for_voice_conversation_placeholder() -> None:
    chat = SimpleNamespace(turn_count=0, title="Voice conversation", config={})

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


async def test_frontend_config_save_preserves_server_title_provenance(
    temp_db, monkeypatch
) -> None:
    import json
    from starlette.requests import Request
    from suzent.routes.chat_routes import update_chat

    monkeypatch.setattr("suzent.routes.chat_routes.get_database", lambda: temp_db)
    chat_id = temp_db.create_chat(
        "准备开始", {"model": "m1", "title_source": "auto_provisional"}
    )

    # 1. Stale frontend config snapshot without title_source must not erase it.
    async def save_without_provenance():
        return {
            "type": "http.request",
            "body": json.dumps({"config": {"model": "m2"}}).encode(),
            "more_body": False,
        }

    resp = await update_chat(
        Request(
            {
                "type": "http",
                "method": "PUT",
                "path": f"/chats/{chat_id}",
                "headers": [],
                "path_params": {"chat_id": chat_id},
            },
            save_without_provenance,
        )
    )
    assert resp.status_code == 200
    chat = temp_db.get_chat(chat_id)
    assert chat.config.get("model") == "m2"
    assert chat.config.get("title_source") == "auto_provisional"
    assert should_generate_auto_title(chat) is True

    # 2. Stale frontend config snapshot carrying an older title_source must not
    # downgrade a server-protected title_source back to provisional.
    temp_db.merge_chat_config(chat_id, {"title_source": "auto"})

    async def save_with_stale_provenance():
        return {
            "type": "http.request",
            "body": json.dumps(
                {"config": {"model": "m3", "title_source": "auto_provisional"}}
            ).encode(),
            "more_body": False,
        }

    resp2 = await update_chat(
        Request(
            {
                "type": "http",
                "method": "PUT",
                "path": f"/chats/{chat_id}",
                "headers": [],
                "path_params": {"chat_id": chat_id},
            },
            save_with_stale_provenance,
        )
    )
    assert resp2.status_code == 200
    chat2 = temp_db.get_chat(chat_id)
    assert chat2.config.get("model") == "m3"
    assert chat2.config.get("title_source") == "auto"
    assert should_generate_auto_title(chat2) is False
