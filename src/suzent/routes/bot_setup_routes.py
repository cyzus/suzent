"""Guided setup of Telegram, Discord and Slack bots, for the settings UI."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse

from suzent.channels.bot_setup import BotSetup, BotSetupClient, BotSetupError
from suzent.channels.claims import claims
from suzent.config.paths import user_config_file
from suzent.logger import get_logger
from suzent.routes.config_routes import _apply_social_config

logger = get_logger(__name__)

# What the settings UI holds in place of a secret that is already saved.
MASK = "********"


def _saved_config() -> dict[str, Any]:
    path = user_config_file("social.json")
    if not path.exists():
        return {}
    config = json.loads(path.read_text(encoding="utf-8"))
    return config if isinstance(config, dict) else {}


def _platform_settings(config: dict[str, Any], platform: str) -> dict[str, Any]:
    settings = config.get(platform)
    return settings if isinstance(settings, dict) else {}


async def _credentials(platform: str, sent: dict[str, Any], *keys: str) -> list[str]:
    values = {key: str(sent.get(key) or "").strip() for key in keys}
    if MASK in values.values():
        saved = _platform_settings(await asyncio.to_thread(_saved_config), platform)
        for key, value in values.items():
            if value == MASK:
                values[key] = str(saved.get(key) or "")
    for key, value in values.items():
        if not value:
            raise BotSetupError(f"missing_{key}")
    return list(values.values())


async def _set_up(platform: str, sent: dict[str, Any]) -> BotSetup:
    client = BotSetupClient()
    match platform:
        case "telegram":
            return await client.telegram(*await _credentials(platform, sent, "token"))
        case "discord":
            return await client.discord(*await _credentials(platform, sent, "token"))
        case "slack":
            return await client.slack(
                *await _credentials(platform, sent, "bot_token", "app_token")
            )
        case _:
            raise BotSetupError("unknown_platform")


async def set_up_bot(request: Request) -> JSONResponse:
    """POST /social/setup/{platform}: check the tokens and say what is left to do."""
    platform = request.path_params["platform"]
    try:
        sent = await request.json()
    except ValueError:
        sent = None
    if not isinstance(sent, dict):
        return JSONResponse({"error": "invalid_request"}, status_code=400)
    try:
        setup = await _set_up(platform, sent)
    except BotSetupError as exc:
        logger.warning("Setting up the {} bot failed: {}", platform, exc.code)
        return JSONResponse({"error": exc.code}, status_code=400)

    await _retry_saved_connection(request.app, platform, setup.credential)
    payload: dict[str, Any] = {
        "bot_name": setup.bot_name,
        "link": setup.link,
        "owner_id": setup.owner_id,
        "reads_messages": setup.reads_messages,
    }
    # Discord names the app's owner; elsewhere the person has to message the bot.
    if platform != "discord":
        claim = claims.create(platform, setup.credential)
        payload["claim"] = {"id": claim.id, "code": claim.code}
        if platform == "telegram":
            payload["link"] = f"{setup.link}?start={claim.code}"
    return JSONResponse(payload)


def _is_listening(app: Any, platform: str, credential: tuple[str, str]) -> bool:
    """Whether the bot being set up is connected, not the one it replaces."""
    brain = getattr(app.state, "social_brain", None)
    channel = brain and brain.channel_manager.channels.get(platform)
    key, value = credential
    return bool(channel and channel.is_connected and channel.config.get(key) == value)


async def _retry_saved_connection(
    app: Any, platform: str, credential: tuple[str, str]
) -> None:
    """Restart the chat apps when these tokens are saved but not connected.

    New tokens connect when the settings page saves them; tokens that were
    already saved change nothing there, so a failed connection would stay down.
    """
    if _is_listening(app, platform, credential):
        return
    config = await asyncio.to_thread(_saved_config)
    settings = _platform_settings(config, platform)
    key, value = credential
    if settings.get("enabled") and settings.get(key) == value:
        asyncio.create_task(_apply_social_config(app, config))


async def get_claim(request: Request) -> JSONResponse:
    """GET /social/setup/claims/{claim_id}: whether the code reached the bot."""
    claim = claims.get(request.path_params["claim_id"])
    if claim is None or claim.expired:
        return JSONResponse({"status": "expired"})
    if claim.user_id is not None:
        return JSONResponse({"status": "claimed", "user_id": claim.user_id})
    listening = _is_listening(request.app, claim.platform, claim.credential)
    status = "waiting" if listening else "connecting"
    return JSONResponse({"status": status})
