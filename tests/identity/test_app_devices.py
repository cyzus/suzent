import json

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pydantic import ValidationError

from suzent.identity import keys
from suzent.identity.peer_access import PeerAccessError, answer, build_request
from suzent.identity.roster import RosterDevice, SignedRoster, verify_roster
from suzent.identity.store import ROSTER_FEATURES, UpdateNeeded
from suzent.nodes.device_store import DeviceTokenStore

from .test_link import _store


def _app_key() -> str:
    return keys.encode_public_key(Ed25519PrivateKey.generate().public_key())


def _device(**fields) -> dict:
    return {
        "device_key": _app_key(),
        "name": "mac · enoxian",
        "preset": "read",
        "can_link": False,
        "chain": [],
        "added_at": 1.0,
        **fields,
    }


def test_an_app_device_is_read_only_and_cannot_link() -> None:
    assert RosterDevice.model_validate(_device(app="enoxian")).app == "enoxian"
    for bad in (
        {"preset": "full"},
        {"can_link": True},
        {"platform": "ios"},
        {"app": "Enoxian"},
        {"app": "x" * 33},
    ):
        with pytest.raises(ValidationError):
            RosterDevice.model_validate(_device(app="enoxian") | bad)


def test_only_computers_count_as_computers() -> None:
    assert RosterDevice.model_validate(_device()).is_computer
    assert not RosterDevice.model_validate(_device(app="enoxian")).is_computer
    assert not RosterDevice.model_validate(_device(platform="ios")).is_computer


def test_a_device_without_app_signs_as_before() -> None:
    plain = RosterDevice.model_validate(_device())
    assert "app" not in plain.model_dump()
    assert "app" not in json.loads(plain.model_dump_json())
    assert RosterDevice.model_validate(_device(app="enoxian")).model_dump()["app"] == (
        "enoxian"
    )


@pytest.fixture
def pair(tmp_path):
    laptop, desktop = _store(tmp_path, "a.json"), _store(tmp_path, "b.json")
    laptop.create("Suzy", "Laptop")
    laptop.link(desktop.device.public_hex, "Desktop", "chat", can_link=False)
    desktop.accept(laptop.roster())
    return laptop, desktop


def test_app_devices_wait_until_every_device_reads_them(pair) -> None:
    laptop, desktop = pair
    with pytest.raises(UpdateNeeded) as raised:
        laptop.link_app(_app_key(), "mac · enoxian", "enoxian")
    assert raised.value.names == ["Desktop"]

    laptop.learn_features(desktop.device.public_hex, ["something-else"])
    with pytest.raises(UpdateNeeded):
        laptop.link_app(_app_key(), "mac · enoxian", "enoxian")

    laptop.learn_features(desktop.device.public_hex, list(ROSTER_FEATURES))
    app = _app_key()
    signed = laptop.link_app(app, "mac · enoxian", "enoxian")
    assert desktop.receive(signed) == "adopted"
    assert desktop.roster().body.device(app).app == "enoxian"
    # An app device never blocks the next one.
    laptop.link_app(_app_key(), "other · enoxian", "enoxian")


def test_an_app_device_gets_no_access(pair, tmp_path) -> None:
    laptop, desktop = pair
    laptop.learn_features(desktop.device.public_hex, list(ROSTER_FEATURES))
    app = _store(tmp_path, "app.json")
    laptop.link_app(app.device.public_hex, "mac · enoxian", "enoxian")
    app.accept(laptop.roster())
    tokens = DeviceTokenStore(tmp_path / "tokens.json")

    request, _ = build_request(app, laptop.device.public_hex)
    with pytest.raises(PeerAccessError):
        answer(laptop, tokens, request)


def test_the_public_roster_leaves_out_the_sync_key(pair) -> None:
    laptop, desktop = pair
    public = laptop.public_roster()

    verify_roster(public, None)
    assert public.body.sync_key is None
    assert laptop.roster().body.sync_key is not None
    assert public == laptop.public_roster()
    # Only a device that signs rosters can make one.
    assert desktop.public_roster() is None


def test_a_post_quantum_identity_gives_its_classical_public_roster(tmp_path) -> None:
    store = _store(tmp_path, "pq.json")
    store.create("Suzy", post_quantum=True)
    store.link_app(_app_key(), "mac · enoxian", "enoxian")

    public = SignedRoster.model_validate(store.public_roster().model_dump(mode="json"))

    assert not public.body.is_v2
    assert public.pq_sig is None
    verify_roster(public, None)
