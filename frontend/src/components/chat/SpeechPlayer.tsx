import React, { useEffect, useState, useSyncExternalStore } from 'react';
import { useI18n } from '../../i18n';
import { createSpeechJob, speechId, speechQueue } from '../../lib/speechPlayback';

export function useSystemVoices(): SpeechSynthesisVoice[] {
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  useEffect(() => {
    if (!('speechSynthesis' in window)) return;
    const update = () =>
      setVoices(window.speechSynthesis.getVoices().filter((voice) => voice.localService));
    update();
    window.speechSynthesis.addEventListener('voiceschanged', update);
    return () => window.speechSynthesis.removeEventListener('voiceschanged', update);
  }, []);
  return voices;
}

export function SpeechPlayer({
  metadata,
  src,
}: {
  metadata: Record<string, unknown>;
  src?: string;
}): React.ReactElement {
  const { t } = useI18n();
  const voices = useSystemVoices();
  const id = speechId(metadata, src);
  const state = useSyncExternalStore(
    speechQueue.subscribe,
    () => speechQueue.state(id),
    () => 'idle'
  );
  const busy = state === 'playing' || state === 'queued';
  const unavailable = !src && !voices.length;
  const label = busy
    ? t(state === 'queued' ? 'speech.queued' : 'speech.playing')
    : t('speech.clip');
  return (
    <div className="w-fit max-w-full">
      <button
        type="button"
        aria-label={t(busy ? 'speech.stop' : 'speech.play')}
        disabled={unavailable}
        onClick={() => {
          if (busy) {
            speechQueue.stop(id);
          } else {
            const job = createSpeechJob(metadata, src);
            speechQueue.enqueue({ ...job, id });
          }
        }}
        className={`inline-flex h-8 max-w-full items-center gap-2 rounded-sm px-1 text-xs transition-colors focus:outline-hidden focus-visible:ring-2 focus-visible:ring-brutal-blue focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50 ${
          busy
            ? 'text-neutral-900 dark:text-zinc-100'
            : 'text-neutral-500 hover:text-neutral-900 dark:text-zinc-400 dark:hover:text-zinc-100'
        }`}
      >
        <span aria-hidden="true" className="flex h-3.5 w-3.5 shrink-0 items-center justify-center">
          {busy ? (
            <svg viewBox="0 0 12 12" className="h-2.5 w-2.5 fill-current">
              <rect x="2" y="2" width="8" height="8" rx="1" />
            </svg>
          ) : (
            <svg viewBox="0 0 12 12" className="h-3 w-3 fill-current">
              <path d="M3 2.1v7.8L9.6 6 3 2.1z" />
            </svg>
          )}
        </span>
        <span
          aria-hidden="true"
          className={`flex h-3.5 items-center justify-center gap-0.5 ${state === 'playing' ? 'speech-wave-playing' : ''}`}
        >
          {[4, 9, 6, 12, 7, 10, 5].map((height, index) => (
            <span
              key={`${index}-${height}`}
              className={`w-[1.5px] rounded-full bg-current ${state === 'playing' ? '' : 'opacity-60'}`}
              style={{ height: `${height}px`, animationDelay: `${index * 70}ms` }}
            />
          ))}
        </span>
        <span role="status" className="font-mono text-xs leading-none">
          {label}
        </span>
      </button>
      {unavailable && (
        <p role="status" className="text-xs text-neutral-500 dark:text-neutral-400">
          {t('speech.unavailable')}
        </p>
      )}
      {state === 'blocked' && (
        <p role="alert" className="text-xs text-brutal-red">
          {t('speech.playbackBlocked')}
        </p>
      )}
    </div>
  );
}
