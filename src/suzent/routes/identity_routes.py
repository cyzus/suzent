"""The user identity: who this device belongs to, and the user's devices.

Reading is open to any authorized client. Every change is limited to the
local desktop app, because the roster decides which devices speak for the
user. The recovery phrase leaves only once, in the answer that creates it.
"""

from __future__ import annotations

import asyncio
import json
import traceback
from urllib.parse import urlsplit

from starlette.requests import Request
from starlette.responses import JSONResponse

from suzent.config import CONFIG
from suzent.identity import keys
from suzent.identity.device import default_device_name
from suzent.identity.link import get_link_manager
from suzent.identity.nearby import browse_joiners
from suzent.identity.pairing import PairingError
from suzent.identity.roster import RosterBody, RosterError, SignedRoster
from suzent.identity.store import get_identity_store
from suzent.identity.sync import MAX_ROSTER, hello_message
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


def _added_by(body: RosterBody, chain: list) -> str | None:
    """The device that signed this one in, or None when the user key did."""
    signer = keys.decode_public_key_hex(chain[-1].signer_pubkey_hex)
    return None if signer == body.user_key else signer


def _identity_json(body: RosterBody, this_device: str) -> dict:
    by_phrase = [d for d in body.devices if _added_by(body, d.chain) is None]
    first = min(by_phrase, key=lambda d: d.added_at).device_key if by_phrase else None
    return {
        "user_key": body.user_key,
        "fingerprint": keys.fingerprint(body.user_key),
        "version": body.version,
        "profile": body.profile.model_dump(mode="json"),
        "devices": [
            {
                "device_key": d.device_key,
                "fingerprint": keys.fingerprint(d.device_key),
                "name": d.name,
                "preset": d.preset,
                "can_link": d.can_link,
                "added_at": d.added_at,
                "hops": len(d.chain),
                "added_by": _added_by(body, d.chain),
                "first": d.device_key == first,
                "this_device": d.device_key == this_device,
                "platform": d.platform,
            }
            for d in body.devices
        ],
    }


def _state() -> dict:
    store = get_identity_store()
    signed = store.roster()
    device = store.device
    return {
        "device": {
            "key": device.public_hex,
            "fingerprint": device.fingerprint,
            "name": default_device_name(),
        },
        "identity": _identity_json(signed.body, device.public_hex) if signed else None,
        "removed": signed is None and store.removed() is not None,
    }


async def identity_device(request: Request) -> JSONResponse:
    """This device's key, proven by signing the caller's nonce.

    Open to anyone: another of the user's devices asks before it sends the
    roster, and a device key is public anyway.
    """
    nonce = request.query_params.get("nonce", "")
    if not 16 <= len(nonce) <= 128:
        return JSONResponse({"error": "A nonce is required"}, status_code=400)
    device = get_identity_store().device
    return JSONResponse(
        {"device_key": device.public_hex, "sig": device.sign(hello_message(nonce))}
    )


async def identity_roster_swap(request: Request) -> JSONResponse:
    """Take another device's roster and answer with ours.

    Open to anyone: a roster counts only if it is validly signed for this
    user, and ours goes back only to whoever sent such a roster.
    """
    body = await request.body()
    if len(body) > MAX_ROSTER:
        return JSONResponse({"error": "Too large"}, status_code=413)
    store = get_identity_store()
    try:
        signed = SignedRoster.model_validate_json(body)
        result = await asyncio.to_thread(store.receive, signed)
    except (RosterError, ValueError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    ours = store.roster()
    return JSONResponse(
        {
            "status": result,
            "roster": ours.model_dump(mode="json") if ours else None,
        }
    )


async def identity_share_keys(request: Request) -> JSONResponse:
    """Hand the API keys another of the user's computers lacks, sealed to it.

    Open to anyone: only a full device in our roster, proven by its signature,
    gets an answer, and the answer is readable only with that request's key.
    """
    from suzent.core.secrets import get_secret_manager
    from suzent.identity.key_share import MAX_REQUEST, KeyShareError, answer

    body = await request.body()
    if len(body) > MAX_REQUEST:
        return JSONResponse({"error": "Too large"}, status_code=413)
    try:
        payload = json.loads(body)
        if not isinstance(payload, dict):
            raise ValueError("Expected an object")
        reply = await asyncio.to_thread(
            answer, get_identity_store(), get_secret_manager(), payload
        )
    except KeyShareError as exc:
        return JSONResponse({"error": str(exc)}, status_code=403)
    except ValueError:
        return JSONResponse({"error": "Malformed request"}, status_code=400)
    return JSONResponse(reply)


async def identity_peer_access(request: Request) -> JSONResponse:
    """Give another of the user's computers access, scoped by its preset.

    Open to anyone: only a computer the roster lists, proven by its signature,
    gets an answer, and the token in it is readable only with that request's
    key.
    """
    from suzent.identity.peer_access import PeerAccessError, answer

    node_manager = getattr(request.app.state, "node_manager", None)
    if node_manager is None:
        return JSONResponse({"error": "Not ready"}, status_code=503)
    body = await request.body()
    if len(body) > 16 * 1024:
        return JSONResponse({"error": "Too large"}, status_code=413)
    try:
        payload = json.loads(body)
        if not isinstance(payload, dict):
            raise ValueError("Expected an object")
        reply = await asyncio.to_thread(
            answer, get_identity_store(), node_manager.device_store, payload
        )
    except PeerAccessError as exc:
        return JSONResponse({"error": str(exc)}, status_code=403)
    except ValueError:
        return JSONResponse({"error": "Malformed request"}, status_code=400)
    return JSONResponse(reply)


async def identity_removed_dismiss(request: Request) -> JSONResponse:
    if denied := _local_only(request):
        return denied
    get_identity_store().dismiss_removed()
    return JSONResponse(_state())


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


async def identity_leave(request: Request) -> JSONResponse:
    def action() -> dict:
        get_identity_store().leave()
        return _state()

    return await _run(request, action)


def _link_state(run) -> dict | None:
    return run.state() if run else None


def _address_base(address: str) -> str:
    address = address.strip().rstrip("/")
    if "://" not in address:
        address = f"http://{address}"
    parts = urlsplit(address)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise PairingError("Not an address, like 192.168.1.20:25314")
    return f"{parts.scheme}://{parts.netloc}{parts.path}/pair"


def _relay_pairing(request: Request) -> tuple[str, str | None] | None:
    relay = getattr(request.app.state, "relay", None)
    return relay.pairing_endpoint() if relay is not None else None


async def identity_add_device(request: Request) -> JSONResponse:
    if denied := _local_only(request):
        return denied
    try:
        data = await request.json()
    except ValueError:
        data = {}
    data = data if isinstance(data, dict) else {}
    nearby = data.get("nearby")
    try:
        run = get_link_manager().start_add(
            _relay_pairing(request), str(nearby) if nearby else None
        )
        if nearby:
            # Picking a computer by its number is the approval.
            preset = data.get("preset", "full")
            if preset not in ("full", "chat", "read"):
                raise PairingError("Unknown preset")
            run.approve(str(data.get("name") or ""), preset)
    except (PairingError, RosterError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse(_add_state(request, run))


def _add_state(request: Request, run) -> dict:
    from suzent.routes.node_routes import _pairing_addresses, _server_port

    state = _link_state(run) or {"status": None}
    port = _server_port(request)
    bind_host = str(getattr(request.app.state, "server_host", ""))
    state["reachable"] = bool(getattr(CONFIG, "node_lan_bind", False)) and (
        bind_host in {"0.0.0.0", "::"}
    )
    state["addresses"] = [
        f"{a['host']}:{port}" for a in _pairing_addresses(port) if a.get("host")
    ]
    return state


async def identity_nearby(request: Request) -> JSONResponse:
    """Computers on this network waiting to join, for the user to pick."""
    if denied := _local_only(request):
        return denied
    try:
        shown = get_link_manager().seen_nearby(await browse_joiners())
    except PairingError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse(
        {
            "nearby": [
                {
                    "id": joiner.id,
                    "name": joiner.name,
                    "confirmation": run.state().get("confirmation"),
                    "fingerprint": run.state().get("device_fingerprint"),
                }
                for joiner, run in shown
            ]
        }
    )


async def identity_add_device_state(request: Request) -> JSONResponse:
    if denied := _local_only(request):
        return denied
    return JSONResponse(_add_state(request, get_link_manager().adding))


async def identity_add_device_decide(request: Request) -> JSONResponse:
    if denied := _local_only(request):
        return denied
    data = await request.json()
    run = get_link_manager().adding
    if run is None:
        return JSONResponse({"error": "Nothing to approve"}, status_code=400)
    try:
        if data.get("approve"):
            preset = data.get("preset", "full")
            if preset not in ("full", "chat", "read"):
                raise PairingError("Unknown preset")
            run.approve(str(data.get("name") or ""), preset)
        else:
            run.reject()
            run.cancel()
            get_link_manager().stop_nearby()
    except PairingError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse(_add_state(request, run))


async def identity_join(request: Request) -> JSONResponse:
    if denied := _local_only(request):
        return denied
    data = await request.json()
    address = str(data.get("address") or "").strip()
    self_port = request.url.port or 0

    own_relay = _relay_pairing(request)
    names: dict[str, str] = {}

    async def bases() -> list[str]:
        if address:
            return [_address_base(address)]
        from suzent.nodes.discovery import discover_all

        found = await discover_all(self_port, probe=False)
        nearby = []
        for peer in [*found["lan"], *found["tailscale"]]:
            if peer.get("host") and peer.get("port"):
                base = f"http://{peer['host']}:{peer['port']}/pair"
                names[base] = str(peer.get("name") or peer["host"])
                nearby.append(base)
        return [*nearby, own_relay[0]] if own_relay else nearby

    try:
        if address:
            _address_base(address)
        run = get_link_manager().start_join(
            str(data.get("words", "")),
            bases,
            str(data.get("device_name") or "") or None,
        )
        run.base_names = names
    except (PairingError, RosterError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse(_link_state(run))


async def identity_join_state(request: Request) -> JSONResponse:
    if denied := _local_only(request):
        return denied
    run = get_link_manager().joining
    state = _link_state(run) or {"status": None}
    if run and run.status == "done":
        state.update(_state())
    return JSONResponse(state)


async def identity_join_confirm(request: Request) -> JSONResponse:
    if denied := _local_only(request):
        return denied
    data = await request.json()
    run = get_link_manager().joining
    if run is None:
        return JSONResponse({"error": "Nothing to confirm"}, status_code=400)
    try:
        run.confirm(bool(data.get("accepted")))
    except PairingError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse(_link_state(run))


async def identity_join_cancel(request: Request) -> JSONResponse:
    if denied := _local_only(request):
        return denied
    run = get_link_manager().joining
    if run:
        run.cancel()
    return JSONResponse(_link_state(run) or {"status": None})
