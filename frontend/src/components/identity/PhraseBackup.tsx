import React, { useMemo, useState } from 'react';

import { useI18n } from '../../i18n';
import { BrutalButton } from '../BrutalButton';

const CHECK_COUNT = 3;
const inputClass =
  'w-full border border-neutral-300 bg-white px-3 py-2 text-sm focus:border-neutral-500 focus:outline-hidden dark:border-zinc-600 dark:bg-zinc-800 dark:text-white dark:focus:border-zinc-400';

const CLIPBOARD_CLEAR_MS = 30_000;

function PhraseGrid({ phrase }: { phrase: string }): React.ReactElement {
  const { t } = useI18n();
  const [copied, setCopied] = useState(false);

  const copy = async (): Promise<void> => {
    await navigator.clipboard?.writeText(phrase);
    setCopied(true);
    // Clipboard history and sync can carry the words further than intended.
    window.setTimeout(async () => {
      setCopied(false);
      try {
        if ((await navigator.clipboard.readText()) === phrase) {
          await navigator.clipboard.writeText('');
        }
      } catch {
        /* Reading the clipboard can be refused; leave it as it is. */
      }
    }, CLIPBOARD_CLEAR_MS);
  };

  return (
    <div className="space-y-2">
      <ol className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {phrase.split(' ').map((word, index) => (
          <li
            key={index}
            className="flex items-baseline gap-2 border border-neutral-200 bg-white px-2 py-1.5 font-mono text-sm dark:border-zinc-700 dark:bg-zinc-800"
          >
            <span className="w-5 select-none text-right text-[11px] text-neutral-500">
              {index + 1}
            </span>
            <span className="font-bold">{word}</span>
          </li>
        ))}
      </ol>
      <div className="flex flex-wrap items-center gap-2">
        <BrutalButton type="button" size="sm" surface="flat" onClick={() => void copy()}>
          {copied ? t('identity.copied') : t('identity.copyPhrase')}
        </BrutalButton>
        <span className="text-[11px] text-neutral-600 dark:text-neutral-300">
          {copied ? t('identity.copiedHint') : t('identity.copyHint')}
        </span>
      </div>
    </div>
  );
}

function pickPositions(): number[] {
  const positions = new Set<number>();
  while (positions.size < CHECK_COUNT) positions.add(Math.floor(Math.random() * 24));
  return [...positions].sort((a, b) => a - b);
}

/** Shows a new phrase, then asks for a few of its words back. */
export function PhraseBackup({
  phrase,
  onDone,
}: {
  phrase: string;
  onDone: () => void;
}): React.ReactElement {
  const { t } = useI18n();
  const words = useMemo(() => phrase.split(' '), [phrase]);
  const [checking, setChecking] = useState(false);
  const [positions, setPositions] = useState<number[]>(pickPositions);
  const [answers, setAnswers] = useState<string[]>(() => Array(CHECK_COUNT).fill(''));
  const [wrong, setWrong] = useState(false);

  const check = (): void => {
    const ok = positions.every((p, i) => answers[i].trim().toLowerCase() === words[p]);
    if (ok) {
      onDone();
      return;
    }
    setWrong(true);
  };

  if (!checking) {
    return (
      <div className="space-y-3">
        <p className="text-sm text-neutral-700 dark:text-neutral-300">
          {t('identity.backupIntro')}
        </p>
        <PhraseGrid phrase={phrase} />
        <p className="text-xs font-bold text-brutal-red">{t('identity.backupWarning')}</p>
        <BrutalButton variant="primary" size="sm" onClick={() => setChecking(true)}>
          {t('identity.backupWritten')}
        </BrutalButton>
      </div>
    );
  }

  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault();
        check();
      }}
    >
      <p className="text-sm text-neutral-700 dark:text-neutral-300">{t('identity.checkIntro')}</p>
      <div className="grid gap-2 sm:grid-cols-3">
        {positions.map((position, i) => (
          <label key={position} className="block space-y-1">
            <span className="text-xs font-bold uppercase">
              {t('identity.checkWord', { n: position + 1 })}
            </span>
            <input
              value={answers[i]}
              onChange={(event) => {
                setWrong(false);
                setAnswers((current) => current.map((a, j) => (j === i ? event.target.value : a)));
              }}
              className={`${inputClass} font-mono`}
              autoComplete="off"
              autoCapitalize="none"
              spellCheck={false}
            />
          </label>
        ))}
      </div>
      {wrong && <p className="text-xs font-bold text-brutal-red">{t('identity.checkWrong')}</p>}
      <div className="flex flex-wrap gap-2">
        <BrutalButton type="submit" variant="primary" size="sm">
          {t('identity.checkConfirm')}
        </BrutalButton>
        <BrutalButton
          type="button"
          size="sm"
          surface="flat"
          onClick={() => {
            setChecking(false);
            setWrong(false);
            setPositions(pickPositions());
            setAnswers(Array(CHECK_COUNT).fill(''));
          }}
        >
          {t('identity.checkBack')}
        </BrutalButton>
      </div>
    </form>
  );
}
