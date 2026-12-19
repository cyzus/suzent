/**
 * Pure data model, credential redaction, and multi-monitor DPI coordinate
 * mapping for Suzent's click-through desktop CUA overlay.
 *
 * Kept free of Electron runtime imports so unit tests can exercise mixed-DPI
 * Windows/macOS monitor layouts, coordinate validation, and HUD sanitization
 * directly under `node --test`.
 */

export type OverlayActionKind =
  | 'click'
  | 'double_click'
  | 'right_click'
  | 'move'
  | 'type'
  | 'key'
  | 'scroll'
  | 'drag'
  | 'status'
  | 'clear';

export type OverlaySessionPhase =
  | 'idle'
  | 'connecting'
  | 'listening'
  | 'user_speaking'
  | 'thinking'
  | 'speaking'
  | 'observing'
  | 'locating'
  | 'acting'
  | 'working'
  | 'error';

export type CoordinateSpace = 'auto' | 'physical' | 'dip';

export type OverlayControlAction =
  | 'stop'
  | 'close'
  | 'toggle_mute'
  | 'mute'
  | 'unmute'
  | 'hangup';

export const LUMA_GRID_COLS = 12;
export const LUMA_GRID_ROWS = 8;
export const LUMA_GRID_CELLS = LUMA_GRID_COLS * LUMA_GRID_ROWS;

export type ScrollDirection = 'up' | 'down' | 'left' | 'right';

export interface OverlayPoint {
  x: number;
  y: number;
}

export interface OverlayRect {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface DisplayMetrics {
  id?: number | string;
  bounds: OverlayRect;
  workArea?: OverlayRect;
  scaleFactor: number;
}

export interface DesktopOverlayEvent {
  kind: OverlayActionKind;
  x?: number;
  y?: number;
  fromX?: number;
  fromY?: number;
  bounds?: OverlayRect;
  fromBounds?: OverlayRect;
  label?: string;
  text?: string;
  redacted?: boolean;
  combo?: string;
  direction?: ScrollDirection;
  button?: 'left' | 'right' | 'middle';
  count?: number;
  durationMs?: number;
  space?: CoordinateSpace;
  phase?: OverlaySessionPhase;
  sessionActive?: boolean;
  watchingScreen?: boolean;
  watchTick?: boolean;
  working?: boolean;
  muted?: boolean;
  lumaGrid?: number[];
  speaker?: 'user' | 'assistant';
  transcript?: string;
  transcriptFinal?: boolean;
  step?: string;
}

export type OverlayBadge = 'CLICK' | 'TYPE' | 'KEY' | 'SCROLL' | 'DRAG' | 'MOVE' | 'STATUS';

export interface ResolvedOverlayCommand {
  seq?: number;
  kind: Exclude<OverlayActionKind, 'clear'>;
  badge: OverlayBadge;
  hudTag: string;
  hudSummary: string;
  displayId?: string | number;
  viewport: OverlayRect;
  hudInset: { right: number; bottom: number };
  point?: OverlayPoint;
  fromPoint?: OverlayPoint;
  bounds?: OverlayRect;
  pulseCount: 1 | 2;
  count?: number;
  direction?: ScrollDirection;
  durationMs?: number;
  phase?: OverlaySessionPhase;
  sessionActive?: boolean;
  appForeground?: boolean;
  watchingScreen?: boolean;
  watchTick?: boolean;
  working?: boolean;
  muted?: boolean;
  themeDark?: boolean;
  lumaGrid?: number[];
  speaker?: 'user' | 'assistant';
  transcript?: string;
  userTranscript?: string;
  assistantTranscript?: string;
  transcriptFinal?: boolean;
  step?: string;
}

/**
 * The 3D voxel companion is shown exclusively when a live voice session is
 * active AND the user has switched outside the Suzent desktop window
 * (unfocused, minimized, or hidden to tray).
 */
export function isVoxelCompanionAllowed(
  sessionPinned: boolean,
  appForeground: boolean
): boolean {
  return Boolean(sessionPinned && !appForeground);
}

/**
 * Samples local screen backdrop luminance (0..255) from a 12x8 luma grid around
 * normalized viewport coordinates `(normX, normY)` in `[0..1]`.
 */
export function sampleBackdropLuma(
  lumaGrid: readonly number[] | undefined | null,
  normX: number,
  normY: number
): number | null {
  if (!Array.isArray(lumaGrid) || lumaGrid.length !== LUMA_GRID_CELLS) {
    return null;
  }
  const nx = Math.min(1, Math.max(0, Number.isFinite(normX) ? normX : 0.9));
  const ny = Math.min(1, Math.max(0, Number.isFinite(normY) ? normY : 0.9));
  const gx = nx * (LUMA_GRID_COLS - 1);
  const gy = ny * (LUMA_GRID_ROWS - 1);
  const c0 = Math.max(0, Math.min(LUMA_GRID_COLS - 1, Math.floor(gx)));
  const c1 = Math.max(0, Math.min(LUMA_GRID_COLS - 1, Math.ceil(gx)));
  const r0 = Math.max(0, Math.min(LUMA_GRID_ROWS - 1, Math.floor(gy)));
  const r1 = Math.max(0, Math.min(LUMA_GRID_ROWS - 1, Math.ceil(gy)));
  const tx = gx - c0;
  const ty = gy - r0;
  const v00 = lumaGrid[r0 * LUMA_GRID_COLS + c0] ?? 128;
  const v10 = lumaGrid[r0 * LUMA_GRID_COLS + c1] ?? 128;
  const v01 = lumaGrid[r1 * LUMA_GRID_COLS + c0] ?? 128;
  const v11 = lumaGrid[r1 * LUMA_GRID_COLS + c1] ?? 128;
  const top = v00 + (v10 - v00) * tx;
  const bot = v01 + (v11 - v01) * tx;
  return Math.round(top + (bot - top) * ty);
}

/**
 * Decides whether the frameless 3D voxel monolith should render in high-contrast
 * Light Porcelain polarity (`true`, for dark backdrops) or Dark Obsidian polarity
 * (`false`, for light backdrops), with hysteresis `[112..144]` to prevent flicker.
 */
export function resolveLightVoxelPolarity(
  themeDark: boolean,
  backdropLuma: number | null,
  previousLightPolarity: boolean | null = null
): boolean {
  if (backdropLuma === null || !Number.isFinite(backdropLuma)) {
    return Boolean(themeDark);
  }
  if (backdropLuma < 112) return true;
  if (backdropLuma > 144) return false;
  return previousLightPolarity !== null ? previousLightPolarity : Boolean(themeDark);
}

/** True only when an idle IPC notification belongs to the latest dispatched command. */
export function shouldAcceptIdle(reportedSeq: unknown, latestSeq: number): boolean {
  return (
    typeof reportedSeq === 'number' &&
    Number.isInteger(reportedSeq) &&
    reportedSeq > 0 &&
    reportedSeq === latestSeq
  );
}

const VALID_KINDS = new Set<OverlayActionKind>([
  'click',
  'double_click',
  'right_click',
  'move',
  'type',
  'key',
  'scroll',
  'drag',
  'status',
  'clear',
]);

const VALID_PHASES = new Set<OverlaySessionPhase>([
  'idle',
  'connecting',
  'listening',
  'user_speaking',
  'thinking',
  'speaking',
  'observing',
  'locating',
  'acting',
  'working',
  'error',
]);

const VALID_DIRECTIONS = new Set<ScrollDirection>(['up', 'down', 'left', 'right']);
const VALID_SPACES = new Set<CoordinateSpace>(['auto', 'physical', 'dip']);
const VALID_BUTTONS = new Set(['left', 'right', 'middle']);

/** Windows minimized windows report -32000,-32000; reject absurd off-desktop sentinels. */
const COORD_LIMIT = 25_000;
const MAX_RECT_SPAN = 20_000;
const HUD_MARGIN_PX = 20;
const MAX_HUD_TEXT = 68;

const SECRET_HINT_RE =
  /(?:pass(?:word|wd|code|phrase)?|\bpwd\b|secret|token|api[-_ ]?key|credential|private[-_ ]?key|\bpin\b|\bcvv\b|\bcvc\b|\botp\b|\b2fa\b|auth[-_ ]?code|secure|密码|口令|密钥)/i;

const SECRET_VALUE_PATTERNS: readonly RegExp[] = [
  /\bsk-[A-Za-z0-9_-]{16,}\b/,
  /\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b/,
  /\bgithub_pat_[A-Za-z0-9_]{20,}\b/,
  /\bxox[baprs]-[A-Za-z0-9-]{16,}\b/,
  /\bAKIA[0-9A-Z]{16}\b/,
  /\bAIza[0-9A-Za-z_-]{28,}\b/,
  /\bBearer\s+[A-Za-z0-9._~+/=-]{12,}/i,
  /\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{8,}\b/,
  /-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----/,
  /(?:password|passwd|pwd|secret|token|api[_-]?key|authorization)\s*[:=]\s*\S+/i,
];

function finiteCoord(value: unknown): number | undefined {
  if (typeof value !== 'number' || !Number.isFinite(value)) return undefined;
  if (Math.abs(value) > COORD_LIMIT) return undefined;
  return value;
}

function parseRect(raw: unknown): OverlayRect | undefined {
  if (!raw || typeof raw !== 'object') return undefined;
  const record = raw as Record<string, unknown>;
  const x = finiteCoord(record.x);
  const y = finiteCoord(record.y);
  const width =
    typeof record.width === 'number' && Number.isFinite(record.width) ? record.width : -1;
  const height =
    typeof record.height === 'number' && Number.isFinite(record.height) ? record.height : -1;
  if (x === undefined || y === undefined) return undefined;
  if (width <= 0 || height <= 0 || width > MAX_RECT_SPAN || height > MAX_RECT_SPAN) {
    return undefined;
  }
  return { x, y, width, height };
}

function cleanSingleLine(value: unknown, maxLength = 160): string | undefined {
  if (typeof value !== 'string') return undefined;
  const collapsed = value
    .replace(/[\r\n\t]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
  if (!collapsed) return undefined;
  return collapsed.slice(0, maxLength);
}

export function isSensitiveInput(
  text: string | undefined,
  labelHint?: string,
  redacted?: boolean
): boolean {
  if (redacted) return true;
  if (labelHint && SECRET_HINT_RE.test(labelHint)) return true;
  if (!text) return false;
  return SECRET_VALUE_PATTERNS.some((pattern) => pattern.test(text));
}

export function sanitizeTypedPreview(
  text: string | undefined,
  options: { labelHint?: string; redacted?: boolean; maxChars?: number } = {}
): { preview: string; redacted: boolean } {
  const maxChars = options.maxChars ?? 28;
  if (isSensitiveInput(text, options.labelHint, options.redacted)) {
    return { preview: '[REDACTED]', redacted: true };
  }
  const single = cleanSingleLine(text, 200);
  if (!single) return { preview: '""', redacted: false };
  const clipped =
    single.length > maxChars ? `${single.slice(0, Math.max(1, maxChars - 1))}…` : single;
  return { preview: `"${clipped}"`, redacted: false };
}

/** Validates an incoming overlay payload from the backend; returns null if malformed. */
export function parseOverlayEvent(raw: unknown): DesktopOverlayEvent | null {
  if (!raw || typeof raw !== 'object') return null;
  const data = raw as Record<string, unknown>;
  if (typeof data.kind !== 'string' || !VALID_KINDS.has(data.kind as OverlayActionKind)) {
    return null;
  }
  let kind = data.kind as OverlayActionKind;
  const count =
    typeof data.count === 'number' && Number.isInteger(data.count) && data.count >= 1
      ? Math.min(data.count, 10)
      : undefined;
  const button =
    typeof data.button === 'string' && VALID_BUTTONS.has(data.button)
      ? (data.button as 'left' | 'right' | 'middle')
      : undefined;

  if (kind === 'click') {
    if (button === 'right') kind = 'right_click';
    else if (count && count >= 2) kind = 'double_click';
  }

  if (kind === 'clear') return { kind: 'clear' };

  const bounds = parseRect(data.bounds);
  const fromBounds = parseRect(data.fromBounds);
  let x = finiteCoord(data.x);
  let y = finiteCoord(data.y);
  if ((x === undefined || y === undefined) && bounds) {
    x = bounds.x + bounds.width / 2;
    y = bounds.y + bounds.height / 2;
  }

  let fromX = finiteCoord(data.fromX);
  let fromY = finiteCoord(data.fromY);
  if ((fromX === undefined || fromY === undefined) && fromBounds) {
    fromX = fromBounds.x + fromBounds.width / 2;
    fromY = fromBounds.y + fromBounds.height / 2;
  }

  const label = cleanSingleLine(data.label, 80);
  const rawText = typeof data.text === 'string' ? data.text.slice(0, 500) : undefined;
  const redacted =
    data.redacted === true || isSensitiveInput(rawText, label, data.redacted === true);
  const combo = cleanSingleLine(data.combo, 64);
  const direction =
    typeof data.direction === 'string' && VALID_DIRECTIONS.has(data.direction as ScrollDirection)
      ? (data.direction as ScrollDirection)
      : undefined;
  const durationMs =
    typeof data.durationMs === 'number' && Number.isFinite(data.durationMs)
      ? Math.max(80, Math.min(2500, Math.round(data.durationMs)))
      : undefined;
  const space =
    typeof data.space === 'string' && VALID_SPACES.has(data.space as CoordinateSpace)
      ? (data.space as CoordinateSpace)
      : 'auto';

  const event: DesktopOverlayEvent = { kind, space };
  if (x !== undefined && y !== undefined) {
    event.x = x;
    event.y = y;
  }
  if (fromX !== undefined && fromY !== undefined) {
    event.fromX = fromX;
    event.fromY = fromY;
  }
  if (bounds) event.bounds = bounds;
  if (fromBounds) event.fromBounds = fromBounds;
  if (label) event.label = label;
  if (rawText !== undefined) event.text = redacted ? '[REDACTED]' : rawText;
  if (redacted) event.redacted = true;
  if (combo) event.combo = combo;
  if (direction) event.direction = direction;
  if (button) event.button = button;
  if (count !== undefined) event.count = count;
  if (durationMs !== undefined) event.durationMs = durationMs;

  if (typeof data.phase === 'string' && VALID_PHASES.has(data.phase as OverlaySessionPhase)) {
    event.phase = data.phase as OverlaySessionPhase;
  }
  if (typeof data.sessionActive === 'boolean') event.sessionActive = data.sessionActive;
  if (typeof data.watchingScreen === 'boolean') event.watchingScreen = data.watchingScreen;
  if (data.watchTick === true) event.watchTick = true;
  if (typeof data.working === 'boolean') event.working = data.working;
  if (typeof data.muted === 'boolean') event.muted = data.muted;
  if (Array.isArray(data.lumaGrid) && data.lumaGrid.length === LUMA_GRID_CELLS) {
    const grid: number[] = [];
    let valid = true;
    for (const cell of data.lumaGrid) {
      if (typeof cell !== 'number' || !Number.isFinite(cell)) {
        valid = false;
        break;
      }
      grid.push(Math.max(0, Math.min(255, Math.round(cell))));
    }
    if (valid) event.lumaGrid = grid;
  }
  if (data.speaker === 'user' || data.speaker === 'assistant') {
    event.speaker = data.speaker;
  }
  if (typeof data.transcript === 'string') {
    const cleanTr = cleanSingleLine(data.transcript, 160);
    if (cleanTr) {
      event.transcript = isSensitiveInput(cleanTr) ? '[REDACTED]' : cleanTr;
    }
  }
  if (typeof data.transcriptFinal === 'boolean') event.transcriptFinal = data.transcriptFinal;
  if (typeof data.step === 'string') {
    const cleanStep = cleanSingleLine(data.step, 96);
    if (cleanStep) {
      event.step = isSensitiveInput(cleanStep) ? '[REDACTED]' : cleanStep;
    }
  }
  return event;
}

export function badgeForKind(kind: Exclude<OverlayActionKind, 'clear'>): OverlayBadge {
  switch (kind) {
    case 'click':
    case 'double_click':
    case 'right_click':
      return 'CLICK';
    case 'type':
      return 'TYPE';
    case 'key':
      return 'KEY';
    case 'scroll':
      return 'SCROLL';
    case 'drag':
      return 'DRAG';
    case 'move':
      return 'MOVE';
    case 'status':
      return 'STATUS';
  }
}

function hudTagForEvent(event: DesktopOverlayEvent): string {
  switch (event.kind) {
    case 'double_click':
      return 'DBL-CLICK';
    case 'right_click':
      return 'R-CLICK';
    case 'click':
      return 'CLICK';
    case 'type':
      return 'TYPE';
    case 'key':
      return 'KEY';
    case 'scroll':
      return 'SCROLL';
    case 'drag':
      return 'DRAG';
    case 'move':
      return 'MOVE';
    case 'status': {
      switch (event.phase) {
        case 'observing':
          return 'OBSERVE';
        case 'locating':
          return 'LOCATE';
        case 'acting':
          return 'ACTING';
        case 'user_speaking':
          return 'HEARING';
        case 'speaking':
          return 'SPEAKING';
        case 'thinking':
          return 'THINKING';
        case 'working':
          return 'WORKING';
        case 'connecting':
          return 'CONNECT';
        case 'error':
          return 'ERROR';
        default:
          return event.watchingScreen ? 'WATCHING' : 'LISTENING';
      }
    }
    case 'clear':
      return '';
  }
}

function clipHud(text: string): string {
  return text.length > MAX_HUD_TEXT ? `${text.slice(0, MAX_HUD_TEXT - 1)}…` : text;
}

function formatCoords(x?: number, y?: number): string {
  if (x === undefined || y === undefined) return '';
  return `(${Math.round(x)}, ${Math.round(y)})`;
}

export function formatHudSummary(event: DesktopOverlayEvent): string {
  const target = event.label ?? formatCoords(event.x, event.y);
  switch (event.kind) {
    case 'click':
    case 'double_click':
    case 'right_click':
      return clipHud(target || 'Desktop target');
    case 'move':
      return clipHud(target || 'Pointer move');
    case 'type': {
      const { preview } = sanitizeTypedPreview(event.text, {
        labelHint: event.label,
        redacted: event.redacted,
        maxChars: event.label ? 24 : 36,
      });
      return clipHud(event.label ? `${event.label} · ${preview}` : preview);
    }
    case 'key': {
      const combo = (event.combo ?? 'KEY').toUpperCase();
      return clipHud(event.label ? `${combo} · ${event.label}` : combo);
    }
    case 'scroll': {
      const dir = (event.direction ?? 'down').toUpperCase();
      return clipHud(target ? `${dir} · ${target}` : dir);
    }
    case 'drag': {
      const from = formatCoords(event.fromX, event.fromY);
      const to = formatCoords(event.x, event.y);
      if (event.label) return clipHud(to ? `${event.label} → ${to}` : event.label);
      if (from && to) return clipHud(`${from} → ${to}`);
      return clipHud(target || 'Drag');
    }
    case 'status':
      return clipHud(event.step ?? event.label ?? '');
    case 'clear':
      return '';
  }
}

/** True when a window-local cursor or target point overlaps the bottom-right HUD zone. */
export function isPointInsideHudRegion(
  localPoint: OverlayPoint,
  viewport: { width: number; height: number },
  hudInset: { right: number; bottom: number },
  hudWidth = 376,
  hudHeight = 108
): boolean {
  const rightEdge = viewport.width - Math.max(12, hudInset.right) + 12;
  const leftEdge = rightEdge - hudWidth;
  const bottomEdge = viewport.height - Math.max(12, hudInset.bottom) + 12;
  const topEdge = bottomEdge - hudHeight;
  return (
    localPoint.x >= leftEdge &&
    localPoint.x <= rightEdge &&
    localPoint.y >= topEdge &&
    localPoint.y <= bottomEdge
  );
}

export function effectiveCoordinateSpace(
  space: CoordinateSpace | undefined,
  platform: NodeJS.Platform
): 'physical' | 'dip' {
  if (space === 'physical' || space === 'dip') return space;
  return platform === 'darwin' ? 'dip' : 'physical';
}

function safeScale(display: DisplayMetrics): number {
  return Number.isFinite(display.scaleFactor) && display.scaleFactor > 0 ? display.scaleFactor : 1;
}

function containsPoint(rect: OverlayRect, x: number, y: number): boolean {
  return x >= rect.x && x < rect.x + rect.width && y >= rect.y && y < rect.y + rect.height;
}

function distanceSquaredToRect(rect: OverlayRect, x: number, y: number): number {
  const cx = Math.max(rect.x, Math.min(x, rect.x + rect.width));
  const cy = Math.max(rect.y, Math.min(y, rect.y + rect.height));
  const dx = x - cx;
  const dy = y - cy;
  return dx * dx + dy * dy;
}

function physicalRectForDisplay(display: DisplayMetrics): OverlayRect {
  const scale = safeScale(display);
  return {
    x: display.bounds.x * scale,
    y: display.bounds.y * scale,
    width: display.bounds.width * scale,
    height: display.bounds.height * scale,
  };
}

/**
 * Converts a screen point into Electron DIP coordinates.
 *
 * On Windows, UI Automation / Win32 / agent-desktop report physical pixels
 * while Electron positions windows in DIP. On macOS, Accessibility / Quartz
 * already use logical points (DIP).
 */
export function pointToDip(
  point: OverlayPoint,
  displays: readonly DisplayMetrics[],
  platform: NodeJS.Platform,
  space: CoordinateSpace = 'auto',
  screenToDip?: (pt: OverlayPoint) => OverlayPoint
): OverlayPoint {
  if (effectiveCoordinateSpace(space, platform) === 'dip') {
    return { x: point.x, y: point.y };
  }
  if (screenToDip) {
    return screenToDip({ x: Math.round(point.x), y: Math.round(point.y) });
  }
  if (displays.length === 0) return { x: point.x, y: point.y };

  let chosen = displays[0];
  let bestDistance = Number.POSITIVE_INFINITY;
  for (const display of displays) {
    const phys = physicalRectForDisplay(display);
    if (containsPoint(phys, point.x, point.y)) {
      chosen = display;
      break;
    }
    const dist = distanceSquaredToRect(phys, point.x, point.y);
    if (dist < bestDistance) {
      bestDistance = dist;
      chosen = display;
    }
  }
  const scale = safeScale(chosen);
  const physOriginX = chosen.bounds.x * scale;
  const physOriginY = chosen.bounds.y * scale;
  return {
    x: chosen.bounds.x + (point.x - physOriginX) / scale,
    y: chosen.bounds.y + (point.y - physOriginY) / scale,
  };
}

export function rectToDip(
  rect: OverlayRect,
  displays: readonly DisplayMetrics[],
  platform: NodeJS.Platform,
  space: CoordinateSpace = 'auto',
  screenToDip?: (pt: OverlayPoint) => OverlayPoint
): OverlayRect {
  const topLeft = pointToDip({ x: rect.x, y: rect.y }, displays, platform, space, screenToDip);
  const bottomRight = pointToDip(
    { x: rect.x + rect.width, y: rect.y + rect.height },
    displays,
    platform,
    space,
    screenToDip
  );
  return {
    x: topLeft.x,
    y: topLeft.y,
    width: Math.max(1, bottomRight.x - topLeft.x),
    height: Math.max(1, bottomRight.y - topLeft.y),
  };
}

function findDisplayForDipPoint(
  point: OverlayPoint | undefined,
  displays: readonly DisplayMetrics[],
  primary: DisplayMetrics
): DisplayMetrics {
  if (!point || displays.length === 0) return primary;
  for (const display of displays) {
    if (containsPoint(display.bounds, point.x, point.y)) return display;
  }
  let nearest = primary;
  let best = Number.POSITIVE_INFINITY;
  for (const display of displays) {
    const dist = distanceSquaredToRect(display.bounds, point.x, point.y);
    if (dist < best) {
      best = dist;
      nearest = display;
    }
  }
  return nearest;
}

function unionDisplayBounds(displays: readonly DisplayMetrics[]): OverlayRect {
  let minX = displays[0].bounds.x;
  let minY = displays[0].bounds.y;
  let maxX = displays[0].bounds.x + displays[0].bounds.width;
  let maxY = displays[0].bounds.y + displays[0].bounds.height;
  for (const display of displays.slice(1)) {
    minX = Math.min(minX, display.bounds.x);
    minY = Math.min(minY, display.bounds.y);
    maxX = Math.max(maxX, display.bounds.x + display.bounds.width);
    maxY = Math.max(maxY, display.bounds.y + display.bounds.height);
  }
  return {
    x: Math.round(minX),
    y: Math.round(minY),
    width: Math.max(1, Math.round(maxX - minX)),
    height: Math.max(1, Math.round(maxY - minY)),
  };
}

function hasUniformScale(displays: readonly DisplayMetrics[]): boolean {
  if (displays.length <= 1) return true;
  const first = safeScale(displays[0]);
  return displays.every((d) => Math.abs(safeScale(d) - first) < 0.001);
}

/**
 * Resolves a validated DesktopOverlayEvent into overlay window DIP bounds and
 * window-local CSS coordinates ready for the renderer.
 */
export function resolveOverlayCommand(
  event: DesktopOverlayEvent,
  displays: readonly DisplayMetrics[],
  primaryDisplay: DisplayMetrics,
  platform: NodeJS.Platform,
  screenToDip?: (pt: OverlayPoint) => OverlayPoint,
  preferredDisplay?: DisplayMetrics
): ResolvedOverlayCommand | null {
  if (event.kind === 'clear') return null;
  const allDisplays = displays.length > 0 ? displays : [primaryDisplay];

  const dipBounds = event.bounds
    ? rectToDip(event.bounds, allDisplays, platform, event.space, screenToDip)
    : undefined;

  const dipPoint =
    event.x !== undefined && event.y !== undefined
      ? pointToDip({ x: event.x, y: event.y }, allDisplays, platform, event.space, screenToDip)
      : dipBounds
        ? { x: dipBounds.x + dipBounds.width / 2, y: dipBounds.y + dipBounds.height / 2 }
        : undefined;

  const dipFromPoint =
    event.fromX !== undefined && event.fromY !== undefined
      ? pointToDip(
          { x: event.fromX, y: event.fromY },
          allDisplays,
          platform,
          event.space,
          screenToDip
        )
      : event.fromBounds
        ? (() => {
            const fb = rectToDip(event.fromBounds, allDisplays, platform, event.space, screenToDip);
            return { x: fb.x + fb.width / 2, y: fb.y + fb.height / 2 };
          })()
        : undefined;

  const fallbackDisplay = preferredDisplay ?? primaryDisplay;
  const activeDisplay = findDisplayForDipPoint(dipPoint, allDisplays, fallbackDisplay);
  // On Windows, a single transparent BrowserWindow spanning monitors with
  // different DPI scale factors triggers Chromium per-monitor rescaling shifts.
  // Snap to the active display when scale factors differ; span all displays
  // when scale factors match so cross-monitor cursor travel is continuous.
  const useUnion = platform !== 'win32' || hasUniformScale(allDisplays);
  const viewport = useUnion
    ? unionDisplayBounds(allDisplays)
    : {
        x: Math.round(activeDisplay.bounds.x),
        y: Math.round(activeDisplay.bounds.y),
        width: Math.max(1, Math.round(activeDisplay.bounds.width)),
        height: Math.max(1, Math.round(activeDisplay.bounds.height)),
      };

  const workArea = activeDisplay.workArea ?? activeDisplay.bounds;
  const viewportRight = viewport.x + viewport.width;
  const viewportBottom = viewport.y + viewport.height;
  const workRight = workArea.x + workArea.width;
  const workBottom = workArea.y + workArea.height;
  const hudInset = {
    right: Math.max(HUD_MARGIN_PX, Math.round(viewportRight - workRight + HUD_MARGIN_PX)),
    bottom: Math.max(HUD_MARGIN_PX, Math.round(viewportBottom - workBottom + HUD_MARGIN_PX)),
  };

  const toLocalPoint = (pt: OverlayPoint): OverlayPoint => ({
    x: Math.round((pt.x - viewport.x) * 10) / 10,
    y: Math.round((pt.y - viewport.y) * 10) / 10,
  });

  const localPoint = dipPoint ? toLocalPoint(dipPoint) : undefined;
  const localFromPoint = dipFromPoint ? toLocalPoint(dipFromPoint) : undefined;
  const localBounds = dipBounds
    ? {
        x: Math.round((dipBounds.x - viewport.x) * 10) / 10,
        y: Math.round((dipBounds.y - viewport.y) * 10) / 10,
        width: Math.max(1, Math.round(dipBounds.width * 10) / 10),
        height: Math.max(1, Math.round(dipBounds.height * 10) / 10),
      }
    : undefined;

  const resolved: ResolvedOverlayCommand = {
    kind: event.kind,
    badge: badgeForKind(event.kind),
    hudTag: hudTagForEvent(event),
    hudSummary: formatHudSummary(event),
    displayId: activeDisplay.id,
    viewport,
    hudInset,
    point: localPoint,
    fromPoint: localFromPoint,
    bounds: localBounds,
    pulseCount: event.kind === 'double_click' ? 2 : 1,
    count: event.count,
    direction: event.direction,
    durationMs: event.durationMs,
  };
  if (event.phase !== undefined) resolved.phase = event.phase;
  if (event.sessionActive !== undefined) resolved.sessionActive = event.sessionActive;
  if (event.watchingScreen !== undefined) resolved.watchingScreen = event.watchingScreen;
  if (event.watchTick) resolved.watchTick = true;
  if (event.working !== undefined) resolved.working = event.working;
  if (event.muted !== undefined) resolved.muted = event.muted;
  if (event.lumaGrid !== undefined) resolved.lumaGrid = event.lumaGrid;
  if (event.speaker !== undefined) resolved.speaker = event.speaker;
  if (event.transcript !== undefined) resolved.transcript = event.transcript;
  if (event.transcriptFinal !== undefined) resolved.transcriptFinal = event.transcriptFinal;
  if (event.step !== undefined) resolved.step = event.step;
  return resolved;
}
