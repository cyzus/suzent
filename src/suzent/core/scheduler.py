"""
Scheduler Brain: the one timing loop behind every scheduled task.

A task is a row in ``cron_jobs``. ``schedule_kind`` decides when it fires
(cron expression, fixed interval, or a single ``run_at``), and ``context_mode``
decides where the turn runs: an isolated ``cron-{id}`` chat, or bound to an
existing conversation so the task can see it.

Heartbeats are ordinary rows here too -- interval-scheduled, bound, with
``suppress_ok`` so a turn that finds nothing to report is rolled back. The
HeartbeatRunner still owns heartbeat *execution*; this module owns the clock.
"""

import asyncio
import random
import re
import dateutil.parser
from collections import deque
from datetime import datetime, timedelta
from typing import Optional, Set

from croniter import croniter

from suzent.config import CONFIG
from suzent.core.base_brain import BaseBrain, get_active
from suzent.core.heartbeat import HEARTBEAT_OK, ChatBusyError
from suzent.core.webhooks import WEBHOOK_KIND, build_webhook_section
from suzent.database import get_database
from suzent.database.cron import normalize_delivery_mode
from suzent.logger import get_logger
from suzent.core.stream_registry import (
    stream_controls,
    producing_run,
    register_background_stream,
    unregister_background_stream,
)

logger = get_logger(__name__)


def build_cron_reminder(
    job_name: str,
    prompt: str,
    *,
    triggered_at: Optional[datetime] = None,
    last_run_at: Optional[datetime] = None,
    intro: str = "You were automatically woken by the cron scheduler.",
    trailer: str = "",
) -> str:
    """Build the time-aware reminder delivered to a scheduled agent turn.

    ``trailer`` follows the task's own prompt; a webhook run puts the request
    that triggered it there.
    """
    local_now = triggered_at or datetime.now().astimezone()
    if local_now.tzinfo is None:
        local_now = local_now.astimezone()

    timezone_name = local_now.tzname() or "local time"
    utc_offset = local_now.strftime("%z")
    formatted_offset = (
        f"UTC{utc_offset[:3]}:{utc_offset[3:]}" if utc_offset else "UTC offset unknown"
    )
    current_time = local_now.isoformat(timespec="seconds")
    if last_run_at is None:
        last_run = "none (first run)"
    else:
        local_last_run = (
            last_run_at if last_run_at.tzinfo is not None else last_run_at.astimezone()
        )
        last_run = local_last_run.isoformat(timespec="seconds")

    return (
        f"**Scheduled Task: {job_name}**\n\n"
        f"{intro}\n"
        f"Current local time: {current_time} ({timezone_name}, {formatted_offset})\n\n"
        f"Last run: {last_run}\n\n"
        f"{prompt}{trailer}"
    )


def build_bound_task_reminder(
    job_name: str,
    prompt: str,
    *,
    quiet: bool = False,
    triggered_at: Optional[datetime] = None,
    last_run_at: Optional[datetime] = None,
    webhook: bool = False,
    trailer: str = "",
) -> str:
    """Reminder for a task firing inside an existing conversation.

    The isolated-chat wording ("you were woken by the scheduler") would be
    confusing mid-conversation, so a bound task says plainly that it is a
    scheduled interruption and that the surrounding chat is its context.

    A ``quiet`` task is rolled back only when the answer is recognisably a
    no-op, which means the exact token -- telling it merely to "stay silent"
    invites a polite "nothing to report" that then sits in the transcript
    forever. So ask for the token by name.
    """
    trigger = (
        "A webhook attached to this conversation was just called."
        if webhook
        else "A scheduled task attached to this conversation just fired."
    )
    intro = (
        f"{trigger} The conversation above is your context; continue it "
        "rather than starting over."
    )
    if quiet:
        intro += (
            f" If there is nothing worth reporting, reply with exactly "
            f"{HEARTBEAT_OK} and nothing else, and this turn will be removed "
            "from the conversation. Answer normally only if something needs "
            "attention."
        )
    return build_cron_reminder(
        job_name,
        prompt,
        triggered_at=triggered_at,
        last_run_at=last_run_at,
        intro=intro,
        trailer=trailer,
    )


def _resolve_timezone(name: Optional[str]):
    """Return a tzinfo for an IANA name, or None to use machine local time."""
    if not name:
        return None
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo(name)
    except Exception as exc:
        logger.warning(f"Unknown timezone {name!r}, falling back to local time: {exc}")
        return None


def compute_next_run(job, *, after: Optional[datetime] = None) -> Optional[datetime]:
    """Next fire time for a task as naive local time.

    Returns None when the task has nothing left to schedule -- a one-shot that
    already ran, or a row whose schedule fields are incomplete.

    Cron expressions are evaluated in the task's own timezone and then
    converted back to local naive time, so every stored timestamp and every
    comparison in the tick loop stays in a single frame of reference.
    """
    base = after or datetime.now()
    kind = job.schedule_kind or "cron"

    if kind == WEBHOOK_KIND:
        return None

    if kind == "once":
        # A one-shot fires exactly once; last_run_at marks it spent.
        if job.last_run_at:
            return None
        return job.run_at

    if kind == "interval":
        minutes = job.interval_minutes or 0
        if minutes < 1:
            return None
        nxt = base + timedelta(minutes=minutes)
    else:
        if not job.cron_expr:
            return None
        tz = _resolve_timezone(job.timezone)
        local_base = base.astimezone(tz) if tz else base
        nxt = croniter(job.cron_expr, local_base).get_next(datetime)
        if nxt.tzinfo is not None:
            nxt = nxt.astimezone().replace(tzinfo=None)

    if job.jitter_seconds:
        nxt = nxt + timedelta(seconds=random.uniform(0, job.jitter_seconds))
    return nxt


def schedule_period_seconds(job) -> Optional[float]:
    """Nominal gap between two fires, or None when there isn't a repeating one."""
    kind = job.schedule_kind or "cron"
    if kind == "interval":
        return ((job.interval_minutes or 0) * 60) or None
    if kind == "cron" and job.cron_expr:
        try:
            iterator = croniter(job.cron_expr, datetime.now())
            first = iterator.get_next(datetime)
            second = iterator.get_next(datetime)
            return (second - first).total_seconds()
        except Exception:
            return None
    return None


def is_missed_run(job, now: datetime) -> bool:
    """Whether a due run is stale enough to skip under the catch-up policy.

    After the machine sleeps, every overdue task would otherwise fire at once.
    A run overdue by more than one full period is treated as missed; with
    ``catch_up="run_once"`` it still runs, once, instead of being dropped.
    One-shots are never skipped -- a reminder that fires late is still useful.
    """
    if (job.catch_up or "skip") != "skip":
        return False
    if (job.schedule_kind or "cron") == "once":
        return False
    if not job.next_run_at:
        return False
    period = schedule_period_seconds(job)
    if not period:
        return False
    return (now - job.next_run_at).total_seconds() > period


MAX_RUN_RETRIES = 5

# Model errors reach the scheduler flattened to text by the streaming layer, so
# the status code is recovered from pydantic-ai's ModelHTTPError message format.
_HTTP_STATUS_RE = re.compile(r"status_code: (\d{3}),")
# Client errors that can still succeed on a later attempt.
_TRANSIENT_CLIENT_STATUSES = {408, 409, 425, 429}


def _is_retryable_error(error: str) -> bool:
    """Whether retrying could plausibly change the outcome of a failed run."""
    match = _HTTP_STATUS_RE.search(error or "")
    if not match:
        return True
    status = int(match.group(1))
    return not (400 <= status < 500) or status in _TRANSIENT_CLIENT_STATUSES


HEARTBEAT_SOURCE = "heartbeat"

# How long to wait before re-offering a heartbeat whose hand-off went nowhere.
# Must exceed the runner's own 20s pickup window, so a heartbeat that *was*
# claimed is never offered a second time.
HEARTBEAT_PICKUP_RETRY = timedelta(seconds=60)
# How soon a task whose chat turned out to be busy is tried again.
BUSY_CHAT_RETRY = timedelta(seconds=60)


def _parse_heartbeat_last_run(cfg: dict) -> Optional[datetime]:
    """chat.config stores a UTC ISO string; the scheduler works in local naive."""
    raw = cfg.get("heartbeat_last_run_at")
    if not raw:
        return None
    try:
        parsed = dateutil.parser.isoparse(raw)
    except Exception:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone().replace(tzinfo=None)
    return parsed


def _heartbeat_next_run(cfg: dict, interval_minutes: int) -> datetime:
    """When a chat's heartbeat is next owed. A chat that never ran one is due now."""
    last = _parse_heartbeat_last_run(cfg)
    base = last or (datetime.now() - timedelta(minutes=interval_minutes))
    return base + timedelta(minutes=interval_minutes)


def sync_heartbeat_tasks(db) -> None:
    """Project heartbeat-enabled chats onto scheduled-task rows.

    Heartbeat stays configured where the UI already writes it -- ``chat.config``
    plus the project's ``heartbeat.md`` -- while the scheduler owns its clock.
    This reconciles the two in both directions: a config change re-arms the row,
    and a heartbeat the frontend ran itself pushes the row's next fire time out
    so the scheduler doesn't immediately run a second one behind it.
    """
    enabled_chats = {chat.id: chat for chat in db.get_active_heartbeats()}

    for chat_id, chat in enabled_chats.items():
        cfg = chat.config or {}
        try:
            interval = max(1, int(cfg.get("heartbeat_interval_minutes", 30)))
        except (TypeError, ValueError):
            interval = 30

        row = db.find_cron_job_by_source(HEARTBEAT_SOURCE, chat_id)
        if row is None:
            job_id = db.create_cron_job(
                name=f"Heartbeat: {chat.title or chat_id[:8]}",
                prompt="",
                delivery_mode="none",
                schedule_kind="interval",
                interval_minutes=interval,
                chat_id=chat_id,
                context_mode="bound",
                suppress_ok=True,
                source=HEARTBEAT_SOURCE,
            )
            db.update_cron_job_run_state(
                job_id, next_run_at=_heartbeat_next_run(cfg, interval)
            )
            continue

        patch = {}
        if not row.active:
            patch["active"] = True
        if row.interval_minutes != interval:
            patch["interval_minutes"] = interval
        if patch:
            db.update_cron_job(row.id, **patch)

        external = _parse_heartbeat_last_run(cfg)
        if external is not None and (
            row.last_run_at is None or external > row.last_run_at
        ):
            db.update_cron_job_run_state(
                row.id,
                last_run_at=external,
                next_run_at=external + timedelta(minutes=interval),
            )
        elif "interval_minutes" in patch or not row.next_run_at:
            db.update_cron_job_run_state(
                row.id, next_run_at=_heartbeat_next_run(cfg, interval)
            )

    # Rows whose chat turned heartbeat off (or vanished) go dormant.
    for row in db.list_cron_jobs(active_only=True):
        if row.source == HEARTBEAT_SOURCE and row.chat_id not in enabled_chats:
            db.update_cron_job(row.id, active=False)


def get_active_scheduler() -> Optional["SchedulerBrain"]:
    """Return the active SchedulerBrain instance, or None if not running."""
    return get_active(SchedulerBrain)


def ensure_cron_presets(db, activate_existing: bool = False) -> dict:
    """Idempotently create or update cron jobs declared in CONFIG.cron_presets.

    Each preset spec supports:
      name          (str, required)  — unique job name
      cron_expr     (str, required)  — standard cron expression
      prompt        (str, required)  — message sent to the agent
      delivery_mode (str)            — "announce" | "none" (default: "none")
      model_override (str|None)      — optional model override
      enabled       (bool)           — hard-disable this preset (default: True)
      requires      (str)            — CONFIG field name that must be truthy
    """
    presets = getattr(CONFIG, "cron_presets", [])
    if not presets:
        return {
            "success": True,
            "created": [],
            "updated": [],
            "unchanged": [],
            "skipped": [],
        }

    jobs_by_name = {job.name: job for job in db.list_cron_jobs()}
    now = datetime.now()
    created, updated, unchanged, skipped = [], [], [], []

    for spec in presets:
        name = spec.get("name")
        if not name:
            continue

        # Per-preset enabled flag
        if not spec.get("enabled", True):
            skipped.append(name)
            continue

        # Feature-flag guard: skip if a required config field is falsy
        requires = spec.get("requires")
        if requires and not getattr(CONFIG, requires, False):
            skipped.append(name)
            continue

        cron_expr = spec.get("cron_expr")
        prompt = spec.get("prompt", "")
        delivery_mode = normalize_delivery_mode(spec.get("delivery_mode"))
        model_override = spec.get("model_override") or None

        if not cron_expr:
            logger.warning(f"Cron preset '{name}' has no cron_expr, skipping")
            skipped.append(name)
            continue

        desired = {
            "cron_expr": cron_expr,
            "prompt": prompt,
            "delivery_mode": delivery_mode,
            "model_override": model_override,
        }

        existing = jobs_by_name.get(name)
        if not existing:
            job_id = db.create_cron_job(
                name=name,
                cron_expr=cron_expr,
                prompt=prompt,
                active=True,
                delivery_mode=delivery_mode,
                model_override=model_override,
            )
            next_run = croniter(cron_expr, now).get_next(datetime)
            db.update_cron_job_run_state(job_id, next_run_at=next_run)
            created.append(name)
            continue

        patch = {k: v for k, v in desired.items() if getattr(existing, k) != v}
        if activate_existing and not existing.active:
            patch["active"] = True

        if patch:
            db.update_cron_job(existing.id, **patch)
            active_after = patch.get("active", existing.active)
            cron_expr_after = patch.get("cron_expr", existing.cron_expr)
            if active_after and ("cron_expr" in patch or not existing.next_run_at):
                next_run = croniter(cron_expr_after, now).get_next(datetime)
                db.update_cron_job_run_state(existing.id, next_run_at=next_run)
            updated.append(name)
        else:
            unchanged.append(name)

    return {
        "success": True,
        "created": created,
        "updated": updated,
        "unchanged": unchanged,
        "skipped": skipped,
    }


class SchedulerBrain(BaseBrain):
    """
    Periodically checks cron jobs and executes them via ChatProcessor.
    Routes announce notifications to an in-memory deque for frontend polling.
    """

    _brain_name = "SchedulerBrain"

    def __init__(self, tick_interval: float = 30.0):
        super().__init__()
        self.tick_interval = tick_interval
        self._pending_notifications: deque = deque(maxlen=20)
        # Job ids with a run in progress. A tick must not fire a task that is
        # already running -- for a bound task the chat's stream guard would
        # catch it, but a one-shot disarms itself and has no other interlock.
        self._in_flight: Set[int] = set()

    async def start(self):
        """Start the scheduler loop."""
        await super().start()

        try:
            db = get_database()
            preset_result = ensure_cron_presets(db)
            if preset_result.get("success"):
                logger.info(
                    "Cron presets ensured: "
                    f"created={len(preset_result['created'])}, "
                    f"updated={len(preset_result['updated'])}, "
                    f"unchanged={len(preset_result['unchanged'])}, "
                    f"skipped={len(preset_result['skipped'])}"
                )
        except Exception as e:
            logger.error(f"Failed to ensure cron presets: {e}")

        self._initialize_schedules()

    def _spawn_job(self, job_id: int, *, require_due: bool = False) -> bool:
        """Reserve ``job_id`` in ``_in_flight`` and schedule its execution task."""
        if job_id in self._in_flight:
            return False
        self._in_flight.add(job_id)
        try:
            asyncio.create_task(
                self._execute_job(job_id, _reserved=True, require_due=require_due)
            )
        except BaseException:
            self._in_flight.discard(job_id)
            raise
        return True

    async def trigger_job_now(self, job_id: int):
        """Manually trigger a job for immediate execution."""
        if not self._spawn_job(job_id):
            logger.info(f"Scheduled task {job_id} is already running, not re-firing")
            return

    def fire_webhook(self, job, payload: str) -> bool:
        """Start a webhook task's run, or return False if it can't start now.

        A webhook run is never deferred or retried: the request that carried
        its payload is gone by then, so a run that can't start now is refused
        and the caller is told to try again.
        """
        bound = (job.context_mode or "isolated") == "bound" and bool(job.chat_id)
        chat_id = job.chat_id if bound else f"cron-{job.id}"
        if job.id in self._in_flight or chat_id in stream_controls:
            return False
        self._in_flight.add(job.id)
        asyncio.create_task(self._run_webhook(job.id, chat_id, bound, payload))
        return True

    async def _run_webhook(
        self, job_id: int, chat_id: str, bound: bool, payload: str
    ) -> None:
        try:
            db = get_database()
            job = db.get_cron_job(job_id)
            if job and job.active:
                await self._run_scheduled_task(
                    db, job, chat_id, bound=bound, payload=payload
                )
        finally:
            self._in_flight.discard(job_id)

    def drain_notifications(self) -> list:
        """Drain durable notifications, with the in-memory queue as fallback."""
        notifications = []
        try:
            persisted = get_database().drain_background_notifications()
            notifications.extend(
                {
                    "id": item.id,
                    "job_id": item.job_id,
                    "chat_id": item.chat_id,
                    "mailbox_item_id": item.mailbox_item_id,
                    "job_name": item.title,
                    "result": item.result,
                    "source": item.source,
                    "timestamp": item.created_at.isoformat(),
                }
                for item in persisted
            )
        except Exception as exc:
            logger.warning(f"Failed to drain durable notifications: {exc}")
        notifications.extend(self._pending_notifications)
        self._pending_notifications.clear()
        return notifications

    def add_notification(
        self,
        source: str,
        result: str,
        title: Optional[str] = None,
        job_id: Optional[int] = None,
        chat_id: Optional[str] = None,
        mailbox_item_id: Optional[int] = None,
    ) -> None:
        """Persist a notification, keeping it in memory if the database fails."""
        from suzent.core.citation_codec import strip_citation_markers

        title = strip_citation_markers(title or source)
        result = strip_citation_markers(result)
        from suzent.core.notify_gate import notify

        try:
            notify(
                source=source,
                title=title,
                result=result,
                job_id=job_id,
                chat_id=chat_id,
                mailbox_item_id=mailbox_item_id,
                db=get_database(),
            )
        except Exception as exc:
            logger.warning(f"Failed to persist background notification: {exc}")
            self._pending_notifications.append(
                {
                    "job_id": job_id,
                    "chat_id": chat_id,
                    **(
                        {"mailbox_item_id": mailbox_item_id}
                        if mailbox_item_id is not None
                        else {}
                    ),
                    "job_name": title,
                    "result": result[:500],
                    "source": source,
                    "timestamp": datetime.now().isoformat(),
                }
            )

    # -- Internal ------------------------------------------------------------

    def _initialize_schedules(self):
        """Compute initial next_run_at for active tasks missing one."""
        try:
            db = get_database()
            for job in db.list_cron_jobs(active_only=True):
                if not job.next_run_at:
                    self._arm(db, job)
        except Exception as e:
            logger.error(f"Failed to initialize scheduled task timings: {e}")

    def _arm(self, db, job, *, after: Optional[datetime] = None) -> None:
        """Set a task's next fire time, deactivating it when it has none left."""
        if (job.schedule_kind or "cron") == WEBHOOK_KIND:
            # Never due by the clock, but not finished either.
            if job.next_run_at:
                db.update_cron_job_run_state(job.id, clear_next_run=True)
            return
        try:
            nxt = compute_next_run(job, after=after)
        except Exception as e:
            logger.error(f"Invalid schedule for task {job.id}: {e}")
            db.update_cron_job_run_state(job.id, last_error=str(e), clear_next_run=True)
            db.update_cron_job(job.id, active=False)
            return

        if nxt is None:
            db.update_cron_job_run_state(job.id, clear_next_run=True)
            db.update_cron_job(job.id, active=False)
            logger.info(f"Scheduled task {job.id} has no further runs, deactivated")
            return

        db.update_cron_job_run_state(job.id, next_run_at=nxt)

    async def _run_loop(self):
        """Main tick loop -- checks due jobs every tick_interval seconds."""
        while self._running:
            try:
                await self._tick()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in scheduler tick: {e}")

            try:
                await asyncio.sleep(self.tick_interval)
            except asyncio.CancelledError:
                break

    async def _tick(self):
        """Single tick: reconcile heartbeat rows, then fire whatever is due."""
        db = get_database()
        now = datetime.now()

        try:
            await asyncio.to_thread(sync_heartbeat_tasks, db)
        except Exception as e:
            logger.error(f"Failed to sync heartbeat tasks: {e}")

        active_jobs = await asyncio.to_thread(db.list_cron_jobs, active_only=True)
        for job in active_jobs:
            if job.id in self._in_flight:
                continue

            if (job.schedule_kind or "cron") == WEBHOOK_KIND:
                continue

            if not job.next_run_at:
                await asyncio.to_thread(self._arm, db, job, after=now)
                continue

            if job.next_run_at > now:
                continue

            if is_missed_run(job, now):
                logger.info(
                    f"Skipping missed run of scheduled task {job.id} "
                    f"(due {job.next_run_at.isoformat()}, catch_up=skip)"
                )
                await asyncio.to_thread(self._arm, db, job, after=now)
                continue

            self._spawn_job(job.id, require_due=True)

    async def _execute_job(
        self, job_id: int, *, _reserved: bool = False, require_due: bool = False
    ):
        """Execute a single scheduled task."""
        if not _reserved:
            if job_id in self._in_flight:
                return
            self._in_flight.add(job_id)
        try:
            db = get_database()
            job = await asyncio.to_thread(db.get_cron_job, job_id)
            if not job or not job.active:
                return
            if require_due and (
                job.next_run_at is None or job.next_run_at > datetime.now()
            ):
                return

            bound = (job.context_mode or "isolated") == "bound" and bool(job.chat_id)
            chat_id = job.chat_id if bound else f"cron-{job_id}"

            if chat_id in stream_controls:
                if (job.schedule_kind or "cron") == WEBHOOK_KIND:
                    logger.info(
                        f"Chat {chat_id} is busy, not running webhook task {job_id}"
                    )
                    return
                if bound:
                    # The chat this task rides on is mid-turn. Competing with the
                    # user is the normal case for a bound task, not a failure, so
                    # slide to the next tick rather than spending a retry -- five
                    # retries would otherwise deactivate the task during a
                    # conversation.
                    await asyncio.to_thread(self._defer_bound_job, db, job)
                    return

                error = "Previous cron run is still active"
                logger.warning(f"Deferring cron job {job_id} -- {error.lower()}")
                now = datetime.now()

                def _record_busy_deferral() -> None:
                    run_id = db.create_cron_run(job_id, now)
                    db.finish_cron_run(run_id, "error", error=error)
                    self._handle_retry(db, job_id, job.retry_count or 0, now, error)

                await asyncio.to_thread(_record_busy_deferral)
                return

            if job.source == HEARTBEAT_SOURCE:
                self._dispatch_heartbeat(db, job)
                return

            try:
                from suzent.core.mailbox import InboundEnvelope, record_inbound

                record_inbound(
                    InboundEnvelope(
                        source_kind="schedule",
                        source_name=job.schedule_kind or "cron",
                        event_type=job.cron_expr
                        or (
                            f"every {job.interval_minutes}m"
                            if job.interval_minutes
                            else (job.schedule_kind or "schedule")
                        ),
                        signature=f"schedule:job-{job.id}",
                        summary=job.name,
                        payload=job.prompt or "",
                    ),
                    target_chat_id=chat_id,
                    reason=f"Scheduled task #{job.id} triggered.",
                )
            except Exception as exc:
                logger.warning(
                    f"Could not record scheduled task {job.id} in the Mailbox: {exc}"
                )
            await self._run_scheduled_task(db, job, chat_id, bound=bound)
        finally:
            self._in_flight.discard(job_id)

    def _defer_bound_job(self, db, job) -> None:
        """Slide a bound task past a busy chat without spending a retry."""
        retry_at = datetime.now() + timedelta(seconds=max(self.tick_interval, 30.0))
        db.update_cron_job_run_state(job.id, next_run_at=retry_at)
        logger.debug(f"Chat {job.chat_id} is busy, deferring scheduled task {job.id}")

    def _dispatch_heartbeat(self, db, job) -> None:
        """Hand a due heartbeat to the runner and re-arm the row.

        Heartbeats keep their own delivery path: the runner marks the chat
        pending so an attached frontend can claim and stream the turn, and only
        runs it server-side if nobody does. They produce no run history and no
        notification, so they never reach the generic task path below.
        """
        from suzent.core.heartbeat import get_active_heartbeat

        now = datetime.now()
        runner = get_active_heartbeat()
        if runner is None or not runner.enabled:
            # Subsystem is off; keep the row moving so it doesn't pile up.
            self._arm(db, job, after=now)
            return

        # Don't record this as a run yet. Handing a heartbeat to the runner is
        # not the same as it happening: the chat can become busy inside the
        # pickup window, and both the frontend and the fallback then bow out.
        # Claiming the run here would swallow it for a whole interval.
        #
        # Arm a short retry instead. The runner stamps chat.config when it
        # really starts, and the next sync turns that into the true last_run_at
        # and next_run_at -- so a heartbeat that lands advances normally, and
        # one that is dropped comes back around.
        retry_after = max(
            HEARTBEAT_PICKUP_RETRY, timedelta(seconds=2 * self.tick_interval)
        )
        db.update_cron_job_run_state(
            job.id, next_run_at=now + retry_after, retry_count=0
        )
        runner.mark_heartbeat_pending(job.chat_id)

    async def _run_scheduled_task(
        self,
        db,
        job,
        chat_id: str,
        *,
        bound: bool,
        payload: Optional[str] = None,
    ):
        """Advance the schedule, run the turn, and record the outcome."""
        job_id = job.id
        one_shot = (job.schedule_kind or "cron") == "once"
        webhook = (job.schedule_kind or "cron") == WEBHOOK_KIND
        trailer = build_webhook_section(payload) if webhook else ""
        # Preserve the previous value before advancing the schedule for this run.
        last_run_at = job.last_run_at
        now = datetime.now()

        # Advance before execution so a slow turn cannot drift the next fire
        # time. A one-shot disarms instead -- it must not fire twice.
        if one_shot:
            # Disarm, but don't record it as run: if the process exits mid-turn,
            # a row with last_run_at set and no next_run_at looks spent, and the
            # reminder would be deactivated on startup without ever firing.
            # Within the process, _in_flight is what stops a second tick.
            db.update_cron_job_run_state(job_id, retry_count=0, clear_next_run=True)
        else:
            try:
                nxt = compute_next_run(job, after=now)
            except Exception as e:
                logger.error(f"Invalid schedule for task {job_id}: {e}")
                db.update_cron_job_run_state(
                    job_id, last_error=str(e), clear_next_run=True
                )
                db.update_cron_job(job_id, active=False)
                return
            db.update_cron_job_run_state(
                job_id,
                last_run_at=now,
                next_run_at=nxt,
                retry_count=0,
                clear_next_run=nxt is None,
            )

        if not bound:
            self._ensure_cron_chat(chat_id, job)
        run_id = db.create_cron_run(job_id, now)

        try:
            if bound:
                response_text = await self._run_bound_turn(
                    chat_id, job, last_run_at=last_run_at, trailer=trailer
                )
            else:
                response_text = await self._run_chat_turn(
                    chat_id,
                    job,
                    db,
                    job_id,
                    run_id,
                    last_run_at=last_run_at,
                    trailer=trailer,
                )

            db.update_cron_job_run_state(
                job_id, last_result=response_text, clear_error=True
            )
            db.finish_cron_run(run_id, "success", result=response_text)
            # A suppressed bound turn left no trace in the chat, so it must not
            # light up the unread badge either.
            if response_text or not bound:
                db.set_last_result_at(chat_id)

            if one_shot:
                db.update_cron_job_run_state(job_id, last_run_at=now)
                db.update_cron_job(job_id, active=False)
                logger.info(f"One-shot task {job_id} completed, deactivated")

            # A quiet bound task's turn is never written to the transcript --
            # rollback owns its message state, and persisting the internal
            # reminder would risk leaving it visible on a failure path. So on
            # the rare occasion such a task does have something to say, the
            # notification is the only way it reaches anyone: announce it even
            # when the task was configured silent. Heartbeats have their own
            # delivery path and never reach here.
            speaks_only_by_exception = bound and bool(job.suppress_ok)
            should_announce = (
                job.delivery_mode == "announce" or speaks_only_by_exception
            )
            if should_announce and response_text:
                self.add_notification(
                    "cron",
                    response_text,
                    title=job.name,
                    job_id=job.id,
                    chat_id=chat_id,
                )

        except ChatBusyError:
            # The chat started a run between dispatch and this turn. Like the
            # busy check at dispatch, that is not a failure: try again shortly
            # without spending a retry, and never retire a one-shot over it.
            if webhook:
                db.finish_cron_run(run_id, "skipped", error="Chat was busy")
                logger.debug(f"Chat {chat_id} became busy; dropped webhook {job_id}")
                return
            db.finish_cron_run(run_id, "skipped", error="Chat was busy; retrying")
            db.update_cron_job_run_state(
                job_id, next_run_at=datetime.now() + BUSY_CHAT_RETRY
            )
            logger.debug(
                f"Chat {chat_id} became busy; retrying scheduled task {job_id}"
            )
        except Exception as e:
            logger.error(f"Scheduled task {job_id} execution failed: {e}")
            db.finish_cron_run(run_id, "error", error=str(e))
            self._handle_retry(db, job_id, job.retry_count or 0, now, str(e))

    async def _run_bound_turn(
        self,
        chat_id: str,
        job,
        *,
        last_run_at: Optional[datetime] = None,
        trailer: str = "",
    ) -> str:
        """Run a task turn inside the chat it is bound to.

        Bound turns reuse the HeartbeatRunner's executor: it already knows how
        to take a background turn in a live conversation, recognise an answer
        that reports nothing, and roll those messages back out of the
        transcript so a quiet check leaves the chat untouched.
        """
        from suzent.core.heartbeat import get_active_heartbeat

        runner = get_active_heartbeat()
        if runner is None:
            raise RuntimeError(
                "HeartbeatRunner is not running; cannot run a chat-bound task"
            )

        quiet = bool(job.suppress_ok)
        reminder = build_bound_task_reminder(
            job.name,
            job.prompt,
            quiet=quiet,
            last_run_at=last_run_at,
            webhook=(job.schedule_kind or "cron") == WEBHOOK_KIND,
            trailer=trailer,
        )
        return await runner.run_bound_turn(
            chat_id,
            reminder,
            suppress_ok=quiet,
            model_override=job.model_override,
            # A quiet task may be rolled back, so its messages must not be
            # persisted; a task that speaks for itself has to reach the
            # transcript or its answer is invisible in the chat it was bound to.
            persist_to_chat=not quiet,
            # A quiet task is not rebuilt into the transcript, so an answer it
            # does produce has to be written in explicitly. A speaking task
            # already goes through the ordinary persistence path.
            answer_label=job.name if quiet else None,
        )

    async def _run_chat_turn(
        self,
        chat_id: str,
        job,
        db,
        job_id: int,
        run_id: int,
        *,
        last_run_at: Optional[datetime] = None,
        trailer: str = "",
    ) -> str:
        """Run a ChatProcessor turn for a cron job and return the response."""
        from suzent.core.chat_processor import ChatProcessor

        if (job.schedule_kind or "cron") == WEBHOOK_KIND:
            intro = "You were triggered by an incoming webhook."
        else:
            intro = "You were automatically woken by the cron scheduler."
        cron_msg = build_cron_reminder(
            job.name,
            job.prompt,
            last_run_at=last_run_at,
            intro=intro,
            trailer=trailer,
        )

        processor = ChatProcessor()
        config_override = self._build_config_override(
            db, model_override=job.model_override
        )

        stream_queue = register_background_stream(chat_id)
        try:
            # The frontend can attach to this queue and stop the job by name,
            # so the turn's control has to know which run it is cancelling.
            with producing_run(stream_queue.replay):
                return await processor.process_turn_text(
                    chat_id=chat_id,
                    user_id=CONFIG.user_id,
                    message_content="",
                    config_override=config_override,
                    _stream_queue=stream_queue,
                    system_reminders=[cron_msg],
                )
        except RuntimeError as e:
            logger.error(f"Cron job {job_id} error: {e}")
            db.update_cron_job_run_state(job_id, last_error=str(e))
            raise
        finally:
            unregister_background_stream(chat_id, stream_queue)

    def _build_config_override(
        self, db, *, model_override: Optional[str] = None
    ) -> dict:
        """Build config override dict, resolving model from override or user prefs."""
        from suzent.agent_manager import build_agent_config

        base_config: dict = {
            "memory_enabled": True,
            "permission_mode": "auto",
            "interaction_profile": "headless",
        }
        if model_override:
            base_config["model"] = model_override

        return build_agent_config(base_config, require_social_tool=True)

    def _handle_retry(
        self, db, job_id: int, current_retry: int, now: datetime, error: str
    ):
        """Back off and retry a failed run, or give up on it.

        Giving up means different things by schedule. A one-shot has no later
        fire to fall back on, so it is deactivated. A recurring task only gives
        up on *this* occurrence and is re-armed for its next regular fire:
        deactivating it turned one bad morning into days of silence, since
        nothing ever re-enables a task the user did not pause.

        A rejected request is not retried at all -- a 400 comes back identical
        every time, and each retry only adds another unanswered trigger to the
        task's chat.
        """
        job = db.get_cron_job(job_id)
        if job is None:
            return
        if (job.schedule_kind or "cron") == WEBHOOK_KIND:
            # The payload went with the request; a retry would run without it.
            db.update_cron_job_run_state(job_id, last_error=error, retry_count=0)
            return
        one_shot = (job.schedule_kind or "cron") == "once"
        retryable = _is_retryable_error(error)

        if retryable and current_retry < MAX_RUN_RETRIES:
            retry_at = now + timedelta(minutes=2**current_retry)
            regular_next = None if one_shot else self._safe_next_run(job, now)
            # A retry that would land after the next regular fire is redundant:
            # that fire is the retry.
            if regular_next is None or retry_at < regular_next:
                db.update_cron_job_run_state(
                    job_id,
                    last_error=error,
                    next_run_at=retry_at,
                    retry_count=current_retry + 1,
                )
                return

        reason = error if retryable else f"Not retried: {error}"
        if one_shot:
            db.update_cron_job_run_state(
                job_id, last_error=f"Max retries exceeded: {reason}"
            )
            db.update_cron_job(job_id, active=False)
            logger.warning(
                f"One-shot task {job_id} deactivated after {current_retry} retries"
            )
            return

        db.update_cron_job_run_state(job_id, last_error=reason, retry_count=0)
        self._arm(db, job, after=now)
        logger.warning(
            f"Scheduled task {job_id} gave up on this run after "
            f"{current_retry} retries; waiting for its next scheduled fire"
        )

    @staticmethod
    def _safe_next_run(job, now: datetime) -> Optional[datetime]:
        try:
            return compute_next_run(job, after=now)
        except Exception:
            return None

    def _ensure_cron_chat(self, chat_id: str, job):
        """Ensure a chat record exists for this cron job."""
        db = get_database()
        if not db.get_chat(chat_id):
            db.create_chat(
                title=job.name,
                config={
                    "platform": "cron",
                    "cron_job_id": job.id,
                    "auto_title": False,
                    "title_source": "cron",
                },
                chat_id=chat_id,
            )
