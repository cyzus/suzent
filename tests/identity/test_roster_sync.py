import json

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

from suzent.identity.device import DeviceIdentity
from suzent.identity.roster import RosterError, SignedRoster
from suzent.identity.store import IdentityStore, UpgradeBlocked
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


def test_a_roster_from_a_device_the_words_set_up_is_merged(tmp_path) -> None:
    laptop, desktop = _store(tmp_path, "a.json"), _store(tmp_path, "b.json")
    phrase = laptop.create("Suzy", "Laptop").phrase
    desktop.accept(laptop.link(desktop.device.public_hex, "Desktop"))
    tablet = _store(tmp_path, "t.json")
    tablet.create("Suzy Chi", "Tablet", phrase=phrase)
    # The desktop has never heard of the tablet, but the user key itself
    # vouched for it, so the desktop merges its roster and signs the result.
    assert desktop.receive(tablet.roster()) == "merged"
    assert desktop.roster().body.device(tablet.device.public_hex) is not None
    laptop.receive(desktop.roster())
    assert _names(laptop) == _names(desktop) == {"Laptop", "Desktop", "Tablet"}


def test_a_device_linked_elsewhere_is_heard_once_a_known_device_lists_it(
    tmp_path, pair
) -> None:
    laptop, desktop = pair
    tablet = _store(tmp_path, "t.json")
    tablet.accept(laptop.link(tablet.device.public_hex, "Tablet"))
    tablet.set_profile(name="Suzy Chi")
    assert desktop.receive(tablet.roster()) == "kept"
    desktop.receive(laptop.roster())
    assert desktop.receive(tablet.roster()) == "adopted"
    assert desktop.roster().body.profile.name == "Suzy Chi"


def test_a_chat_device_cannot_raise_itself_where_it_is_unknown(tmp_path, pair) -> None:
    import time

    from suzent.identity.roster import RosterBody

    laptop, desktop = pair
    phone = _store(tmp_path, "p.json")
    phone.accept(laptop.link(phone.device.public_hex, "Phone", "chat", can_link=False))
    # The desktop has not heard of the phone yet.
    body = phone.roster().body
    me = body.device(phone.device.public_hex)
    raised = me.model_copy(update={"preset": "full", "can_link": True})
    devices = [raised if d.device_key == me.device_key else d for d in body.devices]
    forged = RosterBody.model_validate(
        body.next(devices=devices, issued_at=time.time() + 86400).model_dump()
    )
    signed = SignedRoster(
        body=forged,
        signer_pubkey_hex=phone.device.public_hex,
        sig=phone.device.sign(forged.signing_message()),
    )
    assert desktop.receive(signed) == "kept"
    desktop.receive(laptop.roster())
    assert desktop.roster().body.device(phone.device.public_hex).preset == "chat"


def test_a_restricted_device_cannot_vouch_for_a_newcomer(tmp_path, pair) -> None:
    from suzent.identity.chain import extend_chain
    from suzent.identity.device import DeviceIdentity
    from suzent.identity.roster import RosterBody, SignedRoster

    laptop, desktop = pair
    phone = _store(tmp_path, "p.json")
    phone.accept(laptop.link(phone.device.public_hex, "Phone", "chat", can_link=False))
    desktop.receive(laptop.roster())
    # The phone vouches for a key of its own and lists it as able to link.
    minted = DeviceIdentity(Ed25519PrivateKey.generate())
    body = phone.roster().body
    chain = extend_chain(
        body.device(phone.device.public_hex).chain,
        phone.device.public_hex,
        phone.device.sign,
        minted.public_hex,
    )
    entry = body.devices[0].model_copy(
        update={"device_key": minted.public_hex, "name": "Minted", "chain": chain}
    )
    forged = RosterBody.model_validate(
        body.next(devices=[*body.devices, entry]).model_dump()
    )
    signed = SignedRoster(
        body=forged,
        signer_pubkey_hex=minted.public_hex,
        sig=minted.sign(forged.signing_message()),
    )
    assert desktop.receive(signed) == "kept"


def test_listeners_hear_about_changes(pair) -> None:
    laptop, _ = pair
    heard: list[int] = []
    laptop.on_change(lambda: heard.append(1))
    laptop.link(_key(), "Tablet")
    assert heard == [1]


def _serving(store: IdentityStore, monkeypatch, old: bool = False) -> httpx.AsyncClient:
    """A device serving the swap routes; ``old`` knows only version 1."""
    monkeypatch.setattr(identity_routes, "get_identity_store", lambda: store)

    async def device(request):
        response = await identity_routes.identity_device(request)
        if old and response.status_code == 200:
            data = json.loads(response.body)
            data.pop("roster_swap")
            return JSONResponse(data)
        return response

    async def swap(request):
        return await identity_routes.identity_roster_swap(request)

    async def swap_v2(request):
        return await identity_routes.identity_roster_swap_v2(request)

    routes = [
        Route("/identity/device", device),
        Route("/identity/roster", swap, methods=["POST"]),
    ]
    if not old:
        routes.append(Route("/identity/roster/v2", swap_v2, methods=["POST"]))
    app = Starlette(routes=routes)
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
    real = identity_routes.identity_roster_swap_v2

    async def spy(request):
        sent.append("roster")
        return await real(request)

    monkeypatch.setattr(identity_routes, "identity_roster_swap_v2", spy)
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
    # One box for every device, one with the envelope newer devices swap.
    assert len(boxes) == 2
    sealed = dict(boxes)
    for box in sealed.values():
        assert b"Tablet" not in box and b"Suzy" not in box

    await _via_relay(desktop, client).sync_once()
    assert "Tablet" in _names(desktop)
    # The desktop adds only its ML-DSA key, which the laptop then learns.
    assert sum(boxes[box] != sealed[box] for box in boxes) == 1
    await _via_relay(laptop, client).sync_once()
    assert laptop.pq_keys()[desktop.device.public_hex] == desktop.device.pq_public
    settled = dict(boxes)
    for store in (desktop, laptop):
        await _via_relay(store, client).sync_once()
    assert boxes == settled  # nothing new to write back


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


def _with_phrase(tmp_path) -> tuple[IdentityStore, IdentityStore, str]:
    """A laptop and a desktop that has never announced its ML-DSA key."""
    laptop, desktop = _store(tmp_path, "l.json"), _store(tmp_path, "d.json")
    phrase = laptop.create("Suzy", "Laptop").phrase
    desktop.accept(laptop.link(desktop.device.public_hex, "Desktop"))
    return laptop, desktop, phrase


async def test_a_swap_carries_ml_dsa_keys_for_the_upgrade(
    tmp_path, monkeypatch
) -> None:
    laptop, desktop, phrase = _with_phrase(tmp_path)
    with pytest.raises(UpgradeBlocked):
        laptop.upgrade(phrase)
    sync = RosterSync(laptop, _desktop, _serving(desktop, monkeypatch))
    assert await sync.sync_once() == 1
    assert laptop.pq_keys()[desktop.device.public_hex] == desktop.device.pq_public
    assert desktop.pq_keys()[laptop.device.public_hex] == laptop.device.pq_public
    body = laptop.upgrade(phrase).body
    assert body.device(desktop.device.public_hex).pq_key == desktop.device.pq_public


async def test_an_upgraded_roster_reaches_new_and_old_devices(
    tmp_path, monkeypatch
) -> None:
    laptop, desktop, phrase = _with_phrase(tmp_path)
    old = _store(tmp_path, "o.json")
    old.accept(laptop.link(old.device.public_hex, "Old PC", can_link=False))
    desktop.receive(laptop.roster())
    await RosterSync(laptop, _desktop, _serving(desktop, monkeypatch)).sync_once()
    upgraded = laptop.upgrade(phrase).body

    await RosterSync(laptop, _desktop, _serving(desktop, monkeypatch)).sync_once()
    assert desktop.roster().body == upgraded
    assert desktop.compat_roster().body == upgraded.classical()

    # A device on an older Suzent gets the version 1 copy, and what it sends
    # back changes nothing here.
    await RosterSync(laptop, _desktop, _serving(old, monkeypatch, old=True)).sync_once()
    assert old.roster().body == upgraded.classical()
    assert laptop.roster().body == upgraded


async def test_an_upgraded_roster_crosses_the_relay(tmp_path) -> None:
    laptop, desktop, phrase = _with_phrase(tmp_path)
    client, _ = _relay_box()
    for store in (desktop, laptop):
        await _via_relay(store, client).sync_once()
    upgraded = laptop.upgrade(phrase).body
    await _via_relay(laptop, client).sync_once()
    await _via_relay(desktop, client).sync_once()
    assert desktop.roster().body == upgraded
    assert desktop.compat_roster().body == upgraded.classical()


async def test_the_old_swap_route_answers_with_the_copy(tmp_path, monkeypatch) -> None:
    laptop, desktop, phrase = _with_phrase(tmp_path)
    await RosterSync(laptop, _desktop, _serving(desktop, monkeypatch)).sync_once()
    upgraded = laptop.upgrade(phrase).body
    async with _serving(laptop, monkeypatch) as client:
        response = await client.post(
            "/identity/roster",
            json=desktop.roster().model_dump(mode="json"),
        )
    assert response.status_code == 200
    copy = SignedRoster.model_validate(response.json()["roster"])
    assert copy.body == upgraded.classical()


async def test_a_phone_key_learned_by_sync_signs_the_phone_in(
    tmp_path, monkeypatch
) -> None:
    laptop, desktop = _store(tmp_path, "l.json"), _store(tmp_path, "d.json")
    laptop.create("Suzy", "Laptop", post_quantum=True)
    desktop.accept(
        laptop.link(
            desktop.device.public_hex,
            "Desktop",
            preset="chat",
            can_link=False,
            pq_announcement=desktop.pq_announcement(),
        ),
        laptop.compat_roster(),
    )
    phone = DeviceIdentity(Ed25519PrivateKey.generate())
    laptop.link(phone.public_hex, "Phone", preset="chat", can_link=False)
    desktop.receive(laptop.roster(), laptop.compat_roster())
    phone_store = IdentityStore(phone, tmp_path / "p.json")
    # The phone told only the desktop, which may not link.
    desktop.learn_pq_key(phone.public_hex, phone_store.pq_announcement())
    assert desktop.sign_in_pq_members() == 0

    sync = RosterSync(laptop, _desktop, _serving(desktop, monkeypatch))
    assert await sync.sync_once() == 1
    member = laptop.roster().body.device(phone.public_hex)
    assert member.pq_key == phone.pq_public
