"""Which version of each API key this computer holds.

API keys travel between the user's computers (``key_share``), and the most
recent change wins. The ledger records, for every provider key, a version and
the device that made it, never the value. A change the user makes here is
noticed by comparing the stored value with a salted digest of the last one
seen, so no code that saves a key has to report it.

A version is a hybrid clock: the larger of the last version plus one and the
time in milliseconds. Later edits win even between computers that have not
talked for a while, and a computer whose clock runs behind still moves forward.
Keys that were here before the ledger existed start at version 0, so two
computers that already hold different keys keep their own until the user
changes one of them. A deleted key leaves a tombstone, kept for a while, so
the deletion reaches the other computers too.

A key the user marks as this computer's own is neither sent nor replaced.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets as pysecrets
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from suzent.config import USER_CONFIG_DIR
from suzent.core.secrets import SecretManager
from suzent.logger import get_logger

logger = get_logger(__name__)

LEDGER_FILE = USER_CONFIG_DIR / "identity-keys.json"
TOMBSTONE_DAYS = 90

# What a computer tells the others it holds:
# name -> [version, device, deleted, kept on that computer only].
type Manifest = dict[str, list[Any]]
# What it sends: name -> {"v", "by", "value"}; value None for a deletion.
type Records = dict[str, dict[str, Any]]


def shareable_key_names() -> list[str]:
    """The secret fields of every known model provider."""
    from suzent.core.providers.catalog import PROVIDER_REGISTRY

    names: set[str] = set()
    for spec in PROVIDER_REGISTRY:
        names.update(spec.env_keys)
        names.update(
            str(f["key"])
            for f in spec.fields
            if f.get("type") == "secret" and f.get("key")
        )
    return sorted(names)


def provider_label(name: str) -> str:
    """The provider a key belongs to, for messages the user reads."""
    from suzent.core.providers.catalog import PROVIDER_REGISTRY

    for spec in PROVIDER_REGISTRY:
        if name in spec.env_keys or any(f.get("key") == name for f in spec.fields):
            return spec.label
    return name


@dataclass
class Entry:
    v: int
    by: str
    deleted: bool = False
    digest: str = ""
    # Came from another computer and was not changed here since.
    received: bool = False
    # Time of the deletion, to drop old tombstones.
    at: float = 0.0
    local_only: bool = False


def wins(v: int, by: str, other: Entry | None) -> bool:
    """Whether version ``(v, by)`` replaces ``other``.

    Version 0 is a key from before the ledger: it fills a gap but never
    replaces another computer's key.
    """
    if other is None:
        return True
    if v != other.v:
        return v > other.v
    return v > 0 and by > other.by


@dataclass
class Change:
    name: str
    action: str  # "added", "updated" or "deleted"


class KeyLedger:
    def __init__(self, path: Path = LEDGER_FILE) -> None:
        self._path = path
        self._lock = threading.RLock()
        self._salt = ""
        # Whether the keys already here were recorded once, at version 0.
        self._started = False
        self._entries: dict[str, Entry] = {}
        # Which version of each key every other computer was seen holding.
        self._held: dict[str, dict[str, list[Any]]] = {}
        self._load()

    def _load(self) -> None:
        try:
            data = json.loads(self._path.read_text("utf-8"))
        except FileNotFoundError:
            data = {}
        except (OSError, ValueError) as exc:
            logger.warning("Starting a new API key ledger: {}", exc)
            data = {}
        self._salt = str(data.get("salt") or pysecrets.token_hex(16))
        self._started = bool(data.get("started"))
        self._entries = {}
        for name, raw in (data.get("keys") or {}).items():
            try:
                self._entries[str(name)] = Entry(**raw)
            except TypeError:
                continue
        held = data.get("held")
        self._held = (
            {
                str(device): {
                    str(name): list(version)
                    for name, version in names.items()
                    if isinstance(version, list) and len(version) == 2
                }
                for device, names in held.items()
                if isinstance(names, dict)
            }
            if isinstance(held, dict)
            else {}
        )

    def _save(self) -> None:
        self._path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        payload = {
            "salt": self._salt,
            "started": self._started,
            "keys": {name: asdict(e) for name, e in sorted(self._entries.items())},
            "held": self._held,
        }
        tmp.write_text(json.dumps(payload, indent=1), encoding="utf-8")
        os.replace(tmp, self._path)

    def _digest(self, value: str) -> str:
        return hmac.new(self._salt.encode(), value.encode(), hashlib.sha256).hexdigest()

    @staticmethod
    def _next(entry: Entry | None) -> int:
        last = entry.v if entry else 0
        return max(last + 1, int(time.time() * 1000))

    def entry(self, name: str) -> Entry | None:
        with self._lock:
            return self._entries.get(name)

    def refresh(self, secrets: SecretManager, me: str) -> None:
        """Note the changes the user made here since the last look."""
        with self._lock:
            changed = False
            cutoff = time.time() - TOMBSTONE_DAYS * 86400
            for name in shareable_key_names():
                value = secrets.get_backend_only(name)
                entry = self._entries.get(name)
                if value:
                    digest = self._digest(value)
                    if entry is None:
                        # Keys from before the ledger never replace each other;
                        # one added later is a change like any other.
                        version = self._next(None) if self._started else 0
                        self._entries[name] = Entry(v=version, by=me, digest=digest)
                    elif entry.deleted or entry.digest != digest:
                        self._entries[name] = Entry(
                            v=self._next(entry),
                            by=me,
                            digest=digest,
                            local_only=entry.local_only,
                        )
                    else:
                        continue
                    changed = True
                elif entry is not None and not entry.deleted:
                    self._entries[name] = Entry(
                        v=self._next(entry),
                        by=me,
                        deleted=True,
                        at=time.time(),
                        local_only=entry.local_only,
                    )
                    changed = True
                elif entry is not None and not entry.local_only and entry.at < cutoff:
                    del self._entries[name]
                    changed = True
            if not self._started:
                self._started = True
                changed = True
            if changed:
                self._save()

    def manifest(self) -> Manifest:
        with self._lock:
            return {
                name: [e.v, e.by, e.deleted, e.local_only]
                for name, e in self._entries.items()
            }

    def newer_than(self, secrets: SecretManager, theirs: Manifest) -> Records:
        """The keys whose version here beats the one in ``theirs``.

        A deletion goes only to a computer that still lists the key.
        """
        out: Records = {}
        with self._lock:
            for name, mine in self._entries.items():
                if mine.local_only:
                    continue
                other = _entry_of(theirs.get(name))
                if other is not None and other.local_only:
                    continue
                if not wins(mine.v, mine.by, other):
                    continue
                if mine.deleted:
                    if other is None or other.deleted:
                        continue
                    out[name] = {"v": mine.v, "by": mine.by, "value": None}
                    continue
                value = secrets.get_backend_only(name)
                if value:
                    out[name] = {"v": mine.v, "by": mine.by, "value": value}
        return out

    def apply(self, secrets: SecretManager, records: Records) -> list[Change]:
        """Take in the newer keys from another computer."""
        allowed = set(shareable_key_names())
        changes: list[Change] = []
        with self._lock:
            for name, record in records.items():
                if name not in allowed or not isinstance(record, dict):
                    continue
                try:
                    v, by = int(record["v"]), str(record["by"])
                except (KeyError, TypeError, ValueError):
                    continue
                value = record.get("value")
                entry = self._entries.get(name)
                if entry is not None and entry.local_only:
                    continue
                if entry is None and os.environ.get(name):
                    # Given here through the environment: the user's own setup.
                    continue
                if not wins(v, by, entry):
                    continue
                if value is None:
                    if entry is None or entry.deleted:
                        continue
                    secrets.delete(name)
                    self._entries[name] = Entry(
                        v=v, by=by, deleted=True, at=time.time(), received=True
                    )
                    changes.append(Change(name, "deleted"))
                    continue
                if not isinstance(value, str) or not value:
                    continue
                had = secrets.get_backend_only(name)
                if had == value:
                    action = None
                else:
                    secrets.set(name, value)
                    action = "updated" if had else "added"
                self._entries[name] = Entry(
                    v=v, by=by, digest=self._digest(value), received=True
                )
                if action:
                    changes.append(Change(name, action))
            if changes or records:
                self._save()
        if changes:
            from suzent.core.providers.helpers import invalidate_default_model_cache

            invalidate_default_model_cache()
        return changes

    def set_local_only(
        self, secrets: SecretManager, name: str, local_only: bool
    ) -> None:
        with self._lock:
            entry = self._entries.get(name)
            if local_only:
                if entry is None:
                    entry = Entry(v=0, by="", deleted=True, at=time.time())
                    self._entries[name] = entry
                entry.local_only = True
            elif entry is not None:
                # Shared again as a key from before: a newer one elsewhere
                # replaces it, and it replaces none.
                value = secrets.get_backend_only(name)
                if value:
                    self._entries[name] = Entry(
                        v=0, by=entry.by, digest=self._digest(value)
                    )
                else:
                    del self._entries[name]
            self._save()

    def note_manifest(self, device: str, manifest: Manifest) -> None:
        """Remember the keys ``device`` says it holds."""
        held: dict[str, list[Any]] = {}
        for name, raw in manifest.items():
            entry = _entry_of(raw)
            if entry is not None and not entry.deleted:
                held[name] = [entry.v, entry.by]
        with self._lock:
            if self._held.get(device) != held:
                self._held[device] = held
                self._save()

    def note_records(self, device: str, records: Records) -> None:
        """Remember the keys that went to, or came from, ``device``."""
        with self._lock:
            held = self._held.setdefault(device, {})
            changed = False
            for name, record in records.items():
                if not isinstance(record, dict):
                    continue
                try:
                    version = [int(record["v"]), str(record["by"])]
                except (KeyError, TypeError, ValueError):
                    continue
                if record.get("value") is None:
                    changed = held.pop(name, None) is not None or changed
                elif held.get(name) != version:
                    held[name] = version
                    changed = True
            if changed:
                self._save()

    def held_by(self, secrets: SecretManager, me: str, device: str) -> list[str]:
        """Keys in use here that ``device`` was seen holding, same version."""
        with self._lock:
            self.refresh(secrets, me)
            seen = self._held.get(device, {})
            return sorted(
                name
                for name, e in self._entries.items()
                if not e.deleted
                and not e.local_only
                and seen.get(name) == [e.v, e.by]
                and secrets.get_backend_only(name)
            )

    def forget_device(self, device: str) -> None:
        with self._lock:
            if self._held.pop(device, None) is not None:
                self._save()

    def received_names(self, secrets: SecretManager, me: str) -> list[str]:
        """Keys here that another computer sent and nobody changed here since."""
        with self._lock:
            self.refresh(secrets, me)
            return sorted(
                name
                for name, e in self._entries.items()
                if e.received
                and not e.deleted
                and not e.local_only
                and secrets.get_backend_only(name)
            )

    def forget_received(self, secrets: SecretManager, me: str) -> list[str]:
        """Delete the keys other computers sent, here only (not a tombstone)."""
        with self._lock:
            names = self.received_names(secrets, me)
            for name in names:
                secrets.delete(name)
                del self._entries[name]
            if names:
                self._save()
        if names:
            from suzent.core.providers.helpers import invalidate_default_model_cache

            invalidate_default_model_cache()
        return names

    def status(self, secrets: SecretManager, me: str) -> list[dict[str, Any]]:
        with self._lock:
            self.refresh(secrets, me)
            rows = []
            for name in shareable_key_names():
                e = self._entries.get(name)
                stored = bool(secrets.get_backend_only(name))
                if not stored and not (e and e.local_only):
                    continue
                rows.append(
                    {
                        "name": name,
                        "provider": provider_label(name),
                        "stored": stored,
                        "received": bool(e and e.received),
                        "by": e.by if e else "",
                        "local_only": bool(e and e.local_only),
                    }
                )
            return rows


def _entry_of(raw: Any) -> Entry | None:
    if not isinstance(raw, list) or len(raw) < 2:
        return None
    try:
        return Entry(
            v=int(raw[0]),
            by=str(raw[1]),
            deleted=bool(len(raw) > 2 and raw[2]),
            local_only=bool(len(raw) > 3 and raw[3]),
        )
    except (TypeError, ValueError):
        return None


def parse_manifest(raw: Any) -> Manifest:
    if not isinstance(raw, dict):
        raise ValueError("Expected an object")
    out: Manifest = {}
    for name, value in raw.items():
        entry = _entry_of(value)
        if entry is not None:
            out[str(name)] = [entry.v, entry.by, entry.deleted, entry.local_only]
    return out


_ledger: KeyLedger | None = None
_ledger_lock = threading.Lock()


def get_key_ledger() -> KeyLedger:
    global _ledger
    with _ledger_lock:
        if _ledger is None:
            _ledger = KeyLedger()
        return _ledger
