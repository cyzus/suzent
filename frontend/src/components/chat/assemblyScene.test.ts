import { describe, expect, it } from 'vitest';
import { ASSEMBLY_CYCLE_SECONDS, assemblyFrame } from './assemblyScene';

describe('assembly scene', () => {
  it('stacks three slabs before fusing and waking eyes on the center slot', () => {
    const eyesAt = (phase: number, dark = false) =>
      assemblyFrame(phase * ASSEMBLY_CYCLE_SECONDS, false, dark).filter(
        (mark) => mark.color === (dark ? '#09090b' : '#f5f6f5')
      );

    // Before fusion (p < 0.34), only outgoing slots (> 0) have eyes.
    const beforeFusion = eyesAt(0.2);
    // After fusion and eye pop (p = 0.44), the center slot wakes with 2 additional eye marks.
    const afterWake = eyesAt(0.44);
    expect(afterWake.length).toBe(beforeFusion.length + 2);

    // During the quick blink (p = 0.5125), center eyes shrink vertically compared to open eyes.
    const eyeHeight = (marks: ReturnType<typeof assemblyFrame>) => {
      const ys = marks[0].points.map((pt) => pt[1]);
      return Math.max(...ys) - Math.min(...ys);
    };
    const centerEyes = (phase: number) =>
      eyesAt(phase).filter((mark) => Math.abs(mark.points[0][0] - 160) < 25);
    const centerOpen = centerEyes(0.44);
    const centerBlink = centerEyes(0.5125);
    expect(centerOpen).toHaveLength(2);
    expect(centerBlink).toHaveLength(2);
    expect(eyeHeight(centerBlink)).toBeLessThan(eyeHeight(centerOpen) * 0.4);
  });

  it('inverts to high-contrast light faces and dark eyes in dark mode', () => {
    const lightMarks = assemblyFrame(0.44 * ASSEMBLY_CYCLE_SECONDS, false, false);
    const darkMarks = assemblyFrame(0.44 * ASSEMBLY_CYCLE_SECONDS, false, true);

    expect(lightMarks.some((mark) => mark.color === '#3b3d40')).toBe(true);
    expect(lightMarks.some((mark) => mark.color === '#f5f6f5')).toBe(true);
    expect(darkMarks.some((mark) => mark.color === '#f4f4f5')).toBe(true);
    expect(darkMarks.some((mark) => mark.color === '#09090b')).toBe(true);
  });

  it('moves only finished robots one slot at a time for reduced motion', () => {
    const shadows = (seconds: number) =>
      assemblyFrame(seconds, true).filter((mark) => mark.color === '#000');
    for (const seconds of [0, 1, 2.2, 2.5]) {
      const marks = assemblyFrame(seconds, true);
      expect(marks.filter((mark) => mark.color === '#f5f6f5')).toHaveLength(
        shadows(seconds).length * 2
      );
    }
    expect(assemblyFrame(1.7, true)).toEqual(assemblyFrame(0, true));
    expect(shadows(2.2).at(-1)!.points[0][0]).toBeGreaterThan(shadows(0).at(-1)!.points[0][0]);
    expect(assemblyFrame(2.6, true)).toEqual(assemblyFrame(0, true));
  });

  it('keeps geometry and opacity valid throughout multiple cycles in light and dark mode', () => {
    for (const dark of [false, true]) {
      for (let i = 0; i <= 400; i++) {
        const marks = assemblyFrame(i / 30, false, dark);
        expect(marks.every((mark) => mark.alpha >= 0 && mark.alpha <= 1)).toBe(true);
        expect(
          marks.every((mark) => mark.points.every((point) => point.every(Number.isFinite)))
        ).toBe(true);
      }
    }
  });
});
