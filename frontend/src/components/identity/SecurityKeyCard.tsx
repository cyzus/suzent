import React, { useCallback, useEffect, useState } from 'react';
import { KeyIcon } from '@heroicons/react/24/outline';

import { useI18n } from '../../i18n';
import { fetchSecurityKeys, writeSecurityKey, type SecurityKeyInfo } from '../../lib/api';
import { BrutalButton } from '../BrutalButton';
import { SectionCardHeader, SettingsCard } from '../settings/SettingsCard';
import { securityKeyMessage } from './securityKeyMessage';

const inputClass =
  'w-full border-2 border-brutal-black bg-white px-3 py-2 text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-brutal-blue dark:bg-zinc-800 dark:text-white';

function WriteForm({
  card,
  onDone,
  onCancel,
}: {
  card: SecurityKeyInfo;
  onDone: () => void;
  onCancel: () => void;
}): React.ReactElement {
  const { t } = useI18n();
  const [words, setWords] = useState('');
  const [adminPin, setAdminPin] = useState('');
  const [overwrite, setOverwrite] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (): Promise<void> => {
    setBusy(true);
    setError(null);
    try {
      await writeSecurityKey(words.trim(), adminPin, overwrite, card.serial);
      setWords('');
      setAdminPin('');
      onDone();
    } catch (err) {
      setError(securityKeyMessage(t, err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault();
        if (words.trim() && adminPin) void submit();
      }}
    >
      <p className="text-sm">{t('identity.securityKeyWriteIntro')}</p>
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
      </label>
      <label className="block space-y-1">
        <span className="text-xs font-bold uppercase">{t('identity.securityKeyAdminPin')}</span>
        <input
          type="password"
          value={adminPin}
          onChange={(event) => setAdminPin(event.target.value)}
          autoComplete="off"
          className={`${inputClass} block sm:max-w-xs`}
        />
        <span className="block text-[11px] text-neutral-600 dark:text-neutral-300">
          {t('identity.securityKeyAdminPinHint')}
        </span>
      </label>
      {card.holds === 'other' && (
        <label className="flex items-start gap-2 text-sm">
          <input
            type="checkbox"
            checked={overwrite}
            onChange={(event) => setOverwrite(event.target.checked)}
            className="mt-0.5 h-4 w-4 border-2 border-brutal-black accent-brutal-red"
          />
          <span>{t('identity.securityKeyOverwrite')}</span>
        </label>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <BrutalButton
          type="submit"
          variant="primary"
          size="sm"
          disabled={busy || !words.trim() || !adminPin || (card.holds === 'other' && !overwrite)}
        >
          {busy ? t('identity.securityKeyWriting') : t('identity.securityKeyWrite')}
        </BrutalButton>
        <BrutalButton type="button" size="sm" surface="flat" onClick={onCancel}>
          {t('identity.securityKeyCancel')}
        </BrutalButton>
      </div>
      {error && <p className="text-xs font-bold text-brutal-red">{error}</p>}
    </form>
  );
}

/** Settings → Identity: YubiKeys that hold, or can hold, this identity. */
export function SecurityKeyCard(): React.ReactElement {
  const { t } = useI18n();
  const [available, setAvailable] = useState<boolean | null>(null);
  const [cards, setCards] = useState<SecurityKeyInfo[]>([]);
  const [loading, setLoading] = useState(false);
  const [writing, setWriting] = useState<SecurityKeyInfo | null>(null);
  const [written, setWritten] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (): Promise<void> => {
    setLoading(true);
    setError(null);
    try {
      const result = await fetchSecurityKeys();
      setAvailable(result.available);
      setCards(result.keys);
    } catch (err) {
      setError(securityKeyMessage(t, err));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <SettingsCard>
      <SectionCardHeader
        icon={<KeyIcon className="h-5 w-5 stroke-2" />}
        title={t('identity.securityKeyTitle')}
        description={t('identity.securityKeyDescription')}
        actions={
          available && !writing ? (
            <BrutalButton size="sm" surface="flat" disabled={loading} onClick={() => void load()}>
              {t('identity.securityKeyRefresh')}
            </BrutalButton>
          ) : undefined
        }
      />
      {available === false && (
        <p className="text-sm text-neutral-600 dark:text-neutral-300">
          {t('identity.securityKeyUnavailable')}
        </p>
      )}
      {writing ? (
        <WriteForm
          card={writing}
          onCancel={() => setWriting(null)}
          onDone={() => {
            setWriting(null);
            setWritten(true);
            void load();
          }}
        />
      ) : (
        available && (
          <div className="space-y-2">
            {cards.length === 0 && !loading && (
              <p className="text-sm text-neutral-600 dark:text-neutral-300">
                {t('identity.securityKeyNone')}
              </p>
            )}
            {cards.map((card) => (
              <div
                key={card.serial ?? 'key'}
                className="flex flex-wrap items-center gap-3 border-2 border-brutal-black p-3 dark:border-zinc-500"
              >
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-bold">
                    {t('identity.securityKeyLabel', {
                      serial: String(card.serial ?? ''),
                      version: card.version,
                    })}
                  </p>
                  <p className="text-xs text-neutral-600 dark:text-neutral-300">
                    {card.supported
                      ? t(`identity.securityKeyHolds_${card.holds}`)
                      : t('identity.securityKeyUnsupported')}
                  </p>
                </div>
                {card.supported && card.holds !== 'this' && (
                  <BrutalButton
                    size="sm"
                    surface="flat"
                    onClick={() => {
                      setWritten(false);
                      setWriting(card);
                    }}
                  >
                    {t('identity.securityKeyWrite')}
                  </BrutalButton>
                )}
              </div>
            ))}
            {written && <p className="text-xs font-bold">{t('identity.securityKeyWritten')}</p>}
          </div>
        )
      )}
      {error && <p className="text-xs font-bold text-brutal-red">{error}</p>}
    </SettingsCard>
  );
}
