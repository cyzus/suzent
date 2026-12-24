"""One-scan creation of a Feishu / Lark app.

Speaks the device-authorization flow (RFC 8628) behind ``register_app`` in the
official ``lark-oapi`` SDK. It is implemented here because the SDK is only
installed once Feishu is set up, which is after the QR code has to be shown.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

import httpx

FEISHU_ACCOUNTS_URL = "https://accounts.feishu.cn"
LARK_ACCOUNTS_URL = "https://accounts.larksuite.com"
LARK_API_URL = "https://open.larksuite.com"
REGISTRATION_PATH = "/oauth/v1/app/registration"
DEFAULT_EXPIRES_IN = 600
DEFAULT_INTERVAL = 5
SLOW_DOWN_SECONDS = 5


class RegistrationStatus(StrEnum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    DENIED = "denied"
    EXPIRED = "expired"


class FeishuRegistrationError(Exception):
    """Feishu refused the registration or answered with something unusable."""


@dataclass(frozen=True)
class FeishuAppCredentials:
    app_id: str
    app_secret: str = field(repr=False)
    # Empty for Feishu, the API address for Lark: the `domain` setting.
    domain: str = ""
    open_id: str | None = None


@dataclass
class FeishuRegistration:
    """One QR code and the state of the scan it is waiting for."""

    device_code: str = field(repr=False)
    qr_url: str
    expires_at: float
    interval: float = DEFAULT_INTERVAL
    accounts_url: str = FEISHU_ACCOUNTS_URL
    next_poll_at: float = 0.0
    status: RegistrationStatus = RegistrationStatus.PENDING
    credentials: FeishuAppCredentials | None = None


class FeishuRegistrationClient:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def _post(self, accounts_url: str, form: dict[str, str]) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=15, transport=self._transport) as client:
            response = await client.post(accounts_url + REGISTRATION_PATH, data=form)
        # A pending scan is reported as an OAuth error, so 4xx bodies are read too.
        try:
            body = response.json()
        except ValueError:
            body = None
        if response.status_code >= 500 or not isinstance(body, dict):
            raise httpx.HTTPStatusError(
                f"Feishu answered with HTTP {response.status_code}",
                request=response.request,
                response=response,
            )
        return body

    async def start(self) -> FeishuRegistration:
        init = await self._post(FEISHU_ACCOUNTS_URL, {"action": "init"})
        if "client_secret" not in (init.get("supported_auth_methods") or []):
            raise FeishuRegistrationError("Feishu does not offer app creation by scan")

        begin = await self._post(
            FEISHU_ACCOUNTS_URL,
            {
                "action": "begin",
                "archetype": "PersonalAgent",
                "auth_method": "client_secret",
                "request_user_info": "open_id",
            },
        )
        device_code = begin.get("device_code")
        verification_url = begin.get("verification_uri_complete")
        if not device_code or not verification_url:
            raise FeishuRegistrationError(_error_text(begin))
        return FeishuRegistration(
            device_code=device_code,
            qr_url=_qr_url(verification_url),
            expires_at=time.time() + (begin.get("expires_in") or DEFAULT_EXPIRES_IN),
            interval=begin.get("interval") or DEFAULT_INTERVAL,
        )

    async def poll(self, registration: FeishuRegistration) -> None:
        """Update ``registration``, asking Feishu no more often than it allows."""
        now = time.time()
        if registration.status is not RegistrationStatus.PENDING:
            return
        if now >= registration.expires_at:
            registration.status = RegistrationStatus.EXPIRED
            return
        if now < registration.next_poll_at:
            return
        registration.next_poll_at = now + registration.interval

        form = {"action": "poll", "device_code": registration.device_code}
        body = await self._post(registration.accounts_url, form)
        # Lark accounts are only recognised after the scan, and only Lark's own
        # server hands out their credentials.
        if (
            not body.get("client_secret")
            and _is_lark(body)
            and registration.accounts_url != LARK_ACCOUNTS_URL
        ):
            registration.accounts_url = LARK_ACCOUNTS_URL
            body = await self._post(LARK_ACCOUNTS_URL, form)

        if body.get("client_id") and body.get("client_secret"):
            on_lark = _is_lark(body) or registration.accounts_url == LARK_ACCOUNTS_URL
            registration.credentials = FeishuAppCredentials(
                app_id=body["client_id"],
                app_secret=body["client_secret"],
                domain=LARK_API_URL if on_lark else "",
                open_id=(body.get("user_info") or {}).get("open_id"),
            )
            registration.status = RegistrationStatus.CONFIRMED
            return

        match body.get("error"):
            case "authorization_pending":
                pass
            case "slow_down":
                registration.interval += SLOW_DOWN_SECONDS
                registration.next_poll_at = now + registration.interval
            case "access_denied":
                registration.status = RegistrationStatus.DENIED
            case "expired_token":
                registration.status = RegistrationStatus.EXPIRED
            case _:
                raise FeishuRegistrationError(_error_text(body))


def _is_lark(body: dict[str, Any]) -> bool:
    return (body.get("user_info") or {}).get("tenant_brand") == "lark"


def _error_text(body: dict[str, Any]) -> str:
    return str(
        body.get("error_description")
        or body.get("error")
        or "Unexpected answer from Feishu"
    )


def _qr_url(verification_url: str) -> str:
    """Add the parameters the SDK sends, which open the app-creation page."""
    parts = urlsplit(verification_url)
    query = parse_qs(parts.query) | {
        "from": ["sdk"],
        "tp": ["sdk"],
        "source": ["python-sdk/suzent"],
        "name": ["Suzent"],
    }
    return urlunsplit(parts._replace(query=urlencode(query, doseq=True)))
