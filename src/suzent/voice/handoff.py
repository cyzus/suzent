"""Hand realtime voice requests to the main Suzent agent without waiting for it.

The voice model (the "front desk") talks; the main agent works. A delegation
returns at once -- ``started`` when a new turn begins, ``steered`` when the
request is injected into the turn already running -- so the conversation keeps
going while Suzent works, and a barge-in that cancels the front desk's tool
call cannot cancel the turn: it runs in its own task.

While the turn runs, its tool activity is fed back to the front desk as silent
``[BACKEND]`` context; when it ends, the result is queued for the front desk to
speak once it is idle.
"""

from __future__ import annotations

import asyncio
from collections import deque
import html
import json
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic_ai import BinaryContent

from suzent.desktop.session import (
    parse_command_line,
    redact_command_for_log,
    redact_sensitive_text,
)
from suzent.logger import get_logger
from suzent.permissions.audit import redact_secrets

logger = get_logger(__name__)

# Codex caps each delegation section at 4 KiB; so do we.
_SECTION_LIMIT = 4096
# Front-desk context per completion: the final answer, truncated.
_RESULT_LIMIT = 4000
# Coalescing window for progress context sent to the front desk.
PROGRESS_INTERVAL = 0.2
# Minimum gap between spoken play-by-play commentary updates while working.
COMMENTARY_INTERVAL = 8.0
# Recent backend activity entries retained for status queries and completion fallback.
ACTIVITY_HISTORY_LIMIT = 10
# How long a delegation waits for the user's own finalized words when the model
# called the tool before the provider delivered the transcript (Gemini 3.x
# finalizes ~1.4s after speech ends).
TRANSCRIPT_GRACE = 1.5

VOICE_TURN_REMINDER = (
    "This request came from the realtime voice front desk, which will read a short "
    "summary of your final answer aloud. Work as usual in this chat (approvals "
    "belong in the Suzent window), but lead your final answer with the conclusion "
    "in one or two plain sentences; details, code and links can follow below."
)

_ALREADY_DELEGATED = (
    "already_delegated: Suzent is already working on this request. "
    "Do not call delegate again for it; wait for the result."
)

# Turns kept alive past the voice session that started them. A delegated turn
# is an ordinary chat turn: ending the voice session must not cancel it.
_running_turns: set[asyncio.Task[Any]] = set()


def _clip(text: str, limit: int = _SECTION_LIMIT) -> str:
    """Keep the tail of *text* within *limit* UTF-8 bytes; the latest words matter most."""
    data = text.encode("utf-8")
    if len(data) <= limit:
        return text
    return "…" + data[-limit:].decode("utf-8", errors="ignore")


def normalize_user_text(text: str) -> str:
    """The form `_utterance_lines` and the turn-end hold compare lines in."""
    return text.strip()


def build_delegation(
    request: str, transcript_delta: str, desktop_state: str = ""
) -> str:
    """Render the main agent's input in the Codex ``<realtime_delegation>`` shape."""
    parts = [
        "<realtime_delegation>",
        f"<input>{html.escape(_clip(request.strip()), quote=False)}</input>",
    ]
    if transcript_delta.strip():
        parts.append(
            "<transcript_delta>"
            f"{html.escape(_clip(transcript_delta.strip()), quote=False)}"
            "</transcript_delta>"
        )
    if desktop_state.strip():
        parts.append(
            "<desktop_state>"
            f"{html.escape(_clip(desktop_state.strip()), quote=False)}"
            "</desktop_state>"
        )
    parts.append("</realtime_delegation>")
    return "\n".join(parts)


def _decode_sse(chunk: Any) -> dict[str, Any]:
    if not isinstance(chunk, str) or not chunk.startswith("data: "):
        return {}
    try:
        value = json.loads(chunk[6:].strip() or "{}")
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _redact_brief(text: str) -> str:
    """Mask credentials and collapse whitespace into one line."""
    return redact_sensitive_text(redact_secrets(" ".join((text or "").split())))


def _summarize_desktop_line(line: str) -> str:
    """One desktop command without the text it types, which may be a password."""
    try:
        command = parse_command_line(line, allow_raw_coords=True)
    except ValueError:
        return "(invalid command)"
    return redact_command_for_log(command, force_redact_text=True)


def _head_clip(text: str, limit: int = 200) -> str:
    """Keep the leading *limit* characters of *text* (headings & opening rationale live at the start)."""
    cleaned = _redact_brief(text)
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: max(1, limit - 1)].rstrip() + "…"


def summarize_reasoning_block(raw: str, *, limit: int = 200) -> str:
    """Condense a model reasoning/thinking block into a compact 1-line tactical digest."""
    lines = [ln.strip() for ln in (raw or "").splitlines() if ln.strip()]
    if not lines:
        return ""
    first = re.sub(r"^#+\s*", "", lines[0]).strip("*_ ").strip()
    if len(lines) > 1 and len(first) <= 72:
        body = " ".join(re.sub(r"[*_`]+", "", ln).strip() for ln in lines[1:3])
        combined = f"{first} — {body}" if body else first
    else:
        combined = " ".join(re.sub(r"[*_`]+", "", ln).strip() for ln in lines[:2])
    return _head_clip(combined, limit)


def summarize_tool_call(name: str, raw_args: str) -> str:
    """Format a compact, high-signal summary of a backend tool call and its intent."""
    tool = (name or "tool").strip()
    args_str = (raw_args or "").strip()
    if not args_str:
        return tool
    try:
        parsed = json.loads(args_str)
    except ValueError:
        # Truncated desktop arguments could still hold typed text.
        return tool if tool == "desktop" else _head_clip(f"{tool}({args_str})", 160)
    if not isinstance(parsed, dict):
        return tool

    if tool == "desktop":
        act = str(parsed.get("action") or "act").strip()
        app = str(parsed.get("app") or "").strip()
        scope = f" [{app}]" if app else ""
        if act == "act":
            raw_lines = parsed.get("lines")
            if isinstance(raw_lines, list) and raw_lines:
                shown = "; ".join(
                    _head_clip(_summarize_desktop_line(str(x)), 48)
                    for x in raw_lines[:4]
                    if str(x).strip()
                )
                extra = f" (+{len(raw_lines) - 4})" if len(raw_lines) > 4 else ""
                return _head_clip(f"desktop act{scope}: {shown}{extra}", 180)
        for key in ("target", "question"):
            val = str(parsed.get(key) or "").strip()
            if val:
                return _head_clip(f"desktop {act}{scope}: {val}", 160)
        return f"desktop {act}{scope}"

    for key in (
        "description",
        "query",
        "file_path",
        "path",
        "url",
        "command",
        "skill_name",
        "action",
        "content",
    ):
        val = parsed.get(key)
        if isinstance(val, str) and val.strip():
            return _head_clip(f"{tool}: {val}", 160)
    if isinstance(parsed.get("queries"), list) and parsed["queries"]:
        q = ", ".join(str(x) for x in parsed["queries"][:3])
        return _head_clip(f"{tool}: {q}", 160)
    return tool


def summarize_tool_result(name: str, raw_content: Any) -> str:
    """Extract a concise first-line outcome summary from a ``TOOL_CALL_RESULT`` payload."""
    tool = (name or "tool").strip()
    data: Any = raw_content
    if isinstance(data, str):
        stripped = data.strip()
        if stripped.startswith("{") and stripped.endswith("}"):
            try:
                data = json.loads(stripped)
            except ValueError:
                data = stripped
    msg = ""
    if isinstance(data, dict):
        ok = data.get("success")
        raw_msg = str(
            data.get("message") or data.get("error") or data.get("output") or ""
        )
        first_lines = [ln.strip() for ln in raw_msg.splitlines() if ln.strip()]
        if first_lines:
            # Keep action outcome + active window line when present (e.g. desktop tool)
            head = first_lines[0]
            win = next(
                (ln for ln in first_lines[1:4] if ln.startswith("Active window:")), ""
            )
            msg = f"{head} | {win}" if win else head
        elif ok is False:
            msg = f"failed ({data.get('error_code') or 'error'})"
        elif ok is True:
            msg = "ok"
    elif isinstance(data, str):
        first_lines = [ln.strip() for ln in data.splitlines() if ln.strip()]
        msg = first_lines[0] if first_lines else ""
    if not msg:
        return ""
    return _head_clip(f"{tool} -> {msg}", 180)


@dataclass
class _PendingToolCall:
    name: str = ""
    args_chunks: list[str] = field(default_factory=list)
    summarized: bool = False


@dataclass
class TurnOutcome:
    text: str = ""
    # The last complete message, kept once a tool call follows it. It stands in
    # for the answer when the turn ends without another one.
    last_message: str = ""
    failure: str | None = None
    approval_pending: bool = False
    approval_notified: bool = False
    deferred_acp_prompt: bool = False
    tools: list[str] = field(default_factory=list)
    reasoning_buf: str = ""
    last_reasoning_digest: str = ""
    tool_calls: dict[str, _PendingToolCall] = field(default_factory=dict)
    last_tool_id: str = ""
    activity: list[str] = field(default_factory=list)


class HandoffRouter:
    """Route front-desk delegations into one chat's main-agent turns.

    Everything that touches the outside world is injectable so tests can drive
    the router without a model, a database or a voice provider:

    - ``send_context(text)``: silent context for the front desk.
    - ``enqueue_spoken(text)``: a message the front desk should answer when idle.
    - ``on_working(active)``: tell the client whether Suzent is working.
    - ``transcript_delta()``: voice lines said since the last delegation.
    - ``start_turn(content, on_chunk)``: run a new turn; defaults to ChatProcessor.
    - ``inject(content)``: hand content to the live turn; defaults to the
      stream control's injector. ``None`` means nothing could take it.
    - ``is_busy()``: whether any producer owns the chat's stream.
    """

    def __init__(
        self,
        chat_id: str,
        *,
        send_context: Callable[[str], Awaitable[None]],
        enqueue_spoken: Callable[[str], None],
        on_working: Callable[[bool], Awaitable[None]] | None = None,
        on_working_step: Callable[[str | None], Awaitable[None]] | None = None,
        transcript_delta: Callable[[], list[tuple[str, str]]] | None = None,
        desktop_context: Callable[[], str] | None = None,
        latest_screen_jpeg: Callable[[], bytes | None] | None = None,
        start_turn: Callable[
            [str, list[str], Callable[[str], Awaitable[None]]], Awaitable[None]
        ]
        | None = None,
        observe_turn: Callable[[Callable[[str], Awaitable[None]]], Awaitable[None]]
        | None = None,
        inject: Callable[[str], str | None] | None = None,
        is_busy: Callable[[], bool] | None = None,
        stop: Callable[[], bool] | None = None,
        can_speak_commentary: Callable[[], bool] | None = None,
        progress_interval: float = PROGRESS_INTERVAL,
        commentary_interval: float = COMMENTARY_INTERVAL,
        transcript_grace: float = TRANSCRIPT_GRACE,
    ) -> None:
        self.chat_id = chat_id
        self._send_context = send_context
        self._enqueue_spoken = enqueue_spoken
        self._on_working = on_working
        self._on_working_step = on_working_step
        self._transcript_delta = transcript_delta or (lambda: [])
        self._desktop_context = desktop_context
        self._latest_screen_jpeg = latest_screen_jpeg
        self._can_speak_commentary = can_speak_commentary or (lambda: True)
        self._transcript_grace = transcript_grace
        # Set whenever a user utterance is finalized; a delegation that arrives
        # before its own words briefly waits for them.
        self._utterance_seen = asyncio.Event()
        self._delegating = False
        self._start_turn = start_turn or self._default_start_turn
        self._observe_turn = observe_turn or self._default_observe_turn
        self._inject = inject or self._default_inject
        self._is_busy = is_busy or self._default_is_busy
        self._stop = stop or self._default_stop
        self._progress_interval = progress_interval
        self._commentary_interval = max(0.0, float(commentary_interval))
        self._commentary_enabled = False
        self._last_commentary_at = 0.0
        self._pending_commentary_notes: list[str] = []
        self._commentary_handle: asyncio.TimerHandle | None = None
        self._recent_activity: deque[str] = deque(maxlen=ACTIVITY_HISTORY_LIMIT)
        self._task: asyncio.Task[Any] | None = None
        self._observer_task: asyncio.Task[Any] | None = None
        self._watch_task: asyncio.Task[Any] | None = None
        self._awaiting_approval = False
        self._replaying_snapshot = False
        self._active_outcome: TurnOutcome | None = None
        self._closed = False
        # The request the last delegation in this call handled. The front desk
        # may call `delegate` several times for one sentence; only the first
        # one starts work.
        self._last_request: str | None = None
        # What `task_status` names as the current task. None while observing a
        # turn this call did not ask for.
        self._status_request: str | None = None
        self._current_utterance: str | None = None
        # How the hold looked before the last held-back turn ended (see
        # `note_front_desk_turn_end`).
        self._held_before: list[str] = []
        # Finalized user lines the front desk answered itself, in a turn that
        # never delegated. They belong to that turn: the next delegation must
        # not count them as new words and steer the previous, finished request.
        self._unspoken_lines: list[str] = []
        self._pending_progress: list[str] = []
        self._last_flush = 0.0
        self._flush_handle: asyncio.TimerHandle | None = None

    # -- signals from the bridge -------------------------------------------------

    def note_user_utterance(self, utterance_id: str) -> None:
        """A user utterance was finalized: later delegations belong to it."""
        self._current_utterance = utterance_id
        self._utterance_seen.set()

    def note_front_desk_turn_end(self, heard: list[tuple[str, str]]) -> None:
        """The front desk finished a turn, possibly by delegating it.

        Turn completion is synthesized once no tool call is still running, so a
        turn that delegated also triggers it. Only the lines this turn answered
        itself are held back, so the next delegation does not mistake them for
        new words and steer the previous, finished request. The words of a
        delegated request are dropped from the hold by `_delegate` as they are
        taken, so this cannot put them back.

        The bridge hands over the delta as it stood when the turn ended: a late
        transcript finalizes after this event and belongs to the next turn.
        """
        turn_lines = [
            normalize_user_text(text) for speaker, text in heard if speaker == "user"
        ]
        answered = self._turn_answered_lines(turn_lines)
        self._held_before = list(self._unspoken_lines)
        self._unspoken_lines = answered

    def _turn_answered_lines(self, turn_lines: list[str]) -> list[str]:
        """Which of the turn's lines it answered itself, rather than delegated.

        A delegation takes its words out of `_held_before` (see `_clear_hold`),
        and a line that arrived after this turn started was never in it; both
        are new requests, not lines the front desk answered.
        """
        delegated = set(self._held_before) - set(self._unspoken_lines)
        fresh = set(turn_lines) - set(self._held_before) - delegated
        hold = [line for line in self._unspoken_lines if line in turn_lines]
        return hold + [line for line in turn_lines if line in fresh]

    @property
    def working(self) -> bool:
        return (self._task is not None and not self._task.done()) or (
            self._observer_task is not None and not self._observer_task.done()
        )

    @property
    def delegated(self) -> bool:
        """Whether this call handed anything to Suzent (started or steered a turn)."""
        return self._delegating or self._last_request is not None

    def attach_if_busy(
        self,
        *,
        notify_start: bool = False,
        allow_completed: bool = False,
        request: str | None = None,
        resumed: bool = False,
    ) -> None:
        """Observe an externally owned turn so completion is reported to this call.

        `resumed` marks the continuation of the turn already being tracked (after
        an approval), so its steps are kept. Otherwise the status starts over,
        with `request` as the task if this call asked for one.
        """
        if (
            self._closed
            or self.working
            or (not allow_completed and not self._is_busy())
        ):
            return
        if not resumed:
            self._recent_activity.clear()
            self._status_request = request
        self._observer_task = asyncio.create_task(
            self._run_observed(notify_start=notify_start)
        )

    def start_watching(self) -> None:
        """Watch the background event bus for resumed tool-approval or external turns."""
        if self._closed or (
            self._watch_task is not None and not self._watch_task.done()
        ):
            return
        self._watch_task = asyncio.create_task(self._watch_bus_loop())

    async def _watch_bus_loop(self) -> None:
        from suzent.core.stream_registry import (
            register_bus_subscriber,
            unregister_bus_subscriber,
        )

        sub = register_bus_subscriber()
        try:
            while not self._closed:
                item = await sub.get()
                if item is None:
                    break
                if item.get("chat_id") != self.chat_id:
                    continue
                if item.get("event") == "stream_started" and not self.working:
                    resumed = self._awaiting_approval
                    if resumed:
                        self._awaiting_approval = False
                        self._queue_progress(
                            "[BACKEND] Approval resolved; Suzent resumed working."
                        )
                    self.attach_if_busy(
                        notify_start=True, allow_completed=True, resumed=resumed
                    )
        except asyncio.CancelledError:
            raise
        finally:
            unregister_bus_subscriber(sub)

    def close(self) -> None:
        """The voice session ended. The running turn keeps going, unobserved."""
        self._closed = True
        if self._commentary_handle is not None:
            self._commentary_handle.cancel()
            self._commentary_handle = None
        if self._observer_task is not None and not self._observer_task.done():
            self._observer_task.cancel()
        if self._watch_task is not None and not self._watch_task.done():
            self._watch_task.cancel()
        if self._flush_handle is not None:
            self._flush_handle.cancel()
            self._flush_handle = None

    # -- front-desk tools --------------------------------------------------------

    async def delegate(self, request: str) -> str:
        request = (request or "").strip()
        if not request:
            return "error: empty request. Ask the user what they need."
        if self._delegating:
            return _ALREADY_DELEGATED
        self._delegating = True
        try:
            # Decide "same request again" only after the user's words had their
            # chance to arrive: providers that finalize the transcript after the
            # tool call would otherwise make a new request look like a repeat
            # of the previous utterance, and it would be dropped, not steered.
            lines = await self._take_lines()
            own_lines = self._utterance_lines(lines)
            new_words = bool(own_lines)
            # No new words after an earlier delegation in this call: a repeat
            # if something is still running (ours, or a turn that outlived an
            # earlier call) or if it asks for the same thing again.
            if (
                not new_words
                and self._last_request is not None
                and (self.working or self._is_busy() or request == self._last_request)
            ):
                self._hold_back_answered(lines)
                return _ALREADY_DELEGATED
            return await self._delegate(request, lines, own_lines)
        finally:
            self._delegating = False

    def _hold_back_answered(self, lines: list[tuple[str, str]]) -> None:
        """Keep the front desk's own-side lines for the turn that is still running."""
        self._unspoken_lines.extend(
            normalize_user_text(text) for speaker, text in lines if speaker == "user"
        )
        self._held_before = list(self._unspoken_lines)

    def _clear_hold(self) -> None:
        """This delegation took the turn's words: nothing of it stays held back.

        `_held_before` moves with the hold, so a turn-end that arrives later
        cannot put the request this delegation just took back into it.
        """
        self._unspoken_lines = []
        self._held_before = []

    def _utterance_lines(self, lines: list[tuple[str, str]]) -> list[str]:
        """User lines belonging to the utterance this delegation is for.

        Lines the front desk already answered itself (a greeting before the
        real request) are not part of it: counting them as new words would turn
        the request into a steer of the previous, already finished turn, which
        is then dropped and never runs.
        """
        said = [
            normalize_user_text(text) for speaker, text in lines if speaker == "user"
        ]
        said = [text for text in said if text]
        if not said:
            return []
        answered = set(self._unspoken_lines)
        own = [text for text in said if text not in answered]
        if own:
            return own
        # Every line was already answered by the front desk: the last one is
        # the utterance this delegation is for (a provider that finalizes the
        # transcript only after the tool call leaves us nothing newer).
        return said[-1:]

    async def _delegate(
        self, request: str, lines: list[tuple[str, str]], own_lines: list[str]
    ) -> str:
        # The chat shows what the front desk understood, not the raw utterance:
        # voice transcripts carry ASR scaffolding ("う…どうすれば") that is
        # never a clean user message, and the front desk has already restated it
        # clearly as `request`. The raw line travels in `<transcript_delta>` as
        # hidden context for the agent instead.
        words = " ".join(own_lines).strip()
        message = request or words
        delta = "\n".join(f"{speaker}: {text}" for speaker, text in lines)
        if self.working or self._is_busy():
            steer = message
            if words and words != request:
                steer = f"{words}\n(Voice front desk read this as: {request})"
            ctx_lines = [
                f"{speaker}: {text}"
                for speaker, text in lines
                if speaker != "user" and str(text).strip()
            ]
            if ctx_lines:
                steer = (
                    f"{steer}\n(Recent voice/desktop context:\n"
                    f"{_clip(chr(10).join(ctx_lines), 1200)})"
                )
            if self._inject(steer) is not None:
                self._last_request = request
                self._status_request = request
                self._clear_hold()
                if not self.working:
                    self.attach_if_busy(notify_start=True, request=request)
                return (
                    "steered: the request was added to the task Suzent is already "
                    "running. Tell the user in a few words; do not answer it yourself."
                )
            return (
                "busy: Suzent is finishing another task in this chat and could not "
                "take this request yet. Ask the user to try again in a moment."
            )
        self._last_request = request
        self._status_request = request
        self._clear_hold()
        desk_state = ""
        if self._desktop_context is not None:
            try:
                desk_state = self._desktop_context() or ""
            except Exception:
                desk_state = ""
        reminders = [VOICE_TURN_REMINDER, build_delegation(request, delta, desk_state)]
        self._task = asyncio.create_task(self._run(message, reminders))
        _running_turns.add(self._task)
        self._task.add_done_callback(_running_turns.discard)
        return (
            "started: Suzent is working on it in the chat window. Tell the user in "
            "a few words that it is on it; do not answer the request yourself. "
            "The result will arrive later as a <system> message."
        )

    async def cancel_task(self) -> str:
        if not (self.working or self._is_busy()):
            return "nothing_running: Suzent is not working on anything."
        self._stop()
        return "cancelled: Suzent was asked to stop. Tell the user briefly."

    @property
    def commentary_enabled(self) -> bool:
        return self._commentary_enabled

    def set_commentary(self, enabled: bool) -> str:
        """Enable or disable live spoken play-by-play commentary of running background tasks."""
        self._commentary_enabled = bool(enabled)
        if not self._commentary_enabled:
            self._pending_commentary_notes.clear()
            if self._commentary_handle is not None:
                self._commentary_handle.cancel()
                self._commentary_handle = None
            return (
                "commentary_off: Continuous play-by-play commentary is now off. "
                "Confirm briefly."
            )
        # The snapshot below already covers recent steps, so the first spoken
        # update waits a full interval.
        snapshot = self.describe_status()
        if (self.working or self._is_busy()) and self._recent_activity:
            self._last_commentary_at = time.monotonic()
        return (
            "commentary_on: Continuous play-by-play commentary is now on; future "
            "strategy and action milestones will arrive as <system> prompts when idle.\n"
            f"{snapshot}"
        )

    def describe_status(self) -> str:
        """Return a structured snapshot of the background agent's current state and recent steps."""
        running = self.working or self._is_busy()
        if self._awaiting_approval:
            state = "awaiting_user_approval"
        elif running:
            state = "working"
        else:
            state = "idle"
        parts = [
            f"state: {state}",
            f"live_commentary: {'on' if self._commentary_enabled else 'off'}",
        ]
        if self._status_request:
            parts.append(f"task: {_head_clip(self._status_request, 160)}")
        elif running:
            parts.append("task: started from the chat window, not by this call")
        if self._recent_activity:
            parts.append("recent_backend_steps (oldest -> newest):")
            for item in list(self._recent_activity)[-8:]:
                parts.append(f"- {item}")
        else:
            parts.append("recent_backend_steps: (none yet)")
        return "\n".join(parts)

    # -- the delegated turn --------------------------------------------------------

    async def _take_lines(self) -> list[tuple[str, str]]:
        """Voice lines since the last delegation, waiting briefly for the user's.

        Some providers finalize the user's transcript after the model has
        already called the tool; without the wait those words would be
        attributed to the *next* request.
        """
        lines = list(self._transcript_delta())
        if not any(speaker == "user" for speaker, _ in lines):
            self._utterance_seen.clear()
            try:
                await asyncio.wait_for(
                    self._utterance_seen.wait(), timeout=self._transcript_grace
                )
            except asyncio.TimeoutError:
                pass
            lines += self._transcript_delta()
        self._utterance_seen.clear()
        return lines

    async def _run(self, message: str, reminders: list[str]) -> None:
        outcome = TurnOutcome()
        self._active_outcome = outcome
        self._recent_activity.clear()
        self._pending_commentary_notes.clear()
        await self._notify_working(True)
        try:

            async def on_chunk(chunk: str) -> None:
                self._observe(chunk, outcome)

            await self._start_turn(message, reminders, on_chunk)
        except asyncio.CancelledError:
            outcome.failure = outcome.failure or "the task was stopped"
            raise
        except Exception as exc:
            logger.warning("Voice delegated turn failed: {}", exc)
            outcome.failure = str(exc) or type(exc).__name__
        finally:
            self._flush_reasoning(outcome)
            self._active_outcome = None
            if self._commentary_handle is not None:
                self._commentary_handle.cancel()
                self._commentary_handle = None
            self._pending_commentary_notes.clear()
            await self._flush_progress()
            await self._notify_working(False)
            self._report(outcome)

    async def _run_observed(self, *, notify_start: bool = False) -> None:
        outcome = TurnOutcome()
        self._active_outcome = outcome
        if notify_start:
            await self._notify_working(True)
        try:

            async def on_chunk(chunk: str) -> None:
                self._observe(chunk, outcome)

            await self._observe_turn(on_chunk)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Voice observed turn failed: {}", exc)
            outcome.failure = str(exc) or type(exc).__name__
        finally:
            self._flush_reasoning(outcome)
            self._active_outcome = None
            if self._commentary_handle is not None:
                self._commentary_handle.cancel()
                self._commentary_handle = None
            self._pending_commentary_notes.clear()
            if not self._closed:
                await self._flush_progress()
                await self._notify_working(False)
                self._report(outcome)

    def _emit_acp_approval_prompt(self, outcome: TurnOutcome) -> None:
        outcome.approval_notified = True
        self._queue_progress("[BACKEND] Suzent is waiting for the user's approval.")
        try:
            self._enqueue_spoken(
                "<system>Suzent paused: an action needs the user's approval "
                "in the Suzent window. Tell the user briefly.</system>"
            )
        except Exception as exc:
            logger.debug("Voice approval prompt could not be queued: {}", exc)

    def _record_activity(
        self,
        outcome: TurnOutcome,
        tag: str,
        summary: str,
        *,
        commentary_worthy: bool = False,
    ) -> None:
        cleaned = (summary or "").strip()
        if not cleaned:
            return
        entry = f"{tag}: {cleaned}"
        if outcome.activity and outcome.activity[-1] == entry:
            return
        outcome.activity.append(entry)
        self._recent_activity.append(entry)
        if not self._replaying_snapshot:
            self._queue_progress(f"[BACKEND] {entry}")
            if commentary_worthy and self._commentary_enabled:
                self._queue_commentary(entry)

    def _flush_reasoning(self, outcome: TurnOutcome) -> None:
        raw = outcome.reasoning_buf.strip()
        outcome.reasoning_buf = ""
        if not raw:
            return
        digest = summarize_reasoning_block(raw)
        if not digest or digest == outcome.last_reasoning_digest:
            return
        outcome.last_reasoning_digest = digest
        self._record_activity(outcome, "Plan", digest, commentary_worthy=True)

    def _close_message(self, outcome: TurnOutcome) -> None:
        """Move finished text out of the way of whatever the turn does next."""
        if outcome.text.strip():
            outcome.last_message = outcome.text
            self._record_activity(
                outcome, "Note", _head_clip(outcome.text, 180), commentary_worthy=True
            )
        outcome.text = ""

    def _finalize_tool_args(
        self, outcome: TurnOutcome, call_id: str
    ) -> _PendingToolCall | None:
        pending = outcome.tool_calls.get(call_id)
        if pending is None or pending.summarized:
            return pending
        raw_args = "".join(pending.args_chunks).strip()
        if not raw_args:
            return pending
        pending.summarized = True
        summary = summarize_tool_call(pending.name, raw_args)
        self._record_activity(outcome, "Action", summary, commentary_worthy=True)
        if not self._replaying_snapshot:
            self._fire_working_step(_head_clip(summary, 56))
        return pending

    def _clear_approval_if_needed(self, outcome: TurnOutcome) -> None:
        if outcome.approval_pending or self._awaiting_approval:
            outcome.approval_pending = False
            outcome.deferred_acp_prompt = False
            self._awaiting_approval = False
            if not self._replaying_snapshot:
                self._queue_progress(
                    "[BACKEND] Approval resolved; Suzent resumed working."
                )

    def _observe(self, chunk: str, outcome: TurnOutcome) -> None:
        event = _decode_sse(chunk)
        kind = event.get("type")
        if kind == "TEXT_MESSAGE_CONTENT":
            outcome.text += str(event.get("delta") or "")
            self._clear_approval_if_needed(outcome)
        elif kind == "TEXT_MESSAGE_START":
            self._flush_reasoning(outcome)
            # Only the last message is the answer; earlier ones were narration
            # between tool calls.
            self._close_message(outcome)
            if outcome.approval_pending or self._awaiting_approval:
                outcome.approval_pending = False
                outcome.deferred_acp_prompt = False
                self._awaiting_approval = False
        elif kind in (
            "THINKING_START",
            "THINKING_TEXT_MESSAGE_START",
            "REASONING_START",
            "REASONING_MESSAGE_START",
        ):
            self._flush_reasoning(outcome)
        elif kind in (
            "THINKING_TEXT_MESSAGE_CONTENT",
            "REASONING_MESSAGE_CONTENT",
            "REASONING_MESSAGE_CHUNK",
        ):
            outcome.reasoning_buf += str(event.get("delta") or "")
        elif kind in (
            "THINKING_END",
            "THINKING_TEXT_MESSAGE_END",
            "REASONING_END",
            "REASONING_MESSAGE_END",
        ):
            self._flush_reasoning(outcome)
        elif kind == "TOOL_CALL_START":
            self._flush_reasoning(outcome)
            self._close_message(outcome)
            if outcome.approval_pending or self._awaiting_approval:
                outcome.approval_pending = False
                outcome.deferred_acp_prompt = False
                self._awaiting_approval = False
            name = str(event.get("toolCallName") or event.get("tool_call_name") or "")
            call_id = str(
                event.get("toolCallId")
                or event.get("tool_call_id")
                or f"call_{len(outcome.tools)}"
            )
            if name:
                outcome.tools.append(name)
                outcome.tool_calls[call_id] = _PendingToolCall(name=name)
                outcome.last_tool_id = call_id
                if not self._replaying_snapshot:
                    self._queue_progress(f"[BACKEND] Suzent is running {name}.")
                    self._fire_working_step(name)
        elif kind == "TOOL_CALL_ARGS":
            call_id = str(
                event.get("toolCallId")
                or event.get("tool_call_id")
                or outcome.last_tool_id
            )
            delta = str(event.get("delta") or "")
            if call_id and delta:
                pending = outcome.tool_calls.setdefault(call_id, _PendingToolCall())
                pending.args_chunks.append(delta)
        elif kind == "TOOL_CALL_END":
            call_id = str(
                event.get("toolCallId")
                or event.get("tool_call_id")
                or outcome.last_tool_id
            )
            if call_id:
                self._finalize_tool_args(outcome, call_id)
        elif kind == "TOOL_CALL_RESULT":
            call_id = str(
                event.get("toolCallId")
                or event.get("tool_call_id")
                or outcome.last_tool_id
            )
            pending = self._finalize_tool_args(outcome, call_id) if call_id else None
            tool_name = (
                (pending.name if pending and pending.name else "")
                or str(event.get("toolCallName") or event.get("tool_call_name") or "")
                or (outcome.tools[-1] if outcome.tools else "tool")
            )
            res_summary = summarize_tool_result(tool_name, event.get("content"))
            if res_summary:
                self._record_activity(outcome, "Result", res_summary)
        elif kind == "RUN_ERROR":
            outcome.failure = str(event.get("message") or "the task failed")
        elif kind in ("CUSTOM", "CUSTOM_EVENT"):
            name = event.get("name")
            value = event.get("value")
            if name == "tool_approval_request":
                outcome.approval_pending = True
                self._awaiting_approval = True
                if not self._replaying_snapshot:
                    self._queue_progress(
                        "[BACKEND] Suzent is waiting for the user's approval."
                    )
                    self._fire_working_step("awaiting approval")
            elif name == "acp.permission_request":
                if isinstance(value, dict) and value.get("resolved"):
                    if outcome.approval_pending or self._awaiting_approval:
                        outcome.approval_pending = False
                        outcome.deferred_acp_prompt = False
                        self._awaiting_approval = False
                        if not self._replaying_snapshot:
                            self._queue_progress(
                                "[BACKEND] Approval resolved; Suzent resumed working."
                            )
                else:
                    outcome.approval_pending = True
                    self._awaiting_approval = True
                    if self._replaying_snapshot:
                        outcome.deferred_acp_prompt = True
                    else:
                        self._emit_acp_approval_prompt(outcome)
            elif name in (
                "tool_permission_resolution",
                "tool_approval_result",
                "acp.permission_resolved",
                "acp.session_update",
            ):
                if outcome.approval_pending or self._awaiting_approval:
                    outcome.approval_pending = False
                    outcome.deferred_acp_prompt = False
                    self._awaiting_approval = False
                    if not self._replaying_snapshot:
                        self._queue_progress(
                            "[BACKEND] Approval resolved; Suzent resumed working."
                        )

    def _report(self, outcome: TurnOutcome) -> None:
        if self._closed:
            return
        if outcome.approval_pending:
            self._awaiting_approval = True
            if outcome.approval_notified:
                return
            message = (
                "Suzent paused: an action needs the user's approval in the Suzent "
                "window. Tell the user briefly."
            )
        elif outcome.failure:
            self._awaiting_approval = False
            message = (
                f"Suzent could not finish: {_clip(outcome.failure, 600)}. "
                "Tell the user briefly."
            )
        else:
            self._awaiting_approval = False
            text = outcome.text.strip()
            if not text and outcome.activity:
                recent_steps = "\n".join(f"- {s}" for s in outcome.activity[-5:])
                text = (
                    "(completed via tool actions without final prose; latest steps:\n"
                    f"{recent_steps})"
                )
                if outcome.last_message.strip():
                    text = f"{text}\nIts last message:\n{outcome.last_message.strip()}"
            elif not text:
                text = "(no text answer; see the chat window)"
            message = (
                "Suzent finished. Its answer, shown in full in the chat window:\n"
                f"{_clip(text, _RESULT_LIMIT)}\n"
                "Summarize it for the user in one to three short spoken sentences, in "
                "their language. Never read code, URLs or long lists aloud."
            )
        try:
            self._enqueue_spoken(f"<system>{message}</system>")
        except Exception as exc:  # the session may be closing
            logger.debug("Voice completion could not be queued: {}", exc)

    # -- progress & live commentary coalescing -----------------------------------

    def _queue_commentary(self, note: str) -> None:
        if self._closed or not self._commentary_enabled:
            return
        self._pending_commentary_notes.append(note)
        # Keep only the latest 3 notes so rapid tool loops never build a stale backlog.
        if len(self._pending_commentary_notes) > 3:
            self._pending_commentary_notes = self._pending_commentary_notes[-3:]
        self._schedule_commentary_flush()

    def _schedule_commentary_flush(self, extra_delay: float = 0.0) -> None:
        if (
            self._closed
            or not self._commentary_enabled
            or self._commentary_handle is not None
        ):
            return
        cooldown = max(
            extra_delay,
            self._last_commentary_at + self._commentary_interval - time.monotonic(),
        )
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._commentary_handle = loop.call_later(
            max(0.0, cooldown), self._flush_commentary
        )

    def _flush_commentary(self) -> None:
        self._commentary_handle = None
        if (
            self._closed
            or not self._commentary_enabled
            or not self._pending_commentary_notes
            or not (self.working or self._is_busy())
        ):
            self._pending_commentary_notes.clear()
            return
        if not self._can_speak_commentary():
            # Voice front desk is currently speaking or muted; retry shortly with fresh notes.
            self._schedule_commentary_flush(extra_delay=1.5)
            return
        notes = list(dict.fromkeys(self._pending_commentary_notes[-3:]))
        self._pending_commentary_notes.clear()
        self._last_commentary_at = time.monotonic()
        digest = "\n".join(f"- {n}" for n in notes)
        try:
            self._enqueue_spoken(
                "<system>Live commentary update while Suzent works:\n"
                f"{_clip(digest, 700)}\n"
                "Briefly narrate Suzent's current move and reasoning to the user in "
                "one or two natural spoken sentences, in their language.</system>"
            )
        except Exception as exc:
            logger.debug("Voice live commentary could not be queued: {}", exc)

    def _queue_progress(self, line: str) -> None:
        if self._closed:
            return
        self._pending_progress.append(line)
        if self._flush_handle is not None:
            return
        delay = max(0.0, self._last_flush + self._progress_interval - time.monotonic())
        loop = asyncio.get_running_loop()
        self._flush_handle = loop.call_later(
            delay, lambda: asyncio.ensure_future(self._flush_progress())
        )

    async def _flush_progress(self) -> None:
        if self._flush_handle is not None:
            self._flush_handle.cancel()
            self._flush_handle = None
        lines, self._pending_progress = self._pending_progress, []
        if not lines or self._closed:
            return
        self._last_flush = time.monotonic()
        try:
            await self._send_context(_clip("\n".join(dict.fromkeys(lines)), 2000))
        except Exception as exc:
            logger.debug("Voice progress context failed: {}", exc)

    def _fire_working_step(self, step: str | None) -> None:
        if self._on_working_step is None or self._closed:
            return
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self._notify_working_step(step))
        except RuntimeError:
            pass

    async def _notify_working_step(self, step: str | None) -> None:
        if self._on_working_step is None or self._closed:
            return
        try:
            await self._on_working_step(step)
        except Exception as exc:
            logger.debug("Voice working_step notification failed: {}", exc)

    async def _notify_working(self, active: bool) -> None:
        if not active:
            await self._notify_working_step(None)
        if self._on_working is None or self._closed:
            return
        try:
            await self._on_working(active)
        except Exception as exc:
            logger.debug("Voice working notification failed: {}", exc)

    # -- defaults wired to the real runtime ----------------------------------------

    async def _default_start_turn(
        self,
        content: str,
        reminders: list[str],
        on_chunk: Callable[[str], Awaitable[None]],
    ) -> None:
        from suzent.agent_manager import build_agent_config
        from suzent.config import CONFIG
        from suzent.core.chat_processor import ChatProcessor
        from suzent.core.stream_registry import (
            bind_producer_replay,
            register_background_stream,
        )
        from suzent.core.prompt_row import prewrite_prompt
        from suzent.database import get_database
        from suzent.routes.chat_routes import _resolve_chat_runtime

        def _load_chat_config() -> tuple[dict[str, Any], str]:
            chat = get_database().get_chat(self.chat_id)
            cfg = (
                dict(chat.config or {})
                if chat and isinstance(chat.config, dict)
                else {}
            )
            runtime = _resolve_chat_runtime(self.chat_id, cfg)
            return cfg, runtime

        chat_config, effective_runtime = await asyncio.to_thread(_load_chat_config)
        config_override = build_agent_config(
            chat_config, require_social_tool=False, from_client=True
        )

        # The same path as /chat/send: the user row is written up front through
        # the revision-safe helper, and the turn streams on the background bus,
        # where the chat window attaches on `stream_started`.
        sanitized, prewritten = await asyncio.to_thread(
            prewrite_prompt, self.chat_id, content
        )
        queue = register_background_stream(self.chat_id)
        try:
            bind_producer_replay(queue.replay)
            if effective_runtime == "acp":
                from suzent.acp.runtime import stream_acp_turn

                generator = stream_acp_turn(
                    self.chat_id,
                    sanitized,
                    {**chat_config, **config_override},
                    system_reminders=reminders,
                    replay=queue.replay,
                    prewritten=bool(prewritten),
                )
            else:
                screen_images: list[BinaryContent] | None = None
                if self._latest_screen_jpeg is not None:
                    try:
                        jpeg_bytes = self._latest_screen_jpeg()
                    except Exception as exc:
                        logger.debug("Live screen handoff attachment skipped: {}", exc)
                        jpeg_bytes = None
                    if jpeg_bytes:
                        screen_images = [
                            BinaryContent(data=jpeg_bytes, media_type="image/jpeg")
                        ]
                generator = ChatProcessor().process_turn(
                    chat_id=self.chat_id,
                    user_id=CONFIG.user_id,
                    message_content=sanitized,
                    model_images=screen_images,
                    config_override=config_override,
                    system_reminders=reminders,
                )
            async for chunk in generator:
                await queue.put(chunk)
                await on_chunk(chunk)
        except Exception as exc:
            payload = (
                f"data: {json.dumps({'type': 'RUN_ERROR', 'message': str(exc)})}\n\n"
            )
            try:
                await queue.put(payload)
            except Exception:
                pass
            raise
        finally:
            await queue.put(None)

    async def _default_observe_turn(
        self,
        on_chunk: Callable[[str], Awaitable[None]],
    ) -> None:
        from suzent.core.stream_registry import (
            get_background_queue,
            is_background_streaming,
            register_bus_subscriber,
            unregister_bus_subscriber,
        )

        queue = get_background_queue(self.chat_id)
        snapshot = list(queue.replay._snapshot_events()) if queue is not None else []
        sub = register_bus_subscriber()
        try:
            self._replaying_snapshot = True
            try:
                for event in snapshot:
                    await on_chunk(f"data: {json.dumps(event)}\n\n")
            finally:
                self._replaying_snapshot = False
            outcome = self._active_outcome
            if (
                outcome is not None
                and outcome.deferred_acp_prompt
                and outcome.approval_pending
            ):
                outcome.deferred_acp_prompt = False
                self._emit_acp_approval_prompt(outcome)
            while True:
                if not sub.empty():
                    item = sub.get_nowait()
                elif not is_background_streaming(self.chat_id):
                    break
                else:
                    try:
                        item = await asyncio.wait_for(sub.get(), timeout=0.5)
                    except asyncio.TimeoutError:
                        continue
                if item is None:
                    break
                if item.get("chat_id") != self.chat_id:
                    continue
                if item.get("event") == "chunk":
                    data = item.get("data")
                    if isinstance(data, str):
                        await on_chunk(data)
                elif item.get("event") == "stream_ended":
                    break
        finally:
            unregister_bus_subscriber(sub)

    def _default_inject(self, content: str) -> str | None:
        from suzent.core.chat_processor import build_steering_text
        from suzent.core.stream_registry import stream_controls

        control = stream_controls.get(self.chat_id)
        inject = getattr(control, "inject", None) if control is not None else None
        if inject is None:
            return None
        return inject(build_steering_text(content))

    def _default_is_busy(self) -> bool:
        from suzent.core.stream_registry import is_background_streaming

        return is_background_streaming(self.chat_id)

    def _default_stop(self) -> bool:
        from suzent.core.stream_registry import stop_stream

        return stop_stream(self.chat_id, reason="Stopped by voice request")
