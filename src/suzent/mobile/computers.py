"""A phone in the roster connects directly to the user's other computers.

The phone asks the computer it paired with for an invitation to another
computer. That computer asks the other one for a pairing invitation with the
phone's roster preset, using the access the roster gave it, and hands it back
in the same form as the QR code. The phone then pairs with the other computer
itself, over its own network addresses and relay, as if it had scanned it.
"""

from __future__ import annotations

import json
import time

import httpx
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse

from suzent.api.access import authorize
from suzent.identity.roster import Preset
from suzent.identity.store import IdentityStore
from suzent.logger import get_logger
from suzent.mobile.identity import PRESET_PERMISSIONS
from suzent.mobile.pairing import ClientGrant
from suzent.routes.mobile_routes import identity_store, reply

logger = get_logger(__name__)

MAX_ORIGINS = 6


def roster_preset(
    grant: ClientGrant | None, identity: IdentityStore | None
) -> Preset | None:
    """The phone's preset, when it may reach the user's other computers from here.

    The phone has to be in the roster, and this computer needs Full control to
    ask the others for an invitation.
    """
    if grant is None or grant.device_key is None or identity is None:
        return None
    signed = identity.roster()
    if signed is None or grant.device_key in signed.body.revoked:
        return None
    phone = signed.body.device(grant.device_key)
    here = signed.body.device(identity.device.public_hex)
    if phone is None or here is None or here.preset != "full":
        return None
    return phone.preset


def pairing_payload(invitation: dict) -> str:
    """The invitation as the QR code carries it (see ``mobilePairingPayload``)."""
    origins = invitation.get("origins") or []
    tls = invitation.get("tls")
    if not tls or not origins:
        raise ValueError("The computer has no secure local address")
    candidates = list(dict.fromkeys(o.rstrip("/") for o in origins))[:MAX_ORIGINS]
    payload = {
        "type": "suzent.mobile",
        "pairing_protocol": 3,
        "origin": candidates[0],
        **({"origins": candidates[1:]} if len(candidates) > 1 else {}),
        "pairing_id": invitation["pairing_id"],
        "invitation": invitation["invitation"],
        "approval": "phone",
        **({"relay": invitation["relay"]} if invitation.get("relay") else {}),
        "tls_fingerprint": tls["fingerprint"],
        "expires_at": int(invitation["expires_at"]),
    }
    return json.dumps(payload, separators=(",", ":"))


async def list_computers(request: Request) -> JSONResponse:
    """GET /api/v1/computers — the user's other computers this phone can connect to."""
    from suzent.routes.node_routes import list_peers

    if roster_preset(authorize(request).grant, identity_store()) is None:
        return reply({"computers": [], "can_connect": False})
    peers = json.loads((await list_peers(request)).body).get("peers", [])
    return reply(
        {
            "can_connect": True,
            "computers": [
                {
                    "id": peer["peer_id"],
                    "name": peer["name"],
                    "device_key": peer["device_key"],
                    "online": bool(peer.get("online")),
                }
                for peer in peers
                if peer.get("device_key")
            ],
        }
    )


async def invite_phone(request: Request) -> JSONResponse:
    """POST /api/v1/computers/{peer_id}/invitation — pair this phone with another computer."""
    from suzent.identity.peer_access import holder_key
    from suzent.relay.peer_client import peer_base, peer_client
    from suzent.routes.node_routes import _get_peer_store

    preset = roster_preset(authorize(request).grant, identity_store())
    if preset is None:
        raise HTTPException(403, "This phone can only use the computer it paired with")
    store = _get_peer_store(request)
    peer = store.get(request.path_params.get("peer_id", "")) if store else None
    if not peer or holder_key(peer.get("node_identity", "")) is None:
        raise HTTPException(404, "Not one of your computers")
    body = {"permissions": PRESET_PERMISSIONS[preset].model_dump(), "local_tls": True}
    try:
        async with peer_client(peer, timeout=20) as client:
            answer = await client.post(
                f"{peer_base(peer)}/mobile/pairing/invite",
                json=body,
                headers={"Authorization": f"Bearer {peer['token']}"},
            )
    except httpx.HTTPError as exc:
        logger.warning("Could not reach {}: {}", peer.get("name"), exc)
        return reply({"error": f"Couldn't reach {peer.get('name')}"}, 502)
    if answer.status_code != 201:
        logger.warning(
            "{} would not invite the phone: {}", peer.get("name"), answer.status_code
        )
        return reply({"error": f"{peer.get('name')} could not invite this phone"}, 502)
    try:
        invitation = answer.json()
        payload = pairing_payload(invitation)
    except (ValueError, KeyError, TypeError):
        return reply({"error": f"{peer.get('name')} has no secure local address"}, 502)
    logger.info("Invited a phone to {}", peer.get("name"))
    return reply(
        {
            "payload": payload,
            "name": peer.get("name"),
            "expires_at": invitation.get("expires_at", time.time()),
        }
    )
