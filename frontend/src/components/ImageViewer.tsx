import { ZoomableImage, type ZoomableImageHandle } from './ZoomableImage';
import { BrutalButton, BrutalIconButton } from './BrutalButton';
import {
  ArrowDownTrayIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
  MinusIcon,
  PlusIcon,
  XMarkIcon,
} from '@heroicons/react/24/outline';
import { Dialog, DialogPanel, DialogTitle } from '@headlessui/react';
import React, { useEffect, useRef, useState } from 'react';
import { useI18n } from '../i18n';
import { downloadFileFromUrl } from '../lib/api';
import { isImeComposing } from '../lib/ime';

const hudSurfaceClass =
  'border border-zinc-700/80 bg-zinc-900/90 text-zinc-200 shadow-lg backdrop-blur-md';

const hudButtonClass =
  'h-8! w-8! border-0! bg-transparent! text-zinc-300! shadow-none! hover:bg-zinc-800! hover:text-white! focus:outline-hidden focus-visible:ring-2 focus-visible:ring-brutal-blue';

function extractImageName(src: string): { label: string | null; downloadName: string } {
  if (src.startsWith('data:') || src.startsWith('blob:')) {
    return { label: null, downloadName: 'image.png' };
  }
  try {
    const base = typeof document !== 'undefined' ? document.baseURI : 'http://localhost';
    const parsed = new URL(src, base);
    const rawPath = parsed.searchParams.get('path') || parsed.pathname;
    const rawName = rawPath.split(/[\\/]/).filter(Boolean).pop();
    if (!rawName) return { label: null, downloadName: 'image.png' };
    const decoded = decodeURIComponent(rawName);
    return { label: decoded, downloadName: decoded };
  } catch {
    const rawName = src.split(/[\\/]/).filter(Boolean).pop();
    return rawName
      ? { label: rawName, downloadName: rawName }
      : { label: null, downloadName: 'image.png' };
  }
}

interface ImageViewerProps {
  src: string | null;
  onClose: () => void;
  images?: string[];
  onNavigate?: (src: string) => void;
}

export const ImageViewer: React.FC<ImageViewerProps> = ({
  src,
  onClose,
  images = [],
  onNavigate,
}) => {
  const { t } = useI18n();
  const image = useRef<HTMLImageElement>(null);
  const controller = useRef<ZoomableImageHandle>(null);
  const [scale, setScale] = useState(1);
  const [dimensions, setDimensions] = useState<{ width: number; height: number } | null>(null);
  const [failed, setFailed] = useState(false);
  const [retryKey, setRetryKey] = useState(0);

  const index = src ? images.indexOf(src) : -1;
  const canNavigate = index >= 0 && images.length > 1 && Boolean(onNavigate);
  const previous = () => onNavigate?.(images[(index - 1 + images.length) % images.length]);
  const next = () => onNavigate?.(images[(index + 1) % images.length]);

  useEffect(() => {
    setScale(1);
    setDimensions(null);
    setFailed(false);
    setRetryKey(0);
  }, [src]);

  useEffect(() => {
    if (!src) return;
    const handleKey = (event: KeyboardEvent) => {
      if (isImeComposing(event)) return;
      if ((event.target as HTMLElement)?.closest('input, textarea, select, [contenteditable]'))
        return;

      if (canNavigate && (event.key === 'ArrowLeft' || event.key === 'ArrowRight')) {
        if (!image.current?.getClientRects().length) return;
        event.preventDefault();
        const offset = event.key === 'ArrowLeft' ? -1 : 1;
        onNavigate?.(images[(index + offset + images.length) % images.length]);
        return;
      }

      if (event.key === '+' || event.key === '=') {
        event.preventDefault();
        controller.current?.zoomIn();
      } else if (event.key === '-') {
        event.preventDefault();
        controller.current?.zoomOut();
      } else if (event.key === '0') {
        event.preventDefault();
        controller.current?.reset();
      }
    };
    window.addEventListener('keydown', handleKey);
    return () => window.removeEventListener('keydown', handleKey);
  }, [src, canNavigate, images, index, onNavigate]);

  if (!src) return null;

  const { label: displayName, downloadName } = extractImageName(src);
  const zoomPercent = Math.round(scale * 100);
  const isZoomed = zoomPercent > 100;
  const hasMeta = Boolean(displayName || dimensions);

  const handleDownload = (): void => {
    void downloadFileFromUrl(src, downloadName).catch(() => undefined);
  };

  return (
    <Dialog open onClose={onClose} className="relative z-1000">
      <div
        className="fixed inset-0 bg-zinc-950/88 backdrop-blur-xs"
        data-no-drag=""
        aria-hidden="true"
      />
      <div className="fixed inset-0" data-no-drag="">
        <DialogPanel
          data-image-viewer-panel
          data-no-drag=""
          className="relative h-full w-full overflow-hidden"
        >
          <DialogTitle className="sr-only">
            {displayName || t('imageViewer.fullScreenAlt')}
          </DialogTitle>

          {/* Top-right actions: data-no-drag punches through Electron's underlying titlebar drag region */}
          <div
            data-no-drag=""
            className={`absolute right-4 top-[calc(0.75rem+env(titlebar-area-height,0px))] z-10 flex items-center p-0.5 ${hudSurfaceClass}`}
          >
            <BrutalIconButton
              type="button"
              variant="ghost"
              data-no-drag=""
              onClick={handleDownload}
              label={t('imageViewer.save')}
              className={hudButtonClass}
            >
              <ArrowDownTrayIcon className="h-4 w-4" strokeWidth={1.75} />
            </BrutalIconButton>
            <span className="mx-0.5 h-4 w-px bg-zinc-700/80" aria-hidden="true" />
            <BrutalIconButton
              type="button"
              variant="ghost"
              data-no-drag=""
              onClick={onClose}
              label={t('imageViewer.close')}
              className={hudButtonClass}
            >
              <XMarkIcon className="h-4 w-4" strokeWidth={1.75} />
            </BrutalIconButton>
          </div>

          {/* Kept below the Windows caption buttons, so they sit on the plain backdrop. */}
          <div className="absolute inset-x-0 bottom-0 top-[env(titlebar-area-height,0px)] overflow-hidden">
            {failed ? (
              <div
                className="flex h-full w-full items-center justify-center p-6"
                onClick={(event) => {
                  if (event.target === event.currentTarget) onClose();
                }}
              >
                <div
                  className={`flex flex-col items-center gap-3 px-5 py-4 text-center ${hudSurfaceClass}`}
                >
                  <p role="alert" className="text-xs text-zinc-300">
                    {t('imageViewer.loadFailed')}
                  </p>
                  <BrutalButton
                    type="button"
                    size="xs"
                    surface="flat"
                    variant="default"
                    className="border-zinc-600! bg-zinc-800! text-zinc-100! hover:border-zinc-500! hover:bg-zinc-700!"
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
                alt={displayName || t('imageViewer.fullScreenAlt')}
                imageRef={image}
                controllerRef={controller}
                menuTarget={{ name: displayName ?? undefined }}
                imageClassName="max-h-[calc(100%-6.5rem)] max-w-[calc(100%-3rem)] object-contain will-change-transform"
                onScaleChange={setScale}
                onLoadMeta={setDimensions}
                onError={() => setFailed(true)}
                onBackdropClick={onClose}
              />
            )}

            {/* Unified bottom floating dock: file metadata + gallery pagination + zoom controls */}
            <div
              data-no-drag=""
              className={`absolute bottom-[max(1rem,env(safe-area-inset-bottom))] left-1/2 z-10 flex max-w-[calc(100%-2rem)] -translate-x-1/2 items-center gap-0.5 p-0.5 ${hudSurfaceClass}`}
            >
              {hasMeta && (
                <>
                  <div className="flex min-w-0 items-center gap-2 px-2.5">
                    {displayName && (
                      <span
                        title={displayName}
                        className="max-w-[min(220px,34vw)] truncate font-mono text-[11px] font-medium text-zinc-200"
                      >
                        {displayName}
                      </span>
                    )}
                    {dimensions && (
                      <span className="hidden shrink-0 font-mono text-[11px] tabular-nums text-zinc-400 sm:inline">
                        {dimensions.width} × {dimensions.height}
                      </span>
                    )}
                  </div>
                  <span className="mx-0.5 h-4 w-px shrink-0 bg-zinc-700/80" aria-hidden="true" />
                </>
              )}

              {canNavigate && (
                <>
                  <BrutalIconButton
                    type="button"
                    variant="ghost"
                    className={hudButtonClass}
                    onClick={previous}
                    label={t('imageViewer.previous')}
                  >
                    <ChevronLeftIcon className="h-4 w-4" strokeWidth={1.75} />
                  </BrutalIconButton>
                  <span
                    aria-live="polite"
                    className="shrink-0 whitespace-nowrap text-center font-mono text-[11px] font-medium tabular-nums text-zinc-300"
                    style={{ width: `${String(images.length).length * 2 + 5}ch` }}
                  >
                    {index + 1} / {images.length}
                  </span>
                  <BrutalIconButton
                    type="button"
                    variant="ghost"
                    className={hudButtonClass}
                    onClick={next}
                    label={t('imageViewer.next')}
                  >
                    <ChevronRightIcon className="h-4 w-4" strokeWidth={1.75} />
                  </BrutalIconButton>
                  <span className="mx-0.5 h-4 w-px shrink-0 bg-zinc-700/80" aria-hidden="true" />
                </>
              )}

              <BrutalIconButton
                type="button"
                variant="ghost"
                disabled={scale <= 1 || failed}
                className={hudButtonClass}
                onClick={() => controller.current?.zoomOut()}
                label={t('imageViewer.zoomOut')}
              >
                <MinusIcon className="h-3.5 w-3.5" strokeWidth={1.75} />
              </BrutalIconButton>
              <button
                type="button"
                disabled={!isZoomed || failed}
                onClick={() => controller.current?.reset()}
                title={t('imageViewer.resetZoom')}
                aria-label={t('imageViewer.resetZoom')}
                className="h-8 min-w-[3.25rem] px-1.5 text-center font-mono text-[11px] font-medium tabular-nums text-zinc-300 transition-colors hover:bg-zinc-800 hover:text-white disabled:cursor-default disabled:hover:bg-transparent disabled:hover:text-zinc-300"
              >
                {zoomPercent}%
              </button>
              <BrutalIconButton
                type="button"
                variant="ghost"
                disabled={scale >= 8 || failed}
                className={hudButtonClass}
                onClick={() => controller.current?.zoomIn()}
                label={t('imageViewer.zoomIn')}
              >
                <PlusIcon className="h-3.5 w-3.5" strokeWidth={1.75} />
              </BrutalIconButton>
            </div>
          </div>
        </DialogPanel>
      </div>
    </Dialog>
  );
};
