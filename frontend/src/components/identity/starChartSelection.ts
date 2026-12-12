/**
 * Tap-to-select for the star chart on phones: which moon a tap lands on, and how a tap changes
 * the selected device.
 */

/** Half of a 44pt touch target on a ~360pt-wide phone chart, in the 520-unit viewBox. */
export const TOUCH_HIT_RADIUS = 34;

export interface MoonPoint {
  x: number;
  y: number;
}

/** Tapping the selected device, or empty space, clears the selection; any other device takes it. */
export function nextSelection(current: string | null, tapped: string | null): string | null {
  if (tapped === null || tapped === current) return null;
  return tapped;
}

/** The moon drawn for a device key, or null when the device is not drawn (past the moon limit). */
export function moonIndexForKey(
  moons: readonly { device_key: string }[],
  key: string | null | undefined
): number | null {
  if (!key) return null;
  const index = moons.findIndex((device) => device.device_key === key);
  return index < 0 ? null : index;
}

/** The nearest moon within `radius` of a point, so overlapping targets go to the closer moon. */
export function pickMoonAt(
  points: readonly MoonPoint[],
  x: number,
  y: number,
  radius = TOUCH_HIT_RADIUS
): number | null {
  let best: number | null = null;
  let bestDistance = radius;
  points.forEach((point, index) => {
    const distance = Math.hypot(point.x - x, point.y - y);
    if (distance <= bestDistance) {
      best = index;
      bestDistance = distance;
    }
  });
  return best;
}

/** A point on the stage, in viewBox units, from a pointer position over the stage's box. */
export function stagePoint(
  clientX: number,
  clientY: number,
  rect: { left: number; top: number; width: number; height: number },
  viewWidth: number,
  viewHeight: number
): MoonPoint | null {
  if (rect.width <= 0 || rect.height <= 0) return null;
  return {
    x: ((clientX - rect.left) / rect.width) * viewWidth,
    y: ((clientY - rect.top) / rect.height) * viewHeight,
  };
}
