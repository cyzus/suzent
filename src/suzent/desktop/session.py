"""Freefall-style line-command parser, 3-tier safety gate, and stateful DesktopSession."""

from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from suzent.core.decisions import decide
from suzent.desktop.driver import (
    CuaDesktopDriver,
    DesktopUnavailableError,
)
from suzent.desktop.elements import (
    DesktopFrame,
    ElementStore,
    ElementTable,
    TrackedElement,
)
from suzent.desktop.resolver import DecideFn, DesktopResolver, ResolvedTarget
from suzent.logger import get_logger
from suzent.permissions.models import PermissionMode
from suzent.tools.desktop_overlay import emit_desktop_overlay

logger = get_logger(__name__)

ACT_LINE_LIMIT = 12
MAX_WAIT_MS = 5000
DECISION_MIN_CONFIDENCE = 0.6

# Process-wide mutex serializing physical OS mouse/keyboard batches across sessions
# so concurrent sub-agents never steal foreground HWND focus or interleave keystrokes.
_GLOBAL_PHYSICAL_INPUT_LOCK = asyncio.Lock()


def get_physical_input_lock() -> asyncio.Lock:
    """Return the process-wide lock guarding physical OS mouse/keyboard batches."""
    return _GLOBAL_PHYSICAL_INPUT_LOCK


_VERB_ALIASES: dict[str, str] = {
    "launch": "open",
    "start": "open",
    "activate": "focus",
    "focus_window": "focus",
    "double_click": "double",
    "doubleclick": "double",
    "dblclick": "double",
    "right_click": "right",
    "rightclick": "right",
    "move": "hover",
    "mouseover": "hover",
    "fill": "type",
    "write": "type",
    "input": "type",
    "key": "press",
    "hotkey": "press",
    "sleep": "wait",
}

_TIER0_BLOCKED_COMBOS: frozenset[tuple[frozenset[str], str]] = frozenset(
    {
        (frozenset({"win"}), "r"),
        (frozenset({"meta"}), "r"),
        (frozenset({"super"}), "r"),
        (frozenset({"win"}), "x"),
        (frozenset({"meta"}), "x"),
        (frozenset({"alt"}), "f2"),
        (frozenset({"ctrl", "alt"}), "del"),
        (frozenset({"ctrl", "alt"}), "delete"),
        (frozenset({"ctrl", "shift"}), "esc"),
        (frozenset({"ctrl", "shift"}), "escape"),
    }
)

_TIER0_BLOCKED_SHELL_STEMS: frozenset[str] = frozenset(
    {
        "cmd",
        "powershell",
        "pwsh",
        "wt",
        "windowsterminal",
        "conhost",
        "wsl",
        "bash",
        "sh",
        "zsh",
        "fish",
        "regedit",
        "mshta",
        "wscript",
        "cscript",
        "rundll32",
        "terminal",
        "iterm",
        "iterm2",
    }
)

_RISKY_TARGET_RE = re.compile(
    r"(?:\b(?:"
    r"send|submit|post|publish|delete|remove|trash|erase|format|wipe|drop|purge|"
    r"pay|purchase|buy|checkout|order|transfer|wire|authorize|approve|grant|allow|"
    r"confirm|install|uninstall|execute|run|sign\s*out|log\s*out|shutdown|reboot|"
    r"reset|revoke|deactivate|close\s*account|overwrite|replace|merge|push|deploy"
    r")\b|"
    r"发送|提交|发布|删除|移除|清空|格式化|支付|付款|购买|下单|转账|授权|确认|安装|卸载|退出登录|注销|关机|重启|覆盖|部署)",
    re.IGNORECASE,
)

_PASSWORD_LABEL_RE = re.compile(
    r"(?:\b(?:password|passcode|passphrase|pin|cvv|cvc|otp|2fa|totp|secret|api[_\s-]*key|private[_\s-]*key|seed\s*phrase)\b|"
    r"密码|口令|验证码|安全码|私钥|助记词)",
    re.IGNORECASE,
)

_SENSITIVE_TEXT_RE = re.compile(
    r"(?:sk-[A-Za-z0-9]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|(?:\d[ -]*?){13,19})",
)

_TIER1_SAFE_COMBOS: frozenset[str] = frozenset(
    {
        "up",
        "down",
        "left",
        "right",
        "pageup",
        "pagedown",
        "home",
        "end",
        "tab",
        "shift+tab",
        "escape",
        "esc",
        "space",
        "enter",
        "return",
        "backspace",
        "delete",
        "ctrl+a",
        "cmd+a",
        "ctrl+tab",
        "ctrl+shift+tab",
        "ctrl+f",
        "cmd+f",
        "ctrl+l",
        "cmd+l",
        "ctrl+t",
        "cmd+t",
        "alt+left",
        "alt+right",
        "cmd+[",
        "cmd+]",
        "f5",
        "ctrl+r",
        "cmd+r",
        "ctrl+c",
        "cmd+c",
        "mediaplaypause",
        "medianexttrack",
        "mediaprevioustrack",
        "volumeup",
        "volumedown",
        "volumemute",
    }
)


class _SafetyDecisionOutput(BaseModel):
    allow: bool = Field(
        description=(
            "True ONLY if the action is clearly benign, local, and easily reversible "
            "(e.g. playing music, navigating UI, typing a harmless search query, "
            "pressing Enter on a search box). False if it could send messages, delete "
            "data, spend money, change system/security settings, or submit a form."
        )
    )


_SAFETY_DECISION_INSTRUCTIONS = """Evaluate whether a desktop UI action may execute immediately \
without asking the user for confirmation.
Allow ONLY clearly benign, local, easily reversible actions (opening ordinary apps, switching windows/tabs, \
clicking/double-clicking media tracks, playlists, tabs, search fields, or pressing Enter on a search query).
Set allow=False for sending messages/emails, deleting files/items, payments/purchases, account/security changes, \
installing/uninstalling software, or any irreversible external effect."""


@dataclass(frozen=True)
class DesktopCommand:
    """One parsed Freefall-style desktop action line."""

    verb: Literal[
        "open",
        "focus",
        "click",
        "double",
        "right",
        "hover",
        "drag",
        "type",
        "press",
        "scroll",
        "wait",
    ]
    raw: str
    target: str | None = None  # "#14" or natural-language target from @"..."
    coords: tuple[int, int] | None = (
        None  # 0..1000 grid coordinates (planner mode only)
    )
    to_target: str | None = None  # destination for drag
    to_coords: tuple[int, int] | None = None
    text: str | None = None
    combo: str | None = None
    direction: Literal["up", "down", "left", "right"] = "down"
    amount: int = 3
    wait_ms: int = 0


@dataclass(frozen=True)
class GateVerdict:
    status: Literal["allow", "confirm", "deny"]
    tier: str
    reason: str = ""


def _unquote(raw: str) -> str:
    s = raw.strip()
    if len(s) >= 2 and (
        (s[0] == '"' and s[-1] == '"') or (s[0] == "'" and s[-1] == "'")
    ):
        inner = s[1:-1]
        return (
            inner.replace('\\"', '"')
            .replace("\\'", "'")
            .replace("\\n", "\n")
            .replace("\\t", "\t")
            .replace("\\\\", "\\")
        )
    return s


def _extract_target_token(rest: str) -> tuple[str | None, tuple[int, int] | None, str]:
    """Parse leading `#N`, `@"desc"`, `@'desc'`, or `X Y` from ``rest``."""
    s = rest.strip()
    if not s:
        return None, None, ""

    m_hash = re.match(r"^@?#(\d{1,4})(?:\b|\s|$)(.*)$", s)
    if m_hash:
        return f"#{m_hash.group(1)}", None, m_hash.group(2).strip()

    m_at_dq = re.match(r'^@"((?:\\.|[^"\\])*)"(.*)$', s)
    if m_at_dq:
        return _unquote(f'"{m_at_dq.group(1)}"'), None, m_at_dq.group(2).strip()

    m_at_sq = re.match(r"^@'((?:\\.|[^'\\])*)'(.*)$", s)
    if m_at_sq:
        return _unquote(f"'{m_at_sq.group(1)}'"), None, m_at_sq.group(2).strip()

    m_xy = re.match(r"^\(?(\d{1,4})\s*[, ]\s*(\d{1,4})\)?(?:\s+(.*))?$", s)
    if m_xy:
        return (
            None,
            (int(m_xy.group(1)), int(m_xy.group(2))),
            (m_xy.group(3) or "").strip(),
        )

    if (s.startswith('"') and s.endswith('"')) or (
        s.startswith("'") and s.endswith("'")
    ):
        return _unquote(s), None, ""

    return None, None, s


def parse_command_line(line: str, *, allow_raw_coords: bool = False) -> DesktopCommand:
    """Parse one Freefall-style command line into a ``DesktopCommand``."""
    cleaned = re.sub(r"^\s*(?:[-*•>]+\s*|\d+[.)]\s+)", "", (line or "").strip())
    if cleaned.startswith("`") and cleaned.endswith("`") and len(cleaned) > 2:
        cleaned = cleaned[1:-1].strip()
    if not cleaned:
        raise ValueError("Empty command line")

    parts = cleaned.split(None, 1)
    raw_verb = parts[0].lower()
    verb = _VERB_ALIASES.get(raw_verb, raw_verb)
    rest = parts[1].strip() if len(parts) > 1 else ""

    if verb in {"open", "focus"}:
        app_name = _unquote(rest.lstrip("@"))
        if not app_name:
            raise ValueError(f"'{verb}' requires an application or window name")
        return DesktopCommand(verb=verb, raw=cleaned, target=app_name)  # type: ignore[arg-type]

    if verb in {"click", "double", "right", "hover"}:
        target, coords, leftover = _extract_target_token(rest)
        if coords is not None:
            if not allow_raw_coords:
                raise ValueError(
                    f"Raw coordinates are disabled in live voice mode ('{cleaned}'). "
                    'Use @"visible target description" or #N instead.'
                )
            if not (0 <= coords[0] <= 1000 and 0 <= coords[1] <= 1000):
                raise ValueError("Grid coordinates must be in 0..1000")
            return DesktopCommand(verb=verb, raw=cleaned, coords=coords)  # type: ignore[arg-type]
        if not target and leftover:
            target = _unquote(leftover)
        if not target:
            raise ValueError(f"'{verb}' requires #N or @\"target description\"")
        return DesktopCommand(verb=verb, raw=cleaned, target=target)  # type: ignore[arg-type]

    if verb == "drag":
        t1, c1, rem1 = _extract_target_token(rest)
        rem1_clean = re.sub(r"^(?:to|->|→)\s+", "", rem1.strip(), flags=re.IGNORECASE)
        t2, c2, _ = _extract_target_token(rem1_clean)
        if (c1 is not None or c2 is not None) and not allow_raw_coords:
            raise ValueError(
                'Use @"start" @"end" or #A #B for drag in live voice mode.'
            )
        if not (t1 or c1) or not (t2 or c2):
            raise ValueError(
                '\'drag\' requires start and end targets, e.g. drag @"滑块" @"进度条 50% 位置"'
            )
        return DesktopCommand(
            verb="drag",
            raw=cleaned,
            target=t1,
            coords=c1,
            to_target=t2,
            to_coords=c2,
        )

    if verb == "type":
        target, coords, after = _extract_target_token(rest)
        if coords is not None and not allow_raw_coords:
            raise ValueError(
                'Use @"field description" or #N for type target, not raw coordinates.'
            )
        if target and after:
            typed = _unquote(after)
        else:
            # Bare `type "hello"` without a target types into current focus.
            target = None
            typed = _unquote(rest)
        if not typed:
            raise ValueError("'type' requires non-empty text")
        if "\n" in typed or "\r" in typed:
            raise ValueError(
                "'type' accepts single-line text only; use a separate 'press enter' line to submit."
            )
        return DesktopCommand(
            verb="type", raw=cleaned, target=target, coords=coords, text=typed
        )

    if verb == "press":
        combo = _unquote(rest).strip().lower()
        if not combo:
            raise ValueError(
                "'press' requires a key or shortcut (e.g. 'enter', 'ctrl+l', 'space')"
            )
        return DesktopCommand(verb="press", raw=cleaned, combo=combo)

    if verb == "scroll":
        target, coords, after = _extract_target_token(rest)
        if coords is not None and not allow_raw_coords:
            raise ValueError(
                'Use @"area description" or omit target on scroll, not raw coordinates.'
            )
        tokens = (after if (target or coords) else rest).lower().split()
        direction: Literal["up", "down", "left", "right"] = "down"
        amount = 3
        for tok in tokens:
            if tok in {"up", "down", "left", "right"}:
                direction = tok  # type: ignore[assignment]
            elif tok.lstrip("-").isdigit():
                val = int(tok)
                if val < 0 and direction == "down":
                    direction = "up"
                amount = max(1, min(30, abs(val) or 3))
        return DesktopCommand(
            verb="scroll",
            raw=cleaned,
            target=target,
            coords=coords,
            direction=direction,
            amount=amount,
        )

    if verb == "wait":
        ms_str = rest.lower().rstrip("ms").strip()
        try:
            ms = int(float(ms_str)) if ms_str else 300
        except ValueError as exc:
            raise ValueError(f"Invalid wait duration '{rest}'") from exc
        return DesktopCommand(
            verb="wait", raw=cleaned, wait_ms=max(0, min(MAX_WAIT_MS, ms))
        )

    raise ValueError(
        f"Unsupported command '{raw_verb}'. Supported: open, focus, click, double, right, hover, drag, type, press, scroll, wait."
    )


def resolve_chat_permission_mode(chat_id: str | None) -> PermissionMode:
    if not chat_id:
        return PermissionMode.AUTO
    try:
        from suzent.database import get_database

        chat = get_database().get_chat(chat_id)
        cfg = (chat.config or {}) if chat else {}
        raw = cfg.get("permission_mode")
        if isinstance(raw, str) and raw.strip():
            return PermissionMode(raw.strip())
    except Exception:
        pass
    return PermissionMode.AUTO


def _parse_normalized_combo(combo: str) -> tuple[frozenset[str], str]:
    parts = [p.strip().lower() for p in combo.split("+") if p.strip()]
    if not parts:
        return frozenset(), ""
    mod_aliases = {
        "control": "ctrl",
        "command": "cmd",
        "option": "alt",
        "windows": "win",
    }
    mods = frozenset(mod_aliases.get(p, p) for p in parts[:-1])
    key = mod_aliases.get(parts[-1], parts[-1])
    return mods, key


def _is_blocked_shell_app(app_query: str) -> bool:
    raw = (app_query or "").strip().strip('"').strip("'")
    stem = Path(raw).stem.lower()
    if stem.endswith(".exe"):
        stem = stem[:-4]
    return (
        stem in _TIER0_BLOCKED_SHELL_STEMS or raw.lower() in _TIER0_BLOCKED_SHELL_STEMS
    )


class DesktopSession:
    """Per-chat / per-voice-call desktop session combining CuaDriver, ElementStore, and Resolver."""

    def __init__(
        self,
        chat_id: str | None = None,
        *,
        driver: CuaDesktopDriver | None = None,
        resolver: DesktopResolver | None = None,
        decide_fn: DecideFn = decide,
        permission_mode_resolver: Callable[[str | None], PermissionMode] = (
            resolve_chat_permission_mode
        ),
    ) -> None:
        self.chat_id = chat_id
        self.driver = driver or CuaDesktopDriver()
        self.store = ElementStore()
        self._decide_fn = decide_fn
        self.resolver = resolver or DesktopResolver(decide_fn=decide_fn)
        self._permission_mode_resolver = permission_mode_resolver
        self._lock = asyncio.Lock()
        self._utterance_seq: int = 0
        self._pending_confirmations: dict[str, int] = {}
        self._active_app_hint: str | None = None

    def note_user_utterance(self) -> None:
        """Increment spoken/typed user turn counter for challenge-response confirmation."""
        self._utterance_seq += 1

    async def close(self) -> None:
        self.store.clear()
        await self.driver.close()

    async def list_windows_text(self) -> str:
        wins = await self.driver.list_windows(
            include_minimized=True, exclude_suzent=False
        )
        items = [
            {
                "window_id": w.window_id,
                "pid": w.pid,
                "app": w.app_name,
                "title": w.title,
                **({"minimized": True} if w.minimized else {}),
            }
            for w in wins[:25]
        ]
        return json.dumps(items, ensure_ascii=False, separators=(",", ":"))

    async def capture_watch_frame(
        self, *, app: str | None = None
    ) -> tuple[DesktopFrame | None, ElementTable | None]:
        """Capture full-desktop live frame + current foreground window ElementTable for ~1fps streaming.

        When ``app`` is None (unscoped screen watch), always inspect the actual current
        foreground window rather than pinning to an older ``_active_app_hint``.
        """
        async with self._lock:
            return await self.driver.observe(
                self.store,
                app=app,
                full_desktop_frame=True,
                include_screenshot=True,
                exclude_suzent_when_unscoped=True,
            )

    async def capture_post_action_state(
        self, *, app: str | None = None, settle_s: float = 0.18, max_lines: int = 24
    ) -> tuple[DesktopFrame | None, ElementTable | None, str]:
        """Re-observe the target/foreground window after a mutating action so live models see UI updates immediately."""
        if settle_s > 0:
            await asyncio.sleep(settle_s)
        async with self._lock:
            effective_app = app or self._active_app_hint
            frame, table = await self.driver.observe(
                self.store,
                app=effective_app,
                full_desktop_frame=not bool(effective_app),
                include_screenshot=True,
                exclude_suzent_when_unscoped=True,
            )
            if table is None and effective_app:
                # Target app may have spawned/switched to another foreground window; fall back to unscoped foreground.
                frame, table = await self.driver.observe(
                    self.store,
                    app=None,
                    full_desktop_frame=False,
                    include_screenshot=True,
                    exclude_suzent_when_unscoped=True,
                )
            if table is None:
                return frame, None, ""
            head = (
                f"[Updated window: {table.app_name} — {table.window_title} "
                f"({len(table)} controls)]"
            )
            preview = table.format_lines(limit=max_lines)
            return frame, table, "\n".join([head, *preview])

    async def observe_for_planner(
        self,
        *,
        app: str | None = None,
        window_id: int | None = None,
        include_screenshot: bool = True,
    ) -> tuple[DesktopFrame | None, ElementTable | None, str]:
        """Capture window/desktop screenshot + Freefall ``#N role "label" @cx,cy`` summary."""
        async with self._lock:
            if app:
                self._active_app_hint = app
            frame, table = await self.driver.observe(
                self.store,
                app=app,
                window_id=window_id,
                full_desktop_frame=not (app or window_id is not None),
                include_screenshot=include_screenshot,
                exclude_suzent_when_unscoped=True,
            )
            return frame, table, self._format_observation_text(frame, table)

    def _format_observation_text(
        self, frame: DesktopFrame | None, table: ElementTable | None
    ) -> str:
        lines: list[str] = []
        if frame is not None:
            r = frame.region
            lines.append(
                f"Screenshot: {r.image_width}x{r.image_height} px "
                f"(region {round(r.width)}x{round(r.height)} px at {round(r.x)},{round(r.y)}; "
                "coordinates on 0-1000 grid)"
            )
        if table is not None:
            lines.append(
                f"Active window: {table.app_name} — {table.window_title} "
                f"(window_id={table.window_id}, elements={len(table)})"
            )
            lines.append('Elements (#N role "label" @x,y on 0-1000 grid):')
            lines.extend(table.format_lines(limit=120))
            if table.truncated:
                lines.append("... (more elements truncated)")
        else:
            lines.append("No accessible window elements captured.")
        return "\n".join(lines)

    async def _resolve_target_smart(
        self, target: str, *, app: str | None = None
    ) -> ResolvedTarget | None:
        """Fast L0/L1 check on fresh cache; refreshes observation BEFORE running L2/L3."""
        effective_app = app or self._active_app_hint
        table = self.store.latest_table
        age = (time.monotonic() - table.captured_at) if table is not None else 999.0

        window_mismatch = False
        if effective_app and table is not None:
            win = await self.driver.find_window(effective_app, include_minimized=True)
            if win is not None and win.window_id != table.window_id:
                window_mismatch = True

        # 1. Try instant (<2ms) L0/L1 match if cached table is fresh (<= 2.2s) and same window.
        if table is not None and age <= 2.2 and not window_mismatch:
            fast = self.resolver.resolve_fast(target, table=table)
            if fast is not None:
                return fast

        # 2. Refresh co-captured frame + ElementTable once before escalating to L2 / L3 Vision!
        if (
            table is None
            or age > 1.0
            or window_mismatch
            or self.store.latest_frame is None
        ):
            await self.driver.observe(
                self.store,
                app=effective_app,
                full_desktop_frame=not bool(effective_app),
                include_screenshot=True,
            )

        return await self.resolver.resolve(
            target,
            table=self.store.latest_table,
            frame=self.store.latest_frame,
        )

    def _register_vision_point_ref(
        self, resolved: ResolvedTarget, target_label: str
    ) -> tuple[str, list[int]] | None:
        """Store a synthetic 28x28 TrackedElement for a Vision-grounded point so #N refs click it accurately."""
        table = self.store.latest_table
        if table is None:
            return None
        next_num = max(table.elements.keys(), default=0) + 1
        norm_pt = table.region.phys_to_norm1000(resolved.phys_x, resolved.phys_y) or (
            500,
            500,
        )
        synth = TrackedElement(
            num=next_num,
            token=None,
            pid=table.pid,
            window_id=table.window_id,
            snapshot_id=table.snapshot_id,
            role="point",
            label=target_label[:64],
            value="",
            actions=(),
            is_password=False,
            in_web_content=True,
            enabled=True,
            phys_rect=(
                float(resolved.phys_x - 14),
                float(resolved.phys_y - 14),
                28.0,
                28.0,
            ),
            norm_center=norm_pt,
        )
        table.elements[next_num] = synth
        return f"#{next_num}", [norm_pt[0], norm_pt[1]]

    async def find_target(
        self, target: str, *, app: str | None = None
    ) -> dict[str, Any]:
        """Locate ``target`` using the 3-tier resolver, refreshing the ElementTable if needed."""
        async with self._lock:
            if app:
                self._active_app_hint = app
            await emit_desktop_overlay(
                "key",
                combo="FIND",
                label=target[:72],
                duration_ms=2600,
                space="physical",
            )
            resolved = await self._resolve_target_smart(target, app=app)
            if resolved is None:
                await emit_desktop_overlay(
                    "key",
                    combo="MISS",
                    label=f"Not found: {target[:60]}",
                    duration_ms=1800,
                    space="physical",
                )
                return {"ok": True, "found": False, "target": target}
            out: dict[str, Any] = {
                "ok": True,
                "found": True,
                "label": resolved.label,
                "via": resolved.via,
                "ms": round(resolved.elapsed_ms, 1),
            }
            if resolved.element is not None:
                out["ref"] = f"#{resolved.element.num}"
                out["at"] = list(resolved.element.norm_center)
            else:
                reg = self._register_vision_point_ref(resolved, target)
                if reg is not None:
                    out["ref"], out["at"] = reg
            return out

    async def _ensure_table_for_app(self, app: str | None) -> None:
        effective_app = app or self._active_app_hint
        table = self.store.latest_table
        age = (time.monotonic() - table.captured_at) if table is not None else 999.0
        if table is None or age > 4.0:
            await self.driver.observe(
                self.store,
                app=effective_app,
                full_desktop_frame=not bool(effective_app),
                include_screenshot=self.store.latest_frame is None or age > 4.0,
            )
            return
        if effective_app:
            win = await self.driver.find_window(effective_app, include_minimized=True)
            if win is not None and win.window_id != table.window_id:
                await self.driver.observe(
                    self.store,
                    window_id=win.window_id,
                    full_desktop_frame=False,
                    include_screenshot=True,
                )

    async def _evaluate_safety(
        self,
        cmd: DesktopCommand,
        resolved: ResolvedTarget | None,
        *,
        mode: PermissionMode,
        confirmed_by_user: bool,
    ) -> GateVerdict:
        # Tier 0: unconditional hard blocks (never bypassable, even with confirmed_by_user).
        el: TrackedElement | None = resolved.element if resolved else None
        if el is not None and (el.is_password or _PASSWORD_LABEL_RE.search(el.label)):
            return GateVerdict(
                "deny", "0:password", "Refusing to act on a password or secret field."
            )
        if cmd.target and _PASSWORD_LABEL_RE.search(cmd.target):
            return GateVerdict(
                "deny", "0:password", "Refusing to act on a password or secret field."
            )
        if cmd.verb == "open" and cmd.target and _is_blocked_shell_app(cmd.target):
            return GateVerdict(
                "deny",
                "0:shell",
                f"Launching terminal or command interpreter '{cmd.target}' is blocked.",
            )
        if cmd.verb == "press" and cmd.combo:
            mods, key = _parse_normalized_combo(cmd.combo)
            if (mods, key) in _TIER0_BLOCKED_COMBOS:
                return GateVerdict(
                    "deny", "0:shortcut", f"System shortcut '{cmd.combo}' is blocked."
                )
        if cmd.verb == "type" and cmd.text and _SENSITIVE_TEXT_RE.search(cmd.text):
            return GateVerdict(
                "deny", "0:secret_text", "Refusing to type secret-looking credentials."
            )

        if cmd.verb == "wait":
            return GateVerdict("allow", "1:wait")

        if mode in {PermissionMode.PLAN, PermissionMode.STRICT_READONLY}:
            return GateVerdict(
                "deny",
                f"mode:{mode.value}",
                f"Chat permission mode '{mode.value}' does not allow desktop mutations.",
            )

        fingerprint = (
            f"{cmd.verb}:{cmd.target or cmd.coords or cmd.combo or ''}:{cmd.text or ''}"
        )
        if confirmed_by_user:
            challenged_at = self._pending_confirmations.get(fingerprint)
            if challenged_at is not None and self._utterance_seq > challenged_at:
                self._pending_confirmations.pop(fingerprint, None)
                return GateVerdict("allow", "user_confirmed")

        if mode in {PermissionMode.DEFAULT, PermissionMode.ACCEPT_EDITS}:
            self._pending_confirmations[fingerprint] = self._utterance_seq
            return GateVerdict(
                "confirm",
                f"mode:{mode.value}",
                f"Chat is in '{mode.value}' mode; ask the user to confirm '{cmd.raw}'.",
            )

        # AUTO / FULL_APPROVAL / FULL_ACCESS: check Tier 1 fast allow, else Tier 2 Decision model.
        label_check = f"{cmd.target or ''} {resolved.label if resolved else ''}".strip()
        is_risky_label = bool(_RISKY_TARGET_RE.search(label_check))

        if cmd.verb in {"focus", "scroll", "hover"} and not is_risky_label:
            return GateVerdict("allow", "1:nav")
        if cmd.verb == "open" and not is_risky_label:
            return GateVerdict("allow", "1:open")
        if cmd.verb == "press" and cmd.combo in _TIER1_SAFE_COMBOS:
            return GateVerdict("allow", "1:key")
        if (
            cmd.verb in {"click", "double", "drag"}
            and not is_risky_label
            and resolved is not None
        ):
            return GateVerdict("allow", "1:click")
        if cmd.verb == "type" and not is_risky_label:
            return GateVerdict("allow", "1:type")

        if mode == PermissionMode.FULL_ACCESS and not is_risky_label:
            return GateVerdict("allow", "1:full_access")

        # Tier 2: fast Decision-model risk evaluation (~250 ms)
        state_payload = json.dumps(
            {
                "command": cmd.raw,
                "verb": cmd.verb,
                "target": label_check or None,
                "combo": cmd.combo,
                "app": self._active_app_hint,
            },
            ensure_ascii=False,
        )
        decided = await self._decide_fn(
            _SafetyDecisionOutput,
            state_payload,
            instructions=_SAFETY_DECISION_INSTRUCTIONS,
        )
        if (
            decided is not None
            and decided.output.allow
            and (
                not decided.confidence
                or decided.confidence_of("allow") >= DECISION_MIN_CONFIDENCE
            )
        ):
            return GateVerdict("allow", "2:decide_allow")

        self._pending_confirmations[fingerprint] = self._utterance_seq
        return GateVerdict(
            "confirm",
            "2:decide_confirm",
            f"Action '{cmd.raw}' on '{label_check or 'desktop'}' may have external or irreversible effects",
        )

    async def execute_lines(
        self,
        lines: list[str] | str,
        *,
        app: str | None = None,
        allow_raw_coords: bool = False,
        confirmed_by_user: bool = False,
        observe_after: bool = False,
    ) -> str:
        """Validate, ground, gate, and execute a batch of Freefall-style command lines."""
        t_batch = time.perf_counter()
        if isinstance(lines, str):
            raw_lines = [ln.strip() for ln in lines.splitlines() if ln.strip()]
        else:
            raw_lines = [str(ln).strip() for ln in lines if str(ln).strip()]

        if not raw_lines:
            return "invalid_argument: Provide at least one command line."
        if len(raw_lines) > ACT_LINE_LIMIT:
            return f"invalid_argument: At most {ACT_LINE_LIMIT} command lines per call (got {len(raw_lines)})."

        parsed: list[DesktopCommand] = []
        for raw_ln in raw_lines:
            try:
                parsed.append(
                    parse_command_line(raw_ln, allow_raw_coords=allow_raw_coords)
                )
            except ValueError as exc:
                return f"invalid_argument: {exc}"

        mode = self._permission_mode_resolver(self.chat_id)
        done_steps: list[str] = []

        async with self._lock, _GLOBAL_PHYSICAL_INPUT_LOCK:
            if app:
                self._active_app_hint = app

            batch_preview = " -> ".join(c.raw for c in parsed[:2])
            if len(parsed) > 2:
                batch_preview += f" (+{len(parsed) - 2})"
            await emit_desktop_overlay(
                "key",
                combo="CUA",
                label=batch_preview[:80],
                duration_ms=2800,
                space="physical",
            )

            try:
                # Track last clicked target & UI transitions across steps in the same batch:
                # - Same-target follow-up (e.g. click @"页码" -> type @"页码" "19") reuses the
                #   resolved target without a second LLM round-trip or double click.
                # - Cross-target UI mutation (e.g. click @"标签页" -> type @"页码" "19") invalidates
                #   the pre-click snapshot so step 2 observes the newly rendered UI.
                focused_target: tuple[str, ResolvedTarget] | None = None
                ui_mutated_since_observe = False

                for cmd in parsed:
                    resolved: ResolvedTarget | None = None
                    resolved_to: ResolvedTarget | None = None
                    reused_focus = False

                    if cmd.verb in {"click", "double", "right", "hover", "drag"} or (
                        cmd.verb in {"type", "scroll"} and (cmd.target or cmd.coords)
                    ):
                        if (
                            cmd.verb == "type"
                            and cmd.target
                            and focused_target is not None
                            and focused_target[0] == cmd.target
                        ):
                            resolved = focused_target[1]
                            reused_focus = True
                        else:
                            if ui_mutated_since_observe:
                                await asyncio.sleep(0.12)
                                if self.store.latest_table is not None:
                                    self.store.latest_table.captured_at = 0.0
                                ui_mutated_since_observe = False
                            resolved = await self._resolve_cmd_endpoint(
                                cmd.target, cmd.coords, app=app
                            )
                        if resolved is None:
                            msg = f"not_found: Could not locate '{cmd.target or cmd.coords}' on screen."
                            await emit_desktop_overlay(
                                "key",
                                combo="MISS",
                                label=f"Not found: {str(cmd.target or cmd.coords)[:60]}",
                                duration_ms=2000,
                                space="physical",
                            )
                            logger.info(
                                "DesktopSession act stopped: line={!r} -> {}",
                                cmd.raw,
                                msg,
                            )
                            return self._summarize_partial(done_steps, msg)

                    if cmd.verb == "drag":
                        resolved_to = await self._resolve_cmd_endpoint(
                            cmd.to_target, cmd.to_coords, app=app
                        )
                        if resolved_to is None:
                            msg = f"not_found: Could not locate drag destination '{cmd.to_target or cmd.to_coords}'."
                            logger.info(
                                "DesktopSession act stopped: line={!r} -> {}",
                                cmd.raw,
                                msg,
                            )
                            return self._summarize_partial(done_steps, msg)

                    verdict = await self._evaluate_safety(
                        cmd,
                        resolved,
                        mode=mode,
                        confirmed_by_user=confirmed_by_user,
                    )
                    if verdict.status == "deny":
                        msg = f"denied: {verdict.reason}"
                        await emit_desktop_overlay(
                            "key",
                            combo="DENY",
                            label=verdict.reason[:64],
                            duration_ms=2200,
                            space="physical",
                        )
                        logger.info(
                            "DesktopSession gate deny ({}): line={!r} -> {}",
                            verdict.tier,
                            cmd.raw,
                            msg,
                        )
                        return self._summarize_partial(done_steps, msg)
                    if verdict.status == "confirm":
                        msg = (
                            f"confirmation_required: {verdict.reason}. "
                            "Ask the user out loud to confirm before calling again with confirmed_by_user=True."
                        )
                        await emit_desktop_overlay(
                            "key",
                            combo="ASK",
                            label=f"Confirm: {cmd.raw[:60]}",
                            duration_ms=2600,
                            space="physical",
                        )
                        logger.info(
                            "DesktopSession gate confirm ({}): line={!r}",
                            verdict.tier,
                            cmd.raw,
                        )
                        return self._summarize_partial(done_steps, msg)

                    step_out = await self._run_single(
                        cmd,
                        resolved,
                        resolved_to,
                        already_focused=reused_focus,
                    )
                    done_steps.append(step_out)

                    if cmd.verb == "click" and cmd.target and resolved is not None:
                        focused_target = (cmd.target, resolved)
                        ui_mutated_since_observe = True
                    elif cmd.verb in {"open", "focus"}:
                        focused_target = None
                        ui_mutated_since_observe = (
                            False  # open/focus already re-observed
                        )
                    elif cmd.verb in {"double", "right", "drag", "scroll"}:
                        focused_target = None
                        ui_mutated_since_observe = True
                    elif cmd.verb == "press":
                        combo_low = (cmd.combo or "").strip().lower()
                        if combo_low in {"ctrl+a", "cmd+a", "backspace", "delete"}:
                            # Keep focused_target alive across select-all / backspace!
                            pass
                        else:
                            focused_target = None
                            if combo_low in {"enter", "return", "escape", "esc", "tab"}:
                                ui_mutated_since_observe = True

                if ui_mutated_since_observe and self.store.latest_table is not None:
                    self.store.latest_table.captured_at = 0.0

                tail = ""
                if observe_after:
                    frame, table = await self.driver.observe(
                        self.store,
                        app=self._active_app_hint,
                        full_desktop_frame=not bool(self._active_app_hint),
                        include_screenshot=False,
                    )
                    if table is not None:
                        tail = "\n" + self._format_observation_text(frame, table)

                total_ms = (time.perf_counter() - t_batch) * 1000.0
                summary = "; ".join(done_steps) + f" ({total_ms:.0f}ms)" + tail
                logger.info("DesktopSession act ok: {}", summary[:220])
                return summary
            except DesktopUnavailableError as exc:
                return f"desktop_unavailable: {exc}"
            except Exception as exc:
                logger.warning("DesktopSession execution error: {}", exc)
                return self._summarize_partial(done_steps, f"error: {exc}")

    async def _resolve_cmd_endpoint(
        self,
        target: str | None,
        coords: tuple[int, int] | None,
        *,
        app: str | None = None,
    ) -> ResolvedTarget | None:
        if coords is not None:
            await self._ensure_table_for_app(app)
            frame = self.store.latest_frame
            region = (
                frame.region
                if frame is not None
                else (
                    self.store.latest_table.region
                    if self.store.latest_table is not None
                    else None
                )
            )
            if region is None:
                await self.driver.observe(
                    self.store,
                    app=self._active_app_hint,
                    full_desktop_frame=not bool(self._active_app_hint),
                    include_screenshot=True,
                )
                region = (
                    self.store.latest_frame.region if self.store.latest_frame else None
                )
            if region is None:
                return None
            px, py = region.norm1000_to_phys(*coords)
            return ResolvedTarget(
                phys_x=px,
                phys_y=py,
                label=f"@{coords[0]},{coords[1]}",
                via="grid",
                elapsed_ms=0.0,
                element=None,
            )
        if target:
            return await self._resolve_target_smart(target, app=app)
        return None

    def _summarize_partial(self, done_steps: list[str], terminal: str) -> str:
        if not done_steps:
            return terminal
        return f"completed [{'; '.join(done_steps)}]; stopped -> {terminal}"

    async def _run_single(
        self,
        cmd: DesktopCommand,
        resolved: ResolvedTarget | None,
        resolved_to: ResolvedTarget | None = None,
        *,
        already_focused: bool = False,
    ) -> str:
        if cmd.verb == "wait":
            await asyncio.sleep(cmd.wait_ms / 1000.0)
            return f"ok: waited {cmd.wait_ms}ms"

        if cmd.verb == "open":
            assert cmd.target is not None
            win = await self.driver.launch_or_focus(cmd.target)
            self._active_app_hint = win.app_name or cmd.target
            await self.driver.observe(
                self.store,
                window_id=win.window_id,
                full_desktop_frame=False,
                include_screenshot=True,
            )
            count = len(self.store.latest_table) if self.store.latest_table else 0
            return f"ok: opened {cmd.target} ({win.app_name}, {count} controls)"

        if cmd.verb == "focus":
            assert cmd.target is not None
            win = await self.driver.find_window(cmd.target, include_minimized=True)
            if win is None:
                raise RuntimeError(f"Window '{cmd.target}' not found")
            win = await self.driver.bring_to_front(win)
            self._active_app_hint = win.app_name or cmd.target
            await self.driver.observe(
                self.store,
                window_id=win.window_id,
                full_desktop_frame=False,
                include_screenshot=True,
            )
            return f"ok: focused {win.app_name} ({win.title})"

        if cmd.verb == "drag":
            assert resolved is not None and resolved_to is not None
            return await self.driver.drag_phys_points(
                resolved.phys_x,
                resolved.phys_y,
                resolved_to.phys_x,
                resolved_to.phys_y,
                label=f"{resolved.label} -> {resolved_to.label}",
            )

        if cmd.verb == "hover":
            assert resolved is not None
            if resolved.element is not None:
                out = await self.driver.hover_element(resolved.element)
            else:
                out = await self.driver.hover_phys_point(
                    resolved.phys_x,
                    resolved.phys_y,
                    label=f"{resolved.label} [{resolved.via}]",
                    bounds={
                        "x": float(resolved.phys_x - 14),
                        "y": float(resolved.phys_y - 14),
                        "width": 28.0,
                        "height": 28.0,
                    },
                )
            return f"{out} [{resolved.via}]"

        if cmd.verb in {"click", "double", "right"}:
            assert resolved is not None
            count = 2 if cmd.verb == "double" else 1
            button = "right" if cmd.verb == "right" else "left"
            if resolved.element is not None:
                out = await self.driver.click_element(
                    resolved.element, count=count, button=button
                )
            else:
                if self._active_app_hint:
                    win = await self.driver.find_window(self._active_app_hint)
                    if win is not None:
                        await self.driver.bring_to_front(win)
                out = await self.driver.click_phys_point(
                    resolved.phys_x,
                    resolved.phys_y,
                    count=count,
                    button=button,
                    label=f"{resolved.label} [{resolved.via}]",
                    bounds={
                        "x": float(resolved.phys_x - 14),
                        "y": float(resolved.phys_y - 14),
                        "width": 28.0,
                        "height": 28.0,
                    },
                )
            return f"{out} [{resolved.via}]"

        if cmd.verb == "type":
            assert cmd.text is not None
            if resolved is not None and resolved.element is not None:
                kw: dict[str, Any] = {"element": resolved.element}
                if already_focused:
                    kw["already_focused"] = True
                return await self.driver.type_text(cmd.text, **kw)
            if resolved is not None:
                if not already_focused:
                    await self.driver.click_phys_point(resolved.phys_x, resolved.phys_y)
                    await asyncio.sleep(0.05)
                return await self.driver.type_text(cmd.text, clear_first=True)
            return await self.driver.type_text(cmd.text)

        if cmd.verb == "press":
            assert cmd.combo is not None
            win = (
                await self.driver.find_window(self._active_app_hint)
                if self._active_app_hint
                else None
            )
            return await self.driver.press_combo(cmd.combo, win=win)

        if cmd.verb == "scroll":
            pt = (resolved.phys_x, resolved.phys_y) if resolved is not None else None
            win = (
                await self.driver.find_window(self._active_app_hint)
                if (pt is None and self._active_app_hint)
                else None
            )
            return await self.driver.scroll(
                cmd.direction, cmd.amount, point=pt, win=win
            )

        raise ValueError(f"Unhandled verb '{cmd.verb}'")
