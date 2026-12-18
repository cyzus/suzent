import React from 'react';
import { CheckIcon, XMarkIcon } from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import type { Dictation } from '../../hooks/useDictation';
import { MicMeter } from './VoiceBar';

type DictationBarProps = {
  dictation: Pick<Dictation, 'status' | 'startedAt' | 'micLevel' | 'finish' | 'cancel'> & {
    liveText?: string;
  };
};

function formatElapsed(ms: number): string {
  const seconds = Math.max(0, Math.floor(ms / 1000));
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
}

const Elapsed: React.FC<{ since: number }> = ({ since }) => {
  const [now, setNow] = React.useState(() => Date.now());
  React.useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(timer);
  }, []);
  return (
    <span className="font-mono tabular-nums text-neutral-500">{formatElapsed(now - since)}</span>
  );
};

/** Strip above the composer text while dictating: the words land in the box, not a call. */
export const DictationBar: React.FC<DictationBarProps> = ({ dictation }) => {
  const { t } = useI18n();
  if (dictation.status === 'idle') return null;
  const recording = dictation.status === 'recording';
  const liveText = dictation.liveText?.trim() ?? '';
  return (
    <section
      aria-label={t('voice.dictation.button')}
      data-testid="dictation-bar"
      className="-mx-1.5 -mt-1.5 mb-1 border-b border-neutral-200 bg-neutral-50/40 px-3 py-1.5 text-xs text-brutal-black dark:border-zinc-800 dark:bg-zinc-900/50 dark:text-zinc-100"
    >
      <div className="flex items-center gap-2">
        <span
          aria-hidden
          className={`h-2 w-2 shrink-0 bg-brutal-red ${recording ? 'animate-pulse' : 'opacity-40'}`}
        />
        <strong className="shrink-0 tracking-wider uppercase" role="status" aria-live="polite">
          {recording ? t('voice.dictation.recording') : t('voice.dictation.transcribing')}
        </strong>
        {recording && <MicMeter level={dictation.micLevel} />}
        {recording && dictation.startedAt !== null && <Elapsed since={dictation.startedAt} />}
        <span className="min-w-0 flex-1 truncate text-neutral-500 dark:text-zinc-400">
          {recording && !liveText ? t('voice.dictation.hint') : ''}
        </span>
        <button
          type="button"
          onClick={dictation.cancel}
          aria-label={t('voice.dictation.cancel')}
          title={t('voice.dictation.cancel')}
          className="flex h-6 w-6 shrink-0 items-center justify-center text-neutral-500 transition-colors hover:text-brutal-black dark:text-zinc-400 dark:hover:text-zinc-100"
        >
          <XMarkIcon className="h-4 w-4" />
        </button>
        {recording && (
          <button
            type="button"
            onClick={() => void dictation.finish()}
            aria-label={t('voice.dictation.done')}
            title={t('voice.dictation.done')}
            className="flex h-6 shrink-0 items-center gap-1 rounded-[2px] border border-brutal-black bg-white px-2 text-[11px] leading-none font-bold uppercase text-brutal-black transition-colors hover:bg-neutral-100 dark:border-zinc-500 dark:bg-zinc-800 dark:text-zinc-100 dark:hover:bg-zinc-700"
          >
            <CheckIcon className="h-3.5 w-3.5 stroke-[2.5]" aria-hidden="true" />
            {t('voice.dictation.done')}
          </button>
        )}
      </div>
      {liveText && (
        // Reversed column keeps the newest words in view as the text grows.
        <div className="mt-1 flex max-h-[4.5rem] flex-col-reverse overflow-y-auto">
          <p
            data-testid="dictation-live-text"
            className="text-sm leading-snug whitespace-pre-wrap text-neutral-600 dark:text-zinc-300"
          >
            {liveText}
          </p>
        </div>
      )}
    </section>
  );
};
