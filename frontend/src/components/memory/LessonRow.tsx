/**
 * One lesson the background tidy-up learned: the lesson and the conversation it came
 * from, opening to what was tried and a way to take it back when it is wrong. Shared
 * by the Organize tab and the list under a reply.
 */

import React, { useId, useState } from 'react';
import { ChevronRightIcon } from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { useChatStore } from '../../hooks/useChatStore';
import { isChatRunning } from '../../hooks/useEventBus';
import { memoryApi } from '../../lib/memoryApi';
import { lessonDay } from '../../lib/lessons';
import type { LearnedLesson } from '../../types/memory';
import { BrutalButton, BrutalIconButton } from '../BrutalButton';
import { MemoryMarkdown } from './MemoryMarkdown';

interface LessonRowProps {
  lesson: LearnedLesson;
  /** Opens the lesson's vault page; left out where there is no vault to show it in. */
  onOpenNote?: (target: string) => void;
  /** The chat being read, whose own link would lead nowhere. */
  currentChatId?: string;
  startOpen?: boolean;
  /** Said before the date, where lessons sit among other memories. */
  note?: string;
  /** Tighter, for a list inside a conversation. */
  compact?: boolean;
  /** Closes the row where the list shows it as a line of its own when shut. */
  onClose?: () => void;
}

type RowState = 'idle' | 'asking' | 'busy' | 'failed' | 'withdrawn';

export const LessonRow: React.FC<LessonRowProps> = ({
  lesson,
  onOpenNote,
  currentChatId,
  startOpen = false,
  note,
  compact = false,
  onClose,
}) => {
  const { t, locale } = useI18n();
  const { loadChat, switchToView } = useChatStore();
  const [open, setOpen] = useState(startOpen);
  const [state, setState] = useState<RowState>('idle');
  const bodyId = useId();
  const sources = lesson.sources.filter((source) => source.chat_id !== currentChatId);

  const openChat = (chatId: string): void => {
    void loadChat(chatId, isChatRunning(chatId) ? { force: true } : { authoritative: true });
    switchToView?.('chat');
  };

  const withdraw = async (): Promise<void> => {
    setState('busy');
    try {
      await memoryApi.withdrawLesson(lesson.id);
      setState('withdrawn');
    } catch {
      setState('failed');
    }
  };

  if (state === 'withdrawn') {
    return (
      <li role="status" className="px-4 py-3 text-xs text-neutral-500 dark:text-neutral-400">
        {t('memoryView.learned.withdrawn')}
      </li>
    );
  }

  return (
    <li className={compact ? 'px-3 py-2' : 'px-4 py-3'}>
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <div
            className={`${compact ? 'text-[13px] leading-5' : 'text-sm leading-6'} text-brutal-black dark:text-neutral-100`}
          >
            <MemoryMarkdown content={lesson.content} />
          </div>
          <div className="mt-0.5 flex min-w-0 flex-wrap gap-x-2 text-xs leading-5 text-neutral-500 dark:text-neutral-400">
            <span className="shrink-0">
              {note && `${note} · `}
              {lessonDay(lesson.learned_at, locale, t)}
            </span>
            {sources.map((source) => (
              <button
                key={`${source.chat_id}-${source.turn}`}
                type="button"
                title={source.note || undefined}
                onClick={() => openChat(source.chat_id)}
                className="min-w-0 truncate text-left underline decoration-neutral-300 underline-offset-2 hover:text-brutal-black hover:decoration-current dark:decoration-zinc-600 dark:hover:text-white"
              >
                {t('memoryView.learned.from', {
                  title: source.title || t('memoryView.learned.untitled'),
                })}
              </button>
            ))}
          </div>
        </div>
        <BrutalIconButton
          label={open ? t('memoryView.recent.hide') : t('memoryView.learned.detail')}
          aria-expanded={open}
          aria-controls={bodyId}
          onClick={onClose ?? (() => setOpen(!open))}
          className={`-mr-1.5 -mt-1 shrink-0 text-neutral-500 dark:text-neutral-400 ${compact ? 'h-7! w-7!' : ''}`}
        >
          <ChevronRightIcon
            aria-hidden="true"
            className={`h-4 w-4 stroke-2 transition-transform ${open ? 'rotate-90' : ''}`}
          />
        </BrutalIconButton>
      </div>
      {open && (
        <div id={bodyId} className="mt-2">
          {lesson.detail && (
            <div className="mb-3 border-l border-neutral-300 pl-3 text-[13px] leading-6 text-neutral-600 dark:border-zinc-600 dark:text-neutral-400">
              <MemoryMarkdown content={lesson.detail} />
            </div>
          )}
          {state === 'idle' ? (
            <div className="flex flex-wrap items-center gap-2">
              {onOpenNote && (
                <BrutalButton
                  surface="flat"
                  size="sm"
                  title={lesson.page}
                  onClick={() => onOpenNote(lesson.page)}
                >
                  {t('memoryView.learned.openPage')}
                </BrutalButton>
              )}
              <BrutalButton surface="flat" size="sm" onClick={() => setState('asking')}>
                {t('memoryView.learned.withdraw')}
              </BrutalButton>
            </div>
          ) : (
            <div className="flex flex-wrap items-center gap-2">
              <span
                role={state === 'failed' ? 'alert' : undefined}
                className="mr-1 text-xs text-neutral-700 dark:text-neutral-300"
              >
                {state === 'failed'
                  ? t('memoryView.learned.withdrawFailed')
                  : t('memoryView.learned.withdrawAsk')}
              </span>
              <BrutalButton
                surface="flat"
                size="sm"
                variant="danger"
                disabled={state === 'busy'}
                onClick={() => void withdraw()}
              >
                {t('memoryView.learned.withdraw')}
              </BrutalButton>
              <BrutalButton
                surface="flat"
                size="sm"
                disabled={state === 'busy'}
                onClick={() => setState('idle')}
              >
                {t('memoryView.learned.keep')}
              </BrutalButton>
            </div>
          )}
        </div>
      )}
    </li>
  );
};
