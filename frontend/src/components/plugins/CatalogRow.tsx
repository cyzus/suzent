import React from 'react';
import { LinkIcon, PuzzlePieceIcon, SparklesIcon } from '@heroicons/react/24/outline';
import { BrutalOnOff } from '../BrutalOnOff';
import type { CatalogItem } from './catalog';

export function CatalogIcon({ item }: { item: CatalogItem }): React.ReactElement {
  const Glyph =
    item.kind === 'skill' ? SparklesIcon : item.kind === 'connection' ? LinkIcon : PuzzlePieceIcon;
  const image = item.kind === 'plugin' ? item.plugin.icon : null;
  return (
    <div
      aria-hidden="true"
      className="flex h-7 w-7 shrink-0 items-center justify-center"
    >
      {image ? (
        <img src={image} alt="" className="h-5 w-5 object-contain" />
      ) : (
        <Glyph className="h-5 w-5 text-neutral-500 dark:text-zinc-400" />
      )}
    </div>
  );
}

interface CatalogRowProps {
  item: CatalogItem;
  busy: boolean;
  toggleLabel: string;
  onOpen: () => void;
  onToggle: () => void;
}

export function CatalogRow({
  item,
  busy,
  toggleLabel,
  onOpen,
  onToggle,
}: CatalogRowProps): React.ReactElement {
  return (
    <div
      role="button"
      tabIndex={0}
      aria-label={item.name}
      title={item.description || undefined}
      onClick={onOpen}
      onKeyDown={(event) => {
        if (event.target !== event.currentTarget) return;
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault();
          onOpen();
        }
      }}
      className="flex cursor-pointer items-center gap-3 px-3 py-3 transition-colors hover:bg-neutral-50 focus:outline-hidden focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-neutral-400 dark:hover:bg-zinc-800/60"
    >
      <CatalogIcon item={item} />
      <div className={`min-w-0 flex-1 ${item.enabled ? '' : 'opacity-60'}`}>
        <p className="truncate font-sans text-sm font-medium text-neutral-900 dark:text-zinc-100">
          {item.name}
        </p>
        <p className="mt-0.5 truncate font-sans text-xs text-neutral-500 dark:text-zinc-400">
          {item.warning && (
            <span className="font-medium text-brutal-red">
              {item.warning}
              {' · '}
            </span>
          )}
          {item.meta.join(' · ')}
        </p>
      </div>
      <div onClick={(event) => event.stopPropagation()} onKeyDown={(e) => e.stopPropagation()}>
        <BrutalOnOff
          size="sm"
          checked={item.enabled}
          disabled={busy || !item.toggleable}
          onChange={onToggle}
          aria-label={toggleLabel}
        />
      </div>
    </div>
  );
}
