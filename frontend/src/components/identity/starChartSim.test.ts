import { describe, expect, it } from 'vitest';

import { celestialDigest } from './celestialAvatar';
import { CELESTIAL_KIND_NAMES, celestialLivingMarkup } from './celestialLiving';
import {
  BASE_TILT_DEG,
  CHART_CX,
  CHART_CY,
  CHART_H,
  CHART_W,
  COMET_SAFE_BOUNDS,
  MAX_MOONS,
  ORBITS,
  buildCompanionNodeMarkup,
  buildSpeciesConnectionMarkup,
  buildStarChartFrame,
  createStarChartSim,
  ellipseArcPath,
  ellipsePoint,
  layoutMoonSlots,
  settleStarChartSim,
  stepStarChartSim,
  truncateChartLabel,
} from './starChartSim';

describe('starChartSim', () => {
  it('places 2 moons on distinct rings and splits front/back depth by sin(angle)', () => {
    const state = createStarChartSim(2, { settled: true });
    const slots = layoutMoonSlots(2);
    expect(state.rings).toEqual([0, 1]);
    expect(state.angles[0]).toBeCloseTo(slots[0].initialAngle, 6);
    expect(state.angles[1]).toBeCloseTo(slots[1].initialAngle, 6);

    const frame = buildStarChartFrame(
      state,
      { pointerTargetX: 0, pointerTargetY: 0, hoveredMoonIndex: null, sealEngaged: false },
      false
    );

    // Moon 0 starts at -35deg (sin < 0 -> behind planet), moon 1 starts at 72deg (sin > 0 -> front)
    expect(frame.moons[0].isFront).toBe(false);
    expect(frame.moons[1].isFront).toBe(true);
    expect(frame.moons[1].scale).toBeGreaterThan(frame.moons[0].scale);
    expect(frame.orbits).toHaveLength(ORBITS.length);
    expect(frame.orbits[0].backPath.startsWith('M')).toBe(true);
    expect(frame.orbits[0].frontPath.startsWith('M')).toBe(true);
  });

  it('spaces same-ring moons evenly (180° for pairs, 120° for triples, 90° for quads)', () => {
    const slots6 = layoutMoonSlots(6);
    const byRing6 = [0, 1, 2].map((r) =>
      slots6.filter((s) => s.ring === r).map((s) => s.initialAngle)
    );
    for (const angles of byRing6) {
      expect(angles).toHaveLength(2);
      expect(Math.abs(angles[1] - angles[0])).toBeCloseTo(Math.PI, 5);
    }

    const slots9 = layoutMoonSlots(MAX_MOONS);
    const byRing9 = [0, 1, 2].map((r) =>
      slots9.filter((s) => s.ring === r).map((s) => s.initialAngle)
    );
    expect(byRing9.map((a) => a.length)).toEqual([2, 3, 4]);
    expect(byRing9[1][1] - byRing9[1][0]).toBeCloseTo((2 * Math.PI) / 3, 5);
    expect(byRing9[2][1] - byRing9[2][0]).toBeCloseTo(Math.PI / 2, 5);
  });

  it('hides non-local labels at rest when 4+ devices exist and reveals the hovered moon label', () => {
    const state = createStarChartSim(6, { settled: true });
    const restFrame = buildStarChartFrame(
      state,
      {
        pointerTargetX: 0,
        pointerTargetY: 0,
        hoveredMoonIndex: null,
        sealEngaged: false,
        thisDeviceIndex: 0,
      },
      false
    );
    expect(restFrame.moons[0].labelOpacity).toBeGreaterThan(0);
    expect(restFrame.moons.slice(1).every((m) => m.labelOpacity === 0)).toBe(true);

    const hoverFrame = buildStarChartFrame(
      state,
      {
        pointerTargetX: 0,
        pointerTargetY: 0,
        hoveredMoonIndex: 3,
        sealEngaged: false,
        thisDeviceIndex: 0,
      },
      false
    );
    expect(hoverFrame.moons[3].labelOpacity).toBe(1);
    expect(hoverFrame.moons[0].labelOpacity).toBe(0);
  });

  it('smoothly slows time and opens tether when hovering a moon', () => {
    const state = createStarChartSim(2, { settled: true });
    const hoverInput = {
      pointerTargetX: 0.4,
      pointerTargetY: -0.2,
      hoveredMoonIndex: 0,
      sealEngaged: false,
    };

    for (let i = 0; i < 40; i++) {
      stepStarChartSim(state, hoverInput, 0.03);
    }

    expect(state.timeScale).toBeLessThan(0.12);
    const frame = buildStarChartFrame(state, hoverInput, false);
    expect(frame.orbits[0].focused).toBe(true);
    expect(frame.orbits[1].dimmed).toBe(true);
    expect(frame.tether.visible).toBe(true);
    expect(frame.tether.x1).toBe(CHART_CX);
    expect(frame.tether.y1).toBe(CHART_CY);
  });

  it('unfolds the astrolabe fingerprint seal when sealEngaged is true', () => {
    const state = createStarChartSim(2, { settled: true });
    const sealInput = {
      pointerTargetX: 0,
      pointerTargetY: 0,
      hoveredMoonIndex: null,
      sealEngaged: true,
    };

    for (let i = 0; i < 30; i++) {
      stepStarChartSim(state, sealInput, 0.03);
    }

    const frame = buildStarChartFrame(state, sealInput, false);
    expect(frame.sealOpacity).toBeGreaterThan(0.9);
    expect(state.timeScale).toBeLessThan(0.5);
  });

  it('settles cleanly to static coordinates in reduced-motion mode', () => {
    const state = createStarChartSim(3, { settled: false });
    stepStarChartSim(
      state,
      { pointerTargetX: 1, pointerTargetY: -1, hoveredMoonIndex: null, sealEngaged: false },
      0.2
    );
    settleStarChartSim(state);

    const frame = buildStarChartFrame(
      state,
      { pointerTargetX: 1, pointerTargetY: -1, hoveredMoonIndex: null, sealEngaged: false },
      true
    );

    expect(frame.tiltDeg).toBe(BASE_TILT_DEG);
    expect(frame.planetX).toBe(CHART_CX);
    expect(frame.planetY).toBe(CHART_CY);
    expect(frame.planetOpacity).toBe(1);
    expect(frame.moons.every((m) => m.isFront && m.wakePath === '')).toBe(true);
  });

  it('generates valid ellipse points, arc paths, and truncated labels', () => {
    const [x, y] = ellipsePoint(112, 50, 0, BASE_TILT_DEG);
    expect(Number.isFinite(x)).toBe(true);
    expect(Number.isFinite(y)).toBe(true);
    const arc = ellipseArcPath(112, 50, 0, Math.PI, BASE_TILT_DEG, 16);
    expect(arc).not.toContain('NaN');
    expect(arc.startsWith('M')).toBe(true);
    expect(truncateChartLabel('Jessair')).toBe('Jessair');
    expect(truncateChartLabel('Suzy MacBook Pro 16 Max')).toBe('Suzy MacBook …');
  });
});

describe('celestialLivingMarkup', () => {
  it('renders all 8 frameless celestial kinds with scoped IDs, companions, connections, and zero NaN/undefined', async () => {
    const digest = await celestialDigest('08011220' + 'cd'.repeat(32));
    for (let kind = 0; kind < CELESTIAL_KIND_NAMES.length; kind++) {
      const result = celestialLivingMarkup(digest, 'testscope', kind);
      expect(result.kindName).toBe(CELESTIAL_KIND_NAMES[kind]);
      expect(result.innerMarkup).not.toContain('NaN');
      expect(result.innerMarkup).not.toContain('undefined');
      expect(result.innerMarkup).toContain('data-celestial-scope="testscope"');
      expect(result.innerMarkup).not.toContain('testscope-frame1');
      expect(result.innerMarkup).toContain('currentColor');

      const companion = buildCompanionNodeMarkup(result.kindName, {
        thisDevice: true,
        isFull: true,
        dense: false,
        index: 0,
        runningTime: 1.2,
        reducedMotion: false,
        tailAngleRad: result.meta.cometTailRad,
        tiltDeg: -12,
      });
      expect(companion).not.toContain('NaN');
      expect(companion).toContain('#FFE666');

      const conn = buildSpeciesConnectionMarkup(result.kindName, 360, 120, 1.2, false, {
        binaryStar1: [242, 150],
        binaryStar2: [284, 150],
        tailAngleRad: result.meta.cometTailRad,
        anchorStar: [270, 140],
      });
      expect(conn).not.toContain('NaN');
      expect(conn.length).toBeGreaterThan(20);
    }
  });

  it('keeps all 9 comet escort meteors (head and tail tip) strictly inside the 520x300 chart bounds across every comet tail angle', () => {
    for (let deg = 200; deg <= 250; deg += 5) {
      const tailRad = (deg * Math.PI) / 180;
      const sim = createStarChartSim(MAX_MOONS, { settled: true });
      const meta = {
        planetTiltDeg: 0,
        cometTailRad: tailRad,
        galaxyDiskTiltDeg: 0,
        binaryTiltDeg: 0,
        binaryRad: 0,
        constellationLocalStars: [] as [number, number][],
      };
      for (let step = 0; step < 20; step++) {
        stepStarChartSim(
          sim,
          {
            pointerTargetX: step % 2 === 0 ? 1 : -1,
            pointerTargetY: step % 2 === 0 ? -1 : 1,
            hoveredMoonIndex: null,
            sealEngaged: step % 3 === 0,
            species: 'comet',
            meta,
          },
          0.05
        );
        const frame = buildStarChartFrame(
          sim,
          {
            pointerTargetX: 1,
            pointerTargetY: -1,
            hoveredMoonIndex: null,
            sealEngaged: true,
            species: 'comet',
            meta,
          },
          false
        );
        for (const m of frame.moons) {
          expect(m.x).toBeGreaterThanOrEqual(COMET_SAFE_BOUNDS.minX);
          expect(m.x).toBeLessThanOrEqual(COMET_SAFE_BOUNDS.maxX);
          expect(m.y).toBeGreaterThanOrEqual(COMET_SAFE_BOUNDS.minY);
          expect(m.y).toBeLessThanOrEqual(COMET_SAFE_BOUNDS.maxY);
          // Even the longest escort tail (36px) stays strictly inside [0, 520] x [0, 300]
          const tailTipX = m.x + Math.cos(tailRad) * 36;
          const tailTipY = m.y + Math.sin(tailRad) * 36;
          expect(tailTipX).toBeGreaterThan(10);
          expect(tailTipX).toBeLessThan(CHART_W - 10);
          expect(tailTipY).toBeGreaterThan(10);
          expect(tailTipY).toBeLessThan(CHART_H - 10);
        }
      }
    }
  });
});
