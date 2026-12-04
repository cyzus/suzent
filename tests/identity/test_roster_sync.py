import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from starlette.applications import Starlette
from starlette.routing import Route

from suzent.identity.device import DeviceIdentity
from suzent.identity.roster import RosterError, SignedRoster
from suzent.identity.store import IdentityStore
from suzent.identity.sync import RosterSync
from suzent.routes import identity_routes


def _store(tmp_path, name: str) -> IdentityStore:
    return IdentityStore(DeviceIdentity(Ed25519PrivateKey.generate()), tmp_path / name)


def _key() -> str:
    return DeviceIdentity(Ed25519PrivateKey.generate()).public_hex


@pytest.fixture
def pair(tmp_path) -> tuple[IdentityStore, IdentityStore]:
    laptop, desktop = _store(tmp_path, "a.json"), _store(tmp_path, "b.json")
    laptop.create("Suzy", "Laptop")
    desktop.accept(laptop.link(desktop.device.public_hex, "Desktop"))
    return laptop, desktop


def _names(store: IdentityStore) -> set[str]:
    return {d.name for d in store.roster().body.devices}


def test_a_newer_roster_is_adopted_and_the_same_one_is_ignored(pair) -> None:
    laptop, desktop = pair
    laptop.link(_key(), "Tablet")
    assert desktop.receive(laptop.roster()) == "adopted"
    assert desktop.roster().body == laptop.roster().body
    assert desktop.receive(laptop.roster()) == "same"


def test_a_fork_keeps_both_sides(pair) -> None:
    laptop, desktop = pair
    laptop.link(_key(), "Tablet")
    desktop.link(_key(), "Work PC")
    assert laptop.roster().body.version == desktop.roster().body.version

    assert desktop.receive(laptop.roster()) == "merged"
    assert _names(desktop) == {"Laptop", "Desktop", "Tablet", "Work PC"}
    # The merged roster is newer than both, so the laptop just adopts it.
    assert laptop.receive(desktop.roster()) == "adopted"
    assert laptop.roster().body == desktop.roster().body


def test_an_older_roster_changes_nothing(pair) -> None:
    laptop, desktop = pair
    old = laptop.roster()
    laptop.link(_key(), "Tablet")
    assert laptop.receive(old) == "kept"
    assert "Tablet" in _names(laptop)


def test_a_newer_fork_cannot_drop_what_we_added(pair) -> None:
    laptop, desktop = pair
    desktop.link(_key(), "Work PC")
    laptop.set_profile(name="Suzy C")
    laptop.set_profile(name="Suzy Chi")  # a version ahead of the desktop
    assert desktop.receive(laptop.roster()) == "merged"
    assert "Work PC" in _names(desktop)
    assert desktop.roster().body.profile.name == "Suzy Chi"


def test_a_removal_on_either_side_wins(pair) -> None:
    laptop, desktop = pair
    tablet = _key()
    laptop.link(tablet, "Tablet")
    desktop.receive(laptop.roster())
    laptop.revoke(tablet)
    desktop.set_preset(tablet, "chat")  # edited after, on the other side
    assert desktop.receive(laptop.roster()) == "merged"
    assert "Tablet" not in _names(desktop)


def test_the_removed_device_learns_it(pair) -> None:
    laptop, desktop = pair
    laptop.revoke(desktop.device.public_hex)
    assert desktop.receive(laptop.roster()) == "adopted"
    assert desktop.roster() is None
    assert desktop.removed() is not None
    desktop.dismiss_removed()
    assert desktop.removed() is None


def test_a_device_that_cannot_link_waits_for_one_that_can(tmp_path, pair) -> None:
    laptop, desktop = pair
    phone = _store(tmp_path, "c.json")
    phone.accept(laptop.link(phone.device.public_hex, "Phone", "chat", False))
    desktop.receive(laptop.roster())
    laptop.link(_key(), "Tablet")
    desktop.link(_key(), "Work PC")
    assert phone.receive(laptop.roster()) == "adopted"
    phone_before = phone.roster()
    assert phone.receive(desktop.roster()) == "kept"
    assert phone.roster() == phone_before


def test_other_users_and_removed_signers_are_refused(tmp_path, pair) -> None:
    laptop, desktop = pair
    stranger = _store(tmp_path, "s.json")
    stranger.create("Mallory")
    with pytest.raises(RosterError):
        laptop.receive(stranger.roster())
    stale = desktop.roster()
    desktop.link(_key(), "Sneaky")
    forked = desktop.roster()
    laptop.revoke(desktop.device.public_hex)
    before = laptop.roster()
    assert laptop.receive(forked) == "kept"
    assert laptop.receive(stale) in ("same", "kept")
    assert laptop.roster() == before


def test_a_restricted_device_cannot_raise_its_own_preset(tmp_path, pair) -> None:
    laptop, desktop = pair
    phone = _store(tmp_path, "c.json")
    phone.accept(laptop.link(phone.device.public_hex, "Phone", "chat", False))
    desktop.receive(laptop.roster())
    body = phone.roster().body
    raised = body.next(
        devices=[
            d.model_copy(update={"preset": "full", "can_link": True})
            if d.device_key == phone.device.public_hex
            else d
            for d in body.devices
        ]
    )
    forged = SignedRoster(
        body=raised,
        signer_pubkey_hex=phone.device.public_hex,
        sig=phone.device.sign(raised.signing_message()),
    )
    laptop.link(_key(), "Tablet")  # a fork, so a merge would be tried
    assert laptop.receive(forged) == "kept"
    assert laptop.roster().body.device(phone.device.public_hex).preset == "chat"


def test_a_roster_from_a_device_we_have_not_met_still_spreads(tmp_path, pair) -> None:
    laptop, desktop = pair
    tablet = _store(tmp_path, "t.json")
    tablet.accept(laptop.link(tablet.device.public_hex, "Tablet"))
    tablet.set_profile(name="Suzy Chi")
    # The desktop has never heard of the tablet, so it cannot trust its
    # signature, but the laptop vouches for the roster once it adopts it.
    assert desktop.receive(tablet.roster()) == "kept"
    assert laptop.receive(tablet.roster()) == "adopted"
    assert desktop.receive(laptop.roster()) == "adopted"
    assert desktop.roster().body.profile.name == "Suzy Chi"


def test_listeners_hear_about_changes(pair) -> None:
    laptop, _ = pair
    heard: list[int] = []
    laptop.on_change(lambda: heard.append(1))
    laptop.link(_key(), "Tablet")
    assert heard == [1]


def _serving(store: IdentityStore, monkeypatch) -> httpx.AsyncClient:
    monkeypatch.setattr(identity_routes, "get_identity_store", lambda: store)
    app = Starlette(
        routes=[
            Route("/identity/device", identity_routes.identity_device),
            Route(
                "/identity/roster",
                identity_routes.identity_roster_swap,
                methods=["POST"],
            ),
        ]
    )
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://desktop"
    )


async def _desktop() -> list[str]:
    return ["http://desktop"]


async def test_sync_swaps_rosters_both_ways(pair, monkeypatch) -> None:
    laptop, desktop = pair
    laptop.link(_key(), "Tablet")
    desktop.link(_key(), "Work PC")
    sync = RosterSync(laptop, _desktop, _serving(desktop, monkeypatch))
    assert await sync.sync_once() == 1
    # The desktop merged both sides and sent the result straight back.
    assert laptop.roster().body == desktop.roster().body
    assert _names(laptop) == {"Laptop", "Desktop", "Tablet", "Work PC"}


async def test_a_removed_device_learns_it_even_after_its_own_edits(
    pair, monkeypatch
) -> None:
    laptop, desktop = pair
    desktop.set_profile(name="Suzy Chi")  # now signed by the desktop
    laptop.revoke(desktop.device.public_hex)
    sync = RosterSync(desktop, _desktop, _serving(laptop, monkeypatch))
    assert await sync.sync_once() == 1
    assert desktop.roster() is None
    assert desktop.removed() is not None


async def test_sync_sends_nothing_to_a_device_outside_the_roster(
    tmp_path, pair, monkeypatch
) -> None:
    laptop, _ = pair
    stranger = _store(tmp_path, "s.json")
    stranger.create("Mallory")
    sent: list[str] = []
    real = identity_routes.identity_roster_swap

    async def spy(request):
        sent.append("roster")
        return await real(request)

    monkeypatch.setattr(identity_routes, "identity_roster_swap", spy)
    sync = RosterSync(laptop, _desktop, _serving(stranger, monkeypatch))
    assert await sync.sync_once() == 0
    assert sent == []


async def test_the_swap_route_refuses_a_bad_roster(pair, monkeypatch) -> None:
    _, desktop = pair
    async with _serving(desktop, monkeypatch) as client:
        response = await client.post("/identity/roster", content=b"{}")
        assert response.status_code == 400
        assert (await client.get("/identity/device")).status_code == 400


def test_a_device_that_left_can_be_linked_again(pair) -> None:
    laptop, desktop = pair
    desktop.leave()
    assert desktop.roster() is None
    assert desktop.removed() is None
    # The laptop still lists it; linking it again replaces the old entry.
    relinked = laptop.link(desktop.device.public_hex, "Desktop again", "chat", False)
    assert desktop.accept(relinked) is not None
    entries = [
        d
        for d in laptop.roster().body.devices
        if d.device_key == desktop.device.public_hex
    ]
    assert [(d.name, d.preset) for d in entries] == [("Desktop again", "chat")]


def test_a_device_cannot_link_itself(pair) -> None:
    laptop, _ = pair
    with pytest.raises(RosterError):
        laptop.link(laptop.device.public_hex, "Me")


def _relay_box() -> tuple[httpx.AsyncClient, dict[str, bytes]]:
    """A stand-in for suzent-relay's /roster: needs the key, overwrites."""
    boxes: dict[str, bytes] = {}

    async def box(request):
        from starlette.responses import Response

        if request.headers.get("authorization") != "Bearer k":
            return Response(status_code=401)
        box_id = request.path_params["box_id"]
        if request.method == "GET":
            found = boxes.get(box_id)
            return Response(found) if found else Response(status_code=404)
        boxes[box_id] = await request.body()
        return Response(status_code=201)

    app = Starlette(routes=[Route("/roster/{box_id}", box, methods=["GET", "PUT"])])
    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://relay"
    )
    return client, boxes


async def _nowhere() -> list[str]:
    return []


def _via_relay(store: IdentityStore, client: httpx.AsyncClient) -> RosterSync:
    return RosterSync(
        store, _nowhere, client, relay=lambda: ("http://relay/roster", "k")
    )


async def test_devices_on_different_networks_meet_on_the_relay(pair) -> None:
    laptop, desktop = pair
    client, boxes = _relay_box()
    laptop.link(_key(), "Tablet")
    await _via_relay(laptop, client).sync_once()
    assert len(boxes) == 1
    sealed = next(iter(boxes.values()))
    assert b"Tablet" not in sealed and b"Suzy" not in sealed

    await _via_relay(desktop, client).sync_once()
    assert "Tablet" in _names(desktop)
    assert next(iter(boxes.values())) == sealed  # nothing new to write back


async def test_changes_on_both_sides_merge_through_the_relay(pair) -> None:
    laptop, desktop = pair
    client, _ = _relay_box()
    laptop.link(_key(), "Tablet")
    desktop.link(_key(), "Work PC")
    await _via_relay(laptop, client).sync_once()
    await _via_relay(desktop, client).sync_once()
    await _via_relay(laptop, client).sync_once()
    assert (
        _names(laptop)
        == _names(desktop)
        == {
            "Laptop",
            "Desktop",
            "Tablet",
            "Work PC",
        }
    )


async def test_a_change_from_a_device_one_side_has_not_met_spreads_on_the_relay(
    tmp_path, pair
) -> None:
    laptop, desktop = pair
    phone = _store(tmp_path, "c.json")
    phone.accept(desktop.link(phone.device.public_hex, "Tablet PC"))
    phone.link(_key(), "Work PC")
    client, _ = _relay_box()
    for _ in range(3):
        # The laptop has not heard of the tablet, so it takes the change only
        # once the desktop, which it knows, signs it.
        for store in (phone, desktop, laptop):
            await _via_relay(store, client).sync_once()
    assert (
        _names(laptop)
        == _names(phone)
        == {
            "Laptop",
            "Desktop",
            "Tablet PC",
            "Work PC",
        }
    )


async def test_a_removed_device_learns_it_from_the_relay(pair) -> None:
    laptop, desktop = pair
    client, _ = _relay_box()
    laptop.revoke(desktop.device.public_hex)
    await _via_relay(laptop, client).sync_once()
    await _via_relay(desktop, client).sync_once()
    assert desktop.roster() is None and desktop.removed() is not None


async def test_a_wrong_relay_key_changes_nothing(pair) -> None:
    laptop, _ = pair
    client, boxes = _relay_box()
    sync = RosterSync(
        laptop, _nowhere, client, relay=lambda: ("http://relay/roster", "x")
    )
    await sync.sync_once()
    assert boxes == {}


def test_every_roster_gets_a_sync_key_and_old_ones_still_verify(pair) -> None:
    laptop, _ = pair
    body = laptop.roster().body
    assert body.sync_key and len(body.sync_key) == 64
    legacy = body.model_copy(update={"sync_key": None})
    assert b"sync_key" not in legacy.signing_message()
