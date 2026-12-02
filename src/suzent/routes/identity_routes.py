"""The user identity: who this device belongs to, and the user's devices.

Reading is open to any authorized client. Every change, and the recovery
phrase, is limited to the local desktop app: the phrase can add devices as
the user, and the roster decides which devices speak for them.
"""

from __future__ import annotations

import asyncio
import traceback

from starlette.requests import Request
from starlette.responses import JSONResponse

from suzent.identity import keys
from suzent.identity.roster import RosterBody, RosterError
from suzent.identity.store import get_identity_store
from suzent.logger import get_logger
from suzent.tools.browser.extension.routes import local_setup_request

logger = get_logger(__name__)

LOCAL_HEADER = "x-suzent-identity"


def _local_only(request: Request) -> JSONResponse | None:
    if local_setup_request(request) and request.headers.get(LOCAL_HEADER) == "1":
        return None
    return JSONResponse(
        {"error": "Open the Suzent desktop app on this computer to do this"},
        status_code=403,
    )


def _identity_json(body: RosterBody, this_device: str, has_phrase: bool) -> dict:
    return {
        "user_key": body.user_key,
        "fingerprint": keys.fingerprint(body.user_key),
        "version": body.version,
        "profile": body.profile.model_dump(mode="json"),
        "has_phrase": has_phrase,
        "devices": [
            {
                "device_key": d.device_key,
                "fingerprint": keys.fingerprint(d.device_key),
                "name": d.name,
                "preset": d.preset,
                "can_link": d.can_link,
                "added_at": d.added_at,
                "hops": len(d.chain),
                "this_device": d.device_key == this_device,
            }
            for d in body.devices
        ],
    }


def _state() -> dict:
    store = get_identity_store()
    signed = store.roster()
    device = store.device
    return {
        "device": {"key": device.public_hex, "fingerprint": device.fingerprint},
        "identity": (
            _identity_json(signed.body, device.public_hex, store.phrase() is not None)
            if signed
            else None
        ),
    }


async def _run(request: Request, action) -> JSONResponse:
    if denied := _local_only(request):
        return denied
    try:
        result = await asyncio.to_thread(action)
    except (RosterError, ValueError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception:
        logger.error("Identity change failed: {}", traceback.format_exc())
        return JSONResponse({"error": "Identity change failed"}, status_code=500)
    return JSONResponse(result)


async def identity_state(request: Request) -> JSONResponse:
    try:
        return JSONResponse(await asyncio.to_thread(_state))
    except Exception:
        logger.error("Reading the identity failed: {}", traceback.format_exc())
        return JSONResponse({"error": "Could not read the identity"}, status_code=500)


async def identity_create(request: Request) -> JSONResponse:
    data = await request.json()

    def action() -> dict:
        phrase = str(data.get("phrase") or "").strip() or None
        user = get_identity_store().create(
            str(data.get("name", "")).strip(),
            str(data.get("device_name") or "").strip() or None,
            phrase,
        )
        # A restored identity's words are already written down somewhere.
        return {"phrase": None if phrase else user.phrase, **_state()}

    return await _run(request, action)


async def identity_rename(request: Request) -> JSONResponse:
    data = await request.json()

    def action() -> dict:
        get_identity_store().set_profile(name=str(data.get("name", "")).strip())
        return _state()

    return await _run(request, action)


async def identity_set_preset(request: Request) -> JSONResponse:
    data = await request.json()
    device_key = request.path_params["device_key"]

    def action() -> dict:
        get_identity_store().set_preset(device_key, data.get("preset"))
        return _state()

    return await _run(request, action)


async def identity_revoke_device(request: Request) -> JSONResponse:
    device_key = request.path_params["device_key"]

    def action() -> dict:
        get_identity_store().revoke(device_key)
        return _state()

    return await _run(request, action)


async def identity_reveal_phrase(request: Request) -> JSONResponse:
    def action() -> dict:
        phrase = get_identity_store().phrase()
        if phrase is None:
            raise ValueError("This device does not keep the recovery phrase")
        return {"phrase": phrase}

    return await _run(request, action)


async def identity_forget_phrase(request: Request) -> JSONResponse:
    def action() -> dict:
        get_identity_store().forget_phrase()
        return _state()

    return await _run(request, action)
