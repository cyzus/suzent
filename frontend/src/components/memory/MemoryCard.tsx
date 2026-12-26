/**
 * Memory Card Component
 * Displays a single archival memory, content first — the text is the thing worth
 * reading, so metadata is demoted to a quiet footer and only shown when it says
 * something. Importance is a spine and a badge rather than a number: most rows sit
 * at the neutral 0.5, so a figure repeated on every card would be noise.
 *
 * The kind (or, for notebook pages and early records, the category) is the one
 * piece of metadata that gets prominence, because it is what makes a scrolled list
 * legible: a fact about you and a lesson learned should not look identical.
 */

import React, { useState } from 'react';
import { DocumentTextIcon } from '@heroicons/react/24/outline';
import type { ArchivalMemory } from '../../types/memory';
import { BrutalDeleteButton } from '../BrutalDeleteButton';
import { BrutalDeleteOverlay } from '../BrutalDeleteOverlay';
import { useI18n } from '../../i18n';
import { MemoryMarkdown, stripFrontmatter } from './MemoryMarkdown';
import { useChatStore } from '../../hooks/useChatStore';
import { isChatRunning } from '../../hooks/useEventBus';
import { memoryApi } from '../../lib/memoryApi';

interface MemoryCardProps {
  memory: ArchivalMemory;
  onDelete: (memoryId: string) => Promise<void>;
  searchQuery?: string;
  compact?: boolean;
  /** Clicking a topic on a card filters the list by it. */
  onTopicClick?: (topic: string) => void;
  activeTopics?: string[];
  /** Opens a vault page (a path, or a wikilink target as written) in the vault browser. */
  onOpenNote?: (target: string) => void;
  /** A note drawn as a row of a `NoteList` rather than as a card of its own. */
  asRow?: boolean;
  /** Off under a day header, which already says when. */
  showDate?: boolean;
}

/** Whether a memory is an excerpt of a vault page rather than a memory of its own. */
export function isNoteMemory(memory: ArchivalMemory): boolean {
  return memory.metadata?.source_type === 'notebook' && !!memory.metadata?.source_file;
}

/** Notes of one stretch of the list, as rows of one box instead of a card each. */
export const NoteList: React.FC<{ count: number; children: React.ReactNode }> = ({
  count,
  children,
}) => {
  const { t } = useI18n();
  return (
    <section className="border border-neutral-200 bg-white dark:border-zinc-700 dark:bg-zinc-800">
      <h5 className="flex items-center gap-1.5 border-b border-neutral-200 px-3 py-1.5 text-[11px] font-bold text-neutral-500 dark:border-zinc-700 dark:text-neutral-400">
        <DocumentTextIcon className="h-3.5 w-3.5 stroke-2" aria-hidden="true" />
        {t('memoryCard.notesHeading', { count })}
      </h5>
      <div className="divide-y divide-neutral-200 dark:divide-zinc-700">{children}</div>
    </section>
  );
};

/**
 * Per-category card treatment. Only the accent varies — shape and spacing stay
 * constant so the list still reads as one list, not six competing ones.
 */
const CATEGORY_ACCENTS: Record<string, string> = {
  personal: 'bg-amber-50 text-amber-900 dark:bg-amber-500/15 dark:text-amber-300',
  preference: 'bg-amber-50 text-amber-900 dark:bg-amber-500/15 dark:text-amber-300',
  project: 'bg-neutral-900 text-white dark:bg-zinc-200 dark:text-zinc-900',
  knowledge: 'bg-neutral-50 text-neutral-700 dark:bg-zinc-700 dark:text-neutral-200',
  concept: 'bg-neutral-50 text-neutral-700 dark:bg-zinc-700 dark:text-neutral-200',
  synthesis: 'bg-neutral-50 text-neutral-700 dark:bg-zinc-700 dark:text-neutral-200',
  entity: 'bg-neutral-50 text-neutral-700 dark:bg-zinc-700 dark:text-neutral-200',
  literature: 'bg-neutral-50 text-neutral-700 dark:bg-zinc-700 dark:text-neutral-200',
  documentation: 'bg-neutral-50 text-neutral-700 dark:bg-zinc-700 dark:text-neutral-200',
  inbox: 'bg-neutral-100 text-neutral-700 dark:bg-zinc-700 dark:text-neutral-200',
  archive: 'bg-neutral-100 text-neutral-700 dark:bg-zinc-700 dark:text-neutral-200',
  asset: 'bg-neutral-100 text-neutral-700 dark:bg-zinc-700 dark:text-neutral-200',
  profile: 'bg-neutral-900 text-white dark:bg-zinc-200 dark:text-zinc-900',
};

const DEFAULT_ACCENT = 'bg-neutral-100 text-neutral-700 dark:bg-zinc-700 dark:text-neutral-200';

/** A typed memory is labelled by what it is about rather than by its category. */
const KIND_ACCENTS: Record<string, string> = {
  user: 'bg-amber-50 text-amber-900 dark:bg-amber-500/15 dark:text-amber-300',
  experience: 'bg-sky-50 text-sky-900 dark:bg-sky-500/15 dark:text-sky-300',
  world: 'bg-neutral-100 text-neutral-700 dark:bg-zinc-700 dark:text-neutral-200',
};

/**
 * Opens the conversation a daily-log memory was captured in. The lookup runs on
 * click, not per card, since most cards are never traced back.
 */
export const OriginLink: React.FC<{ memoryId: string; className?: string }> = ({
  memoryId,
  className = 'font-bold text-neutral-600 hover:text-brutal-black hover:underline dark:text-neutral-300 dark:hover:text-white',
}) => {
  const { t } = useI18n();
  const { loadChat, switchToView } = useChatStore();
  const [state, setState] = useState<'idle' | 'loading' | 'missing'>('idle');

  const open = async (): Promise<void> => {
    setState('loading');
    try {
      const origin = await memoryApi.getMemoryOrigin(memoryId);
      if (!origin?.chat_id) {
        setState('missing');
        return;
      }
      setState('idle');
      void loadChat(
        origin.chat_id,
        isChatRunning(origin.chat_id) ? { force: true } : { authoritative: true }
      );
      switchToView?.('chat');
    } catch {
      setState('missing');
    }
  };

  if (state === 'missing') {
    return <span className="italic">{t('memoryCard.origin.missing')}</span>;
  }
  return (
    <button
      onClick={() => void open()}
      disabled={state === 'loading'}
      className={`disabled:opacity-50 ${className}`}
    >
      {t('memoryCard.origin.link')}
    </button>
  );
};

/** Escape a user-typed query so it can go into a RegExp literal safely. */
function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

/**
 * Plain-text reduction, for the compact row only.
 *
 * The full card renders markdown properly (see `MemoryMarkdown`), but a compact row
 * is one truncated line: a heading or a code fence has nowhere to go there, so the
 * markers are dropped rather than rendered.
 */
export function noteTitle(path: string): string {
  return (path.split('/').pop() ?? path).replace(/\.md$/i, '');
}

/**
 * A note chunk names its page above the text, so a chunk that opens with the
 * page's own `# Title` would show the title twice.
 */
export function withoutTitle(raw: string, title: string): string {
  const body = stripFrontmatter(raw);
  const heading = body.match(/^#\s+(.+)\n*/);
  if (heading && heading[1].trim().toLowerCase() === title.toLowerCase()) {
    return body.slice(heading[0].length);
  }
  return body;
}

export function readableContent(raw: string): string {
  return stripFrontmatter(raw)
    .replace(/!?\[\[([^\]|]+)(?:\|([^\]]+))?\]\]/g, (_m, target: string, label?: string) =>
      (label || target.split('#')[0].split('/').pop() || target).replace(/\.md$/i, '').trim()
    )
    .replace(/^[ \t]*\|?[ \t:|-]+\|[ \t:|-]*$/gm, '')
    .replace(/^[ \t]*\|(.*)\|[ \t]*$/gm, (_m, cells: string) =>
      cells
        .split('|')
        .map((c) => c.trim())
        .filter(Boolean)
        .join(' · ')
    )
    .replace(/^>\s*\[![\w-]+\][+-]?\s*/gm, '')
    .replace(/^>\s?/gm, '')
    .replace(/^#{1,6}\s+/gm, '')
    .replace(/\*\*([^*]+)\*\*/g, '$1')
    .replace(/(^|[\s(])\*([^*\n]+)\*/g, '$1$2')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/^\s*[-*]\s+/gm, '• ')
    .trim();
}

export const MemoryCard: React.FC<MemoryCardProps> = ({
  memory,
  onDelete,
  searchQuery,
  compact = false,
  onTopicClick,
  activeTopics = [],
  onOpenNote,
  asRow = false,
  showDate = true,
}) => {
  const { t } = useI18n();
  const [isDeleting, setIsDeleting] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [isExpanded, setIsExpanded] = useState(false);

  const handleDelete = async () => {
    setIsDeleting(true);
    try {
      await onDelete(memory.id);
    } catch (error) {
      console.error('Failed to delete memory:', error);
      setIsDeleting(false);
      setShowConfirm(false);
    }
  };

  const formatDate = (dateString: string) => {
    try {
      const date = new Date(dateString);
      const now = new Date();
      const diffDays = Math.floor((now.getTime() - date.getTime()) / (1000 * 60 * 60 * 24));

      if (diffDays === 0) return t('memoryCard.today');
      if (diffDays === 1) return t('memoryCard.yesterday');
      if (diffDays < 7) return t('memoryCard.daysAgo', { count: String(diffDays) });

      return date.toLocaleDateString('en-US', {
        year: 'numeric',
        month: 'short',
        day: 'numeric',
      });
    } catch {
      return dateString;
    }
  };

  const getImportanceLabel = (importance: number) => {
    if (importance >= 0.8) return t('memoryCard.importance.highShort');
    if (importance >= 0.5) return t('memoryCard.importance.medShort');
    return t('memoryCard.importance.lowShort');
  };

  const isFrequentlyAccessed = memory.access_count >= 5;

  const highlightText = (text: string, query?: string) => {
    if (!query || query.trim() === '') return text;

    const parts = text.split(new RegExp(`(${escapeRegExp(query)})`, 'gi'));
    return (
      <>
        {parts.map((part, i) =>
          part.toLowerCase() === query.toLowerCase() ? (
            <mark key={i} className="bg-brutal-yellow text-brutal-black font-bold px-0.5">
              {part}
            </mark>
          ) : (
            part
          )
        )}
      </>
    );
  };

  const topics: string[] = memory.metadata?.topics || [];
  const kind = memory.metadata?.kind as string | undefined;
  const category = memory.metadata?.category as string | undefined;
  const typedKind = kind && kind in KIND_ACCENTS ? kind : undefined;
  const badgeLabel = typedKind ? t(`memoryCard.kind.${typedKind}`) : category?.replace(/_/g, ' ');
  const categoryAccent = typedKind
    ? KIND_ACCENTS[typedKind]
    : (category && CATEGORY_ACCENTS[category]) || DEFAULT_ACCENT;
  const isLogged = memory.metadata?.source_type === 'archive_log';
  const sourceFile = memory.metadata?.source_file as string | undefined;
  const isNote = isNoteMemory(memory);
  const pageName = isNote && sourceFile ? noteTitle(sourceFile) : '';
  const folder = isNote && sourceFile ? sourceFile.split('/').slice(0, -1).join('/') : '';
  const body = isNote ? withoutTitle(memory.content, pageName) : memory.content;
  const content = readableContent(body);
  const noteLink = (compactLink: boolean): React.ReactNode =>
    onOpenNote && sourceFile ? (
      <button
        type="button"
        onClick={() => onOpenNote(sourceFile)}
        title={t('memoryCard.openNote', { path: sourceFile })}
        className={`inline-flex min-w-0 items-center gap-1 text-left text-brutal-black hover:underline dark:text-white ${
          compactLink ? 'font-mono' : 'font-bold'
        }`}
      >
        <DocumentTextIcon className="h-3.5 w-3.5 shrink-0 stroke-2" aria-hidden="true" />
        <span className="truncate">{pageName}</span>
      </button>
    ) : (
      <span className="truncate font-mono">{sourceFile}</span>
    );
  // Roughly four lines of prose — past that the card needs a "show more".
  const shouldTruncate = content.length > 320;

  const spineClass =
    memory.importance >= 0.8
      ? 'bg-brutal-black dark:bg-white'
      : memory.importance >= 0.5
        ? 'bg-neutral-300 dark:bg-zinc-600'
        : 'bg-neutral-200 dark:bg-zinc-700';

  if (compact) {
    return (
      <div className="border border-neutral-200 bg-white dark:border-zinc-700 dark:bg-zinc-800 hover:bg-neutral-50 dark:hover:bg-zinc-700 transition-all group relative">
        {/* Inline delete confirmation overlay */}
        {showConfirm && (
          <BrutalDeleteOverlay
            onConfirm={handleDelete}
            onCancel={() => setShowConfirm(false)}
            isDeleting={isDeleting}
            title={t('memoryCard.delete.confirmTitleCompact')}
            confirmText={t('memoryCard.delete.confirmYes')}
            layout="vertical"
          />
        )}

        <div className="p-2 flex items-center gap-3">
          {/* Importance Indicator */}
          <div
            className={`w-1.5 h-8 shrink-0 ${spineClass}`}
            title={t('memoryCard.importance.tooltip', { value: memory.importance.toFixed(2) })}
          ></div>

          {/* Content Preview */}
          <div className="flex-1 min-w-0">
            <p className="truncate text-sm leading-6 text-brutal-black dark:text-neutral-100">
              {highlightText(content, searchQuery)}
            </p>
            <div className="flex items-center gap-2 text-[10px] text-neutral-500 dark:text-neutral-400 mt-0.5">
              {badgeLabel && (
                <span
                  className={`border border-neutral-300 px-1 font-bold uppercase dark:border-zinc-600 ${categoryAccent}`}
                >
                  {badgeLabel}
                </span>
              )}
              <span className="font-bold uppercase">{formatDate(memory.created_at)}</span>
              {isNote
                ? noteLink(true)
                : !isLogged &&
                  sourceFile && <span className="truncate font-mono">{sourceFile}</span>}
              {topics.length > 0 && <span className="font-mono">{topics[0]}</span>}
            </div>
          </div>

          {/* Actions */}
          <div className="flex items-center gap-2">
            <BrutalDeleteButton
              onClick={() => setShowConfirm(true)}
              className="w-6 h-6 border opacity-0 group-hover:opacity-100 transition-opacity"
              title={t('memoryCard.delete.button')}
            />
          </div>
        </div>
      </div>
    );
  }

  // A note chunk is an excerpt of a page the user can open, not a memory to read
  // in full: a quiet reference that names the page and opens it.
  if (isNote && !compact) {
    return (
      <article
        className={`group relative transition-colors hover:bg-neutral-50 dark:hover:bg-zinc-700/50 ${
          asRow ? '' : 'border border-neutral-200 bg-white dark:border-zinc-700 dark:bg-zinc-800'
        }`}
      >
        {showConfirm && (
          <BrutalDeleteOverlay
            onConfirm={handleDelete}
            onCancel={() => setShowConfirm(false)}
            isDeleting={isDeleting}
            title={t('memoryCard.delete.confirmTitleCompact')}
            confirmText={t('memoryCard.delete.confirmYes')}
            layout="vertical"
          />
        )}
        <button
          type="button"
          onClick={() => sourceFile && onOpenNote?.(sourceFile)}
          disabled={!onOpenNote}
          title={sourceFile ? t('memoryCard.openNote', { path: sourceFile }) : undefined}
          className="block w-full px-3 py-2.5 pr-10 text-left disabled:cursor-default"
        >
          <span className="flex min-w-0 items-baseline gap-2">
            <span className="truncate text-[13px] font-bold text-brutal-black group-hover:underline dark:text-white">
              {pageName}
            </span>
            {folder && (
              <span className="truncate font-mono text-[10px] text-neutral-400">{folder}</span>
            )}
            {!asRow && (
              <span className="ml-auto shrink-0 pl-2 text-[11px] text-neutral-500">
                {formatDate(memory.created_at)}
              </span>
            )}
          </span>
          {content && (
            <span className="mt-0.5 line-clamp-2 block text-[13px] leading-5 text-neutral-600 dark:text-neutral-400">
              {highlightText(content, searchQuery)}
            </span>
          )}
        </button>
        <BrutalDeleteButton
          onClick={() => setShowConfirm(true)}
          className="absolute right-2 top-2 h-6 w-6 border opacity-0 transition-opacity group-hover:opacity-100"
          title={t('memoryCard.delete.buttonTitle')}
        />
      </article>
    );
  }

  // The kind leads as a small stamp, the text carries the card, and everything
  // else is one quiet line: a day header already says when, so no "new" badge.
  const kindDot =
    typedKind === 'user'
      ? 'bg-amber-400/85'
      : typedKind === 'experience'
        ? 'bg-sky-500/80'
        : 'bg-neutral-400 dark:bg-zinc-500';
  return (
    <article className="group relative border border-neutral-200 bg-white transition-colors dark:border-zinc-700 dark:bg-zinc-800">
      {showConfirm && (
        <BrutalDeleteOverlay
          onConfirm={handleDelete}
          onCancel={() => setShowConfirm(false)}
          isDeleting={isDeleting}
          title={t('memoryCard.delete.confirmTitle')}
          confirmText={t('memoryCard.delete.confirmDelete')}
          cancelText={t('memoryCard.delete.cancel')}
          layout="vertical"
        />
      )}

      <div className="px-4 pb-3 pt-3">
        <header className="mb-1.5 flex items-center gap-2 pr-7 text-[11px]">
          {badgeLabel && (
            <span className="inline-flex items-center gap-1.5 font-bold uppercase tracking-wide text-brutal-black dark:text-white">
              <span className={`h-2 w-2 border border-black/15 dark:border-white/15 ${kindDot}`} />
              {badgeLabel}
            </span>
          )}
          {memory.importance >= 0.8 && (
            <span className="font-bold text-brutal-black dark:text-white">
              · {t('memoryCard.important')}
            </span>
          )}
          {memory.importance < 0.5 && (
            <span className="text-neutral-400">· {getImportanceLabel(memory.importance)}</span>
          )}
          {showDate && <span className="text-neutral-500">· {formatDate(memory.created_at)}</span>}
          {memory.similarity !== undefined && memory.similarity > 0 && (
            <span className="ml-auto font-mono text-neutral-500">
              {(memory.similarity * 100).toFixed(0)}%
            </span>
          )}
        </header>

        <div
          className={`relative text-brutal-black dark:text-neutral-100 ${
            !isExpanded && shouldTruncate ? 'max-h-56 overflow-hidden' : ''
          }`}
        >
          <MemoryMarkdown content={memory.content} searchQuery={searchQuery} />
          {!isExpanded && shouldTruncate && (
            <div className="pointer-events-none absolute inset-x-0 bottom-0 h-10 bg-linear-to-t from-white to-transparent dark:from-zinc-800" />
          )}
        </div>
        {shouldTruncate && (
          <button
            onClick={() => setIsExpanded(!isExpanded)}
            className="mt-1 text-[11px] font-bold text-neutral-500 hover:text-brutal-black dark:hover:text-white"
          >
            {isExpanded ? t('memoryCard.showLess') : t('memoryCard.showMore')}
          </button>
        )}

        <footer className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-neutral-500 dark:text-neutral-400">
          {topics.slice(0, 3).map((topic: string) =>
            onTopicClick ? (
              <button
                key={topic}
                onClick={() => onTopicClick(topic)}
                className={`transition-colors hover:text-brutal-black dark:hover:text-white ${
                  activeTopics.includes(topic) ? 'font-bold text-brutal-black dark:text-white' : ''
                }`}
                title={t('memoryCard.meta.filterByTopic', { topic })}
              >
                #{topic}
              </button>
            ) : (
              <span key={topic}>#{topic}</span>
            )
          )}
          {isFrequentlyAccessed && (
            <span title={`${t('memoryCard.meta.views')} ${memory.access_count}`}>
              {t('memoryCard.badges.hot')} · {memory.access_count}
            </span>
          )}
          <span className="ml-auto flex items-center gap-3">
            {isLogged ? (
              <OriginLink memoryId={memory.id} />
            ) : (
              sourceFile && (
                <span className="font-mono" title={String(category || '')}>
                  {sourceFile}
                </span>
              )
            )}
          </span>
        </footer>
      </div>

      <BrutalDeleteButton
        onClick={() => setShowConfirm(true)}
        className="absolute right-2 top-2 h-6 w-6 border opacity-0 transition-opacity group-hover:opacity-100"
        title={t('memoryCard.delete.buttonTitle')}
      />
    </article>
  );
};
