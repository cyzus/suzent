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
      className={`flex h-9 w-9 shrink-0 items-center justify-center border-2 border-brutal-black dark:border-zinc-500 ${
        // Plugin logos are drawn for a light background.
        image ? 'bg-white' : 'bg-white dark:bg-zinc-800'
      }`}
    >
      {image ? (
        <img src={image} alt="" className="h-5 w-5 object-contain" />
      ) : (
        <Glyph className="h-[18px] w-[18px] stroke-2 text-brutal-black dark:text-zinc-200" />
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
      className="flex cursor-pointer items-center gap-4 px-3 py-4 transition-colors hover:bg-neutral-100 focus:outline-hidden focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-brutal-yellow dark:hover:bg-zinc-800"
    >
      <CatalogIcon item={item} />
      <div className={`min-w-0 flex-1 ${item.enabled ? '' : 'opacity-60'}`}>
        <p className="truncate text-sm font-bold text-brutal-black dark:text-white">{item.name}</p>
        <p className="mt-1 truncate font-mono text-[10px] uppercase tracking-wider text-neutral-500 dark:text-neutral-400">
          {item.warning && (
            <span className="font-bold normal-case tracking-normal text-brutal-red">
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
