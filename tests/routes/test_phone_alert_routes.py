import httpx
import pytest
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

from suzent.core import phone_alerts
from suzent.routes.config_routes import phone_alert_settings, send_test_phone_alert


class FakeSecrets:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def get_backend_only(self, key):
        return self.values.get(key)

    def set_backend_only(self, key, value):
        self.values[key] = value

    def delete(self, key):
        self.values.pop(key, None)


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    store = FakeSecrets()
    monkeypatch.setattr(phone_alerts, "get_secret_manager", lambda: store)
    app = Starlette(
        routes=[
            Route(
                "/config/phone-alerts",
                phone_alert_settings,
                methods=["GET", "PUT", "DELETE"],
            ),
            Route("/config/phone-alerts/test", send_test_phone_alert, methods=["POST"]),
        ]
    )
    return TestClient(app)


def test_save_read_and_clear(client: TestClient):
    assert client.get("/config/phone-alerts").json() == {
        "configured": False,
        "phones": [],
    }
    saved = client.put(
        "/config/phone-alerts",
        json={
            "kind": "bark",
            "server": "https://api.day.app",
            "topic": "DEVICEKEY123",
            "language": "zh",
        },
    ).json()
    assert saved["configured"] is True
    assert "DEVICEKEY123" not in str(saved)
    assert client.get("/config/phone-alerts").json() == saved
    assert client.delete("/config/phone-alerts").json() == {
        "configured": False,
        "phones": [],
    }


def test_invalid_target_is_refused(client: TestClient):
    response = client.put(
        "/config/phone-alerts", json={"kind": "ntfy", "server": "https://ntfy.sh"}
    )
    assert response.status_code == 400
    assert "topic" in response.json()["error"]


def test_send_test(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    assert client.post("/config/phone-alerts/test").status_code == 409
    client.put(
        "/config/phone-alerts",
        json={"kind": "ntfy", "server": "https://ntfy.sh", "topic": "t"},
    )

    async def refuse(target, nid):
        raise httpx.HTTPStatusError(
            "nope",
            request=httpx.Request("POST", "https://ntfy.sh/t"),
            response=httpx.Response(403),
        )

    monkeypatch.setattr(phone_alerts, "deliver", refuse)
    assert client.post("/config/phone-alerts/test").status_code == 502

    async def accept(target, nid):
        return None

    monkeypatch.setattr(phone_alerts, "deliver", accept)
    assert client.post("/config/phone-alerts/test").json() == {"sent": True}


def test_send_test_to_phones(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    async def none() -> int:
        return 0

    monkeypatch.setattr(phone_alerts, "send_test_to_phones", none)
    response = client.post("/config/phone-alerts/test", json={"to": "phones"})
    assert response.status_code == 502

    async def two() -> int:
        return 2

    monkeypatch.setattr(phone_alerts, "send_test_to_phones", two)
    response = client.post("/config/phone-alerts/test", json={"to": "phones"})
    assert response.json() == {"sent": True, "phones": 2}
