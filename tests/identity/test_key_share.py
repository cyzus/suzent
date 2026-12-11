import time

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from starlette.applications import Starlette
from starlette.routing import Route

import suzent.core.secrets as secrets_module
import suzent.identity.key_ledger as ledger_module
from suzent.core.secrets import SecretManager
from suzent.identity import key_share
from suzent.identity.device import DeviceIdentity
from suzent.identity.key_ledger import KeyLedger
from suzent.identity.key_share import (
    KeyShareError,
    answer,
    build_request,
    exchange_keys,
    open_reply,
    update_box,
)
from suzent.identity.store import IdentityStore
from suzent.routes import identity_routes

NAMES = ["ANTHROPIC_API_KEY", "DEEPSEEK_API_KEY", "OPENAI_API_KEY"]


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


class Computer:
    def __init__(self, tmp_path, name: str, **values: str) -> None:
        self.store = _store(tmp_path, f"{name}.json")
        self.ledger = KeyLedger(tmp_path / f"{name}-keys.json")
        self.secrets = _secrets(**values)

    @property
    def key(self) -> str:
        return self.store.device.public_hex

    def value(self, name: str) -> str | None:
        return self.secrets.get_backend_only(name)


@pytest.fixture(autouse=True)
def _names(monkeypatch) -> None:
    monkeypatch.setattr(ledger_module, "shareable_key_names", lambda: NAMES)
    for name in NAMES:
        # Set first so the delete is recorded and undone: saving a key exports it.
        monkeypatch.setenv(name, "")
        monkeypatch.delenv(name)
    monkeypatch.setattr(
        "suzent.core.providers.helpers.invalidate_default_model_cache", lambda: None
    )
    monkeypatch.setattr(key_share, "_report", lambda *args: None)


@pytest.fixture
def pair(tmp_path) -> tuple[Computer, Computer]:
    laptop = Computer(tmp_path, "laptop")
    desktop = Computer(tmp_path, "desktop")
    laptop.store.create("Suzy", "Laptop")
    desktop.store.accept(laptop.store.link(desktop.key, "Desktop"))
    return laptop, desktop


def _swap(asker: Computer, other: Computer):
    request, ephemeral = build_request(asker.store, asker.ledger, asker.secrets)
    reply = answer(other.store, other.ledger, other.secrets, request)
    records = open_reply(asker.store, ephemeral, other.key, reply)
    return asker.ledger.apply(asker.secrets, records)


def _edit(computer: Computer, name: str, value: str | None) -> None:
    # Edits a millisecond apart, as a person's would be.
    time.sleep(0.002)
    if value is None:
        computer.secrets.delete(name)
    else:
        computer.secrets.set_backend_only(name, value)
    computer.ledger.refresh(computer.secrets, computer.key)


def test_a_new_computer_fills_in_and_keeps_its_own_keys(pair) -> None:
    laptop, desktop = pair
    laptop.secrets.set_backend_only("OPENAI_API_KEY", "sk-laptop")
    laptop.secrets.set_backend_only("ANTHROPIC_API_KEY", "ant-laptop")
    desktop.secrets.set_backend_only("ANTHROPIC_API_KEY", "ant-desktop")

    changes = _swap(desktop, laptop)

    assert [(c.name, c.action) for c in changes] == [("OPENAI_API_KEY", "added")]
    # Both held a key before any change: neither replaces the other.
    assert desktop.value("ANTHROPIC_API_KEY") == "ant-desktop"
    assert desktop.value("OPENAI_API_KEY") == "sk-laptop"


def test_a_change_on_one_computer_reaches_the_other(pair) -> None:
    laptop, desktop = pair
    laptop.secrets.set_backend_only("OPENAI_API_KEY", "sk-old")
    _swap(desktop, laptop)

    _edit(laptop, "OPENAI_API_KEY", "sk-new")
    changes = _swap(desktop, laptop)

    assert [(c.name, c.action) for c in changes] == [("OPENAI_API_KEY", "updated")]
    assert desktop.value("OPENAI_API_KEY") == "sk-new"
    # The newer edit on the desktop then wins back.
    _edit(desktop, "OPENAI_API_KEY", "sk-newest")
    _swap(laptop, desktop)
    assert laptop.value("OPENAI_API_KEY") == "sk-newest"


def test_a_deletion_reaches_the_other_and_is_not_undone(pair) -> None:
    laptop, desktop = pair
    laptop.secrets.set_backend_only("OPENAI_API_KEY", "sk")
    _swap(desktop, laptop)

    _edit(laptop, "OPENAI_API_KEY", None)
    changes = _swap(desktop, laptop)
    assert [(c.name, c.action) for c in changes] == [("OPENAI_API_KEY", "deleted")]
    assert desktop.value("OPENAI_API_KEY") is None

    # The other way round, the old key does not come back.
    assert _swap(laptop, desktop) == []
    assert laptop.value("OPENAI_API_KEY") is None


def test_a_key_kept_on_one_computer_is_neither_sent_nor_replaced(pair) -> None:
    laptop, desktop = pair
    laptop.secrets.set_backend_only("OPENAI_API_KEY", "sk-work")
    laptop.ledger.refresh(laptop.secrets, laptop.key)
    laptop.ledger.set_local_only(laptop.secrets, "OPENAI_API_KEY", True)
    assert _swap(desktop, laptop) == []
    assert desktop.value("OPENAI_API_KEY") is None

    desktop.secrets.set_backend_only("OPENAI_API_KEY", "sk-home")
    _edit(desktop, "OPENAI_API_KEY", "sk-home2")
    assert _swap(laptop, desktop) == []
    assert laptop.value("OPENAI_API_KEY") == "sk-work"


def test_leaving_can_forget_only_the_keys_that_came_from_others(pair) -> None:
    laptop, desktop = pair
    laptop.secrets.set_backend_only("OPENAI_API_KEY", "sk")
    desktop.secrets.set_backend_only("ANTHROPIC_API_KEY", "ant-own")
    _swap(desktop, laptop)

    assert desktop.ledger.received_names(desktop.secrets, desktop.key) == [
        "OPENAI_API_KEY"
    ]
    # A key replaced here since stays, even before the next sync noticed it.
    desktop.secrets.set_backend_only("OPENAI_API_KEY", "sk-mine")
    assert desktop.ledger.forget_received(desktop.secrets, desktop.key) == []
    assert desktop.value("OPENAI_API_KEY") == "sk-mine"

    _swap(laptop, desktop)
    laptop.secrets.set_backend_only("DEEPSEEK_API_KEY", "ds")
    _swap(desktop, laptop)
    assert desktop.ledger.forget_received(desktop.secrets, desktop.key) == [
        "DEEPSEEK_API_KEY"
    ]
    assert desktop.value("ANTHROPIC_API_KEY") == "ant-own"


def test_a_key_added_later_replaces_an_old_one_elsewhere(pair) -> None:
    laptop, desktop = pair
    laptop.secrets.set_backend_only("OPENAI_API_KEY", "sk-old")
    laptop.ledger.refresh(laptop.secrets, laptop.key)
    desktop.ledger.refresh(desktop.secrets, desktop.key)

    # Entered after the desktop's ledger started: a change like any other.
    _edit(desktop, "OPENAI_API_KEY", "sk-new")
    _swap(laptop, desktop)

    assert laptop.value("OPENAI_API_KEY") == "sk-new"


def test_a_stranger_gets_nothing(pair, tmp_path) -> None:
    laptop, _ = pair
    laptop.secrets.set_backend_only("OPENAI_API_KEY", "sk")
    stranger = Computer(tmp_path, "stranger")
    stranger.store.create("Mallory", "Box")
    request, _ = build_request(stranger.store, stranger.ledger, stranger.secrets)

    with pytest.raises(KeyShareError):
        answer(laptop.store, laptop.ledger, laptop.secrets, request)


def test_a_limited_device_gets_nothing(pair) -> None:
    laptop, desktop = pair
    laptop.store.set_preset(desktop.key, "chat")
    request, _ = build_request(desktop.store, desktop.ledger, desktop.secrets)

    with pytest.raises(KeyShareError):
        answer(laptop.store, laptop.ledger, laptop.secrets, request)


def test_a_forged_request_or_reply_is_refused(pair) -> None:
    laptop, desktop = pair
    laptop.secrets.set_backend_only("OPENAI_API_KEY", "sk-plaintext-marker")
    request, ephemeral = build_request(desktop.store, desktop.ledger, desktop.secrets)
    forged = {**request, "manifest": {"OPENAI_API_KEY": [9, "x", False, False]}}
    with pytest.raises(KeyShareError):
        answer(laptop.store, laptop.ledger, laptop.secrets, forged)

    reply = answer(laptop.store, laptop.ledger, laptop.secrets, request)
    assert "sk-plaintext-marker" not in str(reply.get("ciphertext"))
    tampered = {**reply, "nonce": "00" * 12}
    with pytest.raises(KeyShareError):
        open_reply(desktop.store, ephemeral, laptop.key, tampered)
    with pytest.raises(KeyShareError):
        open_reply(desktop.store, ephemeral, desktop.key, reply)


async def test_keys_travel_after_a_roster_swap(pair, monkeypatch) -> None:
    laptop, desktop = pair
    laptop.secrets.set_backend_only("DEEPSEEK_API_KEY", "ds-laptop")
    monkeypatch.setattr(identity_routes, "get_identity_store", lambda: laptop.store)
    monkeypatch.setattr(secrets_module, "get_secret_manager", lambda: laptop.secrets)
    monkeypatch.setattr(ledger_module, "get_key_ledger", lambda: laptop.ledger)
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
        args = (desktop.store, desktop.ledger, desktop.secrets, "http://laptop")
        added = await exchange_keys(client, *args, laptop.key)
        again = await exchange_keys(client, *args, laptop.key)

    assert [c.name for c in added] == ["DEEPSEEK_API_KEY"]
    assert again == []
    assert desktop.value("DEEPSEEK_API_KEY") == "ds-laptop"


def _relay_round(box: dict, *computers: Computer) -> dict:
    for computer in computers:
        box, _ = update_box(computer.store, computer.ledger, computer.secrets, box)
    return box


def test_keys_travel_through_the_relay_box(pair) -> None:
    laptop, desktop = pair
    laptop.secrets.set_backend_only("OPENAI_API_KEY", "sk-laptop")

    box = _relay_round({}, laptop, desktop, laptop)
    # Only the laptop's offer to the desktop holds the key, sealed.
    assert "sk-laptop" not in str(box)
    assert desktop.key in box["offers"]
    box = _relay_round(box, desktop)
    assert desktop.value("OPENAI_API_KEY") == "sk-laptop"
    assert box["offers"] == {}

    _edit(desktop, "OPENAI_API_KEY", None)
    box = _relay_round(box, desktop, laptop)
    assert laptop.value("OPENAI_API_KEY") is None


def test_the_relay_box_ignores_strangers_and_tampering(pair, tmp_path) -> None:
    laptop, desktop = pair
    laptop.secrets.set_backend_only("OPENAI_API_KEY", "sk-laptop")
    stranger = Computer(tmp_path, "stranger")
    stranger.store.create("Mallory", "Box")

    box = _relay_round({}, laptop, stranger, desktop, laptop)
    # The stranger is dropped and gets no offer.
    assert stranger.key not in box["devices"]
    assert stranger.key not in box["offers"]

    offer = box["offers"][desktop.key][laptop.key]
    offer["covers"] = [["OPENAI_API_KEY", 1, "x", False]]
    box = _relay_round(box, desktop)
    assert desktop.value("OPENAI_API_KEY") is None


def test_a_limited_device_in_the_box_gets_no_offer(pair, tmp_path) -> None:
    laptop, desktop = pair
    laptop.secrets.set_backend_only("OPENAI_API_KEY", "sk-laptop")
    box = _relay_round({}, desktop)
    laptop.store.set_preset(desktop.key, "chat")

    box = _relay_round(box, laptop)
    assert box["offers"] == {}
    assert desktop.key not in box["devices"]


def _without(data: dict, *names: str) -> dict:
    return {k: v for k, v in data.items() if k not in names}


def test_direct_exchange_is_hybrid_and_older_computers_still_work(pair) -> None:
    laptop, desktop = pair
    laptop.secrets.set_backend_only("OPENAI_API_KEY", "sk-laptop")
    request, ephemeral = build_request(desktop.store, desktop.ledger, desktop.secrets)
    reply = answer(laptop.store, laptop.ledger, laptop.secrets, request)
    assert "kem_ct" in reply
    assert open_reply(desktop.store, ephemeral, laptop.key, reply)

    # A computer on an older version sends no ML-KEM key and gets X25519 alone.
    old_request = _without(request, "kem", "kem_sig")
    old_reply = answer(laptop.store, laptop.ledger, laptop.secrets, old_request)
    assert "kem_ct" not in old_reply
    assert open_reply(desktop.store, ephemeral, laptop.key, old_reply)


def test_hybrid_parts_cannot_be_stripped_or_swapped(pair) -> None:
    laptop, desktop = pair
    laptop.secrets.set_backend_only("OPENAI_API_KEY", "sk-laptop")
    request, ephemeral = build_request(desktop.store, desktop.ledger, desktop.secrets)
    reply = answer(laptop.store, laptop.ledger, laptop.secrets, request)
    with pytest.raises(KeyShareError):
        open_reply(desktop.store, ephemeral, laptop.key, _without(reply, "kem_ct"))

    other, _ = build_request(desktop.store, desktop.ledger, desktop.secrets)
    with pytest.raises(KeyShareError):
        answer(
            laptop.store,
            laptop.ledger,
            laptop.secrets,
            {**request, "kem": other["kem"]},
        )
    with pytest.raises(KeyShareError):
        answer(laptop.store, laptop.ledger, laptop.secrets, {**request, "kem": "AA"})


def test_relay_offers_are_hybrid_for_computers_that_publish_ml_kem(pair) -> None:
    laptop, desktop = pair
    laptop.secrets.set_backend_only("OPENAI_API_KEY", "sk-laptop")
    box = _relay_round({}, laptop, desktop, laptop)
    assert "kem" in box["devices"][desktop.key]
    assert "kem_ct" in box["offers"][desktop.key][laptop.key]
    _relay_round(box, desktop)
    assert desktop.value("OPENAI_API_KEY") == "sk-laptop"


def test_relay_offers_to_an_older_computer_use_x25519_alone(pair) -> None:
    laptop, desktop = pair
    laptop.secrets.set_backend_only("OPENAI_API_KEY", "sk-laptop")
    box = _relay_round({}, laptop, desktop)
    box["devices"][desktop.key] = _without(
        box["devices"][desktop.key], "kem", "kem_sig"
    )
    box = _relay_round(box, laptop)
    offer = box["offers"][desktop.key][laptop.key]
    assert "kem_ct" not in offer
    assert key_share.open_offer(desktop.store, laptop.key, offer)

    # Stripping the ML-KEM part from a hybrid offer breaks its signature.
    hybrid_offer = key_share.seal_offer(
        laptop.store,
        desktop.key,
        bytes.fromhex(box["devices"][desktop.key]["enc"]),
        {"X": {"v": 1, "by": "x", "value": "y"}},
        key_share._kem_key(desktop.store).public_key().public_bytes_raw(),
    )
    assert key_share.open_offer(desktop.store, laptop.key, hybrid_offer)
    with pytest.raises(KeyShareError):
        key_share.open_offer(
            desktop.store, laptop.key, _without(hybrid_offer, "kem_ct")
        )


def test_each_computer_knows_which_keys_another_holds(pair) -> None:
    laptop, desktop = pair
    laptop.secrets.set_backend_only("OPENAI_API_KEY", "sk-laptop")
    laptop.secrets.set_backend_only("ANTHROPIC_API_KEY", "ant-laptop")
    laptop.ledger.set_local_only(laptop.secrets, "ANTHROPIC_API_KEY", True)
    assert laptop.ledger.held_by(laptop.secrets, laptop.key, desktop.key) == []

    _swap(desktop, laptop)
    assert laptop.ledger.held_by(laptop.secrets, laptop.key, desktop.key) == [
        "OPENAI_API_KEY"
    ]
    # A new key here is no longer the one the desktop holds.
    _edit(laptop, "OPENAI_API_KEY", "sk-rotated")
    assert laptop.ledger.held_by(laptop.secrets, laptop.key, desktop.key) == []


def test_the_relay_box_tells_which_keys_another_holds(pair) -> None:
    laptop, desktop = pair
    laptop.secrets.set_backend_only("OPENAI_API_KEY", "sk-laptop")
    box = _relay_round({}, laptop, desktop, laptop)
    box = _relay_round(box, desktop)
    assert desktop.ledger.held_by(desktop.secrets, desktop.key, laptop.key) == [
        "OPENAI_API_KEY"
    ]
    _relay_round(box, laptop)
    assert laptop.ledger.held_by(laptop.secrets, laptop.key, desktop.key) == [
        "OPENAI_API_KEY"
    ]
