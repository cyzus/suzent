/**
 * One memory a reply was given, as a line that opens to the whole text and its source.
 * A fact can be corrected or deleted in place; an excerpt opens its vault page, where
 * it is edited.
 */

import React, { useState } from 'react';
import { ChevronRightIcon, PencilSquareIcon, TrashIcon } from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { isImeComposing } from '../../lib/ime';
import { memoryApi } from '../../lib/memoryApi';
import type { RecalledMemory } from '../../types/memory';
import { BrutalButton, BrutalIconButton } from '../BrutalButton';
import { LessonRow } from './LessonRow';
import { noteTitle, OriginLink, readableContent, withoutTitle } from './MemoryCard';
import { MemoryMarkdown } from './MemoryMarkdown';

interface RecalledMemoryRowProps {
  memory: RecalledMemory;
  chatId: string;
  onOpenNote?: (target: string) => void;
  startOpen?: boolean;
}

const LINK =
  'min-w-0 truncate text-left underline decoration-neutral-300 underline-offset-2 hover:text-brutal-black hover:decoration-current dark:decoration-zinc-600 dark:hover:text-white';

type RowState = 'idle' | 'editing' | 'asking' | 'deleted';

export const RecalledMemoryRow: React.FC<RecalledMemoryRowProps> = ({
  memory,
  chatId,
  onOpenNote,
  startOpen = false,
}) => {
  const { t } = useI18n();
  const [content, setContent] = useState(memory.content);
  const [draft, setDraft] = useState(memory.content);
  const [open, setOpen] = useState(startOpen);
  const [state, setState] = useState<RowState>('idle');
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  const kind = memory.page
    ? t('chatMessage.memories.note')
    : t(
        `memoryCard.kind.${memory.kind === 'experience' || memory.kind === 'world' ? memory.kind : 'user'}`
      );
  const used = memory.used ? t('chatMessage.memories.usedMark') : null;

  const text = memory.page ? withoutTitle(content, noteTitle(memory.page)) : content;

  if (!open) {
    const label = memory.lesson ? t('memoryCard.kind.experience') : kind;
    return (
      <li>
        <button
          type="button"
          aria-expanded={false}
          onClick={() => setOpen(true)}
          className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-xs leading-5 text-neutral-500 hover:bg-neutral-50 dark:text-neutral-400 dark:hover:bg-zinc-700/50"
        >
          <span className="shrink-0">{label}</span>
          <span className="min-w-0 flex-1 truncate text-neutral-800 dark:text-neutral-200">
            {memory.lesson ? readableContent(memory.lesson.content) : readableContent(text)}
          </span>
          {used && <span className="shrink-0">{used}</span>}
          <ChevronRightIcon aria-hidden="true" className="h-3 w-3 shrink-0 stroke-2" />
        </button>
      </li>
    );
  }

  if (memory.lesson) {
    return (
      <LessonRow
        lesson={memory.lesson}
        onOpenNote={onOpenNote}
        currentChatId={chatId}
        compact
        startOpen
        onClose={() => setOpen(false)}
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
      <li role="status" className="px-3 py-2 text-xs text-neutral-500 dark:text-neutral-400">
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
      <li className="px-3 py-2">
        <textarea
          autoFocus
          rows={2}
          value={draft}
          disabled={busy}
          aria-label={t('chatMessage.memories.edit')}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={onKeyDown}
          className="block w-full resize-y border border-neutral-300 bg-white p-2 text-[13px] leading-5 text-brutal-black focus:border-neutral-500 focus:outline-hidden dark:border-zinc-600 dark:bg-zinc-900 dark:text-white dark:focus:border-zinc-400"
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
    <li className="px-3 py-2">
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <div
            className={`text-[13px] leading-5 text-brutal-black dark:text-neutral-100 ${memory.page ? 'line-clamp-6' : ''}`}
          >
            <MemoryMarkdown content={text} />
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
        <div className="-mr-1.5 -mt-1 flex shrink-0 text-neutral-500 dark:text-neutral-400">
          {memory.editable && state === 'idle' && (
            <>
              <BrutalIconButton
                className="h-7! w-7!"
                label={t('chatMessage.memories.edit')}
                onClick={() => {
                  setDraft(content);
                  setState('editing');
                }}
              >
                <PencilSquareIcon aria-hidden="true" className="h-4 w-4" />
              </BrutalIconButton>
              <BrutalIconButton
                className="h-7! w-7!"
                label={t('chatMessage.memories.delete')}
                onClick={() => setState('asking')}
              >
                <TrashIcon aria-hidden="true" className="h-4 w-4" />
              </BrutalIconButton>
            </>
          )}
          <BrutalIconButton
            className="h-7! w-7!"
            label={t('memoryView.recent.hide')}
            aria-expanded
            onClick={() => {
              leave();
              setOpen(false);
            }}
          >
            <ChevronRightIcon aria-hidden="true" className="h-4 w-4 rotate-90 stroke-2" />
          </BrutalIconButton>
        </div>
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
