import React from 'react';
import type { A2UIBadge } from '../../../types/a2ui';

const COLOR_CLASSES: Record<string, string> = {
  default:
    'bg-neutral-100 border-neutral-200 text-neutral-700 dark:bg-zinc-800 dark:border-zinc-700 dark:text-zinc-200',
  success:
    'bg-emerald-50 border-emerald-200 text-emerald-700 dark:bg-emerald-950/60 dark:border-emerald-800/70 dark:text-emerald-300',
  warning:
    'bg-amber-50 border-amber-200 text-amber-800 dark:bg-amber-950/60 dark:border-amber-800/70 dark:text-amber-300',
  error:
    'bg-rose-50 border-rose-200 text-rose-700 dark:bg-rose-950/60 dark:border-rose-800/70 dark:text-rose-300',
  info: 'bg-sky-50 border-sky-200 text-sky-700 dark:bg-sky-950/60 dark:border-sky-800/70 dark:text-sky-300',
};

interface Props {
  component: A2UIBadge;
}

export const A2UIBadgeComponent: React.FC<Props> = ({ component }) => {
  const label = component.label || (component as any).text || '';
  if (!label) return null;
  const cls = COLOR_CLASSES[component.color ?? 'default'] ?? COLOR_CLASSES.default;
  return (
    <div className="flex">
      <span className={`border px-2 py-0.5 text-xs font-semibold ${cls}`}>{label}</span>
    </div>
  );
};
