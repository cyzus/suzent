import React, { useId, useState } from 'react';
import type { A2UICollapsible, A2UIComponent } from '../../../types/a2ui';

interface Props {
  component: A2UICollapsible;
  depth: number;
  renderChild: (child: A2UIComponent, depth: number) => React.ReactNode;
}

export const A2UICollapsibleComponent: React.FC<Props> = ({ component, depth, renderChild }) => {
  const panelId = useId();
  const [open, setOpen] = useState<boolean>(Boolean(component.default_open));
  const children = component.children ?? [];

  return (
    <div className="border border-neutral-300 dark:border-zinc-700 bg-white dark:bg-zinc-900">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((prev) => !prev)}
        className="flex w-full items-center gap-2 bg-neutral-50 px-3 py-2 text-left transition-colors hover:bg-neutral-100 dark:bg-zinc-800/80 dark:hover:bg-zinc-800"
      >
        <svg
          className={`h-3.5 w-3.5 shrink-0 text-neutral-500 transition-transform duration-150 dark:text-zinc-400 ${open ? 'rotate-90' : ''}`}
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2.25"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <path d="m9 18 6-6-6-6" />
        </svg>
        <span className="text-xs font-bold leading-snug text-brutal-black dark:text-neutral-100">
          {component.title}
        </span>
        {component.summary && (
          <span className="ml-auto truncate text-xs text-neutral-500 dark:text-zinc-400">
            {component.summary}
          </span>
        )}
      </button>
      {open && (
        <div
          id={panelId}
          className="flex flex-col gap-3 border-t border-neutral-200 p-3 dark:border-zinc-700"
        >
          {children.length > 0 ? (
            children.map((child, i) => (
              <React.Fragment key={i}>{renderChild(child, depth + 1)}</React.Fragment>
            ))
          ) : (
            <span className="text-xs text-neutral-400 dark:text-neutral-500 italic">—</span>
          )}
        </div>
      )}
    </div>
  );
};
