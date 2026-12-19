import React, { useState } from 'react';
import { XMarkIcon } from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { isImeComposing } from '../../lib/ime';

export const MAX_WAKE_PHRASES = 8;

const normalize = (phrase: string) => phrase.trim().replace(/\s+/g, ' ');

/** Phrases as removable chips, with an inline box that adds one on Enter. */
export function WakePhraseEditor({
  value,
  onChange,
  labelledBy,
  invalidWords = [],
}: {
  value: string[];
  onChange: (phrases: string[]) => void;
  labelledBy?: string;
  invalidWords?: string[];
}): React.ReactElement {
  const { t } = useI18n();
  const [draft, setDraft] = useState('');
  const phrases = value.filter((phrase) => phrase.trim());
  const full = phrases.length >= MAX_WAKE_PHRASES;
  const flagged = invalidWords.map((word) => word.toLowerCase());

  const commit = () => {
    const phrase = normalize(draft);
    setDraft('');
    if (!phrase || full) return;
    if (phrases.some((existing) => existing.toLowerCase() === phrase.toLowerCase())) return;
    onChange([...phrases, phrase]);
  };

  const remove = (index: number) => onChange(phrases.filter((_, i) => i !== index));

  const onKeyDown = (event: React.KeyboardEvent<HTMLInputElement>) => {
    if (isImeComposing(event)) return;
    if (event.key === 'Enter') {
      event.preventDefault();
      commit();
    } else if (event.key === 'Backspace' && !draft && phrases.length) {
      remove(phrases.length - 1);
    }
  };

  return (
    <div
      role="group"
      aria-labelledby={labelledBy}
      className="mt-1.5 flex min-h-[38px] flex-wrap items-center gap-1.5 border border-neutral-300 bg-white px-2 py-1 focus-within:border-neutral-500 dark:border-zinc-600 dark:bg-zinc-800 dark:focus-within:border-zinc-400"
    >
      {phrases.map((phrase, index) => {
        const bad = flagged.some((word) => phrase.toLowerCase().split(' ').includes(word));
        return (
          <span
            key={phrase}
            className={`inline-flex items-center gap-1 border py-0.5 pl-2 pr-1 text-xs font-medium ${
              bad
                ? 'border-red-300 bg-red-50 text-red-800 dark:border-red-500/40 dark:bg-red-950/30 dark:text-red-200'
                : 'border-neutral-200 bg-neutral-100 text-neutral-800 dark:border-zinc-600 dark:bg-zinc-700/80 dark:text-zinc-100'
            }`}
          >
            {phrase}
            <button
              type="button"
              onClick={() => remove(index)}
              aria-label={t('voice.wake.removePhrase', { phrase })}
              className="p-0.5 text-neutral-500 hover:bg-neutral-200 hover:text-neutral-900 dark:text-zinc-400 dark:hover:bg-zinc-600 dark:hover:text-white"
            >
              <XMarkIcon className="h-3 w-3" aria-hidden="true" />
            </button>
          </span>
        );
      })}
      {!full && (
        <input
          aria-labelledby={labelledBy}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={onKeyDown}
          onBlur={commit}
          placeholder={phrases.length ? t('voice.wake.addPhrase') : t('voice.wake.firstPhrase')}
          className="min-w-28 flex-1 bg-transparent px-1 py-1 text-sm font-normal placeholder:text-neutral-400 focus:outline-hidden dark:placeholder:text-zinc-500"
        />
      )}
    </div>
  );
}
