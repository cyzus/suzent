"""Logging proxy between Suzent and an OpenAI-compatible model provider.

Benchmarks that price each model call need per-call token counts, and Suzent
reports one total per run. This proxy forwards every request unchanged and
appends one JSON line per chat completion to a log::

    {"t": 1794430000000, "status": 200, "prompt": 9120, "completion": 88, "cached": 8704}

``prompt`` includes ``cached`` (OpenAI semantics). A call that returned no
usage block is logged with ``"prompt": null``.

    python usage_proxy.py <port> <log.jsonl> <upstream origin>

Standard library only, so it runs with any Python in a task container.
"""

import base64
import http.client
import json
import os
import re
import sys
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

HEALTH_PATH = "/__usage_proxy_health"
# JSON object whose keys are added to every chat completion request that does
# not already set them, e.g. {"reasoning_effort": "max"} when a benchmark fixes
# a setting Suzent has no switch for on that provider.
BODY_DEFAULTS_ENV = "SUZENT_PROXY_BODY_DEFAULTS"
_HOP_BY_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "content-length",
}
_USAGE = re.compile(rb'"usage"\s*:\s*(\{(?:[^{}]|\{[^{}]*\})*\})')


def extract_usage(body: bytes) -> dict | None:
    """The last usage block in a response: the final SSE chunk, or a JSON body."""
    found = None
    for match in _USAGE.finditer(body):
        try:
            found = json.loads(match.group(1))
        except json.JSONDecodeError:
            continue
    return found


def usage_record(status: int, usage: dict | None) -> dict:
    usage = usage or {}
    details = usage.get("prompt_tokens_details") or {}
    return {
        "t": int(time.time() * 1000),
        "status": status,
        "prompt": usage.get("prompt_tokens"),
        "completion": usage.get("completion_tokens"),
        "cached": details.get("cached_tokens") or 0,
    }


def _tunnel_proxy(host: str, port: int, environ: dict[str, str]) -> str | None:
    """The HTTPS proxy to reach ``host`` through, or None when it is direct."""
    proxy = environ.get("HTTPS_PROXY") or environ.get("https_proxy")
    if not proxy:
        return None
    # The standard library's NO_PROXY rules: `*`, suffixes and `host:port`.
    bypass = urllib.request.proxy_bypass_environment(
        f"{host}:{port}",
        {"no": environ.get("NO_PROXY") or environ.get("no_proxy") or ""},
    )
    return None if bypass else proxy


def open_upstream(
    origin, environ: dict[str, str] | None = None
) -> http.client.HTTPConnection:
    """Connection to the provider, tunnelled through the container's egress
    proxy when it has one (a task container may reach nothing else)."""
    environ = dict(os.environ) if environ is None else environ
    if origin.scheme != "https":
        return http.client.HTTPConnection(origin.netloc, timeout=600)
    proxy = _tunnel_proxy(origin.hostname or "", origin.port or 443, environ)
    if not proxy:
        return http.client.HTTPSConnection(origin.netloc, timeout=600)
    via = urlsplit(proxy)
    headers = {}
    if via.username:
        login = f"{unquote(via.username)}:{unquote(via.password or '')}"
        headers["Proxy-Authorization"] = (
            "Basic " + base64.b64encode(login.encode()).decode()
        )
    # The hop to the proxy is plain HTTP (CONNECT); TLS to the provider runs
    # inside the tunnel.
    connection = http.client.HTTPSConnection(via.hostname, via.port or 80, timeout=600)
    connection.set_tunnel(origin.hostname, origin.port or 443, headers)
    return connection


def body_defaults(environ: dict[str, str] | None = None) -> dict:
    """The request-body defaults configured for this proxy, if any."""
    raw = (os.environ if environ is None else environ).get(BODY_DEFAULTS_ENV, "")
    if not raw:
        return {}
    defaults = json.loads(raw)
    if not isinstance(defaults, dict):
        raise ValueError(f"{BODY_DEFAULTS_ENV} must be a JSON object")
    return defaults


def apply_body_defaults(body: bytes, defaults: dict) -> bytes:
    """Add the keys of ``defaults`` a JSON request body does not set already."""
    if not defaults or not body:
        return body
    try:
        payload = json.loads(body)
    except ValueError:
        return body
    if not isinstance(payload, dict):
        return body
    missing = {key: value for key, value in defaults.items() if key not in payload}
    if not missing:
        return body
    return json.dumps({**payload, **missing}).encode()


def make_handler(upstream: str, log_path: Path) -> type[BaseHTTPRequestHandler]:
    origin = urlsplit(upstream)
    defaults = body_defaults()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            pass

        def _record(self, record: dict) -> None:
            with log_path.open("a", encoding="utf-8") as log:
                log.write(json.dumps(record) + "\n")

        def _forward(self) -> None:
            if self.path == HEALTH_PATH:
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"ok")
                return

            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            headers = {
                name: value
                for name, value in self.headers.items()
                # Uncompressed, so the usage block can be read as it passes.
                if name.lower() not in _HOP_BY_HOP | {"host", "accept-encoding"}
            }
            is_completion = "chat/completions" in self.path
            if is_completion:
                body = apply_body_defaults(body, defaults)
                # http.client sets the length of the body actually sent.
                headers = {
                    name: value
                    for name, value in headers.items()
                    if name.lower() != "content-length"
                }
            try:
                connection = open_upstream(origin)
                connection.request(self.command, self.path, body or None, headers)
                response = connection.getresponse()
            except OSError as exc:
                if is_completion:
                    self._record({**usage_record(502, None), "error": str(exc)})
                self.send_error(502, str(exc))
                return

            self.send_response(response.status)
            for name, value in response.getheaders():
                if name.lower() not in _HOP_BY_HOP:
                    self.send_header(name, value)
            # No length is sent: the stream ends when this connection closes.
            self.send_header("Connection", "close")
            self.end_headers()
            received = bytearray()
            while chunk := response.read1(65536):
                received += chunk
                self.wfile.write(chunk)
                self.wfile.flush()
            connection.close()
            self.close_connection = True
            if is_completion:
                self._record(usage_record(response.status, extract_usage(received)))

        do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = _forward

    return Handler


def serve(port: int, log_path: Path, upstream: str) -> None:
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(upstream, log_path))
    server.serve_forever()


if __name__ == "__main__":
    serve(int(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
