"""Chats started from outside carry a source and live in the Inbound project."""

from suzent.core.chat_source import (
    ACP_SESSION_KEY,
    OWN_DEVICE_KEY,
    SOURCE_KEY,
    ChatSource,
    acp_source,
    acp_source_from_messages,
    chat_source,
)


def test_a_relayed_prompt_is_titled_after_its_agent_and_channel():
    source, title = acp_source(
        "enoxian",
        {
            "author": "ann",
            "via": "读书会",
            "circle_id": "c1",
            "channel": "ops",
            "agent": "suzent",
        },
        "/home/u/.enoxian/workspace/读书会",
    )

    assert source == ChatSource(kind="circle", group="读书会", group_id="c1")
    assert title == "suzent @ ops"


def test_an_older_enoxian_that_names_no_channel_leaves_the_circle_name():
    _, title = acp_source("enoxian", {"author": "ann", "via": "读书会"}, "/w/读书会")

    assert title == "读书会"


def test_a_direct_prompt_is_from_the_client_itself():
    source, title = acp_source("Zed", {}, "/home/u/code/suzent")

    assert source == ChatSource(kind="editor", group="Zed")
    assert title == "suzent"


def test_platform_chats_get_a_source_and_own_computers_none():
    assert chat_source({"platform": "telegram"}) == ChatSource(
        kind="chat_app", group="telegram"
    )
    assert chat_source({"platform": "a2a"}) == ChatSource(kind="a2a")
    assert chat_source({"platform": "suzent"}) == ChatSource(kind="suzent")
    assert chat_source({"platform": "suzent", OWN_DEVICE_KEY: True}) is None
    assert chat_source({"platform": "cron"}) is None
    assert chat_source({}) is None


def test_an_older_acp_chat_is_rebuilt_from_its_first_prompt():
    messages = [
        {"role": "assistant", "content": "hi"},
        {
            "role": "user",
            "content": "summarize",
            "metadata": {
                "source": "acp",
                "sender": "ann",
                "channel": "enoxian · 家庭",
            },
        },
    ]

    source, title = acp_source_from_messages(messages, "/w/家庭")

    assert source == ChatSource(kind="circle", group="家庭")
    assert title == "家庭"


def test_an_older_direct_acp_chat_keeps_its_client():
    messages = [
        {
            "role": "user",
            "content": "fix it",
            "metadata": {"source": "acp", "sender": "Zed", "channel": "ACP"},
        }
    ]

    source, title = acp_source_from_messages(messages, "/code/suzent")

    assert source == ChatSource(kind="editor", group="Zed")
    assert title == "suzent"


def test_acp_chats_are_created_in_inbound(temp_db):
    chat_id = temp_db.create_chat(
        "suzent",
        {
            ACP_SESSION_KEY: {"cwd": "/w/suzent"},
            SOURCE_KEY: {"kind": "editor", "group": "Zed"},
        },
    )
    own = temp_db.create_chat("plain", {})

    social = temp_db.get_project_by_slug(temp_db.SOCIAL_PROJECT_SLUG)
    assert temp_db.get_chat_project_id(chat_id) == social.id
    assert temp_db.get_chat_project_id(own) != social.id
    assert social.name == "Inbound"


def test_own_computer_peer_chats_stay_with_the_users_chats(temp_db):
    temp_db.ensure_channel_chat("suzent:a", "⇄ Mac", "suzent", own=True)
    temp_db.ensure_channel_chat("suzent:b", "⇄ Ann", "suzent")

    social = temp_db.get_project_by_slug(temp_db.SOCIAL_PROJECT_SLUG)
    assert temp_db.get_chat_project_id("suzent:a") != social.id
    assert temp_db.get_chat_project_id("suzent:b") == social.id
    assert chat_source(temp_db.get_chat("suzent:a").config) is None


def test_startup_moves_older_acp_chats_to_inbound(temp_db):
    default = temp_db.get_project_by_slug(temp_db.DEFAULT_PROJECT_SLUG)
    chat_id = temp_db.create_chat(
        "⇄ ACP 家庭",
        {"platform": None},
        [
            {
                "role": "user",
                "content": "hi",
                "metadata": {
                    "source": "acp",
                    "sender": "ann",
                    "channel": "enoxian · 家庭",
                },
            }
        ],
        project_id=default.id,
    )
    chat = temp_db.get_chat(chat_id)
    temp_db.update_chat(
        chat_id, config={**chat.config, ACP_SESSION_KEY: {"cwd": "/w/家庭"}}
    )
    before = temp_db.get_chat(chat_id).updated_at

    temp_db._ensure_default_project()
    temp_db._label_acp_chats()

    social = temp_db.get_project_by_slug(temp_db.SOCIAL_PROJECT_SLUG)
    moved = temp_db.get_chat(chat_id)
    assert temp_db.get_chat_project_id(chat_id) == social.id
    assert moved.title == "家庭"
    assert moved.config[SOURCE_KEY]["kind"] == "circle"
    assert moved.updated_at == before


def test_the_old_social_project_is_renamed_inbound(temp_db):
    social = temp_db.get_project_by_slug(temp_db.SOCIAL_PROJECT_SLUG)
    temp_db.update_project(social.id, name="Social")

    temp_db._ensure_default_project()

    assert temp_db.get_project_by_slug(temp_db.SOCIAL_PROJECT_SLUG).name == "Inbound"


def test_an_acp_chat_without_a_recorded_origin_is_named_after_its_folder(temp_db):
    chat_id = temp_db.create_chat(
        "⇄ ACP notes",
        {ACP_SESSION_KEY: {"cwd": "/w/notes"}},
        [{"role": "user", "content": "hi"}],
    )

    temp_db._label_acp_chats()

    chat = temp_db.get_chat(chat_id)
    assert chat.title == "notes"
    assert chat.config[SOURCE_KEY] == {"kind": "editor", "group": "ACP", "group_id": ""}


def test_older_peer_chats_lose_the_arrow_in_front_of_the_name(temp_db):
    temp_db.ensure_channel_chat("suzent:b", "⇄ Ann", "suzent")
    temp_db.ensure_channel_chat("a2a:x", "⇄ helper", "a2a")
    temp_db.ensure_channel_chat("telegram:1", "⇄ kept", "telegram")

    temp_db._untag_peer_chats()

    assert temp_db.get_chat("suzent:b").title == "Ann"
    assert temp_db.get_chat("a2a:x").title == "helper"
    assert temp_db.get_chat("telegram:1").title == "⇄ kept"
