"""Authentication and resource authorization for every interactive client."""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass

from pydantic import BaseModel, ValidationError
from starlette.exceptions import HTTPException
from starlette.requests import HTTPConnection, Request

from suzent.auth_boundary import (
    extract_token,
    host_header_is_local,
    is_loopback,
    token_scope,
)
from suzent.mobile.pairing import ClientGrant, ClientPermissions, PairingStore
from suzent.routes.mobile_routes import get_mobile_store

# Set by another of the user's computers when it passes on a request from a
# phone paired with it, so this computer answers as it would answer that phone.
# Holds the phone's grant as base64url JSON; header values can't carry its name.
FOR_PHONE_HEADER = "x-suzent-for-phone"

_HOST_PERMISSIONS = ClientPermissions(
    all_chats=True,
    create_chats=True,
    manage_chats=True,
    send=True,
    stop=True,
    approve_tools=True,
)


@dataclass(frozen=True)
class Principal:
    grant: ClientGrant | None = None
    # A phone paired with another of the user's computers, reaching this one
    # through it. Its grant lives there, not in this computer's store.
    passed_on: bool = False

    @property
    def permissions(self) -> ClientPermissions:
        return self.grant.permissions if self.grant else _HOST_PERMISSIONS

    @property
    def device_id(self) -> str:
        return self.grant.device_id if self.grant else "host"

    def model_dump(self) -> dict[str, object]:
        if self.grant:
            return self.grant.model_dump()
        return {
            "device_id": "host",
            "display_name": "Desktop",
            "platform": "desktop",
            "permissions": self.permissions.model_dump(),
        }


def principal(connection: HTTPConnection) -> Principal:
    token = extract_token(connection.scope.get("headers", []))
    legacy = connection.url.path.startswith("/mobile/")
    # The LAN/relay gateway deliberately replaces even a loopback caller's address.
    if (
        not legacy
        and not token
        and is_loopback(connection.client.host if connection.client else "")
        and host_header_is_local(connection.headers.get("host", ""))
    ):
        return Principal()
    grant = get_mobile_store(connection).verify(token)
    if grant is not None:
        return Principal(grant)
    if connection.client and connection.client.host != "mobile-gateway":
        manager = getattr(connection.app.state, "node_manager", None)
        store = getattr(manager, "device_store", None)
        if token_scope(token, store) == "full":
            phone = connection.headers.get(FOR_PHONE_HEADER)
            if phone:
                return Principal(_passed_on_grant(phone), passed_on=True)
            if not legacy:
                return Principal()
    raise HTTPException(401, "Credential revoked or invalid")


def _passed_on_grant(header: str) -> ClientGrant:
    try:
        return ClientGrant.model_validate_json(base64.urlsafe_b64decode(header))
    except (ValidationError, ValueError):
        raise HTTPException(400, "Invalid phone description") from None


def paired_store(connection: HTTPConnection) -> PairingStore | None:
    """This computer's phone store, when the caller is a phone paired here."""
    identity = principal(connection)
    if identity.grant is None or identity.passed_on:
        return None
    return get_mobile_store(connection)


def is_host(connection: HTTPConnection) -> bool:
    return principal(connection).grant is None


def authorize(
    connection: HTTPConnection, chat_id: str | None = None, action: str = "read"
) -> Principal:
    identity = principal(connection)
    if chat_id is not None and not identity.permissions.permits_chat(chat_id):
        raise HTTPException(403, "Conversation not shared with this device")
    if action != "read" and not getattr(identity.permissions, action, False):
        raise HTTPException(403, "Action not permitted for this device")
    return identity


async def parse[T: BaseModel](request: Request, model: type[T]) -> T:
    try:
        return model.model_validate(await request.json())
    except (ValidationError, ValueError):
        raise HTTPException(400, "Invalid API request") from None


def forwarded(request: Request, body: dict) -> Request:
    result = Request(dict(request.scope), request.receive)
    result._body = json.dumps(body).encode()
    return result
