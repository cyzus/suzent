/**
 * A quiet line under the latest reply when it worked by something the background
 * tidy-up had learned. Opens to the lesson, where it came from, and a way to take it back.
 */

import React, { useCallback, useEffect, useState } from 'react';
import { ChevronDownIcon } from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { lessonDate } from '../../lib/lessons';
import { memoryApi } from '../../lib/memoryApi';
import type { LearnedLesson } from '../../types/memory';
import { LessonRow } from '../memory/LessonRow';

interface UsedLessonsProps {
  chatId: string;
  /** Changes when a turn has been saved, so its lessons are looked up once. */
  turnKey: number;
}

export const UsedLessons: React.FC<UsedLessonsProps> = ({ chatId, turnKey }) => {
  const { t, locale } = useI18n();
  const [lessons, setLessons] = useState<LearnedLesson[]>([]);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setLessons([]);
    setOpen(false);
    memoryApi
      .getChatMemoryActivity(chatId)
      .then((activity) => {
        if (!cancelled) setLessons(activity.recalled?.lessons ?? []);
      })
      .catch(() => {
        // Only a note about the reply; the reply reads fine without it.
      });
    return () => {
      cancelled = true;
    };
  }, [chatId, turnKey]);

  const drop = useCallback((id: string): void => {
    setLessons((current) => current.filter((lesson) => lesson.id !== id));
  }, []);

  if (lessons.length === 0) return null;
  const label =
    lessons.length === 1
      ? t('chatMessage.usedLesson', { date: lessonDate(lessons[0].learned_at, locale) })
      : t('chatMessage.usedLessons', { count: String(lessons.length) });

  return (
    <div className="chat-transcript-column mx-auto mt-2 pl-1 pr-4 md:pr-12">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className="inline-flex items-center gap-1 text-xs text-neutral-500 hover:text-brutal-black dark:text-neutral-400 dark:hover:text-white"
      >
        {label}
        <ChevronDownIcon
          aria-hidden="true"
          className={`h-3 w-3 stroke-2 transition-transform ${open ? '' : '-rotate-90'}`}
        />
      </button>
      {open && (
        <ul className="mt-1.5 divide-y divide-neutral-200 border border-neutral-200 bg-white dark:divide-zinc-700 dark:border-zinc-700 dark:bg-zinc-800">
          {lessons.map((lesson) => (
            <LessonRow key={lesson.id} lesson={lesson} currentChatId={chatId} onWithdrawn={drop} />
          ))}
        </ul>
      )}
    </div>
  );
};
