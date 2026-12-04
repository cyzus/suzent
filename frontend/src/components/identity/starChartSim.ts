/**
 * Pure math and horological motion engine for `IdentityStarChart`.
 *
 * Models a calm 2.5D copperplate orrery:
 * - Three tilted Keplerian orbits (inner faster, outer slower) split by depth
 *   into far (`sin(a) < 0`) and near (`sin(a) >= 0`) halves.
 * - Balanced ring distribution (2 / 3 / 4 capacity across inner / mid / outer,
 *   up to 9 visible moons) with equal-angle per-ring phase spacing so moons on
 *   the same orbit never clump together.
 * - Density-adaptive label visibility (4+ devices keep only this device and the
 *   hovered moon labelled; 7+ devices refine moon radii and wakes).
 * - Smooth time-dilation when inspecting a moon or the central cryptographic seal.
 * - Damped 3-layer pointer parallax (dust, orbit inclination, foreground sparkles).
 * - Genesis ink-plot choreography when the chart first appears or an identity is created.
 */

export const CHART_W = 520;
export const CHART_H = 300;
export const CHART_CX = 250;
export const CHART_CY = 150;
export const BASE_TILT_DEG = -12;
export const PLANET_SIZE = 116;
export const PLANET_RADIUS = PLANET_SIZE / 2;

/** Maximum moons rendered on the 3 orbits (2 inner + 3 middle + 4 outer). */
export const MAX_MOONS = 9;

export const ORBITS: readonly [number, number][] = [
  [112, 50],
  [160, 72],
  [208, 94],
];

/** Staggered base phase (degrees) per ring so radial alignments stay rare. */
export const RING_BASE_DEGREES: readonly number[] = [-35, 72, 195];

/**
 * Balanced ring assignment order up to MAX_MOONS = 9:
 * - 1..3 devices: one per orbit (0, 1, 2)
 * - 4..9 devices: fills outward first (outermost ring holds up to 4, middle 3, inner 2)
 */
const RING_FILL_ORDER: readonly number[] = [0, 1, 2, 1, 2, 0, 2, 1, 2];

/** Calm Keplerian angular velocities (rad/s): ~60s / ~92s / ~140s per revolution. */
export const ORBIT_SPEEDS: readonly number[] = [0.105, 0.068, 0.045];

/** Full duration of the genesis ink-plot ceremony, in seconds. */
export const GENESIS_DURATION = 1.65;

export interface MoonSlot {
  ring: number;
  initialAngle: number;
}

export interface StarChartSimState {
  runningTime: number;
  genesisTime: number;
  ceremonyRate: number;
  pointerX: number;
  pointerY: number;
  timeScale: number;
  sealOpen: number;
  devicesPulse: number;
  rings: number[];
  angles: number[];
}

export interface StarChartSimInput {
  pointerTargetX: number;
  pointerTargetY: number;
  hoveredMoonIndex: number | null;
  sealEngaged: boolean;
  /** Which moon index represents this device (keeps its label visible in dense constellations). */
  thisDeviceIndex?: number | null;
}

export interface OrbitRenderFrame {
  backPath: string;
  frontPath: string;
  focused: boolean;
  dimmed: boolean;
}

export interface MoonRenderFrame {
  index: number;
  ring: number;
  x: number;
  y: number;
  depth: number;
  isFront: boolean;
  scale: number;
  opacity: number;
  wakePath: string;
  wakeOpacity: number;
  labelFlip: boolean;
  labelX: number;
  labelOpacity: number;
  focused: boolean;
}

export interface StarChartRenderFrame {
  tiltDeg: number;
  planetX: number;
  planetY: number;
  planetScale: number;
  planetOpacity: number;
  sealOpacity: number;
  sealScale: number;
  sealRotationDeg: number;
  dustOffsetX: number;
  dustOffsetY: number;
  dustReveal: number;
  sparkleOffsetX: number;
  sparkleOffsetY: number;
  orbits: OrbitRenderFrame[];
  moons: MoonRenderFrame[];
  tether: {
    visible: boolean;
    x1: number;
    y1: number;
    x2: number;
    y2: number;
    packetX: number;
    packetY: number;
    packetOpacity: number;
  };
}

export const easeOutCubic = (t: number): number => {
  const clamped = Math.max(0, Math.min(1, t));
  return 1 - (1 - clamped) ** 3;
};

/** Truncates long device names inside the SVG chart while full names appear in the hover readout. */
export function truncateChartLabel(name: string, maxChars = 14): string {
  if (name.length <= maxChars) return name;
  return `${name.slice(0, Math.max(1, maxChars - 1))}…`;
}

/**
 * Assigns each visible moon to an orbit ring and evenly spaced initial angle
 * within that ring (e.g. 180° apart for 2 on a ring, 120° apart for 3, 90° for 4).
 */
export function layoutMoonSlots(moonCount: number): MoonSlot[] {
  const count = Math.min(MAX_MOONS, Math.max(0, moonCount));
  const ringLists: number[][] = [[], [], []];
  for (let i = 0; i < count; i++) {
    const ring = RING_FILL_ORDER[i];
    ringLists[ring].push(i);
  }
  const slots: MoonSlot[] = new Array(count);
  ringLists.forEach((indices, ring) => {
    const total = indices.length;
    indices.forEach((moonIndex, slotInRing) => {
      const deg = RING_BASE_DEGREES[ring] + (360 * slotInRing) / total;
      slots[moonIndex] = { ring, initialAngle: (deg * Math.PI) / 180 };
    });
  });
  return slots;
}

export function ellipsePoint(
  rx: number,
  ry: number,
  angleRad: number,
  tiltDeg: number
): [number, number] {
  const t = (tiltDeg * Math.PI) / 180;
  const cosT = Math.cos(t);
  const sinT = Math.sin(t);
  const lx = rx * Math.cos(angleRad);
  const ly = ry * Math.sin(angleRad);
  return [CHART_CX + lx * cosT - ly * sinT, CHART_CY + lx * sinT + ly * cosT];
}

export function ellipseArcPath(
  rx: number,
  ry: number,
  startRad: number,
  endRad: number,
  tiltDeg: number,
  steps = 32
): string {
  if (Math.abs(endRad - startRad) < 1e-4) return '';
  let d = '';
  for (let i = 0; i <= steps; i++) {
    const a = startRad + ((endRad - startRad) * i) / steps;
    const [x, y] = ellipsePoint(rx, ry, a, tiltDeg);
    d += `${i === 0 ? 'M' : 'L'}${x.toFixed(1)} ${y.toFixed(1)}`;
  }
  return d;
}

export function createStarChartSim(
  moonCount: number,
  options?: { settled?: boolean; fastReveal?: boolean }
): StarChartSimState {
  const slots = layoutMoonSlots(moonCount);
  return {
    runningTime: 0,
    genesisTime: options?.settled ? GENESIS_DURATION + 0.5 : 0,
    ceremonyRate: options?.fastReveal ? 1.55 : 1.0,
    pointerX: 0,
    pointerY: 0,
    timeScale: 1,
    sealOpen: 0,
    devicesPulse: 0,
    rings: slots.map((s) => s.ring),
    angles: slots.map((s) => s.initialAngle),
  };
}

export function syncMoonCount(state: StarChartSimState, moonCount: number): void {
  const count = Math.min(MAX_MOONS, Math.max(0, moonCount));
  if (state.angles.length === count) return;
  const slots = layoutMoonSlots(count);
  state.rings = slots.map((s) => s.ring);
  state.angles = slots.map((s) => s.initialAngle);
}

export function settleStarChartSim(state: StarChartSimState): void {
  const slots = layoutMoonSlots(state.angles.length);
  state.genesisTime = GENESIS_DURATION + 0.5;
  state.pointerX = 0;
  state.pointerY = 0;
  state.timeScale = 1;
  state.devicesPulse = 0;
  state.rings = slots.map((s) => s.ring);
  state.angles = slots.map((s) => s.initialAngle);
}

export function stepStarChartSim(
  state: StarChartSimState,
  input: StarChartSimInput,
  dt: number
): void {
  const safeDt = Math.min(0.05, Math.max(0, dt));
  state.runningTime += safeDt;
  state.genesisTime = Math.min(
    GENESIS_DURATION + 0.5,
    state.genesisTime + safeDt * state.ceremonyRate
  );

  const ptrEase = 1 - Math.exp(-safeDt * 6.2);
  state.pointerX += (input.pointerTargetX - state.pointerX) * ptrEase;
  state.pointerY += (input.pointerTargetY - state.pointerY) * ptrEase;

  const targetTimeScale = input.hoveredMoonIndex !== null ? 0.08 : input.sealEngaged ? 0.35 : 1.0;
  const scaleEase = 1 - Math.exp(-safeDt * 6.8);
  state.timeScale += (targetTimeScale - state.timeScale) * scaleEase;

  const targetSeal = input.sealEngaged ? 1 : 0;
  const sealEase = 1 - Math.exp(-safeDt * 7.8);
  state.sealOpen += (targetSeal - state.sealOpen) * sealEase;

  if (state.devicesPulse > 0) {
    state.devicesPulse = Math.max(0, state.devicesPulse - safeDt * 1.45);
  }

  for (let i = 0; i < state.angles.length; i++) {
    const ring = state.rings[i] ?? i % ORBITS.length;
    state.angles[i] += ORBIT_SPEEDS[ring] * safeDt * state.timeScale;
  }
}

export function buildStarChartFrame(
  state: StarChartSimState,
  input: StarChartSimInput,
  reducedMotion = false
): StarChartRenderFrame {
  const gPlanet = reducedMotion ? 1 : easeOutCubic((state.genesisTime - 0.04) / 0.5);
  const gMoons = reducedMotion ? 1 : easeOutCubic((state.genesisTime - 0.72) / 0.5);

  const tiltDeg = reducedMotion ? BASE_TILT_DEG : BASE_TILT_DEG + state.pointerX * 2.1;
  const tiltYScale = reducedMotion ? 1 : 1 + state.pointerY * 0.045;
  const floatY = reducedMotion ? 0 : Math.sin(state.runningTime * 1.2) * 1.5;

  const sealOpacity = reducedMotion ? (input.sealEngaged ? 1 : 0) : state.sealOpen;
  const sealScale = 0.92 + sealOpacity * 0.08;
  const sealRotationDeg = reducedMotion ? 0 : state.runningTime * 4.2 + (1 - sealOpacity) * -14;

  const hoveredRing =
    input.hoveredMoonIndex !== null
      ? (state.rings[input.hoveredMoonIndex] ?? input.hoveredMoonIndex % ORBITS.length)
      : null;

  const orbits: OrbitRenderFrame[] = ORBITS.map(([rx, ryBase], i) => {
    const ry = ryBase * tiltYScale;
    const sweep = reducedMotion ? 1 : easeOutCubic((state.genesisTime - (0.24 + i * 0.13)) / 0.68);
    const backEnd = Math.PI + Math.PI * Math.min(1, sweep * 1.15);
    const frontEnd = Math.PI * Math.min(1, Math.max(0, (sweep - 0.1) / 0.9));
    return {
      backPath: sweep > 0.01 ? ellipseArcPath(rx, ry, Math.PI, backEnd, tiltDeg, 32) : '',
      frontPath: frontEnd > 0.01 ? ellipseArcPath(rx, ry, 0, frontEnd, tiltDeg, 32) : '',
      focused: hoveredRing === i,
      dimmed: hoveredRing !== null && hoveredRing !== i,
    };
  });

  const pulseBoost =
    !reducedMotion && state.devicesPulse > 0 ? Math.sin(state.devicesPulse * Math.PI) * 0.15 : 0;

  const dense = state.angles.length >= 4;
  const ultraDense = state.angles.length >= 7;
  const thisDeviceIndex = input.thisDeviceIndex ?? 0;

  const moons: MoonRenderFrame[] = state.angles.map((angle, i) => {
    const ring = state.rings[i] ?? i % ORBITS.length;
    const [rx, ryBase] = ORBITS[ring];
    const ry = ryBase * tiltYScale;
    const [x, y] = ellipsePoint(rx, ry, angle, tiltDeg);

    const depth = Math.sin(angle);
    const isFront = reducedMotion ? true : depth >= 0;
    const focused = input.hoveredMoonIndex === i;
    const otherDimmed = input.hoveredMoonIndex !== null && !focused;

    const persp = reducedMotion ? 1 : 0.955 + depth * 0.085;
    const focusScale = focused ? (dense ? 1.24 : 1.15) : 1;
    const scale = persp * focusScale * (1 + pulseBoost) * gMoons;
    const baseOpacity = focused ? 1 : otherDimmed ? 0.32 : isFront ? 1 : 0.78;
    const opacity = baseOpacity * gMoons;

    const wakeSpan = focused ? 0.56 : ultraDense ? 0.2 : 0.32;
    const wakePath =
      !reducedMotion && gMoons > 0.45
        ? ellipseArcPath(rx, ry, angle - wakeSpan, angle - 0.04, tiltDeg, 12)
        : '';
    const wakeOpacity =
      (focused ? 0.82 : otherDimmed ? 0.08 : isFront ? (ultraDense ? 0.32 : 0.4) : 0.18) * gMoons;

    const labelFlip = x > CHART_W - 135;
    const labelX = labelFlip ? x - 19 : x + 19;
    const distToCenter = Math.hypot(x - CHART_CX, y - CHART_CY);
    const occluded = !reducedMotion && !isFront && distToCenter < 70;

    // In dense constellations (4+ devices), keep only the local anchor at rest and the hovered moon labelled.
    const showLabel = !dense
      ? true
      : focused || (input.hoveredMoonIndex === null && i === thisDeviceIndex);
    const labelOpacity = !showLabel
      ? 0
      : (occluded && !focused ? 0.16 : otherDimmed ? 0.3 : 1) * gMoons;

    return {
      index: i,
      ring,
      x,
      y,
      depth,
      isFront,
      scale,
      opacity,
      wakePath,
      wakeOpacity,
      labelFlip,
      labelX,
      labelOpacity,
      focused,
    };
  });

  let tether = {
    visible: false,
    x1: CHART_CX,
    y1: CHART_CY,
    x2: CHART_CX,
    y2: CHART_CY,
    packetX: CHART_CX,
    packetY: CHART_CY,
    packetOpacity: 0,
  };

  const focusedMoon = moons.find((m) => m.focused);
  if (focusedMoon) {
    const mx = focusedMoon.x;
    const my = focusedMoon.y;
    const dx = mx - CHART_CX;
    const dy = my - CHART_CY;
    const dist = Math.hypot(dx, dy);
    const startFrac = Math.min(0.85, (PLANET_RADIUS - 2) / Math.max(1, dist));
    const travel = reducedMotion ? 0.5 : (state.runningTime * 0.85) % 1;
    const frac = startFrac + (1 - startFrac) * travel;
    tether = {
      visible: true,
      x1: CHART_CX,
      y1: CHART_CY,
      x2: mx,
      y2: my,
      packetX: CHART_CX + dx * frac,
      packetY: CHART_CY + dy * frac,
      packetOpacity: reducedMotion ? 0.85 : Math.sin(travel * Math.PI) * 0.95,
    };
  }

  return {
    tiltDeg,
    planetX: reducedMotion ? CHART_CX : CHART_CX + state.pointerX * 1.4,
    planetY: reducedMotion ? CHART_CY : CHART_CY + floatY + state.pointerY * 1.1,
    planetScale: (0.8 + 0.2 * gPlanet) * (1 + sealOpacity * 0.024),
    planetOpacity: gPlanet,
    sealOpacity,
    sealScale,
    sealRotationDeg,
    dustOffsetX: reducedMotion ? 0 : -state.pointerX * 3.8,
    dustOffsetY: reducedMotion ? 0 : -state.pointerY * 2.8,
    dustReveal: gPlanet,
    sparkleOffsetX: reducedMotion ? 0 : state.pointerX * 4.2,
    sparkleOffsetY: reducedMotion ? 0 : state.pointerY * 3.2,
    orbits,
    moons,
    tether,
  };
}
