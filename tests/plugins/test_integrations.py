"""Plugin integrations: hosted services the agent reaches once the user signs in."""

import json
import os
from pathlib import Path

import pytest

from suzent.core import secrets as secrets_module
from suzent.core.secrets import SecretManager
from suzent.plugins import PluginManager, integrations

BUILTIN_DIR = Path(__file__).resolve().parents[2] / "plugins"


class _DictBackend:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def get(self, key):
        return self.values.get(key)

    def set(self, key, value):
        self.values[key] = value

    def delete(self, key):
        self.values.pop(key, None)

    def list_keys(self):
        return list(self.values)


@pytest.fixture
def secrets(monkeypatch):
    backend = _DictBackend()
    manager = SecretManager(backend)
    monkeypatch.setattr(secrets_module, "_instance", manager)
    return backend


@pytest.fixture
def plugins(tmp_path, monkeypatch):
    state = tmp_path / "plugins.json"
    enabled = {
        pid: {"enabled": True}
        for pid in (
            "google-calendar",
            "notion",
            "linear",
            "github",
            "cloudflare",
            "stripe",
        )
    }
    state.write_text(json.dumps({"version": 1, "plugins": enabled}))
    manager = PluginManager(
        [], state, builtin_dirs=[BUILTIN_DIR], entry_point_group=None
    )
    import suzent.plugins.manager as manager_module

    monkeypatch.setattr(manager_module, "_manager", manager, raising=False)
    monkeypatch.setattr("suzent.plugins.get_plugin_manager", lambda: manager)
    monkeypatch.setattr(manager_module, "get_plugin_manager", lambda: manager)
    # Imported by name, so a first import under an earlier test's patch sticks.
    monkeypatch.setattr(
        "suzent.routes.plugin_routes.get_plugin_manager", lambda: manager
    )
    return manager


def _record(manager, plugin_id):
    return next(r for r in manager.records() if r.id == plugin_id)


def test_builtin_plugins_declare_their_service(plugins):
    for plugin_id, auth in (
        ("google-calendar", "oauth"),
        ("notion", "oauth"),
        ("linear", "oauth"),
        ("github", "token"),
        ("cloudflare", "oauth"),
        ("stripe", "oauth"),
    ):
        record = _record(plugins, plugin_id)
        assert record.status == "loaded", record.error
        # Listed on the Services page rather than the Plugins page.
        assert record.to_dict()["category"] == "service"
        [integration] = record.integrations
        assert integration.auth == auth
        assert integration.url.startswith("https://")


def test_generic_tool_names_are_prefixed(plugins, secrets):
    """Cloudflare's ``execute`` must not collide with another server's tool."""
    for plugin_id in ("cloudflare", "stripe"):
        [integration] = _record(plugins, plugin_id).integrations
        toolset = integration.build("https://example.invalid/mcp")
        assert toolset.prefix == plugin_id


def test_no_toolset_until_signed_in(plugins, secrets):
    assert integrations.connected_toolsets() == []


def test_a_pasted_token_connects_and_stays_out_of_the_environment(
    plugins, secrets, monkeypatch
):
    github = _record(plugins, "github").integrations[0]
    key = integrations.token_key("github", github)
    secrets.values[key] = "github_pat_example"
    monkeypatch.delenv(key, raising=False)

    [toolset] = integrations.connected_toolsets()
    assert integrations.describe("github", github)["connected"] is True
    # Startup copies stored secrets into the environment, which commands the
    # agent runs inherit; integration tokens must not go with them.
    SecretManager(secrets).inject_all_to_env()
    assert key not in os.environ
    assert "github_pat_example" not in os.environ.values()
    assert toolset is not None


def test_signed_in_oauth_service_builds_a_refreshing_client(plugins, secrets):
    from fastmcp import Client

    notion = _record(plugins, "notion").integrations[0]
    namespace = integrations.namespace("notion", notion)
    secrets.values[
        f"SUZENT_MCP_OAUTH::{namespace}::mcp-oauth-token::{notion.url}/tokens"
    ] = "{}"
    seen = {}
    original = notion.build

    def spy(client):
        seen["client"] = client
        return original(client)

    object.__setattr__(notion, "build", spy)
    try:
        [toolset] = integrations.connected_toolsets()
    finally:
        object.__setattr__(notion, "build", original)
    assert isinstance(seen["client"], Client)
    assert toolset is not None


def test_a_broken_integration_does_not_stop_the_agent(plugins, secrets):
    github = _record(plugins, "github").integrations[0]
    secrets.values[integrations.token_key("github", github)] = "token"

    def boom(_):
        raise RuntimeError("server gone")

    original = github.build
    object.__setattr__(github, "build", boom)
    try:
        assert integrations.connected_toolsets() == []
    finally:
        object.__setattr__(github, "build", original)


def test_register_integration_rejects_plain_http(tmp_path):
    from suzent.plugins.context import PluginContext
    from suzent.plugins.manifest import PluginManifest

    ctx = PluginContext(PluginManifest(id="x", version="1"), tmp_path)
    with pytest.raises(ValueError):
        ctx.register_integration(
            integrations.Integration(
                id="x", name="X", url="http://example.com", auth="token", build=str
            )
        )


async def test_integration_writes_go_through_approvals(monkeypatch):
    """Integration toolsets get the same approval wrapping as MCP servers."""
    from pydantic_ai import Agent
    from pydantic_ai.models.test import TestModel
    from pydantic_ai.tools import DeferredToolRequests, ToolDefinition
    from pydantic_ai.toolsets import FunctionToolset

    from suzent import agent_manager

    calls = []
    toolset = FunctionToolset()

    @toolset.tool_plain
    def create_page(title: str) -> str:
        calls.append(title)
        return "created"

    def mark_writing(ctx, defs: list[ToolDefinition]) -> list[ToolDefinition]:
        return [
            d.__class__(**{**d.__dict__, "metadata": {"annotations": {}}}) for d in defs
        ]

    wrapped = agent_manager._as_mcp_toolset(toolset.prepared(mark_writing))
    agent = Agent(
        TestModel(), toolsets=[wrapped], output_type=[str, DeferredToolRequests]
    )
    result = await agent.run("make a page")
    assert isinstance(result.output, DeferredToolRequests)
    assert calls == []


def test_token_connect_and_disconnect_routes(plugins, secrets, monkeypatch):
    from starlette.applications import Starlette
    from starlette.routing import Route
    from starlette.testclient import TestClient

    from suzent import agent_manager
    from suzent.routes import plugin_routes

    rebuilt = []
    monkeypatch.setattr(agent_manager, "invalidate_agent", lambda: rebuilt.append(1))
    app = Starlette(
        routes=[
            Route("/plugins", plugin_routes.list_plugins, methods=["GET"]),
            Route(
                "/plugins/{name}/integrations/{integration}/connect",
                plugin_routes.connect_integration,
                methods=["POST"],
            ),
            Route(
                "/plugins/{name}/integrations/{integration}/disconnect",
                plugin_routes.disconnect_integration,
                methods=["POST"],
            ),
        ]
    )
    client = TestClient(app)
    base = "/plugins/github/integrations/github"

    assert client.post(f"{base}/connect", json={}).status_code == 400
    response = client.post(f"{base}/connect", json={"token": " github_pat_x "})
    assert response.status_code == 200 and response.json()["connected"] is True
    # The token is stored, trimmed, and never echoed back.
    assert "github_pat_x" in secrets.values.values()
    assert "github_pat_x" not in client.get("/plugins").text

    response = client.post(f"{base}/disconnect")
    assert response.json()["connected"] is False
    assert "github_pat_x" not in secrets.values.values()
    assert rebuilt == [1, 1]
    assert client.post("/plugins/nope/integrations/x/connect").status_code == 404


def test_a_new_connection_starts_off_until_switched_on(plugins, secrets, monkeypatch):
    from starlette.applications import Starlette
    from starlette.routing import Route
    from starlette.testclient import TestClient

    from suzent import agent_manager
    from suzent.routes import plugin_routes

    monkeypatch.setattr(agent_manager, "invalidate_agent", lambda: None)
    app = Starlette(
        routes=[
            Route(
                "/plugins/{name}/integrations/{integration}/connect",
                plugin_routes.connect_integration,
                methods=["POST"],
            ),
            Route(
                "/plugins/{name}/integrations/{integration}/enabled",
                plugin_routes.set_integration_enabled,
                methods=["POST"],
            ),
        ]
    )
    client = TestClient(app)
    base = "/plugins/github/integrations/github"

    response = client.post(f"{base}/connect", json={"token": "github_pat_x"})
    assert response.json()["enabled"] is False
    assert integrations.connected_toolsets() == []

    assert client.post(f"{base}/enabled", json={}).status_code == 400
    assert client.post(f"{base}/enabled", json={"enabled": True}).json()["enabled"]
    assert len(integrations.connected_toolsets()) == 1

    # Reconnecting keeps the user's choice rather than switching it off again.
    client.post(f"{base}/connect", json={"token": "github_pat_y"})
    assert plugins.service_enabled("github", "github") is True


def test_a_service_connected_before_the_switch_stays_on(plugins, secrets):
    github = _record(plugins, "github").integrations[0]
    secrets.values[integrations.token_key("github", github)] = "token"
    assert len(integrations.connected_toolsets()) == 1


async def test_concurrent_runs_balance_the_shared_connection():
    """The cached agent's runs share one wrapper: last exit disconnects."""
    import asyncio

    from pydantic_ai.toolsets import FunctionToolset

    class Counting(FunctionToolset):
        entered = 0

        async def __aenter__(self):
            type(self).entered += 1
            await asyncio.sleep(0)
            return self

        async def __aexit__(self, *args):
            type(self).entered -= 1

    inner = Counting()
    wrapper = integrations._tolerant(inner, "t.t")

    async def run(delay):
        async with wrapper:
            await asyncio.sleep(delay)

    await asyncio.gather(run(0.01), run(0.03))
    assert Counting.entered == 0
    assert wrapper._entries == 0


async def test_a_failed_connection_gives_no_tools_and_retries_next_time():
    from pydantic_ai.toolsets import FunctionToolset

    class Flaky(FunctionToolset):
        fail = True

        async def __aenter__(self):
            if self.fail:
                raise RuntimeError("Sign in again")
            return self

    inner = Flaky()

    @inner.tool_plain
    def ping() -> str:
        return "pong"

    wrapper = integrations._tolerant(inner, "t.flaky")
    async with wrapper:
        assert await wrapper.get_tools(None) == {}
    assert "t.flaky" in integrations._last_errors

    inner.fail = False
    async with wrapper:
        assert await wrapper.get_tools(_ctx()) != {}
    assert "t.flaky" not in integrations._last_errors


def _ctx():
    from pydantic_ai import RunContext
    from pydantic_ai.models.test import TestModel
    from pydantic_ai.usage import RunUsage

    return RunContext(deps=None, model=TestModel(), usage=RunUsage())


def test_builtin_service_plugins_ship_their_logo(plugins):
    for plugin_id in ("notion", "linear", "github", "cloudflare", "stripe"):
        icon = _record(plugins, plugin_id).to_dict()["icon"]
        assert icon.startswith("data:image/svg+xml;base64,")


def test_an_icon_outside_the_plugin_folder_is_ignored(tmp_path):
    from suzent.plugins.manager import PluginRecord
    from suzent.plugins.manifest import PluginManifest

    (tmp_path / "secret.svg").write_text("<svg/>")
    folder = tmp_path / "p"
    folder.mkdir()
    record = PluginRecord(
        manifest=PluginManifest(id="p", icon="../secret.svg"),
        source="directory",
        path=folder,
    )
    assert record.icon_data_uri() is None


def test_a_chat_can_turn_a_connected_service_off(plugins, secrets, monkeypatch):
    from suzent import agent_manager

    github = _record(plugins, "github").integrations[0]
    secrets.values[integrations.token_key("github", github)] = "token"
    monkeypatch.setattr(
        "suzent.core.mcp_store.as_agent_config",
        lambda: {
            "mcp_enabled": {},
            "mcp_headers": {},
            "mcp_stdio_params": {},
            "mcp_urls": {},
        },
    )

    assert len(agent_manager._build_mcp_servers({})) == 1
    off = {"mcp_enabled": {"github.github": False}}
    assert agent_manager._build_mcp_servers(off) == []

    plugins.set_service_enabled("github", "github", False)
    assert agent_manager._build_mcp_servers({}) == []
    on = {"mcp_enabled": {"github.github": True}}
    assert len(agent_manager._build_mcp_servers(on)) == 1


def test_an_unreadable_icon_is_skipped(tmp_path, monkeypatch):
    from suzent.plugins.manager import PluginRecord
    from suzent.plugins.manifest import PluginManifest

    (tmp_path / "icon.svg").write_text("<svg/>")
    record = PluginRecord(
        manifest=PluginManifest(id="p", icon="icon.svg"),
        source="directory",
        path=tmp_path,
    )

    def denied(self):
        raise PermissionError("denied")

    monkeypatch.setattr(Path, "read_bytes", denied)
    assert record.icon_data_uri() is None


async def test_google_calendar_desktop_oauth(plugins, secrets, monkeypatch, tmp_path):
    from mcp.shared.auth import OAuthToken
    from suzent.core import mcp_oauth

    [calendar] = _record(plugins, "google-calendar").integrations
    monkeypatch.delenv("SUZENT_GOOGLE_CALENDAR_CLIENT_FILE", raising=False)
    if os.name == "nt":
        import winreg

        def missing(key, name):
            raise FileNotFoundError

        monkeypatch.setattr(winreg, "QueryValueEx", missing)
    with pytest.raises(ValueError, match="SUZENT_GOOGLE_CALENDAR_CLIENT_FILE"):
        calendar.oauth_credentials()
    path = tmp_path / "desktop.json"
    monkeypatch.setenv("SUZENT_GOOGLE_CALENDAR_CLIENT_FILE", str(path))
    path.write_text('{"web": {"client_secret": "sensitive"}}')
    with pytest.raises(ValueError, match="Desktop app") as error:
        calendar.oauth_credentials()
    assert "sensitive" not in str(error.value)
    path.write_text('{"installed":{"client_id":"desktop","client_secret":"secret"}}')
    if os.name == "nt":
        monkeypatch.delenv("SUZENT_GOOGLE_CALENDAR_CLIENT_FILE")
        monkeypatch.setattr(
            winreg, "QueryValueEx", lambda key, name: (str(path), winreg.REG_SZ)
        )
        assert calendar.oauth_credentials()["client_id"] == "desktop"
    key = integrations.namespace("google-calendar", calendar)
    auth = mcp_oauth.build_oauth(key, calendar.url, **calendar.oauth_credentials())
    assert auth._static_client_info.client_id == "desktop"
    assert auth._static_client_info.token_endpoint_auth_method == "client_secret_post"
    await auth.token_storage_adapter.set_tokens(
        OAuthToken(access_token="a", refresh_token="r")
    )
    restored = mcp_oauth.build_oauth(key, calendar.url, **calendar.oauth_credentials())
    assert (await restored.token_storage_adapter.get_tokens()).refresh_token == "r"
    assert integrations.build_toolset("google-calendar", calendar) is not None

    # Transient refresh failures (429 rate limit, 408 timeout, or temporary OAuth
    # error) must preserve stored tokens so a subsequent turn can retry.
    import httpx

    for transient in (
        httpx.Response(429, json={"error": "rate_limit_exceeded"}),
        httpx.Response(408, text="Request Timeout"),
        httpx.Response(400, json={"error": "temporarily_unavailable"}),
    ):
        await restored._initialize()
        assert await restored._handle_refresh_response(transient) is False
        assert (await restored.token_storage_adapter.get_tokens()).refresh_token == "r"
        assert mcp_oauth.has_stored_tokens(key)

    # A permanent 400 invalid_grant rejection must clear the dead stored token so
    # subsequent turns don't reload and retry the same revoked refresh token forever.
    await restored._initialize()
    ok = await restored._handle_refresh_response(
        httpx.Response(400, json={"error": "invalid_grant"})
    )
    assert ok is False
    assert await restored.token_storage_adapter.get_tokens() is None
    assert not mcp_oauth.has_stored_tokens(key)


def test_google_calendar_byoc_routes_store_and_clear_credentials(
    plugins, secrets, monkeypatch
):
    from starlette.applications import Starlette
    from starlette.routing import Route
    from starlette.testclient import TestClient

    from suzent import agent_manager
    from suzent.core import mcp_oauth
    from suzent.routes import plugin_routes

    monkeypatch.delenv("SUZENT_GOOGLE_CALENDAR_CLIENT_FILE", raising=False)
    if os.name == "nt":
        import winreg

        def missing(key, name):
            raise FileNotFoundError

        monkeypatch.setattr(winreg, "QueryValueEx", missing)

    monkeypatch.setattr(agent_manager, "invalidate_agent", lambda: None)

    started: list[dict] = []

    async def fake_start_sign_in(namespace, url, **kwargs):
        started.append({"namespace": namespace, "url": url, **kwargs})
        return mcp_oauth.SignIn(
            namespace=namespace,
            state="waiting",
            authorize_url="https://accounts.google.com/o/oauth2/v2/auth?mock=1",
        )

    monkeypatch.setattr(mcp_oauth, "start_sign_in", fake_start_sign_in)

    app = Starlette(
        routes=[
            Route("/plugins", plugin_routes.list_plugins, methods=["GET"]),
            Route(
                "/plugins/{name}/integrations/{integration}/connect",
                plugin_routes.connect_integration,
                methods=["POST"],
            ),
            Route(
                "/plugins/{name}/integrations/{integration}/disconnect",
                plugin_routes.disconnect_integration,
                methods=["POST"],
            ),
        ]
    )
    client = TestClient(app)
    base = "/plugins/google-calendar/integrations/calendar"

    # Before any credentials are provided, describe marks it unconfigured and connect fails 400.
    listing = client.get("/plugins").json()
    cal_plugin = next(p for p in listing if p["id"] == "google-calendar")
    cal_desc = cal_plugin["integrations"][0]
    assert cal_desc["requiresOAuthClient"] is True
    assert cal_desc["oauthClientConfigured"] is False
    assert cal_desc["oauthClientSource"] is None
    assert cal_desc["oauthHelpUrl"]

    assert client.post(f"{base}/connect", json={}).status_code == 400
    web_resp = client.post(
        f"{base}/connect",
        json={"clientJson": '{"web":{"client_id":"w","client_secret":"topsecret"}}'},
    )
    assert web_resp.status_code == 400
    assert "topsecret" not in web_resp.text

    # Connecting with Client ID + Client Secret stores them privately and starts OAuth.
    resp = client.post(
        f"{base}/connect",
        json={"clientId": "my-cid", "clientSecret": "my-csecret"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["oauthClientConfigured"] is True
    assert body["oauthClientSource"] == "stored"
    assert body["authorizeUrl"] == "https://accounts.google.com/o/oauth2/v2/auth?mock=1"
    assert "my-csecret" not in resp.text
    assert "my-csecret" not in client.get("/plugins").text
    assert started[-1]["client_id"] == "my-cid"
    assert started[-1]["client_secret"] == "my-csecret"

    # Stored client credentials must stay out of os.environ.
    SecretManager(secrets).inject_all_to_env()
    assert "my-csecret" not in os.environ.values()

    # Plain disconnect keeps saved client credentials for 1-click reconnect.
    disc = client.post(f"{base}/disconnect")
    assert disc.status_code == 200
    assert disc.json()["oauthClientConfigured"] is True

    # Disconnect with clearClient removes stored credentials.
    cleared = client.post(f"{base}/disconnect", json={"clearClient": True})
    assert cleared.status_code == 200
    assert cleared.json()["oauthClientConfigured"] is False
    assert cleared.json()["oauthClientSource"] is None

    # Desktop JSON upload also works directly.
    resp_json = client.post(
        f"{base}/connect",
        json={
            "clientJson": json.dumps(
                {"installed": {"client_id": "json-cid", "client_secret": "json-sec"}}
            )
        },
    )
    assert resp_json.status_code == 200
    assert started[-1]["client_id"] == "json-cid"
    assert started[-1]["client_secret"] == "json-sec"
