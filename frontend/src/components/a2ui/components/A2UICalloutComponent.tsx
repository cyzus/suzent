import React from 'react';
import type { A2UICallout } from '../../../types/a2ui';
import { MarkdownRenderer } from '../../chat/MarkdownRenderer';

interface Props {
  component: A2UICallout;
}

const TONE_STYLES: Record<
  NonNullable<A2UICallout['tone']>,
  { box: string; accent: string; title: string; iconPath: string }
> = {
  info: {
    box: 'border-sky-200/90 bg-sky-50/70 dark:border-sky-900/70 dark:bg-sky-950/35',
    accent: 'border-l-sky-600 dark:border-l-sky-400 text-sky-700 dark:text-sky-300',
    title: 'text-sky-950 dark:text-sky-100',
    iconPath: 'M12 16v-4m0-4h.01M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0Z',
  },
  success: {
    box: 'border-emerald-200/90 bg-emerald-50/70 dark:border-emerald-900/70 dark:bg-emerald-950/35',
    accent: 'border-l-emerald-600 dark:border-l-emerald-400 text-emerald-700 dark:text-emerald-300',
    title: 'text-emerald-950 dark:text-emerald-100',
    iconPath: 'm9 12 2 2 4-4m6 2a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z',
  },
  warning: {
    box: 'border-amber-200/90 bg-amber-50/70 dark:border-amber-900/70 dark:bg-amber-950/35',
    accent: 'border-l-amber-600 dark:border-l-amber-400 text-amber-700 dark:text-amber-300',
    title: 'text-amber-950 dark:text-amber-100',
    iconPath:
      'M12 9v4m0 4h.01M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0Z',
  },
  error: {
    box: 'border-rose-200/90 bg-rose-50/70 dark:border-rose-900/70 dark:bg-rose-950/35',
    accent: 'border-l-rose-600 dark:border-l-rose-400 text-rose-700 dark:text-rose-300',
    title: 'text-rose-950 dark:text-rose-100',
    iconPath: 'm15 9-6 6m0-6 6 6m7-3a10 10 0 1 1-20 0 10 10 0 0 1 20 0Z',
  },
  neutral: {
    box: 'border-neutral-200 bg-neutral-50/80 dark:border-zinc-700 dark:bg-zinc-800/60',
    accent: 'border-l-neutral-800 dark:border-l-zinc-300 text-neutral-700 dark:text-zinc-300',
    title: 'text-brutal-black dark:text-neutral-100',
    iconPath: 'M12 16v-4m0-4h.01M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0Z',
  },
};

export const A2UICalloutComponent: React.FC<Props> = ({ component }) => {
  const tone = component.tone ?? 'info';
  const style = TONE_STYLES[tone] ?? TONE_STYLES.info;
  const useMarkdown = component.markdown ?? true;

  return (
    <div
      role="note"
      className={`flex gap-2.5 border border-l-[3px] px-3.5 py-2.5 ${style.box} ${style.accent}`}
    >
      <svg
        className="mt-0.5 h-4 w-4 shrink-0"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
      >
        <path d={style.iconPath} />
      </svg>
      <div className="min-w-0 flex-1">
        {component.title && (
          <div className={`text-xs font-bold leading-snug ${style.title}`}>{component.title}</div>
        )}
        <div
          className={`${component.title ? 'mt-0.5 ' : ''}text-[13px] leading-relaxed text-neutral-700 dark:text-zinc-200 [&_p]:m-0`}
        >
          {useMarkdown ? (
            <MarkdownRenderer content={component.content} compact />
          ) : (
            <p>{component.content}</p>
          )}
        </div>
      </div>
    </div>
  );
};
