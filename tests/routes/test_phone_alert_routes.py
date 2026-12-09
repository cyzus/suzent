import pytest
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

from suzent.core import phone_alerts, phone_devices
from suzent.routes.config_routes import phone_alert_settings, send_test_phone_alert


@pytest.fixture
def client() -> TestClient:
    app = Starlette(
        routes=[
            Route("/config/phone-alerts", phone_alert_settings, methods=["GET"]),
            Route("/config/phone-alerts/test", send_test_phone_alert, methods=["POST"]),
        ]
    )
    return TestClient(app)


def test_lists_phones_with_alerts_on(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    phone = {"device_id": "d1", "name": "iPhone", "platform": "ios", "events": []}
    monkeypatch.setattr(phone_devices, "subscribed_phones", lambda: [phone])
    assert client.get("/config/phone-alerts").json() == {"phones": [phone]}


def test_send_test_to_phones(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    async def none() -> int:
        return 0

    monkeypatch.setattr(phone_alerts, "send_test_to_phones", none)
    assert client.post("/config/phone-alerts/test").status_code == 502

    async def two() -> int:
        return 2

    monkeypatch.setattr(phone_alerts, "send_test_to_phones", two)
    response = client.post("/config/phone-alerts/test")
    assert response.json() == {"sent": True, "phones": 2}
