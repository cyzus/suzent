/**
 * Compact overview section showing what rules, project context, and skills are
 * loaded into the current normal Agent session, plus an inline-expandable
 * session memory row when the chat actually recalled or saved facts.
 */

import { useEffect, useState } from 'react';
import {
  ChevronRightIcon,
  CircleStackIcon,
  DocumentTextIcon,
  SparklesIcon,
} from '@heroicons/react/24/outline';
import { savedFactKey, type MemorySection } from '../../hooks/useMemorySection';
import { useEventBus } from '../../hooks/useEventBus';
import { useI18n } from '../../i18n';
import { memoryApi } from '../../lib/memoryApi';
import type { ContextBreakdown } from '../../types/contextUsage';
import type { RepositoryContextResponse } from '../../types/memory';

// Exclude catalog advertisements (`skills_reminder_hook`) and legacy generic
// markers so only actually loaded skill names are surfaced.
const NON_LOADED_SKILL_ITEMS = new Set([
  'skills_reminder_hook',
  'skill_invocation',
  'skill_execute',
]);
const MAX_INLINE_SAVED = 5;

export function extractLoadedSkillNames(breakdown?: ContextBreakdown | null): string[] {
  const skillsCategory = breakdown?.categories.find((cat) => cat.id === 'skills');
  if (!skillsCategory) return [];
  const seen = new Set<string>();
  const names: string[] = [];
  for (const item of skillsCategory.items) {
    const name = item.name.trim();
    if (!name || NON_LOADED_SKILL_ITEMS.has(name) || seen.has(name)) continue;
    seen.add(name);
    names.push(name);
  }
  return names;
}

export interface LoadedContextData {
  repoContext: RepositoryContextResponse | null;
  loading: boolean;
}

export function useLoadedContext(chatId: string | null | undefined): LoadedContextData {
  const { activeStreams } = useEventBus();
  const streaming = !!chatId && activeStreams.has(chatId);
  const [loadedFor, setLoadedFor] = useState<string | null>(null);
  const [repoContext, setRepoContext] = useState<RepositoryContextResponse | null>(null);

  useEffect(() => {
    if (!chatId) return;
    let cancelled = false;
    memoryApi
      .getRepositoryContext(chatId)
      .then((next) => {
        if (cancelled) return;
        setRepoContext(next);
        setLoadedFor(chatId);
      })
      .catch(() => {
        if (cancelled) return;
        setRepoContext(null);
        setLoadedFor(chatId);
      });
    return () => {
      cancelled = true;
    };
  }, [chatId, streaming]);

  const current = loadedFor === chatId;
  return {
    repoContext: current ? repoContext : null,
    loading: Boolean(chatId) && !current,
  };
}

export interface LoadedContextBodyProps {
  repoContext: RepositoryContextResponse | null;
  skills: string[];
  memorySection?: MemorySection | null;
  defaultMemoryOpen?: boolean;
}

export function countLoadedContextItems({
  repoContext,
  skills,
  memorySection,
}: LoadedContextBodyProps): number {
  const hasProjectContext = Boolean(repoContext?.project.content.trim());
  const instructionCount = repoContext?.instructions.length ?? 0;
  const recalledCount = memorySection?.enabled
    ? (memorySection.activity?.recalled?.items.length ?? 0)
    : 0;
  const savedCount = memorySection?.enabled ? (memorySection.activity?.saved.length ?? 0) : 0;
  const hasMemoryActivity =
    Boolean(memorySection?.enabled) &&
    (recalledCount > 0 || savedCount > 0 || Boolean(memorySection?.extracting));
  return (
    (hasProjectContext ? 1 : 0) + instructionCount + skills.length + (hasMemoryActivity ? 1 : 0)
  );
}

export function LoadedContextBody({
  repoContext,
  skills,
  memorySection,
  defaultMemoryOpen = false,
}: LoadedContextBodyProps): JSX.Element | null {
  const { t } = useI18n();
  const [memoryOpen, setMemoryOpen] = useState(defaultMemoryOpen);
  const hasProjectContext = Boolean(repoContext?.project.content.trim());
  const instructions = repoContext?.instructions ?? [];
  const recalled = memorySection?.enabled ? (memorySection.activity?.recalled?.items ?? []) : [];
  const saved = memorySection?.enabled ? (memorySection.activity?.saved ?? []) : [];
  const extracting = Boolean(memorySection?.enabled && memorySection.extracting);
  const hasMemoryActivity = recalled.length > 0 || saved.length > 0 || extracting;

  const files: Array<{ key: string; name: string; source: string; path: string }> = [];
  if (hasProjectContext && repoContext) {
    files.push({
      key: `project:${repoContext.project.path}`,
      name: 'context.md',
      source: t('sidebar.loadedContext.projectSource'),
      path: repoContext.project.path,
    });
  }
  for (const instruction of instructions) {
    files.push({
      key: `instruction:${instruction.path}`,
      name: instruction.name,
      source: t(`repositoryContext.sources.${instruction.source}`),
      path: instruction.path,
    });
  }

  if (files.length === 0 && skills.length === 0 && !hasMemoryActivity) {
    return null;
  }

  const memoryParts: string[] = [];
  if (recalled.length > 0) {
    memoryParts.push(t('sidebar.loadedContext.recalledCount', { count: String(recalled.length) }));
  }
  if (saved.length > 0) {
    memoryParts.push(t('sidebar.loadedContext.savedCount', { count: String(saved.length) }));
  }
  if (extracting) {
    memoryParts.push(t('sidebar.memory.saving'));
  }

  return (
    <div className="space-y-1.5 text-xs">
      {files.length > 0 && (
        <ul className="space-y-1">
          {files.map((file) => (
            <li
              key={file.key}
              className="flex items-center justify-between gap-2 text-neutral-700 dark:text-neutral-200"
              title={file.path}
            >
              <span className="flex min-w-0 items-center gap-1.5 font-mono text-[11px]">
                <DocumentTextIcon
                  className="h-3.5 w-3.5 shrink-0 text-neutral-400 dark:text-neutral-500"
                  aria-hidden="true"
                />
                <span className="truncate">{file.name}</span>
              </span>
              <span className="shrink-0 text-[10.5px] text-neutral-400 dark:text-neutral-500">
                {file.source}
              </span>
            </li>
          ))}
        </ul>
      )}

      {skills.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
          <SparklesIcon
            className="h-3.5 w-3.5 shrink-0 text-neutral-400 dark:text-neutral-500"
            aria-hidden="true"
          />
          <span className="text-[11px] text-neutral-500 dark:text-neutral-400">
            {t('sidebar.loadedContext.skills')}
          </span>
          {skills.map((skill) => (
            <span
              key={skill}
              className="rounded border border-neutral-200 bg-white px-1.5 py-0.5 font-mono text-[10px] text-neutral-700 dark:border-zinc-700 dark:bg-zinc-800 dark:text-neutral-200"
            >
              {skill}
            </span>
          ))}
        </div>
      )}

      {hasMemoryActivity && (
        <div className="pt-0.5">
          <button
            type="button"
            onClick={() => setMemoryOpen((open) => !open)}
            aria-expanded={memoryOpen}
            className="flex w-full items-center justify-between gap-2 rounded py-0.5 text-left text-xs transition-colors hover:text-brutal-black dark:hover:text-white"
          >
            <span className="flex min-w-0 items-center gap-1.5 text-neutral-700 dark:text-neutral-200">
              <CircleStackIcon
                className="h-3.5 w-3.5 shrink-0 text-neutral-400 dark:text-neutral-500"
                aria-hidden="true"
              />
              <span className="truncate font-mono text-[11px]">
                {t('sidebar.loadedContext.memoryActivity')}
              </span>
              <ChevronRightIcon
                className={`h-3 w-3 shrink-0 text-neutral-400 transition-transform dark:text-zinc-400 ${memoryOpen ? 'rotate-90' : ''}`}
                aria-hidden="true"
              />
            </span>
            <span className="shrink-0 truncate font-mono text-[10.5px] text-neutral-400 dark:text-neutral-500">
              {memoryParts.join(' · ')}
            </span>
          </button>

          {memoryOpen && (
            <div className="mt-1.5 space-y-2 border-l border-neutral-200 pl-3 dark:border-zinc-700/80">
              {recalled.length > 0 && (
                <div>
                  <div className="mb-0.5 font-mono text-[10px] uppercase tracking-wide text-neutral-400 dark:text-zinc-500">
                    {t('sidebar.memory.thisTurn')}
                  </div>
                  <ul className="space-y-1">
                    {recalled.map((item) => (
                      <li
                        key={item.id}
                        className="flex items-start gap-1.5 text-[11px] leading-snug text-neutral-600 dark:text-neutral-300"
                        title={item.content}
                      >
                        <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-neutral-300 dark:bg-zinc-600" />
                        <span className="line-clamp-2 break-words">{item.content}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {(saved.length > 0 || extracting) && (
                <div>
                  <div className="mb-0.5 font-mono text-[10px] uppercase tracking-wide text-neutral-400 dark:text-zinc-500">
                    {t('sidebar.memory.savedHere')}
                  </div>
                  {extracting && (
                    <p className="py-0.5 text-[11px] text-neutral-500 dark:text-neutral-400">
                      {t('sidebar.memory.saving')}
                    </p>
                  )}
                  {saved.length > 0 && (
                    <ul className="space-y-1">
                      {saved.slice(0, MAX_INLINE_SAVED).map((fact) => {
                        const key = savedFactKey(fact);
                        const isFresh = Boolean(memorySection?.fresh.has(key));
                        return (
                          <li
                            key={key}
                            className="flex items-start gap-1.5 text-[11px] leading-snug text-neutral-600 dark:text-neutral-300"
                            title={fact.content}
                          >
                            <span
                              className={`mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full ${
                                isFresh ? 'bg-brutal-blue' : 'bg-neutral-300 dark:bg-zinc-600'
                              }`}
                            />
                            <span className="break-words">
                              {isFresh && (
                                <span className="mr-1 font-medium text-brutal-blue">
                                  {t('sidebar.memory.new')}
                                </span>
                              )}
                              {fact.revision && (
                                <span className="mr-1 text-neutral-400 dark:text-neutral-500">
                                  {t('memoryView.recent.revisedLabel')}
                                </span>
                              )}
                              {fact.content}
                            </span>
                          </li>
                        );
                      })}
                    </ul>
                  )}
                  {saved.length > MAX_INLINE_SAVED && (
                    <p className="mt-1 font-mono text-[10px] text-neutral-400 dark:text-zinc-500">
                      {t('sidebar.memory.savedTotal', { count: String(saved.length) })}
                    </p>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
