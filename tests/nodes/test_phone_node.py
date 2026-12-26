"""A paired phone app is a Node with its own credential, and can ask for a location."""

import asyncio
import json
import threading
from pathlib import Path
from typing import Any

import pytest
from starlette.applications import Starlette
from starlette.routing import Route, WebSocketRoute
from starlette.testclient import TestClient

from suzent.memory.extraction_queue import _actions
from suzent.mobile.pairing import ClientGrant
from suzent.nodes.base import NodeCapability
from suzent.nodes.device_store import DeviceTokenStore
from suzent.nodes.manager import NodeManager
from suzent.nodes.ws_node import WebSocketNode
from suzent.routes.node_routes import (
    invoke_node_command,
    list_nodes,
    node_websocket_endpoint,
)

FIXTURES = json.loads(
    (Path(__file__).parents[2] / "packages/mobile-contract/fixtures.json").read_text()
)


class _Phones:
    """The paired phones; clearing them is a revocation."""

    def __init__(self) -> None:
        self.grants = {
            "phone-token": ClientGrant.model_validate(
                {
                    "device_id": "phone",
                    "display_name": "Ada's phone",
                    "platform": "ios",
                    "approved_at": 1.0,
                    "permissions": {},
                }
            )
        }

    def verify(self, token: str) -> ClientGrant | None:
        return self.grants.get(token)


@pytest.fixture
def app(tmp_path: Path) -> Starlette:
    app = Starlette(
        routes=[
            WebSocketRoute("/ws/node", node_websocket_endpoint),
            Route("/nodes", list_nodes),
            Route(
                "/nodes/{node_id}/invoke",
                invoke_node_command,
                methods=["POST"],
            ),
        ]
    )
    app.state.node_manager = NodeManager(DeviceTokenStore(tmp_path / "devices.json"))
    app.state.mobile_store = _Phones()
    return app


def _connect(token: str) -> dict[str, Any]:
    return {**FIXTURES["connect"], "device_token": token}


def test_paired_phone_connects_without_a_second_approval(app: Starlette) -> None:
    with TestClient(app) as client, client.websocket_connect("/ws/node") as phone:
        phone.send_json(_connect("phone-token"))
        assert phone.receive_json()["type"] == "connected"
        (node,) = client.get("/nodes").json()["nodes"]
        assert node["display_name"] == "Ada's phone"
        assert "location.get" in [cap["name"] for cap in node["capabilities"]]


def test_unknown_credential_still_waits_for_approval(app: Starlette) -> None:
    with TestClient(app) as client, client.websocket_connect("/ws/node") as phone:
        phone.send_json(_connect("stolen"))
        assert phone.receive_json()["type"] == "pending"
        assert client.get("/nodes").json()["nodes"] == []


def test_agent_gets_the_answer_from_the_phone(app: Starlette) -> None:
    case = FIXTURES["locations"][0]
    with TestClient(app) as client, client.websocket_connect("/ws/node") as phone:
        phone.send_json(_connect("phone-token"))
        phone.receive_json()
        answers: list[Any] = []
        call = threading.Thread(
            target=lambda: answers.append(
                client.post(
                    "/nodes/Ada's phone/invoke",
                    json={
                        "command": "location.get",
                        "params": case["invoke"]["params"],
                    },
                )
            )
        )
        call.start()
        asked = phone.receive_json()
        assert asked["params"] == case["invoke"]["params"]
        phone.send_json({**case["result"], "request_id": asked["request_id"]})
        call.join(5)
        assert answers[0].json()["result"] == case["result"]["result"]


def test_revoked_phone_is_not_asked(app: Starlette) -> None:
    with TestClient(app) as client, client.websocket_connect("/ws/node") as phone:
        phone.send_json(_connect("phone-token"))
        phone.receive_json()
        app.state.mobile_store.grants.clear()
        response = client.post(
            "/nodes/Ada's phone/invoke",
            json={"command": "location.get", "params": {"reason": "Why"}},
        )
        assert response.status_code == 502
        assert phone.receive()["type"] == "websocket.close"


class _Socket:
    async def send_json(self, data: dict[str, Any]) -> None:
        self.sent = data


async def test_capability_sets_how_long_to_wait() -> None:
    slow = NodeCapability("location.get", timeout=0.01)
    node = WebSocketNode(_Socket(), "n", "Phone", "ios", [slow])
    with pytest.raises(TimeoutError, match="0.01s"):
        await node.invoke("location.get")


async def test_phone_that_leaves_ends_the_wait() -> None:
    node = WebSocketNode(_Socket(), "n", "Phone", "ios")
    call = asyncio.create_task(node.invoke("location.get"))
    await asyncio.sleep(0)
    node.fail_pending()
    with pytest.raises(ConnectionError):
        await asyncio.wait_for(call, 1)


def test_memory_never_sees_the_position() -> None:
    def shell(command: str) -> dict[str, Any]:
        return {
            "type": "tool",
            "toolName": "run_command",
            "args": json.dumps({"command": command}),
            "output": "latitude 38.72",
        }

    location, other = _actions(
        {
            "parts": [
                shell("suzent nodes invoke phone location.get reason=x"),
                shell("ls"),
            ]
        }
    )
    assert location["output"] == ""
    assert other["output"] == "latitude 38.72"
