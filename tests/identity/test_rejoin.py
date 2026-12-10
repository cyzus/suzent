import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from suzent.identity.device import DeviceIdentity
from suzent.identity.rejoin import (
    Rejoin,
    RejoinError,
    RejoinInbox,
    RejoinState,
    check_request,
)
from suzent.identity.store import IdentityStore


def _store(tmp_path, name: str) -> IdentityStore:
    return IdentityStore(DeviceIdentity(Ed25519PrivateKey.generate()), tmp_path / name)


def _rejoin(tmp_path, store: IdentityStore, name: str) -> Rejoin:
    return Rejoin(
        store,
        RejoinState(tmp_path / f"{name}.rejoin.json"),
        RejoinInbox(tmp_path / f"{name}.dismissed.json"),
    )


def _names(store: IdentityStore) -> set[str]:
    return {d.name for d in store.roster().body.devices}


@pytest.fixture
def network(tmp_path):
    """A laptop that created the identity, a desktop it linked, and the phrase."""
    laptop, desktop = _store(tmp_path, "laptop.json"), _store(tmp_path, "desktop.json")
    phrase = laptop.create("Suzy", "Laptop").phrase
    desktop.accept(laptop.link(desktop.device.public_hex, "Desktop"))
    return laptop, desktop, phrase


def _restored(tmp_path, phrase: str) -> tuple[IdentityStore, Rejoin]:
    store = _store(tmp_path, "new.json")
    store.create("Suzy", "New PC", phrase)
    rejoin = _rejoin(tmp_path, store, "new")
    rejoin.state.start()
    return store, rejoin


def test_a_restored_computer_comes_back_when_both_sides_agree(tmp_path, network):
    laptop, desktop, phrase = network
    restored, asking = _restored(tmp_path, phrase)
    answering = _rejoin(tmp_path, desktop, "desktop")

    request = asking.state.request(restored)
    # The request carries no sync key: anyone who knows the user key can read it.
    assert request["roster"]["body"].get("sync_key") is None
    # The desktop was linked by the laptop, yet it may still answer.
    assert answering.inbox.add(check_request(desktop, request))
    assert [r["name"] for r in answering.inbox.requests()] == ["New PC"]

    answering.inbox.accept(desktop, restored.device.public_hex)
    assert "New PC" in _names(desktop)
    [(_, answer, _)] = answering.inbox.pending_answers()

    assert asking.take_answer(answer)
    # Nothing changes here until the user agrees on this computer too.
    assert _names(restored) == {"New PC"}
    assert asking.status() == {
        "offer": {"by": "Desktop", "devices": ["Laptop", "Desktop"]}
    }
    asking.accept_offer()
    assert restored.roster().body == desktop.roster().body
    assert asking.status() is None
    assert asking.state.request(restored) is None

    # From here on it is an ordinary member: the laptop takes the list.
    assert laptop.receive(restored.roster()) == "adopted"
    assert _names(laptop) == {"Laptop", "Desktop", "New PC"}


def test_declining_keeps_waiting_for_another_device(tmp_path, network):
    laptop, desktop, phrase = network
    restored, asking = _restored(tmp_path, phrase)
    answering = _rejoin(tmp_path, laptop, "laptop")
    answering.inbox.add(check_request(laptop, asking.state.request(restored)))
    answering.inbox.accept(laptop, restored.device.public_hex)
    [(_, answer, _)] = answering.inbox.pending_answers()
    asking.take_answer(answer)

    asking.state.decline()
    assert asking.status() == {"offer": None}
    assert _names(restored) == {"New PC"}
    with pytest.raises(RejoinError):
        asking.accept_offer()


def test_a_dismissed_request_stays_away(tmp_path, network):
    laptop, _, phrase = network
    restored, asking = _restored(tmp_path, phrase)
    inbox = _rejoin(tmp_path, laptop, "laptop").inbox
    request = check_request(laptop, asking.state.request(restored))
    inbox.add(request)
    inbox.dismiss(request.device_key)
    assert not inbox.add(request)
    assert inbox.requests() == []


def test_requests_that_do_not_hold_are_refused(tmp_path, network):
    laptop, desktop, phrase = network
    restored, asking = _restored(tmp_path, phrase)
    request = asking.state.request(restored)

    # Another identity's computer.
    stranger = _store(tmp_path, "stranger.json")
    stranger.create("Eve", "Eve PC")
    with pytest.raises(RejoinError, match="another identity"):
        check_request(stranger, request)

    # One-time keys swapped by someone in the middle.
    forged = dict(request, x25519="00" * 32)
    with pytest.raises(RejoinError, match="not signed"):
        check_request(laptop, forged)

    # A computer the user removed cannot come back this way.
    laptop.link(restored.device.public_hex, "New PC")
    laptop.revoke(restored.device.public_hex)
    with pytest.raises(RejoinError):
        check_request(laptop, request)

    # A device another device linked is no restored computer.
    island = _store(tmp_path, "island.json")
    island.accept(desktop.link(island.device.public_hex, "Island"))
    island_state = RejoinState(tmp_path / "island.rejoin.json")
    island_state.start()
    other = _store(tmp_path, "other.json")
    other.create("Suzy", "Other", phrase)
    with pytest.raises(RejoinError, match="not restored"):
        check_request(other, island_state.request(island))


def test_an_answer_opens_only_for_its_computer(tmp_path, network):
    laptop, _, phrase = network
    restored, asking = _restored(tmp_path, phrase)
    answering = _rejoin(tmp_path, laptop, "laptop")
    answering.inbox.add(check_request(laptop, asking.state.request(restored)))
    answering.inbox.accept(laptop, restored.device.public_hex)
    [(_, answer, _)] = answering.inbox.pending_answers()

    asking.state.start()  # new one-time keys: the old answer no longer opens
    assert not asking.take_answer(answer)
    assert asking.status() == {"offer": None}


def test_a_post_quantum_identity_takes_back_a_restored_computer(tmp_path):
    laptop = _store(tmp_path, "laptop.json")
    phrase = laptop.create("Suzy", "Laptop", post_quantum=True).phrase
    restored, asking = _restored(tmp_path, phrase)
    answering = _rejoin(tmp_path, laptop, "laptop")

    answering.inbox.add(check_request(laptop, asking.state.request(restored)))
    answering.inbox.accept(laptop, restored.device.public_hex)
    [(_, answer, _)] = answering.inbox.pending_answers()
    asking.take_answer(answer)
    asking.accept_offer()

    body = restored.roster().body
    assert body.is_v2
    assert body.device(restored.device.public_hex).pq_key == restored.device.pq_public
    # It can sign the hybrid roster itself.
    restored.set_profile(name="Suzy Chi")
    assert laptop.receive(restored.roster()) == "adopted"


async def test_both_sides_meet_in_relay_boxes(tmp_path, network):
    laptop, _, phrase = network
    restored, asking = _restored(tmp_path, phrase)
    answering = _rejoin(tmp_path, laptop, "laptop")
    boxes: dict[str, bytes] = {}

    def relay(request: httpx.Request) -> httpx.Response:
        box = request.url.path.rsplit("/", 1)[-1]
        if request.method == "PUT":
            boxes[box] = request.content
            return httpx.Response(204)
        if box in boxes:
            return httpx.Response(200, content=boxes[box])
        return httpx.Response(404)

    client = httpx.AsyncClient(transport=httpx.MockTransport(relay))
    endpoint = ("https://relay.test/roster", "key")

    await asking.tick(client, endpoint, [])
    await answering.tick(client, endpoint, [])
    assert [r["name"] for r in answering.inbox.requests()] == ["New PC"]

    answering.inbox.accept(laptop, restored.device.public_hex)
    await answering.tick(client, endpoint, [])
    await asking.tick(client, endpoint, [])
    assert asking.status()["offer"]["by"] == "Laptop"
    asking.accept_offer()
    assert _names(restored) == {"Laptop", "Desktop", "New PC"}


def test_an_ordinary_swap_waits_for_the_user_on_the_restored_computer(
    tmp_path, network
):
    laptop, _, phrase = network
    restored, asking = _restored(tmp_path, phrase)
    answering = _rejoin(tmp_path, laptop, "laptop")
    answering.inbox.add(check_request(laptop, asking.state.request(restored)))
    answering.inbox.accept(laptop, restored.device.public_hex)

    # The laptop, vouched for by the user key, swaps its roster as usual.
    assert restored.receive(laptop.roster()) == "kept"
    assert _names(restored) == {"New PC"}

    [(_, answer, _)] = answering.inbox.pending_answers()
    asking.take_answer(answer)
    asking.accept_offer()
    assert _names(restored) == {"Laptop", "Desktop", "New PC"}


def test_a_declined_offer_does_not_come_back(tmp_path, network):
    laptop, _, phrase = network
    restored, asking = _restored(tmp_path, phrase)
    answering = _rejoin(tmp_path, laptop, "laptop")
    answering.inbox.add(check_request(laptop, asking.state.request(restored)))
    answering.inbox.accept(laptop, restored.device.public_hex)
    [(_, answer, _)] = answering.inbox.pending_answers()

    asking.take_answer(answer)
    asking.state.decline()
    assert not asking.take_answer(answer)
    assert asking.status() == {"offer": None}


def test_an_accepted_answer_survives_a_restart(tmp_path, network):
    laptop, _, phrase = network
    restored, asking = _restored(tmp_path, phrase)
    answering = _rejoin(tmp_path, laptop, "laptop")
    answering.inbox.add(check_request(laptop, asking.state.request(restored)))
    answering.inbox.accept(laptop, restored.device.public_hex)

    restarted = _rejoin(tmp_path, laptop, "laptop")
    [(request, answer, _)] = restarted.inbox.pending_answers()
    assert request.name == "New PC"
    assert asking.take_answer(answer)
