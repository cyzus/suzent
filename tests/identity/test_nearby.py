import asyncio

import pytest

from suzent.identity.link import AddDevice, JoinIdentity, LinkManager
from suzent.identity.nearby import JoinAnnouncer, Joiner, _joiner, unique
from suzent.identity.pairing import Code, PairingError, Session, commitment
from suzent.identity.store import IdentityStore

from suzent.identity import link, mailbox
from suzent.identity.mailbox import MailboxStore

from .test_link import _bases, _client, _store, _until


@pytest.fixture
def boxes(monkeypatch) -> MailboxStore:
    store = MailboxStore()
    monkeypatch.setattr(mailbox, "get_mailbox_store", lambda: store)
    monkeypatch.setattr(link, "POLL_INTERVAL", 0.01)
    return store


class _Announcer:
    def __init__(
        self, name: str, code: Code, commit: str, kem_commit: str | None = None
    ) -> None:
        self.joiner = Joiner(
            name=name, code=code.bytes.hex(), commit=commit, kem_commit=kem_commit
        )
        self.started = self.stopped = False

    def start(self) -> None:
        self.started = True

    def stop(self) -> None:
        self.stopped = True


def _waiting(tmp_path, name: str = "b.json") -> tuple[IdentityStore, JoinIdentity]:
    desktop = _store(tmp_path, name)
    joining = JoinIdentity(desktop, None, _bases, _client(), "Desktop", _Announcer)
    return desktop, joining


async def _announced(joining: JoinIdentity) -> Joiner:
    await _until_started(joining)
    return joining._announcer.joiner


async def _until_started(joining: JoinIdentity) -> None:
    for _ in range(100):
        if joining._announcer.started:
            return
        await asyncio.sleep(0.01)
    raise AssertionError("never announced")


async def test_pick_a_nearby_computer_and_confirm_on_both(tmp_path, boxes) -> None:
    laptop = _store(tmp_path, "a.json")
    laptop.create("Suzy", "Laptop")
    desktop, joining = _waiting(tmp_path)
    joiner = await _announced(joining)
    assert joiner.name == "Desktop"

    adding = AddDevice(laptop, boxes, nearby=joiner)
    assert adding.state()["code"] is None
    await _until(adding, "confirm")
    await _until(joining, "confirm")
    assert adding.state()["confirmation"] == joining.state()["confirmation"]

    adding.approve("Desktop", "full")
    await asyncio.sleep(0.1)
    # Picked by someone on the network: it waits for the user here too.
    assert joining.status == "confirm" and desktop.roster() is None
    joining.confirm(True)
    await _until(joining, "done")
    assert desktop.roster().body == laptop.roster().body
    assert joining._announcer.stopped


async def test_a_declined_pick_joins_nothing(tmp_path, boxes) -> None:
    laptop = _store(tmp_path, "a.json")
    laptop.create("Suzy")
    desktop, joining = _waiting(tmp_path)
    adding = AddDevice(laptop, boxes, nearby=await _announced(joining))
    await _until(joining, "confirm")
    await _until(adding, "confirm")
    adding.approve("Desktop", "full")
    await asyncio.sleep(0.05)
    joining.confirm(False)
    await _until(joining, "failed")
    assert desktop.roster() is None


async def test_an_offer_without_the_announced_key_is_refused(tmp_path, boxes) -> None:
    laptop = _store(tmp_path, "a.json")
    laptop.create("Suzy")
    desktop, joining = _waiting(tmp_path)
    real = await _announced(joining)
    # Someone else answers with a key the announcement did not commit to.
    forged = Joiner(
        name=real.name,
        code=real.code,
        commit=commitment(Session(Code.from_hex(real.code)).public),
    )
    adding = AddDevice(laptop, boxes, nearby=forged)
    await _until(adding, "failed")
    assert "instead of the one you picked" in adding.error
    assert len(laptop.roster().body.devices) == 1
    joining.cancel()


async def test_an_offer_stripped_of_its_ml_kem_key_is_refused(
    tmp_path, boxes, monkeypatch
) -> None:
    laptop = _store(tmp_path, "a.json")
    laptop.create("Suzy")
    desktop, joining = _waiting(tmp_path)
    real = await _announced(joining)
    assert real.kem_commit
    # Someone on the network knows the public code, so they can reseal the
    # offer without the ML-KEM key; the announcement still commits to it.
    seal = Code.seal_offer

    def stripped(code: Code, offer):
        return seal(code, offer.model_copy(update={"kem": None, "kem_proof": None}))

    monkeypatch.setattr(Code, "seal_offer", stripped)
    adding = AddDevice(laptop, boxes, nearby=real)
    await _until(adding, "failed")
    assert "instead of the one you picked" in adding.error
    assert len(laptop.roster().body.devices) == 1
    joining.cancel()


def test_a_copy_without_the_ml_kem_commitment_does_not_win() -> None:
    code = Code.generate().bytes.hex()
    full = Joiner("Desktop", code, "ab" * 32, "cd" * 32)
    copy = Joiner("Desktop", code, "ab" * 32)
    assert unique([full, copy]) == [full]
    assert unique([copy, full]) == [full]


async def test_the_list_shows_the_number_and_picking_approves(
    tmp_path, boxes, monkeypatch
) -> None:
    laptop = _store(tmp_path, "a.json")
    laptop.create("Suzy", "Laptop")
    monkeypatch.setattr(link, "get_identity_store", lambda: laptop)
    monkeypatch.setattr(link, "get_mailbox_store", lambda: boxes)
    desktop, joining = _waiting(tmp_path)
    joiner = await _announced(joining)
    manager = LinkManager()

    ((_, run),) = manager.seen_nearby([joiner])
    await _until(run, "confirm")
    await _until(joining, "confirm")
    ((_, again),) = manager.seen_nearby([joiner])
    assert again is run
    assert run.state()["confirmation"] == joining.state()["confirmation"]
    assert desktop.roster() is None and len(laptop.roster().body.devices) == 1

    picked = manager.start_add(nearby_id=joiner.id)
    assert picked is run and manager.adding is run
    picked.approve("", "full")
    joining.confirm(True)
    await _until(joining, "done")
    member = laptop.roster().body.device(desktop.device.public_hex)
    assert member.name == "Desktop"


def test_only_listed_computers_can_be_picked(tmp_path) -> None:
    manager = LinkManager()
    with pytest.raises(PairingError):
        manager.start_add(nearby_id="0" * 64)


def test_announcements_are_parsed_strictly() -> None:
    code = Code.generate().bytes.hex()
    good = {
        b"v": b"1",
        b"name": b"Desktop",
        b"code": code.encode(),
        b"commit": b"ab" * 32,
    }
    assert _joiner(good) == Joiner("Desktop", code, "ab" * 32)
    assert _joiner({**good, b"kem": b"CD" * 32}) == Joiner(
        "Desktop", code, "ab" * 32, "cd" * 32
    )
    assert _joiner({**good, b"kem": b"cd"}) is None
    assert _joiner({**good, b"v": b"2"}) is None
    assert _joiner({**good, b"code": b"zz" * 8}) is None
    assert _joiner({**good, b"name": b""}) is None
    assert _joiner({**good, b"commit": b"ab"}) is None
    assert _joiner({**good, b"name": b"\xff"}) is None


def test_a_stop_during_start_still_withdraws_the_announcement(monkeypatch) -> None:
    announcer = JoinAnnouncer("Desktop", Code.generate(), "ab" * 32)
    calls: list[str] = []
    monkeypatch.setattr(announcer, "_register", lambda: calls.append("register"))
    monkeypatch.setattr(announcer, "_unregister", lambda: calls.append("unregister"))
    announcer.stop()
    announcer.start()
    assert calls == ["unregister"]


async def test_the_public_pairing_server_is_used_only_when_turned_on(
    tmp_path, boxes, monkeypatch
) -> None:
    monkeypatch.setenv("SUZENT_PUBLIC_MAILBOX", "http://127.0.0.1:9/pair")
    laptop = _store(tmp_path, "a.json")
    laptop.create("Suzy", "Laptop")
    plain = AddDevice(laptop, boxes)
    assert plain.state()["public_mailbox"] is None
    plain.cancel()
    public = AddDevice(laptop, boxes, public=True)
    assert public.state()["public_mailbox"] == "http://127.0.0.1:9/pair"
    public.cancel()


def test_the_public_pairing_server_is_tried_over_https_first(monkeypatch) -> None:
    monkeypatch.delenv("SUZENT_PUBLIC_MAILBOX")
    assert link.public_mailboxes() == [
        "https://relay.enoxian.com/pair",
        "http://relay.enoxian.com:36521/pair",
    ]
    monkeypatch.setenv("SUZENT_PUBLIC_MAILBOX", "off")
    assert link.public_mailboxes() == []
