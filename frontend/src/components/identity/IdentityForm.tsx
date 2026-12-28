import React, { useEffect, useState } from 'react';

import { useI18n } from '../../i18n';
import { createIdentity, fetchSecurityKeys, type IdentityState } from '../../lib/api';
import { BrutalButton } from '../BrutalButton';
import { EnoxianJoinOffer } from './EnoxianJoinOffer';
import { SecurityKeyRestore } from './SecurityKeyRestore';

const inputClass =
  'w-full border border-neutral-300 bg-white px-3 py-2 text-sm focus:border-neutral-500 focus:outline-hidden dark:border-zinc-600 dark:bg-zinc-800 dark:text-white dark:focus:border-zinc-400';

type IdentityFormMode = 'create' | 'phrase' | 'key';

/**
 * Creates an identity on this computer, or restores one from its phrase or a
 * security key. Without `only` the user can switch between the three here;
 * with it the caller has already asked, and leaves through `onBack`.
 */
export function IdentityForm({
  suggestedDeviceName,
  only,
  onCreated,
  onJoinInstead,
  onBack,
  backLabel,
}: {
  suggestedDeviceName?: string;
  only?: IdentityFormMode;
  /** `phrase` is set for a new identity: it has to be shown now or never. */
  onCreated: (state: IdentityState, phrase: string | null) => void;
  onJoinInstead: () => void;
  onBack?: () => void;
  backLabel?: string;
}): React.ReactElement {
  const { t } = useI18n();
  const [name, setName] = useState('');
  // null until edited, so the suggestion fills in once the state loads.
  const [editedDeviceName, setDeviceName] = useState<string | null>(null);
  const deviceName = editedDeviceName ?? suggestedDeviceName ?? '';
  const [restoring, setRestoring] = useState(only === 'phrase');
  const [words, setWords] = useState('');
  const [withKey, setWithKey] = useState(only === 'key');
  const [keysAvailable, setKeysAvailable] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (only) return;
    fetchSecurityKeys()
      .then((result) => setKeysAvailable(result.available))
      .catch(() => setKeysAvailable(false));
  }, [only]);

  const submit = async (): Promise<void> => {
    setBusy(true);
    setError(null);
    try {
      const { phrase, ...state } = await createIdentity(
        name.trim(),
        deviceName.trim(),
        restoring ? words.trim() : undefined
      );
      onCreated(state, phrase);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      {(!only || only === 'create') && (
        <EnoxianJoinOffer deviceName={deviceName} onJoined={(state) => onCreated(state, null)} />
      )}
      <form
        className="space-y-3"
        onSubmit={(event) => {
          event.preventDefault();
          if (name.trim() && !withKey) void submit();
        }}
      >
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block space-y-1">
            <span className="text-xs font-bold uppercase">{t('identity.name')}</span>
            <input
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder={t('identity.namePlaceholder')}
              maxLength={64}
              className={inputClass}
            />
          </label>
          <label className="block space-y-1">
            <span className="text-xs font-bold uppercase">{t('identity.deviceName')}</span>
            <input
              value={deviceName}
              onChange={(event) => setDeviceName(event.target.value)}
              placeholder={t('identity.deviceNamePlaceholder')}
              maxLength={64}
              className={inputClass}
            />
          </label>
        </div>
        {(restoring || withKey) && (
          <div className="flex flex-wrap items-start gap-2 border border-amber-300 bg-amber-50 p-3 text-xs text-amber-950 dark:border-amber-500/40 dark:bg-amber-950/30 dark:text-amber-100">
            <p className="min-w-0 flex-1">{t('identity.restoreOtherDevices')}</p>
            <BrutalButton type="button" size="sm" surface="flat" onClick={onJoinInstead}>
              {t('identity.joinToggle')}
            </BrutalButton>
          </div>
        )}
        {restoring && (
          <label className="block space-y-1">
            <span className="text-xs font-bold uppercase">{t('identity.restorePhrase')}</span>
            <textarea
              value={words}
              onChange={(event) => setWords(event.target.value)}
              placeholder={t('identity.restorePlaceholder')}
              rows={3}
              className={`${inputClass} font-mono`}
              autoComplete="off"
              autoCapitalize="none"
              spellCheck={false}
            />
            <span className="block text-[11px] text-neutral-600 dark:text-neutral-300">
              {t('identity.restoreHint')}
            </span>
          </label>
        )}
        {withKey && (
          <SecurityKeyRestore
            name={name}
            deviceName={deviceName}
            onRestored={(state) => onCreated(state, null)}
            onCancel={onBack ?? (() => setWithKey(false))}
            cancelLabel={onBack && t('identity.joinBack')}
          />
        )}
        <div className={`flex flex-wrap items-center gap-2 ${withKey ? 'hidden' : ''}`}>
          <BrutalButton
            type="submit"
            variant="primary"
            size="sm"
            disabled={busy || !name.trim() || (restoring && !words.trim())}
          >
            {busy
              ? t('identity.creating')
              : restoring
                ? t('identity.restore')
                : t('identity.create')}
          </BrutalButton>
          {onBack && (
            <BrutalButton type="button" size="sm" surface="flat" disabled={busy} onClick={onBack}>
              {backLabel ?? t('identity.joinBack')}
            </BrutalButton>
          )}
          {!only && (
            <>
              <BrutalButton
                type="button"
                size="sm"
                surface="flat"
                onClick={() => {
                  setRestoring((value) => !value);
                  setWords('');
                  setError(null);
                }}
              >
                {restoring ? t('identity.restoreCancel') : t('identity.restoreToggle')}
              </BrutalButton>
              {keysAvailable && !restoring && (
                <BrutalButton
                  type="button"
                  size="sm"
                  surface="flat"
                  onClick={() => {
                    setWithKey(true);
                    setError(null);
                  }}
                >
                  {t('identity.securityKeyRestoreToggle')}
                </BrutalButton>
              )}
              {!restoring && (
                <BrutalButton type="button" size="sm" surface="flat" onClick={onJoinInstead}>
                  {t('identity.joinToggle')}
                </BrutalButton>
              )}
            </>
          )}
        </div>
        {error && !withKey && <p className="text-xs font-bold text-brutal-red">{error}</p>}
      </form>
    </>
  );
}
