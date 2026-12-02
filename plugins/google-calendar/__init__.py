"""Google Calendar through the personal-calendar endpoint of Google's MCP service."""

import os
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from suzent.plugins import Integration, PluginContext


class _DesktopClient(BaseModel):
    client_id: str = Field(min_length=1)
    client_secret: str = Field(min_length=1)


class _GoogleCredentials(BaseModel):
    installed: _DesktopClient


def _credentials() -> dict[str, str]:
    name = "SUZENT_GOOGLE_CALENDAR_CLIENT_FILE"
    location = os.environ.get(name)
    if not location and os.name == "nt":
        import winreg

        # An already-running launcher may pass an older environment to the backend.
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
                value, kind = winreg.QueryValueEx(key, name)
            if kind in (winreg.REG_SZ, winreg.REG_EXPAND_SZ):
                location = (
                    os.path.expandvars(value) if kind == winreg.REG_EXPAND_SZ else value
                )
        except OSError:
            pass
    if not location:
        raise ValueError(
            "Import your Google Desktop OAuth JSON or enter your Client ID and Client Secret in Settings → Services (or set SUZENT_GOOGLE_CALENDAR_CLIENT_FILE)."
        )
    try:
        client = _GoogleCredentials.model_validate_json(Path(location).read_bytes())
    except (OSError, ValidationError):
        raise ValueError(
            "Unable to read the Google Desktop OAuth client JSON file. Check the path and download a Desktop app credential."
        ) from None
    return client.installed.model_dump()


def _toolset(client: Any) -> Any:
    from pydantic_ai.mcp import MCPToolset

    return MCPToolset(client, id="google_calendar").prefixed("google_calendar")


def register(ctx: PluginContext) -> None:
    ctx.register_integration(
        Integration(
            id="calendar",
            name="Google Calendar",
            url="https://calendarmcp.googleapis.com/mcp/v1self",
            auth="oauth",
            scopes=tuple(
                f"https://www.googleapis.com/auth/calendar.{scope}"
                for scope in ("calendarlist.readonly", "events.freebusy", "events")
            ),
            requires_oauth_client=True,
            oauth_help_url=(
                "https://console.cloud.google.com/auth/overview/personal"
                "?apis=ws,wsmcp,tasksmcp&clientType=desktop&isAgent=true"
            ),
            oauth_credentials=_credentials,
            build=_toolset,
        )
    )
