import React, { useEffect, useState } from 'react';
import { CheckIcon, ExclamationTriangleIcon, ShieldCheckIcon } from '@heroicons/react/24/outline';

import { useI18n } from '../../i18n';
import {
  fetchIdentity,
  IdentityUpgradeError,
  upgradeIdentity,
  type IdentityState,
  type UserIdentity,
} from '../../lib/api';
import { isDesktop } from '../../lib/desktop';
import { isImeComposing } from '../../lib/ime';
import { BrutalButton } from '../BrutalButton';
import { SectionCardHeader, SettingsCard } from '../settings/SettingsCard';

const inputClass =
  'w-full border-2 border-brutal-black bg-white px-3 py-2 text-sm focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-brutal-blue dark:bg-zinc-800 dark:text-white';

const PHRASE_WORDS = 24;
const RECHECK_MS = 10_000;

/** Moving the identity to post-quantum signatures, and where it stands once moved. */
export function PostQuantumCard({
  identity,
  onUpgraded,
  onRefreshed,
}: {
  identity: UserIdentity;
  onUpgraded: (state: IdentityState) => void;
  onRefreshed: (state: IdentityState) => void;
}): React.ReactElement | null {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [words, setWords] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const count = words.trim() ? words.trim().split(/\s+/).length : 0;
  const waiting = !identity.post_quantum && (identity.upgrade?.blocked.length ?? 0) > 0;

  // Blocking devices clear once they update and announce their keys, which this page would not otherwise see.
  useEffect(() => {
    if (!waiting) return;
    const timer = window.setInterval(() => {
      fetchIdentity()
        .then(onRefreshed)
        .catch(() => {});
    }, RECHECK_MS);
    return () => window.clearInterval(timer);
  }, [waiting, onRefreshed]);

  if (identity.post_quantum) {
    const classical = identity.devices.filter((d) => d.classical_only).map((d) => d.name);
    return (
      <SettingsCard>
        <SectionCardHeader
          icon={<ShieldCheckIcon className="h-5 w-5 stroke-2" />}
          title={t('identity.pqTitle')}
          description={t('identity.pqDoneDescription')}
        />
        <div className="flex items-start gap-3 text-sm">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center border-2 border-brutal-black bg-brutal-green">
            <CheckIcon className="h-5 w-5 stroke-[2.5]" />
          </span>
          <div className="min-w-0 space-y-1">
            <p className="font-bold">{t('identity.pqDone')}</p>
            {classical.length > 0 && (
              <p className="text-xs text-neutral-600 dark:text-neutral-300">
                {t('identity.pqClassicalAfter', { names: classical.join(', ') })}
              </p>
            )}
          </div>
        </div>
      </SettingsCard>
    );
  }

  const blocked = identity.upgrade?.blocked ?? [];
  const classical = identity.upgrade?.classical ?? [];

  const submit = async (): Promise<void> => {
    setBusy(true);
    setError(null);
    try {
      const state = await upgradeIdentity(words.trim());
      setWords('');
      setOpen(false);
      onUpgraded(state);
    } catch (err) {
      if (err instanceof IdentityUpgradeError && err.status === 409) {
        setError(t('identity.pqBlocked', { names: err.devices.join(', ') }));
        fetchIdentity()
          .then(onRefreshed)
          .catch(() => {});
      } else if (err instanceof IdentityUpgradeError && err.status === 400) {
        setError(t('identity.pqWrongWords'));
      } else {
        setError(t('identity.pqFailed'));
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <SettingsCard>
      <SectionCardHeader
        icon={<ShieldCheckIcon className="h-5 w-5 stroke-2" />}
        title={t('identity.pqTitle')}
        description={t('identity.pqDescription')}
      />
      {blocked.length > 0 ? (
        <div className="flex items-start gap-2 border-2 border-brutal-black bg-[#FFF4E5] p-3 text-sm dark:border-zinc-500 dark:bg-zinc-800">
          <ExclamationTriangleIcon className="mt-0.5 h-4 w-4 shrink-0 stroke-2" />
          <p>{t('identity.pqBlocked', { names: blocked.join(', ') })}</p>
        </div>
      ) : !isDesktop() ? (
        <p className="text-xs text-neutral-600 dark:text-neutral-300">
          {t('identity.desktopOnly')}
        </p>
      ) : open ? (
        <form
          className="space-y-3"
          onSubmit={(event) => {
            event.preventDefault();
            if (count === PHRASE_WORDS && !busy) void submit();
          }}
        >
          <p className="text-sm">{t('identity.pqPhraseIntro')}</p>
          <textarea
            value={words}
            onChange={(event) => setWords(event.target.value)}
            onKeyDown={(event) => {
              if (isImeComposing(event)) return;
              if (event.key === 'Escape') setOpen(false);
            }}
            placeholder={t('identity.restorePlaceholder')}
            aria-label={t('identity.restorePhrase')}
            rows={3}
            className={`${inputClass} font-mono`}
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
            autoFocus
          />
          {classical.length > 0 && (
            <p className="text-xs text-neutral-600 dark:text-neutral-300">
              {t('identity.pqClassicalBefore', { names: classical.join(', ') })}
            </p>
          )}
          <div className="flex flex-wrap items-center gap-2">
            <BrutalButton
              type="submit"
              variant="primary"
              size="sm"
              disabled={busy || count !== PHRASE_WORDS}
            >
              {busy ? t('identity.pqUpgrading') : t('identity.pqUpgrade')}
            </BrutalButton>
            <BrutalButton
              type="button"
              size="sm"
              surface="flat"
              disabled={busy}
              onClick={() => {
                setOpen(false);
                setWords('');
                setError(null);
              }}
            >
              {t('identity.securityKeyCancel')}
            </BrutalButton>
            <span
              className={`ml-auto text-xs tabular-nums ${
                count === PHRASE_WORDS ? 'font-bold' : 'text-neutral-600 dark:text-neutral-300'
              }`}
            >
              {t('identity.securityKeyWordCount', { count, total: PHRASE_WORDS })}
            </span>
          </div>
          {error && <p className="text-xs font-bold text-brutal-red">{error}</p>}
        </form>
      ) : (
        <BrutalButton size="sm" variant="primary" onClick={() => setOpen(true)}>
          {t('identity.pqStart')}
        </BrutalButton>
      )}
    </SettingsCard>
  );
}
