/**
 * One memory a reply was given: what it says, what kind it is and where it came from.
 * A fact can be corrected or deleted in place; an excerpt opens its vault page, where
 * it is edited.
 */

import React, { useState } from 'react';
import { PencilSquareIcon, TrashIcon } from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { isImeComposing } from '../../lib/ime';
import { memoryApi } from '../../lib/memoryApi';
import type { RecalledMemory } from '../../types/memory';
import { BrutalButton, BrutalIconButton } from '../BrutalButton';
import { LessonRow } from './LessonRow';
import { noteTitle, OriginLink, withoutTitle } from './MemoryCard';
import { MemoryMarkdown } from './MemoryMarkdown';

interface RecalledMemoryRowProps {
  memory: RecalledMemory;
  chatId: string;
  onOpenNote?: (target: string) => void;
}

const LINK =
  'min-w-0 truncate text-left underline decoration-neutral-300 underline-offset-2 hover:text-brutal-black hover:decoration-current dark:decoration-zinc-600 dark:hover:text-white';

type RowState = 'idle' | 'editing' | 'asking' | 'deleted';

export const RecalledMemoryRow: React.FC<RecalledMemoryRowProps> = ({
  memory,
  chatId,
  onOpenNote,
}) => {
  const { t } = useI18n();
  const [content, setContent] = useState(memory.content);
  const [draft, setDraft] = useState(memory.content);
  const [state, setState] = useState<RowState>('idle');
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  const kind = memory.page
    ? t('chatMessage.memories.note')
    : t(
        `memoryCard.kind.${memory.kind === 'experience' || memory.kind === 'world' ? memory.kind : 'user'}`
      );
  const used = memory.used ? t('chatMessage.memories.usedMark') : null;

  if (memory.lesson) {
    return (
      <LessonRow
        lesson={memory.lesson}
        onOpenNote={onOpenNote}
        currentChatId={chatId}
        note={[t('memoryCard.kind.experience'), used].filter(Boolean).join(' · ')}
      />
    );
  }

  const change = async (request: Promise<void>, done: () => void): Promise<void> => {
    setBusy(true);
    setFailed(false);
    try {
      await request;
      done();
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  };

  const leave = (): void => {
    setState('idle');
    setFailed(false);
  };

  const save = (): void => {
    const next = draft.trim().replace(/\s+/g, ' ');
    if (!next || busy) return;
    if (next === content) {
      leave();
      return;
    }
    void change(memoryApi.reviseRecalledMemory(chatId, memory.id, next), () => {
      setContent(next);
      setState('idle');
    });
  };

  const onKeyDown = (e: React.KeyboardEvent): void => {
    if (isImeComposing(e)) return;
    if (e.key === 'Enter') {
      e.preventDefault();
      save();
    } else if (e.key === 'Escape') {
      e.stopPropagation();
      leave();
    }
  };

  if (state === 'deleted') {
    return (
      <li role="status" className="px-4 py-3 text-xs text-neutral-500 dark:text-neutral-400">
        {t('chatMessage.memories.deleted')}
      </li>
    );
  }

  const failure = failed && (
    <span role="alert" className="text-xs text-neutral-700 dark:text-neutral-300">
      {t('chatMessage.memories.failed')}
    </span>
  );

  if (state === 'editing') {
    return (
      <li className="px-4 py-3">
        <textarea
          autoFocus
          rows={2}
          value={draft}
          disabled={busy}
          aria-label={t('chatMessage.memories.edit')}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={onKeyDown}
          className="block w-full resize-y border border-neutral-300 bg-white p-2 text-sm leading-6 text-brutal-black focus:border-neutral-500 focus:outline-hidden dark:border-zinc-600 dark:bg-zinc-900 dark:text-white dark:focus:border-zinc-400"
        />
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <BrutalButton surface="flat" size="sm" disabled={busy || !draft.trim()} onClick={save}>
            {t('common.save')}
          </BrutalButton>
          <BrutalButton surface="flat" size="sm" disabled={busy} onClick={leave}>
            {t('common.cancel')}
          </BrutalButton>
          {failure}
        </div>
      </li>
    );
  }

  return (
    <li className="px-4 py-3">
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <div
            className={`text-sm leading-6 text-brutal-black dark:text-neutral-100 ${memory.page ? 'line-clamp-3' : ''}`}
          >
            <MemoryMarkdown
              content={memory.page ? withoutTitle(content, noteTitle(memory.page)) : content}
            />
          </div>
          <div className="mt-0.5 flex min-w-0 flex-wrap gap-x-2 text-xs leading-5 text-neutral-500 dark:text-neutral-400">
            <span className="shrink-0">{[kind, used].filter(Boolean).join(' · ')}</span>
            {memory.page && onOpenNote && (
              <button
                type="button"
                title={memory.page}
                onClick={() => onOpenNote(memory.page!)}
                className={LINK}
              >
                {t('chatMessage.memories.openNote', { title: noteTitle(memory.page) })}
              </button>
            )}
            {/* A corrected fact was written here, so its old origin no longer applies. */}
            {memory.editable && content === memory.content && (
              <OriginLink memoryId={memory.id} className={LINK} />
            )}
          </div>
        </div>
        {memory.editable && state === 'idle' && (
          <div className="-mr-1.5 -mt-1 flex shrink-0 text-neutral-500 dark:text-neutral-400">
            <BrutalIconButton
              label={t('chatMessage.memories.edit')}
              onClick={() => {
                setDraft(content);
                setState('editing');
              }}
            >
              <PencilSquareIcon aria-hidden="true" className="h-4 w-4" />
            </BrutalIconButton>
            <BrutalIconButton
              label={t('chatMessage.memories.delete')}
              onClick={() => setState('asking')}
            >
              <TrashIcon aria-hidden="true" className="h-4 w-4" />
            </BrutalIconButton>
          </div>
        )}
      </div>
      {state === 'asking' && (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          {failure || (
            <span className="text-xs text-neutral-700 dark:text-neutral-300">
              {t('chatMessage.memories.deleteAsk')}
            </span>
          )}
          <BrutalButton
            surface="flat"
            size="sm"
            variant="danger"
            disabled={busy}
            onClick={() =>
              void change(memoryApi.deleteRecalledMemory(chatId, memory.id), () =>
                setState('deleted')
              )
            }
          >
            {t('chatMessage.memories.delete')}
          </BrutalButton>
          <BrutalButton surface="flat" size="sm" disabled={busy} onClick={leave}>
            {t('common.cancel')}
          </BrutalButton>
        </div>
      )}
    </li>
  );
};
