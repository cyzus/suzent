"""Joining the identity enoxian already has on this computer.

When enoxian was set up first, Suzent joins that identity instead of
starting a second one. The user approves in Suzent; Suzent then asks the
enoxian daemon here, on its loopback API with the API token from enoxian's
own folder. That token already lets any program run by this user act as the
daemon, so holding it is what shows the request comes from this computer.
enoxian signs this device into its roster as a full device, as ``enox link``
would, and answers with the chain and the roster, which are checked here
before anything is kept.

The other direction (Suzent first, enoxian asking for a certificate) is
``local_attest``.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import httpx

from suzent.identity import keys
from suzent.identity.chain import ChainLink, verify_chain
from suzent.identity.device import renew_device_identity
from suzent.identity.roster import RosterBody, RosterError, SignedRoster
from suzent.identity.store import IdentityStore
from suzent.logger import get_logger

logger = get_logger(__name__)

DEFAULT_API = "http://127.0.0.1:36521"
JOIN_DOMAIN = b"suzent-local-join-request-v1"
TIMEOUT = 5


class EnoxianLocalError(ValueError):
    """enoxian on this computer cannot be joined."""


def _home() -> Path:
    if home := os.environ.get("ENOXIAN_HOME"):
        return Path(home)
    return Path.home() / ".enoxian"


def _api() -> str:
    return os.environ.get("ENOXIAN_API", DEFAULT_API).rstrip("/").removesuffix("/api")


def _token() -> str | None:
    try:
        return (_home() / "api.token").read_text("utf-8").strip() or None
    except OSError:
        return None


def join_message(device_key: str) -> bytes:
    return keys.framed(JOIN_DOMAIN, bytes.fromhex(device_key))


class EnoxianLocal:
    def __init__(
        self,
        api: str | None = None,
        token: str | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api = api or _api()
        self._token = token
        self._client = client

    def _headers(self) -> dict[str, str] | None:
        token = self._token or _token()
        return {"authorization": f"Bearer {token}"} if token else None

    async def _request(self, method: str, path: str, **kwargs) -> httpx.Response:
        headers = self._headers()
        if headers is None:
            raise EnoxianLocalError("enoxian is not set up on this computer")
        # No ambient proxy: this only ever talks to this computer.
        client = self._client or httpx.AsyncClient(timeout=TIMEOUT, trust_env=False)
        try:
            return await client.request(
                method, f"{self._api}{path}", headers=headers, **kwargs
            )
        except httpx.HTTPError as exc:
            raise EnoxianLocalError("enoxian is not running on this computer") from exc
        finally:
            if self._client is None:
                await client.aclose()

    async def identity(self) -> dict[str, Any] | None:
        """The identity enoxian here belongs to, if it has one Suzent could join."""
        try:
            response = await self._request("GET", "/api/identity")
        except EnoxianLocalError:
            return None
        if response.status_code != 200:
            return None
        data = response.json()
        attestation = data.get("attestation") or {}
        roster = data.get("roster") or {}
        user = data.get("user_pubkey_hex")
        if attestation.get("status") != "valid" or not user:
            return None
        return {
            "name": roster.get("profile_name") or data.get("user_handle") or "",
            "user_key": user,
            "fingerprint": keys.fingerprint(user),
            "devices": roster.get("devices", 0),
            # Why enoxian may not add this device, when it may not.
            "refusal": roster.get("refusal"),
        }

    async def join(self, store: IdentityStore, device_name: str) -> RosterBody:
        """Join enoxian's identity with a fresh device key."""
        if store.roster() is not None:
            raise EnoxianLocalError("This device already belongs to an identity")
        # A key that was removed from a roster can never come back.
        store.renew_device_key(renew_device_identity)
        device_key = store.device.public_hex
        response = await self._request(
            "POST",
            "/api/identity/local-join",
            json={
                "device_pubkey_hex": device_key,
                "label": device_name[:64],
                "proof": store.device.sign(join_message(device_key)),
            },
        )
        data = response.json() if response.content else {}
        if response.status_code != 200 or data.get("status") != "joined":
            raise EnoxianLocalError(
                data.get("error") or f"enoxian refused ({response.status_code})"
            )
        return adopt(store, data)


def adopt(store: IdentityStore, answer: dict[str, Any]) -> RosterBody:
    """Keep the roster enoxian sent, once it shows this device belongs."""
    try:
        signed = SignedRoster.model_validate(answer["roster"])
        user = keys.decode_public_key_hex(str(answer["user_pubkey_hex"]))
        chain = [ChainLink.model_validate(link) for link in answer["attestation_chain"]]
    except (KeyError, TypeError, ValueError) as exc:
        raise EnoxianLocalError("enoxian sent an incomplete answer") from exc
    me = store.device.public_hex
    if signed.body.user_key != user:
        raise EnoxianLocalError("enoxian sent a mismatched identity")
    member = signed.body.device(me)
    if member is None or not verify_chain(user, me, chain, signed.body.revoked):
        raise EnoxianLocalError("enoxian did not vouch for this device")
    try:
        body = store.accept(signed)
    except RosterError as exc:
        raise EnoxianLocalError(str(exc)) from exc
    logger.info("Joined identity {} from enoxian", keys.fingerprint(user))
    return body
