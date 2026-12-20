"""Same-origin frame geometry and Freefall-style projected accessibility element tables.

Every ``ElementTable`` belongs to a specific ``CaptureRegion`` (physical screen rectangle
``[x, y, width, height]`` and downscaled screenshot ``[image_width, image_height]``).
Each visible accessibility node is projected onto the ``0..1000`` normalized grid of that
exact capture (`@cx,cy`), while retaining its window-clamped physical screen rectangle
for zero-drift execution.
"""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Callable
import re
import time
import unicodedata
from dataclasses import dataclass, field

MAX_TABLE_ELEMENTS = 260
PROMPT_LABEL_CHARS = 64
THUMB_WIDTH = 96
THUMB_HEIGHT = 60

_WIDE_ROW_ROLES: frozenset[str] = frozenset(
    {"group", "row", "listitem", "treeitem", "dataitem"}
)
_BROWSER_APP_TOKENS: frozenset[str] = frozenset(
    {
        "msedge",
        "microsoft edge",
        "chrome",
        "google chrome",
        "firefox",
        "mozilla firefox",
        "brave",
        "arc",
        "safari",
        "vivaldi",
        "opera",
        "chromium",
    }
)


def is_browser_app_name(app_name: str | None) -> bool:
    """Return True when ``app_name`` identifies a desktop web browser."""
    if not app_name:
        return False
    stem = app_name.strip().lower()
    if stem.endswith(".exe") or stem.endswith(".app"):
        stem = stem.rsplit(".", 1)[0]
    return stem in _BROWSER_APP_TOKENS or any(
        tok in stem
        for tok in ("msedge", "chrome", "firefox", "safari", "brave", "vivaldi")
    )


# Strip Edge/Chrome tab status & memory telemetry suffixes, e.g.
# "潜影科技-BP.pdf - 睡眠 - 内存使用率 - 374 MB" or "GitHub - Sleeping - Memory usage - 120 MB"
_BROWSER_TAB_TELEMETRY_RE = re.compile(
    r"\s+-\s+(?:(?:已丢弃|睡眠|正在播放音频|已静音|Sleeping|Discarded|Audio playing|Muted)\s+-\s+)?"
    r"(?:内存使用率|Memory usage)\s+-\s+[\d.,]+\s*[KMG]B.*$",
    re.IGNORECASE,
)


def clean_ui_text(value: str | None, *, max_chars: int = 200) -> str:
    """Collapse whitespace, strip invisible format chars, and trim browser tab memory suffixes."""
    if not value:
        return ""
    if not value.isprintable():
        chars: list[str] = []
        for ch in value:
            if ch.isprintable():
                chars.append(ch)
            elif unicodedata.category(ch) != "Cf":
                chars.append(" ")
        value = "".join(chars)
    cleaned = " ".join(value.split())
    cleaned = _BROWSER_TAB_TELEMETRY_RE.sub("", cleaned).strip()
    return cleaned[:max_chars]


def quote_label(text: str) -> str:
    escaped = (
        text.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\t", "\\t")
    )
    return f'"{escaped}"'


def normalize_role(role: str | None) -> str:
    raw = clean_ui_text(role, max_chars=48)
    if raw.startswith("AX") and len(raw) > 2:
        raw = raw[2:]
    low = raw.lower()
    aliases = {
        "edit": "textfield",
        "text": "statictext",
        "hyperlink": "link",
        "listitem": "row",
        "dataitem": "cell",
        "tabitem": "tab",
        "radiobutton": "radio",
        "splitbutton": "button",
    }
    return aliases.get(low, low or "element")


@dataclass(frozen=True)
class CaptureRegion:
    """Physical screen rectangle covered by a captured screenshot."""

    x: float
    y: float
    width: float
    height: float
    image_width: int
    image_height: int
    scale_factor: float = 1.0

    def clamp_phys_rect(
        self, rx: float, ry: float, rw: float, rh: float, *, inset: float = 2.0
    ) -> tuple[float, float, float, float] | None:
        """Intersect an element's physical rect with this capture region.

        Prevents overflowing CSS/Electron boxes from shifting click centers outside
        the visible window or monitor.
        """
        if rw <= 0 or rh <= 0 or self.width <= 0 or self.height <= 0:
            return None
        x1 = max(rx, self.x + inset)
        y1 = max(ry, self.y + inset)
        x2 = min(rx + rw, self.x + self.width - inset)
        y2 = min(ry + rh, self.y + self.height - inset)
        if x2 <= x1 or y2 <= y1:
            return None
        return (x1, y1, x2 - x1, y2 - y1)

    def phys_to_norm1000(self, px: float, py: float) -> tuple[int, int] | None:
        """Project a physical screen point onto this capture's 0..1000 grid."""
        if self.width <= 0 or self.height <= 0:
            return None
        if not (
            self.x <= px <= self.x + self.width and self.y <= py <= self.y + self.height
        ):
            return None
        nx = round((px - self.x) * 1000.0 / self.width)
        ny = round((py - self.y) * 1000.0 / self.height)
        return (max(0, min(1000, nx)), max(0, min(1000, ny)))

    def norm1000_to_phys(self, nx: float, ny: float) -> tuple[int, int]:
        """Map a 0..1000 grid point on this capture back to physical screen pixels."""
        clamped_x = max(0.0, min(1000.0, float(nx)))
        clamped_y = max(0.0, min(1000.0, float(ny)))
        px = round(self.x + (clamped_x / 1000.0) * self.width)
        py = round(self.y + (clamped_y / 1000.0) * self.height)
        return (px, py)


@dataclass(frozen=True)
class DesktopFrame:
    """A co-captured JPEG frame, its exact physical region, and downsampled luma thumb."""

    seq: int
    jpeg: bytes
    region: CaptureRegion
    captured_at: float
    thumb_luma: bytes = b""
    window_pid: int | None = None
    window_id: int | None = None
    app_name: str = ""
    window_title: str = ""
    capture_id: str | None = None


def frame_change_mad(prev: DesktopFrame | None, cur: DesktopFrame) -> float:
    """Mean absolute luma difference (0..255) on 96x60 thumbnails; 255.0 on first frame."""
    if prev is None or not prev.thumb_luma or not cur.thumb_luma:
        return 255.0
    if len(prev.thumb_luma) != len(cur.thumb_luma):
        return 255.0
    if (prev.region.width, prev.region.height) != (cur.region.width, cur.region.height):
        return 255.0
    total = sum(abs(a - b) for a, b in zip(prev.thumb_luma, cur.thumb_luma))
    return total / len(cur.thumb_luma)


def frame_change_region(
    prev: DesktopFrame | None,
    cur: DesktopFrame,
    *,
    global_threshold: float = 0.35,
    tile_threshold: float = 3.2,
) -> tuple[bool, float, tuple[int, int, int, int] | None]:
    """Detect visual updates and estimate the changed 0..1000 bounding box on 96x60 luma.

    Returns ``(changed, changed_fraction, norm_bbox)`` where ``norm_bbox`` is
    ``(x0, y0, x1, y1)`` in ``0..1000`` normalized coordinates when tile luma is available.
    """
    if prev is None:
        return True, 1.0, (0, 0, 1000, 1000)
    window_changed = (
        prev.window_id != cur.window_id or prev.window_title != cur.window_title
    )
    expected_len = THUMB_WIDTH * THUMB_HEIGHT
    if len(prev.thumb_luma) != expected_len or len(cur.thumb_luma) != expected_len:
        mad = frame_change_mad(prev, cur)
        changed = window_changed or mad > 0.0
        return (
            changed,
            1.0 if changed else 0.0,
            (0, 0, 1000, 1000) if changed else None,
        )
    if (prev.region.width, prev.region.height) != (cur.region.width, cur.region.height):
        return True, 1.0, (0, 0, 1000, 1000)

    tile_w = 12  # 8 columns
    tile_h = 12  # 5 rows (40 tiles)
    tile_area = tile_w * tile_h
    cols = THUMB_WIDTH // tile_w
    rows = THUMB_HEIGHT // tile_h
    p_buf = prev.thumb_luma
    c_buf = cur.thumb_luma

    changed_tiles = 0
    min_col, min_row = cols, rows
    max_col, max_row = -1, -1
    for r_idx, ty in enumerate(range(0, THUMB_HEIGHT, tile_h)):
        for c_idx, tx in enumerate(range(0, THUMB_WIDTH, tile_w)):
            tile_diff = 0
            for dy in range(tile_h):
                row_off = (ty + dy) * THUMB_WIDTH + tx
                for dx in range(tile_w):
                    idx = row_off + dx
                    tile_diff += abs(p_buf[idx] - c_buf[idx])
            if (tile_diff / tile_area) >= tile_threshold:
                changed_tiles += 1
                if c_idx < min_col:
                    min_col = c_idx
                if c_idx > max_col:
                    max_col = c_idx
                if r_idx < min_row:
                    min_row = r_idx
                if r_idx > max_row:
                    max_row = r_idx

    mad = frame_change_mad(prev, cur)
    if changed_tiles > 0:
        total_tiles = max(1, cols * rows)
        frac = changed_tiles / total_tiles
        bbox = (
            round(min_col * 1000 / cols),
            round(min_row * 1000 / rows),
            round((max_col + 1) * 1000 / cols),
            round((max_row + 1) * 1000 / rows),
        )
        return True, frac, bbox
    if window_changed or mad >= global_threshold:
        return True, min(1.0, max(0.05, mad / 16.0)), (0, 0, 1000, 1000)
    return False, 0.0, None


def frame_has_visual_change(
    prev: DesktopFrame | None,
    cur: DesktopFrame,
    *,
    global_threshold: float = 0.35,
    tile_threshold: float = 3.2,
) -> bool:
    """Detect whole-screen OR sub-window visual updates (8x5 local tile grid on 96x60 luma).

    A single window/tab/playlist change inside a 2880x1800 full-desktop capture often
    produces global MAD < 1.5 across all 5,760 pixels while changing 1-4 local tiles by > 10.
    """
    changed, _frac, _bbox = frame_change_region(
        prev,
        cur,
        global_threshold=global_threshold,
        tile_threshold=tile_threshold,
    )
    return changed


def frame_has_major_layout_shift(
    prev: DesktopFrame | None,
    cur: DesktopFrame | None,
    *,
    tile_threshold: float = 22.0,
    min_changed_fraction: float = 0.35,
) -> bool:
    """Return True when a screen transition or dialog replaced >=35% of the viewport.

    Local state toggles (a card popping up 15px, a checkbox ticking, or a subtle background
    shader animation) stay well below this threshold so pre-grounded batch targets remain valid.
    """
    if prev is None or cur is None:
        return True
    if prev.window_id != cur.window_id:
        return True
    if (
        prev.region.x,
        prev.region.y,
        prev.region.width,
        prev.region.height,
    ) != (
        cur.region.x,
        cur.region.y,
        cur.region.width,
        cur.region.height,
    ):
        return True
    changed, frac, _bbox = frame_change_region(
        prev,
        cur,
        global_threshold=18.0,
        tile_threshold=tile_threshold,
    )
    return bool(changed and frac >= min_changed_fraction)


def element_table_signature(
    table: ElementTable | None, *, limit: int = 120
) -> tuple[object, ...] | None:
    """Compact structural & value fingerprint for detecting subtle AX UI state changes."""
    if table is None:
        return None
    items = tuple(
        (
            el.role,
            el.label,
            "" if el.is_password else el.value,
            el.enabled,
            el.norm_center,
        )
        for el in table.reading_order()[:limit]
    )
    return (table.window_id, table.window_title, len(table), items)


@dataclass(frozen=True)
class TrackedElement:
    """One visible accessibility element projected onto a CaptureRegion."""

    num: int
    token: str | None
    pid: int
    window_id: int
    snapshot_id: str | None
    role: str
    label: str
    value: str
    actions: tuple[str, ...]
    is_password: bool
    in_web_content: bool
    enabled: bool
    phys_rect: tuple[float, float, float, float]
    norm_center: tuple[int, int]
    depth: int = 0

    def bounds_dict(self) -> dict[str, float]:
        rx, ry, rw, rh = self.phys_rect
        return {"x": rx, "y": ry, "width": rw, "height": rh}

    def click_phys_point(self) -> tuple[int, int]:
        """Compute an occlusion-safe physical click point inside ``phys_rect``.

        Wide multi-column table rows (>500 px) place secondary navigation links
        (e.g. Artist / Album hyperlinks) in the horizontal middle; aiming ~16-22%
        from the left edge lands squarely on the primary title / track column.
        """
        rx, ry, rw, rh = self.phys_rect
        if self.role in _WIDE_ROW_ROLES and rw > 500.0:
            cx = round(rx + min(200.0, rw * 0.18))
        else:
            cx = round(rx + rw / 2.0)
        cy = round(ry + rh / 2.0)
        return (cx, cy)

    def describe(self) -> str:
        if self.label:
            return f"{self.role} {quote_label(self.label[:PROMPT_LABEL_CHARS])}"
        if self.value:
            return f"{self.role} = {quote_label(self.value[:PROMPT_LABEL_CHARS])}"
        return self.role

    def format_line(self) -> str:
        """Freefall-style compact line: ``#14 button "搜索" @285,316``."""
        parts = [f"#{self.num}", self.role]
        if self.label:
            parts.append(quote_label(self.label[:PROMPT_LABEL_CHARS]))
        if self.value and self.value != self.label and not self.is_password:
            parts.append(f"= {quote_label(self.value[:PROMPT_LABEL_CHARS])}")
        if not self.enabled:
            parts.append("(disabled)")
        if self.is_password:
            parts.append("(password)")
        nx, ny = self.norm_center
        parts.append(f"@{nx},{ny}")
        return " ".join(parts)


@dataclass
class ElementTable:
    """Numbered visible elements (#1..#N) co-registered with a CaptureRegion."""

    snapshot_id: str
    frame_seq: int
    pid: int
    window_id: int
    app_name: str
    window_title: str
    region: CaptureRegion
    elements: dict[int, TrackedElement]
    truncated: bool = False
    captured_at: float = field(default_factory=time.monotonic)

    def get(self, num: int) -> TrackedElement | None:
        return self.elements.get(num)

    def __len__(self) -> int:
        return len(self.elements)

    def reading_order(self) -> list[TrackedElement]:
        """Return elements sorted top-to-bottom, left-to-right (12px row bands)."""
        return sorted(
            self.elements.values(),
            key=lambda e: (round(e.phys_rect[1] / 12.0), e.phys_rect[0], e.num),
        )

    def format_lines(self, *, limit: int = MAX_TABLE_ELEMENTS) -> list[str]:
        return [el.format_line() for el in list(self.elements.values())[:limit]]

    def element_at_phys(self, px: float, py: float) -> TrackedElement | None:
        """Smallest-area tracked element whose physical bounds contain ``(px, py)``."""
        hits: list[tuple[float, int, TrackedElement]] = []
        for el in self.elements.values():
            rx, ry, rw, rh = el.phys_rect
            if rx <= px <= rx + rw and ry <= py <= ry + rh:
                hits.append((rw * rh, -el.depth, el))
        if not hits:
            return None
        hits.sort(key=lambda item: (item[0], item[1]))
        return hits[0][2]


class FrameRing:
    """Lock-free-readable bounded ring buffer of recent ``DesktopFrame`` captures.

    Producers (background ``Screen Watch`` or ``driver.observe``) push frames and wake
    async consumers awaiting a newer frame, while readers call ``newest()`` in O(1)
    without acquiring ``DesktopSession._lock``.
    """

    def __init__(self, *, capacity: int = 8) -> None:
        self.capacity = max(1, int(capacity))
        self._frames: deque[DesktopFrame] = deque(maxlen=self.capacity)
        self._cond: asyncio.Condition | None = None
        self._cond_loop: asyncio.AbstractEventLoop | None = None
        self._notify_tasks: set[asyncio.Task[None]] = set()

    def _get_condition(self) -> asyncio.Condition:
        loop = asyncio.get_running_loop()
        if self._cond is None or self._cond_loop is not loop:
            self._cond = asyncio.Condition()
            self._cond_loop = loop
        return self._cond

    @property
    def seq(self) -> int:
        return self._frames[-1].seq if self._frames else 0

    def push(self, frame: DesktopFrame) -> DesktopFrame:
        self._frames.append(frame)
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        if loop is not None and self._cond is not None and self._cond_loop is loop:
            cond = self._cond

            async def _notify() -> None:
                async with cond:
                    cond.notify_all()

            # The loop holds tasks weakly; keep a reference until the wake-up runs.
            task = loop.create_task(_notify())
            self._notify_tasks.add(task)
            task.add_done_callback(self._notify_tasks.discard)
        return frame

    def newest(
        self,
        *,
        max_age_s: float | None = None,
        captured_after: float | None = None,
        window_id: int | None = None,
    ) -> DesktopFrame | None:
        if not self._frames:
            return None
        now = time.monotonic()
        for frame in reversed(self._frames):
            if captured_after is not None and frame.captured_at < captured_after:
                return None
            if max_age_s is not None and (now - frame.captured_at) > max_age_s:
                return None
            if window_id is not None and frame.window_id not in (None, window_id):
                continue
            return frame
        return None

    async def wait_for(
        self,
        predicate: Callable[[DesktopFrame], bool],
        *,
        timeout_s: float,
    ) -> DesktopFrame | None:
        for frame in reversed(self._frames):
            if predicate(frame):
                return frame
        if timeout_s <= 0:
            return None
        cond = self._get_condition()
        deadline = time.monotonic() + timeout_s
        async with cond:
            while True:
                for frame in reversed(self._frames):
                    if predicate(frame):
                        return frame
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                try:
                    await asyncio.wait_for(cond.wait(), timeout=remaining)
                except TimeoutError:
                    for frame in reversed(self._frames):
                        if predicate(frame):
                            return frame
                    return None

    def clear(self) -> None:
        self._frames.clear()


class ElementStore:
    """In-memory per-session cache holding the newest DesktopFrame, FrameRing, and ElementTable."""

    def __init__(self) -> None:
        self.latest_frame: DesktopFrame | None = None
        self.ring: FrameRing = FrameRing()
        self.latest_table: ElementTable | None = None
        # Snapshot whose ``#N`` numbering was most recently returned to the caller.
        # Internal mid-turn refreshes update ``latest_table`` without overwriting
        # ``exposed_table`` so ``#N`` references remain bound to the snapshot the
        # caller actually saw and are revalidated by element identity.
        self.exposed_table: ElementTable | None = None
        self._tables_by_window: dict[tuple[int, int], ElementTable] = {}
        self.frame_seq: int = 0

    def next_seq(self) -> int:
        self.frame_seq += 1
        return self.frame_seq

    def update(
        self,
        *,
        frame: DesktopFrame | None = None,
        table: ElementTable | None = None,
    ) -> None:
        if frame is not None:
            self.latest_frame = frame
            self.ring.push(frame)
        elif (
            table is not None
            and self.latest_frame is not None
            and self.latest_frame.seq != table.frame_seq
        ):
            # A table-only refresh (include_screenshot=False) supersedes any older
            # pre-mutation screenshot so vision grounding never pairs a fresh table
            # with a stale frame from an earlier UI state.
            self.latest_frame = None
        if table is not None:
            self.latest_table = table
            if self.exposed_table is None:
                self.exposed_table = table
            self._tables_by_window[(table.pid, table.window_id)] = table
            if len(self._tables_by_window) > 16:
                oldest = next(iter(self._tables_by_window))
                self._tables_by_window.pop(oldest, None)

    def mark_exposed(
        self, table: ElementTable | None = None, *, limit: int | None = None
    ) -> None:
        """Record ``table`` (sliced to the ``limit`` entries actually shown) as exposed to the caller."""
        chosen = table if table is not None else self.latest_table
        if chosen is None:
            return
        if limit is not None and len(chosen.elements) > limit:
            shown = list(chosen.elements.values())[: max(0, limit)]
            self.exposed_table = ElementTable(
                snapshot_id=chosen.snapshot_id,
                frame_seq=chosen.frame_seq,
                pid=chosen.pid,
                window_id=chosen.window_id,
                app_name=chosen.app_name,
                window_title=chosen.window_title,
                region=chosen.region,
                elements={el.num: el for el in shown},
                truncated=True,
                captured_at=chosen.captured_at,
            )
        else:
            self.exposed_table = chosen

    def table_for_window(self, pid: int, window_id: int) -> ElementTable | None:
        return self._tables_by_window.get((pid, window_id))

    def clear(self) -> None:
        self.latest_frame = None
        self.ring.clear()
        self.latest_table = None
        self.exposed_table = None
        self._tables_by_window.clear()
