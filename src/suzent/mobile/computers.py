"""A phone uses the user's other computers through the computer it paired with.

The phone keeps talking to its paired computer only; that computer passes each
request on with the access the roster gave it (see
``suzent.routes.node_routes.forward_to_computer``) and tells the other computer
which phone asked, so the answer is the one that phone would get.
"""

from __future__ import annotations

import base64
import json

from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from suzent.api.access import FOR_PHONE_HEADER, authorize
from suzent.api.resources import revocable_stream
from suzent.auth_boundary import extract_token
from suzent.identity.store import IdentityStore
from suzent.mobile.identity import preset_for
from suzent.mobile.pairing import ClientGrant
from suzent.routes.mobile_routes import get_mobile_store, identity_store, reply


def may_switch(grant: ClientGrant | None, identity: IdentityStore | None) -> bool:
    """Only a full-control phone in the roster, through a full-control computer."""
    if grant is None or grant.device_key is None or identity is None:
        return False
    if preset_for(grant.permissions) != "full":
        return False
    signed = identity.roster()
    if signed is None or signed.body.device(grant.device_key) is None:
        return False
    here = signed.body.device(identity.device.public_hex)
    return here is not None and here.preset == "full"


def _switching_phone(request: Request) -> ClientGrant:
    grant = authorize(request).grant
    if not may_switch(grant, identity_store()):
        raise HTTPException(403, "This phone can only use the computer it paired with")
    return grant


async def list_computers(request: Request) -> JSONResponse:
    """GET /api/v1/computers — the other computers this phone can switch to."""
    from suzent.routes.node_routes import list_peers

    grant = authorize(request).grant
    if not may_switch(grant, identity_store()):
        return reply({"computers": [], "can_switch": False})
    peers = json.loads((await list_peers(request)).body).get("peers", [])
    return reply(
        {
            "can_switch": True,
            "computers": [
                {
                    "id": peer["peer_id"],
                    "name": peer["name"],
                    "device_key": peer["device_key"],
                    "online": bool(peer.get("online")),
                    "route": peer.get("route"),
                }
                for peer in peers
                if peer.get("device_key")
            ],
        }
    )


async def use_computer(request: Request) -> Response:
    """/api/v1/computers/{peer_id}/{path} — the same API, on another computer."""
    from suzent.routes.node_routes import forward_to_computer, own_computer

    grant = _switching_phone(request)
    path = request.path_params.get("path", "")
    if path.split("/", 1)[0] == "computers":
        raise HTTPException(404, "Not found")
    peer = own_computer(request, request.path_params.get("peer_id", ""))
    if peer is None:
        raise HTTPException(404, "Not one of your computers")
    phone = grant.model_copy(
        update={
            "display_name": grant.custom_name or grant.display_name,
            "permissions": grant.permissions.model_copy(update={"chat_ids": []}),
            "custom_name": None,
            "installation": None,
            "provisional_until": None,
        }
    )
    store, token = get_mobile_store(request), extract_token(request.scope["headers"])
    return await forward_to_computer(
        request,
        peer,
        "/api/v1/" + path,
        {
            FOR_PHONE_HEADER: base64.urlsafe_b64encode(
                phone.model_dump_json().encode()
            ).decode()
        },
        # Unpairing the phone here ends what it has open over there too.
        wrap=lambda body: revocable_stream(body, store, token, ""),
    )
