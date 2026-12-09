import pytest


@pytest.fixture(autouse=True)
def _no_public_mailbox(monkeypatch) -> None:
    """Keep pairing tests off enoxian's real pairing server."""
    monkeypatch.setenv("SUZENT_PUBLIC_MAILBOX", "off")
