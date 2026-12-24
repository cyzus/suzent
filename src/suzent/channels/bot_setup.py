"""Checks a pasted bot token and finishes the setup the platform allows by API.

These calls run before the channel's own package is installed, so they talk to
the platforms over plain HTTP.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlencode

import httpx

TELEGRAM_API = "https://api.telegram.org"
DISCORD_API = "https://discord.com/api/v10"
SLACK_API = "https://slack.com/api"

DISCORD_MESSAGE_CONTENT = 1 << 18
DISCORD_MESSAGE_CONTENT_LIMITED = 1 << 19
DISCORD_PERMISSIONS = (
    1 << 6  # Add Reactions
    | 1 << 10  # View Channels
    | 1 << 11  # Send Messages
    | 1 << 15  # Attach Files
    | 1 << 16  # Read Message History
)


class BotSetupError(Exception):
    """A setup that cannot continue; ``code`` tells the settings UI why."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class BotSetup:
    bot_name: str
    # Opens the bot in the chat app, or invites it to a server on Discord.
    link: str
    owner_id: str | None = None
    # False when Discord did not let the message content intent be turned on.
    reads_messages: bool = True
    # Setting name and value that identify the connection to wait for.
    credential: tuple[str, str] = field(default=("", ""), repr=False)


class BotSetupClient:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def _request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, str] | None = None,
        json: dict[str, Any] | None = None,
    ) -> tuple[int, dict[str, Any]]:
        try:
            async with httpx.AsyncClient(
                timeout=15, transport=self._transport
            ) as client:
                response = await client.request(
                    method, url, headers=headers, params=params, json=json
                )
            body = response.json()
        # InvalidURL: a pasted token with characters no URL or header can hold.
        except (httpx.InvalidURL, UnicodeEncodeError, httpx.LocalProtocolError):
            raise BotSetupError("invalid_token") from None
        except (httpx.HTTPError, ValueError):
            # Not chained: Telegram puts the token in the URL the error names.
            raise BotSetupError("unreachable") from None
        if response.status_code >= 500 or response.status_code == 429:
            raise BotSetupError("unreachable")
        return response.status_code, body if isinstance(body, dict) else {}

    async def telegram(self, token: str) -> BotSetup:
        _, body = await self._request("GET", f"{TELEGRAM_API}/bot{token}/getMe")
        if not body.get("ok"):
            raise BotSetupError("invalid_token")
        username = body["result"]["username"]
        return BotSetup(
            bot_name=f"@{username}",
            link=f"https://t.me/{username}",
            credential=("token", token),
        )

    async def discord(self, token: str) -> BotSetup:
        url = f"{DISCORD_API}/applications/@me"
        headers = {
            "Authorization": f"Bot {token}",
            "User-Agent": "DiscordBot (https://suzent.com, 1.0)",
        }
        status, app = await self._request("GET", url, headers=headers)
        if status != 200:
            raise BotSetupError("invalid_token")

        flags = app.get("flags") or 0
        reads_messages = bool(
            flags & (DISCORD_MESSAGE_CONTENT | DISCORD_MESSAGE_CONTENT_LIMITED)
        )
        if not reads_messages:
            status, _ = await self._request(
                "PATCH",
                url,
                headers=headers,
                json={"flags": flags | DISCORD_MESSAGE_CONTENT_LIMITED},
            )
            reads_messages = status == 200

        # An app owned by a team reports a stand-in user as its owner.
        owner_id = (app.get("team") or {}).get("owner_user_id") or (
            app.get("owner") or {}
        ).get("id")
        query = urlencode(
            {
                "client_id": app["id"],
                "scope": "bot",
                "permissions": DISCORD_PERMISSIONS,
            }
        )
        return BotSetup(
            bot_name=app.get("name") or "Discord",
            link=f"https://discord.com/oauth2/authorize?{query}",
            owner_id=owner_id,
            reads_messages=reads_messages,
            credential=("token", token),
        )

    async def _slack(self, method: str, token: str, **params: str) -> dict[str, Any]:
        _, body = await self._request(
            "POST",
            f"{SLACK_API}/{method}",
            headers={"Authorization": f"Bearer {token}"},
            params=params,
        )
        return body

    async def slack(self, bot_token: str, app_token: str) -> BotSetup:
        identity = await self._slack("auth.test", bot_token)
        # Only bot tokens name a bot; a user token would act as that person.
        if not identity.get("ok") or not identity.get("bot_id"):
            raise BotSetupError("invalid_bot_token")
        if not (await self._slack("apps.connections.open", app_token)).get("ok"):
            raise BotSetupError("invalid_app_token")

        info = await self._slack("bots.info", bot_token, bot=identity["bot_id"])
        query = {"team": identity["team_id"]}
        if app_id := (info.get("bot") or {}).get("app_id"):
            query["app"] = app_id
        else:
            query["channel"] = identity["user_id"]
        return BotSetup(
            bot_name=f"@{identity['user']}",
            link=f"https://slack.com/app_redirect?{urlencode(query)}",
            credential=("bot_token", bot_token),
        )
