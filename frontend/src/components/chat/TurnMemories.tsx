/**
 * The memories the latest reply was given. A count sits beside the reply's sources,
 * naming what its work shows signs of, and opens a list under the reply where each
 * memory can be traced, corrected or taken back.
 */

import React, { createContext, useContext, useEffect, useMemo, useState } from 'react';
import { CircleStackIcon } from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { turnMemoriesLabel } from '../../lib/lessons';
import { memoryApi } from '../../lib/memoryApi';
import type { RecalledMemory } from '../../types/memory';
import { DisclosureChevron } from '../DisclosureChevron';
import { RecalledMemoryRow } from '../memory/RecalledMemoryRow';

interface TurnMemoriesState {
  chatId: string;
  memories: RecalledMemory[];
  open: boolean;
  toggle: () => void;
}

const TurnMemoriesContext = createContext<TurnMemoriesState | null>(null);

interface TurnMemoriesProviderProps {
  chatId: string | null;
  /** Changes when a turn has been saved, so its memories are looked up once. */
  turnKey: number;
  /** Off while a turn runs, or when the chat does not end with a reply. */
  enabled: boolean;
  children: React.ReactNode;
}

export const TurnMemoriesProvider: React.FC<TurnMemoriesProviderProps> = ({
  chatId,
  turnKey,
  enabled,
  children,
}) => {
  const [memories, setMemories] = useState<RecalledMemory[]>([]);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setMemories([]);
    setOpen(false);
    if (!chatId || !enabled) return;
    memoryApi
      .getChatMemoryActivity(chatId)
      .then((activity) => {
        const items = activity.recalled?.items ?? [];
        if (!cancelled) setMemories([...items].sort((a, b) => Number(b.used) - Number(a.used)));
      })
      .catch(() => {
        // Only a note about the reply; the reply reads fine without it.
      });
    return () => {
      cancelled = true;
    };
  }, [chatId, turnKey, enabled]);

  const value = useMemo(
    () =>
      chatId && enabled && memories.length > 0
        ? { chatId, memories, open, toggle: () => setOpen((shown) => !shown) }
        : null,
    [chatId, enabled, memories, open]
  );
  return <TurnMemoriesContext.Provider value={value}>{children}</TurnMemoriesContext.Provider>;
};

/** The count on the reply's action row, styled like the sources beside it. */
export const TurnMemoriesButton: React.FC = () => {
  const { t, locale } = useI18n();
  const state = useContext(TurnMemoriesContext);
  if (!state) return null;
  const { memories, open, toggle } = state;
  return (
    <button
      type="button"
      aria-expanded={open}
      onClick={toggle}
      className={`flex min-w-0 max-w-full items-center gap-1.5 px-1.5 py-0.5 font-sans text-[11px] font-medium tabular-nums transition-colors ${
        open
          ? 'bg-neutral-100 text-zinc-900 dark:bg-zinc-800 dark:text-zinc-100'
          : 'text-neutral-500 hover:bg-neutral-100 hover:text-zinc-900 dark:text-zinc-400 dark:hover:bg-zinc-800 dark:hover:text-zinc-100'
      }`}
    >
      <CircleStackIcon aria-hidden="true" className="h-3.5 w-3.5 shrink-0" />
      <span className="truncate">{turnMemoriesLabel(memories, locale, t)}</span>
      <DisclosureChevron
        expanded={open}
        className="h-3 w-3 shrink-0 transition-transform duration-150"
      />
    </button>
  );
};

/** The opened list, under the reply. */
export const TurnMemoriesList: React.FC<{ onOpenNote?: (target: string) => void }> = ({
  onOpenNote,
}) => {
  const state = useContext(TurnMemoriesContext);
  if (!state?.open) return null;
  const { chatId, memories } = state;
  return (
    <div className="chat-transcript-column mx-auto -mt-2 pl-1 pr-4 md:pr-12">
      <ul className="divide-y divide-neutral-200 border border-neutral-200 bg-white dark:divide-zinc-700 dark:border-zinc-700 dark:bg-zinc-800">
        {memories.map((memory) => (
          <RecalledMemoryRow
            key={memory.id}
            memory={memory}
            chatId={chatId}
            onOpenNote={onOpenNote}
          />
        ))}
      </ul>
    </div>
  );
};
