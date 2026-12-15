import { describe, expect, it } from 'vitest';

import { createStarChartSim, stepStarChartSim } from './starChartSim';
import {
  TOUCH_HIT_RADIUS,
  moonIndexForKey,
  nextSelection,
  pickMoonAt,
  stagePoint,
} from './starChartSelection';

describe('starChartSelection', () => {
  it('selects a tapped device, and clears on a second tap or a tap on empty space', () => {
    expect(nextSelection(null, 'mac')).toBe('mac');
    expect(nextSelection('mac', 'phone')).toBe('phone');
    expect(nextSelection('mac', 'mac')).toBeNull();
    expect(nextSelection('mac', null)).toBeNull();
    expect(nextSelection(null, null)).toBeNull();
  });

  it('finds the moon drawn for a device key, and none for a device past the moon limit', () => {
    const moons = [{ device_key: 'a' }, { device_key: 'b' }];
    expect(moonIndexForKey(moons, 'b')).toBe(1);
    expect(moonIndexForKey(moons, 'z')).toBeNull();
    expect(moonIndexForKey(moons, null)).toBeNull();
    expect(moonIndexForKey(moons, undefined)).toBeNull();
  });

  it('gives a tap to the nearest moon in reach, so overlapping targets do not steal it', () => {
    const points = [
      { x: 100, y: 100 },
      { x: 130, y: 100 },
    ];
    expect(pickMoonAt(points, 120, 100)).toBe(1);
    expect(pickMoonAt(points, 105, 100)).toBe(0);
    expect(pickMoonAt(points, 100, 100 + TOUCH_HIT_RADIUS + 1)).toBeNull();
    expect(pickMoonAt([], 0, 0)).toBeNull();
  });

  it('keeps touch targets at least 44pt across on a 360pt-wide chart', () => {
    const pointsPerUnit = 360 / 520;
    expect(TOUCH_HIT_RADIUS * 2 * pointsPerUnit).toBeGreaterThanOrEqual(44);
  });

  it('maps a tap on the stage box to viewBox units', () => {
    const rect = { left: 10, top: 20, width: 260, height: 150 };
    expect(stagePoint(140, 95, rect, 520, 300)).toEqual({ x: 260, y: 150 });
    expect(stagePoint(0, 0, { ...rect, width: 0 }, 520, 300)).toBeNull();
  });

  it('holds a selected moon still while the others would keep orbiting', () => {
    const input = {
      pointerTargetX: 0,
      pointerTargetY: 0,
      hoveredMoonIndex: 0,
      sealEngaged: false,
    };
    const paused = createStarChartSim(2, { settled: true });
    for (let i = 0; i < 120; i++) stepStarChartSim(paused, { ...input, paused: true }, 0.05);
    const before = [...paused.angles];
    for (let i = 0; i < 20; i++) stepStarChartSim(paused, { ...input, paused: true }, 0.05);
    expect(paused.angles[0]).toBeCloseTo(before[0], 3);

    const moving = createStarChartSim(2, { settled: true });
    const start = moving.angles[0];
    for (let i = 0; i < 20; i++)
      stepStarChartSim(moving, { ...input, hoveredMoonIndex: null }, 0.05);
    expect(moving.angles[0]).not.toBeCloseTo(start, 3);
  });
});
