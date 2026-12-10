import { describe, expect, it } from 'vitest';
import {
  RegentEngine,
  regentBlink,
  regentGemPulse,
  regentHeadPose,
  regentWorkAct,
  resolveRegentActivity,
} from './regentMotion';

describe('regentMotion', () => {
  it('prioritizes working > waiting > unread > idle', () => {
    expect(resolveRegentActivity(true, true, true)).toBe('working');
    expect(resolveRegentActivity(false, true, true)).toBe('waiting');
    expect(resolveRegentActivity(false, false, true)).toBe('unread');
    expect(resolveRegentActivity(false, false, false)).toBe('idle');
  });

  it('cycles through all four working acts cleanly', () => {
    expect(regentWorkAct(0.5).act).toBe('rollCall');
    expect(regentWorkAct(8.5).act).toBe('patrol');
    expect(regentWorkAct(14.5).act).toBe('stamp');
    expect(regentWorkAct(19.5).act).toBe('review');
    expect(regentWorkAct(24.5).act).toBe('rollCall');
  });

  it('blinks with a quick close and slight overshoot before settling', () => {
    expect(regentBlink(0.42)).toBeCloseTo(0.05, 2);
    expect(regentBlink(0.16 + 0.4)).toBeGreaterThan(1.0);
    expect(regentBlink(2.0)).toBe(1.0);
  });

  it('pulses the waiting gem smoothly between 0 and 1 every 1.6s', () => {
    expect(regentGemPulse(0)).toBeCloseTo(0, 4);
    expect(regentGemPulse(0.8)).toBeCloseTo(1, 4);
    expect(regentGemPulse(1.6)).toBeCloseTo(0, 4);
  });

  it('launches the crown on toss and lands with squash under gravity', () => {
    const engine = new RegentEngine();
    engine.frame('idle', 0, false, false);
    engine.toss();

    let minCrownY = 0;
    let maxSquash = 0;
    for (let i = 1; i <= 60; i++) {
      const f = engine.frame('idle', i / 60, false, false);
      if (f.crownY < minCrownY) minCrownY = f.crownY;
      if (f.squash > maxSquash) maxSquash = f.squash;
    }
    expect(minCrownY).toBeLessThan(-3);
    expect(maxSquash).toBeGreaterThan(0.02);
  });

  it('freezes motion in reduced-motion mode while keeping static waiting gem', () => {
    const engine = new RegentEngine();
    const idleFrame = engine.frame('idle', 5.0, true, false);
    expect(idleFrame.head.rotation).toBe(0);
    expect(idleFrame.crownY).toBe(0);
    expect(idleFrame.gemYellow).toBe(0);

    const waitingFrame = engine.frame('waiting', 5.0, true, false);
    expect(waitingFrame.head.rotation).toBe(0);
    expect(waitingFrame.gemYellow).toBe(1);
  });

  it('leans and bumps the unread badge when unread with badge present', () => {
    const engine = new RegentEngine();
    let maxBadgeRot = 0;
    for (let i = 0; i <= 260; i++) {
      const f = engine.frame('unread', 2.8 + i / 60, false, true);
      if (Math.abs(f.badgeRotation) > maxBadgeRot) maxBadgeRot = Math.abs(f.badgeRotation);
    }
    expect(regentHeadPose('unread', 4.2).rotation).toBeGreaterThan(8);
    expect(maxBadgeRot).toBeGreaterThan(0.5);
  });
});
