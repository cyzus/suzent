"""Hosted services a plugin connects the agent to, through their MCP servers.

A plugin declares an ``Integration`` with ``ctx.register_integration()``: how
the user signs in, and how to build the service's toolset once they have.
Suzent owns the rest: it stores the credential in its secret store, shows the
sign-in on the plugins page, and wraps every toolset so calls the server does
not mark read-only go through the user's tool approvals, like any MCP server.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Callable, Literal

from suzent.logger import get_logger

logger = get_logger(__name__)

AuthKind = Literal["oauth", "token"]

#: Secret store prefix for tokens the user pastes in (``auth="token"``).
TOKEN_KEY_PREFIX = "SUZENT_MCP_TOKEN::"
#: Secret store prefix for user-supplied OAuth client credentials (BYOC).
OAUTH_CLIENT_KEY_PREFIX = "SUZENT_MCP_OAUTH_CLIENT::"


@dataclass(frozen=True)
class Integration:
    """One hosted service.

    ``build`` receives what the sign-in produced and returns a pydantic-ai
    toolset: for ``auth="oauth"`` a FastMCP client that refreshes its own
    tokens, for ``auth="token"`` the token string. It runs when the agent is
    built, only while the user is signed in.
    """

    id: str
    name: str
    url: str
    auth: AuthKind
    build: Callable[[Any], Any] = field(repr=False)
    scopes: tuple[str, ...] = ()
    #: For ``auth="token"``: where the user creates one, shown next to the field.
    token_help_url: str | None = None
    #: For ``auth="oauth"``: whether the user must supply their own OAuth client
    #: credentials (Client ID + Client Secret or Desktop JSON) instead of DCR.
    requires_oauth_client: bool = False
    #: For ``requires_oauth_client=True``: setup guide link shown next to fields.
    oauth_help_url: str | None = None
    oauth_credentials: Callable[[], dict[str, str]] | None = field(
        default=None, repr=False
    )


#: Why each connected integration last failed to connect, by namespace.
_last_errors: dict[str, str] = {}


def _tolerant(toolset: Any, key: str) -> Any:
    """Wrap ``toolset`` so a service that can't connect offers no tools."""
    from suzent.core.mcp_health import tolerant

    return tolerant(toolset, key, _last_errors)


def last_error(plugin_id: str, integration: "Integration") -> str | None:
    return _last_errors.get(namespace(plugin_id, integration))


def forget_error(plugin_id: str, integration: "Integration") -> None:
    _last_errors.pop(namespace(plugin_id, integration), None)


def namespace(plugin_id: str, integration: Integration) -> str:
    return f"{plugin_id}.{integration.id}"


def token_key(plugin_id: str, integration: Integration) -> str:
    return f"{TOKEN_KEY_PREFIX}{namespace(plugin_id, integration)}"


def oauth_client_key(plugin_id: str, integration: Integration) -> str:
    return f"{OAUTH_CLIENT_KEY_PREFIX}{namespace(plugin_id, integration)}"


def parse_oauth_client_payload(body: Mapping[str, Any] | None) -> dict[str, str] | None:
    """Extract user-supplied OAuth client credentials from a connect request body.

    Accepts either ``clientJson`` (Google Desktop OAuth JSON or a flat
    ``client_id`` / ``client_secret`` object) or explicit ``clientId`` +
    ``clientSecret`` fields. Returns ``None`` when no client fields were sent.
    """
    if not isinstance(body, Mapping):
        return None
    raw_json = body.get("clientJson")
    if raw_json is not None and str(raw_json).strip():
        try:
            parsed = json.loads(str(raw_json))
        except ValueError:
            raise ValueError(
                "Unable to parse the OAuth client JSON. Download a Desktop app credential JSON."
            ) from None
        if not isinstance(parsed, dict):
            raise ValueError(
                "Invalid OAuth client JSON. Download a Desktop app credential JSON."
            )
        if "installed" in parsed:
            node = parsed["installed"]
        elif "web" in parsed:
            raise ValueError(
                "Use a Desktop app OAuth credential JSON (not a Web application credential)."
            )
        else:
            node = parsed
        if not isinstance(node, dict):
            raise ValueError(
                "Invalid OAuth client JSON. Download a Desktop app credential JSON."
            )
        client_id = str(node.get("client_id") or "").strip()
        client_secret = str(node.get("client_secret") or "").strip()
        if not client_id or not client_secret:
            raise ValueError(
                "The OAuth client JSON must contain both client_id and client_secret."
            )
        return {"client_id": client_id, "client_secret": client_secret}

    has_id = "clientId" in body or "client_id" in body
    has_secret = "clientSecret" in body or "client_secret" in body
    if not has_id and not has_secret:
        return None
    client_id = str(body.get("clientId") or body.get("client_id") or "").strip()
    client_secret = str(
        body.get("clientSecret") or body.get("client_secret") or ""
    ).strip()
    if not client_id and not client_secret:
        return None
    if not client_id or not client_secret:
        raise ValueError("Enter both Client ID and Client Secret.")
    return {"client_id": client_id, "client_secret": client_secret}


def load_stored_oauth_client(
    plugin_id: str, integration: Integration
) -> dict[str, str] | None:
    from suzent.core.secrets import get_secret_manager

    raw = get_secret_manager().get_backend_only(
        oauth_client_key(plugin_id, integration)
    )
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        logger.warning(
            "Stored OAuth client credentials for {}/{} are unreadable",
            plugin_id,
            integration.id,
        )
        return None
    if not isinstance(data, dict):
        return None
    client_id = str(data.get("client_id") or "").strip()
    client_secret = str(data.get("client_secret") or "").strip()
    if not client_id or not client_secret:
        return None
    return {"client_id": client_id, "client_secret": client_secret}


def save_oauth_client(
    plugin_id: str, integration: Integration, credentials: Mapping[str, str]
) -> None:
    from suzent.core.secrets import get_secret_manager

    payload = json.dumps(
        {
            "client_id": credentials["client_id"],
            "client_secret": credentials["client_secret"],
        }
    )
    get_secret_manager().set_backend_only(
        oauth_client_key(plugin_id, integration), payload
    )


def clear_oauth_client(plugin_id: str, integration: Integration) -> None:
    from suzent.core.secrets import get_secret_manager

    get_secret_manager().delete(oauth_client_key(plugin_id, integration))


def resolve_oauth_credentials(
    plugin_id: str, integration: Integration
) -> dict[str, str]:
    """Return OAuth client credentials from keychain storage, or plugin fallback."""
    stored = load_stored_oauth_client(plugin_id, integration)
    if stored is not None:
        return stored
    if integration.oauth_credentials is not None:
        return integration.oauth_credentials()
    if integration.requires_oauth_client:
        raise ValueError(
            "Add your OAuth Client ID and Client Secret (or import the Desktop app JSON) before signing in."
        )
    return {}


def oauth_client_status(
    plugin_id: str, integration: Integration
) -> tuple[bool, Literal["stored", "env"] | None]:
    if load_stored_oauth_client(plugin_id, integration) is not None:
        return True, "stored"
    if integration.oauth_credentials is not None:
        try:
            creds = integration.oauth_credentials()
            if creds and creds.get("client_id"):
                return True, "env"
        except ValueError:
            return False, None
    return False, None


def is_connected(plugin_id: str, integration: Integration) -> bool:
    from suzent.core.secrets import get_secret_manager

    if integration.auth == "token":
        return get_secret_manager().has_backend_value(token_key(plugin_id, integration))
    from suzent.core.mcp_oauth import has_stored_tokens

    return has_stored_tokens(namespace(plugin_id, integration))


def build_toolset(plugin_id: str, integration: Integration) -> Any | None:
    """The integration's toolset, or None while the user is not signed in."""
    if not is_connected(plugin_id, integration):
        return None
    if integration.auth == "token":
        from suzent.core.secrets import get_secret_manager

        credential = get_secret_manager().get_backend_only(
            token_key(plugin_id, integration)
        )
    else:
        from suzent.core.mcp_oauth import build_client

        credential = build_client(
            namespace(plugin_id, integration),
            integration.url,
            scopes=list(integration.scopes) or None,
            **resolve_oauth_credentials(plugin_id, integration),
        )
    return _tolerant(integration.build(credential), namespace(plugin_id, integration))


def connected_toolsets(chat_choices: Mapping[str, bool] | None = None) -> list[Any]:
    """Toolsets of every connected, switched-on integration of every loaded plugin.

    ``chat_choices`` maps namespaces (``plugin.integration``) to a chat's own
    on/off choice, which wins over the service's switch.
    """
    from suzent.plugins import get_plugin_manager

    chat_choices = chat_choices or {}
    manager = get_plugin_manager()
    toolsets = []
    for record in manager.records():
        for integration in record.integrations:
            key = namespace(record.id, integration)
            on = chat_choices.get(key)
            if on is None:
                on = manager.service_enabled(record.id, integration.id)
            if not on:
                continue
            try:
                toolset = build_toolset(record.id, integration)
            except Exception as exc:
                # One broken service must not stop the agent from starting.
                logger.warning(
                    "Integration {}/{} unavailable: {}",
                    record.id,
                    integration.id,
                    exc,
                )
                continue
            if toolset is not None:
                toolsets.append(toolset)
    return toolsets


def find(plugin_id: str, integration_id: str) -> Integration | None:
    from suzent.plugins import get_plugin_manager

    for record in get_plugin_manager().records():
        if record.id == plugin_id:
            return next(
                (i for i in record.integrations if i.id == integration_id), None
            )
    return None


def describe(plugin_id: str, integration: Integration) -> dict[str, Any]:
    from suzent.core.mcp_oauth import sign_in_status
    from suzent.plugins import get_plugin_manager

    data: dict[str, Any] = {
        "id": integration.id,
        "name": integration.name,
        "auth": integration.auth,
        "connected": is_connected(plugin_id, integration),
        "enabled": get_plugin_manager().service_enabled(plugin_id, integration.id),
        "tokenHelpUrl": integration.token_help_url,
    }
    if data["connected"] and (error := last_error(plugin_id, integration)):
        data["error"] = error
    if data["connected"]:
        from suzent.core.mcp_health import known_tools

        data["tools"] = known_tools(namespace(plugin_id, integration))
    if integration.auth == "oauth":
        if integration.requires_oauth_client:
            configured, source = oauth_client_status(plugin_id, integration)
            data["requiresOAuthClient"] = True
            data["oauthClientConfigured"] = configured
            data["oauthClientSource"] = source
            data["oauthHelpUrl"] = integration.oauth_help_url
        status = sign_in_status(namespace(plugin_id, integration))
        if status is not None and status.state in ("waiting", "failed"):
            data["signIn"] = {"state": status.state, "error": status.error}
    return data
