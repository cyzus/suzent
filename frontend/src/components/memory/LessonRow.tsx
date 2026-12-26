/**
 * One lesson the background tidy-up learned: the lesson, the conversation it came
 * from, and a way to take it back when it is wrong. Shared by the Memory page and
 * the note under a reply that used it.
 */

import React, { useState } from 'react';
import { useI18n } from '../../i18n';
import { useChatStore } from '../../hooks/useChatStore';
import { isChatRunning } from '../../hooks/useEventBus';
import { memoryApi } from '../../lib/memoryApi';
import { lessonDay } from '../../lib/lessons';
import type { LearnedLesson } from '../../types/memory';
import { BrutalButton } from '../BrutalButton';
import { MemoryMarkdown } from './MemoryMarkdown';

const LINK =
  'min-w-0 truncate text-left text-neutral-600 underline-offset-2 hover:text-brutal-black hover:underline dark:text-neutral-300 dark:hover:text-white';

interface LessonRowProps {
  lesson: LearnedLesson;
  onWithdrawn: (id: string) => void;
  /** Opens the lesson's vault page; left out where there is no vault to show it in. */
  onOpenNote?: (target: string) => void;
  /** The chat being read, whose own link would lead nowhere. */
  currentChatId?: string;
}

export const LessonRow: React.FC<LessonRowProps> = ({
  lesson,
  onWithdrawn,
  onOpenNote,
  currentChatId,
}) => {
  const { t, locale } = useI18n();
  const { loadChat, switchToView } = useChatStore();
  const [showDetail, setShowDetail] = useState(false);
  const [asking, setAsking] = useState(false);
  const [state, setState] = useState<'idle' | 'busy' | 'failed'>('idle');
  const sources = lesson.sources.filter((source) => source.chat_id !== currentChatId);

  const openChat = (chatId: string): void => {
    void loadChat(chatId, isChatRunning(chatId) ? { force: true } : { authoritative: true });
    switchToView?.('chat');
  };

  const withdraw = async (): Promise<void> => {
    setState('busy');
    try {
      await memoryApi.withdrawLesson(lesson.id);
      onWithdrawn(lesson.id);
    } catch {
      setState('failed');
    }
  };

  return (
    <li className="px-3 py-2.5">
      <div className="text-[13px] leading-5 text-brutal-black dark:text-neutral-100">
        <MemoryMarkdown content={lesson.content} />
      </div>
      {showDetail && lesson.detail && (
        <div className="mt-1 border-l border-neutral-200 pl-3 text-xs leading-5 text-neutral-600 dark:border-zinc-600 dark:text-neutral-400">
          <MemoryMarkdown content={lesson.detail} />
        </div>
      )}
      {asking ? (
        <div className="mt-1.5 flex flex-wrap items-center gap-2 text-xs text-neutral-600 dark:text-neutral-300">
          <span className="min-w-0 flex-1">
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
            onClick={() => {
              setAsking(false);
              setState('idle');
            }}
          >
            {t('memoryView.learned.keep')}
          </BrutalButton>
        </div>
      ) : (
        <div className="mt-1 flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1 text-xs text-neutral-500 dark:text-neutral-400">
          <span className="shrink-0">{lessonDay(lesson.learned_at, locale, t)}</span>
          {sources.map((source) => (
            <button
              key={`${source.chat_id}-${source.turn}`}
              type="button"
              title={source.note || undefined}
              onClick={() => openChat(source.chat_id)}
              className={LINK}
            >
              {t('memoryView.learned.from', {
                title: source.title || t('memoryView.learned.untitled'),
              })}
            </button>
          ))}
          {onOpenNote && (
            <button
              type="button"
              title={lesson.page}
              onClick={() => onOpenNote(lesson.page)}
              className={LINK}
            >
              {t('memoryView.learned.openPage')}
            </button>
          )}
          {lesson.detail && (
            <button
              type="button"
              aria-expanded={showDetail}
              onClick={() => setShowDetail(!showDetail)}
              className={LINK}
            >
              {showDetail ? t('memoryView.recent.hide') : t('memoryView.learned.detail')}
            </button>
          )}
          <button type="button" onClick={() => setAsking(true)} className={`${LINK} ml-auto`}>
            {t('memoryView.learned.withdraw')}
          </button>
        </div>
      )}
    </li>
  );
};
