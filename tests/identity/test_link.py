import asyncio

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from suzent.identity import device as device_module
from suzent.identity import link, mailbox
from suzent.identity import store as store_module
from suzent.identity.device import DeviceIdentity, renew_device_identity
from suzent.identity.link import AddDevice, JoinIdentity
from suzent.identity.mailbox import MailboxStore, Slot
from suzent.identity.pairing import Code, PairingError
from suzent.identity.roster import RosterError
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

    adding.approve("Office desktop", "chat")
    await _until(adding, "done")
    await _until(joining, "done")
    # The reply went out with ML-KEM mixed in.
    assert adding._agreed.hybrid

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


@pytest.mark.parametrize("post_quantum", [False, True])
async def test_joining_brings_the_ml_dsa_key(tmp_path, boxes, post_quantum) -> None:
    laptop, desktop = _store(tmp_path, "a.json"), _store(tmp_path, "b.json")
    laptop.create("Suzy", "Laptop", post_quantum=post_quantum)
    adding = AddDevice(laptop, boxes)
    joining = JoinIdentity(
        desktop, Code.parse(adding.state()["code"]), _bases, _client(), "Desktop"
    )
    await _until(adding, "confirm")
    adding.approve("Desktop", "full")
    await _until(joining, "done")

    me = desktop.device.public_hex
    assert laptop.pq_keys()[me] == desktop.device.pq_public
    signed = desktop.roster()
    assert signed.body == laptop.roster().body
    assert signed.body.is_v2 == post_quantum
    if post_quantum:
        member = signed.body.device(me)
        assert member.pq_key == desktop.device.pq_public and member.can_link
        assert desktop.compat_roster().body == signed.body.classical()


def _relay(key: str, flaky_replies: int = 0) -> httpx.AsyncClient:
    """A stand-in for suzent-relay's /pair: hello and reply need the key."""
    slots: dict[str, bytes] = {}
    failures = {"reply": flaky_replies}

    async def slot(request: Request) -> Response:
        name = f"{request.path_params['mailbox_id']}/{request.path_params['slot']}"
        if request.method == "POST" and failures.get(request.path_params["slot"]):
            failures[request.path_params["slot"]] -= 1
            return Response(status_code=503)
        if request.method == "GET":
            return Response(slots[name]) if name in slots else Response(status_code=404)
        if request.path_params["slot"] != "offer":
            if request.headers.get("authorization") != f"Bearer {key}":
                return Response(status_code=401)
        if name in slots:
            return Response(status_code=409)
        slots[name] = await request.body()
        return Response(status_code=201)

    app = Starlette(
        routes=[Route("/pair/{mailbox_id}/{slot}", slot, methods=["GET", "POST"])]
    )
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://relay"
    )


@pytest.mark.parametrize("flaky_replies", [0, 3])
async def test_add_and_join_through_the_relay(tmp_path, boxes, flaky_replies) -> None:
    laptop, desktop = _store(tmp_path, "a.json"), _store(tmp_path, "b.json")
    laptop.create("Suzy", "Laptop")
    relay = _relay("secret", flaky_replies)

    async def only_relay() -> list[str]:
        return ["http://relay/pair"]

    adding = AddDevice(laptop, boxes, ("http://relay/pair", "secret"), relay)
    joining = JoinIdentity(
        desktop, Code.parse(adding.state()["code"]), only_relay, relay, "Desktop"
    )
    await _until(adding, "confirm")
    assert adding.state()["relay_status"] == "ready"
    await _until(joining, "confirm")
    adding.approve("Desktop", "full")
    await _until(joining, "done")
    assert desktop.roster().body == laptop.roster().body


async def test_a_refused_relay_leaves_pairing_nearby_working(tmp_path, boxes) -> None:
    laptop = _store(tmp_path, "a.json")
    laptop.create("Suzy")
    adding = AddDevice(laptop, boxes, ("http://relay/pair", "wrong"), _relay("secret"))
    for _ in range(100):
        if adding.relay_status != "opening":
            break
        await asyncio.sleep(0.01)
    state = adding.state()
    assert (state["status"], state["relay_status"], state["relay"]) == (
        "waiting",
        "failed",
        None,
    )
    assert state["relay_error"] == "key"
    adding.cancel()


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


async def test_a_removed_device_joins_again_with_a_new_key(tmp_path, boxes) -> None:
    laptop, desktop = _store(tmp_path, "a.json"), _store(tmp_path, "b.json")
    laptop.create("Suzy", "Laptop")
    old_key = desktop.device.public_hex
    laptop.link(old_key, "Desktop", "chat", can_link=False)
    laptop.revoke(old_key)

    adding = AddDevice(laptop, boxes)
    joining = JoinIdentity(
        desktop, Code.parse(adding.state()["code"]), _bases, _client()
    )
    await _until(adding, "failed")
    assert "removed before" in adding.state()["error"]
    joining.cancel()

    desktop.renew_device_key()
    assert desktop.device.public_hex != old_key
    adding = AddDevice(laptop, boxes)
    joining = JoinIdentity(
        desktop, Code.parse(adding.state()["code"]), _bases, _client()
    )
    await _until(adding, "confirm")
    adding.approve("Desktop", "chat")
    await _until(joining, "done")
    assert desktop.roster().body.device(desktop.device.public_hex) is not None


def test_a_scratch_store_never_replaces_this_computers_key(
    tmp_path, monkeypatch
) -> None:
    def touched() -> None:
        raise AssertionError("the secret store was used")

    monkeypatch.setattr(device_module, "get_secret_manager", touched)
    monkeypatch.setattr(device_module, "PUBLIC_RECORD", tmp_path / "device_key.pub")
    scratch = _store(tmp_path, "s.json")
    old_key = scratch.device.public_hex

    scratch.renew_device_key()

    assert scratch.device.public_hex != old_key
    assert not (tmp_path / "device_key.pub").exists()


def test_this_computers_store_renews_the_stored_key(monkeypatch) -> None:
    monkeypatch.setattr(store_module, "_store", None)
    monkeypatch.setattr(
        store_module,
        "get_device_identity",
        lambda: DeviceIdentity(Ed25519PrivateKey.generate()),
    )

    assert store_module.get_identity_store()._renew is renew_device_identity


def test_a_device_in_an_identity_keeps_its_key(tmp_path) -> None:
    member = _store(tmp_path, "m.json")
    member.create("Suzy")
    with pytest.raises(RosterError):
        member.renew_device_key()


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
