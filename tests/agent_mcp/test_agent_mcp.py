"""`suzent mcp serve` and the gated routes behind it."""

import json
from types import SimpleNamespace

import pytest

from suzent.agent_mcp import server as mcp_server
from suzent.config import CONFIG
from suzent.routes import external_agent_routes as routes


class _Request:
    def __init__(self, body=None, query=None, path=None):
        self._body = body
        self.query_params = query or {}
        self.path_params = path or {}

    async def json(self):
        return self._body


class _Manager:
    def __init__(self):
        self.calls = []

    async def apply_memory_update(self, **kwargs):
        self.calls.append(kwargs)
        return {"retracted": [], "written": kwargs["fact"]}

    async def search_memories(self, **kwargs):
        self.calls.append(kwargs)
        return [{"content": "User likes tea", "created_at": None, "metadata": {}}]

    async def get_core_memory(self, **kwargs):
        return {"persona": "I am Suzent", "user": "Suzy", "facts": "- tea"}


@pytest.fixture
def manager(monkeypatch):
    mgr = _Manager()
    monkeypatch.setattr("suzent.memory.lifecycle.get_memory_manager", lambda: mgr)
    return mgr


@pytest.fixture
def allow(monkeypatch):
    def _allow(**caps):
        for name, attr in routes.CAPABILITIES.items():
            monkeypatch.setattr(CONFIG, attr, caps.get(name, False))

    return _allow


def _body(response):
    return json.loads(response.body)


@pytest.mark.parametrize(
    ("handler", "request_"),
    [
        (routes.search_memory, _Request(query={"query": "tea"})),
        (routes.memory_profile, _Request()),
        (routes.remember, _Request({"fact": "User likes tea"})),
        (routes.search_chats, _Request(query={"query": "plan"})),
        (routes.read_chat, _Request(path={"chat_id": "c1"})),
        (routes.notify, _Request({"message": "done"})),
    ],
)
async def test_every_route_is_refused_until_allowed(manager, allow, handler, request_):
    allow()

    response = await handler(request_)

    assert response.status_code == 403
    assert _body(response)["reasonCode"] == "capability_disabled"
    assert manager.calls == []


async def test_reading_memory_is_on_by_default():
    assert routes.CAPABILITIES["memory_read"] == "external_agent_memory_read"
    assert CONFIG.__class__.model_fields["external_agent_memory_read"].default is True
    for attr in ("memory_write", "chats_read", "notify"):
        field = CONFIG.__class__.model_fields[routes.CAPABILITIES[attr]]
        assert field.default is False


async def test_profile_leaves_out_suzents_persona(manager, allow):
    allow(memory_read=True)

    blocks = _body(await routes.memory_profile(_Request()))["blocks"]

    assert blocks == {"user": "Suzy", "facts": "- tea"}


async def test_search_rejects_an_unknown_kind(manager, allow):
    allow(memory_read=True)

    response = await routes.search_memory(
        _Request(query={"query": "x", "kind": "secret"})
    )

    assert response.status_code == 400


async def test_remember_tags_the_writing_agent(manager, allow):
    allow(memory_write=True)

    response = await routes.remember(
        _Request({"fact": " User  likes tea ", "agent": "Claude Code"})
    )

    assert _body(response) == {"written": "User likes tea"}
    call = manager.calls[0]
    assert (call["via"], call["fact"]) == ("claude-code", "User likes tea")
    assert "retract" not in call


@pytest.mark.parametrize(
    "body",
    [{"fact": ""}, {"fact": "x", "kind": "secret"}, {"fact": "x", "retract": "y"}],
)
async def test_remember_rejects_bad_requests(manager, allow, body):
    allow(memory_write=True)

    response = await routes.remember(_Request(body))

    assert response.status_code == 400
    assert manager.calls == []


async def test_chat_search_uses_the_session_search_text(allow, monkeypatch):
    allow(chats_read=True)
    seen = {}

    def discover(self, db, query, limit, roles, current):
        seen.update(query=query, limit=limit, current=current)
        return SimpleNamespace(message="### Plan  (session_id: c1)")

    monkeypatch.setattr(
        "suzent.tools.recall.session_search_tool.SessionSearchTool._discover", discover
    )
    monkeypatch.setattr("suzent.database.get_database", lambda: object())

    response = await routes.search_chats(
        _Request(query={"query": "plan", "limit": "50"})
    )

    assert _body(response) == {"text": "### Plan  (session_id: c1)"}
    assert seen == {"query": "plan", "limit": 10, "current": None}


async def test_notify_reaches_the_user_through_the_mailbox(allow, monkeypatch):
    allow(notify=True)
    sent = {}

    def notify_user(envelope, *, reason):
        sent.update(envelope=envelope, reason=reason)
        return SimpleNamespace(id=7)

    monkeypatch.setattr("suzent.core.mailbox.notify_user", notify_user)

    response = await routes.notify(
        _Request({"message": "Tests passed\nall 40", "title": "CI", "agent": "Codex"})
    )

    assert _body(response) == {"sent": True, "mailbox_item_id": 7}
    envelope = sent["envelope"]
    assert (envelope.source_kind, envelope.source_name) == ("external_agent", "codex")
    assert (envelope.event_type, envelope.summary) == ("CI", "Tests passed")
    assert envelope.payload == "Tests passed\nall 40"


async def test_access_toggles_persist(monkeypatch, allow):
    allow()
    saved = {}
    monkeypatch.setattr("suzent.routes.config_routes._load_local_config_file", dict)
    monkeypatch.setattr(
        "suzent.routes.config_routes._save_local_config_file", saved.update
    )

    response = await routes.save_access(_Request({"notify": True}))

    assert _body(response)["notify"] is True
    assert saved == {"external_agent_notify": True}
    assert CONFIG.external_agent_notify is True
    for bad in ({"notify": "yes"}, {"shell": True}, {}):
        assert (await routes.save_access(_Request(bad))).status_code == 400


@pytest.mark.parametrize(
    ("name", "slug"),
    [("Claude Code", "claude-code"), ("", "agent"), ("`x`; rm", "x-rm")],
)
def test_agent_slug_is_tag_safe(name, slug):
    assert routes.agent_slug(name) == slug


def test_hits_read_as_a_numbered_list():
    text = mcp_server.format_hits(
        [
            {
                "content": "User prefers tea",
                "created_at": "2026-11-20",
                "metadata": {"kind": "user"},
            }
        ]
    )

    assert text == "1. User prefers tea  (user, stored 2026-11-20)"
    assert mcp_server.format_hits([]) == "No relevant memories found."


async def test_the_server_lists_every_tool():
    server = mcp_server.build_server(SimpleNamespace())

    tools = {tool.name for tool in await server.list_tools()}

    assert tools == {
        "memory_search",
        "memory_profile",
        "memory_remember",
        "chat_search",
        "chat_read",
        "notify_user",
    }


def _ctx(name: str) -> SimpleNamespace:
    info = SimpleNamespace(name=name)
    return SimpleNamespace(
        session=SimpleNamespace(client_params=SimpleNamespace(clientInfo=info))
    )


async def test_tools_name_the_client_and_escape_chat_ids():
    bridge = mcp_server.SuzentBridge("http://127.0.0.1:1")
    calls = []

    async def post(path, json=None, **kwargs):
        calls.append((path, json))
        return {"written": json.get("fact")}

    async def get(path, params=None, **kwargs):
        calls.append((path, params))
        return {"text": "ok"}

    bridge._client.post = post
    bridge._client.get = get
    server = mcp_server.build_server(bridge)
    tool = server._tool_manager.get_tool

    assert (
        await tool("memory_remember").fn(fact="User likes tea", ctx=_ctx("claude-code"))
        == "Remembered: User likes tea"
    )
    assert await tool("notify_user").fn(message="done", ctx=_ctx("codex")) == "Sent."
    await tool("chat_read").fn(chat_id="../memory/core")

    assert calls[0][1]["agent"] == "claude-code"
    assert calls[1] == (
        "/external-agents/notify",
        {"message": "done", "title": "", "agent": "codex"},
    )
    assert calls[2][0] == "/external-agents/chats/..%2Fmemory%2Fcore"
    await bridge.aclose()


@pytest.mark.parametrize(
    ("argv", "reserved"),
    [
        (["mcp", "serve"], True),
        (["-v", "mcp", "skill", "--dir", "x"], True),
        (["mcp", "list"], False),
        (["mcp"], False),
    ],
)
def test_stdout_stays_clean_for_serve_and_skill(argv, reserved):
    from suzent.cli import _stdout_is_reserved

    ctx = SimpleNamespace(invoked_subcommand="mcp")

    assert _stdout_is_reserved(ctx, argv) is reserved


def test_the_skill_ships_with_the_package():
    text = mcp_server.SKILL_PATH.read_text(encoding="utf-8")

    assert text.startswith("---\nname: suzent\n")
    for tool in (
        "memory_search",
        "memory_profile",
        "memory_remember",
        "chat_search",
        "chat_read",
        "notify_user",
    ):
        assert tool in text
