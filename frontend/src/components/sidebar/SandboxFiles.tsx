import { useSidebarExpansion } from './SidebarExpansionContext';
import { FullscreenButton } from '../FullscreenButton';
import { isImeComposing } from '../../lib/ime';
import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
  copyHostFilePath,
  downloadFileFromUrl,
  getApiBase,
  getSandboxParams,
  getSandboxServeUrl,
  shownComputer,
} from '../../lib/api';
import { isWeb } from '../../lib/runtime';
import { fileContextExtras } from '../../lib/fileContextActions';
import { freshPointerPoint } from '../../lib/menuPlacement';
import { useI18n } from '../../i18n';
import { BrutalIconButton } from '../BrutalButton';
import { RefreshButton } from '../RefreshButton';
import { BrutalSegmentedTabs } from '../BrutalSegmentedTabs';
import { useChatStore } from '../../hooks/useChatStore';
import { ImageViewer } from '../ImageViewer';
import { FilePreview } from './FilePreview';
import { FileTreeContextMenu } from './FileTreeContextMenu';
import { requestComposerInsert, writeFileReference } from '../../lib/composerInsert';
import { isImageFile, isMarkdownFile, isCodeFile } from '../../lib/fileUtils';
import {
  FolderIcon,
  FolderOpenIcon,
  DocumentIcon,
  ChevronRightIcon,
  ChevronDownIcon,
  DocumentTextIcon,
  CodeBracketIcon,
  PhotoIcon,
  ArrowDownTrayIcon,
  ArrowUpTrayIcon,
  ArrowTopRightOnSquareIcon,
  CheckIcon,
  ClipboardDocumentIcon,
  XMarkIcon,
} from '@heroicons/react/24/outline';

interface FileItem {
  name: string;
  is_dir: boolean;
  size: number;
  mtime: number;
}

interface FileListResponse {
  path: string;
  items: FileItem[];
  error?: string;
}

interface SandboxFilesProps {
  onViewModeChange?: (isViewingFile: boolean) => void;
  externalFilePath?: string | null;
  externalLine?: number;
  externalFileName?: string | null;
  externalSnapshot?: string;
  externalVersion?: string;
  // Bumps on every external open request so re-selecting the same file (after
  // navigating back to the list) re-triggers the preview.
  externalFileNonce?: number | null;
  onMaximize?: (
    filePath: string,
    fileName: string,
    anchor?: DOMRect,
    options?: { snapshot?: string; version?: string }
  ) => void;
  /** Back was pressed on a file opened from outside, so the caller can return to where it came from. */
  onExternalFileClosed?: (path: string) => void;
}

const WORKSPACE_PATH = '/workspace';
const SHARED_PATH = '/shared';
const MOUNTS_PATH = '/mnt';
export const SANDBOX_FILES_SWITCH_DEBOUNCE_MS = 180;

const FILE_ROOTS = [
  { path: WORKSPACE_PATH, labelKey: 'sandbox.workspace' },
  { path: SHARED_PATH, labelKey: 'sandbox.shared' },
  { path: MOUNTS_PATH, labelKey: 'sandbox.mounts' },
] as const;

interface FileTreeNodeProps {
  path: string;
  name: string;
  isDir: boolean;
  depth: number;
  size: number;
  expandedDirs: Set<string>;
  dirContents: Map<string, FileItem[]>;
  loadingDirs: Set<string>;
  selectedFile: string | null;
  onToggleDir: (path: string) => void;
  onSelectFile: (path: string, name: string) => void;
  onContextMenu: (
    event: React.MouseEvent<HTMLButtonElement> | React.KeyboardEvent<HTMLButtonElement>,
    item: { path: string; name: string; isDir: boolean }
  ) => void;
  formatSize: (bytes: number) => string;
}

const FileTreeNode: React.FC<FileTreeNodeProps> = ({
  path,
  name,
  isDir,
  depth,
  size,
  expandedDirs,
  dirContents,
  loadingDirs,
  selectedFile,
  onToggleDir,
  onSelectFile,
  onContextMenu,
  formatSize,
}) => {
  const isExpanded = isDir && expandedDirs.has(path);
  const isLoading = isDir && loadingDirs.has(path);
  const isSelected = !isDir && selectedFile === path;
  const children = dirContents.get(path) || [];

  const getIcon = () => {
    const cls = 'w-3.5 h-3.5 shrink-0 stroke-[1.75]';
    if (isDir) {
      return isExpanded ? (
        <FolderOpenIcon className={`${cls} text-neutral-700 dark:text-zinc-300`} />
      ) : (
        <FolderIcon className={`${cls} text-neutral-600 dark:text-zinc-400`} />
      );
    }
    const activeTone = isSelected
      ? 'text-neutral-900 dark:text-zinc-100'
      : 'text-neutral-500 dark:text-zinc-400';
    if (isImageFile(name)) return <PhotoIcon className={`${cls} ${activeTone}`} />;
    if (isMarkdownFile(name) || name.endsWith('.txt') || name.endsWith('.log'))
      return <DocumentTextIcon className={`${cls} ${activeTone}`} />;
    if (isCodeFile(name)) return <CodeBracketIcon className={`${cls} ${activeTone}`} />;
    return (
      <DocumentIcon
        className={`${cls} ${isSelected ? 'text-neutral-900 dark:text-zinc-100' : 'text-neutral-400 dark:text-zinc-500'}`}
      />
    );
  };

  return (
    <div>
      <button
        onClick={() => (isDir ? onToggleDir(path) : onSelectFile(path, name))}
        onContextMenu={(event) => onContextMenu(event, { path, name, isDir })}
        draggable
        onDragStart={(event) => writeFileReference(event.dataTransfer, { path, name, isDir })}
        onKeyDown={(event) => {
          if (isImeComposing(event)) return;
          if (event.key === 'ContextMenu' || (event.shiftKey && event.key === 'F10')) {
            onContextMenu(event, { path, name, isDir });
          }
        }}
        title={path}
        className={`
                    w-full flex items-center gap-1.5 py-1 pr-2.5 text-left
                    font-sans text-xs transition-colors duration-75 focus:outline-hidden
                    ${
                      isSelected
                        ? 'bg-neutral-100 text-neutral-900 font-medium dark:bg-zinc-800 dark:text-white'
                        : 'text-neutral-700 hover:bg-neutral-100/80 hover:text-neutral-900 dark:text-zinc-300 dark:hover:bg-zinc-800/70 dark:hover:text-white'
                    }
                `}
        style={{ paddingLeft: `${depth * 12 + 8}px` }}
      >
        <span className="w-3 h-3 flex items-center justify-center shrink-0 text-neutral-400 dark:text-zinc-500">
          {isDir &&
            (isLoading ? (
              <span className="w-2.5 h-2.5 border border-current border-t-transparent rounded-full animate-spin block" />
            ) : isExpanded ? (
              <ChevronDownIcon className="w-2.5 h-2.5 stroke-2" />
            ) : (
              <ChevronRightIcon className="w-2.5 h-2.5 stroke-2" />
            ))}
        </span>

        {getIcon()}

        <span
          className={`flex-1 truncate ml-0.5 ${isDir ? 'font-medium text-neutral-900 dark:text-zinc-100' : ''}`}
        >
          {name}
          {isDir ? '/' : ''}
        </span>

        {!isDir && size > 0 && (
          <span className="font-mono text-[10px] text-neutral-400 dark:text-zinc-500 shrink-0 tabular-nums">
            {formatSize(size)}
          </span>
        )}
      </button>

      {isDir && isExpanded && (
        <div>
          {children.length === 0 && !isLoading ? (
            <div
              className="py-1 font-sans text-[11px] text-neutral-400 dark:text-zinc-500 italic"
              style={{ paddingLeft: `${(depth + 1) * 12 + 24}px` }}
            >
              empty
            </div>
          ) : (
            children.map((child, idx) => (
              <FileTreeNode
                key={idx}
                path={`${path}/${child.name}`}
                name={child.name}
                isDir={child.is_dir}
                depth={depth + 1}
                size={child.size}
                expandedDirs={expandedDirs}
                dirContents={dirContents}
                loadingDirs={loadingDirs}
                selectedFile={selectedFile}
                onToggleDir={onToggleDir}
                onSelectFile={onSelectFile}
                onContextMenu={onContextMenu}
                formatSize={formatSize}
              />
            ))
          )}
        </div>
      )}
    </div>
  );
};

export interface FilePreviewHeaderProps {
  filename: string;
  expanded?: boolean;
  copied?: boolean;
  canMaximize?: boolean;
  isSnapshot?: boolean;
  downloadUrl?: string | null;
  toolbarSlotRef?: React.Ref<HTMLDivElement>;
  onClose: () => void;
  onReveal: () => void;
  onCopyLocation: () => void;
  onDownload?: () => void;
  onMaximize?: React.MouseEventHandler<HTMLButtonElement>;
}

export const FilePreviewHeader: React.FC<FilePreviewHeaderProps> = ({
  filename,
  expanded = false,
  copied = false,
  canMaximize = false,
  isSnapshot = false,
  downloadUrl,
  toolbarSlotRef,
  onClose,
  onReveal,
  onCopyLocation,
  onDownload,
  onMaximize,
}) => {
  const { t } = useI18n();
  const iconButtonClass =
    'shrink-0 h-7! w-7! p-1! text-neutral-500 hover:text-neutral-900 dark:text-zinc-400 dark:hover:text-zinc-100';
  return (
    <div className="flex items-center gap-1 px-3 py-1.5 border-b border-neutral-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 shrink-0 sticky top-0 z-20">
      <div className="flex-1 min-w-0 pr-1 flex min-h-7 items-center gap-1.5">
        <span
          title={filename}
          className="font-medium text-xs truncate block font-mono text-neutral-900 dark:text-zinc-100"
        >
          {filename}
        </span>
      </div>
      <div ref={toolbarSlotRef} className="flex shrink-0 items-center gap-1 empty:hidden" />
      {downloadUrl && onDownload && (
        <BrutalIconButton
          type="button"
          onClick={onDownload}
          label={t(isSnapshot ? 'sentFile.downloadVersion' : 'sandbox.contextMenu.download')}
          className={iconButtonClass}
        >
          <ArrowDownTrayIcon className="h-4 w-4 stroke-[1.75]" />
        </BrutalIconButton>
      )}
      <BrutalIconButton
        type="button"
        onClick={onReveal}
        label={t(isSnapshot ? 'sentFile.revealCurrentFile' : 'sandbox.contextMenu.reveal')}
        className={iconButtonClass}
      >
        <FolderOpenIcon className="h-4 w-4 stroke-[1.75]" />
      </BrutalIconButton>
      <BrutalIconButton
        type="button"
        onClick={onCopyLocation}
        label={t(copied ? 'sandbox.locationCopied' : 'sandbox.copyLocation')}
        className={iconButtonClass}
      >
        {copied ? (
          <CheckIcon className="h-4 w-4 stroke-[1.75]" />
        ) : (
          <ClipboardDocumentIcon className="h-4 w-4 stroke-[1.75]" />
        )}
      </BrutalIconButton>
      {canMaximize && onMaximize && (
        <FullscreenButton expanded={expanded} onClick={onMaximize} className={iconButtonClass} />
      )}
      <BrutalIconButton
        type="button"
        onClick={onClose}
        label={t('sandbox.closePreview')}
        className={iconButtonClass}
      >
        <XMarkIcon className="h-4 w-4 stroke-[1.75]" />
      </BrutalIconButton>
    </div>
  );
};

export const SandboxFiles: React.FC<SandboxFilesProps> = ({
  onViewModeChange,
  externalFilePath,
  externalFileName,
  externalLine,
  externalSnapshot,
  externalVersion,
  externalFileNonce,
  onMaximize,
  onExternalFileClosed,
}) => {
  const sidebarExpansion = useSidebarExpansion();
  const { t } = useI18n();
  const { currentChatId, config } = useChatStore();

  const [activeRoot, setActiveRoot] = useState<string>(WORKSPACE_PATH);
  const [expandedDirs, setExpandedDirs] = useState<Set<string>>(new Set([WORKSPACE_PATH]));
  const [dirContents, setDirContents] = useState<Map<string, FileItem[]>>(new Map());
  const [loadingDirs, setLoadingDirs] = useState<Set<string>>(new Set());

  const [selectedFile, setSelectedFile] = useState<string | null>(null);
  const [previewToolbarSlot, setPreviewToolbarSlot] = useState<HTMLDivElement | null>(null);
  const [error, setError] = useState<string | null>(null);
  const uploadDirectoryRef = useRef(activeRoot);
  const [contextMenu, setContextMenu] = useState<{
    x: number;
    y: number;
    path: string;
    name: string;
    isDir: boolean;
  } | null>(null);

  const chatRequestGenerationRef = useRef(0);
  const activeFetchControllersRef = useRef<Set<AbortController>>(new Set());

  const abortActiveDirFetches = useCallback(() => {
    for (const controller of activeFetchControllersRef.current) {
      controller.abort();
    }
    activeFetchControllersRef.current.clear();
  }, []);

  const fetchDirContents = useCallback(
    async (path: string, expectedGeneration = chatRequestGenerationRef.current) => {
      if (!currentChatId) return;
      if (expectedGeneration !== chatRequestGenerationRef.current) return;

      const controller = new AbortController();
      activeFetchControllersRef.current.add(controller);

      setLoadingDirs((prev) => {
        const s = new Set(prev);
        s.add(path);
        return s;
      });
      try {
        const base = getApiBase();
        const volumesParam = JSON.stringify(config.sandbox_volumes || []);
        const res = await fetch(
          `${base}/sandbox/files?chat_id=${currentChatId}&path=${encodeURIComponent(path)}&volumes=${encodeURIComponent(volumesParam)}`,
          { signal: controller.signal }
        );
        if (!res.ok || controller.signal.aborted) return;
        if (expectedGeneration !== chatRequestGenerationRef.current) return;
        const data: FileListResponse = await res.json();
        if (controller.signal.aborted || expectedGeneration !== chatRequestGenerationRef.current) {
          return;
        }
        if (!data.error) {
          setDirContents((prev) => new Map(prev).set(path, data.items || []));
        }
      } catch {
        // silent - tree just won't expand (includes AbortError on chat switch)
      } finally {
        activeFetchControllersRef.current.delete(controller);
        if (expectedGeneration === chatRequestGenerationRef.current) {
          setLoadingDirs((prev) => {
            const s = new Set(prev);
            s.delete(path);
            return s;
          });
        }
      }
    },
    [currentChatId, config.sandbox_volumes]
  );

  useEffect(() => {
    const generation = ++chatRequestGenerationRef.current;
    abortActiveDirFetches();
    if (!currentChatId) return;

    setActiveRoot(WORKSPACE_PATH);
    setExpandedDirs(new Set([WORKSPACE_PATH]));
    setDirContents(new Map());
    setLoadingDirs(new Set());
    setSelectedFile(null);
    setError(null);
    setContextMenu(null);

    const timer = setTimeout(() => {
      if (chatRequestGenerationRef.current === generation) {
        void fetchDirContents(WORKSPACE_PATH, generation);
      }
    }, SANDBOX_FILES_SWITCH_DEBOUNCE_MS);

    return () => {
      clearTimeout(timer);
      chatRequestGenerationRef.current += 1;
      abortActiveDirFetches();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentChatId]);

  const handleRootChange = useCallback(
    (nextRoot: string) => {
      setActiveRoot(nextRoot);
      setExpandedDirs(new Set([nextRoot]));
      setDirContents(new Map());
      setSelectedFile(null);
      setError(null);
      setContextMenu(null);
      fetchDirContents(nextRoot);
      onViewModeChange?.(false);
    },
    [fetchDirContents, onViewModeChange]
  );

  const handleToggleDir = useCallback(
    (path: string) => {
      if (expandedDirs.has(path)) {
        setExpandedDirs((prev) => {
          const s = new Set(prev);
          s.delete(path);
          return s;
        });
      } else {
        setExpandedDirs((prev) => new Set(prev).add(path));
        if (!dirContents.has(path)) {
          fetchDirContents(path);
        }
      }
    },
    [expandedDirs, dirContents, fetchDirContents]
  );

  const handleRefresh = useCallback(() => {
    setDirContents(new Map());
    expandedDirs.forEach((dir) => fetchDirContents(dir));
  }, [expandedDirs, fetchDirContents]);

  // The external path while its preview is still the one shown; cleared once the user picks a file here.
  const externallyOpened = useRef<string | null>(null);
  const lastHandledExternalRef = useRef<{
    path: string | null | undefined;
    nonce: number | null | undefined;
  }>({ path: null, nonce: null });

  const openFilePreview = useCallback(
    (path: string, fromExternal = false) => {
      externallyOpened.current = fromExternal ? path : null;
      setSelectedFile(path);
      setError(null);
      onViewModeChange?.(!isImageFile(path));
    },
    [onViewModeChange]
  );

  const handleSelectFile = useCallback(
    (path: string) => {
      openFilePreview(path, false);
    },
    [openFilePreview]
  );

  const handleBack = () => {
    const opened = externallyOpened.current;
    externallyOpened.current = null;
    setSelectedFile(null);
    setError(null);
    onViewModeChange?.(false);
    if (opened) onExternalFileClosed?.(opened);
  };

  useEffect(() => {
    if (!externalFilePath || !externalFileName) {
      lastHandledExternalRef.current = { path: null, nonce: null };
      return;
    }
    if (
      lastHandledExternalRef.current.path === externalFilePath &&
      lastHandledExternalRef.current.nonce === externalFileNonce
    ) {
      return;
    }
    lastHandledExternalRef.current = { path: externalFilePath, nonce: externalFileNonce };
    openFilePreview(externalFilePath, true);
    // externalFileNonce is included so re-clicking the same file (which keeps
    // path/name identical) still re-opens it after a "back".
  }, [externalFilePath, externalFileName, externalFileNonce, openFilePreview]);

  /** Asks the backend to show a path in the system file manager; returns an error, if any. */
  const revealPath = useCallback(
    async (path: string): Promise<string | null> => {
      if (!currentChatId) return t('sandbox.contextMenu.revealFailed');
      if (shownComputer()) return t('account.revealElsewhere');
      try {
        const response = await fetch(`${getApiBase()}/system/open_explorer`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ path, chat_id: currentChatId }),
        });
        if (response.ok) return null;
        const data = await response.json().catch(() => null);
        return data?.error || t('sandbox.contextMenu.revealFailed');
      } catch {
        return t('sandbox.contextMenu.revealFailed');
      }
    },
    [currentChatId, t]
  );

  const openPathInExplorer = useCallback(
    async (path: string) => {
      const failure = await revealPath(path);
      if (failure) setError(failure);
    },
    [revealPath]
  );

  const [previewAction, setPreviewAction] = useState<{
    kind: 'copied' | 'failed';
    message?: string;
  } | null>(null);
  useEffect(() => {
    setPreviewAction(null);
  }, [selectedFile]);
  useEffect(() => {
    if (previewAction?.kind !== 'copied') return;
    const timer = window.setTimeout(() => setPreviewAction(null), 1500);
    return () => window.clearTimeout(timer);
  }, [previewAction]);

  const revealPreviewedFile = async (path: string): Promise<void> => {
    const failure = await revealPath(path);
    setPreviewAction(failure ? { kind: 'failed', message: failure } : null);
  };

  /** Copies where the file lives on this computer, not its path inside the workspace. */
  const copyFileLocation = async (path: string): Promise<void> => {
    const failed = { kind: 'failed' as const, message: t('sandbox.contextMenu.copyFailed') };
    try {
      await copyHostFilePath(path, currentChatId, config.sandbox_volumes);
      setPreviewAction({ kind: 'copied' });
    } catch {
      setPreviewAction(failed);
    }
  };

  const openRootInExplorer = () => openPathInExplorer(activeRoot);

  const handleTreeContextMenu = useCallback(
    (
      event: React.MouseEvent<HTMLButtonElement> | React.KeyboardEvent<HTMLButtonElement>,
      item: { path: string; name: string; isDir: boolean }
    ) => {
      event.preventDefault();
      event.stopPropagation();
      const rect = event.currentTarget.getBoundingClientRect();
      const point = 'clientX' in event ? freshPointerPoint(event) : null;
      setContextMenu({
        ...item,
        x: point?.x ?? rect.left + 16,
        y: point?.y ?? rect.bottom,
      });
    },
    []
  );

  const handleDeletePath = useCallback(
    async (path: string, name: string, isDir: boolean) => {
      if (!currentChatId) return;
      const message = t(
        isDir
          ? 'sandbox.contextMenu.deleteDirectoryConfirm'
          : 'sandbox.contextMenu.deleteFileConfirm',
        { name }
      );
      if (!window.confirm(message)) return;

      setError(null);
      try {
        const volumesParam = JSON.stringify(config.sandbox_volumes || []);
        const response = await fetch(
          `${getApiBase()}/sandbox/file?chat_id=${currentChatId}&path=${encodeURIComponent(path)}&volumes=${encodeURIComponent(volumesParam)}`,
          { method: 'DELETE' }
        );
        if (!response.ok) {
          const data = await response.json().catch(() => null);
          setError(data?.error || t('sandbox.contextMenu.deleteFailed'));
          return;
        }

        const parentPath = path.slice(0, path.lastIndexOf('/')) || activeRoot;
        setExpandedDirs((previous) => {
          const next = new Set(previous);
          for (const expandedPath of next) {
            if (expandedPath === path || expandedPath.startsWith(`${path}/`)) {
              next.delete(expandedPath);
            }
          }
          return next;
        });
        setDirContents((previous) => {
          const next = new Map(previous);
          for (const cachedPath of next.keys()) {
            if (cachedPath === path || cachedPath.startsWith(`${path}/`)) next.delete(cachedPath);
          }
          return next;
        });
        fetchDirContents(parentPath);
      } catch {
        setError(t('sandbox.contextMenu.deleteFailed'));
      }
    },
    [activeRoot, config.sandbox_volumes, currentChatId, fetchDirContents, t]
  );

  const openUpload = (directory: string) => {
    uploadDirectoryRef.current = directory;
    document.getElementById('sandbox-file-upload')?.click();
  };

  const handleUploadClick = () => openUpload(activeRoot);

  const handleFileChange = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const files = event.target.files;
    if (!files || files.length === 0 || !currentChatId) return;

    setError(null);
    try {
      for (let i = 0; i < files.length; i++) {
        const file = files[i];
        const cleanName = file.name.replace(/[^a-zA-Z0-9._-]/g, '_');
        const directory = uploadDirectoryRef.current.replace(/\/$/, '');
        const targetPath = `${directory}/${cleanName}`;
        const text = await file.text();
        const base = getApiBase();
        const volumesParam = JSON.stringify(config.sandbox_volumes || []);
        const res = await fetch(
          `${base}/sandbox/file?chat_id=${currentChatId}&volumes=${encodeURIComponent(volumesParam)}`,
          {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ path: targetPath, content: text }),
          }
        );
        if (!res.ok) {
          const data = await res.json();
          throw new Error(data.error || `Failed to upload ${file.name}`);
        }
      }
      fetchDirContents(uploadDirectoryRef.current);
      if (uploadDirectoryRef.current !== activeRoot) {
        setExpandedDirs((previous) => new Set(previous).add(uploadDirectoryRef.current));
      }
    } catch (err) {
      setError(String(err));
    } finally {
      event.target.value = '';
    }
  };

  const formatSize = (bytes: number) => {
    if (bytes === 0) return '0 B';
    const k = 1024;
    const sizes = ['B', 'KB', 'MB', 'GB', 'TB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i];
  };

  if (!currentChatId) {
    return (
      <div className="m-3 border border-neutral-200 bg-neutral-50 p-4 text-center font-sans text-xs font-medium text-neutral-500 dark:border-zinc-800 dark:bg-zinc-900/60 dark:text-zinc-400">
        {t('sandbox.selectChat')}
      </div>
    );
  }

  // File Content View
  if (selectedFile && !isImageFile(selectedFile)) {
    const filename = selectedFile.split('/').pop() || selectedFile;
    const isExternalSelected = externallyOpened.current === selectedFile;
    const activeSnapshot = isExternalSelected ? externalSnapshot : undefined;
    const activeVersion = isExternalSelected ? externalVersion : undefined;
    const previewDownloadUrl = getSandboxServeUrl(
      currentChatId,
      selectedFile,
      config.sandbox_volumes,
      {
        snapshot: activeSnapshot,
        version: activeVersion,
        download: true,
      }
    );

    return (
      <div className="flex flex-col h-full bg-white dark:bg-zinc-900">
        <FilePreviewHeader
          filename={filename}
          expanded={sidebarExpansion?.expanded}
          copied={previewAction?.kind === 'copied'}
          canMaximize={Boolean(onMaximize || sidebarExpansion)}
          isSnapshot={Boolean(activeSnapshot)}
          downloadUrl={previewDownloadUrl}
          toolbarSlotRef={setPreviewToolbarSlot}
          onClose={handleBack}
          onReveal={() => void revealPreviewedFile(selectedFile)}
          onCopyLocation={() => void copyFileLocation(selectedFile)}
          onDownload={() =>
            void downloadFileFromUrl(previewDownloadUrl, filename).catch(() =>
              setPreviewAction({ kind: 'failed', message: t('sentFile.downloadFailed') })
            )
          }
          onMaximize={(event) =>
            sidebarExpansion
              ? sidebarExpansion.toggle()
              : onMaximize?.(selectedFile, filename, event.currentTarget.getBoundingClientRect(), {
                  snapshot: activeSnapshot,
                  version: activeVersion,
                })
          }
        />

        {previewAction?.kind === 'failed' && (
          <p
            role="alert"
            className="shrink-0 border-b border-red-200 bg-red-50/80 px-3 py-1.5 font-sans text-xs text-red-700 dark:border-red-900/50 dark:bg-red-950/30 dark:text-red-300"
          >
            {previewAction.message}
          </p>
        )}
        <div className="min-h-0 flex-1 overflow-auto scrollbar-thin relative bg-white dark:bg-zinc-900">
          {error ? (
            <div
              role="alert"
              className="m-3 border border-red-200 bg-red-50 px-3 py-2.5 font-sans text-xs font-medium text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300"
            >
              {t('sandbox.errorPrefix')}
              {error}
            </div>
          ) : (
            <div className="h-full">
              <FilePreview
                key={
                  isExternalSelected
                    ? `${externalFileNonce ?? 0}:${activeSnapshot ?? activeVersion ?? ''}`
                    : selectedFile
                }
                line={isExternalSelected ? externalLine : undefined}
                filename={filename}
                chatId={currentChatId}
                path={selectedFile}
                toolbarSlot={previewToolbarSlot}
                snapshot={activeSnapshot}
                version={activeVersion}
              />
            </div>
          )}
        </div>
      </div>
    );
  }

  // Tree View
  const activeRootLabel =
    FILE_ROOTS.find((root) => root.path === activeRoot)?.labelKey ?? 'sandbox.workspace';
  const isMountsRoot = activeRoot === MOUNTS_PATH;
  const isRootLoading = loadingDirs.has(activeRoot);
  const totalItems = Array.from(dirContents.values()).reduce((acc, items) => acc + items.length, 0);

  const imageUrl = (path: string): string =>
    `${getApiBase()}/sandbox/serve?${getSandboxParams(currentChatId, path, config.sandbox_volumes)}`;
  const imageDirectory = selectedFile?.slice(0, selectedFile.lastIndexOf('/')) || activeRoot;
  const imagePaths = (dirContents.get(imageDirectory) || [])
    .filter((item) => !item.is_dir && isImageFile(item.name))
    .map((item) => `${imageDirectory}/${item.name}`);
  if (selectedFile && isImageFile(selectedFile) && !imagePaths.includes(selectedFile)) {
    imagePaths.push(selectedFile);
  }
  const imageUrls = imagePaths.map(imageUrl);

  return (
    <div className="flex flex-col h-full bg-white dark:bg-zinc-900">
      <ImageViewer
        src={selectedFile && isImageFile(selectedFile) ? imageUrl(selectedFile) : null}
        images={imageUrls}
        onNavigate={(src) => {
          const index = imageUrls.indexOf(src);
          if (index >= 0) setSelectedFile(imagePaths[index]);
        }}
        onClose={handleBack}
      />
      {/* Toolbar */}
      <div className="border-b border-neutral-200 bg-white px-2.5 py-2 shrink-0 dark:border-zinc-800 dark:bg-zinc-900">
        <div className="flex items-center gap-1">
          <RefreshButton
            onClick={handleRefresh}
            spinning={isRootLoading}
            className="h-7! w-7! p-1! text-neutral-500 hover:text-neutral-900 dark:text-zinc-400 dark:hover:text-zinc-100"
          />
          <BrutalIconButton
            onClick={openRootInExplorer}
            label={t('sandbox.openInExplorer')}
            disabled={isMountsRoot}
            className="h-7! w-7! p-1! text-neutral-500 hover:text-neutral-900 dark:text-zinc-400 dark:hover:text-zinc-100"
          >
            <ArrowTopRightOnSquareIcon className="w-4 h-4 stroke-[1.75]" />
          </BrutalIconButton>
          <BrutalIconButton
            onClick={handleUploadClick}
            label={t('sandbox.uploadFile')}
            disabled={isMountsRoot}
            className="h-7! w-7! p-1! text-neutral-500 hover:text-neutral-900 dark:text-zinc-400 dark:hover:text-zinc-100"
          >
            <ArrowUpTrayIcon className="w-4 h-4 stroke-[1.75]" />
          </BrutalIconButton>
          <input
            type="file"
            id="sandbox-file-upload"
            className="hidden"
            onChange={handleFileChange}
            multiple
          />
          <div className="min-w-0 flex-1 px-1.5 py-1 font-mono text-[11px] text-neutral-500 dark:text-zinc-400">
            <span className="block truncate">{activeRoot}</span>
          </div>
        </div>
        <BrutalSegmentedTabs
          className="mt-2"
          value={activeRoot}
          onChange={handleRootChange}
          tabClassName="flex-1 min-w-0 px-2 py-1 font-sans text-[11px] font-medium normal-case tracking-normal"
          tabs={FILE_ROOTS.map((root) => ({
            id: root.path,
            label: t(root.labelKey),
            title: root.path,
          }))}
        />
      </div>

      {/* Tree */}
      <div
        data-file-tree=""
        className="flex-1 overflow-y-auto bg-white dark:bg-zinc-900 py-1 scrollbar-thin"
      >
        {isRootLoading && !dirContents.has(activeRoot) ? (
          <div className="flex h-full flex-col items-center justify-center gap-2.5 text-neutral-400 dark:text-zinc-500">
            <div className="h-5 w-5 animate-spin rounded-full border-[1.5px] border-neutral-200 border-t-neutral-600 dark:border-zinc-700 dark:border-t-zinc-300" />
            <span className="font-sans text-xs font-medium">{t('sandbox.scanning')}</span>
          </div>
        ) : error ? (
          <div
            role="alert"
            className="m-2.5 border border-red-200 bg-red-50 px-3 py-2 font-sans text-xs font-medium text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300"
          >
            {error}
          </div>
        ) : (
          (dirContents.get(activeRoot) || []).map((item, idx) => (
            <FileTreeNode
              key={idx}
              path={`${activeRoot}/${item.name}`}
              name={item.name}
              isDir={item.is_dir}
              depth={0}
              size={item.size}
              expandedDirs={expandedDirs}
              dirContents={dirContents}
              loadingDirs={loadingDirs}
              selectedFile={selectedFile}
              onToggleDir={handleToggleDir}
              onSelectFile={handleSelectFile}
              onContextMenu={handleTreeContextMenu}
              formatSize={formatSize}
            />
          ))
        )}
      </div>

      {contextMenu && (
        <FileTreeContextMenu
          anchor={{ x: contextMenu.x, y: contextMenu.y }}
          isDir={contextMenu.isDir}
          canDelete={!isMountsRoot}
          onOpen={() =>
            contextMenu.isDir
              ? handleToggleDir(contextMenu.path)
              : handleSelectFile(contextMenu.path)
          }
          onReveal={() => openPathInExplorer(contextMenu.path)}
          onReference={() =>
            requestComposerInsert(
              {
                kind: 'file',
                path: contextMenu.path,
                name: contextMenu.name,
                isDir: contextMenu.isDir,
              },
              null
            )
          }
          onCopyPath={() => {
            copyHostFilePath(contextMenu.path, currentChatId, config.sandbox_volumes).catch(() => {
              setError(t('sandbox.contextMenu.copyFailed'));
            });
          }}
          onDownload={
            fileContextExtras({
              isDirectory: contextMenu.isDir,
              web: isWeb(),
              canMutate: !isMountsRoot,
            }).download
              ? () => {
                  try {
                    const filename = contextMenu.name || 'download';
                    const href = `${getApiBase()}/sandbox/serve?${getSandboxParams(currentChatId, contextMenu.path, config.sandbox_volumes)}`;
                    const anchor = document.createElement('a');
                    anchor.href = href;
                    anchor.download = filename;
                    anchor.rel = 'noopener';
                    document.body.appendChild(anchor);
                    anchor.click();
                    anchor.remove();
                  } catch {
                    setError(t('sandbox.contextMenu.downloadFailed'));
                  }
                }
              : undefined
          }
          onUpload={
            fileContextExtras({
              isDirectory: contextMenu.isDir,
              web: isWeb(),
              canMutate: !isMountsRoot,
            }).upload
              ? () => openUpload(contextMenu.path)
              : undefined
          }
          onDelete={() => handleDeletePath(contextMenu.path, contextMenu.name, contextMenu.isDir)}
          onClose={() => setContextMenu(null)}
        />
      )}

      {/* Status Footer */}
      <div className="flex select-none items-center justify-between border-t border-neutral-200 bg-white px-3 py-1.5 font-sans text-[11px] text-neutral-600 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400">
        <span className="font-medium tabular-nums">
          {t(activeRootLabel)}: {t('sandbox.itemsCount', { count: String(totalItems) })}
        </span>
        <div className="flex items-center gap-1.5">
          <div
            className={`h-1.5 w-1.5 rounded-full ${loadingDirs.size > 0 ? 'bg-neutral-400 animate-pulse' : 'bg-emerald-600/80 dark:bg-emerald-400/80'}`}
          />
          <span className="font-medium text-neutral-500 dark:text-zinc-400">
            {loadingDirs.size > 0 ? t('sandbox.status.syncing') : t('sandbox.status.ready')}
          </span>
        </div>
      </div>
    </div>
  );
};
