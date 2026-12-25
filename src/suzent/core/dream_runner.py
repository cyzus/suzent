"""Dream runner — autonomous memory consolidation.

A background BaseBrain service that, on a gate (time + volume) or on demand, runs a
forked, tool-restricted agent which consolidates the append-only daily memory logs
into the notebook vault (the "wiki keeper", run autonomously). The agent commits its
own work to the vault's history; the runner owns the watermark and closes each run
with one commit that carries its summary.

See docs/08-developing/architecture/memory-architecture.md for the design, and
docs/03-features/memory/README.md for the user-facing behaviour.
"""

import asyncio
import re
import shutil
import threading
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date as Date, datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, Awaitable, List, Optional

from suzent.config import CONFIG
from suzent.core.base_brain import BaseBrain, get_active
from suzent.database import get_database
from suzent.logger import get_logger
from suzent.memory.lifecycle import get_memory_manager
from suzent.memory import memory_context

if TYPE_CHECKING:
    from suzent.memory.source_chats import SourceChat

logger = get_logger(__name__)

DREAM_CHAT_ID = "system-dream"
# Git commands the tidy-up runs without asking the approval model: each one only
# reads the vault history or adds to it, and `keep_history` joins back anything
# a rewrite drops. Anything else in the shell is still reviewed.
_GIT_ALLOW_RULES = [
    {
        "tool": "ShellTool",
        "behavior": "allow",
        "matcher": {"type": "command_prefix", "value": f"git {sub}"},
        "source": "runtime",
        "description": "Vault history command run by the memory tidy-up",
    }
    for sub in ("log", "show", "diff", "status", "add", "commit", "restore")
]
DREAM_LINT_CHAT_ID = "system-dream-lint"
DREAM_MERGE_CHAT_ID = "system-dream-merge"
# A merge settles a few pages; it should not hold sync up for a whole tidy-up's time.
MERGE_TIMEOUT_S = 600
# A day the dream gave up on is retried after 1, 2, 4... days, never further apart.
MAX_DEFERRED_WAIT_DAYS = 30
# Conversations listed in one brief; the rest are found by searching the folder.
SOURCE_CHATS_SHOWN = 30
# Under /shared, which the file tools reach in host and sandbox mode alike.
SOURCE_CHATS_DIR = "dream-conversations"
_MERGE_TOOLS = ["ReadFileTool", "WriteFileTool", "EditFileTool", "GlobTool", "GrepTool"]
# Two worker threads must not merge the same conflict copies at once.
_CONFLICTS_LOCK = threading.Lock()
_REASONING_DETAILS_RE = re.compile(
    r"<details\s+data-reasoning=[\"']true[\"'][^>]*>.*?</details>\s*",
    re.IGNORECASE | re.DOTALL,
)


def get_active_dream_runner() -> Optional["DreamRunner"]:
    """Return the active DreamRunner instance, or None."""
    return get_active(DreamRunner)


class DreamRunner(BaseBrain):
    """Gated autonomous consolidation of daily logs into the notebook vault."""

    _brain_name = "DreamRunner"

    def __init__(self):
        super().__init__()
        self._lock = asyncio.Lock()
        # Ephemeral pacing state (NOT the watermark, which lives in dream_state.json).
        self._last_attempt_at: float = 0.0
        # batch-end-date -> consecutive no-op count. Mirrors the durable copy in
        # this computer's vault folder (dream_state.json); see _load_failures.
        self._failures: dict = {}
        self._failures_loaded = False
        self._last_started_at: Optional[str] = None
        self._last_finished_at: Optional[str] = None
        self._last_result: Optional[dict[str, Any]] = None
        self._last_ingest_finished_at: Optional[str] = None
        self._last_ingest_result: Optional[dict[str, Any]] = None
        self._last_lint_finished_at: Optional[str] = None
        self._last_lint_result: Optional[dict[str, Any]] = None
        self._phase: str = "idle"
        self._background_task: Optional[asyncio.Task] = None
        self._reindex_task: Optional[asyncio.Task] = None
        # Vault files the running agent wrote, to undo if the run stops half way.
        self._touched_paths: set[str] = set()
        # Lint pacing (ephemeral; the durable "last lint" date is shared in the vault).
        self._last_lint_attempt_at: float = 0.0

    async def _run_loop(self):
        # Let startup settle before the first tick.
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            return
        while self._running:
            try:
                await self._tick()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Dream loop error: {e}")
            try:
                await asyncio.sleep(
                    max(60, CONFIG.memory_consolidation_interval_seconds)
                )
            except asyncio.CancelledError:
                break

    # ----- helpers -----

    @staticmethod
    def _today_utc() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def _load_failures(self, mgr) -> None:
        """Hydrate retry counters from disk once per process.

        Retry-then-skip only works if the count survives a restart: the runner is
        gated to one attempt per batch per app run, so an in-memory counter never
        reaches max_retries on a desktop app and the backlog wedges silently.
        """
        if self._failures_loaded:
            return
        try:
            self._failures = mgr.markdown_store.read_dream_failures()
        except Exception as e:
            logger.warning(f"[dream] could not read pacing state: {e}")
            self._failures = {}
        self._failures_loaded = True

    def _save_failures(self, mgr) -> None:
        try:
            mgr.markdown_store.write_dream_failures(self._failures)
        except Exception as e:
            logger.warning(f"[dream] could not persist pacing state: {e}")

    def _pending_dates(self, mgr, watermark: Optional[str]) -> List[str]:
        """Dates not yet consolidated and strictly before today (UTC).

        A day counts when it has a log, or when a conversation went wrong on it:
        capture may have taken nothing from exactly the day worth reading.
        """
        today = self._today_utc()
        days = {p.stem for p in mgr.markdown_store.archive_dir.glob("????-??-??.md")}
        dates: List[str] = []
        for d in sorted(days | self._days_gone_wrong()):
            if d >= today:  # never touch today's in-progress log
                continue
            if watermark and d <= watermark:
                continue
            dates.append(d)
        return dates

    def _pending_confirmations(self, mgr) -> int:
        """How many confirmation records are waiting for a dream to fold them in.

        These are the facts the write path deliberately kept out of the daily logs,
        so they raise no pending date and cannot start a run by themselves. Without
        counting them, an install that is caught up on logs reports nothing pending
        while the sidecar grows without bound.
        """
        try:
            return len(mgr.markdown_store.read_confirmations())
        except Exception:
            return 0

    def _queues_due(self, mgr) -> bool:
        """Whether the runner-owned queues justify a run with no new logs."""
        return bool(self._settle_sync_conflicts(mgr)) or (
            self._pending_confirmations(mgr)
            >= CONFIG.memory_consolidation_min_confirmations
        )

    @staticmethod
    def _settle_sync_conflicts(mgr) -> list:
        """Merge what a sync service left as conflict copies; return page copies left.

        Two computers sharing the vault through a file-sync folder each write their
        own changes, and the service keeps both versions of a file they both touched.
        Append-only files merge here; page copies go to the dream.
        """
        from suzent.memory import sync_conflicts

        try:
            with _CONFLICTS_LOCK:
                return sync_conflicts.reconcile(mgr.markdown_store.notebook_dir)
        except Exception as e:
            logger.warning(f"[dream] could not check for sync conflict copies: {e}")
            return []

    def _count_fact_lines(self, mgr, dates: List[str]) -> int:
        n = 0
        for d in dates:
            p = mgr.markdown_store.archive_dir / f"{d}.md"
            if not p.exists():
                continue
            for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
                if re.match(r"^-\s*\[", line.strip()):
                    n += 1
        return n

    def _content_pages_state(self, mgr) -> dict:
        """mtime snapshot of content pages (proof-of-work signal; excludes nav files)."""
        state: dict = {}
        try:
            for p in mgr.markdown_store.list_notebook_pages():
                try:
                    state[str(p)] = p.stat().st_mtime
                except Exception:
                    continue
        except Exception:
            pass
        return state

    @staticmethod
    async def _history_head() -> Optional[str]:
        from suzent.memory.vault_history import get_history

        history = get_history()
        return await history.head() if history else None

    @staticmethod
    async def _made_own_commits(before: Optional[str]) -> bool:
        """Whether this run committed anything; chats commit to the same history."""
        from suzent.memory.vault_history import get_history

        history = get_history()
        return bool(history and await history.own_commits_since(before))

    def status(self) -> dict[str, Any]:
        """Return a frontend-safe snapshot of dream consolidation state."""
        running = self._lock.locked() or self._phase == "queued"
        persisted_ingest = self._load_last_result_from_dream_chat(
            DREAM_CHAT_ID,
            phase="ingest",
        )
        persisted_lint = self._load_last_result_from_dream_chat(
            DREAM_LINT_CHAT_ID,
            phase="lint",
        )
        last_ingest_finished_at = self._last_ingest_finished_at or persisted_ingest.get(
            "last_finished_at"
        )
        last_ingest_result = self._last_ingest_result or persisted_ingest.get(
            "last_result"
        )
        last_lint_finished_at = self._last_lint_finished_at or persisted_lint.get(
            "last_finished_at"
        )
        last_lint_result = self._last_lint_result or persisted_lint.get("last_result")
        last_started_at = self._last_started_at or persisted_ingest.get(
            "last_started_at"
        )
        last_finished_at = self._last_finished_at or last_ingest_finished_at
        last_result = self._last_result or last_ingest_result
        mgr = get_memory_manager()
        if not mgr or not getattr(mgr, "markdown_store", None):
            return {
                "active": True,
                "available": False,
                "running": running,
                "phase": self._phase,
                "reason": "memory system unavailable",
                "enabled": CONFIG.memory_consolidation_enabled,
                "last_started_at": last_started_at,
                "last_finished_at": last_finished_at,
                "last_result": last_result,
                "last_ingest_finished_at": last_ingest_finished_at,
                "last_ingest_result": last_ingest_result,
                "last_lint_finished_at": last_lint_finished_at,
                "last_lint_result": last_lint_result,
            }

        # Status can run in a worker thread. Never hydrate the live runner here:
        # a slow read could overwrite retry counts recorded by a concurrent run.
        failures = dict(self._failures)
        if not self._failures_loaded:
            try:
                failures = mgr.markdown_store.read_dream_failures()
            except Exception:
                logger.warning("[dream] could not read pacing state for status")
        watermark = mgr.markdown_store.read_watermark()
        pending = self._pending_dates(mgr, watermark)
        pending_facts = self._count_fact_lines(mgr, pending)
        all_dates = [
            p.stem
            for p in sorted(mgr.markdown_store.archive_dir.glob("????-??-??.md"))
            if p.stem < self._today_utc()
        ]
        deferred = self._deferred_days(mgr)
        consolidated_count = len(
            [d for d in all_dates if watermark and d <= watermark and d not in deferred]
        )
        total_count = len(all_dates)
        progress_percent = (
            round((consolidated_count / total_count) * 100) if total_count > 0 else 100
        )
        next_batch = pending[: CONFIG.memory_consolidation_max_days]
        available = bool(getattr(mgr, "llm_client", None))
        last_lint = mgr.markdown_store.read_last_lint_date()
        lint_days = self._days_since(last_lint)
        return {
            "active": True,
            "available": available,
            "reason": None if available else "consolidation model unavailable",
            "enabled": CONFIG.memory_consolidation_enabled,
            "running": running,
            "phase": self._phase,
            "watermark": watermark,
            "pending_dates": pending,
            "pending_count": len(pending),
            "pending_facts": pending_facts,
            # Days set aside after repeated failures, each waiting for its own retry.
            "deferred_dates": sorted(deferred),
            # Surfaced so a caught-up install does not read as "nothing pending" while
            # the sidecar holds work: these are facts memory captured that no daily log
            # shows, and only a dream retires them.
            "pending_confirmations": self._pending_confirmations(mgr),
            "archive_count": total_count,
            "consolidated_count": consolidated_count,
            "progress_percent": progress_percent,
            "next_batch_end": next_batch[-1] if next_batch else None,
            "last_attempt_at": self._last_attempt_at or None,
            "last_started_at": last_started_at,
            "last_finished_at": last_finished_at,
            "last_result": last_result,
            "last_ingest_finished_at": last_ingest_finished_at,
            "last_ingest_result": last_ingest_result,
            "last_lint_finished_at": last_lint_finished_at,
            "last_lint_result": last_lint_result,
            "failures": failures,
            "min_facts": CONFIG.memory_consolidation_min_facts,
            "min_hours": CONFIG.memory_consolidation_min_hours,
            "max_days": CONFIG.memory_consolidation_max_days,
            "lint_enabled": CONFIG.memory_lint_enabled,
            "lint_last_run": last_lint,
            "lint_days_since": round(lint_days, 1) if lint_days is not None else None,
            "lint_due": self._lint_due(mgr) if not pending else False,
            "lint_min_days": CONFIG.memory_lint_min_days,
        }

    # ----- gate + run -----

    async def _tick(self):
        if not CONFIG.memory_consolidation_enabled or self._lock.locked():
            return
        mgr = get_memory_manager()
        if not mgr or not mgr.markdown_store or not mgr.llm_client:
            return
        self._load_failures(mgr)

        # The vault may sit in a cloud-synced folder, where reading an online-only
        # file blocks until it downloads: every scan of it runs off the event loop.
        watermark = mgr.markdown_store.read_watermark()
        pending = await asyncio.to_thread(self._pending_dates, mgr, watermark)
        if pending:
            facts = await asyncio.to_thread(self._count_fact_lines, mgr, pending)
            if facts == 0 and not (
                await asyncio.to_thread(self._days_gone_wrong) & set(pending)
            ):
                # No candidates and nothing that went wrong: no model call.
                async with self._lock:
                    await self._advance_watermark(mgr, pending[-1])
                return
            behind = len(pending) > CONFIG.memory_consolidation_max_days
            if not behind:
                # Steady state: run on enough new material or once a day, whichever
                # comes first. A batch that already failed waits out the day.
                batch_end = pending[: CONFIG.memory_consolidation_max_days][-1]
                elapsed = time.time() - self._last_attempt_at
                enough = (
                    facts >= CONFIG.memory_consolidation_min_facts
                    and not self._failures.get(batch_end, 0)
                )
                if (
                    not enough
                    and elapsed < CONFIG.memory_consolidation_min_hours * 3600
                ):
                    return
            # behind => sprint (ignore the daily/volume gate) until caught up.
            await self._run_dream(mgr, watermark, pending)
            return

        # Caught up on logs, but the queues the write path fills raise no pending date
        # of their own. Same backoff as steady-state ingest, so this stays occasional.
        if await asyncio.to_thread(self._queues_due, mgr):
            if (
                time.time() - self._last_attempt_at
            ) >= CONFIG.memory_consolidation_min_hours * 3600:
                await self._run_dream(mgr, watermark, [])
                return

        day = self._deferred_due(mgr)
        if day and (
            time.time() - self._last_attempt_at
            >= CONFIG.memory_consolidation_min_hours * 3600
        ):
            await self._run_dream(mgr, watermark, [], retry_day=day)
            return

        # Ingest is caught up. Only now consider the (slower) lint pass, so the
        # editorial audit never starves new-log consolidation.
        if self._lint_due(mgr):
            await self._run_lint(mgr)

    async def force_run(self) -> dict:
        """On-demand consolidation — bypasses time+volume gates (not the lock)."""
        mgr = get_memory_manager()
        if not mgr or not mgr.markdown_store or not mgr.llm_client:
            return {"ran": False, "reason": "memory system unavailable"}
        watermark = mgr.markdown_store.read_watermark()
        pending = await asyncio.to_thread(self._pending_dates, mgr, watermark)
        if not pending and not self._pending_confirmations(mgr):
            if day := min(self._deferred_days(mgr), default=None):
                return await self._run_dream(mgr, watermark, [], retry_day=day)
            return {"ran": False, "reason": "nothing pending"}
        return await self._run_dream(mgr, watermark, pending)

    def start_force_run(self) -> dict:
        """Start on-demand ingest consolidation in the background for UI triggers."""
        if self._lock.locked() or self._phase == "queued":
            return {"ran": False, "started": False, "reason": "already running"}

        mgr = get_memory_manager()
        if not mgr or not mgr.markdown_store or not mgr.llm_client:
            return {
                "ran": False,
                "started": False,
                "reason": "memory system unavailable",
            }

        watermark = mgr.markdown_store.read_watermark()
        pending = self._pending_dates(mgr, watermark)
        retry_day = None
        if not pending and not self._pending_confirmations(mgr):
            retry_day = min(self._deferred_days(mgr), default=None)
            if not retry_day:
                return {"ran": False, "started": False, "reason": "nothing pending"}

        self._phase = "queued"
        batch = pending[: CONFIG.memory_consolidation_max_days]
        target = retry_day or (batch[-1] if batch else (watermark or self._today_utc()))
        task = asyncio.create_task(
            self._run_dream(mgr, watermark, pending, retry_day=retry_day)
        )
        self._background_task = task

        def _done(done_task: asyncio.Task) -> None:
            try:
                done_task.result()
            except Exception as e:
                self._phase = "idle"
                logger.error(f"[dream] background run failed: {e}")

        task.add_done_callback(_done)
        return {
            "ran": True,
            "started": True,
            "phase": "ingest",
            "watermark": watermark,
            "target": target,
        }

    def start_lint_run(self) -> dict:
        """Start an on-demand lint pass in the background for UI triggers."""
        if self._lock.locked() or self._phase == "queued":
            return {"ran": False, "started": False, "reason": "already running"}

        mgr = get_memory_manager()
        if not mgr or not mgr.markdown_store or not mgr.llm_client:
            return {
                "ran": False,
                "started": False,
                "reason": "memory system unavailable",
            }
        if not CONFIG.memory_lint_enabled:
            return {"ran": False, "started": False, "reason": "lint disabled"}

        self._phase = "queued"
        task = asyncio.create_task(self._run_lint(mgr))
        self._background_task = task

        def _done(done_task: asyncio.Task) -> None:
            try:
                done_task.result()
            except Exception as e:
                self._phase = "idle"
                logger.error(f"[dream] background lint failed: {e}")

        task.add_done_callback(_done)
        return {"ran": True, "started": True, "phase": "lint"}

    def is_busy(self) -> bool:
        """Whether a tidy-up, lint or merge run holds the vault right now."""
        return self._lock.locked()

    async def resolve_merge(self, paths: List[str]) -> bool:
        """Let the agent finish a sync merge whose *paths* git left conflicted.

        Needs git in the agent's shell (host mode) and a model. Returns whether
        the run happened; the caller checks the merge itself and keeps both
        versions of anything left unsettled.
        """
        mgr = get_memory_manager()
        git_env = self._git_shell_env()
        if not paths or not git_env or not mgr or not mgr.llm_client:
            return False
        if self._lock.locked():
            return False
        async with self._lock:
            self._phase = "merging"
            try:
                await self._reset_dream_chat(
                    DREAM_MERGE_CHAT_ID, title="Memory: merge from other computers"
                )
                roots = self._dream_roots()
                summary = await self._run_forked_agent(
                    DREAM_MERGE_CHAT_ID,
                    memory_context.build_merge_system_prompt(roots),
                    memory_context.build_merge_instructions(roots, paths),
                    git_env=git_env,
                    timeout=MERGE_TIMEOUT_S,
                    tools=_MERGE_TOOLS,
                )
                logger.info(f"[dream] merge run: {summary}")
                return True
            except Exception as e:
                logger.warning(f"[dream] merge run failed: {e}")
                return False
            finally:
                self._phase = "idle"

    @staticmethod
    def _days_gone_wrong() -> set[str]:
        """Days on which a conversation held a failure or a correction."""
        from suzent.memory.source_chats import SourceChats

        try:
            return SourceChats().days_gone_wrong()
        except Exception as e:
            logger.warning(f"[dream] could not check the source conversations: {e}")
            return set()

    @staticmethod
    @asynccontextmanager
    async def _source_files(
        after: str, through: str
    ) -> AsyncIterator[dict[str, "SourceChat"]]:
        """Export the conversations behind the logs of a run while the block runs.

        Yields them by the path of their file.
        """
        from suzent.memory.source_chats import SourceChats

        folder = Path(CONFIG.sandbox_data_path) / "shared" / SOURCE_CHATS_DIR

        def _export() -> dict[str, "SourceChat"]:
            source = SourceChats()
            chats = source.in_days(after, through)
            names = source.export(chats, folder)
            return {
                f"/shared/{SOURCE_CHATS_DIR}/{names[chat.chat_id]}": chat
                for chat in chats
            }

        try:
            try:
                files = await asyncio.to_thread(_export)
            except Exception as e:
                logger.warning(f"[dream] could not export the conversations: {e}")
                files = {}
            yield files
        finally:
            await asyncio.to_thread(shutil.rmtree, folder, ignore_errors=True)

    @staticmethod
    async def _read_conversations(
        mgr, files: dict[str, "SourceChat"]
    ) -> tuple[list[str], list[str]]:
        """Have readers go through the conversations where something went wrong.

        Returns what they found and the list of conversations, one line each for the
        brief. One a reader could not finish is marked for the dream to read.
        """
        from suzent.memory.source_readers import read_chats

        findings = []
        try:
            findings = await read_chats(
                mgr.llm_client,
                [chat for chat in files.values() if chat.signal],
                rejected=mgr.markdown_store.read_rejected(),
            )
        except Exception as e:
            logger.warning(f"[dream] could not read the conversations: {e}")
        unread = {f.chat.chat_id: f.unread_from for f in findings if f.unread_from}
        found = [line for f in findings for line in f.render()]
        logger.info(
            f"[dream] read {len(findings) - len(unread)} of {len(findings)} "
            f"conversation(s) where something went wrong: {len(found)} finding(s)"
        )
        listed = sorted(files.items(), key=lambda item: item[1].chat_id not in unread)
        lines = []
        for path, chat in listed[: max(SOURCE_CHATS_SHOWN, len(unread))]:
            turn = unread.get(chat.chat_id)
            mark = f" [not read from turn {turn}]" if turn else ""
            lines.append(f"{path}: {chat.render()}{mark}")
        return found, lines

    # ----- days given up on -----

    @staticmethod
    def _deferred_days(mgr) -> dict[str, dict]:
        try:
            return mgr.markdown_store.read_deferred_days()
        except Exception as e:
            logger.warning(f"[dream] could not read the deferred days: {e}")
            return {}

    def _deferred_due(self, mgr) -> Optional[str]:
        """The oldest deferred day whose wait is over."""
        today = Date.fromisoformat(self._today_utc())
        for day, row in sorted(self._deferred_days(mgr).items()):
            wait = min(2 ** row["attempts"], MAX_DEFERRED_WAIT_DAYS)
            try:
                last = Date.fromisoformat(str(row.get("last")))
            except ValueError:
                return day
            if today >= last + timedelta(days=wait):
                return day
        return None

    def _defer(self, mgr, days: List[str]) -> None:
        """Set *days* aside to be retried one at a time, waiting longer each time."""
        deferred = self._deferred_days(mgr)
        for day in days:
            attempts = deferred[day]["attempts"] + 1 if day in deferred else 0
            deferred[day] = {"attempts": attempts, "last": self._today_utc()}
        mgr.markdown_store.write_deferred_days(deferred)

    def _settle_deferred(self, mgr, day: str) -> None:
        deferred = self._deferred_days(mgr)
        deferred.pop(day, None)
        mgr.markdown_store.write_deferred_days(deferred)

    async def _run_dream(
        self,
        mgr,
        watermark: Optional[str],
        pending: List[str],
        *,
        retry_day: Optional[str] = None,
    ) -> dict:
        return await self._in_history(
            self._run_dream_once(mgr, watermark, pending, retry_day=retry_day)
        )

    async def _run_dream_once(
        self,
        mgr,
        watermark: Optional[str],
        pending: List[str],
        *,
        retry_day: Optional[str] = None,
    ) -> dict:
        """One ingest run: the oldest pending days, or a *retry_day* set aside earlier.

        A retried day is behind the watermark, which therefore stays where it is.
        """
        if self._lock.locked():
            return {"ran": False, "reason": "already running"}
        async with self._lock:
            self._phase = "preparing"
            # force_run reaches here without going through _tick.
            self._load_failures(mgr)
            self._last_attempt_at = time.time()
            self._last_started_at = datetime.now(timezone.utc).isoformat()
            batch = pending[: CONFIG.memory_consolidation_max_days]
            # A queue-only run has no new logs, so there is no new watermark: it stays
            # where it is and the agent works the confirmations and revisit queues over
            # an empty date range. `w_new` is still needed as the retry-counter key.
            queues_only = not batch and not retry_day
            w_new = retry_day or (
                batch[-1] if batch else (watermark or self._today_utc())
            )
            advances = bool(batch) and not retry_day

            # A batch that keeps producing nothing must not wedge the backlog, so its
            # days are set aside and retried one by one once the rest is done.
            # A queue-only run has no backlog to wedge and shares its key with the date
            # already consolidated, so it neither reads nor writes the retry counters.
            if (
                advances
                and self._failures.get(w_new, 0)
                >= CONFIG.memory_consolidation_max_retries
            ):
                logger.warning(f"[dream] setting aside the batch through {w_new}")
                # Before the watermark moves: the indexer drops the days behind it.
                self._defer(mgr, batch)
                await self._advance_watermark(mgr, w_new)
                self._failures.pop(w_new, None)
                self._save_failures(mgr)
                result = {
                    "ran": True,
                    "phase": "ingest",
                    "skipped": True,
                    "watermark": w_new,
                }
                self._record_result(result)
                return result

            start = watermark or "0000-00-00"
            if retry_day:
                start = (Date.fromisoformat(retry_day) - timedelta(days=1)).isoformat()
            before = await asyncio.to_thread(self._content_pages_state, mgr)
            head_before = await self._history_head()
            # What the agent is about to be shown, in both senses that matter when the
            # sidecar is cleared: how long the file was (conversations keep appending
            # while it runs, and none of that may be dropped) and which claims made it
            # into the bounded prompt (the rest keep their evidence for the next run).
            try:
                consumed_confirmations = len(mgr.markdown_store.read_confirmations())
                shown_confirmations = mgr.markdown_store.summarize_confirmations()
            except Exception:
                consumed_confirmations = 0
                shown_confirmations = []

            self._pause_watcher()
            agent_ok = False
            summary = ""
            try:
                await self._reset_dream_chat(
                    DREAM_CHAT_ID,
                    title="Memory consolidation (dream ingest)",
                )
                self._phase = "running_agent"
                summary = await self._run_agent(mgr, start, w_new, shown_confirmations)
                agent_ok = True
            except Exception as e:
                logger.error(f"[dream] agent run failed: {e}")
            finally:
                self._resume_watcher()

            self._phase = "finalizing"
            # Advance ONLY when the agent finished cleanly AND produced real page
            # changes. A failed or timed-out run can leave a partially-written page,
            # so "a content page changed" alone is NOT proof of work — advancing on it
            # would mark the whole batch consolidated and let the indexer drop the raw
            # daily logs (<= watermark) for facts that were never folded into the vault
            # (silent data loss). On any failure we bump the retry counter and keep the
            # watermark put, so the batch is re-attempted from the same start (and
            # eventually retry-skipped if it stays un-consolidatable).
            changed = await asyncio.to_thread(self._content_pages_state, mgr) != before
            # A batch the dream judged and skipped in full changes no page but is
            # still worked: it commits its skips to the vault history.
            recorded = await self._made_own_commits(head_before)
            if agent_ok and advances and not (changed or recorded):
                # With no candidates to file or skip, reading the conversations and
                # finding no lesson in them is a finished run.
                recorded = not await asyncio.to_thread(
                    self._count_fact_lines, mgr, batch
                )
            if not (agent_ok and (changed or recorded)):
                if retry_day:
                    self._defer(mgr, [retry_day])
                elif advances:
                    self._failures[w_new] = self._failures.get(w_new, 0) + 1
                    self._save_failures(mgr)
                reason = (
                    "agent run failed/timed out"
                    if not agent_ok
                    else "no content changes"
                )
                logger.info(
                    f"[dream] not advancing ({reason}); watermark stays {watermark} (target {w_new})"
                )
                result = {
                    "ran": True,
                    "phase": "ingest",
                    "changed": changed,
                    "advanced": False,
                    "watermark": watermark,
                    "summary": summary or reason,
                }
                self._record_result(result)
                return result

            if retry_day:
                self._settle_deferred(mgr, retry_day)
            elif advances:
                self._failures.pop(w_new, None)
                self._save_failures(mgr)
                await self._advance_watermark(mgr, w_new)
            # Deletes the conflict copies the agent emptied after merging them.
            await asyncio.to_thread(self._settle_sync_conflicts, mgr)
            result_summary = summary or (
                "Worked the confirmation and revisit queues."
                if queues_only
                else f"Consolidated through {w_new}."
            )
            # Only the confirmations the agent actually saw, and only now that the run
            # is known good. A failed run keeps them queued for the next one.
            if consumed_confirmations:
                mgr.markdown_store.clear_confirmations(
                    consumed_confirmations,
                    folded=[r.get("content", "") for r in shown_confirmations],
                )
            # The agent maintains MEMORY.md itself; this only fills in a missing map.
            try:
                await mgr.ensure_memory_map()
            except Exception as e:
                logger.warning(f"[dream] could not draft MEMORY.md: {e}")
            logger.info(f"[dream] consolidated through {w_new}")
            result = {
                "ran": True,
                "phase": "ingest",
                "changed": True,
                "advanced": True,
                "watermark": watermark if retry_day else w_new,
                "summary": result_summary,
            }
            # Consolidation is durably complete now (watermark + MEMORY.md). The search
            # reindex is just index maintenance and can be SLOW (minutes on fat early
            # logs, hundreds of embeddings each) — running it inline pins the panel in
            # 'finalizing' and holds the lock the whole time. Mark the run done and fan
            # the reindex out to the background instead.
            self._record_result(result)
            self._schedule_reindex(mgr)
            return result

    async def _in_history(self, run: Awaitable[dict]) -> dict:
        """Close a tidy-up with one commit in the vault's history.

        What changed before it, outside Suzent, is committed first, so the
        commits that follow hold only the tidy-up's own work. The agent commits
        as it goes; the closing commit carries the run's summary and watermark,
        and whatever the agent left uncommitted, including the edits of a run
        that stopped half way. A finished run is closed even when the agent
        committed everything, so each run is marked in the history. Commits the
        agent rewrote with its shell are joined back in first. A run that stopped
        keeps its commits, and its uncommitted edits to the files it wrote are
        set aside (`VaultHistory.set_aside`) rather than left half made.
        """
        from suzent.memory.vault_history import get_history, tidy_up_message

        history = None if self._lock.locked() else get_history()
        before = None
        if history:
            await history.record_outside_changes()
            before = await history.head()
            self._touched_paths = set()
        result = await run
        if history:
            await history.keep_history(before)
        if history and result.get("ran"):
            message, trailers = tidy_up_message(result)
            finished = result.get("advanced") or result.get("ok")
            if not finished:
                # The batch is redone from the same logs next time, so a half-made
                # edit would only leave the vault inconsistent until then.
                aside = await history.set_aside(message, self._touched_paths)
                if aside:
                    logger.info(f"[dream] set unfinished edits aside as {aside}")
            await history.commit(message, trailers=trailers, allow_empty=True)
        return result

    def _record_result(self, result: dict[str, Any]) -> None:
        self._last_result = result
        self._last_finished_at = datetime.now(timezone.utc).isoformat()
        if result.get("phase") == "lint":
            self._last_lint_result = result
            self._last_lint_finished_at = self._last_finished_at
        else:
            self._last_ingest_result = result
            self._last_ingest_finished_at = self._last_finished_at
        self._phase = "idle"

    @staticmethod
    def _clean_summary(content: str) -> str:
        return _REASONING_DETAILS_RE.sub("", content).strip()

    def _extract_final_summary_from_message(self, message: dict[str, Any]) -> str:
        """Return the final assistant text block from a persisted display message."""
        parts = message.get("parts")
        if isinstance(parts, list):
            final_text_parts: list[str] = []
            for part in parts:
                if not isinstance(part, dict):
                    continue
                part_type = part.get("type")
                if part_type == "tool":
                    final_text_parts.clear()
                    continue
                if part_type != "text":
                    continue
                text = part.get("text")
                if isinstance(text, str) and text.strip():
                    final_text_parts.append(text)
            if final_text_parts:
                return self._clean_summary("".join(final_text_parts))

        return self._clean_summary(str(message.get("content") or ""))

    def _load_last_result_from_dream_chat(
        self,
        chat_id: str,
        *,
        phase: str,
    ) -> dict[str, Any]:
        try:
            chat = get_database().get_chat(chat_id)
            if not chat:
                return {}
            for message in reversed(chat.messages or []):
                if not isinstance(message, dict) or message.get("role") != "assistant":
                    continue
                if message.get("_streaming_draft"):
                    continue
                content = self._extract_final_summary_from_message(message)
                if not content:
                    continue
                return {
                    "last_started_at": None,
                    "last_finished_at": chat.updated_at.isoformat()
                    if chat.updated_at
                    else None,
                    "last_result": {
                        "ran": True,
                        "phase": phase,
                        "summary": content,
                    },
                }
        except Exception as e:
            logger.debug(f"[dream] failed to load last result from chat: {e}")
        return {}

    async def _advance_watermark(self, mgr, w_new: str):
        mgr.markdown_store.write_watermark(w_new)

    # Below this, a "superseded" line is too generic to safely match a log line.
    MIN_SUPERSEDED_CHARS = 24

    async def _retire_superseded(self, mgr) -> int:
        """Tombstone the fact lines the dream folded into the vault, then reindex.

        The daily logs stay append-only — nothing is rewritten. Tombstoning is what
        removes the derived row, and it is the runner's job rather than the agent's
        so the agent never touches the index. The explicit per-date reindex is not
        optional: appending a tombstone does not change the log's mtime, so
        `check_and_update` would never revisit those days on its own.
        """
        store_md = mgr.markdown_store
        try:
            lines = store_md.read_superseded()
        except Exception as e:
            logger.warning(f"[dream] could not read superseded facts: {e}")
            return 0
        if not lines:
            return 0

        kept = [ln for ln in lines if len(ln) >= self.MIN_SUPERSEDED_CHARS]
        if len(kept) != len(lines):
            logger.info(
                f"[dream] ignoring {len(lines) - len(kept)} superseded line(s) too "
                "short to match a log line unambiguously"
            )
        if not kept:
            store_md.clear_superseded()
            return 0

        dates = await asyncio.to_thread(store_md.archive_dates_containing, kept)
        for content in kept:
            try:
                await store_md.append_tombstone(content)
            except Exception as e:
                logger.warning(f"[dream] failed to tombstone a superseded fact: {e}")

        for date in dates:
            try:
                await mgr._core_indexer.reindex_file_now(
                    markdown_store=store_md,
                    lancedb_store=mgr.store,
                    embedding_gen=mgr.embedding_gen,
                    user_id=CONFIG.user_id,
                    label="archive",
                    filename=f"{date}.md",
                )
            except Exception as e:
                logger.error(f"[dream] reindex of {date} after supersede failed: {e}")

        # Cleared only after the tombstones are durable: a crash before this point
        # replays the same lines next run, which is idempotent. Clearing first would
        # lose them.
        store_md.clear_superseded()
        logger.info(
            f"[dream] retired {len(kept)} superseded fact(s) across {len(dates)} log(s)"
        )
        return len(kept)

    async def _reindex(self, mgr) -> None:
        """Reconcile the vault into the search index, with a hard timeout.

        The indexer embeds every changed page and grabs its own shared lock; a stalled
        embedding call would otherwise run unbounded. The watermark is already advanced
        by the time we get here, so a timed-out reindex is non-fatal — the indexer is
        idempotent and the next reconcile picks up whatever was missed.
        """
        embedding_gen = getattr(mgr, "embedding_gen", None)

        try:
            await self._retire_superseded(mgr)
        except Exception as e:
            logger.error(f"[dream] retiring superseded facts failed: {e}")

        await asyncio.wait_for(
            mgr._core_indexer.check_and_update(
                markdown_store=mgr.markdown_store,
                lancedb_store=mgr.store,
                embedding_gen=embedding_gen,
                user_id=CONFIG.user_id,
            ),
            timeout=CONFIG.memory_consolidation_timeout_seconds,
        )
        # Compact the archival table while we're already doing background maintenance.
        # Per-fact inserts fragment it into hundreds of tiny files; left uncompacted,
        # the memory list/stats views slow to seconds. This keeps them sub-100ms.
        store = getattr(mgr, "store", None)
        if store is not None and hasattr(store, "optimize"):
            try:
                await asyncio.wait_for(
                    store.optimize(),
                    timeout=CONFIG.memory_consolidation_timeout_seconds,
                )
            except Exception as e:
                logger.warning(f"[dream] archival compaction failed/timed out: {e}")

    def _schedule_reindex(self, mgr) -> None:
        """Fan the (slow) search reindex out to the background so it never blocks the
        dream cycle or pins the panel in 'finalizing'. The indexer is idempotent and
        catches up whatever's missed, so if one is already in flight we just skip —
        the next cycle's reindex will cover this batch too.
        """
        if self._reindex_task is not None and not self._reindex_task.done():
            return  # one already running; it will pick up the latest vault state

        async def _bg() -> None:
            try:
                await self._reindex(mgr)
            except Exception as e:
                logger.error(f"[dream] background reindex failed/timed out: {e}")

        try:
            self._reindex_task = asyncio.create_task(_bg())
        except Exception as e:
            logger.error(f"[dream] failed to schedule background reindex: {e}")

    # ----- lint phase (editorial audit; runs only once ingest is caught up) -----

    @staticmethod
    def _days_since(date_str: Optional[str]) -> Optional[float]:
        if not date_str:
            return None
        try:
            then = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
            return (datetime.now(timezone.utc) - then).total_seconds() / 86400.0
        except Exception:
            return None

    def _lint_due(self, mgr) -> bool:
        """True if the vault is overdue for a lint pass (and not rate-limited)."""
        if not CONFIG.memory_lint_enabled:
            return False
        # Don't re-attempt within a day even if the last pass logged nothing.
        if (time.time() - self._last_lint_attempt_at) < 24 * 3600:
            return False
        last = mgr.markdown_store.read_last_lint_date()
        days = self._days_since(last)
        # Never linted, or older than the configured cadence.
        return days is None or days >= CONFIG.memory_lint_min_days

    async def _run_lint(self, mgr) -> dict:
        """Run the editorial lint pass. Records the lint date on a clean run (no watermark)."""
        return await self._in_history(self._run_lint_once(mgr))

    async def _run_lint_once(self, mgr) -> dict:
        if self._lock.locked():
            return {"ran": False, "reason": "already running"}
        async with self._lock:
            self._phase = "preparing"
            self._last_lint_attempt_at = time.time()
            self._last_started_at = datetime.now(timezone.utc).isoformat()

            before = await asyncio.to_thread(self._content_pages_state, mgr)
            self._pause_watcher()
            agent_ok = False
            summary = ""
            try:
                await self._reset_dream_chat(
                    DREAM_LINT_CHAT_ID,
                    title="Memory consolidation (dream lint)",
                )
                self._phase = "running_lint"
                summary = await self._run_lint_agent(mgr)
                agent_ok = True
            except Exception as e:
                logger.error(f"[dream] lint run failed: {e}")
            finally:
                self._resume_watcher()

            self._phase = "finalizing"
            changed = await asyncio.to_thread(self._content_pages_state, mgr) != before
            # Lint may legitimately find nothing to fix, so unlike ingest a clean
            # no-change run is still "success" — we record the pass either way so the
            # weekly cadence advances. We only skip the log entry if the agent errored.
            if not agent_ok:
                result = {
                    "ran": True,
                    "phase": "lint",
                    "ok": False,
                    "changed": changed,
                    "summary": summary or "lint run failed/timed out",
                }
                self._record_result(result)
                return result

            try:
                mgr.markdown_store.write_last_lint_date(self._today_utc())
            except Exception as e:
                logger.error(f"[dream] could not record the lint date: {e}")
            logger.info(f"[dream] lint pass complete (changed={changed})")
            result = {
                "ran": True,
                "phase": "lint",
                "ok": True,
                "changed": changed,
                "summary": summary or "Lint pass complete (no changes).",
            }
            # Mark done, then reindex in the background (see _run_dream rationale).
            self._record_result(result)
            if changed:
                self._schedule_reindex(mgr)
            return result

    # ----- watcher pause/resume (via lifecycle gate Event) -----

    @staticmethod
    def _pause_watcher():
        try:
            from suzent.memory import lifecycle

            gate = getattr(lifecycle, "core_watcher_gate", None)
            if gate is not None:
                gate.clear()
        except Exception:
            pass

    @staticmethod
    def _resume_watcher():
        try:
            from suzent.memory import lifecycle

            gate = getattr(lifecycle, "core_watcher_gate", None)
            if gate is not None:
                gate.set()
        except Exception:
            pass

    # ----- forked agent -----

    async def _reset_dream_chat(self, chat_id: str, *, title: str):
        db = get_database()
        chat = db.get_chat(chat_id)
        if not chat:
            db.create_chat(
                title=title,
                config={
                    "platform": "dream",
                    "permission_mode": "auto",
                    "interaction_profile": "headless",
                },
                chat_id=chat_id,
            )
        else:
            # Reset to a clean slate. agent_state=b"" (not None, which means "no change")
            # clears the history; the chat processor treats empty bytes as "no history".
            try:
                db.update_chat(chat_id, agent_state=b"", messages=[])
            except Exception:
                pass

    @staticmethod
    def _due_revisits(mgr, limit: int = 25) -> List[dict]:
        """Vault pages due for a revisit, soonest-expired first.

        Built here rather than by the agent: it is a deterministic scan of frontmatter,
        and asking an LLM to find expired pages by reading the whole vault is both
        slower and less reliable than reading the dates ourselves.

        A page with no `stale_after` at all is also due, and queues after every genuinely
        expired one. Every page written before `07f24c4b` is in that state, and selecting
        strictly on the field would mean they are never queued, so the dream never visits
        them, so the field is never written — the pages that most need a first pass would
        be the only ones permanently exempt from one. Queuing them is what lets the dream
        backfill the field itself, which is better than a script guessing an expiry: a
        wrong `stale_after` actively damps a good claim in ranking, and only the dream can
        see which category the claim belongs to.
        """
        try:
            from suzent.memory import memory_map
            from suzent.memory.indexer import CoreMemoryFileIndexer

            store_md = mgr.markdown_store
            today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            rows: List[dict] = []
            for path in store_md.list_notebook_pages():
                try:
                    text = path.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                lifecycle = CoreMemoryFileIndexer._parse_page_lifecycle(text)
                stale_after = lifecycle.get("stale_after", "")[:10]
                if lifecycle.get("status", "").lower() == "deprecated":
                    continue
                rel = store_md.notebook_rel(path)
                dated = len(stale_after) == 10
                if dated and stale_after >= today:
                    continue
                if not dated and memory_map.page_type(text) != memory_map.PERSONAL_TYPE:
                    # `stale_after` is a personal-claim field. A wiki or project page
                    # having none is correct, not a backlog item — only the pages the
                    # rule actually applies to are missing anything.
                    continue
                rows.append(
                    {"page": rel, "stale_after": stale_after if dated else "unset"}
                )
            # Expired pages first, oldest expiry first; the undated ones follow, since a
            # known-stale claim is more urgent than one we simply have no expiry for.
            rows.sort(key=lambda r: (r["stale_after"] == "unset", r["stale_after"]))
            return rows[:limit]
        except Exception as e:
            logger.warning(f"[dream] could not build the revisit queue: {e}")
            return []

    async def _run_agent(
        self, mgr, start: str, end: str, confirmations: Optional[List[dict]] = None
    ) -> str:
        """Ingest phase: fold daily logs in (start, end] into the vault.

        Also hands the agent the two deterministic queues the runner owns: the
        confirmations recorded by the write path, and the claims past their
        `stale_after`. Returns the agent's one-paragraph summary (shown in the panel).

        *confirmations* is passed in rather than read here so that the caller clears
        exactly the claims that went into the prompt. Reading the sidecar twice would
        let a conversation land between the two reads and put a claim in the cleared
        set that the agent never saw.
        """
        if confirmations is None:
            try:
                confirmations = mgr.markdown_store.summarize_confirmations()
            except Exception as e:
                logger.warning(f"[dream] could not read confirmations: {e}")
                confirmations = []

        store = mgr.markdown_store
        roots = self._dream_roots()
        conflicts = [
            f"{roots.notebook_root}/{store.notebook_rel(c.copy)} -> "
            f"{roots.notebook_root}/{store.notebook_rel(c.original)}"
            for c in await asyncio.to_thread(self._settle_sync_conflicts, mgr)
        ]
        # Reads every page in the vault; see `_tick` for why it runs off the loop.
        revisits = await asyncio.to_thread(self._due_revisits, mgr)
        git_env = self._git_shell_env()
        async with self._source_files(start, end) as files:
            found, conversations = await self._read_conversations(mgr, files)
            return await self._run_forked_agent(
                DREAM_CHAT_ID,
                memory_context.build_dream_system_prompt(
                    roots, git_shell=bool(git_env)
                ),
                memory_context.build_dream_instructions(
                    roots,
                    start=start,
                    end=end,
                    confirmations=memory_context.format_confirmations_block(
                        confirmations
                    ),
                    revisits=memory_context.format_revisits_block(revisits),
                    rejected=memory_context.format_lines_block(store.read_rejected()),
                    questions=memory_context.format_lines_block(
                        store.read_review_queue()
                    ),
                    findings=await self._lint_findings_block(mgr),
                    conflicts=memory_context.format_lines_block(conflicts),
                    reports=memory_context.format_lines_block(found),
                    conversations=memory_context.format_lines_block(conversations),
                ),
                git_env=git_env,
            )

    async def _run_lint_agent(self, mgr) -> str:
        """Lint phase: editorial audit/repair of the existing vault. Returns the summary."""
        roots = self._dream_roots()
        git_env = self._git_shell_env()
        return await self._run_forked_agent(
            DREAM_LINT_CHAT_ID,
            memory_context.build_lint_system_prompt(roots, git_shell=bool(git_env)),
            memory_context.build_lint_instructions(
                roots, findings=await self._lint_findings_block(mgr)
            ),
            git_env=git_env,
        )

    @staticmethod
    async def _lint_findings_block(mgr) -> str:
        """The deterministic contract findings, rendered for a brief."""
        from suzent.memory import memory_map

        try:
            findings = await memory_map.lint_store(
                mgr.markdown_store, max_lines=CONFIG.memory_map_max_lines
            )
        except Exception as e:
            logger.warning(f"[dream] could not lint memory files: {e}")
            return memory_context.format_lines_block([])
        return memory_context.format_lines_block([f.render() for f in findings])

    def _dream_roots(self) -> "memory_context.DreamRoots":
        """The vault and log directories in the vocabulary this run's tools use.

        Host mode resolves the mapped volume, which is the same directory the
        runner itself works on — `lifecycle.resolve_notebook_dir()` points the
        markdown store at that mapping too, so agent and runner describe one
        directory one way.
        """
        from suzent.config import CONFIG
        from suzent.config.model import get_effective_volumes
        from suzent.tools.filesystem.path_resolver import PathResolver

        sandbox_enabled = bool(CONFIG.sandbox_enabled)
        resolver = None
        if not sandbox_enabled:
            try:
                resolver = PathResolver(
                    chat_id=DREAM_CHAT_ID,
                    sandbox_enabled=False,
                    custom_volumes=get_effective_volumes([]),
                )
            except Exception as e:
                # Falls back to the sandbox spelling, which PathResolver maps in
                # either mode — a worse prompt, not a broken one.
                logger.warning(f"[dream] could not resolve host roots: {e}")
        return memory_context.resolve_dream_roots(sandbox_enabled, resolver)

    def _note_touched(self, event) -> None:
        if event.tool_name not in ("write_file", "edit_file"):
            return
        from suzent.memory.vault_history import HistoryError, get_history

        history = get_history()
        path = str((event.arguments or {}).get("file_path") or "")
        if not history or not path:
            return
        try:
            self._touched_paths.add(history.rel_path(path))
        except HistoryError:
            pass

    @staticmethod
    def _vault_dir() -> Optional[str]:
        """The vault on this computer, as the run's working folder (host mode only).

        Writes inside the working folder are workspace edits, which auto mode
        allows without asking the approval model each time; the vault history
        can undo any of them.
        """
        from suzent.memory.vault_history import get_history

        history = get_history()
        if history is None or CONFIG.sandbox_enabled:
            return None
        return str(history.vault)

    @staticmethod
    def _git_shell_env() -> Optional[dict[str, str]]:
        """The shell environment for running git on the vault history, if it can.

        A sandboxed shell runs in a container that cannot see the history, and a
        computer without git cannot run it; both get the vault_history tool.
        """
        from suzent.memory.git_command import git_env
        from suzent.memory.vault_history import get_history

        history = get_history()
        if history is None or CONFIG.sandbox_enabled:
            return None
        git = git_env()
        if git is None:
            return None
        try:
            return {**git, **history.shell_env()}
        except Exception as e:
            logger.warning(f"[dream] could not prepare git for the shell: {e}")
            return None

    @staticmethod
    def _dream_tools(git_shell: bool, base: Optional[list[str]] = None) -> list[str]:
        """The configured tools, plus a way to use the vault history."""
        tools = list(CONFIG.memory_dream_tools if base is None else base)
        extra = (
            ["RunCommandTool", "CheckCommandTool", "StopCommandTool"]
            if git_shell
            else ["VaultHistoryTool"]
        )
        return tools + [name for name in extra if name not in tools]

    async def _run_forked_agent(
        self,
        chat_id: str,
        system_prompt: str,
        message: str,
        git_env: Optional[dict[str, str]] = None,
        timeout: Optional[float] = None,
        tools: Optional[list[str]] = None,
    ) -> str:
        """Run the tool-restricted dream agent; return its FINAL summary text.

        process_turn_text concatenates every assistant text segment across the turn,
        so its return value is `preamble + ...tool steps... + final summary` — the panel
        would then show the opening line ("I'll start by orienting myself…"), not the
        wrap-up. We instead watch the event stream and keep only the LAST contiguous
        text block (the text emitted after the agent's final tool call), which is the
        actual summary the prompt asks for.
        """
        from suzent.core.chat_processor import ChatProcessor
        from suzent.agent_manager import build_agent_config
        from suzent.core.stream_parser import TextChunk, ToolCall

        base = {
            "platform": "dream",
            "memory_enabled": False,
            "permission_mode": "auto",
            "interaction_profile": "headless",
            "suppress_environment_context": True,
            "tools": self._dream_tools(bool(git_env), tools),
            "static_instructions": system_prompt,
        }
        if vault := self._vault_dir():
            base["cwd"] = vault
        if git_env:
            base["extra_shell_env"] = git_env
            base["permission_rules"] = _GIT_ALLOW_RULES
        from suzent.core.role_router import get_role_router

        dream_model = get_role_router().get_model_id("dream")
        if dream_model:
            base["model"] = dream_model
        cfg = build_agent_config(base, require_social_tool=False)

        last_block: list[str] = []
        _saw_text = False

        async def _on_event(event) -> None:
            nonlocal _saw_text
            if isinstance(event, TextChunk):
                # New text block begins right after a tool call — drop the prior block
                # so we end up holding only the final, post-tool summary.
                if not _saw_text:
                    last_block.clear()
                last_block.append(event.content)
                _saw_text = True
            elif isinstance(event, ToolCall):
                _saw_text = False  # next text starts a fresh (later) block
                self._note_touched(event)

        full = await asyncio.wait_for(
            ChatProcessor().process_turn_text(
                chat_id=chat_id,
                user_id=CONFIG.user_id,
                message_content=message,
                config_override=cfg,
                on_event=_on_event,
            ),
            timeout=timeout or CONFIG.memory_consolidation_timeout_seconds,
        )
        # Prefer the last block; fall back to the full text if no boundaries were seen.
        text = self._clean_summary("".join(last_block).strip() or (full or "").strip())
        # Cap so the panel's LAST RESULT box stays readable (it's a status line, not a log).
        if len(text) > 600:
            text = text[:597].rstrip() + "…"
        return text
