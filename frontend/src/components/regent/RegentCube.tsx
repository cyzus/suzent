import React, { useCallback, useEffect, useRef } from 'react';
import type { RegentState } from './RegentMark';
import {
  RegentEngine,
  REST_FRAME,
  activityFromRegentState,
  isReducedMotionActive,
  subscribeReducedMotion,
  type RegentActivity,
  type RegentFrame,
} from './regentMotion';

interface RegentCubeProps {
  /** Edge of the cube in px. */
  size: number;
  state?: RegentState;
  /** Optional explicit activity override (e.g. 'unread'); defaults from `state`. */
  activity?: RegentActivity;
  /** Turn slowly even when idle, as the first-run greeting does. */
  alwaysTurn?: boolean;
  /** Allow clicking the cube to flick its 3D circlet upward. */
  interactive?: boolean;
  className?: string;
}

const EDGE = 82;
const HALF = EDGE / 2;
const SEGMENTS = 32;
const RADIUS = 22;
const BAND = 10;
const SEGMENT_WIDTH = 2 * RADIUS * Math.tan(Math.PI / SEGMENTS) + 0.7;

// Shade each band segment as if lit from the front left, separately per theme.
const BAND_SEGMENTS = Array.from({ length: SEGMENTS }, (_, index) => {
  const angle = ((index + 0.5) * 360) / SEGMENTS;
  const light = 0.5 + 0.5 * Math.cos(((angle - 50) * Math.PI) / 180);
  const shade = (base: number, range: number): string => {
    const value = Math.round(base + range * light);
    return `rgb(${value}, ${value}, ${value})`;
  };
  return { angle, light: shade(58, 62), dark: shade(118, 86) };
});

const FACES: Array<{ transform: string; tone: string }> = [
  { transform: `rotateY(180deg) translateZ(${HALF}px)`, tone: 'back' },
  { transform: `rotateY(90deg) translateZ(${HALF}px)`, tone: 'right' },
  { transform: `rotateY(-90deg) translateZ(${HALF}px)`, tone: 'left' },
  { transform: `rotateX(90deg) translateZ(${HALF}px)`, tone: 'top' },
  { transform: `rotateX(-90deg) translateZ(${HALF}px)`, tone: 'bottom' },
];

/**
 * Regent as Suzent's 3D cube wearing its true 32-segment 3D circlet.
 * Driven live by mobile's RegentEngine physics (gaze, blinking, four working acts,
 * gravity-driven 3D circlet hop/slide/squash, waiting gem pulse, and click-to-toss).
 */
export const RegentCube = React.memo(function RegentCube({
  size,
  state = 'idle',
  activity,
  alwaysTurn = false,
  interactive = true,
  className = '',
}: RegentCubeProps): React.ReactElement {
  const resolvedActivity: RegentActivity = activity ?? activityFromRegentState(state);
  const engineRef = useRef<RegentEngine | null>(null);
  const activityRef = useRef<RegentActivity>(resolvedActivity);
  activityRef.current = resolvedActivity;
  const alwaysTurnRef = useRef(alwaysTurn);
  alwaysTurnRef.current = alwaysTurn;

  const cubeRef = useRef<HTMLSpanElement | null>(null);
  const circletRef = useRef<HTMLSpanElement | null>(null);
  const gemGlowRef = useRef<HTMLSpanElement | null>(null);
  const leftEyeRef = useRef<SVGRectElement | null>(null);
  const rightEyeRef = useRef<SVGRectElement | null>(null);

  const applyFrame = useCallback((frame: RegentFrame, seconds: number) => {
    const sq = frame.squash;
    if (cubeRef.current) {
      const idleSweep = alwaysTurnRef.current ? Math.sin(seconds * 0.7) * 14 : 0;
      const rotY = 26 + idleSweep + frame.head.gazeX * 8 - frame.head.rotation * 0.45;
      const rotX = -20 - frame.head.gazeY * 4.5 - frame.head.dy * 2.2;
      const rotZ = frame.head.rotation * 0.5;
      const dy = frame.head.dy * 1.8;
      const sx = (1 + sq * 0.08).toFixed(4);
      const sy = (1 - sq * 0.1).toFixed(4);
      cubeRef.current.style.transform = `translateY(${dy.toFixed(2)}px) rotateX(${rotX.toFixed(2)}deg) rotateY(${rotY.toFixed(2)}deg) rotateZ(${rotZ.toFixed(2)}deg) scale3d(${sx}, ${sy}, ${sx})`;
    }

    if (circletRef.current) {
      const cx = (frame.crownSlide * 2.1).toFixed(2);
      const cy = (-3 + frame.crownY * 2.6).toFixed(2);
      const crot = (frame.crownRotation * 0.55 + frame.crownSlide * 1.4).toFixed(2);
      const sx = (1 + sq * 0.1).toFixed(4);
      const sy = (1 - sq * 0.22).toFixed(4);
      circletRef.current.style.transform = `translate3d(${cx}px, ${cy}px, 0) rotateZ(${crot}deg) scale3d(${sx}, ${sy}, ${sx})`;
    }

    if (gemGlowRef.current) {
      gemGlowRef.current.style.opacity = Math.max(0, Math.min(1, frame.gemYellow)).toFixed(3);
    }

    const eyeH = Math.max(0.45, 5 * frame.blink);
    const eyeY = (8 + frame.head.gazeY * 0.8 + (5 - eyeH) / 2).toFixed(3);
    const eyeRx = Math.min(1.5, eyeH / 2).toFixed(3);
    const eyeHStr = eyeH.toFixed(3);
    if (leftEyeRef.current) {
      leftEyeRef.current.setAttribute('x', (5 + frame.head.gazeX * 0.85).toFixed(3));
      leftEyeRef.current.setAttribute('y', eyeY);
      leftEyeRef.current.setAttribute('height', eyeHStr);
      leftEyeRef.current.setAttribute('rx', eyeRx);
    }
    if (rightEyeRef.current) {
      rightEyeRef.current.setAttribute('x', (14 + frame.head.gazeX * 0.85).toFixed(3));
      rightEyeRef.current.setAttribute('y', eyeY);
      rightEyeRef.current.setAttribute('height', eyeHStr);
      rightEyeRef.current.setAttribute('rx', eyeRx);
    }
  }, []);

  useEffect(() => {
    if (typeof window === 'undefined') return;
    const engine = (engineRef.current ??= new RegentEngine());
    let rafId = 0;
    let reduced = isReducedMotionActive();
    let hidden = typeof document !== 'undefined' && document.hidden;
    const origin = performance.now();

    const drawReduced = () => {
      const gemYellow = activityRef.current === 'waiting' ? 1 : 0;
      applyFrame({ ...REST_FRAME, gemYellow }, 0);
    };

    const stopLoop = () => {
      if (rafId) {
        cancelAnimationFrame(rafId);
        rafId = 0;
      }
    };

    const tick = (now: number) => {
      if (reduced || hidden) {
        rafId = 0;
        return;
      }
      const seconds = (now - origin) / 1000;
      const frame = engine.frame(activityRef.current, seconds, false, false);
      applyFrame(frame, seconds);
      rafId = requestAnimationFrame(tick);
    };

    const startLoop = () => {
      stopLoop();
      if (reduced) {
        drawReduced();
        return;
      }
      if (hidden) return;
      engine.rest();
      rafId = requestAnimationFrame(tick);
    };

    const onVisibility = () => {
      hidden = document.hidden;
      if (hidden) stopLoop();
      else startLoop();
    };

    const unsubMotion = subscribeReducedMotion((nextReduced) => {
      reduced = nextReduced;
      startLoop();
    });

    document.addEventListener('visibilitychange', onVisibility);
    startLoop();

    return () => {
      stopLoop();
      unsubMotion();
      document.removeEventListener('visibilitychange', onVisibility);
    };
  }, [applyFrame]);

  useEffect(() => {
    if (typeof window === 'undefined') return;
    if (isReducedMotionActive()) {
      applyFrame({ ...REST_FRAME, gemYellow: resolvedActivity === 'waiting' ? 1 : 0 }, 0);
    }
  }, [resolvedActivity, applyFrame]);

  const handleToss = useCallback(() => {
    if (!interactive || isReducedMotionActive()) return;
    engineRef.current?.toss();
  }, [interactive]);

  return (
    <span
      className={`regent-cube-scene ${interactive ? 'cursor-pointer' : ''} ${className}`}
      data-regent-state={state}
      data-regent-activity={resolvedActivity}
      style={{ width: Math.round(size * 1.25), height: Math.round(size * 1.38) }}
      onClick={interactive ? handleToss : undefined}
      aria-hidden="true"
    >
      <span
        className="regent-cube-scale"
        style={{ transform: `scale(${size / EDGE})`, marginBottom: Math.round(size * 0.06) }}
      >
        <span
          ref={cubeRef}
          className={`regent-cube regent-cube-live ${alwaysTurn ? 'regent-cube-turning' : ''}`}
        >
          <span
            className="regent-cube-face regent-cube-front"
            style={{ transform: `translateZ(${HALF}px)` }}
          >
            <svg width={EDGE} height={EDGE} viewBox="0 0 24 24">
              <g className="regent-eyes">
                <rect ref={leftEyeRef} x="5" y="8" width="5" height="5" rx="1.5" fill="#fff" />
                <rect ref={rightEyeRef} x="14" y="8" width="5" height="5" rx="1.5" fill="#fff" />
              </g>
            </svg>
          </span>
          {FACES.map((face) => (
            <span
              key={face.tone}
              className={`regent-cube-face regent-cube-${face.tone}`}
              style={{ transform: face.transform }}
            />
          ))}
          <span ref={circletRef} className="regent-cube-circlet">
            {BAND_SEGMENTS.map((segment) => (
              <span
                key={segment.angle}
                className="regent-cube-band"
                style={
                  {
                    left: -SEGMENT_WIDTH / 2,
                    top: -BAND,
                    width: SEGMENT_WIDTH,
                    height: BAND,
                    transform: `rotateY(${segment.angle}deg) translateZ(${RADIUS}px)`,
                    '--regent-band-light': segment.light,
                    '--regent-band-dark': segment.dark,
                  } as React.CSSProperties
                }
              />
            ))}
            <span
              className="regent-cube-rim"
              style={{
                left: -RADIUS - 1.5,
                top: -RADIUS - 1.5,
                width: 2 * RADIUS + 3,
                height: 2 * RADIUS + 3,
              }}
            />
            <span
              className="regent-gem regent-cube-gem"
              style={{
                top: -BAND / 2 - 4,
                transform: `translateZ(${RADIUS + 0.5}px) rotate(45deg)`,
              }}
            >
              <span
                ref={gemGlowRef}
                className="regent-cube-gem-glow"
                style={{ opacity: resolvedActivity === 'waiting' ? 1 : 0 }}
              />
            </span>
          </span>
        </span>
      </span>
    </span>
  );
});
