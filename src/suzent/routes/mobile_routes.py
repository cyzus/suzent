"""Mobile pairing endpoints. Operator routes require host authorization."""

import asyncio
import socket
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError
from starlette.exceptions import HTTPException
from starlette.requests import HTTPConnection, Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from suzent.config import USER_CONFIG_DIR
from suzent.core import phone_devices
from suzent.identity.roster import RosterError
from suzent.identity.store import IdentityStore, get_identity_store
from suzent.logger import get_logger
from suzent.mobile.identity import (
    JoinRequests,
    check_key_proof,
    follow_roster,
    identity_payload,
    is_revoked,
    link_phone,
    preset_for,
)
from suzent.mobile.pairing import (
    ClientGrant,
    ClientPermissions,
    PairingError,
    PairingStore,
)
from suzent.relay.service import RelayService

logger = get_logger(__name__)


class InviteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    permissions: ClientPermissions | None = None
    local_tls: StrictBool = False


class PreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pairing_id: str = Field(pattern=r"^[a-f0-9]{32}$")


class ClaimRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pairing_id: str = Field(min_length=32, max_length=32)
    invitation: str = Field(min_length=40, max_length=64)
    display_name: str = Field(min_length=1, max_length=100)
    platform: Literal["ios", "android"]
    confirm_permissions: StrictBool = False
    rotate: StrictBool = False
    repair_proof: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    installation_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    # The phone's identity key and its signature over this pairing.
    device_key: str | None = Field(default=None, pattern=r"^[a-f0-9]{72}$")
    key_proof: str | None = Field(default=None, pattern=r"^[a-f0-9]{128}$")


class PickupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pairing_id: str = Field(min_length=32, max_length=32)
    pickup_secret: str = Field(min_length=40, max_length=64)


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    permissions: ClientPermissions | None = None


class PermissionsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    permissions: ClientPermissions


class RenameRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, max_length=100)


class RelayRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str | None = Field(default=None, max_length=2048)
    # None keeps the stored key; "" removes it.
    key: str | None = Field(default=None, max_length=4096)
    enabled: StrictBool


class ClientJoinRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device_key: str = Field(pattern=r"^[a-f0-9]{72}$")
    key_proof: str = Field(pattern=r"^[a-f0-9]{128}$")


class PqAnnouncement(BaseModel):
    """A phone's ML-DSA-65 key, signed by its device key and by itself."""

    model_config = ConfigDict(extra="forbid")
    pq_key: str = Field(min_length=2603, max_length=2603)
    sig: str = Field(pattern=r"^[a-f0-9]{128}$")
    pq_sig: str = Field(min_length=4412, max_length=4412)


class ClientPqKeyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pq: PqAnnouncement


class JoinDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approve: StrictBool


class PushRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    send_token: str
    events: list[phone_devices.OptionalCategory] = Field(
        default_factory=list, max_length=2
    )


class ManagementRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: StrictBool


def get_mobile_store(request: HTTPConnection) -> PairingStore:
    return mobile_store_for(request.app)


def mobile_store_for(app) -> PairingStore:
    state = app.state
    if not hasattr(state, "mobile_store"):
        try:
            state.mobile_store = PairingStore(USER_CONFIG_DIR / "mobile_clients.json")
        except (OSError, ValueError, TypeError):
            raise HTTPException(503, "Mobile authorization store unavailable") from None
    return state.mobile_store


def get_join_requests(request: HTTPConnection) -> JoinRequests:
    state = request.app.state
    if not hasattr(state, "phone_join_requests"):
        state.phone_join_requests = JoinRequests()
    return state.phone_join_requests


def identity_store() -> IdentityStore | None:
    try:
        return get_identity_store()
    except Exception as exc:
        logger.warning("The identity is unavailable: {}", exc)
        return None


def reply(data: dict, status: int = 200) -> JSONResponse:
    return JSONResponse(data, status_code=status, headers={"Cache-Control": "no-store"})


async def capabilities(request: Request) -> JSONResponse:
    return reply(
        {
            "client_protocol": 1,
            "stream_protocols": [1],
            "pairing_protocol": 1,
            "pairing_repair": 1,
            "installation_id": 1,
            "local_tls": 1,
            "identity": 1,
            "pq_key": 1,
            "push_alerts": 2,
        }
    )


async def invite(request: Request) -> JSONResponse:
    try:
        body = InviteRequest.model_validate(await request.json())
        transport = {}
        if body.local_tls:
            service = getattr(request.app.state, "mobile_tls", None)
            if service is None:
                return reply({"error": "Local TLS unavailable"}, 503)
            try:
                transport = await service.start()
            except (OSError, ValueError):
                return reply(
                    {"error": "Local TLS identity or listener unavailable"}, 503
                )
            if not transport["origins"]:
                return reply({"error": "No local network address available"}, 503)
        relay = getattr(request.app.state, "relay", None)
        if relay is not None and (descriptor := relay.phone_descriptor()):
            transport["relay"] = descriptor
        return reply(
            {
                **get_mobile_store(request).invite(
                    body.permissions, socket.gethostname()[:100]
                ),
                **transport,
            },
            201,
        )
    except OSError:
        return reply({"error": "Local TLS listener unavailable"}, 503)
    except PairingError:
        return reply({"error": "Too many pending invitations"}, 429)
    except (ValidationError, ValueError):
        return reply({"error": "Invalid invitation permissions"}, 400)


async def preview(request: Request) -> JSONResponse:
    try:
        body = PreviewRequest.model_validate(await request.json())
        return reply(get_mobile_store(request).preview(body.pairing_id))
    except (ValidationError, ValueError):
        return reply({"error": "Invitation unavailable or invalid"}, 400)


async def cancel(request: Request) -> JSONResponse:
    return reply(
        {"ok": get_mobile_store(request).cancel(request.path_params["pairing_id"])}
    )


async def claim(request: Request) -> JSONResponse:
    try:
        body = ClaimRequest.model_validate(await request.json())
        fields = body.model_dump(exclude={"key_proof"})
        if body.device_key is not None:
            fields["device_key"] = check_key_proof(
                "claim", body.pairing_id, body.device_key, body.key_proof or ""
            )
        return reply(get_mobile_store(request).claim(**fields))
    except (ValidationError, ValueError):
        return reply({"error": "Invitation unavailable or invalid"}, 400)


async def collect(request: Request) -> JSONResponse:
    try:
        body = PickupRequest.model_validate(await request.json())
        store = get_mobile_store(request)
        result = store.collect(**body.model_dump())
        device_key = result.pop("device_key", None)
        if device_key and (identity := identity_store()):
            # The grant just approved, which may still be provisional while it
            # replaces an older one with other permissions.
            grant = ClientGrant.model_validate(result["device"])
            if signed := link_phone(identity, store, grant, device_key):
                result["identity"] = identity_payload(identity, device_key)
                result["device"]["device_key"] = signed.body.device(
                    device_key
                ).device_key
        return reply(result)
    except (ValidationError, ValueError):
        return reply({"error": "Pairing unavailable or invalid"}, 400)


async def pending(request: Request) -> JSONResponse:
    return reply({"pending": get_mobile_store(request).pending()})


async def decide(request: Request) -> JSONResponse:
    try:
        body = DecisionRequest.model_validate(await request.json())
        get_mobile_store(request).decide(
            request.path_params["pairing_id"], body.permissions
        )
        return reply({"ok": True})
    except (ValidationError, ValueError):
        return reply({"error": "Pairing unavailable or invalid"}, 400)


async def devices(request: Request) -> JSONResponse:
    return reply({"devices": get_mobile_store(request).devices()})


def _in_roster(request: Request) -> tuple[IdentityStore, str] | None:
    """The identity and roster key of a phone that belongs to the identity."""
    grant = get_mobile_store(request).grant(request.path_params["device_id"])
    if grant is None or grant.device_key is None:
        return None
    identity = identity_store()
    signed = identity.roster() if identity else None
    if signed is None or signed.body.device(grant.device_key) is None:
        return None
    return identity, grant.device_key


async def revoke(request: Request) -> JSONResponse:
    removed = False
    if member := _in_roster(request):
        identity, device_key = member
        try:
            # Removing it from the roster ends its access on every computer,
            # and here through the roster listener.
            identity.revoke(device_key)
            removed = True
        except RosterError as exc:
            logger.warning("Could not remove the phone from the identity: {}", exc)
    device_id = request.path_params["device_id"]
    removed = get_mobile_store(request).revoke(device_id) or removed
    phone_devices.unsubscribe(device_id)
    return reply({"ok": removed}, 200 if removed else 404)


def _set_phone_permissions(
    request: Request, permissions: ClientPermissions
) -> JSONResponse:
    if member := _in_roster(request):
        preset = preset_for(permissions)
        if preset is None:
            return reply(
                {"error": "A phone in your identity uses one of the presets"}, 409
            )
        identity, device_key = member
        try:
            identity.set_preset(device_key, preset)
        except RosterError:
            return reply({"error": "This computer may not change devices"}, 403)
        # The roster listener has applied the preset to the phone's grant.
        follow_roster(identity, get_mobile_store(request))
        return reply({"ok": True})
    updated = get_mobile_store(request).set_permissions(
        request.path_params["device_id"], permissions
    )
    return reply({"ok": updated}, 200 if updated else 404)


async def update_permissions(request: Request) -> JSONResponse:
    try:
        body = PermissionsRequest.model_validate(await request.json(), strict=True)
    except (ValidationError, ValueError):
        return reply({"error": "Invalid device permissions"}, 400)
    return _set_phone_permissions(request, body.permissions)


async def rename(request: Request) -> JSONResponse:
    try:
        body = RenameRequest.model_validate(await request.json())
        renamed = get_mobile_store(request).rename(
            request.path_params["device_id"], body.name
        )
    except (ValidationError, ValueError):
        return reply({"error": "Invalid device name"}, 400)
    return reply({"ok": renamed}, 200 if renamed else 404)


async def management(request: Request) -> JSONResponse:
    try:
        body = ManagementRequest.model_validate(await request.json())
    except (ValidationError, ValueError):
        return reply({"error": "Invalid management permission"}, 400)
    grant = get_mobile_store(request).grant(request.path_params["device_id"])
    if grant is None:
        return reply({"ok": False}, 404)
    return _set_phone_permissions(
        request, grant.permissions.model_copy(update={"manage_chats": body.enabled})
    )


def get_relay(request: Request) -> RelayService:
    relay = getattr(request.app.state, "relay", None)
    if relay is None:
        raise HTTPException(503, "Relay unavailable")
    return relay


async def relay_status(request: Request) -> JSONResponse:
    return reply(get_relay(request).status())


async def relay_configure(request: Request) -> JSONResponse:
    relay = get_relay(request)
    try:
        body = RelayRequest.model_validate(await request.json())
        await relay.configure(
            url=(body.url or "").strip() or None,
            key=body.key.strip() if body.key is not None else None,
            enabled=body.enabled,
        )
    except (ValidationError, ValueError):
        return reply({"error": "Invalid relay URL"}, 400)
    return reply(relay.status())


async def relay_reset(request: Request) -> JSONResponse:
    relay = get_relay(request)
    await relay.reset_channels()
    return reply(relay.status())


async def join_requests(request: Request) -> JSONResponse:
    return reply({"requests": get_join_requests(request).listing()})


async def decide_join(request: Request) -> JSONResponse:
    try:
        body = JoinDecision.model_validate(await request.json())
    except (ValidationError, ValueError):
        return reply({"error": "Invalid decision"}, 400)
    requests = get_join_requests(request)
    join = requests.get(request.path_params["device_id"])
    if join is None:
        return reply({"error": "Request unavailable"}, 404)
    if not body.approve:
        requests.pop(join.device_id)
        requests.declined.add(join.device_id)
        return reply({"ok": True})
    store = get_mobile_store(request)
    grant = store.grant(join.device_id)
    identity = identity_store()
    if grant is None or identity is None:
        requests.pop(join.device_id)
        return reply({"error": "Request unavailable"}, 404)
    if is_revoked(identity.roster(), join.device_key):
        # The phone asks again with a new key once it hears its old one was removed.
        requests.pop(join.device_id)
        return reply({"error": "Device key was removed", "reason": "revoked"}, 409)
    if link_phone(identity, store, grant, join.device_key) is None:
        return reply(
            {"error": "This computer cannot add the phone", "reason": "cannot_link"},
            409,
        )
    requests.pop(join.device_id)
    return reply({"ok": True})


async def client_push(request: Request) -> JSONResponse:
    """A paired phone hands over (PUT) or withdraws (DELETE) its alert token."""
    from suzent.api.access import authorize

    grant = authorize(request).grant
    if grant is None:
        return reply({"error": "Phones only"}, 403)
    if request.method == "DELETE":
        phone_devices.unsubscribe(grant.device_id)
        return reply({"ok": True})
    try:
        body = PushRequest.model_validate(await request.json())
        phone_devices.subscribe(grant.device_id, body.send_token, body.events)
    except (ValidationError, ValueError) as exc:
        return reply({"error": str(exc) or "Invalid request"}, 400)
    return reply({"ok": True})


async def client_identity(request: Request) -> JSONResponse:
    """The roster for a phone in the identity, or where its request stands."""
    from suzent.api.access import authorize

    grant = authorize(request).grant
    if grant is None:
        return reply({"error": "Phones only"}, 403)
    identity = identity_store()
    signed = identity.roster() if identity else None
    if grant.device_key and signed and signed.body.device(grant.device_key):
        return reply(
            {"status": "joined", **identity_payload(identity, grant.device_key)}
        )
    requests = get_join_requests(request)
    if requests.get(grant.device_id):
        return reply({"status": "pending"})
    if grant.device_id in requests.declined:
        return reply({"status": "declined"})
    return reply({"status": "none" if signed else "unavailable"})


async def client_identity_join(request: Request) -> JSONResponse:
    """An already paired phone asks to join the identity with its new key."""
    from suzent.api.access import authorize

    grant = authorize(request).grant
    if grant is None:
        return reply({"error": "Phones only"}, 403)
    try:
        body = ClientJoinRequest.model_validate(await request.json())
        device_key = check_key_proof(
            "join", grant.device_id, body.device_key, body.key_proof
        )
        identity = identity_store()
        signed = identity.roster() if identity else None
        if signed is None:
            return reply({"status": "unavailable"}, 409)
        if is_revoked(signed, device_key):
            return reply({"status": "revoked"})
        get_join_requests(request).add(grant, device_key)
    except (ValidationError, ValueError) as exc:
        return reply({"error": str(exc) or "Invalid request"}, 400)
    return reply({"status": "pending"}, 202)


async def client_identity_pq_key(request: Request) -> JSONResponse:
    """A phone in the identity announces its ML-DSA key.

    This computer keeps it and passes it on with the roster, so the phone can
    be signed in with both of its keys once the identity is version 2.
    """
    from suzent.api.access import authorize

    grant = authorize(request).grant
    if grant is None:
        return reply({"error": "Phones only"}, 403)
    identity = identity_store()
    signed = identity.roster() if identity else None
    if not (grant.device_key and signed and signed.body.device(grant.device_key)):
        return reply({"status": "unavailable"}, 409)
    try:
        body = ClientPqKeyRequest.model_validate(await request.json())
        await asyncio.to_thread(
            identity.learn_pq_key, grant.device_key, body.pq.model_dump()
        )
    except (ValidationError, ValueError) as exc:
        return reply({"error": str(exc) or "Invalid request"}, 400)
    await asyncio.to_thread(identity.sign_in_pq_members)
    return reply({"status": "ok"})


mobile_routes = [
    Route("/mobile/capabilities", capabilities, methods=["GET"]),
    Route("/mobile/pairing/invite", invite, methods=["POST"]),
    Route("/mobile/pairing/claim", claim, methods=["POST"]),
    Route("/mobile/pairing/preview", preview, methods=["POST"]),
    Route("/mobile/pairing/{pairing_id}/cancel", cancel, methods=["POST"]),
    Route("/mobile/pairing/collect", collect, methods=["POST"]),
    Route("/mobile/pairing/pending", pending, methods=["GET"]),
    Route("/mobile/pairing/{pairing_id}/decide", decide, methods=["POST"]),
    Route("/mobile/devices", devices, methods=["GET"]),
    Route(
        "/mobile/devices/{device_id}/permissions", update_permissions, methods=["POST"]
    ),
    Route("/mobile/devices/{device_id}/management", management, methods=["POST"]),
    Route("/mobile/devices/{device_id}/rename", rename, methods=["POST"]),
    Route("/mobile/devices/{device_id}/revoke", revoke, methods=["POST"]),
    Route("/mobile/identity/requests", join_requests, methods=["GET"]),
    Route(
        "/mobile/identity/requests/{device_id}/decide", decide_join, methods=["POST"]
    ),
    Route("/mobile/relay", relay_status, methods=["GET"]),
    Route("/mobile/relay", relay_configure, methods=["POST"]),
    Route("/mobile/relay/reset", relay_reset, methods=["POST"]),
]
