import { useSidebarExpansion } from './SidebarExpansionContext';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { MinusIcon, PlusIcon } from '@heroicons/react/24/outline';
import { TextFileEditor } from './TextFileEditor';
import { isImageFile, isPdfFile, isVideoFile, isAudioFile } from '../../lib/fileUtils';
import { getApiBase, getSandboxParams, getSandboxServeUrl, shownComputer } from '../../lib/api';
import { useChatStore } from '../../hooks/useChatStore';
import { useI18n } from '../../i18n';
import { BrutalButton, BrutalIconButton } from '../BrutalButton';
import { ZoomableImage, type ZoomableImageHandle } from '../ZoomableImage';
import { VideoPlayer } from '../VideoPlayer';

interface FilePreviewProps {
  line?: number;
  filename: string;
  chatId: string;
  path: string;
  inheritChatVolumes?: boolean;
  toolbarSlot?: HTMLElement | null;
  snapshot?: string;
  version?: string;
}

const ImageStagePreview: React.FC<{
  src: string;
  filename: string;
  expanded: boolean;
}> = ({ src, filename, expanded }) => {
  const { t } = useI18n();
  const imageRef = useRef<HTMLImageElement>(null);
  const controllerRef = useRef<ZoomableImageHandle>(null);
  const [scale, setScale] = useState(1);
  const [dimensions, setDimensions] = useState<{ width: number; height: number } | null>(null);
  const [failed, setFailed] = useState(false);
  const [retryKey, setRetryKey] = useState(0);

  useEffect(() => {
    setScale(1);
    setDimensions(null);
    setFailed(false);
    setRetryKey(0);
  }, [src]);

  const zoomPercent = Math.round(scale * 100);
  const isZoomed = zoomPercent > 100;
  const zoomBtnClass =
    'h-7! w-7! p-1! text-neutral-500 hover:text-neutral-900 dark:text-zinc-400 dark:hover:text-zinc-100';

  return (
    <div className="flex h-full w-full flex-col bg-neutral-50 dark:bg-zinc-950/60">
      <div className="relative min-h-0 flex-1 overflow-hidden">
        {failed ? (
          <div className="flex h-full w-full items-center justify-center p-6">
            <div className="flex flex-col items-center gap-3 border border-neutral-200 bg-white px-5 py-4 text-center dark:border-zinc-700 dark:bg-zinc-900">
              <p role="alert" className="text-xs text-neutral-600 dark:text-zinc-300">
                {t('imageViewer.loadFailed')}
              </p>
              <BrutalButton
                type="button"
                size="xs"
                surface="flat"
                onClick={() => {
                  setFailed(false);
                  setRetryKey((k) => k + 1);
                }}
              >
                {t('imageViewer.retry')}
              </BrutalButton>
            </div>
          </div>
        ) : (
          <ZoomableImage
            key={`${src}:${retryKey}`}
            src={src}
            alt={filename}
            imageRef={imageRef}
            controllerRef={controllerRef}
            menuTarget={{ name: filename }}
            imageClassName={
              expanded
                ? 'max-h-[calc(100%-2rem)] max-w-[calc(100%-2rem)] object-contain will-change-transform'
                : 'max-h-[calc(100%-1.5rem)] max-w-[calc(100%-1.5rem)] border border-neutral-200 bg-white object-contain will-change-transform dark:border-zinc-800 dark:bg-zinc-900'
            }
            onScaleChange={setScale}
            onLoadMeta={setDimensions}
            onError={() => setFailed(true)}
          />
        )}
      </div>

      <div className="flex shrink-0 items-center justify-between gap-2 border-t border-neutral-200 bg-white px-3 py-1 font-mono text-[11px] tabular-nums text-neutral-500 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400">
        <span className="min-w-0 truncate">
          {dimensions ? `${dimensions.width} × ${dimensions.height}` : ''}
        </span>
        <div className="flex shrink-0 items-center gap-0.5">
          <BrutalIconButton
            type="button"
            variant="ghost"
            disabled={scale <= 1 || failed}
            onClick={() => controllerRef.current?.zoomOut()}
            label={t('imageViewer.zoomOut')}
            className={zoomBtnClass}
          >
            <MinusIcon className="h-3.5 w-3.5" strokeWidth={1.75} />
          </BrutalIconButton>
          <button
            type="button"
            disabled={!isZoomed || failed}
            onClick={() => controllerRef.current?.reset()}
            title={t('imageViewer.resetZoom')}
            aria-label={t('imageViewer.resetZoom')}
            className="h-7 min-w-[3rem] px-1 text-center font-mono text-[11px] font-medium tabular-nums text-neutral-600 transition-colors hover:bg-neutral-100 hover:text-neutral-900 disabled:cursor-default disabled:hover:bg-transparent dark:text-zinc-300 dark:hover:bg-zinc-800 dark:hover:text-white dark:disabled:hover:bg-transparent"
          >
            {zoomPercent}%
          </button>
          <BrutalIconButton
            type="button"
            variant="ghost"
            disabled={scale >= 8 || failed}
            onClick={() => controllerRef.current?.zoomIn()}
            label={t('imageViewer.zoomIn')}
            className={zoomBtnClass}
          >
            <PlusIcon className="h-3.5 w-3.5" strokeWidth={1.75} />
          </BrutalIconButton>
        </div>
      </div>
    </div>
  );
};

export const FilePreview: React.FC<FilePreviewProps> = ({
  filename,
  line,
  chatId,
  path,
  inheritChatVolumes = true,
  toolbarSlot,
  snapshot,
  version,
}) => {
  const { config } = useChatStore();
  const volumes = inheritChatVolumes ? config.sandbox_volumes : undefined;
  const expanded = useSidebarExpansion()?.expanded ?? false;

  // Construct raw serve URL using the wildcard route for both live files and snapshots
  // so relative links (e.g. <img src="assets/chart.png">) in HTML files resolve against
  // the file's workspace directory instead of `/sandbox/`.
  const serveUrl = useMemo(() => {
    const cleanPath = path.startsWith('/') ? path.slice(1) : path;
    const params = getSandboxParams('', '', volumes, { snapshot, version });
    const encodedPath = cleanPath.split('/').map(encodeURIComponent).join('/');
    const queryPart = params ? `?${params}` : '';

    return `${getApiBase()}/sandbox/serve/${encodeURIComponent(chatId)}/${encodedPath}${queryPart}`;
  }, [chatId, path, volumes, snapshot, version]);

  const downloadUrl = useMemo(
    () =>
      getSandboxServeUrl(chatId, path, volumes, {
        snapshot,
        version,
        download: true,
      }),
    [chatId, path, volumes, snapshot, version]
  );

  // 1. Images
  if (isImageFile(filename)) {
    return <ImageStagePreview src={serveUrl} filename={filename} expanded={expanded} />;
  }

  if (isVideoFile(filename)) {
    const onReveal = !shownComputer()
      ? async (): Promise<void> => {
          const response = await fetch(`${getApiBase()}/system/open_explorer`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ path, chat_id: chatId }),
          });
          if (!response.ok) throw new Error('Reveal failed');
        }
      : undefined;

    return (
      <VideoPlayer
        key={serveUrl}
        src={serveUrl}
        title={filename}
        variant="stage"
        onReveal={onReveal}
      />
    );
  }

  if (isAudioFile(filename)) {
    return (
      <div className="flex items-center justify-center p-6 bg-neutral-50 dark:bg-zinc-900/50 h-full w-full">
        <audio
          key={serveUrl}
          src={serveUrl}
          controls
          preload="metadata"
          className="w-full max-w-md"
        />
      </div>
    );
  }

  // 2. PDF
  if (isPdfFile(filename)) {
    return (
      <iframe src={serveUrl} className="w-full h-full border-none bg-white" title={filename} />
    );
  }

  const params = getSandboxParams(chatId, path, volumes);
  return (
    <TextFileEditor
      key={JSON.stringify([params, line, snapshot ?? null])}
      line={line}
      params={params}
      filename={filename}
      path={path}
      serveUrl={serveUrl}
      toolbarSlot={toolbarSlot}
      snapshot={snapshot}
      downloadUrl={downloadUrl}
    />
  );
};
