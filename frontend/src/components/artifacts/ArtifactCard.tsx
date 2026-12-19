import { showImageMenu } from '../ImageContextMenu';
import React, { useEffect, useRef, useState } from 'react';
import {
  ArrowDownTrayIcon,
  CheckIcon,
  ClipboardDocumentIcon,
  FolderOpenIcon,
  MusicalNoteIcon,
  PlayIcon,
} from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { copyHostFilePath, downloadFileFromUrl, getApiBase, shownComputer } from '../../lib/api';
import type { ChatArtifactKind } from '../../lib/chatArtifacts';
import { BrutalIconButton } from '../BrutalButton';
import presentation from '../../../../packages/presentation/tokens.json';

function extension(name: string): string {
  const dot = name.lastIndexOf('.');
  return dot > 0 ? name.slice(dot + 1).toLowerCase() : '';
}

/** Shared with the phone apps: packages/presentation/tokens.json `fileCovers`. */
function fileCover(ext: string): string {
  return `var(--file-cover-${ext in presentation.fileCovers ? ext : 'default'})`;
}

const AUDIO_BARS = [40, 75, 55, 95, 65, 30, 80, 50, 70, 35, 60, 45];
const TEXT_LINES = [100, 85, 92, 60, 78];

interface CoverProps {
  kind: ChatArtifactKind;
  name: string;
  /** Where to load the picture from; null when the file can't be served. */
  src: string | null;
}

export const ArtifactCover: React.FC<CoverProps> = ({ kind, name, src }) => {
  const [failed, setFailed] = useState(!src);
  const [inView, setInView] = useState(
    () => kind !== 'video' || typeof IntersectionObserver === 'undefined'
  );
  const videoContainerRef = useRef<HTMLDivElement | null>(null);
  const ext = extension(name);

  useEffect(() => {
    setFailed(!src);
  }, [src]);

  useEffect(() => {
    if (kind !== 'video' || inView) return;
    const node = videoContainerRef.current;
    if (!node || typeof IntersectionObserver === 'undefined') {
      setInView(true);
      return;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setInView(true);
          observer.disconnect();
        }
      },
      { rootMargin: '200px' }
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [kind, inView]);

  if (kind === 'image' && !failed && src) {
    return (
      <img
        src={src}
        alt={name}
        loading="lazy"
        decoding="async"
        onError={() => setFailed(true)}
        className="h-full w-full object-cover transition-transform duration-300 group-hover:scale-[1.04]"
      />
    );
  }
  if (kind === 'video' && !failed && src) {
    return (
      <div ref={videoContainerRef} className="relative h-full w-full bg-black">
        {inView && (
          <video
            src={`${src}#t=0.1`}
            muted
            playsInline
            preload="metadata"
            onError={() => setFailed(true)}
            className="h-full w-full bg-black object-cover"
          />
        )}
        <span className="absolute inset-0 m-auto flex h-10 w-10 items-center justify-center border border-zinc-700/80 bg-zinc-900/85 text-white shadow-sm backdrop-blur-md transition-colors group-hover:border-zinc-500 group-hover:bg-zinc-800">
          <PlayIcon className="ml-0.5 h-4 w-4 stroke-2" />
        </span>
      </div>
    );
  }
  if (kind === 'audio') {
    return (
      <div className="flex h-full w-full flex-col items-center justify-center gap-3 bg-neutral-100 dark:bg-zinc-800/80">
        <MusicalNoteIcon className="h-7 w-7 text-neutral-600 dark:text-zinc-300" />
        <div className="flex h-6 items-end gap-[3px]" aria-hidden="true">
          {AUDIO_BARS.map((height, index) => (
            <span
              key={index}
              style={{ height: `${height}%` }}
              className="w-1 bg-neutral-400 dark:bg-zinc-500"
            />
          ))}
        </div>
      </div>
    );
  }
  return (
    <div
      className="relative flex h-full w-full items-center justify-center"
      style={{ backgroundColor: fileCover(ext) }}
    >
      <div className="absolute inset-x-6 top-5 space-y-2 opacity-30" aria-hidden="true">
        {TEXT_LINES.map((width, index) => (
          <div
            key={index}
            style={{ width: `${width}%` }}
            className="h-1 bg-neutral-400 dark:bg-zinc-500"
          />
        ))}
      </div>
      <span className="relative border border-neutral-200 bg-white/95 px-2.5 py-1 font-mono text-xs font-medium uppercase tracking-wider text-neutral-700 shadow-xs dark:border-zinc-700 dark:bg-zinc-900/95 dark:text-zinc-200">
        {ext ? `.${ext}` : 'FILE'}
      </span>
    </div>
  );
};

export function revealArtifact(path: string, chatId?: string | null): void {
  if (shownComputer()) return;
  void fetch(`${getApiBase()}/system/open_explorer`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(chatId ? { path, chat_id: chatId } : { path }),
  });
}

/** Show in folder, download, and copy location, as the artifact library offers them. */
export const ArtifactActions: React.FC<{
  path: string;
  /** Resolves a chat-relative path such as /workspace/x; library paths need none. */
  chatId?: string | null;
  volumes?: string[];
  copyable?: boolean;
  downloadUrl?: string | null;
  downloadName?: string;
  downloadLabel?: string;
  revealLabel?: string;
}> = ({
  path,
  chatId,
  volumes,
  copyable = true,
  downloadUrl,
  downloadName,
  downloadLabel,
  revealLabel,
}) => {
  const { t } = useI18n();
  const [copied, setCopied] = useState(false);

  const [copyFailed, setCopyFailed] = useState(false);
  const [downloadFailed, setDownloadFailed] = useState(false);
  const copyLocation = async (): Promise<void> => {
    try {
      await copyHostFilePath(path, chatId, volumes);
      setCopyFailed(false);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
      setCopyFailed(true);
    }
  };

  const downloadFile = async (): Promise<void> => {
    if (!downloadUrl) return;
    try {
      setDownloadFailed(false);
      const fallbackName = path.split(/[\\/]/).filter(Boolean).pop() || 'file';
      await downloadFileFromUrl(downloadUrl, downloadName || fallbackName);
    } catch {
      setDownloadFailed(true);
    }
  };

  return (
    <>
      {downloadUrl && (
        <BrutalIconButton
          onClick={() => void downloadFile()}
          label={downloadLabel || t('sentFile.downloadVersion')}
        >
          <ArrowDownTrayIcon className="h-3.5 w-3.5 stroke-2" />
        </BrutalIconButton>
      )}
      {!shownComputer() && (
        <BrutalIconButton
          onClick={() => revealArtifact(path, chatId)}
          label={revealLabel || t('fileViewer.revealInExplorer')}
        >
          <FolderOpenIcon className="h-3.5 w-3.5 stroke-2" />
        </BrutalIconButton>
      )}
      {downloadFailed && (
        <span role="alert" className="text-xs">
          {t('sentFile.downloadFailed')}
        </span>
      )}
      {copyFailed && (
        <span role="alert" className="text-xs">
          {t('sandbox.contextMenu.copyFailed')}
        </span>
      )}
      {copyable && (
        <BrutalIconButton
          onClick={() => void copyLocation()}
          label={copied ? t('sandbox.locationCopied') : t('sandbox.copyLocation')}
        >
          {copied ? (
            <CheckIcon className="h-3.5 w-3.5 stroke-2" />
          ) : (
            <ClipboardDocumentIcon className="h-3.5 w-3.5 stroke-2" />
          )}
        </BrutalIconButton>
      )}
    </>
  );
};

/** A cover with the file's name under it; `children` is the line of detail below the name. */
export const ArtifactCard: React.FC<
  CoverProps & {
    title: string;
    onOpen: () => void;
    actions: React.ReactNode;
    children?: React.ReactNode;
  }
> = ({ kind, name, src, title, onOpen, actions, children }) => (
  <article className="group relative flex min-w-0 flex-col border border-neutral-200 bg-white transition-colors hover:border-neutral-300 dark:border-zinc-700 dark:bg-zinc-800/80 dark:hover:border-zinc-600">
    <button
      type="button"
      onClick={onOpen}
      title={title}
      onContextMenu={(e) =>
        kind === 'image' && src && showImageMenu(e, { src, name, open: onOpen })
      }
      aria-label={name}
      className={`relative block aspect-4/3 w-full overflow-hidden border-b border-neutral-200/80 bg-neutral-50 dark:border-zinc-700/80 dark:bg-zinc-900 ${kind === 'image' ? 'cursor-zoom-in' : ''}`}
    >
      <ArtifactCover kind={kind} name={name} src={src} />
    </button>
    <div className="absolute right-2 top-2 flex items-center gap-0.5 border border-neutral-200 bg-white/95 p-0.5 text-neutral-700 shadow-sm opacity-0 transition-opacity group-hover:opacity-100 group-focus-within:opacity-100 dark:border-zinc-700 dark:bg-zinc-900/95 dark:text-zinc-200">
      {actions}
    </div>
    <div className="flex min-w-0 flex-1 flex-col gap-1 px-3 py-2.5">
      <button
        type="button"
        onClick={onOpen}
        title={name}
        className="truncate text-left font-mono text-xs font-medium text-neutral-800 hover:text-neutral-950 hover:underline dark:text-zinc-100 dark:hover:text-white"
      >
        {name}
      </button>
      {children && <div className="flex min-w-0 flex-col gap-0.5">{children}</div>}
    </div>
  </article>
);
