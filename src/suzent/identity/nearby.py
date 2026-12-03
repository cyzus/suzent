"""Nearby pairing: a computer waiting to join announces itself on the LAN.

The joining computer advertises ``_suzent-join._tcp`` over mDNS with its name,
a fresh pairing code and a commitment to its X25519 key. A computer already in
the identity lists these and, when the user picks one, runs the usual pairing
with that code. The code is public here, so the commitment (checked against
the offer) and the confirmation number on both screens are what keep a man in
the middle out, and the joining computer asks the user before it adopts a
roster, since anyone on the network could pick it.
"""

from __future__ import annotations

import asyncio
import socket
import threading
import time
from dataclasses import dataclass

from suzent.identity.pairing import Code
from suzent.logger import get_logger
from suzent.nodes.discovery import _local_ip

logger = get_logger(__name__)

JOIN_SERVICE = "_suzent-join._tcp.local."
NEARBY_VERSION = "1"


@dataclass(frozen=True)
class Joiner:
    """A computer nearby that is waiting to join an identity."""

    name: str
    code: str
    commit: str

    @property
    def id(self) -> str:
        return self.commit


class JoinAnnouncer:
    """Advertises this computer as waiting to join, until stopped."""

    def __init__(self, name: str, code: Code, commit: str) -> None:
        self._name = name
        self._code = code
        self._commit = commit
        self._zc = None
        self._info = None
        # start and stop run on worker threads; a stop that arrives while
        # start is still registering must wait for it and then unregister.
        self._lock = threading.Lock()
        self._stopped = False

    def start(self) -> None:
        with self._lock:
            if not self._stopped:
                self._register()

    def _register(self) -> None:
        try:
            from zeroconf import ServiceInfo, Zeroconf

            # The instance name only has to be unique; the commitment is.
            self._info = ServiceInfo(
                JOIN_SERVICE,
                f"{self._commit[:16]}.{JOIN_SERVICE}",
                addresses=[socket.inet_aton(_local_ip())],
                port=9,
                properties={
                    "v": NEARBY_VERSION,
                    "name": self._name,
                    "code": self._code.bytes.hex(),
                    "commit": self._commit,
                },
            )
            self._zc = Zeroconf()
            self._zc.register_service(self._info)
            logger.info("Announcing this computer as waiting to join")
        except Exception as exc:
            logger.warning("Could not announce this computer nearby: {}", exc)
            self._zc = None

    def stop(self) -> None:
        with self._lock:
            self._stopped = True
            self._unregister()

    def _unregister(self) -> None:
        try:
            if self._zc and self._info:
                self._zc.unregister_service(self._info)
            if self._zc:
                self._zc.close()
        except Exception as exc:
            logger.debug("Stopping the nearby announcement failed: {}", exc)
        finally:
            self._zc = None


def _joiner(properties: dict[bytes, bytes | None]) -> Joiner | None:
    try:
        props = {
            k.decode(): v.decode() if isinstance(v, bytes) else ""
            for k, v in properties.items()
        }
    except UnicodeDecodeError:
        return None
    if props.get("v") != NEARBY_VERSION:
        return None
    name = props.get("name", "").strip()[:100]
    code, commit = props.get("code", ""), props.get("commit", "")
    if not name or len(code) != 16 or len(commit) != 64:
        return None
    try:
        Code.from_hex(code)
        bytes.fromhex(commit)
    except ValueError:
        return None
    return Joiner(name=name, code=code, commit=commit.lower())


def _browse_blocking(timeout: float) -> list[Joiner]:
    try:
        from zeroconf import ServiceBrowser, ServiceListener, Zeroconf
    except Exception as exc:
        logger.warning("Nearby browsing is unavailable: {}", exc)
        return []

    found: dict[str, Joiner] = {}

    class _Listener(ServiceListener):
        def _record(self, zc, type_, name) -> None:
            # zeroconf calls listeners without a handler, so one bad
            # announcement would otherwise end the whole browse.
            try:
                info = zc.get_service_info(type_, name, timeout=int(timeout * 1000))
                if info and (joiner := _joiner(info.properties or {})):
                    found[name] = joiner
            except Exception as exc:
                logger.debug("Ignored a nearby announcement: {}", exc)

        def add_service(self, zc, type_, name) -> None:
            self._record(zc, type_, name)

        def update_service(self, zc, type_, name) -> None:
            self._record(zc, type_, name)

        def remove_service(self, zc, type_, name) -> None:
            found.pop(name, None)

    zc = Zeroconf()
    try:
        ServiceBrowser(zc, JOIN_SERVICE, _Listener())
        time.sleep(timeout)
    finally:
        zc.close()
    return list({j.commit: j for j in found.values()}.values())


async def browse_joiners(timeout: float = 1.5) -> list[Joiner]:
    """Computers on the LAN waiting to join, as announced right now."""
    return await asyncio.to_thread(_browse_blocking, timeout)
