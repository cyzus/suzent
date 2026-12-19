import type { JSX } from 'react';
import { BrutalButton } from '../BrutalButton';
import { getMonacoThemeName, makeBeforeMount } from '../chat/editorTheme';
import { lazy, Suspense, useDeferredValue, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import './TextFileEditor.css';
import { create } from 'zustand';
import { downloadFileFromUrl, getApiBase } from '../../lib/api';
import { getLanguageForFile, isHtmlFile, isMarkdownFile, isMermaidFile } from '../../lib/fileUtils';
import { isImeComposing } from '../../lib/ime';
import { useI18n } from '../../i18n';
import { useTheme } from '../../hooks/useTheme';
import { MarkdownRenderer } from '../chat/MarkdownRenderer';
import { MermaidDiagram } from '../MermaidDiagram';

const beforeMount = makeBeforeMount();
const Editor = lazy(() => import('../chat/monacoEditors').then((m) => ({ default: m.Editor })));
const DiffEditor = lazy(() =>
  import('../chat/monacoEditors').then((m) => ({ default: m.DiffEditor }))
);

interface Snapshot {
  revision: string;
  content: string;
}

// Only unsaved buffers survive closing or moving a file between panels.
const useDrafts = create<Record<string, Snapshot>>(() => ({}));
function setDraft(key: string, draft?: Snapshot): void {
  useDrafts.setState((previous) => {
    const next = { ...previous };
    if (draft) next[key] = draft;
    else delete next[key];
    return next;
  }, true);
}

interface Props {
  filename: string;
  path: string;
  params: string;
  serveUrl: string;
  line?: number;
  toolbarSlot?: HTMLElement | null;
  snapshot?: string;
  downloadUrl?: string;
}

export function TextFileEditor({
  filename,
  path,
  params,
  serveUrl,
  line,
  toolbarSlot,
  snapshot,
  downloadUrl,
}: Props): JSX.Element {
  const { t } = useI18n();
  const { theme, scheme } = useTheme();
  const isSnapshot = Boolean(snapshot);
  const url =
    getApiBase() +
    '/sandbox/read_file?' +
    params +
    '&editor=1' +
    (snapshot ? '&snapshot=' + encodeURIComponent(snapshot) : '');
  const draft = useDrafts((state) => (isSnapshot ? undefined : state[url]));
  const [disk, setDisk] = useState<Snapshot | null>(null);
  const [unsupported, setUnsupported] = useState<'binary' | 'encoding' | null>(null);
  const binary = Boolean(unsupported);
  const [loadError, setLoadError] = useState(false);
  const [saveError, setSaveError] = useState(false);
  const [saving, setSaving] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const generation = useRef(0);
  const savingRef = useRef(false);
  const [wrap, setWrap] = useState(false);
  const rich = isMarkdownFile(filename) || isMermaidFile(filename) || isHtmlFile(filename);
  const [editing, setEditing] = useState(() => !isSnapshot && Boolean(draft));
  const [showPreview, setShowPreview] = useState(rich && !line);
  const [compare, setCompare] = useState(false);
  const source = draft?.content ?? disk?.content ?? '';
  const preview = useDeferredValue(source);
  // srcdoc otherwise resolves relative assets against the desktop app's own URL.
  const baseUrl = new URL(serveUrl || '.', document.baseURI).href
    .replaceAll('&', '&amp;')
    .replaceAll('"', '&quot;');
  const htmlDraft =
    isHtmlFile(filename) && draft
      ? preview.replace(
          /^(\s*<!doctype\s+html[^>]*>)?/i,
          (match) => match + '<base href="' + baseUrl + '">'
        )
      : undefined;
  const conflict = Boolean(!isSnapshot && draft && disk && draft.revision !== disk.revision);
  const language = getLanguageForFile(filename);

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let revision: string | undefined;
    const read = async (): Promise<void> => {
      const requestGeneration = generation.current;
      try {
        const response = await fetch(url, {
          signal: controller.signal,
          headers: revision ? { 'If-None-Match': '"' + revision + '"' } : {},
        });
        if (response.status !== 304 && !response.ok) throw new Error();
        const data = response.status === 304 ? null : await response.json();
        if (controller.signal.aborted || generation.current !== requestGeneration) return;
        if (data) {
          revision = data.revision;
          setUnsupported(data.is_binary ? 'binary' : data.unsupported_encoding ? 'encoding' : null);
          setDisk(data.is_binary || data.unsupported_encoding ? null : data);
        }
        setLoadError(false);
      } catch {
        if (!controller.signal.aborted) setLoadError(true);
      } finally {
        if (!controller.signal.aborted && !isSnapshot) timer = setTimeout(() => void read(), 5000);
      }
    };
    void read();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [url, refresh, isSnapshot]);

  async function save(): Promise<void> {
    if (!draft?.revision || !disk?.revision || conflict || binary || loadError || savingRef.current)
      return;
    savingRef.current = true;
    setSaving(true);
    setSaveError(false);
    try {
      const response = await fetch(getApiBase() + '/sandbox/file?' + params, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path, content: draft.content, expected_revision: draft.revision }),
      });
      if (!response.ok) throw new Error();
      const { revision } = await response.json();
      generation.current++;
      setDisk({ revision, content: draft.content });
      const current = useDrafts.getState()[url];
      if (current?.revision === draft.revision) {
        setDraft(url, current.content === draft.content ? undefined : { ...current, revision });
      }
    } catch {
      setSaveError(true);
    } finally {
      setRefresh((value) => value + 1);
      savingRef.current = false;
      setSaving(false);
    }
  }

  const loading = (
    <div className="p-3 font-sans text-xs text-neutral-500 dark:text-zinc-400">
      {t('common.loading')}
    </div>
  );
  if (!draft && !disk && !binary && !loadError) return loading;
  if (!draft && !disk && loadError)
    return (
      <p role="alert" className="p-3 font-sans text-xs text-red-700 dark:text-red-400">
        {t('fileViewer.fetchFailed')}
      </p>
    );
  if (!draft && binary && isHtmlFile(filename)) {
    return (
      <iframe
        title={filename}
        sandbox="allow-scripts allow-same-origin"
        src={serveUrl}
        className="h-full w-full bg-white"
      />
    );
  }
  if (!draft && unsupported === 'encoding')
    return (
      <div className="flex flex-col items-start gap-2.5 p-4 font-sans text-xs text-neutral-600 dark:text-zinc-400">
        <p>{t('fileViewer.encoding')}</p>
        {downloadUrl && (
          <BrutalButton
            surface="flat"
            size="xs"
            onClick={() => void downloadFileFromUrl(downloadUrl, filename).catch(() => undefined)}
          >
            {t(isSnapshot ? 'sentFile.downloadVersion' : 'sandbox.contextMenu.download')}
          </BrutalButton>
        )}
      </div>
    );
  if (!draft && binary)
    return (
      <div className="flex flex-col items-start gap-2.5 p-4 font-sans text-xs text-neutral-600 dark:text-zinc-400">
        <p>{t('fileViewer.binary')}</p>
        {downloadUrl && (
          <BrutalButton
            surface="flat"
            size="xs"
            onClick={() => void downloadFileFromUrl(downloadUrl, filename).catch(() => undefined)}
          >
            {t(isSnapshot ? 'sentFile.downloadVersion' : 'sandbox.contextMenu.download')}
          </BrutalButton>
        )}
      </div>
    );

  const showSource = !showPreview || editing;
  const options = {
    automaticLayout: true,
    minimap: { enabled: false },
    scrollBeyondLastLine: false,
    readOnly: isSnapshot || !editing || !disk?.revision || saving,
    wordWrap: wrap ? ('on' as const) : ('off' as const),
    fontSize: 13,
    lineHeight: 21,
    padding: { top: 12, bottom: 16 },
    lineNumbersMinChars: 3,
    renderLineHighlight: !isSnapshot && editing ? ('line' as const) : ('none' as const),
    bracketPairColorization: { enabled: false },
    scrollbar: { verticalScrollbarSize: 8, horizontalScrollbarSize: 8 },
  };
  const toggleClass = 'px-2! py-0.5! text-[11px]! font-medium! whitespace-nowrap focus:outline-hidden';
  const conflictActionClass =
    'border border-neutral-300 bg-white px-2 py-0.5 font-sans text-[11px] font-medium text-neutral-800 transition-colors cursor-pointer hover:border-neutral-400 hover:bg-neutral-50 focus:border-neutral-500 focus:outline-hidden disabled:opacity-40 aria-pressed:border-zinc-900 aria-pressed:bg-zinc-900 aria-pressed:text-white dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-100 dark:hover:border-zinc-500 dark:hover:bg-zinc-700 dark:focus:border-zinc-400 dark:aria-pressed:border-zinc-100 dark:aria-pressed:bg-zinc-100 dark:aria-pressed:text-zinc-900';
  const toolbarControls = (
    <>
      {isSnapshot ? (
        <span className="border border-neutral-200 bg-neutral-100 px-1.5 py-0.5 font-sans text-[11px] font-medium text-neutral-600 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-300">
          {t('sentFile.snapshotBadge')}
        </span>
      ) : (
        <BrutalButton
          surface="flat"
          size="xs"
          className={toggleClass}
          isActive={editing}
          aria-pressed={editing}
          disabled={!disk?.revision || binary}
          onClick={() => setEditing(!editing)}
        >
          {t('fileViewer.edit')}
        </BrutalButton>
      )}
      {rich && (
        <BrutalButton
          surface="flat"
          size="xs"
          className={toggleClass}
          isActive={showPreview}
          aria-pressed={showPreview}
          onClick={() => setShowPreview(!showPreview)}
        >
          {t('fileViewer.preview')}
        </BrutalButton>
      )}
      {showSource && (
        <BrutalButton
          surface="flat"
          size="xs"
          className={toggleClass}
          isActive={wrap}
          aria-pressed={wrap}
          onClick={() => setWrap(!wrap)}
        >
          {t('fileViewer.wrap')}
        </BrutalButton>
      )}
      {toolbarSlot ? (
        (draft || saving) && (
          <span
            className={`px-0.5 font-sans text-[11px] font-medium ${
              saving
                ? 'text-neutral-500 dark:text-zinc-400'
                : 'text-neutral-900 dark:text-zinc-100'
            }`}
            role="status"
            aria-label={t(saving ? 'fileViewer.saving' : 'fileViewer.unsaved')}
            title={t(saving ? 'fileViewer.saving' : 'fileViewer.unsaved')}
          >
            {saving ? t('fileViewer.saving') : '●'}
          </span>
        )
      ) : (
        <span
          className="ml-auto font-sans text-[11px] font-medium text-neutral-500 dark:text-zinc-400"
          role="status"
        >
          {saving
            ? t('fileViewer.saving')
            : draft
              ? t('fileViewer.unsaved')
              : disk
                ? t('fileViewer.saved')
                : ''}
        </span>
      )}
      {draft && (
        <BrutalButton
          surface="flat"
          size="xs"
          variant="dark"
          className="px-2.5! py-0.5! text-[11px]! whitespace-nowrap focus:outline-hidden"
          disabled={!draft || saving || conflict || loadError || binary}
          onClick={() => void save()}
        >
          {t('common.save')}
        </BrutalButton>
      )}
      {toolbarSlot && (
        <span aria-hidden="true" className="mx-0.5 h-4 w-px bg-neutral-200 dark:bg-zinc-800" />
      )}
    </>
  );
  return (
    <section
      className="flex h-full min-h-0 flex-col"
      onKeyDownCapture={(event) => {
        if (isImeComposing(event) || isSnapshot) return;
        if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') {
          event.preventDefault();
          event.stopPropagation();
          void save();
        }
      }}
    >
      {toolbarSlot ? (
        createPortal(toolbarControls, toolbarSlot)
      ) : (
        <div className="flex shrink-0 flex-wrap items-center gap-1.5 border-b border-neutral-200 bg-white px-3 py-1.5 font-sans text-xs dark:border-zinc-800 dark:bg-zinc-900">
          {toolbarControls}
        </div>
      )}
      {(loadError || saveError || conflict || (draft && binary)) && (
        <div
          role="alert"
          className="flex flex-wrap items-center gap-2 border-b border-amber-300/80 bg-amber-50/80 px-3 py-1.5 font-sans text-xs text-neutral-900 dark:border-amber-700/50 dark:bg-amber-950/35 dark:text-amber-100"
        >
          <span>
            {t(
              conflict
                ? 'fileViewer.conflict'
                : binary
                  ? 'fileViewer.binary'
                  : loadError
                    ? 'fileViewer.fetchFailed'
                    : 'fileViewer.saveFailed'
            )}
          </span>
          {conflict && (
            <button
              type="button"
              aria-pressed={compare}
              className={conflictActionClass}
              onClick={() => setCompare(!compare)}
            >
              {t('fileViewer.compare')}
            </button>
          )}
          {conflict && compare && disk && draft && (
            <>
              <button
                type="button"
                className={conflictActionClass}
                onClick={() => {
                  setDraft(url, { ...draft, revision: disk.revision });
                  setCompare(false);
                  setSaveError(false);
                }}
              >
                {t('fileViewer.keepDraft')}
              </button>
              <button
                type="button"
                className={conflictActionClass}
                onClick={() => {
                  setDraft(url);
                  setCompare(false);
                  setSaveError(false);
                }}
              >
                {t('fileViewer.useDisk')}
              </button>
            </>
          )}
        </div>
      )}
      <div className="min-h-0 flex-1" style={{ containerType: 'inline-size' }}>
        <div className="file-editor-panes h-full">
          <Suspense fallback={loading}>
            {conflict && compare && disk ? (
              <DiffEditor
                keepCurrentOriginalModel
                keepCurrentModifiedModel
                onMount={(instance) => {
                  // The wrapper otherwise disposes these models while the diff still observes them.
                  const model = instance.getModel();
                  instance.onDidDispose(() =>
                    queueMicrotask(() => {
                      model?.original.dispose();
                      model?.modified.dispose();
                    })
                  );
                }}
                original={disk.content}
                modified={source}
                language={language}
                beforeMount={beforeMount}
                theme={getMonacoThemeName(theme, scheme)}
                options={{
                  ...options,
                  readOnly: true,
                  renderSideBySide: true,
                  renderSideBySideInlineBreakpoint: 640,
                }}
              />
            ) : (
              <>
                {showSource && (
                  <div className="min-h-0 min-w-0">
                    <Editor
                      value={source}
                      language={language}
                      options={options}
                      beforeMount={beforeMount}
                      theme={getMonacoThemeName(theme, scheme)}
                      loading={loading}
                      onMount={(instance) => {
                        if (line) {
                          instance.setPosition({ lineNumber: line, column: 1 });
                          instance.revealLineInCenter(line);
                        }
                      }}
                      onChange={(value) => {
                        if (!disk || !editing || value === undefined) return;
                        setDraft(
                          url,
                          value === disk.content
                            ? undefined
                            : { revision: draft?.revision ?? disk.revision, content: value }
                        );
                      }}
                    />
                  </div>
                )}
                {showPreview && (
                  <div className="min-h-0 min-w-0 overflow-auto">
                    {isHtmlFile(filename) ? (
                      draft ? (
                        <iframe
                          title={filename}
                          sandbox=""
                          srcDoc={htmlDraft}
                          className="h-full w-full bg-white"
                        />
                      ) : (
                        <iframe
                          key={disk?.revision}
                          title={filename}
                          sandbox="allow-scripts allow-same-origin"
                          src={serveUrl}
                          className="h-full w-full bg-white"
                        />
                      )
                    ) : isMermaidFile(filename) ? (
                      <div className="p-4">
                        <MermaidDiagram code={preview} />
                      </div>
                    ) : (
                      <div className="file-document mx-auto max-w-[88ch] px-4 py-3">
                        <MarkdownRenderer content={preview} />
                      </div>
                    )}
                  </div>
                )}
              </>
            )}
          </Suspense>
        </div>
      </div>
    </section>
  );
}
