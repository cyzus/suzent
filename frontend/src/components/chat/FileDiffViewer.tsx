import { getMonacoThemeName, makeBeforeMount } from './editorTheme';
import { getLanguageForFile } from '../../lib/fileUtils';
import React, { Suspense, lazy, useCallback, useEffect, useMemo, useState } from 'react';
import type { DiffOnMount } from '@monaco-editor/react';
import { useOpenFile } from './openFileContext';
import { useToolMetadataLoader } from './toolDetailContext';
import { PlainFileView } from './PlainFileView';
import { useI18n } from '../../i18n';
import { countChangedLines, fileToolPath, metadataLineCounts } from '../../lib/fileToolPreview';
import { useTheme } from '../../hooks/useTheme';

// Monaco is bundled, not fetched from a CDN — see ./monacoEditors. Loading it
// lazily keeps it out of the initial bundle: the chunk is pulled the first time
// a file preview renders.
const Editor = lazy(() => import('./monacoEditors').then((m) => ({ default: m.Editor })));
const DiffEditor = lazy(() => import('./monacoEditors').then((m) => ({ default: m.DiffEditor })));

const EDITOR_OPTIONS = {
  readOnly: true,
  minimap: { enabled: false },
  scrollBeyondLastLine: false,
  fontSize: 12,
  fontFamily:
    "Consolas, 'JetBrains Mono', 'Fira Code', 'SFMono-Regular', Menlo, Monaco, 'Liberation Mono', 'Ubuntu Mono', 'DejaVu Sans Mono', 'Segoe UI Symbol', 'Courier New', monospace",
  wordWrap: 'on' as const,
  renderSideBySide: false, // Unified diff is better for inline chat context
  automaticLayout: true,
  padding: { top: 8, bottom: 8 },
  // Disable features that touch the model asynchronously after layout/mouse
  // events. In this chat context editors mount/unmount rapidly, and these
  // features (sticky scroll, hover, code lens, overview ruler) race the model
  // teardown and throw uncaught errors like "Cannot read properties of
  // undefined (reading 'isVisible')", which abort the surrounding React render
  // and leave tool UI (e.g. an approval prompt) stuck.
  stickyScroll: { enabled: false },
  hover: { enabled: 'off' },
  codeLens: false,
  occurrencesHighlight: 'off' as const,
  selectionHighlight: false,
  overviewRulerLanes: 0,
  unicodeHighlight: {
    ambiguousCharacters: false,
    invisibleCharacters: false,
    nonBasicASCII: false,
  },
} as const;

// Only the changed lines and a little context: a one-line edit to a long file
// used to fill the whole box with unchanged code around it.
const DIFF_EDITOR_OPTIONS = {
  ...EDITOR_OPTIONS,
  renderSideBySide: true,
  renderSideBySideInlineBreakpoint: 640,
  renderOverviewRuler: false,
  hideUnchangedRegions: {
    enabled: true,
    contextLineCount: 3,
    minimumLineCount: 3,
    revealLineCount: 20,
  },
} as const;

const LOADING_FALLBACK = <div className="p-4 text-xs text-neutral-500">Loading viewer...</div>;

import type { ToolRendererProps } from './ToolCallBlock';
export type FileDiffViewerProps = ToolRendererProps;

type FileToolPreviewConfig = {
  modifiedArg: string;
  originalArg?: string;
  requireOriginalArg?: boolean;
  alwaysDiff?: boolean;
};

const FILE_TOOL_PREVIEW_CONFIG: Record<string, FileToolPreviewConfig | undefined> = {
  edit_file: {
    originalArg: 'old_string',
    modifiedArg: 'new_string',
    requireOriginalArg: true,
    alwaysDiff: true,
  },
  write_file: {
    modifiedArg: 'content',
  },
};

const getStringProp = (
  source: Record<string, unknown> | null | undefined,
  key: string | undefined
): string | undefined => {
  if (!source || !key) return undefined;
  const value = source[key];
  return typeof value === 'string' ? value : undefined;
};

const hasProp = (
  source: Record<string, unknown> | null | undefined,
  key: string | undefined
): boolean => {
  return Boolean(source && key && Object.prototype.hasOwnProperty.call(source, key));
};

export interface FileContentDiffViewerProps {
  filePath: string;
  original: string;
  modified: string;
  isDiff?: boolean;
  addedLines?: number;
  removedLines?: number;
  embedded?: boolean;
  showFullPath?: boolean;
  /** Makes the file name a link to the file preview. */
  onOpenFile?: (shiftKey: boolean) => void;
}

const DIFF_MAX_HEIGHT = 500;

export const FileContentDiffViewer: React.FC<FileContentDiffViewerProps> = ({
  filePath,
  original,
  modified,
  isDiff = true,
  addedLines,
  removedLines,
  embedded = false,
  showFullPath = false,
  onOpenFile,
}) => {
  const { theme, scheme } = useTheme();
  const editorTheme = getMonacoThemeName(theme, scheme);
  const beforeMount = useMemo(() => makeBeforeMount(), []);
  const language = getLanguageForFile(filePath);
  const lineCount = Math.max(original.split('\n').length, modified.split('\n').length);
  const maxHeight = embedded ? 360 : DIFF_MAX_HEIGHT;
  const estimatedHeight = Math.min(Math.max(lineCount * 19 + 16, 110), maxHeight);
  // With unchanged regions folded the diff is usually far shorter than the
  // file, so size the box to what the editor actually lays out.
  const [contentHeight, setContentHeight] = useState<number | null>(null);
  const height =
    isDiff && contentHeight !== null
      ? Math.min(Math.max(contentHeight, 60), maxHeight)
      : estimatedHeight;
  const handleDiffMount = useCallback<DiffOnMount>((editor) => {
    const modifiedEditor = editor.getModifiedEditor();
    const update = (): void => setContentHeight(modifiedEditor.getContentHeight());
    modifiedEditor.onDidContentSizeChange(update);
    update();
  }, []);
  const segments = filePath.split(/[/\\]/).filter(Boolean);
  const namePart = segments.pop() || filePath;
  const counts = useMemo(
    () =>
      addedLines === undefined || removedLines === undefined
        ? (countChangedLines(original, modified) ?? { addedLines: 0, removedLines: 0 })
        : { addedLines, removedLines },
    [addedLines, modified, original, removedLines]
  );
  const nameLabel = showFullPath ? filePath : namePart;
  const nameClassName = `${showFullPath || embedded ? '' : 'uppercase'} truncate`;

  return (
    <div
      className={[
        'flex w-full flex-col overflow-hidden bg-white transition-all dark:bg-[#1e1e1e]',
        embedded
          ? 'border-0 shadow-none'
          : 'mt-2 border-2 border-brutal-black dark:border-zinc-600',
      ].join(' ')}
    >
      <div
        className={[
          'flex min-w-0 items-center justify-between gap-3 px-3 py-1.5 font-mono text-xs text-brutal-black dark:text-neutral-300',
          embedded
            ? 'border-b border-neutral-200 bg-neutral-50 text-[11px] text-neutral-500 dark:border-zinc-700 dark:bg-zinc-900 dark:text-neutral-400'
            : 'border-b-2 border-brutal-black bg-neutral-100 font-bold tracking-wider dark:border-zinc-600 dark:bg-zinc-800',
        ].join(' ')}
      >
        <span className="flex min-w-0 items-center gap-3">
          {onOpenFile ? (
            <button
              type="button"
              onClick={(event) => onOpenFile(event.shiftKey)}
              className={`${nameClassName} min-w-0 cursor-pointer text-left decoration-1 underline-offset-2 hover:underline`}
              title={filePath}
            >
              {nameLabel}
            </button>
          ) : (
            <span className={nameClassName} title={filePath}>
              {nameLabel}
            </span>
          )}
          {!embedded && isDiff && (counts.addedLines > 0 || counts.removedLines > 0) && (
            <span className="flex items-center gap-1.5 opacity-90 text-[11px] shrink-0 font-bold">
              {counts.addedLines > 0 && (
                <span className="text-green-600 dark:text-green-400">+{counts.addedLines}</span>
              )}
              {counts.removedLines > 0 && (
                <span className="text-red-600 dark:text-red-400">-{counts.removedLines}</span>
              )}
            </span>
          )}
        </span>
        <span className="opacity-60 uppercase shrink-0">{language}</span>
      </div>
      <div style={{ height: `${height}px` }} className="w-full">
        <Suspense fallback={LOADING_FALLBACK}>
          {isDiff ? (
            <DiffEditor
              original={original}
              modified={modified}
              language={language}
              theme={editorTheme}
              options={DIFF_EDITOR_OPTIONS}
              beforeMount={beforeMount}
              onMount={handleDiffMount}
              loading={LOADING_FALLBACK}
              // Chat blocks mount and unmount quickly. Keeping models alive avoids
              // a Monaco teardown race that can abort the surrounding React render.
              keepCurrentOriginalModel
              keepCurrentModifiedModel
            />
          ) : (
            <Editor
              value={modified}
              language={language}
              theme={editorTheme}
              options={EDITOR_OPTIONS}
              beforeMount={beforeMount}
              loading={LOADING_FALLBACK}
            />
          )}
        </Suspense>
      </div>
    </div>
  );
};

/**
 * A loaded conversation leaves out the whole-file snapshots (contents_omitted);
 * fetch the call's full metadata once its diff is shown. Resolves to the
 * metadata as given when there is nothing to fetch or the fetch fails.
 */
function useFullFileMetadata(
  metadata: Record<string, unknown> | null | undefined,
  toolCallId: string | undefined
): { metadata: Record<string, unknown> | null | undefined; loading: boolean } {
  const loadMetadata = useToolMetadataLoader();
  const needsFetch = Boolean(metadata?.contents_omitted && toolCallId && loadMetadata);
  const [fetched, setFetched] = useState<{
    toolCallId: string;
    metadata: Record<string, unknown> | null;
  } | null>(null);

  useEffect(() => {
    if (!needsFetch || !toolCallId || !loadMetadata) return;
    let cancelled = false;
    void loadMetadata(toolCallId).then((full) => {
      if (!cancelled) setFetched({ toolCallId, metadata: full });
    });
    return () => {
      cancelled = true;
    };
  }, [needsFetch, toolCallId, loadMetadata]);

  if (!needsFetch) return { metadata, loading: false };
  if (!fetched || fetched.toolCallId !== toolCallId) return { metadata, loading: true };
  return { metadata: fetched.metadata ?? metadata, loading: false };
}

export const FileDiffViewer: React.FC<FileDiffViewerProps> = ({
  toolName,
  parsedArgs,
  metadata: givenMetadata,
  output,
  toolCallId,
}) => {
  const { t } = useI18n();
  const openFile = useOpenFile();
  const { metadata, loading } = useFullFileMetadata(givenMetadata, toolCallId);
  const { filePath, isDiff, original, modified, canPreview, addedLines, removedLines } =
    useMemo(() => {
      const config = FILE_TOOL_PREVIEW_CONFIG[toolName];
      const filePath = fileToolPath(parsedArgs, metadata);

      let isDiff = false;
      let original = '';
      let modified = '';
      let canPreview = false;
      let counts = metadataLineCounts(metadata);

      if (config) {
        const metadataOriginal = getStringProp(metadata, 'old_content');
        const metadataModified = getStringProp(metadata, 'new_content');
        const hasArgModified = hasProp(parsedArgs, config.modifiedArg);
        const hasArgOriginal = hasProp(parsedArgs, config.originalArg);

        original = metadataOriginal ?? getStringProp(parsedArgs, config.originalArg) ?? '';
        modified = metadataModified ?? getStringProp(parsedArgs, config.modifiedArg) ?? '';
        canPreview =
          metadataModified !== undefined ||
          (hasArgModified && (!config.requireOriginalArg || hasArgOriginal));
        isDiff = Boolean(config.alwaysDiff || metadataOriginal !== undefined);

        if (isDiff && !counts) counts = countChangedLines(original, modified);
      }

      return {
        filePath,
        isDiff,
        original,
        modified,
        canPreview,
        addedLines: counts?.addedLines ?? 0,
        removedLines: counts?.removedLines ?? 0,
      };
    }, [toolName, parsedArgs, metadata]);

  if (loading) return LOADING_FALLBACK;

  if (!canPreview) {
    return (
      <div
        className="max-h-[320px] overflow-y-auto scrollbar-thin w-full rounded-xs bg-neutral-50/70 dark:bg-zinc-800/40 px-2.5 py-2"
        style={{ overflowX: 'hidden' }}
      >
        <pre className="tool-call-pre font-mono text-[12px] leading-5 text-neutral-600 dark:text-neutral-300 w-full m-0">
          {output || '(no preview available)'}
        </pre>
      </div>
    );
  }

  // Without an original to diff against, show the content like a read.
  if (!isDiff) {
    const lineCount = modified.replace(/\n$/, '').split('\n').length;
    return (
      <PlainFileView
        filePath={filePath}
        // Only a result that says it created the file gets "new file": an
        // overwrite of a file too large to snapshot also arrives without
        // old_content, as do pending calls and no-op writes.
        label={t(
          metadata?.action === 'create' ? 'toolCallBlock.newFileLines' : 'toolCallBlock.fileLines',
          { total: lineCount }
        )}
        gutter={Array.from({ length: lineCount }, (_, i) => i + 1).join('\n')}
        text={modified.replace(/\n$/, '')}
      />
    );
  }

  const fileName = filePath.split(/[/\\]/).filter(Boolean).pop() || filePath;
  return (
    <FileContentDiffViewer
      filePath={filePath}
      original={original}
      modified={modified}
      isDiff={isDiff}
      addedLines={addedLines}
      removedLines={removedLines}
      onOpenFile={
        openFile && filePath
          ? (shiftKey) => {
              let line: number | undefined;
              if (typeof metadata?.old_content === 'string' && original !== modified) {
                const before = original.split(/\r?\n/);
                const after = modified.split(/\r?\n/);
                const index = after.findIndex((value, i) => value !== before[i]);
                line = index < 0 ? after.length : index + 1;
              }
              openFile(filePath, fileName, shiftKey, line);
            }
          : undefined
      }
    />
  );
};
