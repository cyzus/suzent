import { useSidebarExpansion } from './SidebarExpansionContext';
import { ExpandedSurfaceCard } from '../ExpandedSurfaceCard';
import { FullscreenButton } from '../FullscreenButton';
import { useCallback, useEffect, useRef, useState } from 'react';
import {
  CheckIcon,
  ChevronDownIcon,
  ClipboardDocumentIcon,
  PencilIcon,
  XMarkIcon,
} from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { useChatStreamingStore } from '../../hooks/useChatStore';
import { memoryApi } from '../../lib/memoryApi';
import type { RepositoryContextResponse, RepositoryInstruction } from '../../types/memory';
import { BrutalButton, BrutalIconButton } from '../BrutalButton';
import { WorkspacePanel } from '../WorkspacePanel';
import { MarkdownRenderer } from '../chat/MarkdownRenderer';

interface RepositoryContextViewProps {
  chatId: string;
}

interface LoadedRepositoryContext {
  chatId: string;
  data: RepositoryContextResponse;
}

interface RepositoryContextError {
  chatId: string;
  message: string;
}

interface ContextFileCardProps {
  name: string;
  content: string;
  sourceLabel: string;
  path: string;
  editable?: boolean;
  onSave?: (content: string) => Promise<void>;
}

export function ContextFileCard({
  name,
  content,
  sourceLabel,
  path,
  editable = false,
  onSave,
}: ContextFileCardProps) {
  const { t } = useI18n();
  const sidebarExpansion = useSidebarExpansion();
  const [expanded, setExpanded] = useState(false);
  const [enlarged, setEnlarged] = useState(false);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(content);
  const [saving, setSaving] = useState(false);
  const [saveFailed, setSaveFailed] = useState(false);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    setDraft(content);
    setSaveFailed(false);
  }, [content]);

  const copy = async () => {
    await navigator.clipboard.writeText(content);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 2000);
  };

  const save = async () => {
    if (!onSave || draft === content) {
      setEditing(false);
      return;
    }
    setSaving(true);
    setSaveFailed(false);
    try {
      await onSave(draft);
      setEditing(false);
    } catch {
      setSaveFailed(true);
    } finally {
      setSaving(false);
    }
  };

  const cancel = () => {
    setDraft(content);
    setSaveFailed(false);
    setEditing(false);
  };

  const closeEnlarged = () => {
    if (saving) return;
    cancel();
    setEnlarged(false);
  };

  const body = (
    <div className="wrap-break-word px-3 py-2.5 text-[13px] leading-5 text-slate-700 dark:text-zinc-200 [&_blockquote]:my-2 [&_li]:my-0 [&_ol]:my-1.5 [&_p]:my-1.5 [&_pre]:my-2 [&_ul]:my-1.5">
      <MarkdownRenderer content={content} compact />
    </div>
  );

  return (
    <>
      <article className="border border-neutral-200 bg-white dark:border-zinc-800 dark:bg-zinc-900">
        <div className="flex items-start gap-3 px-3 py-2.5">
          <button
            type="button"
            onClick={() => setExpanded((value) => !value)}
            className="min-w-0 flex-1 text-left focus:outline-hidden"
            aria-expanded={expanded}
          >
            <div className="flex min-w-0 items-center gap-2">
              <ChevronDownIcon
                className={`h-3.5 w-3.5 shrink-0 stroke-[2] text-neutral-500 transition-transform dark:text-zinc-400 ${expanded ? '' : '-rotate-90'}`}
              />
              <span
                className="truncate text-xs font-semibold text-zinc-900 dark:text-zinc-100"
                title={name}
              >
                {name}
              </span>
            </div>
            <div className="ml-5.5 mt-1.5 flex min-w-0 items-center gap-2">
              <span className="truncate border border-neutral-200 bg-neutral-50 px-1.5 py-0.5 text-[10px] font-medium leading-none text-neutral-600 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300">
                {sourceLabel}
              </span>
            </div>
            <p
              className="ml-5.5 mt-1.5 truncate font-mono text-[10.5px] leading-none text-neutral-500 dark:text-zinc-400"
              title={path}
            >
              {path}
            </p>
          </button>

          <FullscreenButton
            expanded={sidebarExpansion?.expanded}
            onClick={() => {
              if (sidebarExpansion) {
                setExpanded(true);
                sidebarExpansion.toggle();
              } else setEnlarged(true);
            }}
          />
        </div>

        {expanded && (
          <div className="border-t border-neutral-200 bg-neutral-50/70 dark:border-zinc-800 dark:bg-zinc-950/60">
            {body}
          </div>
        )}
      </article>

      <WorkspacePanel open={enlarged} onClose={closeEnlarged} closeOnEscape={!editing}>
        <ExpandedSurfaceCard
          title={name}
          subtitle={path}
          onShrink={closeEnlarged}
          shrinkDisabled={saving}
          actions={
            !editing && (
              <>
                <BrutalIconButton
                  label={copied ? t('coreMemory.copiedText') : t('common.copy')}
                  onClick={copy}
                >
                  {copied ? (
                    <CheckIcon className="h-4 w-4 stroke-[2.5]" />
                  ) : (
                    <ClipboardDocumentIcon className="h-4 w-4 stroke-2" />
                  )}
                </BrutalIconButton>
                {editable && (
                  <BrutalIconButton
                    label={t('common.edit')}
                    onClick={() => {
                      setSaveFailed(false);
                      setEditing(true);
                    }}
                  >
                    <PencilIcon className="h-4 w-4 stroke-2" />
                  </BrutalIconButton>
                )}
              </>
            )
          }
        >
          <div className="scrollbar-thin min-h-0 flex-1 overflow-y-auto bg-neutral-50 dark:bg-zinc-900">
            {editing ? (
              <div className="flex h-full min-h-0 flex-col gap-2 p-3">
                {saveFailed && (
                  <div
                    role="alert"
                    className="border border-brutal-red/40 bg-red-50/70 px-2.5 py-2 text-xs text-brutal-red dark:bg-red-950/20"
                  >
                    {t('repositoryContext.saveFailed')}
                  </div>
                )}
                <textarea
                  value={draft}
                  onChange={(event) => setDraft(event.target.value)}
                  className="min-h-0 w-full flex-1 resize-none border border-neutral-300 bg-white p-3 font-mono text-xs leading-5 text-zinc-900 focus:border-neutral-500 focus:outline-hidden dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-100 dark:focus:border-zinc-500"
                  autoFocus
                />
                <div className="flex shrink-0 justify-end gap-2">
                  <BrutalIconButton label={t('common.cancel')} onClick={cancel} disabled={saving}>
                    <XMarkIcon className="h-4 w-4 stroke-[2.5]" />
                  </BrutalIconButton>
                  <BrutalIconButton
                    label={saving ? t('common.saving') : t('common.save')}
                    onClick={() => void save()}
                    disabled={saving || draft === content}
                  >
                    <CheckIcon className="h-4 w-4 stroke-[2.5]" />
                  </BrutalIconButton>
                </div>
              </div>
            ) : (
              <div className="p-1">{body}</div>
            )}
          </div>
        </ExpandedSurfaceCard>
      </WorkspacePanel>
    </>
  );
}

export function RepositoryContextView({ chatId }: RepositoryContextViewProps) {
  const { t } = useI18n();
  const { isStreaming } = useChatStreamingStore();
  const previousStreaming = useRef(isStreaming);
  const requestSequence = useRef(0);
  const [loadedContext, setLoadedContext] = useState<LoadedRepositoryContext | null>(null);
  const [loadingChatId, setLoadingChatId] = useState<string | null>(chatId);
  const [loadError, setLoadError] = useState<RepositoryContextError | null>(null);
  const data = loadedContext?.chatId === chatId ? loadedContext.data : null;
  const error = loadError?.chatId === chatId ? loadError.message : null;
  const loading = loadingChatId === chatId || (!data && !error);

  const load = useCallback(async () => {
    const requestId = ++requestSequence.current;
    const requestedChatId = chatId;
    setLoadingChatId(requestedChatId);
    setLoadError((current) => (current?.chatId === requestedChatId ? null : current));
    try {
      const response = await memoryApi.getRepositoryContext(requestedChatId);
      if (requestSequence.current !== requestId) return;
      setLoadedContext({ chatId: requestedChatId, data: response });
    } catch (loadError) {
      if (requestSequence.current !== requestId) return;
      setLoadError({
        chatId: requestedChatId,
        message: loadError instanceof Error ? loadError.message : t('repositoryContext.loadFailed'),
      });
    } finally {
      if (requestSequence.current === requestId) setLoadingChatId(null);
    }
  }, [chatId, t]);

  useEffect(() => {
    void load();
    return () => {
      requestSequence.current += 1;
    };
  }, [load]);

  useEffect(() => {
    if (previousStreaming.current && !isStreaming) void load();
    previousStreaming.current = isStreaming;
  }, [isStreaming, load]);

  const updateProjectContext = async (content: string) => {
    const projectId = data?.project.projectId;
    if (!projectId) return;
    await memoryApi.updateProjectContext(projectId, content);
    setLoadedContext((current) =>
      current?.chatId === chatId && current.data.project.projectId === projectId
        ? {
            ...current,
            data: {
              ...current.data,
              project: { ...current.data.project, content, exists: true },
            },
          }
        : current
    );
  };

  const hasProjectContext = Boolean(data?.project.content.trim());
  const hasInstructions = Boolean(data?.instructions.length);

  return (
    <div className="flex h-full min-h-0 flex-col bg-neutral-50/50 dark:bg-zinc-950">
      <header className="flex items-center gap-3 border-b border-neutral-200 bg-white px-4 py-3 dark:border-zinc-800 dark:bg-zinc-900">
        <div className="min-w-0 flex-1">
          <h2 className="text-sm font-semibold leading-none text-zinc-900 dark:text-zinc-100">
            {t('sidebar.loadedContext.label')}
          </h2>
          <p className="mt-1 truncate text-[11px] leading-none text-neutral-500 dark:text-zinc-400">
            {data?.project.projectName || t('repositoryContext.description')}
          </p>
        </div>
      </header>

      <div className="scrollbar-thin scrollbar-stable flex-1 space-y-4 overflow-y-auto overflow-x-hidden py-4 pl-4 pr-2 pointer-coarse:pr-4">
        {error && (
          <div className="border border-brutal-red/40 bg-red-50/70 p-3 text-xs text-brutal-red dark:bg-red-950/20">
            <p>{error}</p>
            <BrutalButton size="xs" className="mt-3" onClick={() => void load()} disabled={loading}>
              {t('common.retry')}
            </BrutalButton>
          </div>
        )}

        {loading && !data && (
          <div className="border border-neutral-200 bg-white p-3 text-xs text-neutral-500 animate-pulse dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400">
            {t('common.loading')}
          </div>
        )}

        {data && hasProjectContext && (
          <section className="space-y-2.5">
            <h3 className="flex items-center gap-2 py-0.5 text-xs font-semibold text-neutral-600 dark:text-zinc-300">
              {t('repositoryContext.projectContext')}
              <span className="ml-auto border border-neutral-200 bg-white px-1.5 py-0.5 font-mono text-[10.5px] tabular-nums text-neutral-500 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-400">
                1
              </span>
            </h3>
            <ContextFileCard
              name="context.md"
              content={data.project.content}
              sourceLabel={t('repositoryContext.projectMemory')}
              path={data.project.path}
              editable
              onSave={updateProjectContext}
            />
          </section>
        )}

        {data && hasInstructions && (
          <section className="space-y-2.5">
            <h3 className="flex items-center gap-2 py-0.5 text-xs font-semibold text-neutral-600 dark:text-zinc-300">
              {t('repositoryContext.repositoryInstructions')}
              <span className="ml-auto border border-neutral-200 bg-white px-1.5 py-0.5 font-mono text-[10.5px] tabular-nums text-neutral-500 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-400">
                {data.instructions.length}
              </span>
            </h3>
            {data.instructions.map((instruction: RepositoryInstruction) => (
              <ContextFileCard
                key={instruction.path}
                name={instruction.name}
                content={instruction.content}
                sourceLabel={t(`repositoryContext.sources.${instruction.source}`)}
                path={instruction.path}
              />
            ))}
          </section>
        )}

        {data && !hasProjectContext && !hasInstructions && (
          <div className="border border-dashed border-neutral-300 bg-white px-4 py-8 text-center text-xs text-neutral-500 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-400">
            {t('repositoryContext.empty')}
          </div>
        )}
      </div>
    </div>
  );
}
