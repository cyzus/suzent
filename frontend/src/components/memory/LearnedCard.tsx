/**
 * What the background tidy-up learned lately: each lesson with the conversation it
 * came from, and the skills it drafted, waiting to be turned on. Hidden when there is
 * nothing, so the tab never opens on an empty box.
 */

import React, { useEffect, useState } from 'react';
import { useI18n } from '../../i18n';
import { isFromLastNight } from '../../lib/lessons';
import { memoryApi } from '../../lib/memoryApi';
import { deleteSkillDraft, fetchSkills, toggleSkill } from '../../lib/skillsApi';
import type { LearnedLesson } from '../../types/memory';
import type { Skill } from '../../types/skills';
import { BrutalButton } from '../BrutalButton';
import { LessonRow } from './LessonRow';
import { MemoryMarkdown } from './MemoryMarkdown';

const VISIBLE_LESSONS = 5;
const CARD = 'border border-neutral-200 bg-white dark:border-zinc-700 dark:bg-zinc-800';
const ROWS = 'divide-y divide-neutral-200 dark:divide-zinc-700';

type DraftState = 'idle' | 'busy' | 'failed' | 'on' | 'deleted';

const DraftRow: React.FC<{ draft: Skill }> = ({ draft }) => {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [state, setState] = useState<DraftState>('idle');

  const act = async (action: () => Promise<void>, done: DraftState): Promise<void> => {
    setState('busy');
    try {
      await action();
      setState(done);
    } catch {
      setState('failed');
    }
  };

  if (state === 'on' || state === 'deleted') {
    return (
      <li role="status" className="px-4 py-3 text-xs text-neutral-500 dark:text-neutral-400">
        {t(`memoryView.learned.${state === 'on' ? 'turnedOn' : 'deleted'}`, { name: draft.name })}
      </li>
    );
  }

  return (
    <li className="px-4 py-3">
      <div className="flex flex-wrap items-start gap-x-4 gap-y-2">
        <div className="min-w-0 flex-1 basis-64">
          <div className="text-sm font-semibold leading-6 text-brutal-black dark:text-white">
            {draft.name}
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
            onClick={() => void act(() => deleteSkillDraft(draft.id), 'deleted')}
          >
            {t('memoryView.learned.deleteDraft')}
          </BrutalButton>
          <BrutalButton
            surface="flat"
            size="sm"
            variant="primary"
            disabled={state === 'busy'}
            onClick={() => void act(() => toggleSkill(draft.id, true), 'on')}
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
        <div className="mt-3 max-h-80 overflow-y-auto border border-neutral-200 bg-neutral-50 px-3 py-2 text-[13px] dark:border-zinc-700 dark:bg-zinc-900">
          <MemoryMarkdown content={draft.body ?? ''} />
        </div>
      )}
    </li>
  );
};

const GroupHeader: React.FC<{ title: string; intro: string }> = ({ title, intro }) => (
  <header className="border-b border-neutral-200 px-4 py-3 dark:border-zinc-700">
    <h3 className="text-sm font-bold text-brutal-black dark:text-white">{title}</h3>
    <p className="mt-0.5 text-xs text-neutral-500 dark:text-neutral-400">{intro}</p>
  </header>
);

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

  const lastNight = lessons.length > 0 && isFromLastNight(lessons[0].learned_at);
  const visible = showAll ? lessons : lessons.slice(0, VISIBLE_LESSONS);

  return (
    <>
      {lessons.length > 0 && (
        <section className={CARD}>
          <GroupHeader
            title={lastNight ? t('memoryView.learned.lastNight') : t('memoryView.learned.recently')}
            intro={t('memoryView.learned.intro')}
          />
          <ul className={ROWS}>
            {visible.map((lesson) => (
              <LessonRow key={lesson.id} lesson={lesson} onOpenNote={onOpenNote} />
            ))}
          </ul>
          {lessons.length > VISIBLE_LESSONS && (
            <div className="border-t border-neutral-200 px-2 py-1.5 dark:border-zinc-700">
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
      )}
      {drafts.length > 0 && (
        <section className={CARD}>
          <GroupHeader
            title={t('memoryView.learned.drafts')}
            intro={t('memoryView.learned.draftsIntro')}
          />
          <ul className={ROWS}>
            {drafts.map((draft) => (
              <DraftRow key={draft.id} draft={draft} />
            ))}
          </ul>
        </section>
      )}
    </>
  );
};
