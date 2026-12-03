import React from 'react';
import type { ThinkingEffort, ThinkingSupport } from '../../types/api';

export type ThinkingIconVariant = 'off' | 'auto' | 'low' | 'medium' | 'high' | 'xhigh' | 'on';

export interface ThinkingEffortIconProps {
  effort: ThinkingEffort;
  support: ThinkingSupport;
  label?: string;
}

function resolveThinkingIconVariant(
  effort: ThinkingEffort,
  support: ThinkingSupport
): ThinkingIconVariant {
  if (effort === 'off') return 'off';
  if (effort === 'auto') return 'auto';
  if (support === 'toggle') return 'on';
  return effort;
}

/**
 * Monochrome lightbulb icon encoding the model's thinking effort without text:
 * - off: slashed muted bulb
 * - auto: subtle dashed bulb
 * - low: crisp hollow bulb
 * - medium: lower-half filled bulb
 * - high / toggle-on: filled bulb with 3 symmetric top rays
 * - xhigh: solid bulb with alternating ray twinkle + corner 4-point micro-sparkle (M3)
 */
export const ThinkingEffortIcon: React.FC<ThinkingEffortIconProps> = ({
  effort,
  support,
  label,
}) => {
  const clipId = `thinking-effort-clip-${React.useId().replace(/[^a-zA-Z0-9_-]/g, '')}`;
  const variant = resolveThinkingIconVariant(effort, support);

  const toneClass =
    variant === 'off' || variant === 'auto'
      ? 'text-neutral-400 dark:text-neutral-500'
      : variant === 'low'
        ? 'text-neutral-600 dark:text-neutral-300'
        : 'text-brutal-black dark:text-white';

  return (
    <span
      data-thinking-icon={variant}
      className={`inline-flex items-center justify-center shrink-0 ${toneClass}`}
    >
      {label && <span className="sr-only">{label}</span>}

      {variant === 'off' && (
        <svg
          aria-hidden="true"
          width="15"
          height="15"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <path d="M9 18h6M10 21h4" />
          <path d="M9.4 15.5c-.2-.8-.6-1.5-1.2-2A6 6 0 0 1 7.6 5.2" />
          <path d="M10.7 3.2A6 6 0 0 1 15.8 13.5c-.3.3-.6.6-.8 1" />
          <path d="M3 3l18 18" />
        </svg>
      )}

      {variant === 'auto' && (
        <svg
          aria-hidden="true"
          width="15"
          height="15"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.85"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <path d="M9.2 18.2h5.6M10.3 21.2h3.4" />
          <path
            d="M12 4.2a5.4 5.4 0 0 0-3.4 9.6c.5.4.9 1 1.1 1.7h4.6c.2-.7.6-1.3 1.1-1.7A5.4 5.4 0 0 0 12 4.2z"
            strokeDasharray="2.4 2"
          />
        </svg>
      )}

      {variant === 'low' && (
        <svg
          aria-hidden="true"
          width="15"
          height="15"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <path d="M9.2 18.2h5.6M10.3 21.2h3.4" />
          <path d="M12 4.2a5.4 5.4 0 0 0-3.4 9.6c.5.4.9 1 1.1 1.7h4.6c.2-.7.6-1.3 1.1-1.7A5.4 5.4 0 0 0 12 4.2z" />
        </svg>
      )}

      {variant === 'medium' && (
        <svg
          aria-hidden="true"
          width="15"
          height="15"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <defs>
            <clipPath id={clipId}>
              <rect x="0" y="9.8" width="24" height="12" />
            </clipPath>
          </defs>
          <path
            d="M12 4.2a5.4 5.4 0 0 0-3.4 9.6c.5.4.9 1 1.1 1.7h4.6c.2-.7.6-1.3 1.1-1.7A5.4 5.4 0 0 0 12 4.2z"
            fill="currentColor"
            fillOpacity="0.32"
            clipPath={`url(#${clipId})`}
          />
          <path d="M12 4.2a5.4 5.4 0 0 0-3.4 9.6c.5.4.9 1 1.1 1.7h4.6c.2-.7.6-1.3 1.1-1.7A5.4 5.4 0 0 0 12 4.2z" />
          <path d="M9.2 18.2h5.6M10.3 21.2h3.4" />
        </svg>
      )}

      {(variant === 'high' || variant === 'on') && (
        <svg
          aria-hidden="true"
          width="15"
          height="15"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <path
            d="M12 5.6a4.8 4.8 0 0 0-3.1 8.5c.5.4.8 1 1 1.7h4.2c.2-.7.5-1.3 1-1.7A4.8 4.8 0 0 0 12 5.6z"
            fill="currentColor"
            fillOpacity="0.72"
          />
          <path d="M9.5 18.6h5M10.6 21.4h2.8" />
          <path d="M12 1.6v1.6M5 5.4l1.2 1M19 5.4l-1.2 1" strokeWidth="1.85" />
        </svg>
      )}

      {variant === 'xhigh' && (
        <svg
          aria-hidden="true"
          width="16"
          height="16"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <path
            d="M12 5.6a4.8 4.8 0 0 0-3.1 8.5c.5.4.8 1 1 1.7h4.2c.2-.7.5-1.3 1-1.7A4.8 4.8 0 0 0 12 5.6z"
            fill="currentColor"
          />
          <path d="M9.5 18.6h5M10.6 21.4h2.8" />
          <g className="thinking-xhigh-ray-odd" strokeWidth="1.9">
            <path d="M12 1.4v1.7M2.3 11.2h1.8" />
          </g>
          <g className="thinking-xhigh-ray-even" strokeWidth="1.9">
            <path d="M4.8 5.4l1.3 1.1M19.9 11.2h1.8" />
          </g>
          <path className="thinking-xhigh-spark" d="M19.5 2.2v4.6M17.2 4.5h4.6" strokeWidth="1.8" />
        </svg>
      )}
    </span>
  );
};
