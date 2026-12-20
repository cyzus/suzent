import React from 'react';
import { ComputerDesktopIcon, MicrophoneIcon, XMarkIcon } from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { latestLines, type VoiceSession } from '../../hooks/useVoiceSession';
import { VoiceCubeStage } from './VoiceCubeStage';

interface VoiceBarProps {
  voice: Pick<
    VoiceSession,
    'status' | 'transcripts' | 'working' | 'liveCaptions' | 'errorKey' | 'stop' | 'interrupt'
  > &
    Partial<
      Pick<
        VoiceSession,
        | 'micLevel'
        | 'muted'
        | 'toggleMute'
        | 'watchingScreen'
        | 'toggleScreenWatch'
        | 'desktopAction'
        | 'workingStep'
      >
    >;
}

const WAVE_WEIGHTS = [0.32, 0.58, 0.85, 1.0, 1.0, 0.85, 0.58, 0.32];

/**
 * Center-aligned symmetric voice waveform. At silence it rests as a uniform
 * row of 2px micro-ticks; when the mic hears speech it expands symmetrically
 * from the midline without re-rendering React.
 */
export const MicMeter: React.FC<{ level: { readonly current: number } }> = ({ level }) => {
  const barsRef = React.useRef<HTMLSpanElement>(null);
  React.useEffect(() => {
    let frame = 0;
    let shown = 0;
    const draw = (now: number) => {
      const target = level.current;
      shown += (target - shown) * (target > shown ? 0.6 : 0.14);
      const bars = barsRef.current?.children;
      if (bars) {
        const t = now / 1000;
        for (let i = 0; i < bars.length; i += 1) {
          const flutter = shown > 0.03 ? 0.82 + 0.18 * Math.sin(t * 16 + i * 1.1) : 1;
          const amp = Math.min(1, shown * WAVE_WEIGHTS[i] * flutter * 1.35);
          const scaleY = 0.16 + 0.84 * amp;
          const opacity = 0.28 + 0.72 * Math.min(1, shown * 1.8);
          const el = bars[i] as HTMLElement;
          el.style.transform = `scaleY(${scaleY.toFixed(3)})`;
          el.style.opacity = opacity.toFixed(2);
        }
      }
      frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  }, [level]);
  return (
    <span
      ref={barsRef}
      data-testid="mic-meter"
      aria-hidden
      className="flex h-3 items-center gap-[2px] px-0.5"
    >
      {WAVE_WEIGHTS.map((_, i) => (
        <span
          key={i}
          className="h-full w-[2px] origin-center bg-brutal-black dark:bg-white"
          style={{ transform: 'scaleY(0.16)', opacity: 0.28 }}
        />
      ))}
    </span>
  );
};

/**
 * Flush upper voice stage of the composer card: call status, Liquid-Geo 3D
 * voxel monolith, and live captions of the latest exchange.
 */
export const VoiceBar: React.FC<VoiceBarProps> = ({ voice }) => {
  const { t } = useI18n();
  if (voice.status === 'idle') return null;

  const failed = voice.status === 'error';
  const { user, assistant } = latestLines(voice.transcripts);
  const waitingForWords =
    voice.status === 'user_speaking' && voice.liveCaptions === false && !(user && !user.final);
  const live = voice.status === 'user_speaking' || voice.status === 'speaking';

  return (
    <section
      aria-label={t('voice.micButton')}
      className="-mx-1.5 -mt-1.5 mb-1 border-b border-neutral-200 bg-neutral-50/40 text-xs text-brutal-black dark:border-zinc-800 dark:bg-zinc-900/50 dark:text-zinc-100"
    >
      <header className="flex items-center gap-2 px-3 pt-2 pb-1">
        <span
          aria-hidden
          className={`h-2 w-2 shrink-0 ${
            failed
              ? 'border border-neutral-400 bg-transparent dark:border-zinc-500'
              : `bg-brutal-black dark:bg-zinc-200 ${live ? 'animate-pulse' : ''}`
          }`}
        />
        <strong
          className="shrink-0 whitespace-nowrap tracking-wider uppercase"
          role="status"
          aria-live="polite"
        >
          {failed
            ? t(voice.errorKey ?? 'voice.errors.session_error')
            : t(`voice.states.${voice.status}`)}
        </strong>
        {!failed && voice.status !== 'connecting' && voice.micLevel && (
          <MicMeter level={voice.micLevel} />
        )}
        <div className="min-w-0 flex-1" />
        <div className="flex shrink-0 items-center gap-1.5">
          {!failed && voice.status !== 'connecting' && voice.toggleMute && (
            <button
              type="button"
              onClick={voice.toggleMute}
              aria-pressed={!!voice.muted}
              aria-label={voice.muted ? t('voice.unmuteMic') : t('voice.muteMic')}
              title={voice.muted ? t('voice.unmuteMic') : t('voice.muteMic')}
              className={`flex h-6 shrink-0 items-center justify-center gap-1 rounded-[2px] border whitespace-nowrap transition-colors ${
                voice.muted
                  ? 'border-brutal-black bg-brutal-black px-2 text-[10px] font-bold tracking-wider uppercase text-white dark:border-zinc-500 dark:bg-zinc-200 dark:text-zinc-900'
                  : 'w-6 border-neutral-300 bg-white text-neutral-700 hover:border-neutral-400 hover:text-brutal-black dark:border-zinc-700 dark:bg-zinc-800/80 dark:text-zinc-300 dark:hover:border-zinc-500 dark:hover:bg-zinc-700/80 dark:hover:text-white'
              }`}
            >
              <span className="relative inline-flex h-3.5 w-3.5 shrink-0 items-center justify-center">
                <MicrophoneIcon className="h-3.5 w-3.5" />
                {voice.muted && (
                  <span
                    aria-hidden
                    className="pointer-events-none absolute h-[1.5px] w-4 -rotate-45 bg-current"
                  />
                )}
              </span>
              {voice.muted && <span>{t('voice.mutedBadge')}</span>}
            </button>
          )}
          {!failed && voice.status !== 'connecting' && voice.toggleScreenWatch && (
            <button
              type="button"
              onClick={voice.toggleScreenWatch}
              aria-pressed={!!voice.watchingScreen}
              aria-label={
                voice.watchingScreen ? t('voice.stopWatchingScreen') : t('voice.watchScreen')
              }
              title={voice.watchingScreen ? t('voice.stopWatchingScreen') : t('voice.watchScreen')}
              className={`flex h-6 shrink-0 items-center justify-center gap-1.5 rounded-[2px] border whitespace-nowrap transition-colors ${
                voice.watchingScreen
                  ? 'border-brutal-black bg-brutal-black px-2 text-[10px] font-bold tracking-wider uppercase text-white dark:border-zinc-600 dark:bg-zinc-700/90 dark:text-zinc-100 dark:hover:bg-zinc-700'
                  : 'w-6 border-neutral-300 bg-white text-neutral-700 hover:border-neutral-400 hover:text-brutal-black dark:border-zinc-700 dark:bg-zinc-800/80 dark:text-zinc-300 dark:hover:border-zinc-500 dark:hover:bg-zinc-700/80 dark:hover:text-white'
              }`}
            >
              {voice.watchingScreen && (
                <span aria-hidden className="h-1.5 w-1.5 shrink-0 animate-pulse bg-current" />
              )}
              <ComputerDesktopIcon className="h-3.5 w-3.5 shrink-0" />
              {voice.watchingScreen && <span>{t('voice.screenBadge')}</span>}
            </button>
          )}
          {voice.status === 'speaking' && (
            <button
              type="button"
              className="flex h-6 shrink-0 items-center rounded-[2px] border border-neutral-300 bg-white px-2 text-[11px] leading-none font-bold whitespace-nowrap uppercase text-brutal-black transition-colors hover:border-neutral-400 hover:bg-neutral-100 dark:border-zinc-700 dark:bg-zinc-800/80 dark:text-zinc-200 dark:hover:border-zinc-500 dark:hover:bg-zinc-700/80 dark:hover:text-white"
              onClick={voice.interrupt}
            >
              {t('voice.stopSpeaking')}
            </button>
          )}
          <button
            type="button"
            onClick={voice.stop}
            aria-label={t('voice.end')}
            title={t('voice.end')}
            className="flex h-6 w-6 shrink-0 items-center justify-center text-neutral-500 transition-colors hover:text-brutal-black dark:text-zinc-400 dark:hover:text-zinc-100"
          >
            <XMarkIcon className="h-4 w-4" />
          </button>
        </div>
      </header>
      <VoiceCubeStage status={voice.status} working={voice.working} micLevel={voice.micLevel} />
      {!failed && (voice.desktopAction || voice.working) && (
        <div
          aria-hidden="true"
          data-testid="voice-activity-strip"
          className="flex items-center gap-2 border-t border-neutral-200/80 bg-neutral-100/70 px-3 py-1 font-mono text-[11px] text-brutal-black dark:border-zinc-800 dark:bg-zinc-800/50 dark:text-zinc-200"
        >
          {voice.desktopAction ? (
            <>
              <span className="shrink-0 rounded-[2px] bg-neutral-900 px-1.5 py-px text-[10px] font-bold tracking-wider uppercase text-white dark:bg-zinc-700 dark:text-zinc-100">
                CUA
              </span>
              <span className="min-w-0 flex-1 truncate font-medium">{voice.desktopAction}</span>
            </>
          ) : (
            <>
              <span className="shrink-0 rounded-[2px] bg-neutral-900 px-1.5 py-px text-[10px] font-bold tracking-wider uppercase text-white dark:bg-zinc-700 dark:text-zinc-100">
                AGENT
              </span>
              <span className="h-1.5 w-1.5 shrink-0 animate-pulse bg-brutal-black dark:bg-zinc-300" />
              <span className="shrink-0 font-sans font-semibold">{t('voice.working')}</span>
              {voice.workingStep && (
                <span className="min-w-0 flex-1 truncate text-neutral-500 dark:text-zinc-400">
                  · {voice.workingStep}
                </span>
              )}
            </>
          )}
        </div>
      )}
      {!failed && (user || assistant || waitingForWords) && (
        <dl
          aria-hidden="true"
          className="space-y-0.5 border-t border-neutral-200/80 px-3 py-1.5 dark:border-zinc-800"
        >
          {(user || waitingForWords) && (
            <div className="flex gap-2">
              <dt className="w-12 shrink-0 font-bold uppercase">{t('voice.transcript.you')}</dt>
              <dd
                className={`line-clamp-2 min-w-0 flex-1 wrap-break-word ${
                  user && user.final && !waitingForWords
                    ? ''
                    : 'text-neutral-500 dark:text-neutral-400'
                }`}
              >
                {waitingForWords ? t('voice.captionsAfterSpeech') : user?.text}
              </dd>
            </div>
          )}
          {assistant && (
            <div className="flex gap-2">
              <dt className="w-12 shrink-0 font-bold uppercase">
                {t('voice.transcript.assistant')}
              </dt>
              <dd
                className={`line-clamp-2 min-w-0 flex-1 wrap-break-word ${
                  assistant.final ? '' : 'text-neutral-500 dark:text-neutral-400'
                }`}
              >
                {assistant.text}
              </dd>
            </div>
          )}
        </dl>
      )}
    </section>
  );
};
