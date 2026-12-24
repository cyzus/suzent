from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from suzent.channels.feishu_registration import (
    LARK_API_URL,
    FeishuRegistration,
    FeishuRegistrationClient,
    FeishuRegistrationError,
    RegistrationStatus,
)

INIT = {"supported_auth_methods": ["client_secret"]}
BEGIN = {
    "device_code": "device-1",
    "verification_uri_complete": "https://open.feishu.cn/page/launcher?user_code=AB",
    "interval": 5,
    "expires_in": 600,
}
PENDING = {"error": "authorization_pending"}


class _Accounts:
    """Answers registration requests in order and records them."""

    def __init__(self, *answers: dict) -> None:
        self.answers = list(answers)
        self.requests: list[tuple[str, dict[str, str]]] = []
        self.client = FeishuRegistrationClient(httpx.MockTransport(self._handle))

    def _handle(self, request: httpx.Request) -> httpx.Response:
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        self.requests.append((request.url.host, form))
        answer = self.answers.pop(0)
        return httpx.Response(400 if "error" in answer else 200, json=answer)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    now = [1000.0]
    monkeypatch.setattr("suzent.channels.feishu_registration.time.time", lambda: now[0])
    return now


async def _started(accounts: _Accounts) -> FeishuRegistration:
    return await accounts.client.start()


async def test_start_returns_the_app_creation_link(clock: list[float]) -> None:
    accounts = _Accounts(INIT, BEGIN)
    registration = await _started(accounts)

    query = parse_qs(urlsplit(registration.qr_url).query)
    assert query["user_code"] == ["AB"]
    assert query["from"] == ["sdk"]
    assert query["name"] == ["Suzent"]
    assert registration.expires_at == 1600
    assert accounts.requests[1][1]["request_user_info"] == "open_id"


async def test_start_reports_a_refusal() -> None:
    accounts = _Accounts(INIT, {"error": "x", "error_description": "Not available"})
    with pytest.raises(FeishuRegistrationError, match="Not available"):
        await _started(accounts)


async def test_confirmed_scan_returns_credentials_and_scanner(
    clock: list[float],
) -> None:
    accounts = _Accounts(
        INIT,
        BEGIN,
        PENDING,
        {
            "client_id": "cli_1",
            "client_secret": "s3cret",
            "user_info": {"open_id": "ou_1", "tenant_brand": "feishu"},
        },
    )
    registration = await _started(accounts)
    await accounts.client.poll(registration)
    assert registration.status is RegistrationStatus.PENDING

    clock[0] += 5
    await accounts.client.poll(registration)
    assert registration.status is RegistrationStatus.CONFIRMED
    assert registration.credentials is not None
    assert registration.credentials.app_id == "cli_1"
    assert registration.credentials.open_id == "ou_1"
    assert registration.credentials.domain == ""
    assert "s3cret" not in repr(registration)


async def test_lark_scan_continues_on_the_lark_server(clock: list[float]) -> None:
    accounts = _Accounts(
        INIT,
        BEGIN,
        {**PENDING, "user_info": {"tenant_brand": "lark"}},
        {"client_id": "cli_2", "client_secret": "s", "user_info": {"open_id": "ou_2"}},
    )
    registration = await _started(accounts)
    await accounts.client.poll(registration)

    assert [host for host, _ in accounts.requests[2:]] == [
        "accounts.feishu.cn",
        "accounts.larksuite.com",
    ]
    assert registration.credentials is not None
    assert registration.credentials.domain == LARK_API_URL


async def test_polls_no_faster_than_feishu_allows(clock: list[float]) -> None:
    accounts = _Accounts(INIT, BEGIN, {"error": "slow_down"}, PENDING)
    registration = await _started(accounts)
    await accounts.client.poll(registration)
    clock[0] += 9
    await accounts.client.poll(registration)
    assert len(accounts.requests) == 3
    clock[0] += 1
    await accounts.client.poll(registration)
    assert len(accounts.requests) == 4


@pytest.mark.parametrize(
    ("error", "status"),
    [
        ("access_denied", RegistrationStatus.DENIED),
        ("expired_token", RegistrationStatus.EXPIRED),
    ],
)
async def test_scan_can_end_without_an_app(
    clock: list[float], error: str, status: RegistrationStatus
) -> None:
    accounts = _Accounts(INIT, BEGIN, {"error": error})
    registration = await _started(accounts)
    await accounts.client.poll(registration)
    assert registration.status is status


async def test_code_expires_without_asking_feishu(clock: list[float]) -> None:
    accounts = _Accounts(INIT, BEGIN)
    registration = await _started(accounts)
    clock[0] += 600
    await accounts.client.poll(registration)
    assert registration.status is RegistrationStatus.EXPIRED
