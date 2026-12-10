import type { RegentState } from './RegentMark';

/** What Regent is acting out, most urgent first: working > waiting > unread > idle. */
export type RegentActivity = 'idle' | 'working' | 'waiting' | 'unread';

/** The ways Regent looks busy while coordinating, played in turn with whole loops. */
export type RegentWorkAct = 'rollCall' | 'patrol' | 'stamp' | 'review';

export const REGENT_WORK_ACTS: ReadonlyArray<{
  readonly id: RegentWorkAct;
  readonly duration: number;
}> = [
  /** Looks left, centre and right with a small nod at each, checking on every project. */
  { id: 'rollCall', duration: 7.8 },
  /** Turns the whole head slowly to one side, holds, then to the other. */
  { id: 'patrol', duration: 6.0 },
  /** Dips quickly and steadily, like stamping approvals. */
  { id: 'stamp', duration: 5.0 },
  /** Looks down at the list and reads a row left to right, nodding at its end. */
  { id: 'review', duration: 5.2 },
];

const TOTAL_WORK_DURATION = REGENT_WORK_ACTS.reduce((sum, act) => sum + act.duration, 0);

/** Seconds a change of state or working act takes to blend. */
export const REGENT_BLEND_DURATION = 0.6;

/**
 * Where the head is aiming, in the mark's 24x36 units.
 * Rotation is degrees clockwise about the head's bottom centre (12, 36);
 * `dy` moves the head down; gaze moves both eyes.
 */
export interface RegentHeadPose {
  rotation: number;
  dy: number;
  gazeX: number;
  gazeY: number;
}

export const REST_HEAD_POSE: RegentHeadPose = { rotation: 0, dy: 0, gazeX: 0, gazeY: 0 };

/** One drawn frame of Regent, in the mark's 24x36 units. */
export interface RegentFrame {
  head: RegentHeadPose;
  blink: number;
  /** Crown drop relative to its seat (negative is up in the air). */
  crownY: number;
  crownRotation: number;
  crownSlide: number;
  /** 0 at rest, up to ~0.3 on a landing impact. */
  squash: number;
  /** 0 plain, 1 brand yellow while something waits on the user. */
  gemYellow: number;
  badgeRotation: number;
}

export const REST_FRAME: RegentFrame = {
  head: REST_HEAD_POSE,
  blink: 1,
  crownY: 0,
  crownRotation: 0,
  crownSlide: 0,
  squash: 0,
  gemYellow: 0,
  badgeRotation: 0,
};

/** Geometry the engine collides against, shared with mobile RegentMotion. */
export const REGENT_GEOMETRY = {
  badgeX: 28.5,
  badgeY: 14.0,
  badgeHalf: 6.0,
  crownRight: 19.92,
  slideLimit: 5.0,
} as const;

export function resolveRegentActivity(
  working: boolean,
  waiting: boolean,
  unread = false
): RegentActivity {
  if (working) return 'working';
  if (waiting) return 'waiting';
  if (unread) return 'unread';
  return 'idle';
}

export function activityFromRegentState(state: RegentState, unread = false): RegentActivity {
  if (state === 'working') return 'working';
  if (state === 'waiting') return 'waiting';
  return unread ? 'unread' : 'idle';
}

function clamped(value: number): number {
  return Math.max(0, Math.min(1, value));
}

function smooth(value: number): number {
  const v = clamped(value);
  return v * v * (3 - 2 * v);
}

function easeInOut(value: number): number {
  const v = clamped(value);
  return v < 0.5 ? 4 * v * v * v : 1 - Math.pow(-2 * v + 2, 3) / 2;
}

function span(t: number, from: number, to: number): number {
  return clamped((t - from) / (to - from));
}

function bump(t: number, from: number, to: number): number {
  return t > from && t < to ? Math.sin(span(t, from, to) * Math.PI) : 0;
}

function wrap(t: number, period: number): number {
  return ((t % period) + period) % period;
}

/** Two slow, unrelated sines: a drift that never visibly repeats. */
function drift(t: number, scale: number): number {
  return scale * (Math.sin(0.5 * t) + 0.4 * Math.sin(0.17 * t));
}

export function mixHeadPose(
  from: RegentHeadPose,
  to: RegentHeadPose,
  amount: number
): RegentHeadPose {
  return {
    rotation: from.rotation + (to.rotation - from.rotation) * amount,
    dy: from.dy + (to.dy - from.dy) * amount,
    gazeX: from.gazeX + (to.gazeX - from.gazeX) * amount,
    gazeY: from.gazeY + (to.gazeY - from.gazeY) * amount,
  };
}

/** Which working act plays at `seconds`, and how far into it. */
export function regentWorkAct(seconds: number): {
  act: RegentWorkAct;
  elapsed: number;
  index: number;
} {
  let local = wrap(seconds, TOTAL_WORK_DURATION);
  for (let index = 0; index < REGENT_WORK_ACTS.length; index++) {
    const entry = REGENT_WORK_ACTS[index];
    if (local < entry.duration) return { act: entry.id, elapsed: local, index };
    local -= entry.duration;
  }
  return { act: 'rollCall', elapsed: 0, index: 0 };
}

function workPose(act: RegentWorkAct, t: number): RegentHeadPose {
  const base = drift(t, 0.5);
  switch (act) {
    case 'rollCall': {
      const spots = [-1.5, 0.0, 1.5];
      const local = wrap(t, 3.9);
      const index = Math.floor(local / 1.3) % 3;
      const beat = local % 1.3;
      const previous = spots[(index + 2) % 3];
      const gazeX = previous + (spots[index] - previous) * easeInOut(span(beat, 0, 0.25));
      const nod = bump(beat, 0.5, 0.85);
      return { rotation: base + gazeX * 1.2 + nod * 1.2, dy: nod * 1.4, gazeX, gazeY: 0.3 };
    }
    case 'patrol': {
      const local = wrap(t, 6.0);
      const side =
        easeInOut(span(local, 0.2, 1.1)) * (1 - easeInOut(span(local, 2.6, 3.5))) -
        easeInOut(span(local, 3.5, 4.4)) * (1 - easeInOut(span(local, 5.6, 6.0)));
      return { rotation: base - 9 * side, dy: 0, gazeX: -1.7 * side, gazeY: -0.2 };
    }
    case 'stamp': {
      const local = wrap(t, 1.25);
      const down =
        local < 0.12 ? smooth(local / 0.12) : local < 0.2 ? 1.0 : 1 - smooth(span(local, 0.2, 0.6));
      return { rotation: base + down * 1.5, dy: down * 2.4, gazeX: 0, gazeY: 1.1 };
    }
    case 'review': {
      const local = wrap(t, 2.6);
      const nod = bump(local, 1.95, 2.45);
      const gazeX = -1.3 + 2.6 * easeInOut(span(local, 0.1, 1.8));
      return { rotation: base + gazeX * 0.5 + nod * 1.2, dy: nod * 1.3, gazeX, gazeY: 1.5 };
    }
  }
}

/** Where the head aims for `activity` at `seconds`. Working acts blend smoothly. */
export function regentHeadPose(activity: RegentActivity, seconds: number): RegentHeadPose {
  switch (activity) {
    case 'idle': {
      const local = wrap(seconds, 12.0);
      const left = easeInOut(span(local, 2.0, 2.4)) * (1 - easeInOut(span(local, 4.2, 4.6)));
      const right = easeInOut(span(local, 6.5, 6.9)) * (1 - easeInOut(span(local, 7.8, 8.2)));
      // Tilting too far lets the crown slide; straightening up brings it back.
      const over = easeInOut(span(local, 9.4, 9.9)) * (1 - easeInOut(span(local, 10.6, 11.2)));
      return {
        rotation: drift(seconds, 0.6) - 5 * left + 4 * right + 11 * over,
        dy: 0,
        gazeX: -1.5 * left + 1.4 * right + 0.9 * over,
        gazeY: -0.4 * over,
      };
    }
    case 'working': {
      const { act, elapsed, index } = regentWorkAct(seconds);
      const pose = workPose(act, seconds);
      if (elapsed >= REGENT_BLEND_DURATION) return pose;
      const previous =
        REGENT_WORK_ACTS[(index + REGENT_WORK_ACTS.length - 1) % REGENT_WORK_ACTS.length];
      return mixHeadPose(
        workPose(previous.id, seconds),
        pose,
        easeInOut(elapsed / REGENT_BLEND_DURATION)
      );
    }
    case 'waiting': {
      const local = wrap(seconds, 3.6);
      const nod = bump(local, 2.0, 2.35) + bump(local, 2.45, 2.8);
      return { rotation: drift(seconds, 0.6) + nod * 2, dy: nod * 2.2, gazeX: 0, gazeY: -0.2 };
    }
    case 'unread': {
      const local = wrap(seconds, 6.5);
      const look = easeInOut(span(local, 3.0, 3.4)) * (1 - easeInOut(span(local, 5.2, 5.7)));
      const tilt = easeInOut(span(local, 3.2, 3.7)) * (1 - easeInOut(span(local, 4.9, 5.5)));
      return {
        rotation: drift(seconds, 0.6) + 12 * tilt,
        dy: 0,
        gazeX: 1.6 * look,
        gazeY: -1.2 * look,
      };
    }
  }
}

/** Gem eases from plain to brand yellow and back every 1.6s while something waits. */
export function regentGemPulse(seconds: number): number {
  return 0.5 - 0.5 * Math.cos((wrap(seconds, 1.6) / 1.6) * 2 * Math.PI);
}

/** Blinks at uneven gaps, opening slightly past round before settling, with one double blink. */
export function regentBlink(seconds: number): number {
  const local = wrap(seconds, 14.5);
  for (const start of [0.4, 3.9, 4.25, 8.6, 12.1]) {
    const elapsed = local - start;
    if (elapsed >= 0 && elapsed < 0.07) return 0.05;
    if (elapsed >= 0.07 && elapsed < 0.15) return 0.05 + 1.03 * smooth((elapsed - 0.07) / 0.08);
    if (elapsed >= 0.15 && elapsed < 0.3) return 1.08 - 0.08 * smooth((elapsed - 0.15) / 0.15);
  }
  return 1.0;
}

class Spring {
  x = 0;
  v = 0;

  reset(x = 0): void {
    this.x = x;
    this.v = 0;
  }

  step(target: number, stiffness: number, damping: number, dt: number): void {
    this.v += (stiffness * (target - this.x) - damping * this.v) * dt;
    this.x += this.v * dt;
  }
}

/**
 * Regent's motion engine (1:1 port of mobile RegentMotion.kt / RegentMotion.swift):
 * the head aims at its state's pose, blended over transitions, while the crown is a
 * physical body that rests under gravity, swings with tilt, slides when leaning, and
 * lands with a squash.
 */
export class RegentEngine {
  private activity: RegentActivity = 'idle';
  private blendFrom: RegentHeadPose = { ...REST_HEAD_POSE };
  private changedAt: number | null = null;
  private lastTime: number | null = null;
  private lastHead: RegentHeadPose = { ...REST_HEAD_POSE };
  private crownY = 0;
  private crownVelocity = 0;
  private readonly tilt = new Spring();
  private readonly slide = new Spring();
  private readonly squash = new Spring();
  private readonly badge = new Spring();
  private tint = 0;
  private pendingToss = false;
  private restPending = false;

  /** Flick the crown upward; it arcs and lands with a squash on its own. */
  toss(): void {
    this.pendingToss = true;
  }

  /** Start the next frame settled at rest (e.g. after returning from a hidden tab). */
  rest(): void {
    this.restPending = true;
  }

  frame(next: RegentActivity, seconds: number, reduced: boolean, hasBadge = false): RegentFrame {
    if (next !== this.activity) {
      this.blendFrom = this.lastHead;
      this.changedAt = seconds;
      this.activity = next;
    }
    const tintTarget = this.activity === 'waiting' ? 1.0 : 0.0;
    if (this.restPending || (this.lastTime !== null && seconds - this.lastTime > 0.5)) {
      this.settle(seconds);
    }
    if (reduced) {
      this.lastTime = seconds;
      this.tint = tintTarget;
      return { ...REST_FRAME, gemYellow: tintTarget };
    }
    const elapsed = Math.min(0.05, Math.max(0, seconds - (this.lastTime ?? seconds)));
    this.lastTime = seconds;
    const steps = 4;
    const dt = elapsed / steps;
    let head = this.lastHead;
    for (let index = 1; index <= steps; index++) {
      head = this.pose(seconds - elapsed + dt * index);
      if (dt > 0) this.stepPhysics(head, dt, hasBadge);
    }
    this.tint += (tintTarget - this.tint) * Math.min(1, elapsed * 6);
    return {
      head,
      blink: regentBlink(seconds),
      crownY: this.crownY - head.dy,
      crownRotation: this.tilt.x,
      crownSlide: this.slide.x,
      squash: Math.max(0, -this.squash.x / 60),
      gemYellow: this.tint * regentGemPulse(seconds),
      badgeRotation: this.badge.x * 0.6,
    };
  }

  private settle(time: number): void {
    const head = regentHeadPose(this.activity, time);
    this.lastHead = head;
    this.changedAt = null;
    this.crownY = head.dy;
    this.crownVelocity = 0;
    this.tilt.reset(head.rotation);
    this.slide.reset(0);
    this.squash.reset(0);
    this.badge.reset(0);
    this.pendingToss = false;
    this.restPending = false;
    this.lastTime = time;
    this.tint = this.activity === 'waiting' ? 1 : 0;
  }

  private pose(time: number): RegentHeadPose {
    const target = regentHeadPose(this.activity, time);
    if (this.changedAt === null || time - this.changedAt >= REGENT_BLEND_DURATION) return target;
    return mixHeadPose(
      this.blendFrom,
      target,
      easeInOut((time - this.changedAt) / REGENT_BLEND_DURATION)
    );
  }

  private stepPhysics(head: RegentHeadPose, dt: number, hasBadge: boolean): void {
    const headVelocity = (head.dy - this.lastHead.dy) / dt;
    this.lastHead = head;
    if (this.pendingToss) {
      this.pendingToss = false;
      this.crownVelocity = -42;
      this.squash.v += 40;
    }
    this.crownVelocity += 140 * dt;
    this.crownY += this.crownVelocity * dt;
    if (this.crownY >= head.dy) {
      if (this.crownVelocity - headVelocity > 6) {
        this.squash.v -= (this.crownVelocity - headVelocity) * 1.6;
      }
      this.crownY = head.dy;
      this.crownVelocity = headVelocity + (headVelocity - this.crownVelocity) * 0.15;
    }
    this.tilt.step(head.rotation, 140, 13, dt);
    const level = Math.abs(head.rotation) < 4;
    this.slide.v +=
      (Math.sin((this.tilt.x * Math.PI) / 180) * 60 -
        6 * this.slide.v -
        (level ? 45 * this.slide.x : 0)) *
      dt;
    this.slide.x += this.slide.v * dt;

    const badgeLeft =
      REGENT_GEOMETRY.badgeX - REGENT_GEOMETRY.badgeHalf - REGENT_GEOMETRY.crownRight;
    const right = hasBadge
      ? Math.min(REGENT_GEOMETRY.slideLimit, badgeLeft)
      : REGENT_GEOMETRY.slideLimit;
    if (this.slide.x > right) {
      if (hasBadge && right < REGENT_GEOMETRY.slideLimit && this.slide.v > 1) {
        this.badge.v += this.slide.v * 40;
      }
      this.slide.x = right;
      this.slide.v = -this.slide.v * 0.25;
    }
    if (this.slide.x < -REGENT_GEOMETRY.slideLimit) {
      this.slide.x = -REGENT_GEOMETRY.slideLimit;
      this.slide.v = -this.slide.v * 0.25;
    }
    this.squash.step(0, 320, 16, dt);
    this.badge.step(0, 180, 6, dt);
  }
}

/**
 * Checks whether reduced motion is currently active, respecting Suzent's explicit
 * `html[data-motion="reduced"|"normal"]` setting as well as OS `prefers-reduced-motion`.
 */
export function isReducedMotionActive(): boolean {
  if (typeof document === 'undefined' || typeof window === 'undefined') return false;
  const attr = document.documentElement.dataset.motion;
  if (attr === 'reduced') return true;
  if (attr === 'normal') return false;
  try {
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  } catch {
    return false;
  }
}

export function subscribeReducedMotion(onChange: (reduced: boolean) => void): () => void {
  if (typeof document === 'undefined' || typeof window === 'undefined') return () => {};
  const notify = () => onChange(isReducedMotionActive());
  const observer = new MutationObserver(notify);
  observer.observe(document.documentElement, {
    attributes: true,
    attributeFilter: ['data-motion'],
  });
  let media: MediaQueryList | null = null;
  try {
    media = window.matchMedia('(prefers-reduced-motion: reduce)');
    media.addEventListener('change', notify);
  } catch {
    media = null;
  }
  return () => {
    observer.disconnect();
    media?.removeEventListener('change', notify);
  };
}
