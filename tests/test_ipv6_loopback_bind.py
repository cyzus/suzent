"""Verify companion IPv6 loopback binding for `http://localhost:<port>`."""

import socket

import pytest

from suzent.server import _bind_ipv6_loopback


def test_bind_ipv6_loopback_shares_port_with_ipv4():
    if not getattr(socket, "has_ipv6", False):
        pytest.skip("IPv6 not supported in this environment")

    ipv4 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    ipv6 = None
    try:
        ipv4.bind(("127.0.0.1", 0))
        ipv4.listen()
        port = ipv4.getsockname()[1]

        ipv6 = _bind_ipv6_loopback(port)
        if ipv6 is None:
            pytest.skip("IPv6 loopback (::1) unavailable on this host")

        assert ipv6.getsockname()[1] == port
        with socket.create_connection(("::1", port), timeout=1.0) as client:
            conn, _ = ipv6.accept()
            conn.close()
            assert client.getsockname()[0] == "::1"
    finally:
        if ipv6 is not None:
            ipv6.close()
        ipv4.close()


def test_bind_ipv6_loopback_returns_none_when_socket_creation_fails(monkeypatch):
    def _fail(*_args, **_kwargs):
        raise OSError("Address family not supported by protocol")

    monkeypatch.setattr(socket, "has_ipv6", True)
    monkeypatch.setattr(socket, "socket", _fail)
    assert _bind_ipv6_loopback(25314) is None
