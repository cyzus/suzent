import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  ArrowsPointingInIcon,
  ArrowsPointingOutIcon,
  PauseIcon,
  PlayIcon,
  SpeakerWaveIcon,
  SpeakerXMarkIcon,
} from '@heroicons/react/24/outline';
import { BrutalButton, BrutalIconButton } from './BrutalButton';
import { VideoContextMenu } from './chat/VideoContextMenu';
import { useI18n } from '../i18n';
import { isImeComposing } from '../lib/ime';
import { freshPointerPoint } from '../lib/menuPlacement';

export function formatVideoTime(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds < 0) return '0:00';
  const total = Math.floor(seconds);
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  const paddedSecs = String(secs).padStart(2, '0');
  if (hours > 0) {
    return `${hours}:${String(minutes).padStart(2, '0')}:${paddedSecs}`;
  }
  return `${minutes}:${paddedSecs}`;
}

export interface VideoPlayerProps {
  src: string;
  title?: string;
  /** Optional filename shown in a quiet footer below the control bar (card variant). */
  caption?: string;
  /** 'card' for inline chat / sidebar cards; 'stage' for full-height FilePreview panels. */
  variant?: 'card' | 'stage';
  /** Compact mode trims extra metadata for narrow sidebar rails. */
  compact?: boolean;
  /** Optional reveal-in-folder callback surfaced in the context menu. */
  onReveal?: () => Promise<void>;
  className?: string;
}

export function VideoPlayer({
  src,
  title,
  caption,
  variant = 'card',
  compact = false,
  onReveal,
  className = '',
}: VideoPlayerProps): React.ReactElement {
  const { t } = useI18n();
  const containerRef = useRef<HTMLElement>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const scrubRef = useRef<HTMLDivElement>(null);

  const [playing, setPlaying] = useState(false);
  const [muted, setMuted] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [bufferedEnd, setBufferedEnd] = useState(0);
  const [scrubbing, setScrubbing] = useState(false);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [failed, setFailed] = useState(false);
  const [playBlocked, setPlayBlocked] = useState(false);
  const [revealError, setRevealError] = useState(false);
  const [ratio, setRatio] = useState(16 / 9);
  const [resolution, setResolution] = useState<{ width: number; height: number } | null>(null);
  const [menu, setMenu] = useState<{ x: number; y: number } | null>(null);

  const canFullscreen = typeof document !== 'undefined' && Boolean(document.fullscreenEnabled);

  useEffect(() => {
    setPlaying(false);
    setCurrentTime(0);
    setDuration(0);
    setBufferedEnd(0);
    setFailed(false);
    setPlayBlocked(false);
    setRevealError(false);
    setResolution(null);
  }, [src]);

  useEffect(() => {
    if (typeof document === 'undefined') return;
    const onFullscreenChange = (): void => {
      const active = document.fullscreenElement;
      setIsFullscreen(
        Boolean(active && (active === containerRef.current || active === videoRef.current))
      );
    };
    document.addEventListener('fullscreenchange', onFullscreenChange);
    return () => document.removeEventListener('fullscreenchange', onFullscreenChange);
  }, []);

  const togglePlay = useCallback((): void => {
    const el = videoRef.current;
    if (!el || failed) return;
    if (el.paused || el.ended) {
      void el.play().catch(() => setPlayBlocked(true));
    } else {
      el.pause();
    }
  }, [failed]);

  const toggleMute = useCallback((): void => {
    const el = videoRef.current;
    if (!el) return;
    el.muted = !el.muted;
    setMuted(el.muted);
  }, []);

  const toggleFullscreen = useCallback(async (): Promise<void> => {
    if (typeof document === 'undefined') return;
    try {
      if (document.fullscreenElement) {
        await document.exitFullscreen();
        return;
      }
      if (containerRef.current?.requestFullscreen) {
        await containerRef.current.requestFullscreen();
      } else if (videoRef.current?.requestFullscreen) {
        await videoRef.current.requestFullscreen();
      }
    } catch {
      // Ignore user-gesture or platform fullscreen rejections.
    }
  }, []);

  const seekTo = useCallback(
    (time: number): void => {
      const el = videoRef.current;
      if (!el || !Number.isFinite(duration) || duration <= 0) return;
      const clamped = Math.max(0, Math.min(duration, time));
      el.currentTime = clamped;
      setCurrentTime(clamped);
    },
    [duration]
  );

  const seekByClientX = useCallback(
    (clientX: number): void => {
      const track = scrubRef.current;
      if (!track || !Number.isFinite(duration) || duration <= 0) return;
      const rect = track.getBoundingClientRect();
      if (rect.width <= 0) return;
      const fraction = Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
      seekTo(fraction * duration);
    },
    [duration, seekTo]
  );

  const updateBuffered = (el: HTMLVideoElement): void => {
    if (!el.buffered.length || !Number.isFinite(el.duration) || el.duration <= 0) return;
    setBufferedEnd(el.buffered.end(el.buffered.length - 1));
  };

  const handleReveal = onReveal
    ? async (): Promise<void> => {
        setRevealError(false);
        try {
          await onReveal();
        } catch {
          setRevealError(true);
        }
      }
    : undefined;

  const playedPercent = duration > 0 ? Math.min(100, (currentTime / duration) * 100) : 0;
  const bufferedPercent = duration > 0 ? Math.min(100, (bufferedEnd / duration) * 100) : 0;

  const isStage = variant === 'stage';
  const darkChrome = isFullscreen;
  const iconClass = darkChrome
    ? 'h-7! w-7! p-1! text-zinc-300! hover:bg-zinc-800! hover:text-white!'
    : 'h-7! w-7! p-1! text-neutral-600 hover:text-neutral-900 dark:text-zinc-300 dark:hover:text-white';

  return (
    <figure
      ref={containerRef}
      tabIndex={0}
      aria-label={title || t('videoPlayer.title')}
      className={
        isFullscreen
          ? 'flex h-full w-full flex-col bg-zinc-950 outline-hidden'
          : isStage
            ? `flex h-full w-full flex-col bg-neutral-50 outline-hidden dark:bg-zinc-950/60 ${className}`
            : `w-full overflow-hidden border border-neutral-200 bg-white outline-hidden transition-colors hover:border-neutral-300 dark:border-zinc-700 dark:bg-zinc-900 dark:hover:border-zinc-600 ${className}`
      }
      style={
        !isFullscreen && !isStage && !compact
          ? { maxWidth: `min(100%, ${Math.min(672, 448 * ratio)}px)` }
          : undefined
      }
      onContextMenu={(event) => {
        event.preventDefault();
        event.stopPropagation();
        const rect = event.currentTarget.getBoundingClientRect();
        setMenu(freshPointerPoint(event) ?? { x: rect.left + 12, y: rect.top + 12 });
      }}
      onKeyDown={(event) => {
        if (isImeComposing(event)) return;
        if (event.key === 'ContextMenu' || (event.shiftKey && event.key === 'F10')) {
          event.preventDefault();
          event.stopPropagation();
          const rect = event.currentTarget.getBoundingClientRect();
          setMenu({ x: rect.left + 12, y: rect.top + 12 });
          return;
        }
        // Let focused buttons/slider handle their own activation keys.
        if (
          event.target !== event.currentTarget &&
          (event.target as HTMLElement)?.closest('button, [role="slider"]')
        ) {
          return;
        }
        if (event.key === ' ' || event.key === 'k' || event.key === 'K') {
          event.preventDefault();
          togglePlay();
        } else if (event.key === 'ArrowLeft') {
          event.preventDefault();
          seekTo(currentTime - 5);
        } else if (event.key === 'ArrowRight') {
          event.preventDefault();
          seekTo(currentTime + 5);
        } else if (event.key === 'm' || event.key === 'M') {
          event.preventDefault();
          toggleMute();
        } else if ((event.key === 'f' || event.key === 'F') && canFullscreen) {
          event.preventDefault();
          void toggleFullscreen();
        }
      }}
    >
      {/* Video viewport */}
      <div
        className={
          isFullscreen
            ? 'relative flex min-h-0 flex-1 items-center justify-center bg-zinc-950'
            : isStage
              ? 'relative flex min-h-0 flex-1 items-center justify-center overflow-hidden p-4 sm:p-6'
              : 'relative bg-zinc-950'
        }
        style={
          !isFullscreen && !isStage
            ? { aspectRatio: ratio, maxHeight: compact ? '15rem' : '28rem' }
            : undefined
        }
      >
        <video
          ref={videoRef}
          src={src}
          playsInline
          preload="metadata"
          aria-label={title || t('videoPlayer.title')}
          onClick={togglePlay}
          onDoubleClick={() => {
            if (canFullscreen) void toggleFullscreen();
          }}
          className={
            isStage && !isFullscreen
              ? 'max-h-full max-w-full cursor-pointer border border-neutral-200/80 bg-zinc-950 object-contain dark:border-zinc-800'
              : 'h-full w-full cursor-pointer object-contain'
          }
          onLoadedMetadata={(event) => {
            const el = event.currentTarget;
            if (el.videoWidth && el.videoHeight) {
              setRatio(el.videoWidth / el.videoHeight);
              setResolution({ width: el.videoWidth, height: el.videoHeight });
            }
            if (Number.isFinite(el.duration)) setDuration(el.duration);
            setMuted(el.muted);
            updateBuffered(el);
          }}
          onDurationChange={(event) => {
            const d = event.currentTarget.duration;
            if (Number.isFinite(d)) setDuration(d);
          }}
          onTimeUpdate={(event) => {
            if (!scrubbing) setCurrentTime(event.currentTarget.currentTime);
          }}
          onProgress={(event) => updateBuffered(event.currentTarget)}
          onVolumeChange={(event) => setMuted(event.currentTarget.muted)}
          onPlay={() => {
            setPlaying(true);
            setPlayBlocked(false);
          }}
          onPause={() => setPlaying(false)}
          onEnded={() => setPlaying(false)}
          onError={() => {
            setFailed(true);
            setPlaying(false);
          }}
        />

        {!playing && !failed && (
          <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
            <button
              type="button"
              aria-label={t('speech.play')}
              title={t('speech.play')}
              onClick={togglePlay}
              className={`pointer-events-auto flex items-center justify-center border border-zinc-700/80 bg-zinc-900/85 text-white shadow-md backdrop-blur-md transition-colors hover:border-zinc-500 hover:bg-zinc-800 ${
                compact ? 'h-9 w-9' : 'h-11 w-11'
              }`}
            >
              <PlayIcon
                className={`ml-0.5 ${compact ? 'h-4 w-4' : 'h-5 w-5'}`}
                strokeWidth={1.75}
              />
            </button>
          </div>
        )}

        {failed && (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 bg-zinc-950/95 p-4 text-center text-xs text-zinc-200">
            <p role="alert">{t('videoPlayer.failed')}</p>
            <BrutalButton
              type="button"
              size="xs"
              surface="flat"
              className="border-zinc-600! bg-zinc-800! text-zinc-100! hover:border-zinc-500! hover:bg-zinc-700!"
              onClick={() => {
                setFailed(false);
                setPlayBlocked(false);
                videoRef.current?.load();
              }}
            >
              {t('videoPlayer.retry')}
            </BrutalButton>
          </div>
        )}
      </div>

      {/* Docked calm neo-brutalist playback strip */}
      <div
        className={`flex shrink-0 items-center gap-1.5 border-t px-2 py-1 ${
          darkChrome
            ? 'border-zinc-800 bg-zinc-900/95 text-zinc-200'
            : 'border-neutral-200 bg-white text-neutral-700 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-200'
        }`}
      >
        <BrutalIconButton
          type="button"
          variant="ghost"
          disabled={failed}
          onClick={togglePlay}
          label={playing ? t('videoPlayer.pause') : t('speech.play')}
          className={iconClass}
        >
          {playing ? (
            <PauseIcon className="h-3.5 w-3.5" strokeWidth={2} />
          ) : (
            <PlayIcon className="h-3.5 w-3.5" strokeWidth={2} />
          )}
        </BrutalIconButton>

        <span
          className={`shrink-0 font-mono text-[11px] tabular-nums ${
            darkChrome ? 'text-zinc-400' : 'text-neutral-500 dark:text-zinc-400'
          }`}
        >
          {compact
            ? formatVideoTime(currentTime)
            : `${formatVideoTime(currentTime)} / ${formatVideoTime(duration)}`}
        </span>

        {/* Hairline monochrome scrubber */}
        <div
          ref={scrubRef}
          role="slider"
          tabIndex={failed ? -1 : 0}
          aria-label={t('videoPlayer.seek')}
          aria-valuemin={0}
          aria-valuemax={Math.round(duration)}
          aria-valuenow={Math.round(currentTime)}
          aria-valuetext={`${formatVideoTime(currentTime)} / ${formatVideoTime(duration)}`}
          className="group/scrub relative flex h-6 min-w-12 flex-1 cursor-pointer touch-none items-center px-1"
          onPointerDown={(event) => {
            if (event.button !== 0 || failed) return;
            event.currentTarget.setPointerCapture(event.pointerId);
            setScrubbing(true);
            seekByClientX(event.clientX);
          }}
          onPointerMove={(event) => {
            if (!scrubbing) return;
            seekByClientX(event.clientX);
          }}
          onPointerUp={(event) => {
            if (!scrubbing) return;
            seekByClientX(event.clientX);
            setScrubbing(false);
          }}
          onPointerCancel={() => setScrubbing(false)}
          onKeyDown={(event) => {
            if (isImeComposing(event) || failed) return;
            if (event.key === 'ArrowLeft') {
              event.preventDefault();
              seekTo(currentTime - 5);
            } else if (event.key === 'ArrowRight') {
              event.preventDefault();
              seekTo(currentTime + 5);
            } else if (event.key === 'Home') {
              event.preventDefault();
              seekTo(0);
            } else if (event.key === 'End') {
              event.preventDefault();
              seekTo(duration);
            }
          }}
        >
          <div
            className={`relative h-[3px] w-full ${
              darkChrome ? 'bg-zinc-700' : 'bg-neutral-200 dark:bg-zinc-700'
            }`}
          >
            <div
              className={`absolute inset-y-0 left-0 ${
                darkChrome ? 'bg-zinc-500' : 'bg-neutral-300 dark:bg-zinc-600'
              }`}
              style={{ width: `${bufferedPercent}%` }}
            />
            <div
              className={`absolute inset-y-0 left-0 ${
                darkChrome ? 'bg-zinc-100' : 'bg-zinc-900 dark:bg-zinc-100'
              }`}
              style={{ width: `${playedPercent}%` }}
            />
            <span
              aria-hidden="true"
              className={`absolute top-1/2 h-2.5 w-1 -translate-x-1/2 -translate-y-1/2 transition-opacity ${
                darkChrome ? 'bg-zinc-100' : 'bg-zinc-900 dark:bg-zinc-100'
              } ${
                scrubbing
                  ? 'opacity-100'
                  : 'opacity-0 group-hover/scrub:opacity-100 group-focus-visible/scrub:opacity-100'
              }`}
              style={{ left: `${playedPercent}%` }}
            />
          </div>
        </div>

        {isStage && resolution && !compact && (
          <span
            className={`hidden shrink-0 px-1 font-mono text-[11px] tabular-nums sm:inline ${
              darkChrome ? 'text-zinc-500' : 'text-neutral-400 dark:text-zinc-500'
            }`}
          >
            {resolution.width} × {resolution.height}
          </span>
        )}

        <BrutalIconButton
          type="button"
          variant="ghost"
          disabled={failed}
          onClick={toggleMute}
          label={muted ? t('videoPlayer.unmute') : t('videoPlayer.mute')}
          className={iconClass}
        >
          {muted ? (
            <SpeakerXMarkIcon className="h-3.5 w-3.5" strokeWidth={2} />
          ) : (
            <SpeakerWaveIcon className="h-3.5 w-3.5" strokeWidth={2} />
          )}
        </BrutalIconButton>

        {canFullscreen && (
          <BrutalIconButton
            type="button"
            variant="ghost"
            disabled={failed}
            onClick={() => void toggleFullscreen()}
            label={isFullscreen ? t('videoPlayer.exitFullscreen') : t('videoPlayer.fullscreen')}
            className={iconClass}
          >
            {isFullscreen ? (
              <ArrowsPointingInIcon className="h-3.5 w-3.5" strokeWidth={2} />
            ) : (
              <ArrowsPointingOutIcon className="h-3.5 w-3.5" strokeWidth={2} />
            )}
          </BrutalIconButton>
        )}
      </div>

      {/* Optional filename / resolution metadata strip for card variant */}
      {caption && !isFullscreen && !isStage && (
        <div className="flex items-center justify-between gap-2 border-t border-neutral-100 bg-neutral-50/70 px-2.5 py-1.5 font-mono text-[11px] text-neutral-500 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400">
          <span title={caption} className="min-w-0 truncate">
            {caption}
          </span>
          {resolution && !compact && (
            <span className="shrink-0 tabular-nums text-neutral-400 dark:text-zinc-500">
              {resolution.width} × {resolution.height}
            </span>
          )}
        </div>
      )}

      {menu && videoRef.current && (
        <VideoContextMenu
          anchor={menu}
          video={videoRef.current}
          onClose={() => setMenu(null)}
          onError={() => setPlayBlocked(true)}
          onReveal={handleReveal}
          onFullscreen={canFullscreen ? toggleFullscreen : undefined}
        />
      )}

      {revealError && (
        <p
          role="alert"
          className="border-t border-neutral-200 px-3 py-1.5 text-xs text-brutal-red dark:border-zinc-800"
        >
          {t('sandbox.contextMenu.revealFailed')}
        </p>
      )}

      {playBlocked && (
        <p
          role="status"
          className="border-t border-neutral-200 px-3 py-1.5 text-xs text-neutral-500 dark:border-zinc-800 dark:text-zinc-400"
        >
          {t('speech.playbackBlocked')}
        </p>
      )}
    </figure>
  );
}
