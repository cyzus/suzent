"""Bridge plugins/desktop actions and accessibility snapshots to Suzent's CUA overlay.

Caches element metadata (bounds, role, accessible name, secure state) from
``snapshot``, ``find``, and ``get`` envelopes so subsequent ref actions can
highlight target bounds, animate pointer travel, and redact password fields.
When a snapshot was captured without ``--include-bounds`` and the Electron
desktop shell is actively connected, resolves missing ref bounds best-effort via
``agent-desktop get <ref> --property bounds`` with a sub-second budget.
"""

from __future__ import annotations

import json
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from suzent.tools.desktop_overlay import (
    OverlayKind,
    desktop_overlay_connected,
    emit_desktop_overlay,
    normalize_bounds,
)

from .catalog import DesktopOptions

RunCliFn = Callable[..., Awaitable[tuple[int, str, str]]]

_MAX_CACHED_REFS = 1024
_LIVE_BOUNDS_TIMEOUT_S = 0.75


@dataclass
class RefMeta:
    bounds: dict[str, float] | None = None
    role: str | None = None
    name: str | None = None
    description: str | None = None
    native_id: str | None = None
    secure: bool = False
    states_known: bool = False

    def display_label(self, ref_id: str) -> str:
        short_ref = ref_id.split(":", 1)[-1] if ":" in ref_id else ref_id
        if self.name:
            compact = " ".join(self.name.split())
            if len(compact) > 34:
                compact = f"{compact[:33]}…"
            return f"@{short_ref} {compact}"
        if self.role:
            return f"@{short_ref} <{self.role}>"
        return f"@{short_ref}"

    def field_hint(self) -> str | None:
        parts = [
            item
            for item in (self.role, self.name, self.description, self.native_id)
            if item
        ]
        return " ".join(parts) if parts else None


class DesktopRefTracker:
    """Bounded LRU cache of observed ref metadata keyed by ``(session, ref_id)``."""

    def __init__(self, max_entries: int = _MAX_CACHED_REFS) -> None:
        self._max_entries = max_entries
        self._entries: OrderedDict[tuple[str, str], RefMeta] = OrderedDict()

    def clear(self) -> None:
        self._entries.clear()

    def get(self, ref_id: str | None, *, session: str | None = None) -> RefMeta | None:
        if not ref_id:
            return None
        key = (session or "", ref_id)
        entry = self._entries.get(key)
        if entry is not None:
            self._entries.move_to_end(key)
        return entry

    def put(
        self,
        ref_id: str,
        meta: RefMeta,
        *,
        session: str | None = None,
    ) -> RefMeta:
        key = (session or "", ref_id)
        existing = self._entries.get(key)
        if existing is not None:
            merged = RefMeta(
                bounds=meta.bounds if meta.bounds is not None else existing.bounds,
                role=meta.role or existing.role,
                name=meta.name or existing.name,
                description=meta.description or existing.description,
                native_id=meta.native_id or existing.native_id,
                secure=meta.secure or existing.secure,
                states_known=meta.states_known or existing.states_known,
            )
            self._entries[key] = merged
            self._entries.move_to_end(key)
        else:
            self._entries[key] = meta
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)
        return self._entries[key]

    def observe_envelope(
        self,
        envelope: dict[str, Any],
        *,
        session: str | None = None,
    ) -> None:
        """Index any ref metadata present in a successful CLI JSON envelope."""
        if not isinstance(envelope, dict) or envelope.get("ok") is not True:
            return
        data = envelope.get("data")
        if not isinstance(data, dict):
            return

        tree = data.get("tree")
        if isinstance(tree, dict):
            self._walk_node(tree, session=session)

        matches = data.get("matches")
        if isinstance(matches, list):
            for item in matches:
                if isinstance(item, dict):
                    self._record_node(item, session=session)

        results = data.get("results")
        if isinstance(results, list):
            for sub in results:
                if isinstance(sub, dict):
                    self.observe_envelope(sub, session=session)

        prop = data.get("property")
        ref = data.get("ref")
        if isinstance(prop, str) and isinstance(ref, str) and ref.startswith("@"):
            val = data.get("value")
            if prop == "bounds":
                bounds = normalize_bounds(val)
                if bounds is not None:
                    self.put(ref, RefMeta(bounds=bounds), session=session)
            elif prop == "states" and isinstance(val, list):
                self.put(
                    ref,
                    RefMeta(secure="secure" in val, states_known=True),
                    session=session,
                )
            elif prop == "role" and isinstance(val, str):
                role_secure = val.lower() in {
                    "password",
                    "passwordtext",
                    "securetextfield",
                }
                self.put(
                    ref,
                    RefMeta(role=val, secure=role_secure),
                    session=session,
                )
            elif prop in {"title", "text"} and isinstance(val, str) and val:
                self.put(ref, RefMeta(name=val), session=session)

    def _walk_node(self, node: dict[str, Any], *, session: str | None) -> None:
        self._record_node(node, session=session)
        children = node.get("children")
        if isinstance(children, list):
            for child in children:
                if isinstance(child, dict):
                    self._walk_node(child, session=session)

    def _record_node(self, node: dict[str, Any], *, session: str | None) -> None:
        ref_id = node.get("ref_id")
        if not isinstance(ref_id, str) or not ref_id.startswith("@"):
            return
        role = node.get("role") if isinstance(node.get("role"), str) else None
        name = node.get("name") if isinstance(node.get("name"), str) else None
        description = (
            node.get("description")
            if isinstance(node.get("description"), str)
            else None
        )
        native_val: str | None = None
        native = node.get("native_id")
        if isinstance(native, dict) and isinstance(native.get("value"), str):
            native_val = native["value"]
        elif isinstance(native, str):
            native_val = native

        states = node.get("states") if isinstance(node.get("states"), list) else []
        role_lower = (role or "").lower()
        secure = "secure" in states or role_lower in {
            "password",
            "passwordtext",
            "securetextfield",
        }
        bounds = normalize_bounds(node.get("bounds"))
        self.put(
            ref_id,
            RefMeta(
                bounds=bounds,
                role=role,
                name=name,
                description=description,
                native_id=native_val,
                secure=secure,
                states_known=True,
            ),
            session=session,
        )


ref_tracker = DesktopRefTracker()


def _parse_xy(xy: str | None) -> tuple[float, float] | None:
    if not xy or "," not in xy:
        return None
    left, right = xy.split(",", 1)
    try:
        return float(left.strip()), float(right.strip())
    except ValueError:
        return None


def _wheel_direction(dx: float | None, dy: float | None) -> str:
    vx = dx or 0.0
    vy = dy or 0.0
    if abs(vx) > abs(vy):
        return "right" if vx > 0 else "left"
    return "up" if vy < 0 else "down"


async def _ensure_ref_bounds(
    ref_id: str | None,
    *,
    session: str | None,
    binary: str,
    run_cli_fn: RunCliFn,
    parse_envelope_fn: Callable[[str], dict[str, Any]],
    require_security: bool = False,
) -> RefMeta | None:
    if not ref_id:
        return None
    cached = ref_tracker.get(ref_id, session=session)
    has_bounds = cached is not None and cached.bounds is not None
    has_security = cached is not None and cached.states_known
    if has_bounds and (not require_security or has_security):
        return cached

    argv: list[str] = []
    if session:
        argv.extend(["--session", session])

    if require_security and not has_security:
        props = (
            ("states", "role", "title")
            if has_bounds
            else ("bounds", "states", "role", "title")
        )
        batch_entries = [
            {"command": "get", "args": {"ref_id": ref_id, "property": prop}}
            for prop in props
        ]
        argv.extend(["batch", json.dumps(batch_entries)])
    else:
        argv.extend(["get", ref_id, "--property", "bounds"])

    try:
        _code, stdout, _stderr = await run_cli_fn(
            binary, argv, timeout=_LIVE_BOUNDS_TIMEOUT_S
        )
        envelope = parse_envelope_fn(stdout)
        ref_tracker.observe_envelope(envelope, session=session)
    except Exception:
        pass
    return ref_tracker.get(ref_id, session=session)


def _short_ref_label(ref_id: str | None, meta: RefMeta | None) -> str | None:
    if not ref_id:
        return None
    if meta is not None:
        return meta.display_label(ref_id)
    short = ref_id.split(":", 1)[-1] if ":" in ref_id else ref_id
    return f"@{short}"


async def present_desktop_action(
    command: str,
    options: DesktopOptions | None,
    *,
    session: str | None,
    binary: str,
    run_cli_fn: RunCliFn,
    parse_envelope_fn: Callable[[str], dict[str, Any]],
) -> bool:
    """Emit a visual CUA overlay event for an interactive desktop tool call.

    Strictly a 0 ms no-op whenever the Electron desktop shell is not connected.
    Never raises or blocks tool execution.
    """
    if not desktop_overlay_connected():
        return False

    opts = options or DesktopOptions()
    try:
        if command == "batch":
            return await _present_batch(
                opts.entries or [],
                session=session,
                binary=binary,
                run_cli_fn=run_cli_fn,
                parse_envelope_fn=parse_envelope_fn,
            )
        return await _present_single(
            command,
            opts,
            session=session,
            binary=binary,
            run_cli_fn=run_cli_fn,
            parse_envelope_fn=parse_envelope_fn,
        )
    except Exception:
        return False


async def _present_batch(
    entries: list[dict[str, Any]],
    *,
    session: str | None,
    binary: str,
    run_cli_fn: RunCliFn,
    parse_envelope_fn: Callable[[str], dict[str, Any]],
) -> bool:
    emitted_count = 0
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        cmd = str(entry.get("command") or "").strip()
        args = entry.get("args") if isinstance(entry.get("args"), dict) else {}
        entry_session = (
            entry.get("session") if isinstance(entry.get("session"), str) else session
        )
        synth = _options_from_batch_args(args)
        ok = await _present_single(
            cmd,
            synth,
            session=entry_session,
            binary=binary,
            run_cli_fn=run_cli_fn,
            parse_envelope_fn=parse_envelope_fn,
        )
        if ok:
            emitted_count += 1
            if emitted_count >= 4:
                break
    return emitted_count > 0


def _options_from_batch_args(args: dict[str, Any]) -> DesktopOptions:
    mapped: dict[str, Any] = {}
    ref_val = args.get("ref_id") or args.get("ref")
    if isinstance(ref_val, str):
        mapped["ref"] = ref_val
    for src, dst in (
        ("from", "from_ref"),
        ("from_ref", "from_ref"),
        ("to", "to_ref"),
        ("to_ref", "to_ref"),
        ("from_xy", "from_xy"),
        ("to_xy", "to_xy"),
        ("xy", "xy"),
        ("text", "text"),
        ("value", "value"),
        ("combo", "combo"),
        ("app", "app"),
        ("direction", "direction"),
        ("button", "button"),
        ("count", "count"),
        ("x", "x"),
        ("y", "y"),
        ("dx", "dx"),
        ("dy", "dy"),
        ("duration", "duration_ms"),
        ("duration_ms", "duration_ms"),
    ):
        if src in args and args[src] is not None:
            mapped[dst] = args[src]
    try:
        return DesktopOptions.model_validate(mapped)
    except Exception:
        return DesktopOptions()


async def _present_single(
    command: str,
    opts: DesktopOptions,
    *,
    session: str | None,
    binary: str,
    run_cli_fn: RunCliFn,
    parse_envelope_fn: Callable[[str], dict[str, Any]],
) -> bool:
    match command:
        case (
            "click"
            | "double-click"
            | "triple-click"
            | "right-click"
            | "toggle"
            | "check"
            | "uncheck"
            | "expand"
            | "collapse"
            | "select"
        ):
            meta = await _ensure_ref_bounds(
                opts.ref,
                session=session,
                binary=binary,
                run_cli_fn=run_cli_fn,
                parse_envelope_fn=parse_envelope_fn,
            )
            kind: OverlayKind = "click"
            count: int | None = None
            if command in {"double-click", "triple-click"}:
                kind = "double_click"
                count = 3 if command == "triple-click" else 2
            elif command == "right-click":
                kind = "right_click"
            label = _short_ref_label(opts.ref, meta)
            if command == "select" and opts.value:
                label = f"{label} → {opts.value}" if label else opts.value
            return await emit_desktop_overlay(
                kind,
                bounds=meta.bounds if meta else None,
                label=label,
                count=count,
            )

        case "mouse-click":
            pt = _parse_xy(opts.xy)
            if pt is None:
                return False
            return await emit_desktop_overlay(
                "click",
                x=pt[0],
                y=pt[1],
                button=opts.button,
                count=opts.count,
            )

        case "hover" | "focus" | "mouse-move":
            pt = _parse_xy(opts.xy)
            meta = (
                await _ensure_ref_bounds(
                    opts.ref,
                    session=session,
                    binary=binary,
                    run_cli_fn=run_cli_fn,
                    parse_envelope_fn=parse_envelope_fn,
                )
                if opts.ref
                else None
            )
            return await emit_desktop_overlay(
                "move",
                x=pt[0] if pt else None,
                y=pt[1] if pt else None,
                bounds=meta.bounds if meta else None,
                label=_short_ref_label(opts.ref, meta),
            )

        case "type" | "set-value" | "clear":
            is_secret_candidate = command in {"type", "set-value"}
            meta = await _ensure_ref_bounds(
                opts.ref,
                session=session,
                binary=binary,
                run_cli_fn=run_cli_fn,
                parse_envelope_fn=parse_envelope_fn,
                require_security=is_secret_candidate,
            )
            raw_text = (
                "[CLEAR]"
                if command == "clear"
                else (opts.text if command == "type" else opts.value)
            )
            # Fail closed when typing into an evicted/unobserved ref whose
            # security state could not be verified as non-secure.
            secure = bool(
                is_secret_candidate
                and (meta is None or not meta.states_known or meta.secure)
            )
            return await emit_desktop_overlay(
                "type",
                bounds=meta.bounds if meta else None,
                label=_short_ref_label(opts.ref, meta),
                text=raw_text,
                field_hint=meta.field_hint() if meta else None,
                secure=secure,
            )

        case "press":
            return await emit_desktop_overlay(
                "key",
                combo=opts.combo,
                label=opts.app or opts.window_id,
            )

        case "scroll" | "scroll-to":
            meta = await _ensure_ref_bounds(
                opts.ref,
                session=session,
                binary=binary,
                run_cli_fn=run_cli_fn,
                parse_envelope_fn=parse_envelope_fn,
            )
            return await emit_desktop_overlay(
                "scroll",
                bounds=meta.bounds if meta else None,
                direction=opts.direction or "down",
                label=_short_ref_label(opts.ref, meta),
            )

        case "mouse-wheel":
            if opts.x is None or opts.y is None:
                return False
            return await emit_desktop_overlay(
                "scroll",
                x=opts.x,
                y=opts.y,
                direction=_wheel_direction(opts.dx, opts.dy),
            )

        case "drag":
            from_pt = _parse_xy(opts.from_xy)
            to_pt = _parse_xy(opts.to_xy)
            from_meta = (
                await _ensure_ref_bounds(
                    opts.from_ref,
                    session=session,
                    binary=binary,
                    run_cli_fn=run_cli_fn,
                    parse_envelope_fn=parse_envelope_fn,
                )
                if opts.from_ref
                else None
            )
            to_meta = (
                await _ensure_ref_bounds(
                    opts.to_ref,
                    session=session,
                    binary=binary,
                    run_cli_fn=run_cli_fn,
                    parse_envelope_fn=parse_envelope_fn,
                )
                if opts.to_ref
                else None
            )
            from_lbl = _short_ref_label(opts.from_ref, from_meta)
            to_lbl = _short_ref_label(opts.to_ref, to_meta)
            label = (
                f"{from_lbl} → {to_lbl}"
                if (from_lbl and to_lbl)
                else (to_lbl or from_lbl)
            )
            return await emit_desktop_overlay(
                "drag",
                from_x=from_pt[0] if from_pt else None,
                from_y=from_pt[1] if from_pt else None,
                x=to_pt[0] if to_pt else None,
                y=to_pt[1] if to_pt else None,
                from_bounds=from_meta.bounds if from_meta else None,
                bounds=to_meta.bounds if to_meta else None,
                label=label,
                duration_ms=opts.duration_ms,
            )

        case _:
            return False
