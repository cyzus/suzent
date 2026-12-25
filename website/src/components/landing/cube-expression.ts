/** What the cube's eyes are doing. `open` is [left, right]. */
interface EyeShape {
  open: [number, number];
  width: number;
  drop: number;
  /** How far the light reaches; 1 is normal. */
  glow: number;
}

type Mood =
  "idle" | "glance" | "wink" | "squint" | "sleepy" | "wide" | "curious";

const REST: EyeShape = { open: [1, 1], width: 1, drop: 0, glow: 1 };

const SHAPES: Record<Mood, EyeShape> = {
  idle: REST,
  glance: REST,
  wink: { ...REST, open: [1, 0.12], width: 1.08 },
  squint: { ...REST, open: [0.32, 0.32], width: 1.15, glow: 0.8 },
  sleepy: { ...REST, open: [0.4, 0.4], drop: 0.55, glow: 0.5 },
  wide: { ...REST, open: [1.25, 1.25], width: 1.2, glow: 1.5 },
  curious: { ...REST, open: [1.25, 0.6], width: 1.05 },
};

const IDLE_MOODS: Mood[] = [
  "glance",
  "glance",
  "wink",
  "squint",
  "sleepy",
  "wide",
  "curious",
];

const BLINK_SECONDS = 0.2;

export interface Pointer {
  /** Offset from the cube centre, roughly -1 to 1; +y is up. */
  x: number;
  y: number;
  active: boolean;
  overCube: boolean;
}

/** Frame-rate independent approach towards a target. */
export function approach(
  current: number,
  target: number,
  rate: number,
  dt: number,
): number {
  return target + (current - target) * Math.exp(-rate * dt);
}

export class CubeExpression {
  gazeX = 0;
  gazeY = 0;
  open: [number, number] = [1, 1];
  width = 1;
  drop = 0;
  glow = 1;

  private mood: Mood = "idle";
  private moodEnds = 3.5;
  private glance = { x: 0, y: 0 };
  private reach = 1;
  private lids: [number, number] = [1, 1];
  private blinkStart = -1;
  private nextBlink = 2.2;

  update(time: number, dt: number, pointer: Pointer): void {
    if (pointer.overCube) {
      this.mood = "wide";
      this.moodEnds = time + 0.8;
    } else if (time > this.moodEnds) {
      this.changeMood(time);
    }

    const look = pointer.active
      ? pointer
      : this.mood === "glance"
        ? this.glance
        : { x: 0, y: 0 };
    this.gazeX = approach(this.gazeX, look.x, 9, dt);
    this.gazeY = approach(this.gazeY, look.y, 9, dt);

    const shape = SHAPES[this.mood];
    this.lids[0] = approach(this.lids[0], shape.open[0], 14, dt);
    this.lids[1] = approach(this.lids[1], shape.open[1], 14, dt);
    this.width = approach(this.width, shape.width, 14, dt);
    this.drop = approach(this.drop, shape.drop, 14, dt);
    this.reach = approach(this.reach, shape.glow, 6, dt);

    const lid = this.blink(time);
    const breath = 1 + 0.16 * Math.sin(time * 1.7);
    this.glow = this.reach * breath * (0.35 + 0.65 * lid);
    this.open = [this.lids[0] * lid, this.lids[1] * lid];
  }

  private changeMood(time: number): void {
    if (this.mood !== "idle") {
      this.mood = "idle";
      this.moodEnds = time + 2.5 + Math.random() * 2.5;
      return;
    }
    this.mood = IDLE_MOODS[Math.floor(Math.random() * IDLE_MOODS.length)];
    this.moodEnds = time + 1.3 + Math.random();
    this.glance = {
      x: Math.random() < 0.5 ? -1 : 1,
      y: Math.random() - 0.5,
    };
  }

  private blink(time: number): number {
    if (time > this.nextBlink) {
      this.blinkStart = time;
      this.nextBlink = time + 2.5 + Math.random() * 3.5;
    }
    const progress = (time - this.blinkStart) / BLINK_SECONDS;
    if (this.blinkStart < 0 || progress > 1) return 1;
    return Math.abs(progress * 2 - 1);
  }
}
