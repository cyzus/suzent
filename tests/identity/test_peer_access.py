import time

import httpx
import pytest
from starlette.applications import Starlette
from starlette.routing import Route

from suzent.auth_boundary import scope_allows, token_scope
from suzent.identity import peer_access
from suzent.identity.peer_access import (
    PeerAccessError,
    answer,
    build_request,
    fetch_access,
    follow_roster,
    holder,
    open_reply,
)
from suzent.nodes.device_store import DeviceTokenStore
from suzent.nodes.peer_store import PeerGrantStore
from suzent.routes import identity_routes

from .test_link import _store


@pytest.fixture
def pair(tmp_path):
    laptop, desktop = _store(tmp_path, "a.json"), _store(tmp_path, "b.json")
    laptop.create("Suzy", "Laptop")
    laptop.link(desktop.device.public_hex, "Desktop", "chat", can_link=False)
    desktop.accept(laptop.roster())
    tokens = DeviceTokenStore(tmp_path / "laptop_devices.json")
    peers = PeerGrantStore(tmp_path / "desktop_peers.json")
    return laptop, desktop, tokens, peers


def _ask(laptop, desktop, tokens) -> tuple[str, dict]:
    request, ephemeral = build_request(desktop, laptop.device.public_hex)
    reply = answer(laptop, tokens, request)
    return open_reply(desktop, ephemeral, laptop.device.public_hex, reply), request


def test_a_listed_computer_gets_a_token_scoped_by_its_preset(pair) -> None:
    laptop, desktop, tokens, _ = pair
    token, _ = _ask(laptop, desktop, tokens)
    assert token_scope(token, tokens) == "chat"
    assert scope_allows("chat", "/channels/suzent/inbound")
    assert not scope_allows("chat", "/nodes/peer-invoke")
    again, _ = _ask(laptop, desktop, tokens)
    assert again == token
    assert len(tokens.list_devices()) == 1


def test_strangers_and_old_requests_are_refused(pair, tmp_path) -> None:
    laptop, desktop, tokens, _ = pair
    stranger = _store(tmp_path, "c.json")
    stranger.create("Mallory")
    request, _ = build_request(stranger, laptop.device.public_hex)
    with pytest.raises(PeerAccessError):
        answer(laptop, tokens, request)

    request, _ = build_request(desktop, laptop.device.public_hex)
    request["issued_at"] = int(time.time()) - 3600
    with pytest.raises(PeerAccessError):
        answer(laptop, tokens, request)

    # A request meant for another computer does not verify here.
    request, _ = build_request(desktop, stranger.device.public_hex)
    with pytest.raises(PeerAccessError):
        answer(laptop, tokens, request)
    assert tokens.list_devices() == []


def test_the_roster_decides_scope_and_removal(pair) -> None:
    laptop, desktop, tokens, peers = pair
    token, _ = _ask(laptop, desktop, tokens)
    peers.add(
        "Desktop",
        "http://desktop",
        "t",
        node_identity=holder(desktop.device.public_hex),
    )

    laptop.set_preset(desktop.device.public_hex, "full")
    follow_roster(laptop, tokens, peers)
    assert token_scope(token, tokens) == "full"

    laptop.revoke(desktop.device.public_hex)
    follow_roster(laptop, tokens, peers)
    assert token_scope(token, tokens) is None
    assert peers.list_peers() == []


def test_leaving_the_identity_ends_access_at_once(pair) -> None:
    laptop, desktop, tokens, peers = pair
    token, _ = _ask(laptop, desktop, tokens)
    peers.add(
        "Desktop",
        "http://desktop",
        "t",
        node_identity=holder(desktop.device.public_hex),
    )
    laptop.on_change(lambda: follow_roster(laptop, tokens, peers))
    laptop.leave()
    assert token_scope(token, tokens) is None
    assert peers.list_peers() == []


async def test_after_a_swap_the_computer_can_reach_the_other(pair, monkeypatch) -> None:
    laptop, desktop, tokens, peers = pair
    old_reverse = tokens.mint("old", "peer", scope="agent")[0]
    old = peers.add("Laptop", "http://laptop", "old-token")
    peers.set_reverse_device_id(old, old_reverse)

    class _Manager:
        device_store = tokens

    app = Starlette(
        routes=[
            Route(
                "/identity/access",
                identity_routes.identity_peer_access,
                methods=["POST"],
            )
        ]
    )
    app.state.node_manager = _Manager()
    monkeypatch.setattr(identity_routes, "get_identity_store", lambda: laptop)
    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://laptop"
    )

    peer_id = await fetch_access(
        client, desktop, peers, tokens, "http://laptop", laptop.device.public_hex
    )
    assert peer_id == old
    record = peers.get(peer_id)
    assert record["node_identity"] == holder(laptop.device.public_hex)
    assert token_scope(record["token"], tokens) == "chat"
    assert "reverse_device_id" not in record
    assert tokens.get_by_device_id(old_reverse) is None


def test_phones_are_left_to_their_own_pairing(pair, monkeypatch) -> None:
    laptop, _, tokens, _ = pair
    phone = _store(laptop._path.parent, "p.json")
    laptop.link(
        phone.device.public_hex, "Phone", "full", can_link=False, platform="ios"
    )
    request, _ = build_request(phone, laptop.device.public_hex)
    with pytest.raises(PeerAccessError):
        answer(laptop, tokens, request)
    assert peer_access.SCOPES["read"] == "read"


def _box_client() -> tuple[httpx.AsyncClient, dict[str, bytes]]:
    boxes: dict[str, bytes] = {}

    def handle(request: httpx.Request) -> httpx.Response:
        box = request.url.path.rsplit("/", 1)[-1]
        if request.method == "PUT":
            boxes[box] = request.content
            return httpx.Response(204)
        if box not in boxes:
            return httpx.Response(404)
        return httpx.Response(200, content=boxes[box])

    return httpx.AsyncClient(transport=httpx.MockTransport(handle)), boxes


async def test_computers_find_each_other_in_the_contacts_box(pair, tmp_path) -> None:
    laptop, desktop, _, peers = pair
    client, boxes = _box_client()
    relay = ("http://relay/roster", None)
    contact = {
        "version": 1,
        "url": "https://relay.example",
        "channel": "c" * 32,
        "key": "BA" + "A" * 85,
    }
    peer_id = peers.add(
        "Laptop", "http://laptop", "t", node_identity=holder(laptop.device.public_hex)
    )

    await peer_access.sync_contacts(client, laptop, peers, relay, contact)
    assert len(boxes) == 1
    written = dict(boxes)
    await peer_access.sync_contacts(client, laptop, peers, relay, contact)
    assert boxes == written

    await peer_access.sync_contacts(client, desktop, peers, relay, None)
    assert peers.get(peer_id)["relay"]["channel"] == "c" * 32

    # An entry a stranger signed is ignored.
    stranger = _store(tmp_path, "s.json")
    entries = {
        stranger.device.public_hex: {
            "contact": contact,
            "sig": stranger.device.sign(
                peer_access._contact_message(stranger.device.public_hex, contact)
            ),
        }
    }
    assert peer_access._listed_contacts(desktop, entries) == {}


def test_the_token_exchange_is_hybrid_and_older_computers_still_work(pair) -> None:
    laptop, desktop, tokens, _ = pair
    request, ephemeral = build_request(desktop, laptop.device.public_hex)
    reply = answer(laptop, tokens, request)
    assert "kem_ct" in reply
    token = open_reply(desktop, ephemeral, laptop.device.public_hex, reply)

    older = {k: v for k, v in request.items() if k not in ("kem", "kem_sig")}
    old_reply = answer(laptop, tokens, older)
    assert "kem_ct" not in old_reply
    assert open_reply(desktop, ephemeral, laptop.device.public_hex, old_reply) == token

    stripped = {k: v for k, v in reply.items() if k != "kem_ct"}
    with pytest.raises(PeerAccessError):
        open_reply(desktop, ephemeral, laptop.device.public_hex, stripped)
    other, _ = build_request(desktop, laptop.device.public_hex)
    with pytest.raises(PeerAccessError):
        answer(laptop, tokens, {**request, "kem": other["kem"]})
