import asyncio

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from starlette.applications import Starlette
from starlette.routing import Route

from suzent.identity import link, mailbox
from suzent.identity.device import DeviceIdentity
from suzent.identity.link import AddDevice, JoinIdentity
from suzent.identity.mailbox import MailboxStore, Slot
from suzent.identity.pairing import Code, PairingError
from suzent.identity.store import IdentityStore
from suzent.routes.identity_routes import _identity_json


def _store(tmp_path, name: str) -> IdentityStore:
    return IdentityStore(DeviceIdentity(Ed25519PrivateKey.generate()), tmp_path / name)


@pytest.fixture
def boxes(monkeypatch) -> MailboxStore:
    store = MailboxStore()
    monkeypatch.setattr(mailbox, "get_mailbox_store", lambda: store)
    monkeypatch.setattr(link, "POLL_INTERVAL", 0.01)
    return store


def _client() -> httpx.AsyncClient:
    app = Starlette(
        routes=[
            Route(
                "/pair/{mailbox_id}/{slot}", mailbox.pair_slot, methods=["GET", "POST"]
            )
        ]
    )
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://laptop"
    )


async def _until(run, *statuses: str) -> None:
    for _ in range(500):
        if run.status in statuses:
            return
        await asyncio.sleep(0.01)
    raise AssertionError(f"stuck at {run.status}: {run.error}")


async def _bases() -> list[str]:
    return ["http://nowhere.invalid/pair", "http://laptop/pair"]


async def test_add_and_join_share_one_roster(tmp_path, boxes) -> None:
    laptop, desktop = _store(tmp_path, "a.json"), _store(tmp_path, "b.json")
    laptop.create("Suzy", "Laptop")

    adding = AddDevice(laptop, boxes)
    joining = JoinIdentity(
        desktop, Code.parse(adding.state()["code"]), _bases, _client(), "Desktop"
    )
    await _until(adding, "confirm")
    await _until(joining, "confirm")
    assert adding.state()["confirmation"] == joining.state()["confirmation"]
    assert adding.state()["device_label"] == "Desktop"

    joining.confirm(True)
    adding.approve("Office desktop", "chat")
    await _until(adding, "done")
    await _until(joining, "done")

    roster = desktop.roster().body
    assert roster == laptop.roster().body
    shown = {
        d["name"]: d
        for d in _identity_json(roster, desktop.device.public_hex)["devices"]
    }
    assert shown["Laptop"]["first"] and shown["Laptop"]["added_by"] is None
    assert shown["Office desktop"]["added_by"] == laptop.device.public_hex
    assert not shown["Office desktop"]["first"]
    member = roster.device(desktop.device.public_hex)
    assert (member.name, member.preset, member.can_link) == (
        "Office desktop",
        "chat",
        False,
    )


async def test_reject_on_either_side_applies_nothing(tmp_path, boxes) -> None:
    laptop, desktop = _store(tmp_path, "a.json"), _store(tmp_path, "b.json")
    laptop.create("Suzy")
    adding = AddDevice(laptop, boxes)
    joining = JoinIdentity(
        desktop, Code.parse(adding.state()["code"]), _bases, _client()
    )
    await _until(joining, "confirm")
    joining.confirm(False)
    await _until(joining, "failed")
    adding.reject()
    await _until(adding, "failed")
    assert desktop.roster() is None
    assert len(laptop.roster().body.devices) == 1


async def test_wrong_code_never_finds_the_mailbox(tmp_path, boxes) -> None:
    laptop, desktop = _store(tmp_path, "a.json"), _store(tmp_path, "b.json")
    laptop.create("Suzy")
    adding = AddDevice(laptop, boxes)
    joining = JoinIdentity(desktop, Code.generate(), _bases, _client())
    await asyncio.sleep(0.2)
    assert (adding.status, joining.status) == ("waiting", "waiting")
    adding.cancel()
    joining.cancel()


def test_only_linking_devices_can_add_and_joined_devices_cannot_join(tmp_path):
    with pytest.raises(PairingError):
        AddDevice(_store(tmp_path, "none.json"), MailboxStore())
    member = _store(tmp_path, "m.json")
    member.create("Suzy")
    with pytest.raises(PairingError):
        JoinIdentity(member, Code.generate(), _bases)


def test_mailbox_slots_are_write_once_and_bounded() -> None:
    store = MailboxStore()
    box = "ab" * 32
    store.put(box, Slot.OFFER, b"first")
    with pytest.raises(mailbox.SlotTaken):
        store.put(box, Slot.OFFER, b"second")
    assert store.get(box, Slot.OFFER) == b"first"
    assert all(store.allow("10.0.0.1") for _ in range(mailbox.RATE_MAX))
    assert not store.allow("10.0.0.1")
    assert MailboxStore(ttl=0).get(box, Slot.OFFER) is None


async def test_mailbox_route_rejects_bad_requests() -> None:
    async with _client() as client:
        assert (await client.get("/pair/zz/offer")).status_code == 400
        assert (await client.get(f"/pair/{'ab' * 32}/other")).status_code == 404
        big = b"x" * (mailbox.MAX_SLOT + 1)
        assert (
            await client.post(f"/pair/{'cd' * 32}/offer", content=big)
        ).status_code == 413
