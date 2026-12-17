"""Mailbox visibility and shared read state across paired devices and desktop."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from starlette.applications import Starlette
from starlette.testclient import TestClient

from suzent.auth_boundary import AuthBoundaryMiddleware
from suzent.database import ChatDatabase, MailboxItemModel
from suzent.routes.mailbox_routes import _item_to_dict
from suzent.mobile.client_api import client_routes
from suzent.mobile.pairing import ClientPermissions, PairingStore


type MailboxClient = tuple[TestClient, PairingStore, ChatDatabase]


@pytest.fixture
def mailbox_client(
    temp_db: ChatDatabase, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[MailboxClient]:
    store = PairingStore(tmp_path / "mobile.json")
    app = Starlette(routes=client_routes)
    app.state.mobile_store = store
    app.add_middleware(AuthBoundaryMiddleware)
    monkeypatch.setattr("suzent.api.resources.get_database", lambda: temp_db)
    with TestClient(app, client=("192.0.2.1", 1234)) as client:
        yield client, store, temp_db


def headers(store: PairingStore, **permissions: object) -> dict[str, str]:
    invite = store.invite()
    pickup = store.claim(invite["pairing_id"], invite["invitation"], "Phone", "ios")
    store.decide(invite["pairing_id"], ClientPermissions(**permissions))
    result = store.collect(invite["pairing_id"], pickup["pickup_secret"])
    return {"Authorization": f"Bearer {result['token']}"}


def item(
    db: ChatDatabase, target: str | None = None, status: str = "notified"
) -> MailboxItemModel:
    return db.create_mailbox_item(
        signature="test",
        summary="Message",
        payload="Details",
        target_chat_id=target,
        route_status=status,
        headers_json='{"secret":"host-only"}',
        reason="host-only",
    )


def test_scope_applies_before_pagination_and_to_counts(
    mailbox_client: MailboxClient,
) -> None:
    client, store, db = mailbox_client
    shared = item(db, "shared")
    item(db, "private")
    item(db)
    item(db, "focal-suzent")
    auth = headers(store, chat_ids=["shared", "focal-suzent"])
    response = client.post(
        "/mobile/client/mailbox/page", headers=auth, json={"limit": 1}
    )
    assert response.status_code == 200
    page = response.json()
    assert [row["id"] for row in page["items"]] == [shared.id]
    assert page["unread"] == 1
    assert page["hasMore"] is False
    assert "headers" not in page["items"][0]
    assert "reason" not in page["items"][0]
    assert page["items"][0]["payload"] == "Details"
    assert page["items"][0]["card"]["body"] == "Details"
    assert page["items"][0]["presentation"] == _item_to_dict(shared)["presentation"]
    assert "host-only" not in str(page["items"][0]["presentation"])


def test_full_grant_lists_global_events_and_categories(
    mailbox_client: MailboxClient,
) -> None:
    client, store, db = mailbox_client
    notice = item(db)
    event = item(db, status="unrouted")
    auth = headers(store, all_chats=True)
    page = client.post("/mobile/client/mailbox/page", headers=auth, json={}).json()
    assert [row["id"] for row in page["items"]] == [notice.id]
    page = client.post(
        "/mobile/client/mailbox/page",
        headers=auth,
        json={"category": "all", "limit": 1},
    ).json()
    assert [row["id"] for row in page["items"]] == [event.id]
    assert page["hasMore"] is True
    page = client.post(
        "/mobile/client/mailbox/page",
        headers=auth,
        json={"category": "all", "limit": 1, "offset": 1},
    ).json()
    assert [row["id"] for row in page["items"]] == [notice.id]
    assert page["hasMore"] is False


def test_read_all_never_marks_unshared_or_global_events(
    mailbox_client: MailboxClient,
) -> None:
    client, store, db = mailbox_client
    shared = item(db, "shared")
    private = item(db, "private")
    global_item = item(db)
    event = item(db, "shared", "routed")
    auth = headers(store, chat_ids=["shared"])
    response = client.post(
        "/mobile/client/mailbox/read", headers=auth, json={"all": True}
    )
    assert response.json() == {"marked": 1, "unread": 0}
    assert db.get_mailbox_item(shared.id).read_at is not None
    assert all(
        db.get_mailbox_item(row.id).read_at is None
        for row in (private, global_item, event)
    )
    assert db.count_unread_mailbox_notifications() == 2
    assert (
        client.post(
            "/mobile/client/mailbox/read", headers=auth, json={"all": True}
        ).json()["marked"]
        == 0
    )


def test_explicit_read_ids_and_two_device_sync(mailbox_client: MailboxClient) -> None:
    client, store, db = mailbox_client
    shared = item(db, "shared")
    private = item(db, "private")
    auth = headers(store, chat_ids=["shared"])
    second = headers(store, all_chats=True)
    result = client.post(
        "/mobile/client/mailbox/read",
        headers=auth,
        json={"ids": [shared.id, private.id]},
    ).json()
    assert result == {"marked": 1, "unread": 0}
    page = client.post("/mobile/client/mailbox/page", headers=second, json={}).json()
    assert page["unread"] == 1
    assert (
        next(row for row in page["items"] if row["id"] == shared.id)["readAt"]
        is not None
    )
    # Desktop uses the same database operation and read_at, not a delivery queue.
    db.mark_mailbox_notifications_read([private.id])
    assert (
        client.post("/mobile/client/mailbox/page", headers=second, json={}).json()[
            "unread"
        ]
        == 0
    )


def test_empty_grant_is_not_global_access(mailbox_client: MailboxClient) -> None:
    client, store, db = mailbox_client
    item(db)
    auth = headers(store)
    assert client.post("/mobile/client/mailbox/page", headers=auth, json={}).json() == {
        "items": [],
        "unread": 0,
        "hasMore": False,
        "chats": [],
    }
    assert (
        client.post(
            "/mobile/client/mailbox/read", headers=auth, json={"all": True}
        ).json()["marked"]
        == 0
    )
    assert db.count_unread_mailbox_notifications() == 1


def test_revocation_and_scope_changes_take_effect(
    mailbox_client: MailboxClient,
) -> None:
    client, store, db = mailbox_client
    item(db)
    auth = headers(store, all_chats=True)
    device = client.get("/mobile/client/session", headers=auth).json()["device"][
        "device_id"
    ]
    assert client.get("/mobile/client/session", headers=auth).json()["mailbox"] == 1
    store.set_permissions(device, ClientPermissions())
    assert (
        client.post("/mobile/client/mailbox/page", headers=auth, json={}).json()[
            "unread"
        ]
        == 0
    )
    store.revoke(device)
    for route, body in [("page", {}), ("read", {"all": True})]:
        assert (
            client.post(
                f"/mobile/client/mailbox/{route}", headers=auth, json=body
            ).status_code
            == 401
        )
        assert (
            client.post(f"/mobile/client/mailbox/{route}", json=body).status_code == 401
        )


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"ids": []},
        {"ids": [True]},
        {"ids": [-1]},
        {"ids": [1], "all": True},
        {"ids": "1"},
        {"all": "yes"},
    ],
)
def test_read_requires_explicit_valid_selection(
    mailbox_client: MailboxClient, body: dict[str, object]
) -> None:
    client, store, db = mailbox_client
    item(db)
    assert (
        client.post(
            "/mobile/client/mailbox/read",
            headers=headers(store, all_chats=True),
            json=body,
        ).status_code
        == 400
    )
    assert db.count_unread_mailbox_notifications() == 1


@pytest.mark.parametrize(
    "body",
    [
        {"limit": 0},
        {"limit": 101},
        {"offset": -1},
        {"category": "private"},
        {"offset": True},
    ],
)
def test_page_validation(
    mailbox_client: MailboxClient, body: dict[str, object]
) -> None:
    client, store, _ = mailbox_client
    assert (
        client.post(
            "/mobile/client/mailbox/page", headers=headers(store), json=body
        ).status_code
        == 400
    )


def test_categories_split_external_and_agent_events(
    mailbox_client: MailboxClient,
) -> None:
    client, store, db = mailbox_client
    webhook = item(db, "shared", "routed")
    agent = db.create_mailbox_item(
        source_kind="agent_inbox",
        signature="agent",
        summary="Subagent finished",
        target_chat_id="shared",
        route_status="routed",
    )
    auth = headers(store, all_chats=True)

    def ids(category: str) -> list[int]:
        response = client.post(
            "/mobile/client/mailbox/page", headers=auth, json={"category": category}
        )
        assert response.status_code == 200
        return [row["id"] for row in response.json()["items"]]

    assert ids("external") == [webhook.id]
    assert ids("agent") == [agent.id]
    assert ids("all") == [agent.id, webhook.id]


def test_page_exposes_source_kind_and_failed_delivery(
    mailbox_client: MailboxClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, store, db = mailbox_client
    failed = db.create_mailbox_item(
        source_kind="email",
        signature="mail",
        summary="Invoice",
        target_chat_id="shared",
        route_status="routed",
        inbox_message_id="msg-1",
    )
    monkeypatch.setattr(
        db, "agent_message_statuses", lambda ids: {"msg-1": "failed"} if ids else {}
    )
    response = client.post(
        "/mobile/client/mailbox/page",
        headers=headers(store, all_chats=True),
        json={"category": "all"},
    )
    row = response.json()["items"][0]
    assert row["id"] == failed.id
    assert row["sourceKind"] == "email"
    assert row["status"] == "error"


def test_unread_restores_only_scoped_notifications(
    mailbox_client: MailboxClient,
) -> None:
    client, store, db = mailbox_client
    shared = item(db, "shared")
    private = item(db, "private")
    db.mark_mailbox_notifications_read()
    auth = headers(store, chat_ids=["shared"])
    result = client.post(
        "/mobile/client/mailbox/unread",
        headers=auth,
        json={"ids": [shared.id, private.id]},
    ).json()
    assert result == {"marked": 1, "unread": 1}
    assert db.get_mailbox_item(shared.id).read_at is None
    assert db.get_mailbox_item(private.id).read_at is not None
    assert (
        client.post(
            "/mobile/client/mailbox/unread", headers=auth, json={"ids": []}
        ).status_code
        == 400
    )
    session = client.get("/mobile/client/session", headers=auth).json()
    assert session["mailbox_unread"] == 1
    assert session["mailbox_item"] == 1
    assert session["artifact_thumbs"] == 1
    assert session["mailbox_unread_count"] == 1


def test_large_payload_is_truncated_in_list_and_loaded_on_demand_within_scope(
    mailbox_client: MailboxClient,
) -> None:
    client, store, db = mailbox_client
    big_body = '{"note":"' + ("x" * 2000) + '"}'
    shared = db.create_mailbox_item(
        signature="big",
        summary="Big webhook",
        payload=f"<webhook_payload>\nX-Secret: top-secret\n\n{big_body}\n</webhook_payload>",
        target_chat_id="shared",
        route_status="notified",
        headers_json='{"secret":"host-only"}',
    )
    private = db.create_mailbox_item(
        signature="priv",
        summary="Private webhook",
        payload='{"secret":"private"}',
        target_chat_id="private",
        route_status="notified",
    )
    auth = headers(store, chat_ids=["shared"])
    page = client.post(
        "/mobile/client/mailbox/page", headers=auth, json={"category": "all"}
    ).json()
    assert len(page["items"]) == 1
    row = page["items"][0]
    assert row["id"] == shared.id
    assert row["hasPayload"] is True
    assert row["payloadTruncated"] is True
    assert len(row["payload"]) == 512

    detail = client.get(f"/mobile/client/mailbox/{shared.id}", headers=auth)
    assert detail.status_code == 200
    assert detail.json() == {"id": shared.id, "payload": big_body}
    assert "top-secret" not in detail.json()["payload"]

    assert (
        client.get(f"/mobile/client/mailbox/{private.id}", headers=auth).status_code
        == 404
    )
    assert (
        client.get("/mobile/client/mailbox/not-an-id", headers=auth).status_code == 400
    )
    assert client.get("/mobile/client/mailbox/0", headers=auth).status_code == 400


def test_mailbox_page_inlines_referenced_chats_and_db_has_composite_indexes(
    mailbox_client: MailboxClient,
) -> None:
    from sqlalchemy import inspect as sa_inspect

    client, store, db = mailbox_client
    chat_id = db.create_chat("Deploy Alerts", {})
    db.create_mailbox_item(
        signature="deploy",
        summary="Deploy succeeded",
        payload="ok",
        target_chat_id=chat_id,
        route_status="routed",
    )
    auth = headers(store, all_chats=True)
    page = client.post(
        "/mobile/client/mailbox/page", headers=auth, json={"category": "all"}
    ).json()
    assert [c["id"] for c in page["chats"]] == [chat_id]
    assert page["chats"][0]["title"] == "Deploy Alerts"

    index_names = {
        idx["name"] for idx in sa_inspect(db.engine).get_indexes("mailbox_items")
    }
    assert {
        "ix_mailbox_items_route_status_id",
        "ix_mailbox_items_route_status_read_at",
        "ix_mailbox_items_source_kind_id",
    }.issubset(index_names)
