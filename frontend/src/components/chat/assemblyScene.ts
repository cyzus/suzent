type Vector = [number, number, number];
type Point = [number, number];

export interface AssemblyMark {
  points: Point[];
  color: string;
  alpha: number;
  stroke?: boolean;
  width?: number;
}

interface Palette {
  top: string;
  right: string;
  front: string;
  edge: string;
  eyes: string;
  shadowAlpha: number;
}

const LIGHT_PALETTE: Palette = {
  top: '#3b3d40',
  right: '#1d1e20',
  front: '#090a0b',
  edge: '#46494c',
  eyes: '#f5f6f5',
  shadowAlpha: 0.11,
};

const DARK_PALETTE: Palette = {
  top: '#f4f4f5',
  right: '#a8a8b0',
  front: '#d4d4d8',
  edge: '#18181b',
  eyes: '#09090b',
  shadowAlpha: 0.34,
};

export const ASSEMBLY_CYCLE_SECONDS = 1.55;
const REDUCED_CYCLE_SECONDS = 2.6;
const HALF = 14.65;
const SLAB_HALF_Y = HALF / 3;
const SLOT_STEP = 76;

const COS_Y = Math.cos(-0.48);
const SIN_Y = Math.sin(-0.48);
const COS_X = Math.cos(0.32);
const SIN_X = Math.sin(0.32);

const CUBE_VERTICES: readonly Vector[] = [
  [-1, -1, -1],
  [1, -1, -1],
  [1, 1, -1],
  [-1, 1, -1],
  [-1, -1, 1],
  [1, -1, 1],
  [1, 1, 1],
  [-1, 1, 1],
];

const clamp = (v: number): number => Math.min(1, Math.max(0, v));
const lerp = (a: number, b: number, t: number): number => a + (b - a) * t;
const smoothstep = (v: number): number => {
  const p = clamp(v);
  return p * p * (3 - 2 * p);
};
const easeOutCubic = (v: number): number => 1 - (1 - clamp(v)) ** 3;
const easeInQuart = (v: number): number => {
  const p = clamp(v);
  return p * p * p * p;
};
const easeOutBack = (v: number, s = 2.4): number => {
  const p = clamp(v);
  return 1 + (s + 1) * (p - 1) ** 3 + s * (p - 1) ** 2;
};
const springWave = (t: number, freq: number, damp: number): number =>
  t <= 0 ? 0 : Math.exp(-damp * t) * Math.sin(freq * t);

// Anticipation pullback -> crisp launch -> damped overshoot detent settle.
const stepAdvance = (v: number): number => {
  const p = clamp(v);
  if (p < 0.15) return -0.052 * Math.sin((p / 0.15) * Math.PI);
  const k = (p - 0.15) / 0.85;
  if (k < 0.68) return lerp(-0.015, 1.042, easeOutCubic(k / 0.68));
  const u = (k - 0.68) / 0.32;
  return 1 + 0.042 * Math.cos(u * Math.PI * 1.5) * (1 - u);
};

const stepLean = (v: number): number => {
  const p = clamp(v);
  if (p <= 0 || p >= 1) return 0;
  if (p < 0.15) return 0.055 * Math.sin((p / 0.15) * Math.PI);
  if (p < 0.72) return -0.072 * Math.sin(((p - 0.15) / 0.57) * Math.PI);
  return 0.025 * springWave((p - 0.72) * 3.8, 19, 6);
};

const rotateIso = ([x, y, z]: Vector): Vector => {
  const a = x * COS_Y + z * SIN_Y;
  const b = -x * SIN_Y + z * COS_Y;
  return [a, y * COS_X - b * SIN_X, y * SIN_X + b * COS_X];
};

const rotateZ = ([x, y, z]: Vector, rz: number): Vector => {
  if (rz === 0) return [x, y, z];
  const c = Math.cos(rz);
  const s = Math.sin(rz);
  return [x * c - y * s, x * s + y * c, z];
};

// Keep projection, timing, and draw order aligned with the native mobile scenes.
export function assemblyFrame(seconds: number, reduced = false, dark = false): AssemblyMark[] {
  const safeSeconds = Math.max(0, seconds);
  const palette = dark ? DARK_PALETTE : LIGHT_PALETTE;
  const marks: AssemblyMark[] = [];

  const project = (v: Vector, center: number): Point => {
    const q = rotateIso(v);
    return [center + q[0], 56 - q[1]];
  };

  const shadow = (center: number, rx: number, alpha: number): void => {
    const clampedAlpha = clamp(alpha);
    if (clampedAlpha <= 0) return;
    marks.push({
      points: Array.from(
        { length: 24 },
        (_, i) =>
          [
            center + rx * Math.cos((i * Math.PI) / 12),
            81 + 2.1 * Math.sin((i * Math.PI) / 12),
          ] as Point
      ),
      color: '#000',
      alpha: clampedAlpha,
    });
  };

  const box = (
    center: number,
    half: Vector,
    offset: Vector = [0, 0, 0],
    scale: Vector = [1, 1, 1],
    rz = 0,
    alpha = 1,
    eyes = 0
  ): void => {
    const clampedAlpha = clamp(alpha);
    if (clampedAlpha <= 0) return;
    const [hx, hy, hz] = half;
    const [sx, sy, sz] = scale;
    const [ox, oy, oz] = offset;
    const vertices = CUBE_VERTICES.map(([vx, vy, vz]) => {
      const rotated = rotateZ([vx * hx * sx, vy * hy * sy, vz * hz * sz], rz);
      return project([rotated[0] + ox, rotated[1] + oy, rotated[2] + oz], center);
    });
    const faces: [readonly number[], string][] = [
      [[3, 2, 6, 7], palette.top],
      [[1, 5, 6, 2], palette.right],
      [[4, 7, 6, 5], palette.front],
    ];
    for (const [indices, color] of faces) {
      const points = indices.map((i) => vertices[i]);
      marks.push({ points, color, alpha: clampedAlpha });
      marks.push({ points, color: palette.edge, alpha: clampedAlpha, stroke: true, width: 0.75 });
    }
    if (eyes > 0.005) {
      for (const ex of [-0.42, 0.42]) {
        const positions: Point[] = [
          [ex - 0.16, 0.22 - eyes / 2],
          [ex + 0.16, 0.22 - eyes / 2],
          [ex + 0.16, 0.22 + eyes / 2],
          [ex - 0.16, 0.22 + eyes / 2],
        ];
        marks.push({
          points: positions.map(([px, py]) => {
            const rotated = rotateZ([px * hx * sx, py * hy * sy, 1.015 * hz * sz], rz);
            return project([rotated[0] + ox, rotated[1] + oy, rotated[2] + oz], center);
          }),
          color: palette.eyes,
          alpha: clampedAlpha,
        });
      }
    }
  };

  if (reduced) {
    // Reduced motion skips slab drops and bounce: finished robots rest, then glide one slot.
    const advance = smoothstep(((safeSeconds % REDUCED_CYCLE_SECONDS) - 1.8) / 0.8) * SLOT_STEP;
    for (let slot = -3; slot <= 2; slot++) {
      const center = 160 + slot * SLOT_STEP + advance;
      if (center < -35 || center > 355) continue;
      shadow(center, 17, palette.shadowAlpha);
      box(center, [HALF, HALF, HALF], [0, 0, 0], [1, 1, 1], 0, 1, 0.22);
    }
    return marks;
  }

  const p = (safeSeconds % ASSEMBLY_CYCLE_SECONDS) / ASSEMBLY_CYCLE_SECONDS;
  const advP = p > 0.58 ? (p - 0.58) / 0.42 : 0;
  const advance = stepAdvance(advP) * SLOT_STEP;
  const lean = stepLean(advP);

  for (let slot = -3; slot <= 2; slot++) {
    const center = 160 + slot * SLOT_STEP + advance;
    if (center < -35 || center > 355) continue;

    if (slot < 0) {
      shadow(center, 16, palette.shadowAlpha * 0.85);
      box(center, [HALF, SLAB_HALF_Y, HALF], [0, -HALF + SLAB_HALF_Y, 0], [1, 1, 1], lean);
      continue;
    }

    if (slot > 0) {
      shadow(center, 17, palette.shadowAlpha);
      box(center, [HALF, HALF, HALF], [0, 0, 0], [1, 1, 1], lean, 1, 0.22);
      continue;
    }

    if (p < 0.34) {
      const s1 = clamp(p / 0.19);
      const s2 = clamp((p - 0.16) / 0.18);
      const hit1 = p > 0.19 ? springWave((p - 0.19) * 5, 22, 9) : 0;
      shadow(center, lerp(16, 17.5, p / 0.34), palette.shadowAlpha);

      const bSy = 1 - Math.max(0, hit1) * 0.14;
      const bSx = 1 / Math.sqrt(bSy);
      box(center, [HALF, SLAB_HALF_Y, HALF], [0, -HALF + SLAB_HALF_Y * bSy, 0], [bSx, bSy, bSx]);

      if (p > 0.01) {
        const drop1 = (1 - s1 ** 2.6) * 26;
        const mSy = p > 0.19 ? 1 - Math.max(0, hit1) * 0.16 : 1;
        const mSx = 1 / Math.sqrt(mSy);
        box(
          center,
          [HALF, SLAB_HALF_Y, HALF],
          [0, drop1 - (1 - mSy) * 2, 0],
          [mSx, mSy, mSx],
          0,
          clamp(s1 / 0.22)
        );
      }

      if (p > 0.16) {
        const drop2 = (1 - easeInQuart(s2)) * 28;
        box(
          center,
          [HALF, SLAB_HALF_Y, HALF],
          [0, HALF - SLAB_HALF_Y + drop2, 0],
          [1, 1, 1],
          0,
          clamp(s2 / 0.2)
        );
      }
    } else {
      const ip = clamp((p - 0.34) / 0.24);
      const sq = Math.exp(-6.5 * ip) * Math.cos(ip * Math.PI * 2.5);
      const sy = 1 - 0.2 * sq;
      const sx = 1 + 0.105 * sq;
      const oy = -(1 - sy) * HALF;

      let eyes = 0.22 * easeOutBack(clamp((p - 0.355) / 0.075), 2.4);
      if (p > 0.48 && p < 0.545) {
        eyes *= 1 - 0.88 * Math.sin(((p - 0.48) / 0.065) * Math.PI);
      }

      shadow(center, 17.5 * sx, palette.shadowAlpha * 1.15);
      box(center, [HALF, HALF, HALF], [0, oy, 0], [sx, sy, sx], lean, 1, eyes);
    }
  }

  return marks;
}
