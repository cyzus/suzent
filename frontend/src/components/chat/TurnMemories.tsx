/**
 * A quiet line under the latest reply about the memories it was given, naming the ones
 * its work shows signs of. Opens to the list, where each can be traced, corrected or
 * taken back.
 */

import React, { useEffect, useState } from 'react';
import { ChevronDownIcon } from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { turnMemoriesLabel } from '../../lib/lessons';
import { memoryApi } from '../../lib/memoryApi';
import type { RecalledMemory } from '../../types/memory';
import { RecalledMemoryRow } from '../memory/RecalledMemoryRow';

interface TurnMemoriesProps {
  chatId: string;
  /** Changes when a turn has been saved, so its memories are looked up once. */
  turnKey: number;
  onOpenNote?: (target: string) => void;
}

export const TurnMemories: React.FC<TurnMemoriesProps> = ({ chatId, turnKey, onOpenNote }) => {
  const { t, locale } = useI18n();
  const [memories, setMemories] = useState<RecalledMemory[]>([]);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setMemories([]);
    setOpen(false);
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
  }, [chatId, turnKey]);

  if (memories.length === 0) return null;

  return (
    <div className="chat-transcript-column mx-auto -mt-3 pl-1 pr-4 md:pr-12">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className="inline-flex items-center gap-1 text-xs text-neutral-500 hover:text-brutal-black dark:text-neutral-400 dark:hover:text-white"
      >
        {turnMemoriesLabel(memories, locale, t)}
        <ChevronDownIcon
          aria-hidden="true"
          className={`h-3 w-3 stroke-2 transition-transform ${open ? '' : '-rotate-90'}`}
        />
      </button>
      {open && (
        <ul className="mt-1.5 divide-y divide-neutral-200 border border-neutral-200 bg-white dark:divide-zinc-700 dark:border-zinc-700 dark:bg-zinc-800">
          {memories.map((memory) => (
            <RecalledMemoryRow
              key={memory.id}
              memory={memory}
              chatId={chatId}
              onOpenNote={onOpenNote}
            />
          ))}
        </ul>
      )}
    </div>
  );
};
