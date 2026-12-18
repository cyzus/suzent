"""One backend per data dir.

Two backends on the same data dir share ``chats.db``, the log files and the
``.live`` run journals, and neither knows about the other: SQLite reports
"database is locked", the WAL never checkpoints, and Windows log rotation
fails on the file the other process holds open (issue #1087).

Every backend therefore holds an operating-system lock on
``<data dir>/runtime/backend.lock`` for its whole life. The OS drops the lock
when the process ends, however it ends, so a crashed backend never leaves a
stale lock behind. A small JSON file next to it names the holder, so a refused
start can say which process to quit. When the backend was given a control
token, a second, owner-only file records it, so ``suzent stop`` can ask the
holder to shut down through ``/service/stop`` instead of killing it.
"""

from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from suzent.config import DATA_DIR, RUNTIME_DIR
from suzent.logger import get_logger

logger = get_logger(__name__)

LOCK_FILE_NAME = "backend.lock"
OWNER_FILE_NAME = "backend.owner.json"
CONTROL_FILE_NAME = "backend.control.json"
CONTROL_TOKEN_ENV = "SUZENT_SERVICE_CONTROL_TOKEN"
# The desktop app reads this exit code as "another backend owns the data dir"
# and shows the holder from the owner file instead of a generic failure.
DATA_DIR_IN_USE_EXIT_CODE = 73
# Covers a predecessor that is still on its way out, e.g. a supervisor that
# starts the next backend as soon as it sees the old one exit.
DEFAULT_ACQUIRE_WAIT_SECONDS = 5.0
_POLL_SECONDS = 0.2


@dataclass(frozen=True)
class DataDirOwner:
    """Who holds the data dir, as the holder recorded it."""

    pid: int
    version: str
    run_mode: str
    source_root: str | None
    executable: str
    started_at: str

    def describe(self) -> str:
        origin = self.source_root or self.executable
        return (
            f"PID {self.pid}, version {self.version}, {self.run_mode}, "
            f"started {self.started_at}, from {origin}"
        )


@dataclass(frozen=True)
class BackendControl:
    """The token the holder accepts on ``/service/stop``."""

    pid: int
    token: str


class DataDirInUse(RuntimeError):
    """Another live backend holds the data dir."""

    def __init__(self, data_dir: Path, owner: DataDirOwner | None):
        self.data_dir = data_dir
        self.owner = owner
        holder = owner.describe() if owner else "a process that left no details"
        super().__init__(
            f"Another Suzent backend is already using {data_dir} ({holder}). "
            "Quit it before starting this one."
        )


def _try_lock(fd: int) -> bool:
    if sys.platform == "win32":
        import msvcrt

        os.lseek(fd, 0, os.SEEK_SET)
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True
    import fcntl

    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def _unlock(fd: int) -> None:
    if sys.platform == "win32":
        import msvcrt

        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        return
    import fcntl

    fcntl.flock(fd, fcntl.LOCK_UN)


def _current_owner() -> DataDirOwner:
    from suzent.version import get_backend_source_root, get_backend_version

    root = get_backend_source_root()
    return DataDirOwner(
        pid=os.getpid(),
        version=get_backend_version(),
        run_mode=os.getenv("SUZENT_RUN_MODE") or "standalone",
        source_root=str(root) if root else None,
        executable=sys.executable,
        started_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )


class DataDirLock:
    """The lock a backend holds on its data dir for as long as it runs."""

    def __init__(self, runtime_dir: Path = RUNTIME_DIR, data_dir: Path = DATA_DIR):
        self.data_dir = data_dir
        self.lock_path = runtime_dir / LOCK_FILE_NAME
        self.owner_path = runtime_dir / OWNER_FILE_NAME
        self.control_path = runtime_dir / CONTROL_FILE_NAME
        self._fd: int | None = None

    @property
    def held(self) -> bool:
        return self._fd is not None

    def read_owner(self) -> DataDirOwner | None:
        try:
            raw = json.loads(self.owner_path.read_text(encoding="utf-8"))
            return DataDirOwner(**raw)
        except (OSError, ValueError, TypeError):
            return None

    def read_control(self) -> BackendControl | None:
        try:
            raw = json.loads(self.control_path.read_text(encoding="utf-8"))
            return BackendControl(pid=int(raw["pid"]), token=str(raw["token"]))
        except (OSError, ValueError, TypeError, KeyError):
            return None

    def acquire(self, wait_seconds: float = 0.0) -> DataDirOwner:
        """Take the lock, waiting up to ``wait_seconds`` for a holder to exit.

        Raises :class:`DataDirInUse` when a live backend still holds it.
        """
        if self._fd is not None:
            raise RuntimeError("The data dir lock is already held by this object")
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        # Python opens it non-inheritable, so a backend this one spawns (the
        # Windows relaunch) does not keep the lock alive after we exit.
        fd = os.open(self.lock_path, os.O_RDWR | os.O_CREAT, 0o600)
        deadline = time.monotonic() + wait_seconds
        while not _try_lock(fd):
            if time.monotonic() >= deadline:
                os.close(fd)
                raise DataDirInUse(self.data_dir, self.read_owner())
            time.sleep(_POLL_SECONDS)
        self._fd = fd
        owner = _current_owner()
        try:
            self._write_owner(owner)
        except OSError as error:
            logger.warning(f"Could not record the data dir lock holder: {error}")
        self._write_control(owner.pid)
        return owner

    def _write_control(self, pid: int) -> None:
        token = os.environ.get(CONTROL_TOKEN_ENV, "")
        if not token:
            # A token left by an earlier holder would name a process that is gone.
            self.control_path.unlink(missing_ok=True)
            return
        temporary = self.control_path.with_name(f".{CONTROL_FILE_NAME}.{pid}.tmp")
        try:
            fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump({"pid": pid, "token": token}, handle)
            temporary.replace(self.control_path)
        except OSError as error:
            logger.warning(f"Could not record the backend control token: {error}")

    def _write_owner(self, owner: DataDirOwner) -> None:
        temporary = self.owner_path.with_name(f".{OWNER_FILE_NAME}.{owner.pid}.tmp")
        temporary.write_text(json.dumps(asdict(owner), indent=2), encoding="utf-8")
        temporary.replace(self.owner_path)

    def release(self) -> None:
        """Drop the lock. The file stays: removing it would race the next holder."""
        fd, self._fd = self._fd, None
        if fd is None:
            return
        owner = self.read_owner()
        if owner is not None and owner.pid == os.getpid():
            self.owner_path.unlink(missing_ok=True)
        control = self.read_control()
        if control is not None and control.pid == os.getpid():
            self.control_path.unlink(missing_ok=True)
        try:
            _unlock(fd)
        except OSError:
            pass
        os.close(fd)


_active: DataDirLock | None = None


def acquire_for_process(
    wait_seconds: float = DEFAULT_ACQUIRE_WAIT_SECONDS,
) -> DataDirLock:
    """Take the data dir lock for the rest of this process's life."""
    global _active
    lock = DataDirLock()
    lock.acquire(wait_seconds=wait_seconds)
    _active = lock
    return lock


def release_for_process() -> None:
    """Release this process's lock before handing the data dir to a successor."""
    global _active
    lock, _active = _active, None
    if lock is not None:
        lock.release()
