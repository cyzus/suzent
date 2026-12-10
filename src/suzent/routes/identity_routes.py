"""The user identity: who this device belongs to, and the user's devices.

Reading is open to any authorized client. Every change is limited to the
local desktop app, because the roster decides which devices speak for the
user. The recovery phrase leaves only once, in the answer that creates it.
"""

from __future__ import annotations

import asyncio
import json
import time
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
from suzent.identity.rejoin import MAX_REJOIN, get_rejoin
from suzent.identity.roster import RosterBody, RosterError, SignedRoster
from suzent.identity.store import UpgradeBlocked, get_identity_store
from suzent.identity.sync import (
    ENVELOPE_VERSION,
    MAX_ROSTER,
    hello_message,
    roster_envelope,
    take_envelope,
)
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


# After this, only the post-quantum fingerprint is shown (spec §11.11).
LEGACY_FINGERPRINT_UNTIL = 1830297600  # 2028-01-01T00:00:00Z


def _identity_json(
    body: RosterBody, this_device: str, pq_keys: dict[str, str] | None = None
) -> dict:
    by_phrase = [d for d in body.devices if _added_by(body, d.chain) is None]
    first = min(by_phrase, key=lambda d: d.added_at).device_key if by_phrase else None
    hybrid = body.hybrid_id
    legacy = keys.fingerprint(body.user_key)
    classical = [d for d in body.devices if d.pq_key is None]
    known = pq_keys or {}
    return {
        "user_key": body.user_key,
        # The post-quantum fingerprint, once the identity has one.
        "fingerprint": hybrid[:16] if hybrid else legacy,
        "post_quantum": body.is_v2,
        # Shown smaller while devices may still compare the old one.
        "legacy_fingerprint": legacy
        if hybrid and classical and time.time() < LEGACY_FINGERPRINT_UNTIL
        else None,
        # Who stops an upgrade, and who would stay classical-only after it.
        "upgrade": None
        if body.is_v2
        else {
            "blocked": [
                d.name for d in body.devices if d.can_link and d.device_key not in known
            ],
            "classical": [
                d.name
                for d in body.devices
                if not d.can_link and d.device_key not in known
            ],
        },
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
                "classical_only": body.is_v2 and d.pq_key is None,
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
        "identity": _identity_json(signed.body, device.public_hex, store.pq_keys())
        if signed
        else None,
        "removed": signed is None and store.removed() is not None,
        # A restored computer waiting for its other devices, or their offer.
        "rejoin": get_rejoin().status() if signed else None,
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
        {
            "device_key": device.public_hex,
            "sig": device.sign(hello_message(nonce)),
            "roster_swap": ENVELOPE_VERSION,
        }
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
    ours = store.compat_roster()
    return JSONResponse(
        {
            "status": result,
            "roster": ours.model_dump(mode="json") if ours else None,
        }
    )


async def identity_roster_swap_v2(request: Request) -> JSONResponse:
    """Swap rosters as envelopes with a device that knows version 2 rosters.

    Open to anyone, like ``identity_roster_swap``; the announced ML-DSA keys
    each carry both of their device's signatures.
    """
    body = await request.body()
    if len(body) > MAX_ROSTER:
        return JSONResponse({"error": "Too large"}, status_code=413)
    store = get_identity_store()
    try:
        result = await asyncio.to_thread(take_envelope, store, json.loads(body))
    except (RosterError, ValueError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"status": result, **(roster_envelope(store) or {})})


async def identity_share_keys(request: Request) -> JSONResponse:
    """Hand the API keys another of the user's computers lacks, sealed to it.

    Open to anyone: only a full device in our roster, proven by its signature,
    gets an answer, and the answer is readable only with that request's key.
    """
    from suzent.core.secrets import get_secret_manager
    from suzent.identity.key_ledger import get_key_ledger
    from suzent.identity.key_share import MAX_REQUEST, KeyShareError, answer

    body = await request.body()
    if len(body) > MAX_REQUEST:
        return JSONResponse({"error": "Too large"}, status_code=413)
    try:
        payload = json.loads(body)
        if not isinstance(payload, dict):
            raise ValueError("Expected an object")
        reply = await asyncio.to_thread(
            answer,
            get_identity_store(),
            get_key_ledger(),
            get_secret_manager(),
            payload,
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


async def identity_local_attest(request: Request) -> JSONResponse:
    """Answer enoxian on this computer asking to join the identity.

    Only from this computer, and never from a web page: a browser always
    sends an Origin, a daemon does not. Signing still waits for the user to
    allow the key in Settings → Devices.
    """
    from suzent.auth_boundary import is_loopback
    from suzent.identity.local_attest import LocalAttestError, get_local_attest

    if (
        not request.client
        or not is_loopback(request.client.host)
        or request.headers.get("origin")
    ):
        return JSONResponse({"error": "Only from this computer"}, status_code=403)
    try:
        data = await request.json()
        if not isinstance(data, dict):
            raise ValueError("Expected an object")
        answer = await asyncio.to_thread(
            get_local_attest().request,
            str(data.get("device_pubkey_hex", "")),
            str(data.get("label", "")),
            str(data.get("proof", "")),
            data.get("roster") if isinstance(data.get("roster"), dict) else None,
            data.get("roster_v2") if isinstance(data.get("roster_v2"), dict) else None,
            data.get("pq") if isinstance(data.get("pq"), dict) else None,
        )
    except (LocalAttestError, ValueError) as exc:
        return JSONResponse({"status": "error", "error": str(exc)}, status_code=400)
    except Exception:
        logger.error("Answering enoxian failed: {}", traceback.format_exc())
        return JSONResponse({"status": "error", "error": "Failed"}, status_code=500)
    return JSONResponse(answer)


async def identity_enoxian(request: Request) -> JSONResponse:
    """The identity enoxian on this computer has, for Suzent to join."""
    from suzent.identity.enoxian_local import EnoxianLocal

    if denied := _local_only(request):
        return denied
    if get_identity_store().roster() is not None:
        return JSONResponse({"identity": None})
    return JSONResponse({"identity": await EnoxianLocal().identity()})


async def identity_enoxian_join(request: Request) -> JSONResponse:
    """Join enoxian's identity; the user approved it in the app."""
    from suzent.identity.enoxian_local import EnoxianLocal, EnoxianLocalError

    if denied := _local_only(request):
        return denied
    try:
        data = await request.json()
    except ValueError:
        data = {}
    name = str((data or {}).get("device_name") or "").strip() or default_device_name()
    try:
        await EnoxianLocal().join(get_identity_store(), name)
    except (EnoxianLocalError, RosterError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception:
        logger.error("Joining enoxian's identity failed: {}", traceback.format_exc())
        return JSONResponse({"error": "Joining failed"}, status_code=500)
    return JSONResponse(_state())


async def identity_local_attest_requests(request: Request) -> JSONResponse:
    """What programs on this computer asked to join, and the answers."""
    from suzent.identity.local_attest import get_local_attest

    if denied := _local_only(request):
        return denied
    return JSONResponse(await asyncio.to_thread(get_local_attest().requests))


async def identity_local_attest_decide(request: Request) -> JSONResponse:
    from suzent.identity.local_attest import get_local_attest

    data = await request.json()

    def action() -> dict:
        return get_local_attest().decide(
            str(data.get("device_key", "")), data.get("allow") is True
        )

    return await _run(request, action)


async def identity_create(request: Request) -> JSONResponse:
    data = await request.json()

    def action() -> dict:
        phrase = str(data.get("phrase") or "").strip() or None
        user = get_identity_store().create(
            str(data.get("name", "")).strip(),
            str(data.get("device_name") or "").strip() or None,
            phrase,
            # A restored identity may already have a device list elsewhere,
            # which a version 2 roster here would replace; it upgrades later.
            post_quantum=phrase is None,
        )
        if phrase:
            # Other devices may still hold this identity; ask them to take us back.
            get_rejoin().state.start()
        # A restored identity's words are already written down somewhere.
        return {"phrase": None if phrase else user.phrase, **_state()}

    return await _run(request, action)


async def identity_upgrade(request: Request) -> JSONResponse:
    """Move the identity to post-quantum signatures with its recovery phrase."""
    data = await request.json()
    if denied := _local_only(request):
        return denied
    store = get_identity_store()
    try:
        await asyncio.to_thread(store.upgrade, str(data.get("phrase") or "").strip())
    except UpgradeBlocked as exc:
        return JSONResponse(
            {"error": str(exc), "code": "blocked", "devices": exc.names},
            status_code=409,
        )
    except (RosterError, ValueError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception:
        logger.error("Upgrading the identity failed: {}", traceback.format_exc())
        return JSONResponse({"error": "Upgrade failed"}, status_code=500)
    return JSONResponse(await asyncio.to_thread(_state))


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


def _shared_key_count() -> int:
    from suzent.core.secrets import get_secret_manager
    from suzent.identity.key_ledger import get_key_ledger

    me = get_identity_store().device.public_hex
    rows = get_key_ledger().status(get_secret_manager(), me)
    return sum(1 for row in rows if row["stored"] and not row["local_only"])


async def identity_revoke_device(request: Request) -> JSONResponse:
    device_key = request.path_params["device_key"]

    def action() -> dict:
        store = get_identity_store()
        signed = store.roster()
        member = signed.body.device(device_key) if signed else None
        store.revoke(device_key)
        state = _state()
        # A full device may already hold the keys this one shares.
        state["api_keys_at_risk"] = (
            _shared_key_count() if member and member.preset == "full" else 0
        )
        return state

    return await _run(request, action)


async def identity_leave(request: Request) -> JSONResponse:
    try:
        data = await request.json()
    except ValueError:
        data = {}
    forget = isinstance(data, dict) and bool(data.get("forget_keys"))

    def action() -> dict:
        from suzent.core.secrets import get_secret_manager
        from suzent.identity.key_ledger import get_key_ledger

        store = get_identity_store()
        store.leave()
        get_rejoin().state.stop()
        state = _state()
        if forget:
            state["forgot_keys"] = len(
                get_key_ledger().forget_received(
                    get_secret_manager(), store.device.public_hex
                )
            )
        return state

    return await _run(request, action)


async def identity_keys_status(request: Request) -> JSONResponse:
    """The API keys this computer shares with the user's others, and how."""
    if denied := _local_only(request):
        return denied

    def read() -> dict:
        from suzent.core.secrets import get_secret_manager
        from suzent.identity.key_ledger import get_key_ledger

        store = get_identity_store()
        signed = store.roster()
        me = store.device.public_hex
        rows = get_key_ledger().status(get_secret_manager(), me)
        for row in rows:
            by = row.pop("by")
            member = signed.body.device(by) if signed and by else None
            row["from_device"] = (
                member.name if row["received"] and member and by != me else None
            )
        return {"keys": rows, "received": sum(1 for r in rows if r["from_device"])}

    return JSONResponse(await asyncio.to_thread(read))


async def identity_keys_local(request: Request) -> JSONResponse:
    """Keep one API key on this computer only, or share it again."""
    data = await request.json()
    name = str(data.get("name", ""))

    def action() -> dict:
        from suzent.core.secrets import get_secret_manager
        from suzent.identity.key_ledger import get_key_ledger, shareable_key_names

        if name not in shareable_key_names():
            raise ValueError("Not a provider key")
        get_key_ledger().set_local_only(
            get_secret_manager(), name, bool(data.get("local_only"))
        )
        return {"ok": True}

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
            _relay_pairing(request),
            str(nearby) if nearby else None,
            public=data.get("public_mailbox") is True,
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
    # The public pairing server only when the user turned it on for this join.
    use_public = data.get("public_mailbox") is True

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
        from suzent.identity.link import public_mailboxes

        return [
            *nearby,
            *([own_relay[0]] if own_relay else []),
            *(public_mailboxes() if use_public else []),
        ]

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


def _security_key_error(exc: Exception) -> JSONResponse:
    from suzent.identity.security_key import SecurityKeyError

    if isinstance(exc, SecurityKeyError):
        return JSONResponse(
            {"error": str(exc), "code": exc.code, "attempts": exc.attempts},
            status_code=400,
        )
    if isinstance(exc, (RosterError, ValueError)):
        return JSONResponse({"error": str(exc)}, status_code=400)
    logger.error("Security key operation failed: {}", traceback.format_exc())
    return JSONResponse(
        {"error": "The security key could not be used", "code": "card_error"},
        status_code=500,
    )


async def _security_key_run(request: Request, action) -> JSONResponse:
    if denied := _local_only(request):
        return denied
    try:
        return JSONResponse(await asyncio.to_thread(action))
    except Exception as exc:
        return _security_key_error(exc)


def _serial(data: dict) -> int | None:
    serial = data.get("serial")
    return int(serial) if serial is not None else None


async def identity_security_keys(request: Request) -> JSONResponse:
    """The plugged-in YubiKeys and whether each holds this identity."""

    def action() -> dict:
        from suzent.identity import security_key

        if not security_key.available():
            return {"available": False, "keys": []}
        signed = get_identity_store().roster()
        user_key = signed.body.user_key if signed else None
        found = []
        for card in security_key.list_cards():
            status = card.status()
            found.append(
                {
                    "serial": status.serial,
                    "version": status.version,
                    "supported": status.supported,
                    "holds": status.holds(user_key),
                    "fingerprint": keys.fingerprint(status.user_key)
                    if status.user_key
                    else None,
                    "name": status.name,
                }
            )
        return {"available": True, "keys": found}

    return await _security_key_run(request, action)


async def identity_security_key_write(request: Request) -> JSONResponse:
    data = await request.json()

    def action() -> dict:
        from suzent.identity import security_key
        from suzent.identity.user import UserKey

        card = security_key.pick(security_key.list_cards(), _serial(data))
        signed = get_identity_store().roster()
        security_key.write_user_key(
            card,
            UserKey.from_phrase(str(data.get("phrase") or "")),
            str(data.get("admin_pin") or ""),
            signed.body.user_key if signed else None,
            overwrite=bool(data.get("overwrite")),
            name=signed.body.profile.name if signed else None,
        )
        return {"serial": card.serial, "holds": "this"}

    return await _security_key_run(request, action)


async def identity_security_key_restore(request: Request) -> JSONResponse:
    data = await request.json()

    def action() -> dict:
        from suzent.identity import security_key

        store = get_identity_store()
        if store.roster() is not None:
            raise RosterError("This device already belongs to an identity")
        card = security_key.pick(security_key.list_cards(), _serial(data))
        status = card.status()
        user_key, link = security_key.attest(
            card, store.device.public_hex, str(data.get("pin") or "")
        )
        store.restore_from_link(
            user_key,
            link,
            str(data.get("name", "")).strip() or status.name or "",
            str(data.get("device_name") or "").strip() or None,
        )
        get_rejoin().state.start()
        return _state()

    return await _security_key_run(request, action)


async def identity_rejoin_request(request: Request) -> JSONResponse:
    """This restored computer's request to rejoin, for devices on the LAN.

    Open to anyone, like ``identity_device``: it holds the public roster and
    one-time keys, and only the user's other devices can act on it.
    """
    store = get_identity_store()
    found = await asyncio.to_thread(get_rejoin().state.request, store)
    if found is None:
        return JSONResponse({"error": "Not asking to rejoin"}, status_code=404)
    return JSONResponse(found)


async def identity_rejoin_answer(request: Request) -> JSONResponse:
    """Another device's answer, sealed to this computer's one-time keys.

    Open to anyone: an answer counts only if it opens with those keys and
    holds a roster for this user that lists this computer, and even then it
    waits for the user here.
    """
    body = await request.body()
    if len(body) > MAX_REJOIN:
        return JSONResponse({"error": "Too large"}, status_code=413)
    try:
        answer = json.loads(body)
    except ValueError:
        return JSONResponse({"error": "Malformed answer"}, status_code=400)
    taken = await asyncio.to_thread(get_rejoin().take_answer, answer)
    if not taken:
        return JSONResponse({"error": "The answer was not taken"}, status_code=400)
    return JSONResponse({"status": "kept"})


async def identity_rejoin_requests(request: Request) -> JSONResponse:
    """Restored computers asking to come back to this identity."""
    if denied := _local_only(request):
        return denied
    return JSONResponse({"requests": get_rejoin().inbox.requests()})


async def identity_rejoin_decide(request: Request) -> JSONResponse:
    data = await request.json()

    def action() -> dict:
        rejoin = get_rejoin()
        device_key = str(data.get("device_key", ""))
        if data.get("accept") is True:
            rejoin.inbox.accept(rejoin.store, device_key)
        else:
            rejoin.inbox.dismiss(device_key)
        return {"requests": rejoin.inbox.requests(), **_state()}

    return await _run(request, action)


async def identity_rejoin_offer(request: Request) -> JSONResponse:
    """Take, or turn down, the list another device offered this computer."""
    data = await request.json()

    def action() -> dict:
        rejoin = get_rejoin()
        if data.get("accept") is True:
            rejoin.accept_offer()
        else:
            rejoin.state.decline()
        return _state()

    return await _run(request, action)
