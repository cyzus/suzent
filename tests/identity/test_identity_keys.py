import struct

import pytest
from cryptography.hazmat.primitives.asymmetric.ec import SECP256R1, generate_private_key
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from suzent.core.secrets import SecretManager, is_private_key
from suzent.identity import keys
from suzent.identity.device import DEVICE_KEY_SECRET, DeviceIdentity


class MemoryBackend:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def get(self, key: str) -> str | None:
        return self.values.get(key)

    def set(self, key: str, value: str) -> None:
        self.values[key] = value

    def delete(self, key: str) -> None:
        self.values.pop(key, None)

    def list_keys(self) -> list[str]:
        return list(self.values)


def _p256_point() -> bytes:
    return (
        generate_private_key(SECP256R1())
        .public_key()
        .public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    )


def test_public_key_uses_enoxian_protobuf_encoding() -> None:
    key = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
    raw = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)

    encoded = keys.encode_public_key(key.public_key())

    assert encoded == "08011220" + raw.hex()
    assert keys.decode_public_key_hex(encoded.upper()) == encoded


def test_attestation_message_matches_enoxian_layout() -> None:
    encoded = keys.encode_public_key(Ed25519PrivateKey.generate().public_key())
    body = bytes.fromhex(encoded)

    message = keys.attestation_message(encoded)

    assert message == b"enoxian-device-attestation-v1" + struct.pack(">I", 36) + body


@pytest.mark.parametrize("bad", ["zz", "0801", "08011221" + "00" * 32, ""])
def test_malformed_public_keys_are_refused(bad: str) -> None:
    with pytest.raises(keys.IdentityKeyError):
        keys.attestation_message(bad)


def test_user_key_can_attest_a_device() -> None:
    user = Ed25519PrivateKey.generate()
    user_hex = keys.encode_public_key(user.public_key())
    device_hex = keys.encode_public_key(Ed25519PrivateKey.generate().public_key())

    signature = keys.sign(user, keys.attestation_message(device_hex))

    assert keys.verify(user_hex, keys.attestation_message(device_hex), signature)
    other_hex = keys.encode_public_key(Ed25519PrivateKey.generate().public_key())
    assert not keys.verify(user_hex, keys.attestation_message(other_hex), signature)


def test_device_key_is_created_once_and_kept_in_secrets(tmp_path) -> None:
    secrets = SecretManager(MemoryBackend())
    record = tmp_path / "device_key.pub"

    first = DeviceIdentity.load_or_create(secrets, record)
    second = DeviceIdentity.load_or_create(secrets, record)

    assert first.public_hex == second.public_hex
    assert len(first.fingerprint) == 16
    assert is_private_key(DEVICE_KEY_SECRET)
    assert record.read_text().strip() == first.public_hex


def test_failed_secret_read_does_not_create_a_new_key(tmp_path) -> None:
    backend = MemoryBackend()
    record = tmp_path / "device_key.pub"
    DeviceIdentity.load_or_create(SecretManager(backend), record)
    seed = backend.get(DEVICE_KEY_SECRET)
    backend.values.clear()  # a backend that cannot decrypt reports None

    with pytest.raises(ValueError):
        DeviceIdentity.load_or_create(SecretManager(backend), record)
    assert backend.get(DEVICE_KEY_SECRET) is None
    backend.set(DEVICE_KEY_SECRET, seed)
    assert DeviceIdentity.load_or_create(SecretManager(backend), record)


def test_key_that_does_not_match_its_record_is_refused(tmp_path) -> None:
    record = tmp_path / "device_key.pub"
    DeviceIdentity.load_or_create(SecretManager(MemoryBackend()), record)

    with pytest.raises(ValueError):
        DeviceIdentity.load_or_create(SecretManager(_seeded_backend()), record)


def _seeded_backend() -> MemoryBackend:
    backend = MemoryBackend()
    backend.set(
        DEVICE_KEY_SECRET, Ed25519PrivateKey.generate().private_bytes_raw().hex()
    )
    return backend


def test_unreadable_device_key_is_not_replaced(tmp_path) -> None:
    backend = MemoryBackend()
    backend.set(DEVICE_KEY_SECRET, "not-hex")

    with pytest.raises(ValueError):
        DeviceIdentity.load_or_create(SecretManager(backend), tmp_path / "pub")
    assert backend.get(DEVICE_KEY_SECRET) == "not-hex"


def test_comms_binding_ties_relay_key_to_device(tmp_path) -> None:
    device = DeviceIdentity.load_or_create(
        SecretManager(MemoryBackend()), tmp_path / "pub"
    )
    point = _p256_point()

    signature = device.bind_comms_key(point)

    assert keys.verify(device.public_hex, keys.comms_binding_message(point), signature)
    assert not keys.verify(
        device.public_hex, keys.comms_binding_message(_p256_point()), signature
    )
    assert not keys.verify(
        device.public_hex, keys.attestation_message(device.public_hex), signature
    )


def test_comms_binding_rejects_compressed_points() -> None:
    with pytest.raises(keys.IdentityKeyError):
        keys.comms_binding_message(b"\x02" + bytes(32))
