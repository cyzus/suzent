"""
Network auth boundary for the Suzent server.

The app assumes loopback-only access by default (the desktop UI talks to it over
127.0.0.1). Once the server is exposed on the LAN/Tailscale (node_lan_bind), the
whole HTTP API would otherwise be reachable unauthenticated. This middleware
closes that hole:

- Requests from loopback are trusted (the local app) and pass through.
- Requests from any other address must present a valid durable per-device
  token (minted when an operator approves the device).
- The node WebSocket handshake (/ws/node) is exempt: it authenticates itself in
  the connect message.

The helpers are split out from the middleware so they can be unit-tested without
constructing an ASGI scope.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from starlette.responses import JSONResponse

# Hosts treated as the trusted local machine. Empty string and "testclient"
# cover in-process ASGI transports (Starlette TestClient) — a real network peer
# address is filled by the server and can't be spoofed to these values.
LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost", "", "testclient"}

# Paths reachable from remote without a token (they self-authenticate).
_WS_EXEMPT_PATHS = {"/ws/node"}
_WS_FULL_ONLY_PATHS = {"/ws/voice", "/ws/dictate"}


def is_plugin_websocket(path: str) -> bool:
    """Whether ``path`` is a plugin's socket, ``/plugins/<id>/ws/<path>``."""
    parts = path.split("/")
    return (
        len(parts) >= 5
        and parts[0] == ""
        and parts[1] == "plugins"
        and bool(parts[2])
        and parts[3] == "ws"
    )


def is_plugin_event_stream(path: str) -> bool:
    """Whether ``path`` is a plugin's event stream, ``/plugins/<id>/api/stream``.

    Plugin APIs need a full-access token either way; this only lets the
    browser's ``EventSource`` carry it in the query string.
    """
    parts = path.split("/")
    return (
        len(parts) == 5
        and parts[0] == ""
        and parts[1] == "plugins"
        and bool(parts[2])
        and parts[3:] == ["api", "stream"]
    )


def websocket_needs_full_access(path: str) -> bool:
    return path in _WS_FULL_ONLY_PATHS or is_plugin_websocket(path)


# HTTP paths reachable from remote without a token, each for its own reason.
_HTTP_EXEMPT_PREFIXES = (
    "/channels/suzent/grant-changed",  # untrusted revoke hint; receiver re-verifies
    # The route validates either a durable device grant or its own short-lived,
    # artifact-specific bearer. This exception lets a one-way peer present the
    # latter without requiring a permanent reverse grant.
    "/nodes/peer-files/",
    # A2A discovery. The card is a public document by design — that is what
    # makes an agent discoverable — and the route itself 404s unless the
    # operator opted in. It authorizes nothing: /a2a/v1 still needs a grant.
    "/.well-known/agent-card.json",
    # Inbound webhooks. External services can't hold a device grant; the
    # unguessable token in the URL is the credential, checked by the route.
    "/hooks/",
    # The pairing mailbox. A device being added has no credential yet; slots
    # hold only sealed bytes and the route rate-limits each source.
    "/pair/",
)


# Exempt by EXACT path only. These must never be prefixes: "/node" as a prefix
# would also match "/nodes/devices" and "/nodes/pending/{code}/approve", handing
# the entire device API to unauthenticated remote callers.
_HTTP_EXEMPT_PATHS = {
    "/mobile/capabilities",
    "/mobile/pairing/claim",
    "/mobile/pairing/preview",
    "/mobile/pairing/collect",
    # The browser-node page. A device joining the mesh has no token yet, so the
    # page must be fetchable without one. It is static markup carrying no
    # secrets; the /ws/node handshake it then performs still requires approval.
    "/node",
    # Swapping the device roster between the user's own devices. A roster is
    # taken only if it is validly signed for this user, and the device key is
    # public; see suzent.identity.sync.
    "/identity/device",
    "/identity/roster",
    "/identity/roster/v2",
    # A restored computer asking its old devices to take it back, and their
    # sealed answer; see suzent.identity.rejoin.
    "/identity/rejoin",
    "/identity/rejoin/answer",
    # API keys for another of the user's computers: answered only to a full
    # device in the roster that signed the request, and sealed to that request;
    # see suzent.identity.key_share.
    "/identity/keys",
    # An access token for another of the user's computers: answered only to a
    # computer in the roster that signed the request, sealed to that request;
    # see suzent.identity.peer_access.
    "/identity/access",
}


def is_http_exempt(path: str) -> bool:
    return path in _HTTP_EXEMPT_PATHS or any(
        path.startswith(p) for p in _HTTP_EXEMPT_PREFIXES
    )


def is_loopback(host: str | None) -> bool:
    return (host or "") in LOOPBACK_HOSTS


# Host names a loopback client may address us by. A browser reaching
# 127.0.0.1 through a rebound DNS name is same-origin with the attacker's page,
# so CORS never runs — the Host header is the only thing that still tells the
# two apart. Names an operator legitimately fronts us with (a reverse proxy on
# the same machine) go in SUZENT_ALLOWED_HOSTS, comma-separated.
# "testserver" is the Host that Starlette's in-process TestClient sends; it
# never appears on a real network.
LOOPBACK_HOST_NAMES = {"127.0.0.1", "localhost", "::1", "[::1]", "testserver"}


def extra_allowed_hosts() -> set[str]:
    import os

    return {
        h.strip().lower()
        for h in os.getenv("SUZENT_ALLOWED_HOSTS", "").split(",")
        if h.strip()
    }


def _host_name(host_header: str) -> str:
    """The Host header's name, lowercased, without its port."""
    name = host_header.strip().lower()
    # Strip the port, keeping IPv6 brackets intact.
    if name.startswith("["):
        return name.split("]")[0] + "]"
    if ":" in name:
        return name.rsplit(":", 1)[0]
    return name


def host_header_is_local(host_header: str) -> bool:
    """Whether the Host header names this server as the local machine.

    This is the question that decides trust. An operator-configured name from
    SUZENT_ALLOWED_HOSTS is deliberately *not* local: see the middleware.
    """
    if not host_header:
        # HTTP/1.0 and some local probes send none; there is no rebinding
        # without a name, so nothing to defend against.
        return True
    return _host_name(host_header) in LOOPBACK_HOST_NAMES


def voice_origin_allowed(origin: str | None, host: str) -> bool:
    """Allow desktop/dev origins and an origin matching the WebSocket Host."""
    if not origin:
        return True
    if origin.lower() in {"suzent://app", "tauri://localhost"}:
        return True
    try:
        parsed = urlsplit(origin)
        if parsed.scheme not in {"http", "https"}:
            return False
        origin_host = (parsed.hostname or "").lower()
        if origin_host == "tauri.localhost":
            return True
        if parsed.scheme == "http" and origin_host in {"localhost", "127.0.0.1"}:
            return True
        return parsed.netloc.lower() == host.strip().lower()
    except ValueError:
        return False


def host_header_allowed(host_header: str) -> bool:
    """Whether a loopback client's Host header names this server legitimately.

    Answers the anti-rebinding question only. Being allowed is not the same as
    being trusted -- ``host_header_is_local`` decides that.
    """
    if not host_header:
        return True
    return (
        host_header_is_local(host_header)
        or _host_name(host_header) in extra_allowed_hosts()
    )


def extract_token(headers: list[tuple[bytes, bytes]]) -> str:
    """Pull a bearer token from Authorization or X-Suzent-Token headers."""
    lookup = {k.lower(): v for k, v in (headers or [])}
    auth = lookup.get(b"authorization", b"").decode("latin-1")
    if auth[:7].lower() == "bearer ":
        return auth[7:].strip()
    return lookup.get(b"x-suzent-token", b"").decode("latin-1").strip()


# Paths that may carry their token in the query string instead of a header.
#
# Deliberately tiny: a query token lands in access logs, Referer headers and
# browser history, so it is only worth it where a header is impossible. The
# browser's `EventSource` is exactly that case — it cannot set request headers,
# and these two endpoints are how the web UI receives everything the agent does.
# Both are read-only GET streams. WebSockets are the same case: the browser's
# WebSocket cannot set headers either, so the voice sockets and plugin sockets
# (/plugins/<id>/ws/<path>) take one too, as do plugin event streams
# (/plugins/<id>/api/stream).
QUERY_TOKEN_PATHS = {
    "/events/stream",
    "/subagents/stream",
    "/background-tasks/stream",
    "/ws/voice",
    "/ws/dictate",
}


def _own_computer_stream(path: str) -> bool:
    """The same event streams, shown from another computer through this one."""
    parts = path.split("/", 3)
    return (
        len(parts) == 4
        and parts[1] == "computers"
        and bool(parts[2])
        and "/" + parts[3] in QUERY_TOKEN_PATHS - _WS_FULL_ONLY_PATHS
    )


def extract_query_token(path: str, query_string: bytes | str) -> str:
    """Pull a token from the query string, for the few paths that allow it."""
    if (
        path not in QUERY_TOKEN_PATHS
        and not is_plugin_websocket(path)
        and not is_plugin_event_stream(path)
        and not _own_computer_stream(path)
    ):
        return ""
    from urllib.parse import parse_qs

    raw = (
        query_string.decode("latin-1")
        if isinstance(query_string, bytes)
        else (query_string or "")
    )
    values = parse_qs(raw).get("token") or []
    return values[0].strip() if values else ""


# Routes a remote "agent"-scope token (a control grant) may reach — just enough
# to trigger this device's agent and run what its grant allows. Everything
# else (config, sandbox, devices, …) requires a "full"-scope (host) token or
# loopback.
#   /chat, /chat/stop  → trigger / stop the agent
AGENT_ALLOWED_PATHS = {
    "/chat",
    "/chat/stop",
    "/nodes",  # read-only: a controller may list our nodes' capabilities
    "/nodes/peer-invoke",  # run a local capability on behalf of a controller
    "/channels/suzent/inbound",  # peer agent-to-agent messages
    "/channels/suzent/inbox",  # durable peer agent-to-agent messages
    "/channels/suzent/session",  # peer-owned session transcript
    "/channels/suzent/stop",  # stop the peer-owned session
    "/channels/suzent/whoami",  # peer token-validity self-check
    "/a2a/v1",  # A2A JSON-RPC: send/stream messages, get/cancel tasks
}

AGENT_ALLOWED_PREFIXES = ("/nodes/peer-files/",)


def agent_path_allowed(path: str) -> bool:
    return path in AGENT_ALLOWED_PATHS or any(
        path.startswith(prefix) for prefix in AGENT_ALLOWED_PREFIXES
    )


# Narrower scopes for the user's own computers, from their roster preset:
# "chat" talks to the agent but runs no capability on this computer, and
# "read" only sees what this computer offers.
CHAT_DENIED_PATHS = {"/nodes/peer-invoke"}
READ_ALLOWED_PATHS = {"/nodes", "/channels/suzent/whoami"}


def token_scope(token: str, device_store) -> str | None:
    """Return the scope of a token (node | read | chat | agent | full), or None.

    A grant whose status is ``paused`` is treated as invalid (returns None), so
    the holder is denied without the durable token being revoked.
    """
    if not token or device_store is None:
        return None
    try:
        rec = device_store.verify(token)
    except Exception:
        rec = None
    if not rec:
        return None
    if rec.get("status", "active") != "active":
        return None
    return rec.get("scope", "node")


def scope_allows(scope: str | None, path: str) -> bool:
    """Whether a token scope may reach an HTTP path (remote caller)."""
    if scope == "full":
        return True
    if scope == "agent":
        return agent_path_allowed(path)
    if scope == "chat":
        return agent_path_allowed(path) and path not in CHAT_DENIED_PATHS
    if scope == "read":
        return path in READ_ALLOWED_PATHS
    # "node" tokens are for the WS handshake only; no HTTP surface.
    return False


class AuthBoundaryMiddleware:
    """ASGI middleware enforcing the loopback-trusted / remote-token-required rule."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)

        # Resource handlers authenticate every request, including loopback.
        # Legacy paired-client routes continue to reject host and Node tokens.
        if (
            scope["type"] == "http"
            and scope.get("path", "").startswith(("/mobile/client/", "/api/v1/"))
        ) or (
            scope["type"] == "websocket"
            and scope.get("path") in {"/mobile/client/voice", "/api/v1/voice"}
        ):
            return await self.app(scope, receive, send)

        client = scope.get("client")
        host = client[0] if client else ""
        if is_loopback(host):
            headers = {k.lower(): v for k, v in (scope.get("headers") or [])}
            host_header = headers.get(b"host", b"").decode("latin-1")
            if not host_header_allowed(host_header):
                resp = JSONResponse(
                    {"error": f"Unrecognized Host header: {host_header}"},
                    status_code=421,
                )
                return await resp(scope, receive, send)
            # Only a genuinely local name earns the loopback trust. A name from
            # SUZENT_ALLOWED_HOSTS reaching us over loopback means a reverse
            # proxy on this machine forwarded it -- the connection is local but
            # the *caller* is not, and we have no trustworthy way to tell who
            # they were. Such a request falls through to the token check below,
            # exactly as if it had arrived from the network directly.
            if host_header_is_local(host_header):
                return await self.app(scope, receive, send)

        path = scope.get("path", "")
        # The node WebSocket authenticates itself in its handshake.
        if scope["type"] == "websocket" and path in _WS_EXEMPT_PATHS:
            return await self.app(scope, receive, send)
        # HTTP bootstrap endpoints (issue no secret; operator-gated).
        if scope["type"] == "http" and is_http_exempt(path):
            return await self.app(scope, receive, send)
        # The web UI's own static shell. Imported lazily so the auth boundary
        # stays importable (and unit-testable) without the server package.
        if scope["type"] == "http":
            from suzent.webui import is_public_asset

            if is_public_asset(path):
                return await self.app(scope, receive, send)

        tok_scope = self._token_scope(scope)
        if tok_scope is None:
            # No/invalid token.
            if scope["type"] == "http":
                resp = JSONResponse(
                    {"error": "Unauthorized: remote access requires a node token"},
                    status_code=401,
                )
                return await resp(scope, receive, send)
            await send({"type": "websocket.close", "code": 1008})
            return

        if scope["type"] == "websocket":
            if websocket_needs_full_access(path) and tok_scope != "full":
                await send({"type": "websocket.close", "code": 1008})
                return
            return await self.app(scope, receive, send)
        if scope_allows(tok_scope, path):
            return await self.app(scope, receive, send)

        # Valid token, but its scope doesn't cover this route.
        resp = JSONResponse(
            {
                "error": (
                    f"Forbidden: this token's scope ('{tok_scope}') can't access "
                    f"{path}. A host-scope token is required for full access."
                )
            },
            status_code=403,
        )
        return await resp(scope, receive, send)

    def _token_scope(self, scope) -> str | None:
        token = extract_token(scope.get("headers", [])) or extract_query_token(
            scope.get("path", ""), scope.get("query_string", b"")
        )
        app = scope.get("app")
        nm = getattr(getattr(app, "state", None), "node_manager", None)
        device_store = getattr(nm, "device_store", None) if nm is not None else None
        return token_scope(token, device_store)
