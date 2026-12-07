"""Adding a device to the identity: enoxian's `enox link` protocol, version 1.

The existing device shows a four-word code. The new device types it in. Both
derive a mailbox id from the code and meet there; the new device sends the
device key it made for itself, and both screens show the same six-digit
confirmation number. Once the user confirms, the existing device signs the new
key into the roster and sends back the chain and the roster.

Nothing secret crosses the wire: no recovery phrase, no private key. The
mailbox only ever holds sealed bytes. The code keeps strangers out of the
mailbox; the confirmation number is what stops a man in the middle, because an
attacker who answers first ends up with a different X25519 secret and so a
different number.

Every constant, derivation and message shape matches enoxian's
``src/pairing.rs`` so a Suzent and an enoxian can link each other.

Suzent adds ML-KEM-768 on top (identity spec §11.8): the joining device puts an
ML-KEM key in its offer, the existing device prepends a ciphertext to its reply,
and the reply key mixes both shared secrets, so the roster and its sync key
stay private against a future quantum computer. enoxian ignores the extra
offer fields and answers the classical way, which the joining device accepts. The EFF
short wordlist (CC BY 3.0 US) is vendored byte for byte (sha256
36ecca49e4fa20ca84b176c32f2e9c82f98f446585190e75f9879a95c08247bf).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
from dataclasses import dataclass, replace
from functools import cache
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.mlkem import MLKEM768PrivateKey
from cryptography.hazmat.primitives.asymmetric.x25519 import (
    X25519PrivateKey,
    X25519PublicKey,
)
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from pydantic import BaseModel, ConfigDict, Field

from suzent.identity import hybrid
from suzent.identity.chain import ChainLink

VERSION = 1
WORDS = 4
LIST_LEN = 1296
SESSION_TIMEOUT_SECS = 120
SAS_DIGITS = 6

INFO_MAILBOX = b"enoxian-pair-v1/mailbox"
INFO_OFFER_KEY = b"enoxian-pair-v1/offer-key"
INFO_SESSION_ID = b"enoxian-pair-v1/session-id"
INFO_SAS = b"enoxian-pair-v1/sas"
INFO_REPLY_KEY = b"enoxian-pair-v1/reply-key"
INFO_TRANSCRIPT = b"enoxian-pair-v1/transcript"
# Suzent's addition: the offer's device key is otherwise sealed only with the
# code, so whoever learns the code could swap it without changing the number.
INFO_DEVICE_PROOF = b"suzent-pair-v1/device-proof"
# Hybrid pairing. The proof stops someone who knows the code from swapping the
# ML-KEM key; the reply key and transcript then cover both shared secrets.
INFO_KEM_PROOF = b"suzent-pair-v2/kem-proof"
INFO_REPLY_KEY_V2 = b"suzent-pair-v2/reply-key"
INFO_TRANSCRIPT_V2 = b"suzent-pair-v2/transcript"
# Nearby pairing announces the code on the network, so the code no longer
# keeps a man in the middle out. The joining device commits to its X25519 key
# in the announcement, before it sees the other side's key; without that, an
# attacker could try keys until both screens showed the same number.
COMMIT_DOMAIN = b"suzent-nearby-v1/commit"
# Nearby, the code is public, so someone on the network could strip the ML-KEM
# key from the offer and reseal it. The announcement therefore also commits to
# the ML-KEM key, and an adding device that saw it insists on that key.
KEM_COMMIT_DOMAIN = b"suzent-nearby-v2/kem-commit"

_SEPARATORS = re.compile(r"[\s.,]+")


class PairingError(ValueError):
    """The code, a message or the session is not usable."""


@cache
def wordlist() -> tuple[str, ...]:
    words = tuple(
        line.strip()
        for line in Path(__file__)
        .with_name("eff_short_wordlist.txt")
        .read_text("utf-8")
        .splitlines()
        if line.strip()
    )
    if len(words) != LIST_LEN:
        raise RuntimeError("The pairing wordlist is damaged")
    return words


def _hkdf(salt: bytes | None, ikm: bytes, info: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=info).derive(ikm)


def _seal(key: bytes, aad: bytes, plaintext: bytes) -> bytes:
    nonce = os.urandom(12)
    return nonce + ChaCha20Poly1305(key).encrypt(nonce, plaintext, aad)


def _open(key: bytes, aad: bytes, sealed: bytes) -> bytes:
    if len(sealed) < 12 + 16:
        raise PairingError("The pairing message is too short to be valid")
    try:
        return ChaCha20Poly1305(key).decrypt(sealed[:12], sealed[12:], aad)
    except InvalidTag:
        # Wrong code and tampering look the same on purpose.
        raise PairingError(
            "The pairing message did not open; check the code and try again"
        ) from None


class Code:
    """The four words, held as the base-1296 number they spell."""

    __slots__ = ("_value",)

    def __init__(self, value: int) -> None:
        if not 0 <= value < LIST_LEN**WORDS:
            raise PairingError("Not a pairing code")
        self._value = value

    def __repr__(self) -> str:
        return "Code(redacted)"

    @classmethod
    def generate(cls) -> Code:
        space = LIST_LEN**WORDS
        ceiling = 2**64 - (2**64 % space)
        while True:
            drawn = int.from_bytes(os.urandom(8), "big")
            if drawn < ceiling:
                return cls(drawn % space)

    @classmethod
    def parse(cls, text: str) -> Code:
        words = [w for w in _SEPARATORS.split(text.lower()) if w]
        if len(words) != WORDS:
            raise PairingError(
                f"A pairing code is {WORDS} words, like 'atom cargo salsa civic'"
            )
        index = {word: i for i, word in enumerate(wordlist())}
        value = 0
        for word in words:
            if word not in index:
                raise PairingError(f"'{word}' is not a word a pairing code can contain")
            value = value * LIST_LEN + index[word]
        return cls(value)

    @classmethod
    def from_hex(cls, text: str) -> Code:
        try:
            raw = bytes.fromhex(text)
        except ValueError:
            raise PairingError("Not a pairing code") from None
        if len(raw) != 8:
            raise PairingError("Not a pairing code")
        return cls(int.from_bytes(raw, "big"))

    def display(self) -> str:
        words = wordlist()
        value = self._value
        out = []
        for _ in range(WORDS):
            out.append(words[value % LIST_LEN])
            value //= LIST_LEN
        return " ".join(reversed(out))

    @property
    def bytes(self) -> bytes:
        return self._value.to_bytes(8, "big")

    def _derive(self, info: bytes) -> bytes:
        return _hkdf(None, self.bytes, info)

    @property
    def mailbox_id(self) -> str:
        return self._derive(INFO_MAILBOX).hex()

    @property
    def session_id(self) -> str:
        return self._derive(INFO_SESSION_ID).hex()

    def seal_offer(self, offer: Offer) -> bytes:
        return _seal(
            self._derive(INFO_OFFER_KEY),
            self.mailbox_id.encode(),
            offer.model_dump_json(exclude_none=True).encode(),
        )

    def open_offer(self, sealed: bytes) -> Offer:
        raw = _open(self._derive(INFO_OFFER_KEY), self.mailbox_id.encode(), sealed)
        offer = Offer.model_validate_json(raw)
        if offer.version != VERSION:
            raise PairingError(
                f"The other device speaks pairing version {offer.version}; "
                "update whichever is older"
            )
        if not hmac.compare_digest(offer.session_id, self.session_id):
            raise PairingError("The offer does not match this pairing code")
        return offer


def commitment(ephemeral_public: bytes) -> str:
    """What a joining device announces nearby before revealing its key."""
    return hashlib.sha256(COMMIT_DOMAIN + ephemeral_public).hexdigest()


def kem_commitment(kem_public: bytes) -> str:
    """What a joining device announces nearby about its ML-KEM key."""
    return hashlib.sha256(KEM_COMMIT_DOMAIN + kem_public).hexdigest()


def check_kem_commitment(offer: Offer, expected: str) -> None:
    try:
        public = hybrid.decode(offer.kem, hybrid.KEM_PUBLIC_BYTES)
    except hybrid.HybridError:
        public = b""
    if not public or not hmac.compare_digest(kem_commitment(public), expected):
        raise PairingError(
            "Another computer answered instead of the one you picked; start again"
        )


def check_commitment(offer: Offer, expected: str) -> None:
    try:
        public = bytes.fromhex(offer.ephemeral_pubkey)
    except ValueError:
        raise PairingError("The other device's key is not hex") from None
    if not hmac.compare_digest(commitment(public), expected):
        raise PairingError(
            "Another computer answered instead of the one you picked; start again"
        )


class Offer(BaseModel):
    """What the new device puts in the mailbox."""

    model_config = ConfigDict(extra="ignore")

    version: int
    session_id: str
    ephemeral_pubkey: str
    device_pubkey_hex: str
    device_label: str = Field(max_length=100)
    device_proof: str | None = None
    kem: str | None = None
    kem_proof: str | None = None
    # The device's ML-DSA key announcement (``IdentityStore.pq_announcement``).
    pq: dict[str, str] | None = None


class LinkPayload(BaseModel):
    """What the existing device sends back once the user has confirmed.

    The first six fields are enoxian's; ``roster`` is Suzent's signed device
    roster, which enoxian ignores. For a version 2 identity ``roster`` is its
    version 1 copy, for devices that read only those, and ``roster_v2`` the
    roster itself.
    """

    model_config = ConfigDict(extra="ignore")

    version: int
    transcript_hash: str
    user_handle: str | None = None
    user_pubkey_hex: str | None = None
    attestation_chain: list[ChainLink] = Field(default_factory=list)
    invites: list[str] = Field(default_factory=list)
    roster: dict[str, Any] | None = None
    roster_v2: dict[str, Any] | None = None


class Session:
    """One side of the handshake, up to the shared secret."""

    def __init__(
        self,
        code: Code,
        secret: X25519PrivateKey | None = None,
        kem: MLKEM768PrivateKey | None = None,
    ) -> None:
        """``kem`` is the joining device's ML-KEM key, when it offers one."""
        self.code = code
        self._secret = secret or X25519PrivateKey.generate()
        self.public = self._secret.public_key().public_bytes_raw()
        self._kem = kem

    @property
    def kem_public(self) -> bytes | None:
        return self._kem.public_key().public_bytes_raw() if self._kem else None

    def agree(self, peer_public: bytes, is_source: bool) -> Agreed:
        if len(peer_public) != 32:
            raise PairingError("The other device's key is not 32 bytes")
        try:
            shared = self._secret.exchange(
                X25519PublicKey.from_public_bytes(peer_public)
            )
        except ValueError:
            # An all-zero secret: a small-order point, as a key substitution sends.
            raise PairingError(
                "The other device's key is not usable for key agreement"
            ) from None
        source, target = (
            (self.public, peer_public) if is_source else (peer_public, self.public)
        )
        return Agreed(self.code, shared, source, target, kem_key=self._kem)


@dataclass(frozen=True)
class Agreed:
    code: Code
    shared: bytes
    source_public: bytes
    target_public: bytes
    kem_key: MLKEM768PrivateKey | None = None
    kem_public: bytes = b""
    kem_ciphertext: bytes = b""
    kem_shared: bytes = b""

    def _derive(self, info: bytes) -> bytes:
        return _hkdf(self.code.bytes, self.shared, info)

    @property
    def hybrid(self) -> bool:
        return bool(self.kem_shared)

    @property
    def _reply_key(self) -> bytes:
        if not self.hybrid:
            return self._derive(INFO_REPLY_KEY)
        ikm = hybrid.combine(self.shared, self.kem_shared)
        return _hkdf(self.code.bytes, ikm, INFO_REPLY_KEY_V2)

    @property
    def confirmation_number(self) -> str:
        n = int.from_bytes(self._derive(INFO_SAS)[:4], "big") % 10**SAS_DIGITS
        digits = f"{n:0{SAS_DIGITS}d}"
        return f"{digits[:3]}-{digits[3:]}"

    @property
    def transcript_hash(self) -> str:
        transcript = self.source_public + self.target_public + self._derive(INFO_SAS)
        if not self.hybrid:
            return _hkdf(self.code.bytes, transcript, INFO_TRANSCRIPT).hex()
        transcript += self.kem_public + self.kem_ciphertext + self.kem_shared
        return _hkdf(self.code.bytes, transcript, INFO_TRANSCRIPT_V2).hex()

    def kem_proof(self, kem: str) -> str:
        """Binds the joining device's ML-KEM key to this exchange's X25519 secret."""
        key = self._derive(INFO_KEM_PROOF)
        return hmac.new(key, kem.encode(), "sha256").hexdigest()

    def accept_kem(self, offer: Offer) -> Agreed:
        """The existing device's side: encapsulate to the offer's ML-KEM key, if any."""
        if offer.kem is None:
            return self
        if offer.kem_proof is None or not hmac.compare_digest(
            offer.kem_proof, self.kem_proof(offer.kem)
        ):
            raise PairingError(
                "The joining device's key was not vouched for by this pairing; "
                "start again"
            )
        try:
            public = hybrid.decode(offer.kem, hybrid.KEM_PUBLIC_BYTES)
            shared, ciphertext = hybrid.encapsulate(public)
        except hybrid.HybridError as exc:
            raise PairingError("The joining device's ML-KEM key is malformed") from exc
        return replace(
            self, kem_public=public, kem_ciphertext=ciphertext, kem_shared=shared
        )

    def device_proof(self, device_pubkey_hex: str) -> str:
        """Binds the joining device's key to this exchange's X25519 secret."""
        key = self._derive(INFO_DEVICE_PROOF)
        return hmac.new(key, device_pubkey_hex.encode(), "sha256").hexdigest()

    def check_device_proof(self, offer: Offer) -> None:
        expected = self.device_proof(offer.device_pubkey_hex)
        if offer.device_proof is None or not hmac.compare_digest(
            offer.device_proof, expected
        ):
            raise PairingError(
                "The joining device's key was not vouched for by this pairing; "
                "start again"
            )

    def seal_payload(self, payload: LinkPayload) -> bytes:
        body = payload.model_dump(mode="json", exclude_none=True)
        sealed = _seal(
            self._reply_key, self.code.mailbox_id.encode(), json.dumps(body).encode()
        )
        return self.kem_ciphertext + sealed

    def _with_ciphertext(self, sealed: bytes) -> tuple[Agreed, bytes] | None:
        size = hybrid.KEM_CIPHERTEXT_BYTES
        if self.kem_key is None or len(sealed) < size + 12 + 16:
            return None
        ciphertext = sealed[:size]
        try:
            shared = hybrid.decapsulate(self.kem_key, ciphertext)
        except hybrid.HybridError:
            return None
        public = self.kem_key.public_key().public_bytes_raw()
        return replace(
            self, kem_public=public, kem_ciphertext=ciphertext, kem_shared=shared
        ), sealed[size:]

    def open_payload(self, sealed: bytes) -> LinkPayload:
        agreed, raw = self, None
        if hybrid_reply := self._with_ciphertext(sealed):
            candidate, rest = hybrid_reply
            try:
                raw = _open(candidate._reply_key, self.code.mailbox_id.encode(), rest)
                agreed = candidate
            except PairingError:
                # An enoxian or an older Suzent ignored the ML-KEM key.
                raw = None
        if raw is None:
            raw = _open(self._reply_key, self.code.mailbox_id.encode(), sealed)
        payload = LinkPayload.model_validate_json(raw)
        if payload.version != VERSION:
            raise PairingError(
                f"The other device speaks pairing version {payload.version}; "
                "update whichever is older"
            )
        if not hmac.compare_digest(payload.transcript_hash, agreed.transcript_hash):
            raise PairingError(
                "This pairing does not match what the other device confirmed; "
                "start again"
            )
        return payload
