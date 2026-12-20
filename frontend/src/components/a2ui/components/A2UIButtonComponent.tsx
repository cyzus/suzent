import React from 'react';
import type { A2UIButton } from '../../../types/a2ui';

const VARIANT_CLASSES: Record<string, string> = {
  primary:
    'border-brutal-black bg-brutal-black text-white hover:bg-neutral-800 dark:border-zinc-200 dark:bg-zinc-100 dark:text-zinc-900 dark:hover:bg-white',
  secondary:
    'border-neutral-300 bg-white text-brutal-black hover:border-neutral-400 hover:bg-neutral-50 dark:border-zinc-600 dark:bg-zinc-800 dark:text-white dark:hover:border-zinc-400 dark:hover:bg-zinc-700',
  danger: 'border-red-600 bg-red-600 text-white hover:bg-red-700',
};

interface Props {
  component: A2UIButton;
  onAction: (action: string, context: Record<string, unknown>) => void;
}

export const A2UIButtonComponent: React.FC<Props> = ({ component, onAction }) => {
  const cls = VARIANT_CLASSES[component.variant ?? 'primary'] ?? VARIANT_CLASSES.primary;
  return (
    <button
      disabled={component.disabled}
      onClick={() => {
        const label = component.label || (component as any).text || '';
        const action = component.action || 'button_click';
        const rawCtx = component.context;
        const context: Record<string, unknown> =
          rawCtx && typeof rawCtx === 'object' && !Array.isArray(rawCtx) ? { ...rawCtx } : {};
        if (label) context.button_label = label;
        onAction(action, context);
      }}
      className={`border px-3.5 py-1.5 text-xs font-bold uppercase tracking-wide transition-colors
        disabled:opacity-50 disabled:cursor-not-allowed ${cls}`}
    >
      {component.label || (component as any).text}
    </button>
  );
};
