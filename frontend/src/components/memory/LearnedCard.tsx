/**
 * What the background tidy-up learned lately: each lesson with the conversation it
 * came from, and the skills it drafted, waiting to be turned on. Hidden when there is
 * nothing, so the tab never opens on an empty box.
 */

import React, { useCallback, useEffect, useState } from 'react';
import { useI18n } from '../../i18n';
import { isFromLastNight } from '../../lib/lessons';
import { memoryApi } from '../../lib/memoryApi';
import { deleteSkillDraft, fetchSkills, toggleSkill } from '../../lib/skillsApi';
import type { LearnedLesson } from '../../types/memory';
import type { Skill } from '../../types/skills';
import { BrutalButton } from '../BrutalButton';
import { LessonRow } from './LessonRow';
import { MemoryMarkdown } from './MemoryMarkdown';

const VISIBLE_LESSONS = 4;

interface DraftRowProps {
  draft: Skill;
  onDone: (id: string) => void;
}

const DraftRow: React.FC<DraftRowProps> = ({ draft, onDone }) => {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [state, setState] = useState<'idle' | 'busy' | 'failed'>('idle');

  const act = async (action: () => Promise<void>): Promise<void> => {
    setState('busy');
    try {
      await action();
      onDone(draft.id);
    } catch {
      setState('failed');
    }
  };

  return (
    <li className="px-3 py-2.5">
      <div className="flex flex-wrap items-start gap-x-3 gap-y-2">
        <div className="min-w-0 flex-1 basis-60">
          <div className="text-[13px] font-semibold leading-5 text-brutal-black dark:text-white">
            {t('memoryView.learned.draft', { name: draft.name })}
          </div>
          <p className="text-xs leading-5 text-neutral-600 dark:text-neutral-400">
            {draft.description}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <BrutalButton
            surface="flat"
            size="sm"
            variant="ghost"
            aria-expanded={open}
            onClick={() => setOpen(!open)}
          >
            {open ? t('memoryView.recent.hide') : t('memoryView.learned.read')}
          </BrutalButton>
          <BrutalButton
            surface="flat"
            size="sm"
            disabled={state === 'busy'}
            onClick={() => void act(() => deleteSkillDraft(draft.id))}
          >
            {t('memoryView.learned.deleteDraft')}
          </BrutalButton>
          <BrutalButton
            surface="flat"
            size="sm"
            variant="primary"
            disabled={state === 'busy'}
            onClick={() => void act(() => toggleSkill(draft.id, true))}
          >
            {t('memoryView.learned.turnOn')}
          </BrutalButton>
        </div>
      </div>
      {state === 'failed' && (
        <p role="alert" className="mt-1 text-xs text-brutal-red">
          {t('memoryView.learned.draftFailed')}
        </p>
      )}
      {open && (
        <div className="mt-2 max-h-80 overflow-y-auto border border-neutral-200 bg-neutral-50 px-3 py-2 text-[13px] dark:border-zinc-700 dark:bg-zinc-900">
          <MemoryMarkdown content={draft.body ?? ''} />
        </div>
      )}
    </li>
  );
};

interface LearnedCardProps {
  onOpenNote: (target: string) => void;
  /** When the last tidy-up finished; a new one brings new lessons. */
  lastRun?: string | null;
}

export const LearnedCard: React.FC<LearnedCardProps> = ({ onOpenNote, lastRun }) => {
  const { t } = useI18n();
  const [lessons, setLessons] = useState<LearnedLesson[]>([]);
  const [drafts, setDrafts] = useState<Skill[]>([]);
  const [showAll, setShowAll] = useState(false);

  useEffect(() => {
    let cancelled = false;
    // Each half stands without the other, and the page without both.
    memoryApi
      .getLearnedLessons()
      .then((next) => {
        if (!cancelled) setLessons(next);
      })
      .catch(() => {
        if (!cancelled) setLessons([]);
      });
    fetchSkills()
      .then((skills) => {
        if (!cancelled) setDrafts(skills.filter((skill) => skill.draft && !skill.enabled));
      })
      .catch(() => {
        if (!cancelled) setDrafts([]);
      });
    return () => {
      cancelled = true;
    };
  }, [lastRun]);

  const dropLesson = useCallback((id: string): void => {
    setLessons((current) => current.filter((lesson) => lesson.id !== id));
  }, []);
  const dropDraft = useCallback((id: string): void => {
    setDrafts((current) => current.filter((draft) => draft.id !== id));
  }, []);

  if (lessons.length === 0 && drafts.length === 0) return null;

  const lastNight = lessons.length > 0 && isFromLastNight(lessons[0].learned_at);
  const visible = showAll ? lessons : lessons.slice(0, VISIBLE_LESSONS);

  return (
    <section
      aria-label={t('memoryView.learned.recently')}
      className="border border-neutral-200 bg-white dark:border-zinc-700 dark:bg-zinc-800"
    >
      <header className="border-b border-neutral-200 px-3 py-2 dark:border-zinc-700">
        <h3 className="font-brutal text-base uppercase leading-none tracking-tight text-brutal-black dark:text-white">
          {lastNight ? t('memoryView.learned.lastNight') : t('memoryView.learned.recently')}
        </h3>
        <p className="mt-1 text-[11px] text-neutral-600 dark:text-neutral-400">
          {t('memoryView.learned.intro')}
        </p>
      </header>
      <ul className="divide-y divide-neutral-200 dark:divide-zinc-700">
        {drafts.map((draft) => (
          <DraftRow key={draft.id} draft={draft} onDone={dropDraft} />
        ))}
        {visible.map((lesson) => (
          <LessonRow
            key={lesson.id}
            lesson={lesson}
            onWithdrawn={dropLesson}
            onOpenNote={onOpenNote}
          />
        ))}
      </ul>
      {lessons.length > VISIBLE_LESSONS && (
        <div className="border-t border-neutral-200 px-3 py-1.5 dark:border-zinc-700">
          <BrutalButton
            surface="flat"
            size="sm"
            variant="ghost"
            aria-expanded={showAll}
            onClick={() => setShowAll(!showAll)}
          >
            {showAll
              ? t('memoryView.recent.hide')
              : t('memoryView.learned.showAll', { count: String(lessons.length) })}
          </BrutalButton>
        </div>
      )}
    </section>
  );
};
