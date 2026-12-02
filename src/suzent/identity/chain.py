"""Attestation chains: how a device proves it belongs to a user.

A chain starts with the user key vouching for a device; any linked device can
then vouch for the next. Links use enoxian's field names and signed bytes, and
the same four-hop limit, so a chain is valid in both.
"""

from __future__ import annotations

from collections.abc import Callable, Collection

from pydantic import BaseModel, ConfigDict

from suzent.identity import keys

MAX_CHAIN_DEPTH = 4


class ChainError(ValueError):
    """A chain cannot be extended."""


class ChainLink(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    signer_pubkey_hex: str
    subject_pubkey_hex: str
    sig: str

    def is_valid(self) -> bool:
        try:
            message = keys.attestation_message(self.subject_pubkey_hex)
        except keys.IdentityKeyError:
            return False
        return keys.verify(self.signer_pubkey_hex, message, self.sig)


def _canonical(pubkey_hex: str) -> str | None:
    try:
        return keys.decode_public_key_hex(pubkey_hex)
    except keys.IdentityKeyError:
        return None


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
    if not chain or len(chain) > MAX_CHAIN_DEPTH:
        return False
    revoked_keys = {_canonical(key) for key in revoked}
    expected_signer = _canonical(user_pubkey_hex)
    seen: set[str | None] = set()
    for link in chain:
        signer = _canonical(link.signer_pubkey_hex)
        subject = _canonical(link.subject_pubkey_hex)
        if signer is None or signer != expected_signer or not link.is_valid():
            return False
        # As in enoxian: a key is vouched for once, so a cycle cannot pad a
        # chain, and nothing vouches for itself.
        if subject in seen or subject == signer or subject in revoked_keys:
            return False
        seen.add(subject)
        expected_signer = subject
    return expected_signer == _canonical(device_pubkey_hex)


def extend_chain(
    own_chain: list[ChainLink],
    own_pubkey_hex: str,
    sign: Callable[[bytes], str],
    subject_pubkey_hex: str,
) -> list[ChainLink]:
    """The chain for a device this one vouches for."""
    if len(own_chain) + 1 > MAX_CHAIN_DEPTH:
        raise ChainError(
            f"Chains stop at {MAX_CHAIN_DEPTH} hops; link from a device closer "
            "to the recovery phrase"
        )
    subject = keys.decode_public_key_hex(subject_pubkey_hex)
    link = ChainLink(
        signer_pubkey_hex=keys.decode_public_key_hex(own_pubkey_hex),
        subject_pubkey_hex=subject,
        sig=sign(keys.attestation_message(subject)),
    )
    return [*own_chain, link]
