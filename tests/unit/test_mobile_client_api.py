import asyncio
import json
import socket
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.testclient import TestClient

from suzent.auth_boundary import AuthBoundaryMiddleware
from suzent.api.router import resource_routes
from suzent.mobile.attachments import AttachmentRegistry
from suzent.mobile.client_api import client_routes
from suzent.api.resources import revocable_stream
from suzent.mobile.media import media_id
from suzent.mobile.pairing import ClientPermissions, PairingStore
from suzent.routes.mobile_routes import mobile_routes

FROM_PHONE = {"platform": "ios", "time_zone": None}


def grant(store, **permissions):
    invite = store.invite()
    pickup = store.claim(invite["pairing_id"], invite["invitation"], "Phone", "ios")
    store.decide(invite["pairing_id"], ClientPermissions(**permissions))
    return store.collect(invite["pairing_id"], pickup["pickup_secret"])


class ResourceTestClient(TestClient):
    def __init__(self, *args, shared: bool = False, **kwargs):
        self.shared = shared
        super().__init__(*args, **kwargs)

    def resource_url(self, url):
        value = str(url)
        if self.shared and "/mobile/client/pairing/" not in value:
            return value.replace("/mobile/client/", "/api/v1/")
        return value

    def request(self, method, url, **kwargs):
        return super().request(method, self.resource_url(url), **kwargs)

    def websocket_connect(self, url, **kwargs):
        return super().websocket_connect(self.resource_url(url), **kwargs)


@pytest.fixture(params=["legacy", "shared"])
def setup_client(tmp_path, monkeypatch, request):
    store = PairingStore(tmp_path / "clients.json")
    app = Starlette(routes=[*mobile_routes, *client_routes, *resource_routes])
    app.state.mobile_store = store
    app.add_middleware(AuthBoundaryMiddleware)
    records = {
        key: SimpleNamespace(
            id=key,
            title=key,
            config={},
            state_revision=0,
            updated_at=datetime(2026, 10, 7, 12, 0),
        )
        for key in ("shared", "private")
    }

    def update_chat(chat_id: str, **changes: object) -> bool:
        if chat_id not in records:
            return False
        for key, value in changes.items():
            setattr(records[chat_id], key, value)
        return True

    def merge_chat_config(chat_id: str, updates: dict[str, object]) -> bool:
        return update_chat(chat_id, config={**records[chat_id].config, **updates})

    db = SimpleNamespace(
        merge_chat_config=merge_chat_config,
        has_client_message=lambda chat_id, message_id: False,
        get_pinned_chat_ids=lambda ids: set(),
        get_chat_navigation=lambda ids: {
            key: {
                "platform": records[key].config.get("platform"),
                "parentChatId": records[key].config.get("parent_chat_id"),
                "unreadCount": records[key].config.get("unread_count", 0),
                "updatedAt": records[key].updated_at.isoformat(),
                **(
                    {
                        "runtime": "acp",
                        **(
                            {
                                "acpAgentName": records[key].config.get(
                                    "acp_agent_name"
                                )
                                or records[key].config.get("acp_agent_id")
                            }
                            if records[key].config.get("acp_agent_name")
                            or records[key].config.get("acp_agent_id")
                            else {}
                        ),
                    }
                    if str(records[key].config.get("runtime", "native")).lower()
                    == "acp"
                    else {}
                ),
                **(
                    {
                        "forkedFromChatId": records[key].config.get(
                            "forked_from_chat_id"
                        ),
                        "forkedFromChatTitle": records[key].config.get(
                            "forked_from_chat_title"
                        ),
                    }
                    if records[key].config.get("forked_from_chat_id")
                    else {}
                ),
            }
            for key in ids
            if key in records
        },
        list_cron_jobs=lambda: [],
        list_cron_runs=lambda job_id, limit=20: (
            [SimpleNamespace(finished_at=datetime(2026, 10, 7, 11, 0))]
            if job_id == 1
            else []
        ),
        get_subagent_chat_ids_for_parent_chat=lambda chat_id: [],
        update_chat=update_chat,
        get_chat=records.get,
        get_chat_row_metadata=records.get,
        get_chat_projects=lambda ids: {
            key: ("p-" + key, key.title()) for key in ids if key in records
        },
        list_projects=lambda: [
            SimpleNamespace(id="p-shared", name="Shared"),
            SimpleNamespace(id="p-private", name="Private"),
        ],
        list_chat_titles=lambda chat_ids, limit: [
            (record.id, record.title)
            for record in records.values()
            if chat_ids is None or record.id in chat_ids
        ][:limit],
    )
    db.get_chat_config = lambda chat_id: (
        row.config if (row := db.get_chat(chat_id)) is not None else None
    )
    monkeypatch.setattr("suzent.api.resources.get_database", lambda: db)
    monkeypatch.setattr(
        "suzent.core.providers.get_preferred_chat_model", lambda: "test/model"
    )
    monkeypatch.setattr(
        "suzent.core.providers.get_enabled_models_from_db",
        lambda: ["test/model", "test/other"],
    )
    with ResourceTestClient(
        app, client=("192.0.2.1", 1234), shared=request.param == "shared"
    ) as client:
        yield client, store


def test_scoped_reads_and_host_endpoints(setup_client, monkeypatch):
    client, store = setup_client
    result = grant(store, chat_ids=["shared"])
    client.headers["Authorization"] = f"Bearer {result['token']}"
    assert client.get("/mobile/client/chats").json()["chats"] == [
        {
            "id": "shared",
            "title": "shared",
            "pinned": False,
            "isRunning": False,
            "projectId": "p-shared",
            "projectName": "Shared",
            "platform": None,
            "unreadCount": 0,
            "updatedAt": "2026-10-07T12:00:00",
            "parentChatId": None,
        }
    ]
    assert client.get("/mobile/client/chats/private").status_code == 403
    assert (
        client.post(
            "/mobile/client/send", json={"chat_id": "shared", "message": "hello"}
        ).status_code
        == 403
    )
    assert (
        client.post("/mobile/client/stop", json={"chat_id": "shared"}).status_code
        == 403
    )
    assert client.post("/mobile/client/chats", json={"title": "New"}).status_code == 403
    for path in ("/config", "/chats", "/mobile/devices", "/mobile/pairing/pending"):
        assert client.get(path).status_code == 401
    assert (
        client.get("/mobile/client/session").json()["device"]["permissions"]["send"]
        is False
    )
    store.revoke(result["device"]["device_id"])
    assert client.get("/mobile/client/session").status_code == 401


@pytest.mark.parametrize("action", ["pin", "unpin", "rename", "move", "delete"])
def test_management_requires_explicit_permission_and_scope(setup_client, action):
    client, store = setup_client
    result = grant(store, chat_ids=["shared"], send=True, create_chats=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"
    body = {"chat_id": "shared", "action": action, "value": "p-shared"}
    assert client.post("/mobile/client/manage", json=body).status_code == 403
    assert store.set_management(result["device"]["device_id"], True)
    body["chat_id"] = "private"
    assert client.post("/mobile/client/manage", json=body).status_code == 403
    assert (
        client.post(
            f"/mobile/devices/{result['device']['device_id']}/management",
            json={"enabled": True},
        ).status_code
        == 401
    )


def test_management_validation_and_revocation(setup_client, monkeypatch):
    client, store = setup_client
    result = grant(store, chat_ids=["shared"], manage_chats=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"
    for action in ("pin", "unpin", "rename"):
        assert (
            client.post(
                "/mobile/client/manage",
                json={"chat_id": "shared", "action": action, "value": "New title"},
            ).status_code
            == 200
        )
    for value in ("", "  ", "x" * 201):
        assert (
            client.post(
                "/mobile/client/manage",
                json={"chat_id": "shared", "action": "rename", "value": value},
            ).status_code
            == 400
        )
    assert (
        client.post(
            "/mobile/client/manage",
            json={"chat_id": "shared", "action": "pin", "config": {}},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/mobile/client/manage",
            json={"chat_id": "shared", "action": "move", "value": "p-private"},
        ).status_code
        == 403
    )
    monkeypatch.setattr(
        "suzent.core.stream_registry.is_background_streaming", lambda _: True
    )
    for action in ("move", "delete"):
        assert (
            client.post(
                "/mobile/client/manage",
                json={"chat_id": "shared", "action": action, "value": "p-shared"},
            ).status_code
            == 409
        )
    store.set_management(result["device"]["device_id"], False)
    assert (
        client.post(
            "/mobile/client/manage", json={"chat_id": "shared", "action": "pin"}
        ).status_code
        == 403
    )


def test_management_move_and_delete_do_not_escape_scope(setup_client, monkeypatch):
    client, store = setup_client
    result = grant(store, chat_ids=["shared"], manage_chats=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"
    calls = []

    async def handler(request):
        calls.append((request.path_params, request.query_params, await request.json()))
        return JSONResponse({"ok": True})

    monkeypatch.setattr("suzent.routes.project_routes.move_chat_to_project", handler)
    monkeypatch.setattr("suzent.routes.chat_routes.delete_chat", handler)
    assert (
        client.post(
            "/mobile/client/manage",
            json={"chat_id": "shared", "action": "move", "value": "p-shared"},
        ).status_code
        == 200
    )
    assert calls[-1][0] == {"chat_id": "shared"}
    assert calls[-1][2] == {"project_id": "p-shared"}
    assert (
        client.post(
            "/mobile/client/manage?cascade=true",
            json={"chat_id": "shared", "action": "delete"},
        ).status_code
        == 200
    )
    assert not calls[-1][1]

    from suzent.api.resources import get_database

    monkeypatch.setattr(
        get_database(), "get_subagent_chat_ids_for_parent_chat", lambda _: ["private"]
    )
    assert (
        client.post(
            "/mobile/client/manage",
            json={"chat_id": "shared", "action": "move", "value": "p-shared"},
        ).status_code
        == 403
    )
    restored = PairingStore(store.path)
    assert restored.verify(result["token"]).permissions.manage_chats
    restored.set_management(result["device"]["device_id"], False)
    assert not PairingStore(store.path).verify(result["token"]).permissions.manage_chats


def test_move_rejects_running_shared_descendants(setup_client, monkeypatch):
    from suzent.api.resources import get_database

    client, store = setup_client
    result = grant(store, chat_ids=["shared", "private"], manage_chats=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"
    monkeypatch.setattr(
        get_database(), "get_subagent_chat_ids_for_parent_chat", lambda _: ["private"]
    )
    monkeypatch.setattr(
        "suzent.core.stream_registry.is_background_streaming",
        lambda chat_id: chat_id == "private",
    )
    assert (
        client.post(
            "/mobile/client/manage",
            json={"chat_id": "shared", "action": "move", "value": "p-shared"},
        ).status_code
        == 409
    )


def test_send_cannot_override_permissions_or_run_commands(setup_client, monkeypatch):
    client, store = setup_client
    result = grant(store, chat_ids=["shared"], send=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"
    calls = []

    async def send(request):
        calls.append(await request.json())
        return JSONResponse({"chat_id": "shared"}, status_code=202)

    monkeypatch.setattr("suzent.routes.chat_routes.chat_send", send)
    base = {"chat_id": "shared", "message": "hello"}
    for extra in (
        {"config": {"permission_mode": "auto"}},
        {"resume_approvals": [{}]},
        {"files": ["/etc/passwd"]},
        {"sent_from": "android"},
    ):
        assert (
            client.post("/mobile/client/send", json={**base, **extra}).status_code
            == 400
        )
    assert (
        client.post(
            "/mobile/client/send", json={**base, "message": "/anything"}
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/mobile/client/send", json={**base, "chat_id": "private"}
        ).status_code
        == 403
    )
    assert calls == []
    assert client.post("/mobile/client/send", json=base).status_code == 202
    assert calls == [
        {**base, "config": {"model": "test/model"}, "sent_from": FROM_PHONE}
    ]

    identified = {**base, "client_message_id": "phone-send-1"}
    assert client.post("/mobile/client/send", json=identified).status_code == 202
    assert calls[-1] == {
        **identified,
        "config": {"model": "test/model"},
        "sent_from": FROM_PHONE,
    }

    context = {"time_zone": "Asia/Tokyo"}
    assert (
        client.post("/mobile/client/send", json={**base, **context}).status_code == 202
    )
    assert calls[-1] == {
        **base,
        "config": {"model": "test/model"},
        "sent_from": {"platform": "ios", **context},
    }
    session = client.get("/mobile/client/session").json()
    assert (session["time_zone"], session["phone_node"]) == (1, 1)


def test_created_chat_added_to_only_its_device(setup_client, monkeypatch):
    client, store = setup_client
    result = grant(store, create_chats=True)
    other = grant(store, create_chats=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"

    async def create(request):
        assert await request.json() == {"title": "Mobile"}
        return JSONResponse(
            {"id": "new", "title": "Mobile", "config": {"secret": "hidden"}},
            status_code=201,
        )

    monkeypatch.setattr("suzent.routes.chat_routes.create_chat", create)
    assert (
        client.post(
            "/mobile/client/chats", json={"title": "Mobile", "config": {}}
        ).status_code
        == 400
    )
    response = client.post("/mobile/client/chats", json={"title": "Mobile"})
    assert response.status_code == 201
    assert "config" not in response.json()
    assert store.verify(result["token"]).permissions.permits_chat("new")
    assert not store.verify(other["token"]).permissions.permits_chat("new")


@pytest.mark.asyncio
async def test_revocation_closes_idle_stream_and_cleans_subscription(tmp_path):
    store = PairingStore(tmp_path / "clients.json")
    result = grant(store, chat_ids=["shared"])
    closed = asyncio.Event()

    async def source():
        try:
            yield "first"
            await asyncio.Event().wait()
        finally:
            closed.set()

    stream = revocable_stream(source(), store, result["token"], "shared")
    assert await anext(stream) == "first"
    next_chunk = asyncio.create_task(anext(stream))
    await asyncio.sleep(0)
    store.revoke(result["device"]["device_id"])
    with pytest.raises(StopAsyncIteration):
        await asyncio.wait_for(next_chunk, timeout=1)
    assert closed.is_set()


def test_transcript_excludes_backend_configuration(setup_client, monkeypatch):
    client, store = setup_client
    result = grant(store, chat_ids=["shared"])
    client.headers["Authorization"] = f"Bearer {result['token']}"

    async def detail(chat_id, *, include_runtime=True):
        assert include_runtime is False
        assert chat_id == "shared"
        return {
            "id": "shared",
            "title": "Test",
            "messages": [{"role": "assistant", "content": "Visible transcript"}],
            "config": {"private": "must not be returned"},
            "agent_state": "internal",
        }

    monkeypatch.setattr("suzent.routes.chat_routes.load_chat_payload", detail)
    response = client.get("/mobile/client/chats/shared")
    assert response.status_code == 200
    assert set(response.json()) == {
        "pinned",
        "id",
        "title",
        "messages",
        "projectId",
        "projectName",
        "platform",
        "parentChatId",
        "runtime",
        "model",
        "models",
    }
    assert (
        client.post("/mobile/client/live", json={"chat_id": "private"}).status_code
        == 403
    )


def test_loopback_is_not_a_mobile_credential(tmp_path):
    app = Starlette(routes=client_routes)
    app.state.mobile_store = PairingStore(tmp_path / "clients.json")
    app.add_middleware(AuthBoundaryMiddleware)
    with TestClient(app, client=("127.0.0.1", 1234)) as client:
        assert client.get("/mobile/client/session").status_code == 401
        assert client.get("/mobile/client/chats").status_code == 401


def test_corrupt_store_fails_without_exposing_records(tmp_path, monkeypatch):
    (tmp_path / "mobile_clients.json").write_text(
        '{"hash":{"display_name":"private-name"}}'
    )
    monkeypatch.setattr("suzent.routes.mobile_routes.USER_CONFIG_DIR", tmp_path)
    app = Starlette(debug=True, routes=client_routes)
    app.add_middleware(AuthBoundaryMiddleware)
    with TestClient(app, client=("192.0.2.1", 1234)) as client:
        response = client.get("/mobile/client/session")
        assert response.status_code == 503
        assert "private-name" not in response.text


@pytest.mark.parametrize("runtime", ["native", "acp"])
@pytest.mark.parametrize("model_key", ["model", "subagent_model"])
def test_transcript_reports_current_run_without_loading_runtime(
    setup_client, monkeypatch, runtime, model_key
):
    client, store = setup_client
    result = grant(store, chat_ids=["shared"])
    client.headers["Authorization"] = f"Bearer {result['token']}"
    from suzent.api.resources import get_database

    get_database().get_chat("shared").config = {
        model_key: "test/other",
        "runtime": runtime,
        "private": "hidden",
    }
    record = SimpleNamespace(
        model_dump=lambda **kwargs: {
            "id": "shared",
            "title": "Test",
            "messages": [],
            "config": {"private": "hidden"},
        }
    )
    monkeypatch.setattr(
        "suzent.routes.chat_routes.get_database",
        lambda: SimpleNamespace(
            get_chat=lambda _, **kwargs: record,
            get_chat_project_id=lambda _: "p-shared",
        ),
    )
    monkeypatch.setattr("suzent.core.retry.load_retry_checkpoint", lambda _: None)
    for running in (True, False):
        monkeypatch.setattr(
            "suzent.routes.chat_routes.is_background_streaming", lambda _: running
        )
        response = client.get("/mobile/client/chats/shared")
        assert response.status_code == 200
        assert response.json() == {
            "id": "shared",
            "title": "Test",
            "messages": [],
            "isRunning": running,
            "pinned": False,
            "projectId": "p-shared",
            "projectName": "Shared",
            "platform": None,
            "parentChatId": None,
            "runtime": runtime,
            "model": "test/other" if runtime == "native" else None,
            "models": ["test/model", "test/other"] if runtime == "native" else [],
        }


def test_phone_confirmation_routes_keep_authorization_on_desktop(setup_client):
    client, store = setup_client
    scope = ClientPermissions(chat_ids=["shared"], send=True).model_dump()
    assert (
        client.post("/mobile/pairing/invite", json={"permissions": scope}).status_code
        == 401
    )
    with TestClient(client.app, client=("127.0.0.1", 4321)) as desktop:
        response = desktop.post("/mobile/pairing/invite", json={"permissions": scope})
        assert response.status_code == 201
        invite = response.json()
        assert invite["approval"] == "phone"
        preview = client.post(
            "/mobile/pairing/preview", json={"pairing_id": invite["pairing_id"]}
        )
        assert preview.status_code == 200
        assert preview.json()["permissions"] == scope
        assert preview.headers["cache-control"] == "no-store"
        assert (
            client.post(
                f"/mobile/pairing/{invite['pairing_id']}/cancel", json={}
            ).status_code
            == 401
        )
        body = {
            "pairing_id": invite["pairing_id"],
            "invitation": invite["invitation"],
            "display_name": "Test phone",
            "platform": "android",
        }
        assert (
            client.post(
                "/mobile/pairing/claim",
                json={**body, "permissions": {"all_chats": True}},
            ).status_code
            == 400
        )
        assert client.post("/mobile/pairing/claim", json=body).status_code == 400
        body["confirm_permissions"] = True
        pickup = client.post("/mobile/pairing/claim", json=body).json()
        result = client.post(
            "/mobile/pairing/collect",
            json={
                "pairing_id": invite["pairing_id"],
                "pickup_secret": pickup["pickup_secret"],
            },
        ).json()
        assert result["status"] == "approved"
        assert result["device"]["permissions"] == scope
        client.headers["Authorization"] = f"Bearer {result['token']}"
        assert client.get("/mobile/client/chats/private").status_code == 403
        assert (
            client.post("/mobile/client/stop", json={"chat_id": "shared"}).status_code
            == 403
        )
        assert (
            desktop.post(
                f"/mobile/devices/{result['device']['device_id']}/revoke", json={}
            ).status_code
            == 200
        )
        assert client.get("/mobile/client/session").status_code == 401
        next_invite = desktop.post(
            "/mobile/pairing/invite", json={"permissions": scope}
        ).json()
        assert (
            desktop.post(
                f"/mobile/pairing/{next_invite['pairing_id']}/cancel", json={}
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/mobile/pairing/preview",
                json={"pairing_id": next_invite["pairing_id"]},
            ).status_code
            == 400
        )


def test_projects_respect_chat_scope(setup_client):
    client, store = setup_client
    for permissions, expected in [
        ({"chat_ids": ["shared"]}, ["p-shared"]),
        ({"all_chats": True}, ["p-shared", "p-private"]),
        ({}, []),
    ]:
        result = grant(store, **permissions)
        client.headers["Authorization"] = f"Bearer {result['token']}"
        response = client.get("/mobile/client/projects")
        assert response.status_code == 200
        assert [project["id"] for project in response.json()["projects"]] == expected
        store.revoke(result["device"]["device_id"])
        assert client.get("/mobile/client/projects").status_code == 401


def test_create_in_shared_project_only(setup_client, monkeypatch):
    client, store = setup_client
    result = grant(store, chat_ids=["shared"], create_chats=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"
    calls = []

    async def create(request):
        calls.append(await request.json())
        return JSONResponse({"id": "new", "title": "Mobile"}, status_code=201)

    monkeypatch.setattr("suzent.routes.chat_routes.create_chat", create)
    assert (
        client.post(
            "/mobile/client/chats", json={"project_id": "p-private"}
        ).status_code
        == 403
    )
    assert calls == []
    body = {"project_id": "p-shared", "title": "Mobile"}
    assert client.post("/mobile/client/chats", json=body).status_code == 201
    assert calls == [body]
    assert store.verify(result["token"]).permissions.permits_chat("new")


def test_model_selection_only_forwards_enabled_native_model(setup_client, monkeypatch):
    client, store = setup_client
    result = grant(store, chat_ids=["shared"], send=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"
    calls = []

    async def send(request):
        calls.append(await request.json())
        return JSONResponse({"chat_id": "shared"}, status_code=202)

    monkeypatch.setattr("suzent.routes.chat_routes.chat_send", send)
    body = {"chat_id": "shared", "message": "Hello", "model": "test/other"}
    assert (
        client.post(
            "/mobile/client/send", json={**body, "model": "disabled/model"}
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/mobile/client/send", json={**body, "chat_id": "private"}
        ).status_code
        == 403
    )
    assert calls == []
    assert client.post("/mobile/client/send", json=body).status_code == 202
    assert calls == [
        {
            "chat_id": "shared",
            "message": "Hello",
            "config": {"model": "test/other"},
            "sent_from": FROM_PHONE,
        }
    ]
    from suzent.api.resources import get_database

    get_database().get_chat("shared").config = {"runtime": "acp"}
    assert client.post("/mobile/client/send", json=body).status_code == 400
    assert len(calls) == 1


def test_composer_does_not_create_or_list_chats(setup_client, monkeypatch):
    client, store = setup_client
    result = grant(store, create_chats=True, send=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"

    def unexpected_database_access():
        pytest.fail("Opening an empty composer must not access stored conversations")

    monkeypatch.setattr("suzent.api.resources.get_database", unexpected_database_access)
    for _ in range(2):
        response = client.get("/mobile/client/composer")
        assert response.status_code == 200
        assert response.json() == {
            "id": "",
            "title": "",
            "messages": [],
            "model": "test/model",
            "models": ["test/model", "test/other"],
        }
    assert store.verify(result["token"]).permissions.chat_ids == []
    store.revoke(result["device"]["device_id"])
    assert client.get("/mobile/client/composer").status_code == 401


def test_confirm_pairing_requires_mobile_credential(setup_client):
    client, store = setup_client
    assert client.post("/mobile/client/pairing/confirm", json={}).status_code == 401
    result = grant(store, chat_ids=["shared"])
    client.headers["Authorization"] = f"Bearer {result['token']}"
    assert client.post("/mobile/client/pairing/confirm", json={}).status_code == 200
    store.revoke(result["device"]["device_id"])
    assert client.post("/mobile/client/pairing/confirm", json={}).status_code == 401


def test_steer_needs_send_and_stop_and_redirects_only_a_running_turn(
    setup_client, monkeypatch
):
    from suzent.api.resources import get_database

    client, store = setup_client
    calls = []
    running = {"shared": False}

    async def send(request):
        calls.append(("send", await request.json()))
        return JSONResponse({"chat_id": "shared"}, status_code=202)

    async def steer(request):
        calls.append(("steer", await request.json()))
        return JSONResponse({"chat_id": "shared"}, status_code=202)

    monkeypatch.setattr("suzent.routes.chat_routes.chat_send", send)
    monkeypatch.setattr("suzent.routes.chat_routes.steer_chat_send", steer)
    monkeypatch.setattr(
        "suzent.core.stream_registry.is_background_streaming",
        lambda chat_id: running.get(chat_id, False),
    )
    base = {"chat_id": "shared", "message": "Use the other file"}

    send_only = grant(store, chat_ids=["shared"], send=True)
    client.headers["Authorization"] = f"Bearer {send_only['token']}"
    assert client.post("/mobile/client/steer", json=base).status_code == 403

    result = grant(store, chat_ids=["shared"], send=True, stop=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"
    for body in (
        {**base, "message": "   "},
        {**base, "config": {"permission_mode": "auto"}},
        {**base, "attachments": ["0" * 32]},
        {**base, "client_run_token": "x"},
    ):
        assert client.post("/mobile/client/steer", json=body).status_code == 400
    assert (
        client.post("/mobile/client/steer", json={**base, "message": "/x"}).status_code
        == 403
    )
    assert (
        client.post(
            "/mobile/client/steer", json={**base, "chat_id": "private"}
        ).status_code
        == 403
    )
    assert calls == []

    running["shared"] = True
    redirect = {**base, "model": "test/other"}
    assert client.post("/mobile/client/steer", json=redirect).status_code == 202
    assert calls == [
        (
            "steer",
            {
                **base,
                "config": {"model": "test/other"},
                "sent_from": FROM_PHONE,
            },
        )
    ]
    assert get_database().get_chat("shared").config == {"model": "test/other"}

    # A turn that ended before the redirect arrived: the message starts the next one.
    running["shared"] = False
    assert client.post("/mobile/client/steer", json=base).status_code == 202
    assert calls[-1] == (
        "send",
        {**base, "config": {"model": "test/other"}, "sent_from": FROM_PHONE},
    )
    assert client.get("/mobile/client/session").json()["steer"] == 1


@pytest.mark.parametrize("status", [202, 409, 500])
def test_send_preserves_chat_config_and_saves_only_accepted_model(
    setup_client, monkeypatch, status
):
    from suzent.api.resources import get_database

    client, store = setup_client
    result = grant(store, chat_ids=["shared"], send=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"
    db = get_database()
    original = {"model": "test/model", "tools": [], "permission_mode": "default"}
    db.get_chat("shared").config = dict(original)
    calls = []

    async def send(request):
        calls.append(await request.json())
        return JSONResponse({}, status_code=status)

    monkeypatch.setattr("suzent.routes.chat_routes.chat_send", send)
    body = {"chat_id": "shared", "message": "Hello", "model": "test/other"}
    assert client.post("/mobile/client/send", json=body).status_code == status
    expected = {**original, "model": "test/other"}
    assert calls[0]["config"] == expected
    assert db.get_chat("shared").config == (expected if status == 202 else original)

    # Returning to this conversation and sending without an override must use
    # its saved model, not global preferences, and retain its tool settings.
    client.post("/mobile/client/send", json={"chat_id": "shared", "message": "Again"})
    assert calls[-1]["config"] == (expected if status == 202 else original)


def test_duplicate_mobile_send_does_not_replace_saved_model(setup_client, monkeypatch):
    from suzent.api.resources import get_database

    client, store = setup_client
    result = grant(store, chat_ids=["shared"], send=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"
    db = get_database()
    db.get_chat("shared").config = {"model": "test/model"}
    db.has_client_message = lambda *_: True

    async def send(request):
        return JSONResponse({}, status_code=202)

    monkeypatch.setattr("suzent.routes.chat_routes.chat_send", send)
    response = client.post(
        "/mobile/client/send",
        json={
            "chat_id": "shared",
            "message": "Hello",
            "model": "test/other",
            "client_message_id": "already-accepted",
        },
    )
    assert response.status_code == 202
    assert db.get_chat("shared").config == {"model": "test/model"}


@pytest.mark.parametrize(
    "config",
    [
        {"subagent_model": "test/other"},
        {"subagent_model": "test/model", "model": "test/other"},
    ],
)
def test_mobile_send_uses_subagent_model_unless_explicitly_changed(
    setup_client, monkeypatch, config
):
    from suzent.api.resources import get_database

    client, store = setup_client
    result = grant(store, chat_ids=["shared"], send=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"
    get_database().get_chat("shared").config = dict(config)
    calls = []

    async def send(request):
        calls.append(await request.json())
        return JSONResponse({}, status_code=202)

    monkeypatch.setattr("suzent.routes.chat_routes.chat_send", send)
    assert (
        client.post(
            "/mobile/client/send", json={"chat_id": "shared", "message": "Hello"}
        ).status_code
        == 202
    )
    assert calls[0]["config"]["model"] == "test/other"
    assert get_database().get_chat("shared").config["model"] == "test/other"


@pytest.mark.parametrize("action", ["retry", "edit", "fork"])
def test_message_actions_require_scoped_permissions(setup_client, action):
    client, store = setup_client
    result = grant(store, chat_ids=["shared"])
    client.headers["Authorization"] = f"Bearer {result['token']}"
    from suzent.api.resources import get_database

    get_database().get_chat("shared").messages = [{"role": "user", "content": "Hi"}]
    body = {"chat_id": "shared", "message_index": 0, "action": action, "text": "Edited"}
    assert client.post("/mobile/client/message-action", json=body).status_code == 403
    assert (
        client.post(
            "/mobile/client/message-action", json={**body, "chat_id": "private"}
        ).status_code
        == 403
    )


@pytest.mark.parametrize(
    "action,expected", [("retry", "/retry"), ("edit", "/retry-edit Updated")]
)
def test_message_actions_replay_only_latest_turn(
    setup_client, monkeypatch, action, expected
):
    client, store = setup_client
    result = grant(store, chat_ids=["shared"], send=True, manage_chats=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"
    from suzent.api.resources import get_database

    record = get_database().get_chat("shared")
    record.messages = [
        {"role": "user", "content": "Earlier"},
        {"role": "user", "content": "Latest"},
    ]
    record.config = {"model": "test/other"}
    monkeypatch.setattr(
        "suzent.core.retry.load_retry_checkpoint",
        lambda _: SimpleNamespace(
            user_message=record.messages[-1]["content"],
            config_snapshot={"_retry_revision": 0},
        ),
    )
    calls = []

    async def send(request):
        calls.append(await request.json())
        return JSONResponse({"chat_id": "shared"}, status_code=202)

    monkeypatch.setattr("suzent.routes.chat_routes.chat_send", send)
    body = {
        "chat_id": "shared",
        "message_index": 0,
        "action": action,
        "text": "Updated",
    }
    assert client.post("/mobile/client/message-action", json=body).status_code == 409
    assert not calls
    assert (
        client.post(
            "/mobile/client/message-action", json={**body, "message_index": 1}
        ).status_code
        == 202
    )
    assert calls == [
        {
            "chat_id": "shared",
            "message": expected,
            "config": {"model": "test/other", "_retry_expected_revision": 0},
            "sent_from": FROM_PHONE,
        }
    ]
    monkeypatch.setattr(
        "suzent.core.stream_registry.is_background_streaming", lambda _: True
    )
    assert (
        client.post(
            "/mobile/client/message-action", json={**body, "message_index": 1}
        ).status_code
        == 409
    )
    assert len(calls) == 1


@pytest.mark.parametrize("tool_continuation", [False, True])
def test_mobile_message_fork_grants_access_only_to_requesting_device(
    setup_client, monkeypatch, tool_continuation
):
    client, store = setup_client
    result = grant(store, chat_ids=["shared"], create_chats=True)
    other = grant(store, chat_ids=["shared"], create_chats=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"
    from suzent.api.resources import get_database

    messages = [
        {"role": "user", "content": "Question"},
        {"role": "assistant", "content": "Answer"},
    ]
    if tool_continuation:
        messages[-1]["tool_calls"] = [{"id": "call-1"}]
        messages.extend(
            [
                {"role": "tool", "content": "Tool result", "tool_call_id": "call-1"},
                {"role": "assistant", "content": "Final answer"},
            ]
        )
    expected_boundary = len(messages)
    messages.extend(
        [
            {"role": "user", "content": "Next turn"},
            {"role": "assistant", "content": "Next answer"},
        ]
    )
    get_database().get_chat("shared").messages = messages
    calls = []

    def fork(chat_id, *, message_index):
        from suzent.core.fork import _validate_assistant_message_boundary

        _validate_assistant_message_boundary(messages, message_index)
        calls.append((chat_id, message_index))
        return "forked", []

    monkeypatch.setattr("suzent.core.fork.fork_chat", fork)
    response = client.post(
        "/mobile/client/message-action",
        json={"chat_id": "shared", "message_index": 1, "action": "fork"},
    )
    assert response.json() == {"chat_id": "forked"}
    assert calls == [("shared", expected_boundary)]
    assert store.verify(result["token"]).permissions.permits_chat("forked")
    assert not store.verify(other["token"]).permissions.permits_chat("forked")


@pytest.mark.parametrize(
    "override,expected_status",
    [
        ({"text": "  /model unwanted"}, 403),
        ({"model": "disabled/model"}, 400),
        ({"model": "test/other"}, 202),
    ],
)
def test_message_edit_checks_commands_and_model(
    setup_client, monkeypatch, override, expected_status
):
    from suzent.api.resources import get_database

    client, store = setup_client
    result = grant(store, chat_ids=["shared"], send=True, manage_chats=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"
    record = get_database().get_chat("shared")
    record.messages = [{"role": "user", "content": "Question"}]
    record.config = {"model": "test/model"}
    monkeypatch.setattr(
        "suzent.core.retry.load_retry_checkpoint",
        lambda _: SimpleNamespace(
            user_message=record.messages[-1]["content"],
            config_snapshot={"_retry_revision": 0},
        ),
    )
    calls = []

    async def send(request):
        calls.append(await request.json())
        return JSONResponse({"chat_id": "shared"}, status_code=202)

    monkeypatch.setattr("suzent.routes.chat_routes.chat_send", send)
    response = client.post(
        "/mobile/client/message-action",
        json={
            "chat_id": "shared",
            "message_index": 0,
            "action": "edit",
            "text": "Updated",
            **override,
        },
    )
    assert response.status_code == expected_status
    if expected_status == 202:
        assert calls[0]["config"]["model"] == "test/other"
        assert record.config["model"] == "test/other"
    else:
        assert not calls
        assert record.config["model"] == "test/model"


def test_mobile_retry_rejects_acp_runtime(setup_client):
    from suzent.api.resources import get_database

    client, store = setup_client
    result = grant(store, chat_ids=["shared"], send=True, manage_chats=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"
    record = get_database().get_chat("shared")
    record.messages = [{"role": "user", "content": "Question"}]
    record.config = {"runtime": "acp"}
    assert (
        client.post(
            "/mobile/client/message-action",
            json={"chat_id": "shared", "message_index": 0, "action": "retry"},
        ).status_code
        == 400
    )


@pytest.mark.parametrize("trigger", ["system_triggered", "trigger", "assistant", None])
@pytest.mark.parametrize("action", ["retry", "edit"])
def test_mobile_replay_rejects_automation_or_stale_checkpoint(
    setup_client, monkeypatch, trigger, action
):
    from suzent.api.resources import get_database

    client, store = setup_client
    result = grant(store, chat_ids=["shared"], send=True, manage_chats=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"
    record = get_database().get_chat("shared")
    record.messages = [
        {"role": "user", "content": "Human prompt"},
        {"role": "assistant", "content": "Answer"},
    ]
    if trigger == "assistant":
        record.messages.append(
            {"role": "assistant", "content": "Autonomous goal result"}
        )
    elif trigger:
        record.messages.extend(
            [
                {"role": trigger, "content": "Scheduled task"},
                {"role": "assistant", "content": "Automation result"},
            ]
        )
    checkpoint = SimpleNamespace(
        user_message="Human prompt" if trigger else "Older prompt",
        config_snapshot={"_retry_revision": 0},
    )
    monkeypatch.setattr("suzent.core.retry.load_retry_checkpoint", lambda _: checkpoint)

    async def send(request):
        pytest.fail("A stale retry checkpoint must never be applied")

    monkeypatch.setattr("suzent.routes.chat_routes.chat_send", send)
    response = client.post(
        "/mobile/client/message-action",
        json={
            "chat_id": "shared",
            "message_index": 0 if action == "edit" else len(record.messages) - 1,
            "action": action,
            "text": "Edited prompt",
        },
    )
    assert response.status_code == 409


def test_mobile_retry_allows_one_complete_tool_turn(setup_client, monkeypatch):
    from suzent.api.resources import get_database

    client, store = setup_client
    result = grant(store, chat_ids=["shared"], send=True, manage_chats=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"
    record = get_database().get_chat("shared")
    record.messages = [
        {"role": "user", "content": "Question"},
        {"role": "assistant", "content": "Working", "tool_calls": [{"id": "tool-1"}]},
        {"role": "tool", "content": "Result", "tool_call_id": "tool-1"},
        {"role": "assistant", "content": "Final answer"},
    ]
    monkeypatch.setattr(
        "suzent.core.retry.load_retry_checkpoint",
        lambda _: SimpleNamespace(
            user_message="Question", config_snapshot={"_retry_revision": 0}
        ),
    )

    async def send(request):
        return JSONResponse({"chat_id": "shared"}, status_code=202)

    monkeypatch.setattr("suzent.routes.chat_routes.chat_send", send)
    response = client.post(
        "/mobile/client/message-action",
        json={"chat_id": "shared", "message_index": 3, "action": "retry"},
    )
    assert response.status_code == 202


@pytest.mark.parametrize("checkpoint_revision", [None, 0])
@pytest.mark.parametrize("action", ["retry", "edit"])
def test_mobile_replay_rejects_hidden_state_changes(
    setup_client, monkeypatch, checkpoint_revision, action
):
    from suzent.api.resources import get_database

    client, store = setup_client
    result = grant(store, chat_ids=["shared"], send=True, manage_chats=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"
    record = get_database().get_chat("shared")
    record.state_revision = 1
    record.messages = [
        {"role": "user", "content": "Question"},
        {"role": "assistant", "content": "Answer"},
    ]
    snapshot = (
        {} if checkpoint_revision is None else {"_retry_revision": checkpoint_revision}
    )
    monkeypatch.setattr(
        "suzent.core.retry.load_retry_checkpoint",
        lambda _: SimpleNamespace(user_message="Question", config_snapshot=snapshot),
    )

    async def send(request):
        pytest.fail("A transcript-hidden state change must invalidate replay")

    monkeypatch.setattr("suzent.routes.chat_routes.chat_send", send)
    response = client.post(
        "/mobile/client/message-action",
        json={
            "chat_id": "shared",
            "message_index": 0 if action == "edit" else 1,
            "action": action,
            "text": "Edited",
        },
    )
    assert response.status_code == 409


def test_attachments_are_sent_by_issued_id_only(setup_client, monkeypatch):
    client, store = setup_client
    result = grant(store, chat_ids=["shared", "private"], send=True)
    other = grant(store, chat_ids=["shared"], send=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"
    monkeypatch.setattr(
        "suzent.api.resources.attachment_registry", AttachmentRegistry()
    )
    saved = []

    async def save_uploads(chat_id, files):
        names = [file.filename for file in files]
        saved.append((chat_id, names))
        return [
            {
                "id": "meta",
                "filename": name,
                "path": f"/workspace/uploads/{name}",
                "size": 3,
                "mime_type": "image/jpeg",
                "uploaded_at": "now",
            }
            for name in names
        ]

    monkeypatch.setattr("suzent.routes.sandbox_routes.save_uploads", save_uploads)
    calls = []

    async def send(request):
        calls.append(await request.json())
        return JSONResponse({"chat_id": "shared"}, status_code=202)

    monkeypatch.setattr("suzent.routes.chat_routes.chat_send", send)
    session = client.get("/mobile/client/session").json()
    assert session["attachments"] == 1
    assert session["desktop_name"] == socket.gethostname()[:100]

    photo = {"files": ("photo.jpg", b"abc", "image/jpeg")}
    response = client.post("/mobile/client/upload?chat_id=shared", files=photo)
    assert response.status_code == 200
    attachment = response.json()["attachments"][0]
    assert attachment["filename"] == "photo.jpg"
    assert "path" not in attachment
    assert saved == [("shared", ["photo.jpg"])]

    body = {"chat_id": "shared", "attachments": [attachment["id"]]}
    assert client.post("/mobile/client/send", json=body).status_code == 202
    assert calls[-1]["files"][0]["path"] == "/workspace/uploads/photo.jpg"
    assert calls[-1]["message"] == ""

    assert (
        client.post(
            "/mobile/client/send", json={**body, "chat_id": "private"}
        ).status_code
        == 400
    )
    client.headers["Authorization"] = f"Bearer {other['token']}"
    assert client.post("/mobile/client/send", json=body).status_code == 400
    assert (
        client.post(
            "/mobile/client/send", json={**body, "attachments": ["0" * 32]}
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/mobile/client/send", json={"chat_id": "shared", "message": " "}
        ).status_code
        == 400
    )
    assert (
        client.post("/mobile/client/upload?chat_id=private", files=photo).status_code
        == 403
    )
    assert len(calls) == 1


def test_upload_requires_send_permission_and_bounded_size(setup_client, monkeypatch):
    client, store = setup_client
    result = grant(store, chat_ids=["shared"])
    client.headers["Authorization"] = f"Bearer {result['token']}"
    photo = {"files": ("photo.jpg", b"abc", "image/jpeg")}
    assert (
        client.post("/mobile/client/upload?chat_id=shared", files=photo).status_code
        == 403
    )
    sender = grant(store, chat_ids=["shared"], send=True)
    client.headers["Authorization"] = f"Bearer {sender['token']}"
    monkeypatch.setattr("suzent.api.resources.MAX_UPLOAD_BYTES", 10)
    assert (
        client.post(
            "/mobile/client/upload?chat_id=shared",
            files={"files": ("big.bin", b"x" * 100, "application/octet-stream")},
        ).status_code
        == 413
    )
    assert client.post("/mobile/client/upload?chat_id=shared").status_code in (
        400,
        411,
        413,
    )


def test_attachment_registry_expires_entries(monkeypatch):
    now = [100.0]
    monkeypatch.setattr("suzent.mobile.attachments.time.monotonic", lambda: now[0])
    registry = AttachmentRegistry(ttl=10)
    first = registry.issue("device", "chat", {"filename": "a"})
    assert registry.resolve("device", "chat", [first]) == [{"filename": "a"}]
    assert registry.resolve("device", "other", [first]) is None
    now[0] = 111.0
    assert registry.resolve("device", "chat", [first]) is None


def test_operator_can_replace_permissions_without_repairing(
    setup_client: tuple[TestClient, PairingStore],
) -> None:
    client, store = setup_client
    result = grant(store, all_chats=True, send=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"
    url = f"/mobile/devices/{result['device']['device_id']}/permissions"
    permissions = ClientPermissions(chat_ids=["shared"], manage_chats=True).model_dump()
    assert client.post(url, json={"permissions": permissions}).status_code == 401
    with TestClient(client.app, client=("127.0.0.1", 4321)) as desktop:
        response = desktop.post(url, json={"permissions": permissions})
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        assert (
            desktop.post(
                "/mobile/devices/missing/permissions", json={"permissions": permissions}
            ).status_code
            == 404
        )
    assert store.verify(result["token"]).permissions.model_dump() == permissions
    assert [
        chat["id"] for chat in client.get("/mobile/client/chats").json()["chats"]
    ] == ["shared"]
    assert (
        client.post(
            "/mobile/client/send", json={"chat_id": "shared", "message": "hello"}
        ).status_code
        == 403
    )


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"permissions": None},
        {"permissions": {"send": "true"}},
        {"permissions": {"unknown": True}},
        {"permissions": {"chat_ids": [1]}},
        {"permissions": {}, "extra": True},
    ],
)
def test_permission_update_rejects_invalid_body(
    setup_client: tuple[TestClient, PairingStore], body: dict[str, object]
) -> None:
    client, store = setup_client
    result = grant(store, all_chats=True)
    url = f"/mobile/devices/{result['device']['device_id']}/permissions"
    with TestClient(client.app, client=("127.0.0.1", 4321)) as desktop:
        assert desktop.post(url, json=body).status_code == 400
    assert store.verify(result["token"]).permissions.all_chats


def test_navigation_redacts_unshared_parent(
    setup_client: tuple[TestClient, PairingStore],
) -> None:
    client, store = setup_client
    from suzent.api.resources import get_database

    db = get_database()
    db.get_chat("shared").config = {"platform": "subagent", "parent_chat_id": "private"}
    for permissions, expected in [
        ({"chat_ids": ["shared"]}, None),
        ({"all_chats": True}, "private"),
    ]:
        result = grant(store, **permissions)
        client.headers["Authorization"] = f"Bearer {result['token']}"
        rows = client.get("/mobile/client/chats").json()["chats"]
        row = next(row for row in rows if row["id"] == "shared")
        assert row["platform"] == "subagent"
        assert row["parentChatId"] == expected


def test_navigation_reports_unread_replies(
    setup_client: tuple[TestClient, PairingStore],
) -> None:
    client, store = setup_client
    from suzent.api.resources import get_database

    get_database().get_chat("shared").config = {"unread_count": 2}
    result = grant(store, chat_ids=["shared"])
    client.headers["Authorization"] = f"Bearer {result['token']}"
    rows = client.get("/mobile/client/chats").json()["chats"]
    assert [(row["id"], row["unreadCount"]) for row in rows] == [("shared", 2)]


def test_chat_summaries_report_when_each_chat_last_changed(
    setup_client: tuple[TestClient, PairingStore],
) -> None:
    client, store = setup_client
    result = grant(store, chat_ids=["shared"])
    client.headers["Authorization"] = f"Bearer {result['token']}"
    rows = client.get("/mobile/client/chats").json()["chats"]
    assert [(row["id"], row["updatedAt"]) for row in rows] == [
        ("shared", "2026-10-07T12:00:00")
    ]


def test_scheduled_tasks_are_scoped_and_safe(
    setup_client: tuple[TestClient, PairingStore],
) -> None:
    client, store = setup_client
    from suzent.api.resources import get_database
    from datetime import datetime

    db = get_database()

    def job(
        id: int, mode: str, chat_id: str | None, source: str = "user"
    ) -> SimpleNamespace:
        return SimpleNamespace(
            id=id,
            name=f"Task {id}",
            context_mode=mode,
            chat_id=chat_id,
            active=True,
            next_run_at=datetime(2026, 10, 7, 12, 30),
            last_run_at=None,
            last_error="private error",
            prompt="private prompt",
            source=source,
        )

    db.list_cron_jobs = lambda: [
        job(1, "bound", "shared"),
        job(2, "bound", "private"),
        job(3, "isolated", None),
        # Heartbeats are desktop-only rows; Regent-bound user tasks stay visible.
        job(4, "bound", "shared", source="heartbeat"),
        job(5, "bound", "focal-suzent"),
    ]
    for permissions, expected in [
        ({"chat_ids": ["shared"]}, ["1"]),
        ({"all_chats": True}, ["1", "2", "3", "5"]),
        ({}, []),
    ]:
        result = grant(store, **permissions)
        client.headers["Authorization"] = f"Bearer {result['token']}"
        response = client.get("/mobile/client/scheduled-tasks")
        assert response.status_code == 200
        tasks = response.json()["tasks"]
        assert [task["id"] for task in tasks] == expected
        assert all("prompt" not in task and "lastError" not in task for task in tasks)
        # Desktop parity: the two timestamps that decide whether a failure is already handled.
        assert all(
            "chatUpdatedAt" in task and "lastRunFinishedAt" in task for task in tasks
        )
        finished = {task["id"]: task["lastRunFinishedAt"] for task in tasks}
        if "1" in finished:
            assert finished["1"] is not None
        assert "4" not in {task["id"] for task in tasks}  # heartbeat rows never surface
        if tasks:
            assert tasks[0]["chatId"] == "shared"
            assert tasks[0]["hasError"] is True
            assert datetime.fromisoformat(tasks[0]["nextRunAt"]).utcoffset() is not None
        if len(tasks) == 4:
            assert tasks[-1]["id"] == "5"
    store.revoke(result["device"]["device_id"])
    assert client.get("/mobile/client/scheduled-tasks").status_code == 401


def test_regent_discovery_requires_all_chats_and_does_not_activate(
    setup_client: tuple[TestClient, PairingStore],
) -> None:
    client, store = setup_client
    result = grant(store, all_chats=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"
    rows = client.get("/mobile/client/chats").json()["chats"]
    assert rows[0] == {
        "id": "focal-suzent",
        "title": "Regent",
        "platform": "focal",
        "isRunning": False,
        "regent": {
            "waiting": 0,
            "running": 0,
            "unread": 0,
            "lastMessage": None,
            "lastMessageAt": None,
            "hasBlockingWait": False,
        },
    }
    assert sum(row["id"] == "focal-suzent" for row in rows) == 1
    from suzent.api.resources import get_database

    assert get_database().get_chat("focal-suzent") is None
    assert (
        client.post(
            "/mobile/client/send",
            json={"chat_id": "focal-suzent", "message": "Start work"},
        ).status_code
        == 403
    )


def test_regent_explicit_chat_grant_cannot_bypass_global_scope(
    setup_client: tuple[TestClient, PairingStore],
) -> None:
    client, store = setup_client
    result = grant(
        store,
        chat_ids=["shared", "focal-suzent"],
        send=True,
        stop=True,
        manage_chats=True,
        approve_tools=True,
    )
    client.headers["Authorization"] = f"Bearer {result['token']}"
    assert not any(
        row["id"] == "focal-suzent"
        for row in client.get("/mobile/client/chats").json()["chats"]
    )
    for path in (
        "/mobile/client/chats/focal-suzent",
        "/mobile/client/chats/focal-suzent/approvals",
    ):
        assert client.get(path).status_code == 403
    for path, body in (
        ("send", {"chat_id": "focal-suzent", "message": "Start work"}),
        ("stop", {"chat_id": "focal-suzent"}),
        ("live", {"chat_id": "focal-suzent"}),
    ):
        assert client.post(f"/mobile/client/{path}", json=body).status_code == 403
    assert client.post("/mobile/client/chats/focal-suzent/read").status_code == 403


def test_regent_status_and_read_receipt_use_existing_singleton(
    setup_client: tuple[TestClient, PairingStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, store = setup_client
    from suzent.api.resources import get_database

    db = get_database()
    original = db.get_chat
    focal = SimpleNamespace(
        id="focal-suzent", title="Regent", config={"platform": "focal"}
    )
    monkeypatch.setattr(
        db,
        "get_chat",
        lambda chat_id: focal if chat_id == focal.id else original(chat_id),
    )
    monkeypatch.setattr(
        "suzent.api.resources.focal_status",
        lambda: {
            "running": True,
            "waiting": 2,
            "unread": 3,
            "lastMessageAt": "2026-10-29T12:00:00Z",
            "waitingByChat": {"private": 1},
        },
    )
    marked: list[str] = []
    monkeypatch.setattr(db, "mark_chat_read", marked.append, raising=False)
    result = grant(store, all_chats=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"
    row = client.get("/mobile/client/chats").json()["chats"][0]
    assert row["isRunning"] is True
    assert row["regent"] == {
        "waiting": 2,
        "running": 0,
        "unread": 3,
        "lastMessage": None,
        "lastMessageAt": "2026-10-29T12:00:00Z",
        "hasBlockingWait": False,
    }
    assert marked == []
    assert client.post("/mobile/client/chats/focal-suzent/read").status_code == 200
    assert marked == ["focal-suzent"]
    store.set_permissions(
        result["device"]["device_id"], ClientPermissions(chat_ids=["shared"])
    )
    assert client.post("/mobile/client/chats/focal-suzent/read").status_code == 403


@pytest.mark.parametrize("action", ["pin", "unpin", "rename", "move", "delete"])
def test_regent_cannot_be_managed_as_ordinary_chat(
    setup_client: tuple[TestClient, PairingStore], action: str
) -> None:
    client, store = setup_client
    result = grant(store, all_chats=True, manage_chats=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"
    assert (
        client.post(
            "/mobile/client/manage",
            json={
                "chat_id": "focal-suzent",
                "action": action,
                "value": "other",
            },
        ).status_code
        == 403
    )


@pytest.mark.parametrize("action", ["retry", "edit", "fork"])
def test_regent_cannot_be_replayed_or_forked(
    setup_client: tuple[TestClient, PairingStore], action: str
) -> None:
    client, store = setup_client
    result = grant(
        store, all_chats=True, send=True, create_chats=True, manage_chats=True
    )
    client.headers["Authorization"] = f"Bearer {result['token']}"
    assert (
        client.post(
            "/mobile/client/message-action",
            json={
                "chat_id": "focal-suzent",
                "action": action,
                "message_index": 0,
            },
        ).status_code
        == 403
    )


def test_regent_accepts_attachments_upload_and_send(
    setup_client: tuple[TestClient, PairingStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, store = setup_client
    scoped = grant(store, chat_ids=["shared"], send=True)
    client.headers["Authorization"] = f"Bearer {scoped['token']}"
    assert (
        client.post(
            "/mobile/client/upload?chat_id=focal-suzent",
            files={"files": ("note.txt", b"example")},
        ).status_code
        == 403
    )

    result = grant(store, all_chats=True, send=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"
    monkeypatch.setattr(
        "suzent.api.resources.attachment_registry", AttachmentRegistry()
    )
    from suzent.api.resources import get_database

    db = get_database()
    original = db.get_chat
    created_focal: list[object] = []

    def create_focal():
        chat = SimpleNamespace(
            id="focal-suzent",
            title="Regent",
            config={"platform": "focal", "model": "test/model"},
        )
        created_focal.append(chat)
        return chat

    monkeypatch.setattr("suzent.api.resources.get_or_create_focal_chat", create_focal)
    monkeypatch.setattr(
        db,
        "get_chat",
        lambda chat_id: (
            (created_focal[0] if created_focal else None)
            if chat_id == "focal-suzent"
            else original(chat_id)
        ),
    )
    saved = []

    async def save_uploads(chat_id, files):
        names = [file.filename for file in files]
        saved.append((chat_id, names))
        return [
            {
                "id": "meta",
                "filename": name,
                "path": f"/workspace/uploads/{name}",
                "size": 7,
                "mime_type": "text/plain",
                "uploaded_at": "now",
            }
            for name in names
        ]

    monkeypatch.setattr("suzent.routes.sandbox_routes.save_uploads", save_uploads)
    calls = []

    async def send(request):
        calls.append(await request.json())
        return JSONResponse({"chat_id": "focal-suzent"}, status_code=202)

    monkeypatch.setattr("suzent.routes.chat_routes.chat_send", send)
    monkeypatch.setattr(db, "merge_chat_config", lambda *_args, **_kwargs: True)

    upload_resp = client.post(
        "/mobile/client/upload?chat_id=focal-suzent",
        files={"files": ("note.txt", b"example", "text/plain")},
    )
    assert upload_resp.status_code == 200
    assert len(created_focal) == 1
    attachment = upload_resp.json()["attachments"][0]
    assert attachment["filename"] == "note.txt"
    assert saved == [("focal-suzent", ["note.txt"])]

    send_resp = client.post(
        "/mobile/client/send",
        json={"chat_id": "focal-suzent", "attachments": [attachment["id"]]},
    )
    assert send_resp.status_code == 202
    assert calls[-1]["chat_id"] == "focal-suzent"
    assert calls[-1]["files"][0]["path"] == "/workspace/uploads/note.txt"


def test_regent_detail_and_send_reuse_desktop_singleton(
    setup_client: tuple[TestClient, PairingStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, store = setup_client
    from suzent.api.resources import get_database

    db = get_database()
    original = db.get_chat
    focal = SimpleNamespace(
        id="focal-suzent",
        title="Regent",
        config={"platform": "focal", "model": "test/model"},
    )
    monkeypatch.setattr(
        db,
        "get_chat",
        lambda chat_id: focal if chat_id == focal.id else original(chat_id),
    )
    monkeypatch.setattr("suzent.api.resources.focal_status", lambda: {"waiting": 1})

    async def detail(chat_id: str, *, include_runtime: bool = True) -> dict:
        assert chat_id == focal.id
        assert include_runtime is False
        return {"id": focal.id, "title": "Regent", "messages": [], "isRunning": False}

    sent: list[dict[str, object]] = []

    async def send(request: Request) -> JSONResponse:
        sent.append(await request.json())
        return JSONResponse({"ok": True}, status_code=202)

    def merge_config(chat_id: str, updates: dict[str, object]) -> bool:
        assert chat_id == focal.id
        focal.config.update(updates)
        return True

    monkeypatch.setattr(db, "merge_chat_config", merge_config)
    monkeypatch.setattr("suzent.routes.chat_routes.load_chat_payload", detail)
    monkeypatch.setattr("suzent.routes.chat_routes.chat_send", send)
    result = grant(store, all_chats=True, send=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"
    detail_response = client.get("/mobile/client/chats/focal-suzent")
    assert detail_response.status_code == 200
    assert detail_response.json()["platform"] == "focal"
    assert detail_response.json()["projectId"] is None
    assert detail_response.json()["regent"]["waiting"] == 1
    assert (
        client.post(
            "/mobile/client/send",
            json={"chat_id": focal.id, "message": "Continue the project"},
        ).status_code
        == 202
    )
    assert sent[0]["chat_id"] == focal.id
    assert sent[0]["config"]["platform"] == "focal"


def test_forget_pairing_revokes_only_the_calling_device(setup_client):
    client, store = setup_client
    assert client.post("/mobile/client/pairing/forget", json={}).status_code == 401
    kept = grant(store, chat_ids=["shared"])
    forgotten = grant(store, chat_ids=["shared"])
    client.headers["Authorization"] = f"Bearer {forgotten['token']}"
    assert client.post("/mobile/client/pairing/forget", json={}).status_code == 200
    assert store.verify(forgotten["token"]) is None
    assert store.verify(kept["token"]) is not None
    assert [d["device_id"] for d in store.devices()] == [kept["device"]["device_id"]]


def test_capabilities_advertise_installation_id_for_claims(setup_client):
    client, _ = setup_client
    assert client.get("/mobile/capabilities").json()["installation_id"] == 1


@pytest.mark.parametrize(
    ("permissions", "chat_id"),
    [
        ({"chat_ids": ["shared"], "stop": True}, "shared"),
        ({"chat_ids": ["shared"], "send": True}, "shared"),
        ({"chat_ids": ["shared"], "send": True, "stop": True}, "private"),
        ({"all_chats": True, "send": True, "stop": True}, "missing"),
        ({"all_chats": True, "send": True, "stop": True}, ""),
    ],
)
def test_voice_requires_shared_existing_chat_and_task_permissions(
    setup_client, permissions, chat_id
):
    from starlette.websockets import WebSocketDisconnect

    client, store = setup_client
    result = grant(store, **permissions)
    with pytest.raises(WebSocketDisconnect) as failure:
        with client.websocket_connect(
            f"/mobile/client/voice?chat_id={chat_id}",
            headers={"Authorization": f"Bearer {result['token']}"},
        ):
            pytest.fail("Unauthorized voice connection accepted")
    assert failure.value.code == 1008


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer invalid"}])
def test_voice_never_accepts_missing_or_host_credentials(setup_client, headers):
    from starlette.websockets import WebSocketDisconnect

    client, _ = setup_client
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(
            "/mobile/client/voice?chat_id=shared", headers=headers
        ):
            pytest.fail("Unauthenticated voice connection accepted")


def test_voice_stream_reuses_bridge_and_revocation_releases_it(setup_client):
    from threading import Event

    from starlette.websockets import WebSocketDisconnect

    client, store = setup_client
    result = grant(store, chat_ids=["shared"], send=True, stop=True)
    released = Event()

    class Bridge:
        def __init__(self, websocket, chat_id):
            self.websocket = websocket
            assert chat_id == "shared"

        async def run(self):
            try:
                await self.websocket.send_json({"type": "ready"})
                audio = await self.websocket.receive_bytes()
                await self.websocket.send_bytes(audio)
                await asyncio.Event().wait()
            finally:
                released.set()

    client.app.state.voice_bridge_factory = Bridge
    with client.websocket_connect(
        "/mobile/client/voice?chat_id=shared",
        headers={"Authorization": f"Bearer {result['token']}"},
    ) as websocket:
        assert websocket.receive_json() == {"type": "ready"}
        websocket.send_bytes(b"\x01\x00\x02\x00")
        assert websocket.receive_bytes() == b"\x01\x00\x02\x00"
        store.revoke(result["device"]["device_id"])
        with pytest.raises(WebSocketDisconnect) as failure:
            websocket.receive_json()
        assert failure.value.code == 1008
    assert released.wait(2)


def _voice_new_chat_setup(client, monkeypatch, *, delegated: bool):
    """Let the fake database create and delete chats, and fake a call."""
    from suzent.api import resources

    db = resources.get_database()
    records = db.get_chat.__self__
    created: list[dict] = []

    def create_chat(*, title, config, project_id=None, **_):
        chat_id = f"voice-{len(created) + 1}"
        created.append({"id": chat_id, "project_id": project_id})
        records[chat_id] = SimpleNamespace(
            id=chat_id, title=title, config=config, messages=[], state_revision=0
        )
        return chat_id

    db.create_chat = create_chat
    db.delete_chat = lambda chat_id: records.pop(chat_id, None) is not None
    monkeypatch.setattr("suzent.routes.voice_routes.get_database", lambda: db)

    class Bridge:
        def __init__(self, websocket, chat_id):
            self.websocket = websocket
            self.chat_id = chat_id
            self.router = SimpleNamespace(delegated=delegated)

        async def run(self):
            await self.websocket.send_json({"type": "ready", "chat_id": self.chat_id})
            await self.websocket.receive_json()

    client.app.state.voice_bridge_factory = Bridge
    return records, created


@pytest.mark.parametrize("delegated", [False, True])
def test_voice_without_a_chat_creates_one_and_drops_it_if_unused(
    setup_client, monkeypatch, delegated
):
    client, store = setup_client
    result = grant(store, chat_ids=["shared"], send=True, stop=True, create_chats=True)
    records, created = _voice_new_chat_setup(client, monkeypatch, delegated=delegated)
    with client.websocket_connect(
        "/mobile/client/voice?project_id=p-shared",
        headers={"Authorization": f"Bearer {result['token']}"},
    ) as websocket:
        ready = websocket.receive_json()
        assert ready == {"type": "ready", "chat_id": "voice-1"}
        assert "voice-1" in store.verify(result["token"]).permissions.chat_ids
        websocket.send_json({"type": "stop"})
    assert created == [{"id": "voice-1", "project_id": "p-shared"}]
    assert ("voice-1" in records) is delegated


def test_voice_drops_unused_chat_on_abrupt_disconnect(setup_client, monkeypatch):
    """Cleanup still runs even when the ASGI task is cancelled before bridge exit."""
    client, store = setup_client
    result = grant(store, chat_ids=["shared"], send=True, stop=True, create_chats=True)
    records, created = _voice_new_chat_setup(client, monkeypatch, delegated=False)

    class HangingBridge:
        def __init__(self, websocket, chat_id):
            self.websocket = websocket
            self.chat_id = chat_id
            self.router = SimpleNamespace(delegated=False)

        async def run(self):
            await self.websocket.send_json({"type": "ready", "chat_id": self.chat_id})
            await asyncio.Future()

    client.app.state.voice_bridge_factory = HangingBridge
    with client.websocket_connect(
        "/mobile/client/voice?project_id=p-shared",
        headers={"Authorization": f"Bearer {result['token']}"},
    ) as websocket:
        assert websocket.receive_json() == {"type": "ready", "chat_id": "voice-1"}
    assert created == [{"id": "voice-1", "project_id": "p-shared"}]
    assert "voice-1" not in records


def test_voice_new_chat_needs_create_permission_and_a_shared_project(
    setup_client, monkeypatch
):
    from starlette.websockets import WebSocketDisconnect

    client, store = setup_client
    records, created = _voice_new_chat_setup(client, monkeypatch, delegated=False)
    allowed = grant(store, chat_ids=["shared"], send=True, stop=True, create_chats=True)
    for token, query in (
        (grant(store, chat_ids=["shared"], send=True, stop=True)["token"], ""),
        (allowed["token"], "?project_id=p-private"),
    ):
        with pytest.raises(WebSocketDisconnect) as failure:
            with client.websocket_connect(
                f"/mobile/client/voice{query}",
                headers={"Authorization": f"Bearer {token}"},
            ):
                pytest.fail("Voice created a chat it was not allowed to")
        assert failure.value.code == 1008
    assert created == []


def test_session_advertises_voice_new_chat(setup_client):
    client, store = setup_client
    result = grant(store, chat_ids=["shared"])
    client.headers["Authorization"] = f"Bearer {result['token']}"
    assert client.get("/mobile/client/session").json()["voice_new_chat"] == 1


def test_session_names_the_desktop_device_key(setup_client, monkeypatch):
    client, store = setup_client
    result = grant(store, chat_ids=["shared"])
    client.headers["Authorization"] = f"Bearer {result['token']}"
    desktop = SimpleNamespace(device=SimpleNamespace(public_hex="08011220" + "ab" * 32))
    monkeypatch.setattr("suzent.routes.mobile_routes.identity_store", lambda: desktop)
    assert client.get("/mobile/client/session").json()["device_key"] == (
        "08011220" + "ab" * 32
    )
    monkeypatch.setattr("suzent.routes.mobile_routes.identity_store", lambda: None)
    assert "device_key" not in client.get("/mobile/client/session").json()


def test_voice_rejects_browser_origin(setup_client):
    from starlette.websockets import WebSocketDisconnect

    client, store = setup_client
    result = grant(store, chat_ids=["shared"], send=True, stop=True)
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(
            "/mobile/client/voice?chat_id=shared",
            headers={
                "Authorization": f"Bearer {result['token']}",
                "Origin": "https://untrusted.example",
            },
        ):
            pytest.fail("Cross-origin voice connection accepted")


def test_overview_is_scoped_and_omits_task_details(
    setup_client: tuple[TestClient, PairingStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, store = setup_client
    from suzent.api.resources import get_database

    db = get_database()
    monkeypatch.setattr(
        "suzent.core.context_compressor.resolve_context_limit", lambda model: 200_000
    )
    db.get_goal = lambda project_id, chat_id: SimpleNamespace(
        objective="Ship it", status="active", turns_elapsed=2, max_turns=10
    )
    db.list_tasks = lambda **kwargs: [
        SimpleNamespace(
            id=1,
            title="Write tests",
            active_form="Writing tests",
            status="completed",
            blocked_by=[],
            description="private description",
            result_path="/private/path",
        ),
        SimpleNamespace(
            id=2,
            title="Release",
            active_form=None,
            status="pending",
            blocked_by=[1],
            description=None,
            result_path=None,
        ),
    ]
    db.get_chat("shared").context_usage = {
        "context_tokens": 50_000,
        "context_breakdown": {
            "reserve_tokens": 8_000,
            "categories": [
                {"id": "messages", "tokens": 30_000, "items": []},
                {"id": "skills", "tokens": 0, "items": []},
                {"id": "system_prompt", "tokens": 40_000, "items": []},
            ],
        },
    }
    db.get_chat("private").context_usage = {}

    result = grant(store, chat_ids=["shared"])
    client.headers["Authorization"] = f"Bearer {result['token']}"
    assert client.get("/mobile/client/session").json()["chat_overview"] == 1
    assert client.get("/mobile/client/chats/private/overview").status_code == 403

    body = client.get("/mobile/client/chats/shared/overview").json()
    assert body["goal"] == {
        "objective": "Ship it",
        "status": "active",
        "turnsElapsed": 2,
        "maxTurns": 10,
    }
    assert [task["status"] for task in body["tasks"]] == ["completed", "blocked"]
    assert "private" not in str(body["tasks"])
    assert body["context"] == {
        "usedTokens": 50_000,
        "limit": 200_000,
        "percent": 25.0,
        "reserveTokens": 8_000,
        "categories": [
            {"id": "system_prompt", "tokens": 40_000},
            {"id": "messages", "tokens": 30_000},
        ],
    }

    store.revoke(result["device"]["device_id"])
    assert client.get("/mobile/client/chats/shared/overview").status_code == 401


def test_overview_without_usage_or_project(
    setup_client: tuple[TestClient, PairingStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, store = setup_client
    from suzent.api.resources import get_database

    db = get_database()
    monkeypatch.setattr(
        "suzent.core.context_compressor.resolve_context_limit", lambda model: 100_000
    )
    db.get_chat_projects = lambda ids: {}
    db.get_chat("shared").context_usage = {}
    result = grant(store, chat_ids=["shared"])
    client.headers["Authorization"] = f"Bearer {result['token']}"
    body = client.get("/mobile/client/chats/shared/overview").json()
    assert body["goal"] is None and body["tasks"] == []
    assert body["context"]["usedTokens"] is None
    assert body["context"]["percent"] is None
    assert body["context"]["limit"] == 100_000


def test_surface_answer_requires_send_scope_and_pending_question(
    setup_client: tuple[TestClient, PairingStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, store = setup_client
    resolved: list[tuple[str, str, dict]] = []
    events: list[tuple[str, str, dict]] = []

    def resolve(chat_id: str, surface_id: str, answer: dict) -> bool:
        resolved.append((chat_id, surface_id, answer))
        return surface_id == "ask"

    async def push(chat_id: str, name: str, value: dict) -> None:
        events.append((chat_id, name, value))

    monkeypatch.setattr("suzent.a2ui.pending.resolve", resolve)
    monkeypatch.setattr("suzent.core.stream_registry.push_custom_event", push)
    body = {"chat_id": "shared", "surface_id": "ask", "answer": {"answer": "Yes"}}

    reader = grant(store, chat_ids=["shared"])
    client.headers["Authorization"] = f"Bearer {reader['token']}"
    assert client.get("/mobile/client/session").json()["surfaces"] == 1
    assert client.post("/mobile/client/surface-answer", json=body).status_code == 403

    sender = grant(store, chat_ids=["shared"], send=True)
    client.headers["Authorization"] = f"Bearer {sender['token']}"
    private = {**body, "chat_id": "private"}
    assert client.post("/mobile/client/surface-answer", json=private).status_code == 403
    assert client.post("/mobile/client/surface-answer", json=body).json() == {
        "ok": True
    }
    assert resolved == [("shared", "ask", {"answer": "Yes"})]
    assert events == [("shared", "a2ui.resolved", {"surfaceId": "ask"})]

    missing = {**body, "surface_id": "gone"}
    assert client.post("/mobile/client/surface-answer", json=missing).status_code == 404
    huge = {**body, "answer": {"text": "x" * 100_001}}
    assert client.post("/mobile/client/surface-answer", json=huge).status_code == 400
    extra = {**body, "config": {"tools": []}}
    assert client.post("/mobile/client/surface-answer", json=extra).status_code == 400


def media_tool(name: str, paths: list[str]) -> dict:
    return {
        "type": "tool",
        "toolName": name,
        "output": json.dumps({"success": True, "metadata": {"saved_paths": paths}}),
    }


def test_media_route_serves_only_reported_files_in_shared_chats(
    setup_client: tuple[TestClient, PairingStore],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    client, store = setup_client
    from suzent.api.resources import get_database

    video = tmp_path / "clip.mp4"
    video.write_bytes(b"0123456789")
    secret = tmp_path / "secret.mp4"
    secret.write_bytes(b"secret")
    db = get_database()
    db.get_chat("shared").messages = [
        {"role": "assistant", "parts": [media_tool("check_video", [str(video)])]}
    ]
    db.get_chat("private").messages = db.get_chat("shared").messages
    monkeypatch.setattr(
        "suzent.routes.sandbox_routes._get_resolver_for_request",
        lambda chat_id: SimpleNamespace(resolve=Path),
    )

    result = grant(store, chat_ids=["shared"])
    client.headers["Authorization"] = f"Bearer {result['token']}"
    assert client.get("/mobile/client/session").json()["media"] == 1

    response = client.get(f"/mobile/client/chats/shared/media/{media_id(str(video))}")
    assert response.status_code == 200
    assert response.content == b"0123456789"
    assert response.headers["content-type"] == "video/mp4"
    ranged = client.get(
        f"/mobile/client/chats/shared/media/{media_id(str(video))}",
        headers={"Range": "bytes=2-4"},
    )
    assert ranged.status_code == 206 and ranged.content == b"234"

    assert (
        client.get(
            f"/mobile/client/chats/shared/media/{media_id(str(secret))}"
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/mobile/client/chats/private/media/{media_id(str(video))}"
        ).status_code
        == 403
    )
    video.unlink()
    assert (
        client.get(
            f"/mobile/client/chats/shared/media/{media_id(str(video))}"
        ).status_code
        == 404
    )


def test_uploaded_image_preview_is_scoped_to_shared_conversation(
    setup_client: tuple[TestClient, PairingStore],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    client, store = setup_client
    from suzent.api.resources import get_database

    image = tmp_path / "photo.png"
    image.write_bytes(b"image data")
    get_database().get_chat("shared").messages = [
        {"role": "user", "files": [{"filename": image.name, "path": str(image)}]}
    ]
    monkeypatch.setattr(
        "suzent.routes.sandbox_routes._get_resolver_for_request",
        lambda chat_id: SimpleNamespace(resolve=Path),
    )
    result = grant(store, chat_ids=["shared"])
    client.headers["Authorization"] = f"Bearer {result['token']}"
    response = client.get(f"/mobile/client/chats/shared/media/{media_id(str(image))}")
    assert response.status_code == 200
    assert response.content == b"image data"
    assert response.headers["content-type"] == "image/png"
    assert (
        client.get(
            f"/mobile/client/chats/private/media/{media_id(str(image))}"
        ).status_code
        == 403
    )


def test_regent_overview_uses_global_queue_and_requires_global_scope(
    setup_client: tuple[TestClient, PairingStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, store = setup_client
    from suzent.api.resources import get_database

    db = get_database()
    original = db.get_chat
    focal = SimpleNamespace(id="focal-suzent", config={"platform": "focal"})
    monkeypatch.setattr(
        db, "get_chat", lambda cid: focal if cid == focal.id else original(cid)
    )
    monkeypatch.setattr(
        "suzent.api.resources.context_summary",
        lambda chat: {"categories": [], "usedTokens": 123},
    )
    calls = []

    def states() -> list[dict]:
        calls.append(True)
        return [
            {
                "chatId": "running",
                "title": "Working",
                "state": "running",
                "projectName": "A",
                "summary": "Building",
            },
            {
                "chatId": "task",
                "title": "Blocked",
                "state": "waiting",
                "waitingKind": "task",
                "waitingReason": "Need access",
                "internal": "omit",
            },
            {
                "chatId": "approval",
                "title": "Approve",
                "state": "waiting",
                "waitingKind": "approval",
            },
            {"chatId": "idle", "title": "Idle", "state": "idle"},
            {"chatId": "resolved", "title": "Done", "state": "resolved"},
        ]

    monkeypatch.setattr("suzent.core.chat_status.list_chat_states", states)
    limited = grant(store, chat_ids=[focal.id, "shared"])
    client.headers["Authorization"] = f"Bearer {limited['token']}"
    assert client.get(f"/mobile/client/chats/{focal.id}/overview").status_code == 403
    assert not calls
    allowed = grant(store, all_chats=True)
    client.headers["Authorization"] = f"Bearer {allowed['token']}"
    response = client.get(f"/mobile/client/chats/{focal.id}/overview")
    assert response.status_code == 200
    body = response.json()
    assert body["goal"] is None and body["tasks"] == []
    assert [row["chatId"] for row in body["workQueue"]] == [
        "approval",
        "task",
        "running",
    ]
    assert body["workQueue"][1]["waitingReason"] == "Need access"
    assert "internal" not in body["workQueue"][1]
    assert body["context"]["usedTokens"] == 123
    assert "regentPanel" in body
    assert isinstance(body["regentPanel"]["wakeups"], list)
    assert body["regentPanel"]["heartbeat"]["enabled"] is False
    monkeypatch.setattr("suzent.core.chat_status.list_chat_states", lambda: [])
    assert (
        client.get(f"/mobile/client/chats/{focal.id}/overview").json()["workQueue"]
        == []
    )


def test_regent_console_heartbeat_and_wakeup_cancel(setup_client, monkeypatch):
    from suzent.core.focal_agent import get_or_create_focal_chat

    client, store = setup_client
    get_or_create_focal_chat()

    # Without manage_chats permission, both mutations must be rejected.
    readonly = grant(store, all_chats=True, manage_chats=False)
    client.headers["Authorization"] = f"Bearer {readonly['token']}"
    assert (
        client.post(
            "/mobile/client/regent/heartbeat", json={"enabled": True}
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/mobile/client/regent/wakeups/cancel", json={"job_id": 7}
        ).status_code
        == 403
    )

    manager = grant(store, all_chats=True, manage_chats=True)
    client.headers["Authorization"] = f"Bearer {manager['token']}"

    hb_res = client.post("/mobile/client/regent/heartbeat", json={"enabled": True})
    assert hb_res.status_code == 200
    assert hb_res.json()["enabled"] is True

    hb_off = client.post("/mobile/client/regent/heartbeat", json={"enabled": False})
    assert hb_off.status_code == 200
    assert hb_off.json()["enabled"] is False

    cancelled_ids = []
    monkeypatch.setattr(
        "suzent.api.resources.cancel_focal_wakeup",
        lambda job_id: (
            (cancelled_ids.append(job_id) or True) if job_id == 42 else False
        ),
    )
    ok = client.post("/mobile/client/regent/wakeups/cancel", json={"job_id": 42})
    assert ok.status_code == 200
    assert cancelled_ids == [42]
    missing = client.post("/mobile/client/regent/wakeups/cancel", json={"job_id": 99})
    assert missing.status_code == 404


def test_model_catalog_is_shared_and_filters_unavailable_stars(
    setup_client, monkeypatch
):
    client, store = setup_client
    result = grant(store)
    client.headers["Authorization"] = f"Bearer {result['token']}"
    monkeypatch.setattr(
        "suzent.core.providers.get_starred_models_from_db",
        lambda: ["test/other", "removed/model"],
    )
    assert client.get("/mobile/client/models").json() == {
        "models": ["test/model", "test/other"],
        "starredModels": ["test/other"],
        "canManage": False,
    }
    store.revoke(result["device"]["device_id"])
    assert client.get("/mobile/client/models").status_code == 401


@pytest.mark.parametrize("path", ["star", "refresh"])
def test_model_mutations_require_send_permission(setup_client, monkeypatch, path):
    client, store = setup_client
    result = grant(store)
    client.headers["Authorization"] = f"Bearer {result['token']}"
    calls = []

    async def unexpected(request):
        calls.append(request)
        return JSONResponse({})

    monkeypatch.setattr("suzent.routes.config_routes.toggle_starred_model", unexpected)
    monkeypatch.setattr(
        "suzent.routes.config_routes.refresh_all_provider_models", unexpected
    )
    response = client.post(
        f"/mobile/client/models/{path}", json={"model": "test/model", "starred": True}
    )
    assert response.status_code == 403
    assert calls == []


def test_model_star_validates_and_reuses_desktop_favorites(setup_client, monkeypatch):
    client, store = setup_client
    result = grant(store, send=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"
    favorites = []

    async def desktop_star(request):
        body = await request.json()
        assert body == {"model": "test/other", "starred": True}
        favorites.append(body["model"])
        return JSONResponse({"success": True, "private_config": "must not leak"})

    monkeypatch.setattr(
        "suzent.routes.config_routes.toggle_starred_model", desktop_star
    )
    monkeypatch.setattr(
        "suzent.core.providers.get_starred_models_from_db", lambda: favorites
    )
    for body in [
        {"model": "unknown/model", "starred": True},
        {"model": "test/other", "starred": "false"},
        {"model": "test/other", "starred": True, "config": {}},
    ]:
        assert client.post("/mobile/client/models/star", json=body).status_code == 400
    assert favorites == []
    response = client.post(
        "/mobile/client/models/star", json={"model": "test/other", "starred": True}
    )
    assert response.status_code == 200
    assert response.json() == {
        "models": ["test/model", "test/other"],
        "starredModels": ["test/other"],
        "canManage": True,
    }


def test_model_refresh_returns_updated_catalog_only(setup_client, monkeypatch):
    client, store = setup_client
    result = grant(store, send=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"
    models = ["test/model"]

    async def desktop_refresh(request):
        assert await request.json() == {}
        models.append("test/new")
        return JSONResponse({"models": models, "private_config": "must not leak"})

    monkeypatch.setattr(
        "suzent.routes.config_routes.refresh_all_provider_models", desktop_refresh
    )
    monkeypatch.setattr(
        "suzent.core.providers.get_enabled_models_from_db", lambda: models
    )
    monkeypatch.setattr("suzent.core.providers.get_starred_models_from_db", lambda: [])
    response = client.post("/mobile/client/models/refresh", json={})
    assert response.status_code == 200
    assert response.json() == {
        "models": ["test/model", "test/new"],
        "starredModels": [],
        "canManage": True,
    }


@pytest.mark.parametrize(
    "path,handler",
    [
        ("star", "toggle_starred_model"),
        ("refresh", "refresh_all_provider_models"),
    ],
)
def test_model_mutation_failure_keeps_catalog_and_hides_internal_errors(
    setup_client, monkeypatch, path, handler
):
    client, store = setup_client
    result = grant(store, send=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"

    async def failure(request):
        return JSONResponse(
            {"error": "provider credential must not leak"}, status_code=500
        )

    monkeypatch.setattr(f"suzent.routes.config_routes.{handler}", failure)
    response = client.post(
        f"/mobile/client/models/{path}",
        json={"model": "test/model", "starred": False} if path == "star" else {},
    )
    assert response.status_code == 500
    assert "credential" not in response.text


def test_model_refresh_rechecks_revoked_grant(setup_client, monkeypatch):
    client, store = setup_client
    result = grant(store, send=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"

    async def revoke_during_refresh(request):
        store.revoke(result["device"]["device_id"])
        return JSONResponse({"success": True})

    monkeypatch.setattr(
        "suzent.routes.config_routes.refresh_all_provider_models", revoke_during_refresh
    )
    assert client.post("/mobile/client/models/refresh", json={}).status_code == 401


def test_chat_poll_can_omit_models_without_rebuilding_catalog(
    setup_client, monkeypatch
):
    client, store = setup_client
    result = grant(store, chat_ids=["shared"])
    client.headers["Authorization"] = f"Bearer {result['token']}"

    async def detail(chat_id, **kwargs):
        return {"id": "shared", "title": "Shared", "messages": []}

    monkeypatch.setattr("suzent.routes.chat_routes.load_chat_payload", detail)

    def unexpected():
        pytest.fail("Status/chat polling must not rebuild the model catalog")

    monkeypatch.setattr("suzent.core.providers.get_enabled_models_from_db", unexpected)
    response = client.get("/mobile/client/chats/shared?include_models=false")
    assert response.status_code == 200
    assert response.json()["model"] == "test/model"
    assert "models" not in response.json()
    assert (
        client.get("/mobile/client/chats/private?include_models=false").status_code
        == 403
    )
    assert (
        client.get("/mobile/client/chats/shared?include_models=invalid").status_code
        == 400
    )


def test_model_catalog_cache_does_not_cache_device_permissions(
    setup_client, monkeypatch
):
    client, store = setup_client
    counts = []
    monkeypatch.setattr(
        "suzent.core.providers.get_enabled_models_from_db",
        lambda: counts.append(True) or ["test/model"],
    )
    monkeypatch.setattr("suzent.core.providers.get_starred_models_from_db", lambda: [])
    result = grant(store, send=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"
    assert client.get("/mobile/client/models").json()["canManage"] is True
    store.set_permissions(result["device"]["device_id"], ClientPermissions())
    assert client.get("/mobile/client/models").json()["canManage"] is False
    assert len(counts) == 1


def test_catalog_read_rechecks_revocation_after_loading(setup_client, monkeypatch):
    client, store = setup_client
    result = grant(store, send=True)
    client.headers["Authorization"] = f"Bearer {result['token']}"

    def revoke_while_reading():
        store.revoke(result["device"]["device_id"])
        return ["test/model"]

    monkeypatch.setattr(
        "suzent.core.providers.get_enabled_models_from_db", revoke_while_reading
    )
    monkeypatch.setattr("suzent.core.providers.get_starred_models_from_db", lambda: [])
    assert client.get("/mobile/client/models").status_code == 401


def test_transcript_rechecks_revocation_after_background_serialization(
    setup_client, monkeypatch
):
    client, store = setup_client
    result = grant(store, chat_ids=["shared"])
    client.headers["Authorization"] = f"Bearer {result['token']}"

    async def detail(chat_id, **kwargs):
        return {
            "id": "shared",
            "title": "Shared",
            "messages": [{"role": "assistant", "content": "Visible"}],
        }

    monkeypatch.setattr("suzent.routes.chat_routes.load_chat_payload", detail)

    def render(payload, *args, **kwargs):
        response = JSONResponse(payload)
        store.revoke(result["device"]["device_id"])
        return response

    monkeypatch.setattr("suzent.api.resources.reply", render)
    assert (
        client.get("/mobile/client/chats/shared?include_models=false").status_code
        == 401
    )


def test_tool_detail_returns_the_whole_call_for_shared_chats(
    setup_client: tuple[TestClient, PairingStore],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, store = setup_client
    log = json.dumps({"success": True, "stdout": "x" * 50_000})
    part = {
        "type": "tool",
        "toolName": "run_command",
        "toolCallId": "call-1",
        "args": "{}",
        "output": log,
    }

    async def detail(chat_id, *, include_runtime=True):
        return {
            "id": chat_id,
            "title": chat_id,
            "messages": [{"role": "assistant", "parts": [part]}],
        }

    monkeypatch.setattr("suzent.routes.chat_routes.load_chat_payload", detail)
    result = grant(store, chat_ids=["shared"])
    client.headers["Authorization"] = f"Bearer {result['token']}"
    assert client.get("/mobile/client/session").json()["tool_detail"] == 1

    response = client.get("/mobile/client/chats/shared/tools/call-1")
    assert response.status_code == 200
    assert response.json() == {
        "toolCallId": "call-1",
        "args": "{}",
        "output": log,
        "truncated": False,
    }
    assert client.get("/mobile/client/chats/shared/tools/missing").status_code == 404
    assert client.get("/mobile/client/chats/private/tools/call-1").status_code == 403


def test_tool_detail_caps_the_result_unless_full_is_asked_for(
    setup_client: tuple[TestClient, PairingStore],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from suzent.api.resources import MAX_TOOL_DETAIL

    client, store = setup_client
    output = json.dumps({"success": True, "metadata": {"new_content": "x" * 300_000}})
    part = {
        "type": "tool",
        "toolName": "edit_file",
        "toolCallId": "call-1",
        "args": "{}",
        "output": output,
    }

    async def detail(chat_id, *, include_runtime=True):
        return {
            "id": chat_id,
            "title": chat_id,
            "messages": [{"role": "assistant", "parts": [part]}],
        }

    monkeypatch.setattr("suzent.routes.chat_routes.load_chat_payload", detail)
    result = grant(store, chat_ids=["shared"])
    client.headers["Authorization"] = f"Bearer {result['token']}"

    capped = client.get("/mobile/client/chats/shared/tools/call-1").json()
    assert len(capped["output"]) == MAX_TOOL_DETAIL
    assert capped["truncated"] is True

    full = client.get("/mobile/client/chats/shared/tools/call-1?full=true").json()
    assert full["output"] == output
    assert full["truncated"] is False


def test_detail_names_the_external_agent_and_a_permitted_fork_source(
    setup_client: tuple[TestClient, PairingStore],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, store = setup_client
    from suzent.api.resources import get_database

    get_database().get_chat("shared").config = {
        "runtime": "acp",
        "acp_agent_id": "codex",
        "acp_agent_name": "Codex",
        "forked_from_chat_id": "private",
        "forked_from_chat_title": "Secret plan",
    }

    async def detail(chat_id, *, include_runtime=True):
        return {"id": chat_id, "title": chat_id, "messages": []}

    monkeypatch.setattr("suzent.routes.chat_routes.load_chat_payload", detail)
    result = grant(store, chat_ids=["shared"])
    client.headers["Authorization"] = f"Bearer {result['token']}"
    body = client.get("/mobile/client/chats/shared").json()
    assert body["runtime"] == "acp" and body["acpAgentName"] == "Codex"
    assert "forkedFromChatId" not in body and "forkedFromChatTitle" not in body
    listed = client.get("/mobile/client/chats").json()["chats"]
    shared_row = next(row for row in listed if row["id"] == "shared")
    assert "forkedFromChatId" not in shared_row
    assert shared_row["runtime"] == "acp"
    assert shared_row["acpAgentName"] == "Codex"

    result = grant(store, chat_ids=["shared", "private"])
    client.headers["Authorization"] = f"Bearer {result['token']}"
    body = client.get("/mobile/client/chats/shared").json()
    assert body["forkedFromChatId"] == "private"
    assert body["forkedFromChatTitle"] == "Secret plan"
    listed = client.get("/mobile/client/chats").json()["chats"]
    shared_row = next(row for row in listed if row["id"] == "shared")
    assert shared_row["forkedFromChatId"] == "private"
    assert shared_row["forkedFromChatTitle"] == "Secret plan"
    assert shared_row["runtime"] == "acp"
    assert shared_row["acpAgentName"] == "Codex"


def test_chat_states_are_scoped_to_shared_chats(
    setup_client: tuple[TestClient, PairingStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, store = setup_client
    rows = [
        {"chatId": chat_id, "title": chat_id, "state": state}
        for chat_id, state in (("shared", "waiting"), ("private", "running"))
    ]
    monkeypatch.setattr(
        "suzent.core.chat_status.list_chat_states", lambda *args: list(rows)
    )
    lookups: list[list[str]] = []

    def attach(visible: list[dict]) -> list[dict]:
        lookups.append([row["chatId"] for row in visible])
        return [dict(row, todo={"title": row["title"]}) for row in visible]

    monkeypatch.setattr("suzent.core.regent_todos.attach_todos", attach)
    steps = [{"title": "Private project"}]
    monkeypatch.setattr("suzent.core.regent_next_steps.open_next_steps", lambda: steps)
    for permissions, expected in [
        ({"chat_ids": ["shared"]}, ["shared"]),
        ({"all_chats": True}, ["shared", "private"]),
        ({}, []),
    ]:
        result = grant(store, **permissions)
        client.headers["Authorization"] = f"Bearer {result['token']}"
        body = client.get("/mobile/client/chat-states").json()
        assert [row["chatId"] for row in body["chats"]] == expected
        assert sum(body["counts"].values()) == len(expected)
        assert body.get("stepActions", False) == bool(permissions.get("all_chats"))
        assert lookups[-1] == expected
        assert [row["todo"]["title"] for row in body["chats"]] == expected
        assert body.get("nextSteps") == (
            steps if permissions.get("all_chats") else None
        )
    assert client.get("/mobile/client/session").json()["chat_states"] == 1
    store.revoke(result["device"]["device_id"])
    assert client.get("/mobile/client/chat-states").status_code == 401


def test_resolving_a_chat_needs_management_and_scope(
    setup_client: tuple[TestClient, PairingStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, store = setup_client
    calls: list[tuple[str, bool]] = []
    monkeypatch.setattr(
        "suzent.core.chat_status.set_resolved",
        lambda chat_id, resolved: calls.append((chat_id, resolved)) or True,
    )
    reader = grant(store, chat_ids=["shared"])
    client.headers["Authorization"] = f"Bearer {reader['token']}"
    body = {"chat_id": "shared", "action": "resolve"}
    assert client.post("/mobile/client/manage", json=body).status_code == 403
    manager = grant(store, chat_ids=["shared"], manage_chats=True)
    client.headers["Authorization"] = f"Bearer {manager['token']}"
    assert (
        client.post(
            "/mobile/client/manage", json={"chat_id": "private", "action": "resolve"}
        ).status_code
        == 403
    )
    assert client.post("/mobile/client/manage", json=body).json() == {"ok": True}
    assert (
        client.post(
            "/mobile/client/manage", json={"chat_id": "shared", "action": "reopen"}
        ).status_code
        == 200
    )
    assert calls == [("shared", True), ("shared", False)]


def test_regent_step_permissions_and_delivery(
    setup_client: tuple[TestClient, PairingStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, store = setup_client
    start = "/mobile/client/regent/steps/start"
    dismiss = "/mobile/client/regent/steps/dismiss"
    body = {"step_id": 42}
    for permissions in [
        dict(chat_ids=["focal-suzent"], send=True, manage_chats=True),
        dict(all_chats=True),
    ]:
        device = grant(store, **permissions)
        client.headers["Authorization"] = f"Bearer {device['token']}"
        for path in (start, dismiss):
            assert client.post(path, json=body).status_code == 403

    sent: list[dict] = []
    closed: dict[int, str] = {}

    async def deliver(request: Request) -> JSONResponse:
        sent.append(await request.json())
        return JSONResponse({}, status_code=202)

    def close(step_id: int, status: str) -> bool:
        if step_id in closed:
            return False
        closed[step_id] = status
        return True

    step = SimpleNamespace(title="/command", why="A reason", project_id=None)
    db = SimpleNamespace(
        get_next_step=lambda _: step,
        close_next_step=close,
        reopen_next_step=closed.pop,
    )
    monkeypatch.setattr("suzent.routes.chat_routes.get_database", lambda: db)
    monkeypatch.setattr("suzent.routes.chat_routes.chat_send", deliver)
    monkeypatch.setattr(
        "suzent.core.focal_agent.get_or_create_focal_chat", lambda: None
    )
    monkeypatch.setattr("suzent.api.resources.turn_config", lambda *_: ({}, True))
    monkeypatch.setattr(
        "suzent.core.chat_status.notify_chat_status_changed", lambda _: None
    )
    device = grant(store, all_chats=True, send=True)
    client.headers["Authorization"] = f"Bearer {device['token']}"
    assert client.post(dismiss, json=body).status_code == 403
    assert client.post(start, json={"step_id": True}).status_code == 400
    assert client.post(start, json=body).status_code == 403
    assert not closed and not sent
    step.title = "Check progress"
    assert client.post(start, json=body).status_code == 202
    assert client.post(start, json=body).status_code == 410
    assert len(sent) == 1
    assert sent[0]["sent_from"] == FROM_PHONE
    assert sent[0]["chat_id"] == "focal-suzent"
    assert sent[0]["message"] == "Check progress\n\n> A reason"

    manager = grant(store, all_chats=True, manage_chats=True)
    client.headers["Authorization"] = f"Bearer {manager['token']}"
    assert client.post(start, json=body).status_code == 403
    assert client.post(dismiss, json={"step_id": 43}).status_code == 200
    assert closed == {42: "started", 43: "dismissed"}


def test_mobile_todo_sends_only_the_chosen_reply_in_the_shared_chat(
    setup_client: tuple[TestClient, PairingStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, store = setup_client
    path = "/mobile/client/regent/todos/answer"
    body = {"todo_id": 12, "option": 1}
    item = SimpleNamespace(
        chat_id="shared", title="Try A?", options=["A", "B", "/reset"]
    )
    sent: list[dict] = []
    closed: dict[int, str] = {}

    def close(todo_id: int, status: str, chosen: str) -> bool:
        if todo_id in closed:
            return False
        closed[todo_id] = chosen
        return True

    async def deliver(request: Request) -> JSONResponse:
        sent.append(await request.json())
        return JSONResponse({}, status_code=409 if len(sent) == 1 else 202)

    db = SimpleNamespace(
        get_todo=lambda _: item, close_todo=close, reopen_todo=closed.pop
    )
    monkeypatch.setattr("suzent.routes.chat_routes.get_database", lambda: db)
    monkeypatch.setattr("suzent.routes.chat_routes.chat_send", deliver)
    for permissions in [dict(chat_ids=["private"], send=True), dict(all_chats=True)]:
        device = grant(store, **permissions)
        client.headers["Authorization"] = f"Bearer {device['token']}"
        assert client.post(path, json=body).status_code == 403
    assert not sent and not closed
    device = grant(store, chat_ids=["shared"], send=True)
    client.headers["Authorization"] = f"Bearer {device['token']}"
    for invalid in (True, -1, 2, 99, "1"):
        assert client.post(path, json=dict(body, option=invalid)).status_code == 400
    assert client.post(path, json=dict(body, chat_id="private")).status_code == 400
    assert not sent and not closed
    assert client.post(path, json=body).status_code == 409
    assert not closed
    assert client.post(path, json=body).status_code == 202
    assert client.post(path, json=body).status_code == 410
    assert closed == {12: "B"}
    assert len(sent) == 2
    assert sent[-1]["message"] == "B"
    assert sent[-1]["chat_id"] == "shared"
    assert sent[-1]["sent_from"] == FROM_PHONE
