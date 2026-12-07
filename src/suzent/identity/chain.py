"""Attestation chains: how a device proves it belongs to a user.

A chain starts with the user key vouching for a device; any linked device can
then vouch for the next. Links use enoxian's field names and signed bytes, and
the same four-hop limit, so a chain is valid in both.
"""

from __future__ import annotations

from collections.abc import Callable, Collection

import suzent_identity
from pydantic import BaseModel, ConfigDict, model_serializer
from suzent_identity.chain import link_is_valid

from suzent.identity import keys

MAX_CHAIN_DEPTH = suzent_identity.MAX_CHAIN_DEPTH


class ChainError(ValueError):
    """A chain cannot be extended."""


def drop_absent(data: dict, *fields: str) -> dict:
    """``data`` without the optional version 2 fields that are None.

    Version 1 bytes and readers know nothing of them, so an absent field must
    not be written as null.
    """
    return {k: v for k, v in data.items() if not (k in fields and v is None)}


class ChainLink(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    signer_pubkey_hex: str
    subject_pubkey_hex: str
    sig: str
    # Hybrid links (spec §11.6): the subject's ML-DSA key and the signer's
    # ML-DSA signature over both of the subject's keys.
    subject_pq_key: str | None = None
    pq_sig: str | None = None

    @model_serializer(mode="wrap")
    def _serialize(self, handler) -> dict:
        return drop_absent(handler(self), "subject_pq_key", "pq_sig")

    def is_valid(self) -> bool:
        return link_is_valid(self.model_dump())

    def classical(self) -> ChainLink:
        return self.model_copy(update={"subject_pq_key": None, "pq_sig": None})


def verify_chain(
    user_pubkey_hex: str,
    device_pubkey_hex: str,
    chain: list[ChainLink],
    revoked: Collection[str] = (),
) -> bool:
    """Whether the chain leads from the user key to the device.

    A chain through a revoked key is invalid, so revoking a device also
    disowns every device it vouched for, unless the roster re-links them.
    """
    return suzent_identity.verify_chain(
        user_pubkey_hex,
        device_pubkey_hex,
        [link.model_dump() for link in chain],
        revoked,
    )


def extend_chain(
    own_chain: list[ChainLink],
    own_pubkey_hex: str,
    sign: Callable[[bytes], str],
    subject_pubkey_hex: str,
    pq_sign: Callable[[bytes], str] | None = None,
    subject_pq_key: str | None = None,
) -> list[ChainLink]:
    """The chain for a device this one vouches for.

    With ``pq_sign`` and the subject's ML-DSA key the new link is hybrid.
    """
    if len(own_chain) + 1 > MAX_CHAIN_DEPTH:
        raise ChainError(
            f"Chains stop at {MAX_CHAIN_DEPTH} hops; link from a device closer "
            "to the recovery phrase"
        )
    subject = keys.decode_public_key_hex(subject_pubkey_hex)
    hybrid = pq_sign is not None and subject_pq_key is not None
    link = ChainLink(
        signer_pubkey_hex=keys.decode_public_key_hex(own_pubkey_hex),
        subject_pubkey_hex=subject,
        sig=sign(keys.attestation_message(subject)),
        subject_pq_key=subject_pq_key if hybrid else None,
        pq_sig=pq_sign(keys.attestation_v2_message(subject, subject_pq_key))
        if hybrid
        else None,
    )
    return [*own_chain, link]
