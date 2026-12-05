/**
 * Pure math, horological motion, and 8-species celestial ecosystem engine
 * for `IdentityStarChart`.
 *
 * Each celestial species adapts its companion geometry, motion, and hover
 * connection to match its astronomical nature while keeping a unified
 * permission grammar (bright yellow = this device, solid = full, dashed = chat/read).
 */

import {
  sparkPathD,
  type CelestialKindName,
  type CelestialMeta,
} from "./celestialLiving";

export const CHART_W = 520;
export const CHART_H = 300;
export const CHART_CX = 260;
export const CHART_CY = 150;
export const BASE_TILT_DEG = -12;
export const PLANET_SIZE = 116;
export const PLANET_RADIUS = PLANET_SIZE / 2;
export const MAX_MOONS = 9;

export const ORBITS: readonly [number, number][] = [
  [112, 50],
  [160, 72],
  [208, 94],
];

export const RING_BASE_DEGREES: readonly number[] = [-35, 72, 195];
const RING_FILL_ORDER: readonly number[] = [0, 1, 2, 1, 2, 0, 2, 1, 2];
export const ORBIT_SPEEDS: readonly number[] = [0.105, 0.068, 0.045];
export const GENESIS_DURATION = 1.65;

export type SpeciesMotionMode =
  "orbit" | "ecliptic" | "formation" | "lunar-stars" | "starmap";

export interface SpeciesSystemConfig {
  mode: SpeciesMotionMode;
  tiltDeg: number;
  orbits: readonly [number, number][];
  wakeLen: number;
  speedMul: number;
  subtleOrbits?: boolean;
  /** Local (u along heading, v perpendicular) or (dx, dy) sky anchors for non-orbital species. */
  slots?: readonly [number, number][];
  tailAngleRad?: number;
  headAngleRad?: number;
  /** Constellation star positions mapped into 520x300 chart space. */
  worldStars?: readonly [number, number][];
}

// Conservative 9-slot formation anchors around the comet (u along heading, v perpendicular).
// Final positions are additionally clamped inside COMET_SAFE_BOX so neither head nor tail
// ever overflows the 520x300 chart frame for any digest angle (200..250 deg).
const COMET_SLOTS: readonly [number, number][] = [
  [92, -44],
  [-74, -62],
  [-86, 48],
  [130, 32],
  [-124, -10],
  [36, 78],
  [142, -62],
  [-32, -84],
  [-126, 74],
];

const SKY_SLOTS: readonly [number, number][] = [
  [128, -50],
  [-134, -30],
  [96, 80],
  [-116, 66],
  [178, 22],
  [-174, -74],
  [30, -96],
  [-26, 98],
  [174, -78],
];

/** Safe bounding box for Comet escort meteor heads (guarantees up-left tails of length <= 38 stay inside 520x300). */
export const COMET_SAFE_BOUNDS = {
  minX: 60,
  maxX: CHART_W - 50,
  minY: 56,
  maxY: CHART_H - 42,
} as const;

export const SKY_SAFE_BOUNDS = {
  minX: 46,
  maxX: CHART_W - 46,
  minY: 36,
  maxY: CHART_H - 36,
} as const;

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
  /** Smoothed 0..1 center-body wake factor (drives native species hover animations). */
  sealOpen: number;
  /** Continuous accumulated spin angle (deg) so speedups/slowdowns never jump. */
  bodySpinDeg: number;
  /** Continuous accumulated phase for ripples, wakes, and constellation starlight. */
  bodyPhase: number;
  /** Seconds since last hover-enter or click on the central celestial body. */
  pulseAge: number;
  /** Transient 0..1 wave when hovering the Devices summary row. */
  devicesPulse: number;
  rings: number[];
  angles: number[];
}

export interface StarChartSimInput {
  pointerTargetX: number;
  pointerTargetY: number;
  hoveredMoonIndex: number | null;
  sealEngaged: boolean;
  thisDeviceIndex?: number | null;
  species?: CelestialKindName;
  meta?: CelestialMeta | null;
}

export interface OrbitRenderFrame {
  backPath: string;
  frontPath: string;
  focused: boolean;
  dimmed: boolean;
  visible: boolean;
  subtle: boolean;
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
  anchorStar: [number, number];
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
  mode: SpeciesMotionMode;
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
    anchorStar: [number, number];
  };
}

export const easeOutCubic = (t: number): number => {
  const clamped = Math.max(0, Math.min(1, t));
  return 1 - (1 - clamped) ** 3;
};

const clamp = (v: number, lo: number, hi: number): number =>
  Math.max(lo, Math.min(hi, v));
const f = (n: number): string => (Math.round(n * 10) / 10).toString();

export function truncateChartLabel(name: string, maxChars = 14): string {
  if (name.length <= maxChars) return name;
  return `${name.slice(0, Math.max(1, maxChars - 1))}…`;
}

export function getSpeciesSystemConfig(
  species: CelestialKindName = "planet",
  meta?: CelestialMeta | null,
): SpeciesSystemConfig {
  if (species === "comet") {
    const tailAngleRad = meta?.cometTailRad ?? (222 * Math.PI) / 180;
    return {
      mode: "formation",
      tiltDeg: 0,
      orbits: ORBITS,
      wakeLen: 0,
      speedMul: 1,
      slots: COMET_SLOTS,
      tailAngleRad,
      headAngleRad: tailAngleRad + Math.PI,
    };
  }
  if (species === "moon") {
    return {
      mode: "lunar-stars",
      tiltDeg: 0,
      orbits: ORBITS,
      wakeLen: 0,
      speedMul: 1,
      slots: SKY_SLOTS,
    };
  }
  if (species === "constellation") {
    const localStars = meta?.constellationLocalStars ?? [
      [42, 46],
      [64, 64],
      [86, 78],
    ];
    return {
      mode: "starmap",
      tiltDeg: 0,
      orbits: ORBITS,
      wakeLen: 0,
      speedMul: 1,
      slots: SKY_SLOTS,
      worldStars: localStars.map(([lx, ly]) => [
        CHART_CX + (lx - 64),
        CHART_CY + (ly - 64),
      ]),
    };
  }
  if (species === "galaxy") {
    return {
      mode: "orbit",
      tiltDeg: meta?.galaxyDiskTiltDeg ?? -10,
      orbits: [
        [118, 62],
        [166, 87],
        [212, 110],
      ],
      wakeLen: 0.4,
      speedMul: 0.85,
      subtleOrbits: true,
    };
  }
  if (species === "eclipse") {
    return {
      mode: "ecliptic",
      tiltDeg: -6,
      orbits: [
        [130, 54],
        [176, 74],
        [216, 92],
      ],
      wakeLen: 0.3,
      speedMul: 0.72,
    };
  }
  if (species === "sun") {
    return {
      mode: "orbit",
      tiltDeg: -10,
      orbits: [
        [114, 50],
        [162, 71],
        [210, 92],
      ],
      wakeLen: 0.34,
      speedMul: 1.05,
    };
  }
  if (species === "binary") {
    let raw = (meta?.binaryTiltDeg ?? 20) % 180;
    if (raw > 90) raw -= 180;
    return {
      mode: "orbit",
      tiltDeg: clamp(raw * 0.55, -26, 26),
      orbits: [
        [118, 48],
        [166, 68],
        [212, 86],
      ],
      wakeLen: 0.36,
      speedMul: 1.05,
    };
  }
  // Planet: default Keplerian orbits gently harmonized with Saturn ring tilt
  const tiltDeg = meta
    ? clamp(meta.planetTiltDeg * 0.65, -22, 22)
    : BASE_TILT_DEG;
  return {
    mode: "orbit",
    tiltDeg,
    orbits: ORBITS,
    wakeLen: 0.32,
    speedMul: 1,
  };
}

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
  tiltDeg: number,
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
  steps = 32,
): string {
  if (Math.abs(endRad - startRad) < 1e-4) return "";
  let d = "";
  for (let i = 0; i <= steps; i++) {
    const a = startRad + ((endRad - startRad) * i) / steps;
    const [x, y] = ellipsePoint(rx, ry, a, tiltDeg);
    d += `${i === 0 ? "M" : "L"}${x.toFixed(1)} ${y.toFixed(1)}`;
  }
  return d;
}

export function createStarChartSim(
  moonCount: number,
  options?: { settled?: boolean; fastReveal?: boolean },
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
    bodySpinDeg: 0,
    bodyPhase: 0,
    pulseAge: 9,
    devicesPulse: 0,
    rings: slots.map((s) => s.ring),
    angles: slots.map((s) => s.initialAngle),
  };
}

export function syncMoonCount(
  state: StarChartSimState,
  moonCount: number,
): void {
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
  dt: number,
): void {
  const safeDt = Math.min(0.05, Math.max(0, dt));
  const cfg = getSpeciesSystemConfig(input.species, input.meta);
  state.runningTime += safeDt;
  state.genesisTime = Math.min(
    GENESIS_DURATION + 0.5,
    state.genesisTime + safeDt * state.ceremonyRate,
  );

  const ptrEase = 1 - Math.exp(-safeDt * 6.2);
  state.pointerX += (input.pointerTargetX - state.pointerX) * ptrEase;
  state.pointerY += (input.pointerTargetY - state.pointerY) * ptrEase;

  const targetTimeScale =
    input.hoveredMoonIndex !== null ? 0.08 : input.sealEngaged ? 0.3 : 1.0;
  const scaleEase = 1 - Math.exp(-safeDt * 6.8);
  state.timeScale += (targetTimeScale - state.timeScale) * scaleEase;

  const targetSeal = input.sealEngaged ? 1 : 0;
  const sealEase = 1 - Math.exp(-safeDt * 7.8);
  state.sealOpen += (targetSeal - state.sealOpen) * sealEase;

  state.pulseAge += safeDt;
  state.bodySpinDeg += (input.sealEngaged ? 44 : 8) * safeDt;
  state.bodyPhase += (input.sealEngaged ? 3.0 : 0.7) * safeDt;

  if (state.devicesPulse > 0) {
    state.devicesPulse = Math.max(0, state.devicesPulse - safeDt * 1.45);
  }

  const isOrbital = cfg.mode === "orbit" || cfg.mode === "ecliptic";
  for (let i = 0; i < state.angles.length; i++) {
    const ring = state.rings[i] ?? i % ORBITS.length;
    const speed = isOrbital ? ORBIT_SPEEDS[ring] * cfg.speedMul : 0.48;
    state.angles[i] += speed * safeDt * state.timeScale;
  }
}

export function buildStarChartFrame(
  state: StarChartSimState,
  input: StarChartSimInput,
  reducedMotion = false,
): StarChartRenderFrame {
  const cfg = getSpeciesSystemConfig(input.species, input.meta);
  const gPlanet = reducedMotion
    ? 1
    : easeOutCubic((state.genesisTime - 0.04) / 0.5);
  const gMoons = reducedMotion
    ? 1
    : easeOutCubic((state.genesisTime - 0.72) / 0.5);

  const tiltDeg = reducedMotion
    ? cfg.tiltDeg
    : cfg.tiltDeg + state.pointerX * 2.0;
  const tiltYScale = reducedMotion ? 1 : 1 + state.pointerY * 0.04;
  const floatY = reducedMotion ? 0 : Math.sin(state.runningTime * 1.25) * 1.5;

  const sealOpacity = reducedMotion
    ? input.sealEngaged
      ? 1
      : 0
    : state.sealOpen;
  const sealScale = 0.92 + sealOpacity * 0.08;
  const sealRotationDeg = reducedMotion
    ? 0
    : state.runningTime * 4.2 + (1 - sealOpacity) * -14;

  const isOrbital = cfg.mode === "orbit" || cfg.mode === "ecliptic";
  const hoveredRing =
    isOrbital && input.hoveredMoonIndex !== null
      ? (state.rings[input.hoveredMoonIndex] ??
        input.hoveredMoonIndex % ORBITS.length)
      : null;

  const orbits: OrbitRenderFrame[] = cfg.orbits.map(([rx, ryBase], i) => {
    if (!isOrbital) {
      return {
        backPath: "",
        frontPath: "",
        focused: false,
        dimmed: false,
        visible: false,
        subtle: false,
      };
    }
    const ry = ryBase * tiltYScale;
    const sweep = reducedMotion
      ? 1
      : easeOutCubic((state.genesisTime - (0.24 + i * 0.13)) / 0.68);
    const backEnd = Math.PI + Math.PI * Math.min(1, sweep * 1.15);
    const frontEnd = Math.PI * Math.min(1, Math.max(0, (sweep - 0.1) / 0.9));
    return {
      backPath:
        sweep > 0.01
          ? ellipseArcPath(rx, ry, Math.PI, backEnd, tiltDeg, 32)
          : "",
      frontPath:
        frontEnd > 0.01 ? ellipseArcPath(rx, ry, 0, frontEnd, tiltDeg, 32) : "",
      focused: hoveredRing === i,
      dimmed: hoveredRing !== null && hoveredRing !== i,
      visible: true,
      subtle: Boolean(cfg.subtleOrbits),
    };
  });

  const pulseBoost =
    !reducedMotion && state.devicesPulse > 0
      ? Math.sin(state.devicesPulse * Math.PI) * 0.15
      : 0;

  const dense = state.angles.length >= 4;
  const thisDeviceIndex = input.thisDeviceIndex ?? 0;

  const moons: MoonRenderFrame[] = state.angles.map((angle, i) => {
    const ring = state.rings[i] ?? i % ORBITS.length;
    let x = CHART_CX;
    let y = CHART_CY;
    let depth = 1;
    let isFront = true;
    let wakePath = "";
    let wakeOpacity = 0;

    if (cfg.mode === "formation" && cfg.slots) {
      const [su, sv] = cfg.slots[i % cfg.slots.length];
      const ha = cfg.headAngleRad ?? (42 * Math.PI) / 180;
      const hx = Math.cos(ha);
      const hy = Math.sin(ha);
      const nx = -hy;
      const ny = hx;
      const glide = reducedMotion
        ? 0
        : Math.sin(angle + i * 1.1) * 11 + sealOpacity * 5;
      const sway = reducedMotion ? 0 : Math.cos(angle * 0.7 + i) * 3.5;
      const rawX =
        CHART_CX +
        hx * (su + glide) +
        nx * (sv + sway) +
        (reducedMotion ? 0 : state.pointerX * 2.5);
      const rawY =
        CHART_CY +
        hy * (su + glide) +
        ny * (sv + sway) +
        (reducedMotion ? 0 : state.pointerY * 2.0);
      // Strict safe-box clamp so escort meteor head + up-left tail NEVER overflow 520x300!
      x = clamp(rawX, COMET_SAFE_BOUNDS.minX, COMET_SAFE_BOUNDS.maxX);
      y = clamp(rawY, COMET_SAFE_BOUNDS.minY, COMET_SAFE_BOUNDS.maxY);
    } else if (
      (cfg.mode === "lunar-stars" || cfg.mode === "starmap") &&
      cfg.slots
    ) {
      const [sx, sy] = cfg.slots[i % cfg.slots.length];
      const driftX = reducedMotion
        ? 0
        : Math.cos(angle + i * 1.7) * 7.5 + state.pointerX * 3.0;
      const driftY = reducedMotion
        ? 0
        : Math.sin(angle * 0.85 + i * 2.1) * 6.5 + state.pointerY * 2.4;
      x = clamp(
        CHART_CX + sx + driftX,
        SKY_SAFE_BOUNDS.minX,
        SKY_SAFE_BOUNDS.maxX,
      );
      y = clamp(
        CHART_CY + sy + driftY,
        SKY_SAFE_BOUNDS.minY,
        SKY_SAFE_BOUNDS.maxY,
      );
    } else {
      const [rx, ryBase] = cfg.orbits[ring];
      const ry = ryBase * tiltYScale;
      [x, y] = ellipsePoint(rx, ry, angle, tiltDeg);
      depth = Math.sin(angle);
      isFront = reducedMotion ? true : depth >= 0;
      const focused = input.hoveredMoonIndex === i;
      const otherDimmed = input.hoveredMoonIndex !== null && !focused;
      const wakeSpan = focused ? cfg.wakeLen * 1.6 : cfg.wakeLen;
      wakePath =
        !reducedMotion && gMoons > 0.45 && wakeSpan > 0
          ? ellipseArcPath(rx, ry, angle - wakeSpan, angle - 0.04, tiltDeg, 12)
          : "";
      wakeOpacity =
        (focused ? 0.82 : otherDimmed ? 0.08 : isFront ? 0.4 : 0.18) * gMoons;
    }

    const focused = input.hoveredMoonIndex === i;
    const otherDimmed = input.hoveredMoonIndex !== null && !focused;
    const persp = reducedMotion || !isOrbital ? 1 : 0.955 + depth * 0.085;
    const focusScale = focused ? (dense ? 1.24 : 1.15) : 1 + pulseBoost;
    const scale = persp * focusScale * gMoons;
    const baseOpacity = focused ? 1 : otherDimmed ? 0.32 : isFront ? 1 : 0.78;
    const opacity = baseOpacity * gMoons;

    const labelFlip = x > CHART_W - 144;
    const labelOffset = i === thisDeviceIndex ? 24 : 19;
    const labelX = labelFlip ? x - labelOffset : x + labelOffset;
    const distToCenter = Math.hypot(x - CHART_CX, y - CHART_CY);
    const occluded =
      !reducedMotion && isOrbital && !isFront && distToCenter < 70;

    const showLabel = !dense
      ? true
      : focused || (input.hoveredMoonIndex === null && i === thisDeviceIndex);
    const labelOpacity = !showLabel
      ? 0
      : (occluded && !focused ? 0.16 : otherDimmed ? 0.3 : 1) * gMoons;

    // Nearest constellation star for Star-Map chords
    let anchorStar: [number, number] = [CHART_CX, CHART_CY];
    if (cfg.worldStars && cfg.worldStars.length > 0) {
      let bestDist = Infinity;
      for (const s of cfg.worldStars) {
        const dd = Math.hypot(x - s[0], y - s[1]);
        if (dd < bestDist) {
          bestDist = dd;
          anchorStar = [s[0], s[1]];
        }
      }
    }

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
      anchorStar,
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
    anchorStar: [CHART_CX, CHART_CY] as [number, number],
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
      anchorStar: focusedMoon.anchorStar,
    };
  }

  return {
    tiltDeg,
    planetX: reducedMotion ? CHART_CX : CHART_CX + state.pointerX * 2.4,
    planetY: reducedMotion
      ? CHART_CY
      : CHART_CY + floatY + state.pointerY * 2.0,
    planetScale: (0.8 + 0.2 * gPlanet) * (1 + sealOpacity * 0.055),
    planetOpacity: gPlanet,
    sealOpacity,
    sealScale,
    sealRotationDeg,
    dustOffsetX: reducedMotion ? 0 : -state.pointerX * 3.8,
    dustOffsetY: reducedMotion ? 0 : -state.pointerY * 2.8,
    dustReveal: gPlanet,
    sparkleOffsetX: reducedMotion ? 0 : state.pointerX * 4.2,
    sparkleOffsetY: reducedMotion ? 0 : state.pointerY * 3.2,
    mode: cfg.mode,
    orbits,
    moons,
    tether,
  };
}

function diamondPathD(rx: number, ry: number): string {
  return `M0 ${f(-ry)} L${f(rx)} 0 L0 ${f(ry)} L${f(-rx)} 0 Z`;
}

function quadPoint(
  x0: number,
  y0: number,
  cx: number,
  cy: number,
  x1: number,
  y1: number,
  u: number,
): [number, number] {
  const inv = 1 - u;
  return [
    inv * inv * x0 + 2 * inv * u * cx + u * u * x1,
    inv * inv * y0 + 2 * inv * u * cy + u * u * y1,
  ];
}

/**
 * Generates subtle sky guide markup tailored to non-orbital / ecliptic species
 * (Comet parallel slipstream lines, Moon halos, Constellation celestial grid,
 * Eclipse ecliptic axis).
 */
export function buildSkyGuidesMarkup(
  species: CelestialKindName,
  meta?: CelestialMeta | null,
): string {
  const INK = "currentColor";
  if (species === "comet") {
    const a = meta?.cometTailRad ?? (222 * Math.PI) / 180;
    const dx = Math.cos(a) * 195;
    const dy = Math.sin(a) * 195;
    const nx = -Math.sin(a);
    const ny = Math.cos(a);
    return [-78, -40, 44, 80]
      .map(
        (off) =>
          `<line x1="${f(CHART_CX + nx * off - dx)}" y1="${f(CHART_CY + ny * off - dy)}" x2="${f(CHART_CX + nx * off + dx)}" y2="${f(CHART_CY + ny * off + dy)}" stroke="${INK}" stroke-width="0.7" stroke-dasharray="4 7" opacity="0.18"/>`,
      )
      .join("");
  }
  if (species === "moon") {
    return (
      `<circle cx="${CHART_CX}" cy="${CHART_CY}" r="112" fill="none" stroke="${INK}" stroke-width="0.65" stroke-dasharray="1.5 6" opacity="0.22"/>` +
      `<circle cx="${CHART_CX}" cy="${CHART_CY}" r="168" fill="none" stroke="${INK}" stroke-width="0.65" stroke-dasharray="1.5 8" opacity="0.14"/>`
    );
  }
  if (species === "constellation") {
    return (
      `<circle cx="${CHART_CX}" cy="${CHART_CY}" r="118" fill="none" stroke="${INK}" stroke-width="0.7" stroke-dasharray="1.5 5" opacity="0.24"/>` +
      `<circle cx="${CHART_CX}" cy="${CHART_CY}" r="176" fill="none" stroke="${INK}" stroke-width="0.7" stroke-dasharray="1.5 6" opacity="0.18"/>` +
      `<line x1="${CHART_CX}" y1="16" x2="${CHART_CX}" y2="284" stroke="${INK}" stroke-width="0.6" stroke-dasharray="2 6" opacity="0.14"/>` +
      `<line x1="24" y1="${CHART_CY}" x2="496" y2="${CHART_CY}" stroke="${INK}" stroke-width="0.6" stroke-dasharray="2 6" opacity="0.14"/>`
    );
  }
  if (species === "eclipse") {
    return `<line x1="22" y1="${CHART_CY + 24}" x2="498" y2="${CHART_CY - 24}" stroke="${INK}" stroke-width="0.7" stroke-dasharray="2 5" opacity="0.22"/>`;
  }
  return "";
}

/**
 * Generates the species-tailored SVG markup for a single device companion node
 * (centered at local `0, 0`), preserving unified permission grammar across all
 * 8 celestial species.
 */
export function buildCompanionNodeMarkup(
  species: CelestialKindName,
  options: {
    thisDevice: boolean;
    isFull: boolean;
    dense: boolean;
    ultraDense?: boolean;
    index: number;
    runningTime: number;
    reducedMotion: boolean;
    tailAngleRad?: number;
    tiltDeg?: number;
  },
): string {
  const K = "#111111";
  const INK = "currentColor";
  const BG = "var(--identity-chart-bg)";
  const {
    thisDevice,
    isFull,
    dense,
    ultraDense = false,
    index,
    runningTime,
    reducedMotion,
  } = options;
  const dash = isFull ? "" : ' stroke-dasharray="3 2"';

  if (species === "comet") {
    const a = options.tailAngleRad ?? (222 * Math.PI) / 180;
    const len = thisDevice ? 36 : isFull ? 29 : 23;
    const r = thisDevice
      ? 9.5
      : isFull
        ? dense
          ? 7.2
          : 7.8
        : dense
          ? 6.2
          : 6.8;
    const tx = Math.cos(a) * len;
    const ty = Math.sin(a) * len;
    const ox = -Math.sin(a) * 4.0;
    const oy = Math.cos(a) * 4.0;
    const tail =
      `<line x1="0" y1="0" x2="${f(tx)}" y2="${f(ty)}" stroke="${INK}" stroke-width="${thisDevice ? 2.0 : 1.45}" stroke-linecap="round" opacity="0.65"${isFull ? "" : ' stroke-dasharray="3 3"'}/>` +
      `<line x1="${f(ox * 0.3)}" y1="${f(oy * 0.3)}" x2="${f(tx * 0.72 + ox)}" y2="${f(ty * 0.72 + oy)}" stroke="${INK}" stroke-width="0.85" stroke-linecap="round" opacity="0.34"/>` +
      `<line x1="${f(-ox * 0.3)}" y1="${f(-oy * 0.3)}" x2="${f(tx * 0.72 - ox)}" y2="${f(ty * 0.72 - oy)}" stroke="${INK}" stroke-width="0.85" stroke-linecap="round" opacity="0.34"/>`;
    if (thisDevice) {
      return (
        `${tail}<circle cx="0" cy="0" r="13.5" fill="none" stroke="${INK}" stroke-width="0.95" stroke-dasharray="3 2.5" opacity="0.75"/>` +
        `<circle cx="0" cy="0" r="${r}" fill="#FFE666" stroke="${K}" stroke-width="2.2"/>`
      );
    }
    return `${tail}<circle cx="0" cy="0" r="${f(r + 2)}" fill="${BG}" opacity="0.9"/><circle cx="0" cy="0" r="${r}" fill="${BG}" stroke="${INK}" stroke-width="2"${dash}/>`;
  }

  if (species === "moon") {
    const s = thisDevice ? 13 : isFull ? (dense ? 9.4 : 10.5) : dense ? 8.2 : 9;
    const breathe = reducedMotion
      ? 1
      : 1 + Math.sin(runningTime * 2.1 + index * 1.4) * 0.06;
    const rot = reducedMotion ? 0 : runningTime * 10;
    if (thisDevice) {
      return (
        `<g transform="scale(${breathe.toFixed(3)})">` +
        `<circle cx="0" cy="0" r="16.5" fill="none" stroke="${INK}" stroke-width="0.9" stroke-dasharray="2 3.5" opacity="0.65" transform="rotate(${f(rot)})"/>` +
        `<path d="${sparkPathD(s + 2.5, 0.28)}" fill="${BG}" opacity="0.9"/>` +
        `<path d="${sparkPathD(s, 0.28)}" fill="#FFE666" stroke="${K}" stroke-width="1.9" stroke-linejoin="round"/>` +
        `</g>`
      );
    }
    return (
      `<g transform="scale(${breathe.toFixed(3)})">` +
      `<path d="${sparkPathD(s + 2, 0.28)}" fill="${BG}" opacity="0.9"/>` +
      `<path d="${sparkPathD(s, 0.28)}" fill="${BG}" stroke="${INK}" stroke-width="1.8" stroke-linejoin="round"${dash}/>` +
      `</g>`
    );
  }

  if (species === "galaxy") {
    const r = thisDevice
      ? 9.5
      : isFull
        ? dense
          ? 7.2
          : 7.8
        : dense
          ? 6.2
          : 6.8;
    const cSpin =
      ((reducedMotion ? 0 : runningTime * (thisDevice ? 22 : 14)) +
        index * 70) *
      (Math.PI / 180);
    const sats = [0, 1, 2]
      .map((k) => {
        const ca = cSpin + k * 2.094;
        const dist = r + (k === 0 ? 7.2 : 6.0);
        return `<circle cx="${f(Math.cos(ca) * dist)}" cy="${f(Math.sin(ca) * dist * 0.72)}" r="${k === 0 ? 1.75 : 1.25}" fill="${INK}" opacity="0.72"/>`;
      })
      .join("");
    const halo = `<ellipse cx="0" cy="0" rx="${f(r + 8)}" ry="${f((r + 8) * 0.68)}" fill="none" stroke="${INK}" stroke-width="0.7" stroke-dasharray="1.5 3.5" opacity="0.4" transform="rotate(${f(options.tiltDeg ?? -10)})"/>`;
    if (thisDevice) {
      return `${halo}${sats}<circle cx="0" cy="0" r="${f(r + 2)}" fill="${BG}" opacity="0.88"/><circle cx="0" cy="0" r="${r}" fill="#FFE666" stroke="${K}" stroke-width="2.2"/>`;
    }
    return `${halo}${sats}<circle cx="0" cy="0" r="${f(r + 2)}" fill="${BG}" opacity="0.88"/><circle cx="0" cy="0" r="${r}" fill="${BG}" stroke="${INK}" stroke-width="2"${dash}/>`;
  }

  if (species === "eclipse") {
    const s = thisDevice ? 12.5 : isFull ? (dense ? 9 : 10) : dense ? 7.8 : 8.8;
    if (thisDevice) {
      return (
        `<path d="${diamondPathD(s + 5.5, s + 5.5)}" fill="none" stroke="${INK}" stroke-width="0.9" stroke-dasharray="3 2.5" opacity="0.7"/>` +
        `<path d="${diamondPathD(s + 2, s + 2)}" fill="${BG}" opacity="0.92"/>` +
        `<path d="${diamondPathD(s, s)}" fill="#FFE666" stroke="${K}" stroke-width="2.1" stroke-linejoin="round"/>` +
        `<circle cx="0" cy="0" r="2.1" fill="${K}"/>`
      );
    }
    return (
      `<path d="${diamondPathD(s + 2, s + 2)}" fill="${BG}" opacity="0.9"/>` +
      `<path d="${diamondPathD(s, s)}" fill="${BG}" stroke="${INK}" stroke-width="1.95" stroke-linejoin="round"${dash}/>` +
      `<circle cx="0" cy="0" r="1.5" fill="${INK}" opacity="0.7"/>`
    );
  }

  if (species === "constellation") {
    const s = thisDevice ? 13 : isFull ? (dense ? 9.4 : 10.5) : dense ? 8.2 : 9;
    const rot = reducedMotion ? 0 : runningTime * 12;
    if (thisDevice) {
      return (
        `<circle cx="0" cy="0" r="15.5" fill="none" stroke="${INK}" stroke-width="0.95" stroke-dasharray="3 2.5" transform="rotate(${f(rot)})"/>` +
        `<circle cx="0" cy="0" r="11" fill="#FFE666" stroke="${K}" stroke-width="2.1"/>` +
        `<path d="${sparkPathD(5.5, 0.24)}" fill="${K}"/>`
      );
    }
    if (isFull) {
      return `<path d="${sparkPathD(s + 2, 0.25)}" fill="${BG}"/><path d="${sparkPathD(s, 0.25)}" fill="${BG}" stroke="${INK}" stroke-width="1.85" stroke-linejoin="round"/>`;
    }
    return `<circle cx="0" cy="0" r="8.5" fill="${BG}"/><circle cx="0" cy="0" r="7.2" fill="${BG}" stroke="${INK}" stroke-width="1.8" stroke-dasharray="3 2"/><circle cx="0" cy="0" r="2" fill="${INK}"/>`;
  }

  if (species === "sun") {
    const r = thisDevice
      ? 10.5
      : isFull
        ? dense
          ? 8.2
          : 9.4
        : dense
          ? 7.2
          : 8.2;
    if (thisDevice) {
      return (
        `<ellipse cx="0" cy="0" rx="18" ry="5.5" fill="none" stroke="${INK}" stroke-width="1.6" transform="rotate(-18)" opacity="0.82"/>` +
        `<circle cx="0" cy="0" r="${f(r + 2)}" fill="${BG}" opacity="0.92"/>` +
        `<circle cx="0" cy="0" r="${r}" fill="#FFE666" stroke="${K}" stroke-width="2.3"/>` +
        `<path d="M -18 0 A 18 5.5 0 0 0 18 0" fill="none" stroke="${INK}" stroke-width="1.8" transform="rotate(-18)"/>`
      );
    }
    return `<circle cx="0" cy="0" r="${f(r + 2.4)}" fill="${BG}" opacity="0.9"/><circle cx="0" cy="0" r="${r}" fill="${BG}" stroke="${INK}" stroke-width="2.1"${dash}/>`;
  }

  // Planet & Binary: classic engraved moons
  const r = isFull
    ? ultraDense
      ? 7.8
      : dense
        ? 8.6
        : 10
    : ultraDense
      ? 6.8
      : dense
        ? 7.4
        : 8.5;
  if (thisDevice) {
    const rot = reducedMotion ? 0 : runningTime * 14;
    return (
      `<circle cx="0" cy="0" r="18" fill="none" stroke="${INK}" stroke-width="1" stroke-dasharray="4 2.5" transform="rotate(${f(rot)})"/>` +
      `<circle cx="0" cy="0" r="14" fill="${BG}" opacity="0.92"/>` +
      `<circle cx="0" cy="0" r="12" fill="#FFE666" stroke="${K}" stroke-width="2.5"/>`
    );
  }
  return `<circle cx="0" cy="0" r="${f(r + 2.4)}" fill="${BG}" opacity="0.9"/><circle cx="0" cy="0" r="${r}" fill="${BG}" stroke="${INK}" stroke-width="2.15"${dash}/>`;
}

/**
 * Generates the species-tailored SVG connection markup when hovering a device
 * companion (3-Body Gravity Triangle for Binary, Umbra Tangent Cone for
 * Eclipse, Curved Spiral Stream for Galaxy, Slipstream Tailwind Arc for Comet,
 * Moonbeam Arc for Moon, Gold Starlight Relay for Constellation, Solar Wind
 * Cone for Sun, Sightline Tether for Planet).
 */
export function buildSpeciesConnectionMarkup(
  species: CelestialKindName,
  mx: number,
  my: number,
  runningTime: number,
  reducedMotion: boolean,
  ctx: {
    binaryStar1: [number, number];
    binaryStar2: [number, number];
    tailAngleRad: number;
    anchorStar: [number, number];
  },
): string {
  const K = "#111111";
  const INK = "currentColor";
  const tr = reducedMotion ? 0.52 : (runningTime * 0.72) % 1;
  const pktOp = reducedMotion
    ? "0.88"
    : (Math.sin(tr * Math.PI) * 0.96).toFixed(2);
  const dx = mx - CHART_CX;
  const dy = my - CHART_CY;
  const dist = Math.max(1, Math.hypot(dx, dy));
  const ux = dx / dist;
  const uy = dy / dist;
  const nx = -uy;
  const ny = ux;

  if (species === "binary") {
    const [s1x, s1y] = ctx.binaryStar1;
    const [s2x, s2y] = ctx.binaryStar2;
    const p1x = s1x + (mx - s1x) * tr;
    const p1y = s1y + (my - s1y) * tr;
    const tr2 = reducedMotion ? 0.35 : (tr + 0.5) % 1;
    const p2x = s2x + (mx - s2x) * tr2;
    const p2y = s2y + (my - s2y) * tr2;
    const p2Op = reducedMotion
      ? "0.85"
      : (Math.sin(tr2 * Math.PI) * 0.95).toFixed(2);
    return (
      `<polygon points="${f(s1x)},${f(s1y)} ${f(s2x)},${f(s2y)} ${f(mx)},${f(my)}" fill="${INK}" fill-opacity="0.045"/>` +
      `<line x1="${f(s1x)}" y1="${f(s1y)}" x2="${f(mx)}" y2="${f(my)}" stroke="${INK}" stroke-width="1.2" stroke-dasharray="3 3" opacity="0.62"/>` +
      `<line x1="${f(s2x)}" y1="${f(s2y)}" x2="${f(mx)}" y2="${f(my)}" stroke="${INK}" stroke-width="1.05" stroke-dasharray="2 3.5" opacity="0.52"/>` +
      `<circle cx="${f(p1x)}" cy="${f(p1y)}" r="2.7" fill="#FFE666" stroke="${K}" stroke-width="1.1" opacity="${pktOp}"/>` +
      `<circle cx="${f(p2x)}" cy="${f(p2y)}" r="2.2" fill="#A8E6A3" stroke="${K}" stroke-width="1" opacity="${p2Op}"/>`
    );
  }

  if (species === "eclipse") {
    const r = 23;
    const t1x = CHART_CX + nx * r;
    const t1y = CHART_CY + ny * r;
    const t2x = CHART_CX - nx * r;
    const t2y = CHART_CY - ny * r;
    const sx = CHART_CX + ux * 28;
    const sy = CHART_CY + uy * 28;
    const px = sx + (mx - sx) * tr;
    const py = sy + (my - sy) * tr;
    return (
      `<polygon points="${f(t1x)},${f(t1y)} ${f(t2x)},${f(t2y)} ${f(mx)},${f(my)}" fill="${INK}" fill-opacity="0.05"/>` +
      `<line x1="${f(t1x)}" y1="${f(t1y)}" x2="${f(mx)}" y2="${f(my)}" stroke="${INK}" stroke-width="0.85" stroke-dasharray="2 3.5" opacity="0.52"/>` +
      `<line x1="${f(t2x)}" y1="${f(t2y)}" x2="${f(mx)}" y2="${f(my)}" stroke="${INK}" stroke-width="0.85" stroke-dasharray="2 3.5" opacity="0.52"/>` +
      `<line x1="${f(sx)}" y1="${f(sy)}" x2="${f(mx)}" y2="${f(my)}" stroke="#FFE666" stroke-width="1.2" opacity="0.72"/>` +
      `<circle cx="${f(px)}" cy="${f(py)}" r="2.6" fill="#FFE666" stroke="${K}" stroke-width="1.1" opacity="${pktOp}"/>`
    );
  }

  if (species === "galaxy") {
    const bow = dist * 0.34;
    const cpx = (CHART_CX + mx) / 2 + nx * bow;
    const cpy = (CHART_CY + my) / 2 + ny * bow;
    const [px, py] = quadPoint(
      CHART_CX,
      CHART_CY,
      cpx,
      cpy,
      mx,
      my,
      0.14 + tr * 0.86,
    );
    const [px2, py2] = quadPoint(
      CHART_CX,
      CHART_CY,
      cpx,
      cpy,
      mx,
      my,
      0.14 + ((tr + 0.35) % 1) * 0.86,
    );
    return (
      `<path d="M ${CHART_CX} ${CHART_CY} Q ${f(cpx)} ${f(cpy)} ${f(mx)} ${f(my)}" fill="none" stroke="${INK}" stroke-width="1.25" stroke-dasharray="3.5 3" opacity="0.62"/>` +
      `<path d="M ${CHART_CX} ${CHART_CY} Q ${f(cpx + nx * 8)} ${f(cpy + ny * 8)} ${f(mx)} ${f(my)}" fill="none" stroke="${INK}" stroke-width="0.65" stroke-dasharray="1.5 4" opacity="0.32"/>` +
      `<circle cx="${f(px)}" cy="${f(py)}" r="2.6" fill="#FFE666" stroke="${K}" stroke-width="1.1" opacity="${pktOp}"/>` +
      `<circle cx="${f(px2)}" cy="${f(py2)}" r="1.7" fill="${INK}" opacity="0.65"/>`
    );
  }

  if (species === "comet") {
    const tx = Math.cos(ctx.tailAngleRad);
    const ty = Math.sin(ctx.tailAngleRad);
    const l1x = clamp(mx - tx * 95, 14, CHART_W - 14);
    const l1y = clamp(my - ty * 95, 14, CHART_H - 14);
    const l2x = clamp(mx + tx * 115, 14, CHART_W - 14);
    const l2y = clamp(my + ty * 115, 14, CHART_H - 14);
    const tailAnchorX = CHART_CX + tx * 24;
    const tailAnchorY = CHART_CY + ty * 24;
    const cpx = (tailAnchorX + mx) / 2 + tx * 22;
    const cpy = (tailAnchorY + my) / 2 + ty * 22;
    const [px, py] = quadPoint(tailAnchorX, tailAnchorY, cpx, cpy, mx, my, tr);
    return (
      `<line x1="${f(l1x)}" y1="${f(l1y)}" x2="${f(l2x)}" y2="${f(l2y)}" stroke="${INK}" stroke-width="1.0" stroke-dasharray="6 4" opacity="0.45"/>` +
      `<path d="M ${f(tailAnchorX)} ${f(tailAnchorY)} Q ${f(cpx)} ${f(cpy)} ${f(mx)} ${f(my)}" fill="none" stroke="${INK}" stroke-width="1.15" stroke-dasharray="3 3" opacity="0.58"/>` +
      `<circle cx="${f(px)}" cy="${f(py)}" r="2.6" fill="#FFE666" stroke="${K}" stroke-width="1.1" opacity="${pktOp}"/>`
    );
  }

  if (species === "moon") {
    const sx = CHART_CX + ux * 30;
    const sy = CHART_CY + uy * 30;
    const bow = (mx >= CHART_CX ? -1 : 1) * dist * 0.22;
    const cpx = (sx + mx) / 2 + nx * bow;
    const cpy = (sy + my) / 2 + ny * bow;
    const [px, py] = quadPoint(sx, sy, cpx, cpy, mx, my, tr);
    return (
      `<path d="M ${f(sx)} ${f(sy)} Q ${f(cpx)} ${f(cpy)} ${f(mx)} ${f(my)}" fill="none" stroke="${INK}" stroke-width="1.05" stroke-dasharray="2 3.5" opacity="0.58"/>` +
      `<circle cx="${f(px)}" cy="${f(py)}" r="2.5" fill="#FFE666" stroke="${K}" stroke-width="1" opacity="${pktOp}"/>`
    );
  }

  if (species === "constellation") {
    const [ax, ay] = ctx.anchorStar;
    const px = ax + (mx - ax) * tr;
    const py = ay + (my - ay) * tr;
    return (
      `<line x1="${f(ax)}" y1="${f(ay)}" x2="${f(mx)}" y2="${f(my)}" stroke="#FFE666" stroke-width="2.1" stroke-linecap="round" opacity="0.9"/>` +
      `<line x1="${f(ax)}" y1="${f(ay)}" x2="${f(mx)}" y2="${f(my)}" stroke="${INK}" stroke-width="0.9" stroke-dasharray="3 3" opacity="0.55"/>` +
      `<circle cx="${f(px)}" cy="${f(py)}" r="3.0" fill="#FFE666" stroke="${K}" stroke-width="1.1" opacity="${pktOp}"/>`
    );
  }

  if (species === "sun") {
    const sx = CHART_CX + ux * 24;
    const sy = CHART_CY + uy * 24;
    const spread = 9;
    const e1x = mx + nx * spread;
    const e1y = my + ny * spread;
    const e2x = mx - nx * spread;
    const e2y = my - ny * spread;
    const px = sx + (mx - sx) * tr;
    const py = sy + (my - sy) * tr;
    const tr2 = reducedMotion ? 0.25 : (tr + 0.5) % 1;
    const p2x = sx + (mx - sx) * tr2;
    const p2y = sy + (my - sy) * tr2;
    const p2Op = reducedMotion
      ? "0.75"
      : (Math.sin(tr2 * Math.PI) * 0.85).toFixed(2);
    return (
      `<polygon points="${f(sx)},${f(sy)} ${f(e1x)},${f(e1y)} ${f(e2x)},${f(e2y)}" fill="#FFE666" fill-opacity="0.16"/>` +
      `<line x1="${f(sx)}" y1="${f(sy)}" x2="${f(e1x)}" y2="${f(e1y)}" stroke="${INK}" stroke-width="0.7" stroke-dasharray="2 4" opacity="0.4"/>` +
      `<line x1="${f(sx)}" y1="${f(sy)}" x2="${f(e2x)}" y2="${f(e2y)}" stroke="${INK}" stroke-width="0.7" stroke-dasharray="2 4" opacity="0.4"/>` +
      `<circle cx="${f(px)}" cy="${f(py)}" r="2.7" fill="#FFE666" stroke="${K}" stroke-width="1.1" opacity="${pktOp}"/>` +
      `<circle cx="${f(p2x)}" cy="${f(p2y)}" r="1.8" fill="#FFE666" stroke="${K}" stroke-width="0.9" opacity="${p2Op}"/>`
    );
  }

  // Planet: classic sightline tether
  const sx = CHART_CX + ux * 36;
  const sy = CHART_CY + uy * 36;
  const px = sx + (mx - sx) * tr;
  const py = sy + (my - sy) * tr;
  return (
    `<line x1="${f(sx)}" y1="${f(sy)}" x2="${f(mx)}" y2="${f(my)}" stroke="${INK}" stroke-width="1.15" stroke-dasharray="2.5 3" opacity="0.58"/>` +
    `<circle cx="${f(px)}" cy="${f(py)}" r="2.8" fill="#FFE666" stroke="${K}" stroke-width="1.2" opacity="${pktOp}"/>`
  );
}
