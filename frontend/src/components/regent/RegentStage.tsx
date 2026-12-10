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

const MARGIN = 6;
const VIEW_WIDTH = 24 + MARGIN * 2;
const VIEW_HEIGHT = 40;

interface RegentStageProps {
  /** Nominal head width in px (crown and motion margins extend cleanly around it). */
  size: number;
  state?: RegentState;
  /** Optional explicit activity override (e.g. 'unread'); defaults from `state`. */
  activity?: RegentActivity;
  /** Allow clicking the mark to flick the crown upward via RegentEngine.toss(). */
  interactive?: boolean;
  className?: string;
}

/**
 * Regent's live 2D stage powered by mobile's RegentEngine physics:
 * natural blinking, four cyclic working acts, gravity-driven crown with squash
 * on landing, waiting gem pulse, and clickable crown toss. Updates SVG transforms
 * directly in RAF without React re-renders and freezes cleanly under reduced motion.
 */
export const RegentStage = React.memo(function RegentStage({
  size,
  state = 'idle',
  activity,
  interactive = true,
  className = '',
}: RegentStageProps): React.ReactElement {
  const resolvedActivity: RegentActivity = activity ?? activityFromRegentState(state);
  const engineRef = useRef<RegentEngine | null>(null);
  const activityRef = useRef<RegentActivity>(resolvedActivity);
  activityRef.current = resolvedActivity;

  const headGroupRef = useRef<SVGGElement | null>(null);
  const crownGroupRef = useRef<SVGGElement | null>(null);
  const leftEyeRef = useRef<SVGRectElement | null>(null);
  const rightEyeRef = useRef<SVGRectElement | null>(null);
  const gemGlowRef = useRef<SVGPolygonElement | null>(null);

  const applyFrame = useCallback((frame: RegentFrame) => {
    const sq = frame.squash;
    if (headGroupRef.current) {
      const sx = (0.86 * (1 + sq * 0.07)).toFixed(4);
      const sy = (0.86 * (1 - sq * 0.08)).toFixed(4);
      const dy = (frame.head.dy + 0.4).toFixed(3);
      const rot = frame.head.rotation.toFixed(3);
      headGroupRef.current.setAttribute(
        'transform',
        `translate(12 36) rotate(${rot}) translate(0 ${dy}) scale(${sx} ${sy}) translate(-12 -36)`
      );
    }

    const eyeH = Math.max(0.4, 5 * frame.blink);
    const eyeY = (20 + frame.head.gazeY + (5 - eyeH) / 2).toFixed(3);
    const eyeRx = Math.min(1.5, eyeH / 2).toFixed(3);
    const eyeHStr = eyeH.toFixed(3);
    if (leftEyeRef.current) {
      leftEyeRef.current.setAttribute('x', (5 + frame.head.gazeX).toFixed(3));
      leftEyeRef.current.setAttribute('y', eyeY);
      leftEyeRef.current.setAttribute('height', eyeHStr);
      leftEyeRef.current.setAttribute('rx', eyeRx);
    }
    if (rightEyeRef.current) {
      rightEyeRef.current.setAttribute('x', (14 + frame.head.gazeX).toFixed(3));
      rightEyeRef.current.setAttribute('y', eyeY);
      rightEyeRef.current.setAttribute('height', eyeHStr);
      rightEyeRef.current.setAttribute('rx', eyeRx);
    }

    if (crownGroupRef.current) {
      const sx = (0.88 * (1 + sq * 0.1)).toFixed(4);
      const sy = (0.88 * (1 - sq * 0.22)).toFixed(4);
      const cx = frame.crownSlide.toFixed(3);
      const cy = (frame.head.dy + frame.crownY + 15.5 - 36).toFixed(3);
      const crot = frame.crownRotation.toFixed(3);
      const slideTilt = (frame.crownSlide * 1.6).toFixed(3);
      crownGroupRef.current.setAttribute(
        'transform',
        `translate(12 36) rotate(${crot}) translate(${cx} ${cy}) scale(${sx} ${sy}) rotate(${slideTilt}) translate(-12 -9.8)`
      );
    }

    if (gemGlowRef.current) {
      gemGlowRef.current.setAttribute(
        'fill-opacity',
        Math.max(0, Math.min(1, frame.gemYellow)).toFixed(3)
      );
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
      applyFrame({ ...REST_FRAME, gemYellow });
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
      const frame = engine.frame(activityRef.current, (now - origin) / 1000, false, false);
      applyFrame(frame);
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

  // Keep reduced-motion static state synced immediately when activity changes.
  useEffect(() => {
    if (typeof window === 'undefined') return;
    if (isReducedMotionActive()) {
      applyFrame({ ...REST_FRAME, gemYellow: resolvedActivity === 'waiting' ? 1 : 0 });
    }
  }, [resolvedActivity, applyFrame]);

  const handleToss = useCallback(() => {
    if (!interactive || isReducedMotionActive()) return;
    engineRef.current?.toss();
  }, [interactive]);

  const unit = size / 24;
  const width = Math.round(VIEW_WIDTH * unit);
  const height = Math.round(VIEW_HEIGHT * unit);
  const initialGemOpacity = resolvedActivity === 'waiting' ? 1 : 0;

  return (
    <span
      className={`regent-stage inline-flex shrink-0 items-center justify-center select-none ${interactive ? 'cursor-pointer' : ''} ${className}`}
      data-regent-state={state}
      data-regent-activity={resolvedActivity}
      style={{
        width,
        height,
        marginLeft: -Math.round(MARGIN * unit * 0.65),
        marginTop: -Math.round(10 * unit),
      }}
      onClick={interactive ? handleToss : undefined}
      aria-hidden="true"
    >
      <svg
        width={width}
        height={height}
        viewBox={`0 0 ${VIEW_WIDTH} ${VIEW_HEIGHT}`}
        className="block overflow-visible"
      >
        <g transform={`translate(${MARGIN} 0)`}>
          <g
            ref={headGroupRef}
            className="regent-stage-head"
            transform="translate(12 36) translate(0 0.4) scale(0.86 0.86) translate(-12 -36)"
          >
            <rect x="0" y="12" width="24" height="24" rx="4" fill="var(--regent-ink, #0a0a0a)" />
            <rect
              ref={leftEyeRef}
              x="5"
              y="20"
              width="5"
              height="5"
              rx="1.5"
              fill="var(--regent-face, #ffffff)"
            />
            <rect
              ref={rightEyeRef}
              x="14"
              y="20"
              width="5"
              height="5"
              rx="1.5"
              fill="var(--regent-face, #ffffff)"
            />
          </g>
          <g
            ref={crownGroupRef}
            className="regent-stage-crown"
            transform="translate(12 36) translate(0 -20.5) scale(0.88 0.88) translate(-12 -9.8)"
          >
            <path d="M3 5 Q12 1.4 21 5 L21 8 Q12 11.6 3 8 Z" fill="var(--regent-ink, #0a0a0a)" />
            <polygon
              className="regent-gem"
              points="12,5 14.4,7.4 12,9.8 9.6,7.4"
              fill="var(--regent-face, #ffffff)"
            />
            <polygon
              ref={gemGlowRef}
              points="12,5 14.4,7.4 12,9.8 9.6,7.4"
              fill="var(--brutal-yellow, #ffe666)"
              fillOpacity={initialGemOpacity}
            />
          </g>
        </g>
      </svg>
    </span>
  );
});
