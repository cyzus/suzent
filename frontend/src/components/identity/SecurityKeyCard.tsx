import React, { useRef, useState } from 'react';
import { CheckIcon, ExclamationTriangleIcon, KeyIcon } from '@heroicons/react/24/outline';

import { useI18n } from '../../i18n';
import { SecurityKeyError, writeSecurityKey, type SecurityKeyInfo } from '../../lib/api';
import { BrutalButton } from '../BrutalButton';
import { SectionCardHeader, SettingsCard } from '../settings/SettingsCard';
import { securityKeyMessage } from './securityKeyMessage';
import { useSecurityKeys } from './useSecurityKeys';
import { isImeComposing } from '../../lib/ime';
import { OtpFilter } from './yubikeyOtp';

const inputClass =
  'w-full border-2 border-brutal-black bg-white px-3 py-2 text-sm focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-brutal-blue dark:bg-zinc-800 dark:text-white';

const PHRASE_WORDS = 24;

/** One plugged-in YubiKey: a stamp that turns green once it holds the identity. */
export function SecurityKeyRow({
  card,
  status,
  action,
}: {
  card: SecurityKeyInfo;
  status?: string;
  action?: React.ReactNode;
}): React.ReactElement {
  const { t } = useI18n();
  const holdsThis = card.supported && card.holds === 'this';
  return (
    <div className="flex flex-wrap items-center gap-3 border-2 border-brutal-black p-3 dark:border-zinc-500">
      <span
        className={`flex h-9 w-9 shrink-0 items-center justify-center border-2 border-brutal-black ${
          holdsThis ? 'bg-brutal-green' : 'bg-white dark:bg-zinc-800'
        }`}
      >
        {holdsThis ? (
          <CheckIcon className="h-5 w-5 stroke-[2.5]" />
        ) : (
          <KeyIcon className="h-5 w-5 stroke-2" />
        )}
      </span>
      <div className="min-w-0 flex-1">
        <p className="text-sm font-bold">
          {t('identity.securityKeyLabel', {
            serial: String(card.serial ?? ''),
            version: card.version,
          })}
        </p>
        <p className="text-xs text-neutral-600 dark:text-neutral-300">
          {status ??
            (card.supported
              ? t(`identity.securityKeyHolds_${card.holds}`)
              : t('identity.securityKeyUnsupported'))}
        </p>
      </div>
      {action}
    </div>
  );
}

function Steps({ step }: { step: 1 | 2 }): React.ReactElement {
  const { t } = useI18n();
  const labels = [t('identity.securityKeyStepPhrase'), t('identity.securityKeyStepPin')];
  return (
    <ol className="flex gap-3 text-xs font-bold">
      {labels.map((label, index) => (
        <li
          key={label}
          className={`flex-1 border-t-[3px] pt-1.5 ${
            index + 1 <= step
              ? 'border-brutal-black dark:border-white'
              : 'border-neutral-300 text-neutral-400 dark:border-zinc-600'
          }`}
        >
          {index + 1}. {label}
        </li>
      ))}
    </ol>
  );
}

function WriteFlow({
  card,
  onDone,
  onCancel,
  onBusy,
}: {
  card: SecurityKeyInfo;
  onDone: () => void;
  onCancel: () => void;
  onBusy: (busy: boolean) => void;
}): React.ReactElement {
  const { t } = useI18n();
  const [step, setStep] = useState<1 | 2>(1);
  const [words, setWords] = useState('');
  const [adminPin, setAdminPin] = useState('');
  const otp = useRef(new OtpFilter());
  const [overwrite, setOverwrite] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const count = words.trim() ? words.trim().split(/\s+/).length : 0;
  const occupied = card.holds === 'other';

  const submit = async (): Promise<void> => {
    setBusy(true);
    onBusy(true);
    setError(null);
    try {
      await writeSecurityKey(words.trim(), adminPin, overwrite, card.serial);
      setWords('');
      setAdminPin('');
      onDone();
    } catch (err) {
      setError(securityKeyMessage(t, err));
      const badWords = !(err instanceof SecurityKeyError) || err.code === 'not_this_identity';
      if (badWords) setStep(1);
    } finally {
      setBusy(false);
      onBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <Steps step={step} />
      {step === 1 ? (
        <form
          className="space-y-3"
          onSubmit={(event) => {
            event.preventDefault();
            if (count === PHRASE_WORDS) {
              setError(null);
              setStep(2);
            }
          }}
        >
          <p className="text-sm">{t('identity.securityKeyWriteIntro')}</p>
          <textarea
            value={words}
            onChange={(event) => setWords(event.target.value)}
            placeholder={t('identity.restorePlaceholder')}
            aria-label={t('identity.restorePhrase')}
            rows={3}
            className={`${inputClass} font-mono`}
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
            autoFocus
          />
          <div className="flex flex-wrap items-center gap-2">
            <BrutalButton
              type="submit"
              variant="primary"
              size="sm"
              disabled={count !== PHRASE_WORDS}
            >
              {t('identity.securityKeyNext')}
            </BrutalButton>
            <BrutalButton type="button" size="sm" surface="flat" onClick={onCancel}>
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
        <form
          className="space-y-3"
          onSubmit={(event) => {
            event.preventDefault();
            if (adminPin && (!occupied || overwrite)) void submit();
          }}
        >
          {occupied && (
            <div className="space-y-2 border-2 border-brutal-black bg-[#FFF4E5] p-3 text-sm dark:border-zinc-500 dark:bg-zinc-800">
              <p className="flex items-start gap-2 font-bold">
                <ExclamationTriangleIcon className="mt-0.5 h-4 w-4 shrink-0 stroke-2" />
                {t('identity.securityKeyOccupiedTitle')}
              </p>
              <label className="flex items-start gap-2">
                <input
                  type="checkbox"
                  checked={overwrite}
                  onChange={(event) => setOverwrite(event.target.checked)}
                  className="mt-0.5 h-4 w-4 accent-brutal-red"
                />
                <span>{t('identity.securityKeyOverwrite')}</span>
              </label>
            </div>
          )}
          <label className="block space-y-1">
            <span className="text-xs font-bold uppercase">{t('identity.securityKeyAdminPin')}</span>
            <input
              type="password"
              value={adminPin}
              onChange={(event) => setAdminPin(otp.current.accept(event.target.value).pin)}
              onKeyDown={(event) => {
                if (isImeComposing(event)) return;
                if (event.key === 'Enter' && otp.current.swallowEnter()) event.preventDefault();
              }}
              autoComplete="off"
              autoFocus
              className={`${inputClass} block sm:max-w-xs`}
            />
            <span className="block text-[11px] text-neutral-600 dark:text-neutral-300">
              {t('identity.securityKeyAdminPinHint')}
            </span>
          </label>
          <div className="flex flex-wrap items-center gap-2">
            <BrutalButton
              type="submit"
              variant="primary"
              size="sm"
              disabled={busy || !adminPin || (occupied && !overwrite)}
            >
              {busy ? t('identity.securityKeyWriting') : t('identity.securityKeyWrite')}
            </BrutalButton>
            <BrutalButton
              type="button"
              size="sm"
              surface="flat"
              disabled={busy}
              onClick={() => {
                setError(null);
                setStep(1);
              }}
            >
              {t('identity.securityKeyBack')}
            </BrutalButton>
          </div>
          {error && <p className="text-xs font-bold text-brutal-red">{error}</p>}
        </form>
      )}
    </div>
  );
}

/** Settings → Identity: YubiKeys that hold, or can hold, this identity. */
export function SecurityKeyCard(): React.ReactElement {
  const { t } = useI18n();
  const [writing, setWriting] = useState<SecurityKeyInfo | null>(null);
  const [busy, setBusy] = useState(false);
  const [written, setWritten] = useState(false);
  // The YubiKey serves one program at a time: stay off it while writing.
  const { available, keys, refresh } = useSecurityKeys(!busy);
  const holding = keys.some((card) => card.supported && card.holds === 'this');

  return (
    <SettingsCard>
      <SectionCardHeader
        icon={<KeyIcon className="h-5 w-5 stroke-2" />}
        title={t('identity.securityKeyTitle')}
        description={t('identity.securityKeyDescription')}
      />
      {available === false && (
        <p className="text-sm text-neutral-600 dark:text-neutral-300">
          {t('identity.securityKeyUnavailable')}
        </p>
      )}
      {available && writing && (
        <div className="space-y-4">
          <SecurityKeyRow card={writing} />
          <WriteFlow
            card={writing}
            onBusy={setBusy}
            onCancel={() => setWriting(null)}
            onDone={() => {
              setWritten(true);
              setWriting(null);
              void refresh();
            }}
          />
        </div>
      )}
      {available && !writing && (
        <div className="space-y-2">
          {keys.length === 0 && (
            <div className="flex items-center gap-3 border-2 border-dashed border-neutral-400 p-4 text-sm text-neutral-600 dark:border-zinc-600 dark:text-neutral-300">
              <KeyIcon className="h-5 w-5 shrink-0 animate-pulse stroke-2" />
              {t('identity.securityKeyNone')}
            </div>
          )}
          {keys.map((card) => (
            <SecurityKeyRow
              key={card.serial ?? 'key'}
              card={card}
              action={
                card.supported && card.holds !== 'this' ? (
                  <BrutalButton
                    size="sm"
                    variant={card.holds === 'empty' ? 'primary' : 'default'}
                    surface="flat"
                    onClick={() => {
                      setWritten(false);
                      setWriting(card);
                    }}
                  >
                    {t('identity.securityKeyWrite')}
                  </BrutalButton>
                ) : undefined
              }
            />
          ))}
          {written && <p className="text-xs font-bold">{t('identity.securityKeyWritten')}</p>}
          {holding && !written && (
            <p className="text-xs text-neutral-600 dark:text-neutral-300">
              {t('identity.securityKeySpareHint')}
            </p>
          )}
        </div>
      )}
    </SettingsCard>
  );
}
