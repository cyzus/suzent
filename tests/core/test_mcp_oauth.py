"""OAuth tokens for hosted MCP servers: persisted in secrets, sign-in only from Settings."""

import pytest
from mcp.shared.auth import OAuthToken

from suzent.core import mcp_oauth
from suzent.core import secrets as secrets_module
from suzent.core.secrets import SecretManager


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
    monkeypatch.setattr(secrets_module, "_instance", SecretManager(backend))
    return backend


URL = "https://mcp.example.com/mcp"


async def test_tokens_survive_a_new_provider(secrets):
    """A restart builds a new provider; it must find the stored tokens."""
    first = mcp_oauth.build_oauth("notion.notion", URL)
    await first.token_storage_adapter.set_tokens(
        OAuthToken(access_token="a1", refresh_token="r1", expires_in=3600)
    )
    assert mcp_oauth.has_stored_tokens("notion.notion")

    second = mcp_oauth.build_oauth("notion.notion", URL)
    tokens = await second.token_storage_adapter.get_tokens()
    assert tokens is not None and tokens.refresh_token == "r1"
    # Every record lives under the private prefix, never exported to env.
    assert all(secrets_module.is_private_key(k) for k in secrets.values)


async def test_sign_out_forgets_only_that_server(secrets):
    for namespace in ("notion.notion", "linear.linear"):
        provider = mcp_oauth.build_oauth(namespace, URL)
        await provider.token_storage_adapter.set_tokens(
            OAuthToken(access_token="a", refresh_token="r")
        )

    mcp_oauth.sign_out("notion.notion")

    assert not mcp_oauth.has_stored_tokens("notion.notion")
    assert mcp_oauth.has_stored_tokens("linear.linear")


async def test_a_run_never_opens_the_browser(secrets):
    provider = mcp_oauth.build_oauth("notion.notion", URL)
    with pytest.raises(mcp_oauth.SignInRequired):
        await provider.redirect_handler("https://auth.example.com/authorize")


async def test_a_sign_in_hands_the_url_to_the_caller(secrets):
    seen = []
    provider = mcp_oauth.build_oauth("notion.notion", URL, on_authorize=seen.append)
    await provider.redirect_handler("https://auth.example.com/authorize?x=1")
    assert seen == ["https://auth.example.com/authorize?x=1"]


async def test_registers_as_a_public_client(secrets):
    """No client secret: token requests carry only client_id and the PKCE verifier."""
    provider = mcp_oauth.build_oauth("cloudflare.cloudflare", URL)
    assert provider.context.client_metadata.token_endpoint_auth_method == "none"


GOOGLE_CALENDAR_URL = "https://calendarmcp.googleapis.com/mcp/v1self"


async def test_google_calendar_oauth_appends_offline_consent_and_preserves_refresh(
    secrets,
):
    """Google needs offline+consent for a refresh token, and omits it on refresh."""
    import json
    from urllib.parse import parse_qs, urlparse

    import httpx

    seen: list[str] = []
    provider = mcp_oauth.build_oauth(
        "google-calendar.calendar",
        GOOGLE_CALENDAR_URL,
        scopes=["https://www.googleapis.com/auth/calendar.events"],
        client_id="cid",
        client_secret="csecret",
        on_authorize=seen.append,
    )
    assert (
        str(provider.context.oauth_metadata.authorization_endpoint)
        == "https://accounts.google.com/o/oauth2/v2/auth"
    )
    assert (
        str(provider.context.oauth_metadata.token_endpoint)
        == "https://oauth2.googleapis.com/token"
    )

    await provider.redirect_handler("https://accounts.google.com/o/oauth2/v2/auth?a=1")
    params = parse_qs(urlparse(seen[0]).query)
    assert params["access_type"] == ["offline"]
    assert params["prompt"] == ["consent"]

    # Seed stored tokens and test refresh request + refresh response retention.
    await provider.token_storage_adapter.set_tokens(
        OAuthToken(access_token="old", refresh_token="keep-me", expires_in=3600)
    )
    await provider._initialize()
    provider.context.protocol_version = "2025-06-18"
    refresh_req = await provider._refresh_token()
    assert str(refresh_req.url) == "https://oauth2.googleapis.com/token"
    form = parse_qs(refresh_req.content.decode())
    assert form["grant_type"] == ["refresh_token"]
    assert form["refresh_token"] == ["keep-me"]
    assert form["client_secret"] == ["csecret"]
    assert "resource" not in form

    refresh_resp = httpx.Response(
        200,
        content=json.dumps(
            {
                "access_token": "fresh",
                "expires_in": 3599,
                "token_type": "Bearer",
                "scope": "https://www.googleapis.com/auth/calendar.events",
            }
        ).encode(),
        request=refresh_req,
    )
    assert await provider._handle_refresh_response(refresh_resp) is True
    assert provider.context.current_tokens.access_token == "fresh"
    assert provider.context.current_tokens.refresh_token == "keep-me"
    stored = await provider.token_storage_adapter.get_tokens()
    assert stored is not None and stored.refresh_token == "keep-me"


async def test_google_calendar_start_sign_in_authorizes_before_tool_discovery(
    secrets, monkeypatch
):
    """Google's MCP endpoint lists tools without auth; sign-in must still run OAuth."""
    import asyncio
    import json
    from urllib.parse import parse_qs, urlparse

    import fastmcp
    import httpx

    callback_ready: asyncio.Future[tuple[str, str]] = (
        asyncio.get_running_loop().create_future()
    )
    token_calls: list[httpx.Request] = []

    def transport_handler(request: httpx.Request) -> httpx.Response:
        token_calls.append(request)
        return httpx.Response(
            200,
            content=json.dumps(
                {
                    "access_token": "ya29.test",
                    "refresh_token": "1//refresh",
                    "expires_in": 3600,
                    "token_type": "Bearer",
                }
            ).encode(),
            request=request,
        )

    real_build_oauth = mcp_oauth.build_oauth

    def patched_build_oauth(*args, **kwargs):
        auth = real_build_oauth(*args, **kwargs)
        auth.httpx_client_factory = lambda: httpx.AsyncClient(
            transport=httpx.MockTransport(transport_handler)
        )

        async def fake_callback():
            return await callback_ready

        auth.context.callback_handler = fake_callback
        return auth

    class FakeClient:
        def __init__(self, transport):
            self.transport = transport

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def list_tools(self):
            return []

    monkeypatch.setattr(mcp_oauth, "build_oauth", patched_build_oauth)
    monkeypatch.setattr(fastmcp, "Client", FakeClient)

    sign_in = await mcp_oauth.start_sign_in(
        "google-calendar.calendar",
        GOOGLE_CALENDAR_URL,
        scopes=["https://www.googleapis.com/auth/calendar.events"],
        client_id="cid",
        client_secret="csecret",
    )
    assert sign_in.state == "waiting"
    assert sign_in.authorize_url is not None
    parsed = urlparse(sign_in.authorize_url)
    assert parsed.netloc == "accounts.google.com"
    query = parse_qs(parsed.query)
    assert query["access_type"] == ["offline"]
    assert query["prompt"] == ["consent"]

    callback_ready.set_result(("auth-code-123", query["state"][0]))
    assert sign_in.task is not None
    await sign_in.task

    assert sign_in.state == "signed_in"
    assert len(token_calls) == 1
    assert str(token_calls[0].url) == "https://oauth2.googleapis.com/token"
    assert mcp_oauth.has_stored_tokens("google-calendar.calendar")


async def test_sign_in_fails_if_tool_list_succeeds_without_storing_tokens(
    secrets, monkeypatch
):
    """A server that serves tools/list without OAuth must not appear signed in."""
    import fastmcp

    class FakeClient:
        def __init__(self, transport):
            self.transport = transport

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def list_tools(self):
            return []

    monkeypatch.setattr(fastmcp, "Client", FakeClient)

    sign_in = await mcp_oauth.start_sign_in("unauth.svc", URL)
    assert sign_in.task is not None
    await sign_in.task
    assert sign_in.state == "failed"
    assert "without completing OAuth sign-in" in (sign_in.error or "")
    assert not mcp_oauth.has_stored_tokens("unauth.svc")
