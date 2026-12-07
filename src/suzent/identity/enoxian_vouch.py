"""Vouching for the enoxian daemon on this computer.

When Suzent belongs to an identity and enoxian runs alongside it, Suzent
extends its own attestation chain by one link for enoxian's device key and
hands it to the daemon. Circles then prove that this computer belongs to the
same user key as Suzent, with no second pairing and no recovery phrase.

The daemon is reached the way the standalone ``enox`` CLI reaches it: the URL
from ``SUZENT_ENOXIAN_URL`` and the bearer token from ``$ENOXIAN_HOME/api.token``.
"""

from __future__ import annotations

import asyncio
import os
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel

from suzent.identity import keys
from suzent.identity.chain import ChainError, extend_chain
from suzent.identity.store import IdentityStore
from suzent.logger import get_logger

logger = get_logger(__name__)

DEFAULT_URL = "http://127.0.0.1:36521"
RECHECK_SECONDS = 600.0
_TIMEOUT = httpx.Timeout(5.0)

type VouchState = Literal[
    "no_identity",
    "unavailable",
    "outdated",
    "not_allowed",
    "proven",
    "vouched",
    "other_user",
    "failed",
]


class EnoxianUnavailable(RuntimeError):
    """The daemon is not running, or there is no token to reach it with."""


class EnoxianRefused(RuntimeError):
    """The daemon answered, and said no."""

    def __init__(self, status: int, body: dict) -> None:
        super().__init__(str(body.get("error") or f"enoxian answered {status}"))
        self.status = status
        self.code = str(body.get("code") or "")


def _canonical(key: str | None) -> str | None:
    if not key:
        return None
    try:
        return keys.decode_public_key_hex(key)
    except ValueError:
        return None


class EnoxianDaemon:
    """Just the identity endpoints of the local enoxian API."""

    def __init__(
        self, url: str, home: Path, client: httpx.AsyncClient | None = None
    ) -> None:
        self.url = url.rstrip("/")
        self.home = home
        self._client = client

    @classmethod
    def from_env(cls) -> EnoxianDaemon:
        url = os.getenv("SUZENT_ENOXIAN_URL", "").strip() or DEFAULT_URL
        home = os.getenv("ENOXIAN_HOME", "").strip()
        return cls(url, Path(home).expanduser() if home else Path.home() / ".enoxian")

    def _token(self) -> str:
        try:
            token = (self.home / "api.token").read_text(encoding="utf-8").strip()
        except OSError:
            raise EnoxianUnavailable("enoxian has no API token on this computer")
        if not token:
            raise EnoxianUnavailable("enoxian's API token is empty")
        return token

    async def _request(self, method: str, path: str, body: dict | None = None) -> dict:
        # The token is read on every call: a restarted daemon writes a new one.
        headers = {"Authorization": f"Bearer {self._token()}"}
        client = self._client or httpx.AsyncClient(timeout=_TIMEOUT, trust_env=False)
        try:
            response = await client.request(
                method, f"{self.url}{path}", json=body, headers=headers
            )
        except httpx.HTTPError as exc:
            raise EnoxianUnavailable(f"enoxian is not reachable: {exc}") from None
        finally:
            if self._client is None:
                await client.aclose()
        try:
            data = response.json()
        except ValueError:
            data = {}
        if response.status_code == 401:
            raise EnoxianUnavailable("enoxian refused Suzent's API token")
        if response.status_code >= 400:
            raise EnoxianRefused(
                response.status_code, data if isinstance(data, dict) else {}
            )
        return data if isinstance(data, dict) else {}

    async def identity(self) -> dict:
        return await self._request("GET", "/api/identity")

    async def vouch(
        self, handle: str, user_key: str, chain: list[dict], replace: bool
    ) -> dict:
        return await self._request(
            "POST",
            "/api/identity/vouch",
            {
                "handle": handle,
                "user_pubkey_hex": user_key,
                "attestation_chain": chain,
                "replace": replace,
            },
        )

    async def unvouch(self, user_key: str, signer: str) -> dict:
        return await self._request(
            "POST",
            "/api/identity/unvouch",
            {"user_pubkey_hex": user_key, "signer_pubkey_hex": signer},
        )


class VouchStatus(BaseModel):
    state: VouchState
    message: str | None = None
    user_key: str | None = None
    enoxian_device_key: str | None = None
    enoxian_user_key: str | None = None
    enoxian_attestation: str | None = None
    hops: int | None = None
    circles_updated: list[str] = []


class EnoxianVouch:
    """Keeps the local enoxian daemon proving this identity's user key."""

    def __init__(
        self,
        store: IdentityStore,
        daemon: Callable[[], EnoxianDaemon] = EnoxianDaemon.from_env,
        interval: float = RECHECK_SECONDS,
    ) -> None:
        self._store = store
        self._daemon = daemon
        self._interval = interval
        self._lock = asyncio.Lock()
        self._wake = asyncio.Event()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._last_user_key: str | None = None
        self.last: VouchStatus | None = None

    def poke(self) -> None:
        """Check soon; safe to call from any thread."""
        if self._loop is not None and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self._wake.set)

    async def run(self) -> None:
        """Check now, after every roster change, and every so often after."""
        self._loop = asyncio.get_running_loop()
        self._store.on_change(self.poke)
        while True:
            try:
                await self.check()
            except Exception:
                logger.error("Vouching for enoxian failed: {}", traceback.format_exc())
            try:
                await asyncio.wait_for(self._wake.wait(), self._interval)
            except TimeoutError:
                pass
            self._wake.clear()

    async def check(self, replace: bool = False) -> VouchStatus:
        """Vouch for enoxian if it cannot already prove this user key."""
        async with self._lock:
            status = await self._check(replace)
        if self.last is None or status.state != self.last.state:
            logger.info("enoxian vouch: {}", status.state)
        self.last = status
        return status

    async def _check(self, replace: bool) -> VouchStatus:
        signed = await asyncio.to_thread(self._store.roster)
        own_key = self._store.device.public_hex
        daemon = self._daemon()
        if signed is None:
            await self._withdraw_after_removal(daemon, own_key)
            return VouchStatus(state="no_identity")

        body = signed.body
        self._last_user_key = body.user_key
        try:
            info = await daemon.identity()
        except EnoxianUnavailable as exc:
            return VouchStatus(
                state="unavailable", message=str(exc), user_key=body.user_key
            )
        except EnoxianRefused as exc:
            return VouchStatus(state="failed", message=str(exc), user_key=body.user_key)

        attestation = info.get("attestation") or {}
        enox_device = _canonical(info.get("device_pubkey_hex"))
        enox_user = _canonical(info.get("user_pubkey_hex"))
        enox_status = attestation.get("status")
        status = VouchStatus(
            state="proven",
            user_key=body.user_key,
            enoxian_device_key=enox_device,
            enoxian_user_key=enox_user,
            enoxian_attestation=enox_status,
            hops=attestation.get("hops"),
        )
        if enox_device is None or enox_status is None:
            return status.model_copy(
                update={
                    "state": "outdated",
                    "message": "This version of enoxian cannot be vouched for; update it",
                }
            )

        proven = enox_status == "valid" and enox_user == body.user_key
        signer = _canonical(attestation.get("signer_pubkey_hex"))
        if proven and signer in set(body.revoked):
            # Still proves the user, but through a device the user removed.
            await daemon.unvouch(body.user_key, signer)
            proven = False
        if proven:
            return status
        if enox_status == "valid" and enox_user != body.user_key and not replace:
            return status.model_copy(
                update={
                    "state": "other_user",
                    "message": "enoxian on this computer belongs to another identity",
                }
            )

        me = body.device(own_key)
        if me is None or not me.can_link:
            return status.model_copy(
                update={
                    "state": "not_allowed",
                    "message": "This device may not vouch for other devices",
                }
            )
        try:
            # enoxian reads classical chains only, and the classical signature
            # in a hybrid link covers the same bytes.
            chain = extend_chain(
                [link.classical() for link in me.chain],
                own_key,
                self._store.device.sign,
                enox_device,
            )
        except ChainError as exc:
            return status.model_copy(
                update={"state": "not_allowed", "message": str(exc)}
            )

        try:
            result = await daemon.vouch(
                body.profile.name,
                body.user_key,
                [link.model_dump() for link in chain],
                replace,
            )
        except EnoxianRefused as exc:
            state: VouchState = (
                "other_user" if exc.code == "claimed_by_other_user" else "failed"
            )
            return status.model_copy(update={"state": state, "message": str(exc)})
        except EnoxianUnavailable as exc:
            return status.model_copy(
                update={"state": "unavailable", "message": str(exc)}
            )
        logger.info("Vouched for enoxian on this computer ({} hops)", len(chain))
        return status.model_copy(
            update={
                "state": "vouched",
                "enoxian_user_key": body.user_key,
                "enoxian_attestation": "valid",
                "hops": len(chain),
                "circles_updated": list(result.get("circles_updated") or []),
            }
        )

    async def _withdraw_after_removal(
        self, daemon: EnoxianDaemon, own_key: str
    ) -> None:
        """Drop the chain this device gave enoxian, once it left the identity."""
        removed = await asyncio.to_thread(self._store.removed)
        user_key = removed.body.user_key if removed is not None else self._last_user_key
        if user_key is None:
            return
        try:
            result = await daemon.unvouch(user_key, own_key)
        except (EnoxianUnavailable, EnoxianRefused) as exc:
            logger.debug("Could not withdraw enoxian's chain: {}", exc)
            return
        if result.get("status") == "unlinked":
            logger.info("Withdrew enoxian's chain after leaving the identity")
        self._last_user_key = None


_vouch: EnoxianVouch | None = None


def get_enoxian_vouch() -> EnoxianVouch:
    global _vouch
    if _vouch is None:
        from suzent.identity.store import get_identity_store

        _vouch = EnoxianVouch(get_identity_store())
    return _vouch
