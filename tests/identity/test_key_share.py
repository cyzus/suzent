import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from starlette.applications import Starlette
from starlette.routing import Route

import suzent.core.secrets as secrets_module
from suzent.core.secrets import SecretManager
from suzent.identity import key_share
from suzent.identity.device import DeviceIdentity
from suzent.identity.key_share import (
    KeyShareError,
    answer,
    build_request,
    fetch_missing_keys,
    open_reply,
    store_missing,
)
from suzent.identity.store import IdentityStore
from suzent.routes import identity_routes


class _Backend:
    def __init__(self, values: dict[str, str] | None = None) -> None:
        self.values = dict(values or {})

    def get(self, key):
        return self.values.get(key)

    def set(self, key, value):
        self.values[key] = value

    def delete(self, key):
        self.values.pop(key, None)

    def list_keys(self):
        return list(self.values)


def _secrets(**values: str) -> SecretManager:
    return SecretManager(_Backend(values))


def _store(tmp_path, name: str) -> IdentityStore:
    return IdentityStore(DeviceIdentity(Ed25519PrivateKey.generate()), tmp_path / name)


@pytest.fixture(autouse=True)
def _names(monkeypatch) -> None:
    monkeypatch.setattr(
        key_share,
        "shareable_key_names",
        lambda: ["ANTHROPIC_API_KEY", "DEEPSEEK_API_KEY", "OPENAI_API_KEY"],
    )
    for name in ("ANTHROPIC_API_KEY", "DEEPSEEK_API_KEY", "OPENAI_API_KEY"):
        # Set first so the delete is recorded and undone: saving a key exports it.
        monkeypatch.setenv(name, "")
        monkeypatch.delenv(name)
    monkeypatch.setattr(
        "suzent.core.providers.helpers.invalidate_default_model_cache", lambda: None
    )


@pytest.fixture
def pair(tmp_path) -> tuple[IdentityStore, IdentityStore]:
    laptop, desktop = _store(tmp_path, "a.json"), _store(tmp_path, "b.json")
    laptop.create("Suzy", "Laptop")
    desktop.accept(laptop.link(desktop.device.public_hex, "Desktop"))
    return laptop, desktop


def test_a_new_computer_gets_only_the_keys_it_lacks(pair) -> None:
    laptop, desktop = pair
    laptop_keys = _secrets(OPENAI_API_KEY="sk-laptop", ANTHROPIC_API_KEY="ant-laptop")
    desktop_keys = _secrets(ANTHROPIC_API_KEY="ant-desktop")

    request, ephemeral = build_request(desktop, desktop_keys)
    assert request["have"] == ["ANTHROPIC_API_KEY"]
    reply = answer(laptop, laptop_keys, request)
    assert "sk-laptop" not in str(reply)
    values = open_reply(desktop, ephemeral, laptop.device.public_hex, reply)

    assert values == {"OPENAI_API_KEY": "sk-laptop"}
    assert store_missing(desktop_keys, {**values, "ANTHROPIC_API_KEY": "x"}) == [
        "OPENAI_API_KEY"
    ]
    assert desktop_keys.get_backend_only("ANTHROPIC_API_KEY") == "ant-desktop"
    assert desktop_keys.get_backend_only("OPENAI_API_KEY") == "sk-laptop"


def test_a_stranger_gets_nothing(pair, tmp_path) -> None:
    laptop, _ = pair
    stranger = _store(tmp_path, "c.json")
    stranger.create("Mallory", "Box")
    request, _ = build_request(stranger, _secrets())

    with pytest.raises(KeyShareError):
        answer(laptop, _secrets(OPENAI_API_KEY="sk"), request)


def test_a_limited_device_gets_nothing(pair) -> None:
    laptop, desktop = pair
    laptop.set_preset(desktop.device.public_hex, "chat")
    request, _ = build_request(desktop, _secrets())

    with pytest.raises(KeyShareError):
        answer(laptop, _secrets(OPENAI_API_KEY="sk"), request)


def test_a_forged_request_or_reply_is_refused(pair) -> None:
    laptop, desktop = pair
    request, ephemeral = build_request(desktop, _secrets())
    with pytest.raises(KeyShareError):
        answer(laptop, _secrets(OPENAI_API_KEY="sk"), {**request, "have": ["x"]})

    reply = answer(laptop, _secrets(OPENAI_API_KEY="sk"), request)
    tampered = {**reply, "nonce": "00" * 12}
    with pytest.raises(KeyShareError):
        open_reply(desktop, ephemeral, laptop.device.public_hex, tampered)
    with pytest.raises(KeyShareError):
        open_reply(desktop, ephemeral, desktop.device.public_hex, reply)


async def test_keys_travel_after_a_roster_swap(pair, monkeypatch) -> None:
    laptop, desktop = pair
    laptop_keys = _secrets(DEEPSEEK_API_KEY="ds-laptop")
    desktop_keys = _secrets()
    monkeypatch.setattr(identity_routes, "get_identity_store", lambda: laptop)
    monkeypatch.setattr(secrets_module, "get_secret_manager", lambda: laptop_keys)
    app = Starlette(
        routes=[
            Route(
                "/identity/keys", identity_routes.identity_share_keys, methods=["POST"]
            )
        ]
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://laptop"
    ) as client:
        added = await fetch_missing_keys(
            client, desktop, desktop_keys, "http://laptop", laptop.device.public_hex
        )
        again = await fetch_missing_keys(
            client, desktop, desktop_keys, "http://laptop", laptop.device.public_hex
        )

    assert added == ["DEEPSEEK_API_KEY"]
    assert again == []
    assert desktop_keys.get_backend_only("DEEPSEEK_API_KEY") == "ds-laptop"
