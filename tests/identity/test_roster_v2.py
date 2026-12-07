"""Version 2 (post-quantum hybrid) rosters in the identity store."""

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from suzent.identity.device import DeviceIdentity
from suzent.identity.roster import RosterError, SignedRoster, verify_roster
from suzent.identity.store import IdentityStore, UpgradeBlocked, check_pq_announcement


def _store(tmp_path, name: str) -> IdentityStore:
    return IdentityStore(DeviceIdentity(Ed25519PrivateKey.generate()), tmp_path / name)


def _pair(tmp_path) -> tuple[IdentityStore, IdentityStore, str]:
    laptop, desktop = _store(tmp_path, "laptop.json"), _store(tmp_path, "desktop.json")
    phrase = laptop.create("Suzy", "Laptop").phrase
    desktop.accept(
        laptop.link(
            desktop.device.public_hex,
            "Desktop",
            pq_announcement=desktop.pq_announcement(),
        )
    )
    return laptop, desktop, phrase


def test_device_pq_key_is_stable_and_announced(tmp_path) -> None:
    key = Ed25519PrivateKey.generate()
    first, again = DeviceIdentity(key), DeviceIdentity(key)
    assert first.pq_public == again.pq_public
    store = IdentityStore(first, tmp_path / "s.json")
    announcement = store.pq_announcement()
    assert check_pq_announcement(first.public_hex, announcement) == first.pq_public
    other = DeviceIdentity(Ed25519PrivateKey.generate())
    with pytest.raises(RosterError):
        check_pq_announcement(other.public_hex, announcement)
    with pytest.raises(RosterError):
        check_pq_announcement(
            first.public_hex, {**announcement, "pq_key": other.pq_public}
        )


def test_create_post_quantum(tmp_path) -> None:
    store = _store(tmp_path, "s.json")
    user = store.create("Suzy", "Laptop", post_quantum=True)
    signed = store.roster()
    assert signed.body.is_v2 and signed.pq_sig
    assert signed.body.user_pq_key == user.pq_public
    assert signed.body.devices[0].pq_key == store.device.pq_public
    copy = store.compat_roster()
    assert copy is not None and not copy.body.is_v2
    assert copy.body == signed.body.classical()
    assert "pq_sig" not in copy.model_dump(mode="json")
    assert "user_pq_key" not in copy.model_dump(mode="json")["body"]


def test_upgrade_relinks_every_device_from_the_phrase(tmp_path) -> None:
    laptop, desktop, phrase = _pair(tmp_path)
    phone = DeviceIdentity(Ed25519PrivateKey.generate())
    desktop.accept(
        laptop.link(phone.public_hex, "Old iPhone", preset="chat", can_link=False)
    )
    before = laptop.roster().body

    with pytest.raises(RosterError, match="different identity"):
        laptop.upgrade(_store(tmp_path, "x.json").create("Other").phrase)
    signed = laptop.upgrade(phrase)
    body = signed.body
    assert body.is_v2 and body.version == before.version + 1
    assert body.device(laptop.device.public_hex).pq_key == laptop.device.pq_public
    assert body.device(desktop.device.public_hex).pq_key == desktop.device.pq_public
    # The phone announced no ML-DSA key: it stays, classical-only.
    assert body.device(phone.public_hex).pq_key is None
    assert all(len(d.chain) == 1 for d in body.devices)
    with pytest.raises(RosterError, match="already"):
        laptop.upgrade(phrase)

    # The desktop takes the upgrade, and can change the v2 roster itself.
    assert desktop.receive(signed, laptop.compat_roster()) == "adopted"
    assert desktop.roster().body.is_v2
    assert desktop.compat_roster() is not None
    renamed = desktop.set_profile(name="Suzy C")
    assert renamed.body.is_v2 and renamed.pq_sig
    assert laptop.receive(renamed) in ("adopted", "merged")


def test_upgrade_waits_for_devices_that_link(tmp_path) -> None:
    laptop = _store(tmp_path, "laptop.json")
    phrase = laptop.create("Suzy", "Laptop").phrase
    old = DeviceIdentity(Ed25519PrivateKey.generate())
    laptop.link(old.public_hex, "Old desktop")
    with pytest.raises(UpgradeBlocked) as blocked:
        laptop.upgrade(phrase)
    assert blocked.value.names == ["Old desktop"]


def test_v1_rosters_are_refused_after_v2(tmp_path) -> None:
    laptop, desktop, phrase = _pair(tmp_path)
    v1_change = desktop.set_profile(name="Before")
    laptop.receive(v1_change)
    laptop.upgrade(phrase)
    # A device still on version 1 sends its newer version 1 roster: kept out.
    stale = desktop.set_profile(name="Stale")
    assert laptop.receive(stale) == "kept"
    assert laptop.roster().body.is_v2
    assert laptop.roster().body.profile.name == "Before"


def test_linking_into_a_v2_roster(tmp_path) -> None:
    laptop = _store(tmp_path, "laptop.json")
    laptop.create("Suzy", "Laptop", post_quantum=True)
    desktop = _store(tmp_path, "desktop.json")
    signed = laptop.link(
        desktop.device.public_hex, "Desktop", pq_announcement=desktop.pq_announcement()
    )
    member = signed.body.device(desktop.device.public_hex)
    assert member.pq_key == desktop.device.pq_public and member.can_link
    desktop.accept(signed, laptop.compat_roster())
    assert desktop.compat_roster() is not None

    # Without an announced key a device may join, but not link others.
    old = DeviceIdentity(Ed25519PrivateKey.generate())
    signed = desktop.link(old.public_hex, "Old laptop")
    member = signed.body.device(old.public_hex)
    assert member.pq_key is None and not member.can_link
    verify_roster(signed, None)


def test_old_readers_still_parse_the_copy(tmp_path) -> None:
    store = _store(tmp_path, "s.json")
    store.create("Suzy", "Laptop", post_quantum=True)
    raw = store.compat_roster().model_dump_json()
    # What a version 1 Suzent does with it: strict parse, then verify.
    parsed = SignedRoster.model_validate_json(raw)
    assert parsed.pq_sig is None and parsed.body.user_pq_key is None
    verify_roster(parsed, None)


def test_a_roster_taken_without_its_copy_gains_it_later(tmp_path) -> None:
    laptop, desktop, phrase = _pair(tmp_path)
    signed = laptop.upgrade(phrase)
    assert desktop.receive(signed) == "adopted"
    assert desktop.compat_roster() is None
    assert desktop.receive(signed, laptop.compat_roster()) == "same"
    assert desktop.compat_roster().body == signed.body.classical()
