"""The dead drop two devices meet in while one adds the other.

Same rules as enoxian's ``pair_mailbox.rs``: three slots per mailbox (``hello``,
``offer``, ``reply``), each written once, readable until the mailbox expires
two minutes after it was opened. Every slot holds sealed bytes, and the id is
an HKDF output rather than the code, so whoever runs it learns only that two
devices paired. The limits keep it from becoming storage or an amplifier.

Served at ``/pair/{id}/{slot}`` without credentials: the new device has none
yet, and nothing here is worth stealing.
"""

from __future__ import annotations

import re
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from enum import StrEnum

from starlette.requests import Request
from starlette.responses import Response

from suzent.identity.pairing import SESSION_TIMEOUT_SECS

MAX_SLOT = 256 * 1024
MAX_MAILBOXES = 1024
RATE_MAX = 60
RATE_WINDOW = 10.0
MAX_TRACKED_SOURCES = 8192
_ID = re.compile(r"[0-9a-fA-F]{64}")


class Slot(StrEnum):
    HELLO = "hello"
    OFFER = "offer"
    REPLY = "reply"


class MailboxFull(Exception):
    pass


class SlotTaken(Exception):
    pass


@dataclass
class _Mailbox:
    created: float
    slots: dict[Slot, bytes] = field(default_factory=dict)


class MailboxStore:
    def __init__(self, ttl: float = SESSION_TIMEOUT_SECS) -> None:
        self._ttl = ttl
        self._lock = threading.Lock()
        self._boxes: dict[str, _Mailbox] = {}
        self._hits: dict[str, deque[float]] = {}

    def _expire(self, now: float) -> None:
        self._boxes = {
            key: box
            for key, box in self._boxes.items()
            if now - box.created < self._ttl
        }

    def put(self, mailbox_id: str, slot: Slot, body: bytes) -> None:
        now = time.monotonic()
        with self._lock:
            self._expire(now)
            box = self._boxes.get(mailbox_id)
            if box is None:
                # Only a new mailbox counts: refusing a reply would strand a pairing.
                if len(self._boxes) >= MAX_MAILBOXES:
                    raise MailboxFull
                box = self._boxes[mailbox_id] = _Mailbox(now)
            if slot in box.slots:
                raise SlotTaken
            box.slots[slot] = body

    def get(self, mailbox_id: str, slot: Slot) -> bytes | None:
        with self._lock:
            self._expire(time.monotonic())
            box = self._boxes.get(mailbox_id)
            return box.slots.get(slot) if box else None

    def allow(self, source: str) -> bool:
        now = time.monotonic()
        with self._lock:
            hits = self._hits.get(source)
            if hits is None:
                if len(self._hits) >= MAX_TRACKED_SOURCES:
                    self._hits = {
                        key: value
                        for key, value in self._hits.items()
                        if value and now - value[-1] < RATE_WINDOW
                    }
                    if len(self._hits) >= MAX_TRACKED_SOURCES:
                        return False
                hits = self._hits[source] = deque()
            while hits and now - hits[0] >= RATE_WINDOW:
                hits.popleft()
            if len(hits) >= RATE_MAX:
                return False
            hits.append(now)
            return True


_store = MailboxStore()


def get_mailbox_store() -> MailboxStore:
    return _store


def _source(request: Request) -> str:
    host = request.client.host if request.client else ""
    # One IPv6 host owns a whole /64, so count it as one source.
    if ":" in host:
        return ":".join(host.split(":")[:4])
    return host


async def pair_slot(request: Request) -> Response:
    mailbox_id = request.path_params["mailbox_id"]
    if not _ID.fullmatch(mailbox_id):
        return Response(status_code=400)
    try:
        slot = Slot(request.path_params["slot"])
    except ValueError:
        return Response(status_code=404)
    store = get_mailbox_store()
    if not store.allow(_source(request)):
        return Response(status_code=429)
    mailbox_id = mailbox_id.lower()
    if request.method == "GET":
        body = store.get(mailbox_id, slot)
        if body is None:
            return Response(status_code=404)
        return Response(body, media_type="application/octet-stream")
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_SLOT:
            return Response(status_code=413)
    if not body:
        return Response(status_code=413)
    try:
        store.put(mailbox_id, slot, body)
    except MailboxFull:
        return Response(status_code=503)
    except SlotTaken:
        return Response(status_code=409)
    return Response(status_code=201)
