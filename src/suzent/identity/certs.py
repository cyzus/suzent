"""Agent certificates (suzent-identity spec §6).

A full device signs a short-lived certificate for an outside program's own
key. The program is not a roster member and cannot link anything: the
certificate shows others that the program acts for the owner, within its
scopes and lifetime, for as long as its issuer is in the roster.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any

from suzent.identity import keys
from suzent.identity.roster import RosterBody

CERT_DOMAIN = b"suzent-agent-cert-v1"
CLOCK_SKEW = 300
MAX_LIFETIME = 365 * 24 * 3600


class CertError(ValueError):
    """A certificate that cannot be issued or does not verify."""


def signing_message(body: dict[str, Any]) -> bytes:
    payload = json.dumps(
        body, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return keys.framed(CERT_DOMAIN, payload)


def issue(
    roster: RosterBody,
    device_public_hex: str,
    sign,
    subject: str,
    name: str,
    scopes: list[str],
    lifetime: int,
    now: float | None = None,
) -> dict[str, Any]:
    """A certificate for ``subject`` signed by this device, which must be full."""
    me = roster.device(device_public_hex)
    if me is None or me.preset != "full":
        raise CertError("Only a device with full control can issue certificates")
    if not 0 < lifetime <= MAX_LIFETIME:
        raise CertError("A certificate lasts between a second and a year")
    start = int(now if now is not None else time.time())
    body = {
        "v": 1,
        "id": os.urandom(16).hex(),
        "user_key": roster.user_key,
        "issuer": keys.decode_public_key_hex(device_public_hex),
        "subject": keys.decode_public_key_hex(subject),
        "name": name[:64],
        "scopes": list(scopes),
        "audience": [],
        "not_before": start,
        "expires_at": start + lifetime,
    }
    return {"body": body, "sig": sign(signing_message(body))}


def verify(
    cert: dict[str, Any], roster: RosterBody, now: float | None = None
) -> dict[str, Any]:
    """The body of ``cert`` if it holds under ``roster`` now (spec §6.2)."""
    try:
        body = cert["body"]
        issuer = keys.decode_public_key_hex(body["issuer"])
        valid = keys.verify(issuer, signing_message(body), cert["sig"])
    except (KeyError, TypeError, ValueError):
        raise CertError("Malformed certificate") from None
    if not valid:
        raise CertError("The certificate signature is invalid")
    if body.get("v") != 1 or body.get("user_key") != roster.user_key:
        raise CertError("The certificate is for another identity")
    member = roster.device(issuer)
    if member is None or member.preset != "full":
        raise CertError("The issuer is not a full device of the identity")
    at = now if now is not None else time.time()
    if not body["not_before"] - CLOCK_SKEW <= at <= body["expires_at"] + CLOCK_SKEW:
        raise CertError("The certificate is not valid now")
    return body
