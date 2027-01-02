import React from 'react';

const COMPACT_WAVE_WEIGHTS = [0.42, 0.78, 1.0, 0.78, 0.42];

/**
 * Compact 5-bar symmetric audio meter rendered inside the existing 36x36
 * dictation button while recording, driven directly by `micLevel` without
 * triggering React re-renders.
 */
export const DictationButtonMeter: React.FC<{ level: { readonly current: number } }> = ({
  level,
}) => {
  const barsRef = React.useRef<HTMLSpanElement>(null);
  React.useEffect(() => {
    const reducedMotion =
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reducedMotion) return;

    let frame = 0;
    let shown = 0;
    const draw = (now: number) => {
      const target = level.current;
      shown += (target - shown) * (target > shown ? 0.6 : 0.16);
      const bars = barsRef.current?.children;
      if (bars) {
        const t = now / 1000;
        for (let i = 0; i < bars.length; i += 1) {
          const flutter = shown > 0.03 ? 0.84 + 0.16 * Math.sin(t * 16 + i * 1.2) : 1;
          const amp = Math.min(1, shown * COMPACT_WAVE_WEIGHTS[i] * flutter * 1.45);
          const scaleY = 0.24 + 0.76 * amp;
          const el = bars[i] as HTMLElement;
          el.style.transform = `scaleY(${scaleY.toFixed(3)})`;
        }
      }
      frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  }, [level]);

  return (
    <span
      ref={barsRef}
      data-testid="dictation-button-meter"
      aria-hidden="true"
      className="flex h-4 items-center gap-[2px]"
    >
      {COMPACT_WAVE_WEIGHTS.map((weight, i) => (
        <span
          key={i}
          className="h-full w-[2px] origin-center bg-current"
          style={{ transform: `scaleY(${(0.24 + weight * 0.18).toFixed(2)})` }}
        />
      ))}
    </span>
  );
};
