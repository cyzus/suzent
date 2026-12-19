import React, { useState } from 'react';
import { XMarkIcon } from '@heroicons/react/24/outline';
import { BrutalIconButton } from '../BrutalButton';
import { useI18n } from '../../i18n';
import { isImeComposing } from '../../lib/ime';
import { acceleratorFromKeyPress, acceleratorKeycaps } from '../../lib/accelerator';
import { detectDesktopPlatform } from '../../lib/titleBarPlatform';

const isMac =
  typeof navigator !== 'undefined' &&
  detectDesktopPlatform(navigator.userAgent, navigator.platform) === 'macos';

function Keycaps({ parts }: { parts: string[] }): React.ReactElement {
  return (
    <span className="inline-flex flex-wrap items-center gap-1">
      {acceleratorKeycaps(parts, isMac).map((cap, index) => (
        <kbd
          key={index}
          className="inline-flex h-6 min-w-6 items-center justify-center border border-neutral-300 bg-neutral-100 px-1.5 font-sans text-xs font-bold leading-none dark:border-zinc-600 dark:bg-zinc-700"
        >
          {cap}
        </kbd>
      ))}
    </span>
  );
}

/** Click, then press a key combination to set a global shortcut. */
export function ShortcutRecorder({
  value,
  onChange,
  labelledBy,
  className = '',
}: {
  value: string;
  onChange: (accelerator: string) => void;
  labelledBy?: string;
  className?: string;
}): React.ReactElement {
  const { t } = useI18n();
  const [recording, setRecording] = useState(false);
  const [held, setHeld] = useState<string[]>([]);
  const [problem, setProblem] = useState<string | null>(null);

  const stop = () => {
    setRecording(false);
    setHeld([]);
  };

  const onKeyDown = (event: React.KeyboardEvent<HTMLButtonElement>) => {
    if (!recording || isImeComposing(event)) return;
    event.preventDefault();
    event.stopPropagation();
    const plain = !event.ctrlKey && !event.metaKey && !event.altKey && !event.shiftKey;
    if (event.key === 'Escape' && plain) {
      stop();
      return;
    }
    const result = acceleratorFromKeyPress(event, isMac);
    switch (result.kind) {
      case 'partial':
        setHeld(result.modifiers);
        return;
      case 'needs_modifier':
        setProblem('voice.shortcut.needsModifier');
        return;
      case 'unsupported':
        setProblem('voice.shortcut.unsupported');
        return;
      case 'done':
        setProblem(null);
        stop();
        if (result.accelerator !== value) onChange(result.accelerator);
    }
  };

  const onKeyUp = (event: React.KeyboardEvent<HTMLButtonElement>) => {
    if (!recording) return;
    const result = acceleratorFromKeyPress(event, isMac);
    if (result.kind === 'partial') setHeld(result.modifiers);
  };

  return (
    <div className={`space-y-1 ${className}`}>
      <div className="flex items-center gap-1.5">
        <button
          type="button"
          aria-labelledby={labelledBy}
          aria-pressed={recording}
          onClick={() => {
            setProblem(null);
            setRecording(true);
          }}
          onKeyDown={onKeyDown}
          onKeyUp={onKeyUp}
          onBlur={stop}
          className={`flex min-h-[38px] flex-1 items-center border bg-white px-3 py-1.5 text-left text-sm font-normal transition-colors focus:outline-none focus-visible:outline-none dark:bg-zinc-800 ${
            recording
              ? 'border-neutral-900 bg-neutral-50 dark:border-zinc-200 dark:bg-zinc-700/60'
              : 'border-neutral-300 hover:border-neutral-400 hover:bg-neutral-50 focus-visible:border-neutral-500 dark:border-zinc-600 dark:hover:border-zinc-500 dark:hover:bg-zinc-700 dark:focus-visible:border-zinc-400'
          }`}
        >
          {recording ? (
            held.length ? (
              <span className="inline-flex items-center gap-1">
                <Keycaps parts={held} />
                <span className="text-neutral-500">+ …</span>
              </span>
            ) : (
              <span className="text-xs text-neutral-900 dark:text-zinc-100">
                {t('voice.shortcut.pressKeys')}
              </span>
            )
          ) : value ? (
            <Keycaps parts={value.split('+')} />
          ) : (
            <span className="text-xs text-neutral-500 dark:text-zinc-400">
              {t('voice.shortcut.none')}
            </span>
          )}
        </button>
        {value && !recording && (
          <BrutalIconButton
            variant="default"
            onClick={() => onChange('')}
            label={t('voice.shortcut.clear')}
            className="h-[38px]! w-[38px]! text-neutral-500 hover:text-neutral-900 dark:text-zinc-400 dark:hover:text-white"
          >
            <XMarkIcon className="h-4 w-4" aria-hidden="true" />
          </BrutalIconButton>
        )}
      </div>
      {problem && (
        <p role="status" className="text-xs text-brutal-red">
          {t(problem)}
        </p>
      )}
    </div>
  );
}
