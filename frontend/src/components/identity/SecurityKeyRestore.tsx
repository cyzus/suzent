import React, { useRef, useState } from 'react';
import { KeyIcon } from '@heroicons/react/24/outline';

import { useI18n } from '../../i18n';
import { isImeComposing } from '../../lib/ime';
import { restoreWithSecurityKey, type IdentityState } from '../../lib/api';
import { BrutalButton } from '../BrutalButton';
import { SecurityKeyRow } from './SecurityKeyCard';
import { securityKeyMessage } from './securityKeyMessage';
import { groupFingerprint, useSecurityKeys } from './useSecurityKeys';
import { OtpFilter } from './yubikeyOtp';

const inputClass =
  'w-full border-2 border-brutal-black bg-white px-3 py-2 text-sm focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-brutal-blue dark:bg-zinc-800 dark:text-white';

/** Restore an identity from the YubiKey that holds it: find it, PIN, touch. */
export function SecurityKeyRestore({
  name,
  deviceName,
  onRestored,
  onCancel,
  cancelLabel,
}: {
  name: string;
  deviceName: string;
  onRestored: (state: IdentityState) => void;
  onCancel: () => void;
  cancelLabel?: string;
}): React.ReactElement {
  const { t } = useI18n();
  const [pin, setPin] = useState('');
  const otp = useRef(new OtpFilter());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { keys } = useSecurityKeys(!busy);
  const card = keys.length === 1 ? keys[0] : null;
  const ready = card !== null && card.fingerprint !== null;
  // The name kept on the key fills in when the field is left empty.
  const restoredName = name.trim() || card?.name || t('identity.defaultName');

  const submit = async (value: string = pin): Promise<void> => {
    if (!card) return;
    setBusy(true);
    setError(null);
    try {
      onRestored(await restoreWithSecurityKey(restoredName, deviceName.trim(), value, card.serial));
    } catch (err) {
      setError(securityKeyMessage(t, err));
    } finally {
      setPin('');
      setBusy(false);
    }
  };

  return (
    <div className="space-y-3">
      {keys.length === 0 && (
        <div className="flex items-center gap-3 border-2 border-dashed border-neutral-400 p-4 text-sm text-neutral-600 dark:border-zinc-600 dark:text-neutral-300">
          <KeyIcon className="h-5 w-5 shrink-0 animate-pulse stroke-2" />
          {t('identity.securityKeyRestorePlug')}
        </div>
      )}
      {keys.length > 1 && (
        <p className="text-sm font-bold">{t('identity.securityKeyError_several_keys')}</p>
      )}
      {card && (
        <SecurityKeyRow
          card={card}
          status={
            card.fingerprint
              ? t('identity.securityKeyRestoreFingerprint', {
                  fingerprint: groupFingerprint(card.fingerprint),
                })
              : t('identity.securityKeyError_empty')
          }
        />
      )}
      {busy ? (
        <div
          role="status"
          className="flex items-center gap-3 border-2 border-brutal-black bg-brutal-yellow p-4 text-sm font-bold"
        >
          <KeyIcon className="h-6 w-6 shrink-0 animate-pulse stroke-2" />
          {t('identity.securityKeyTouch')}
        </div>
      ) : (
        ready && (
          <label className="block space-y-1">
            <span className="text-xs font-bold uppercase">{t('identity.securityKeyPin')}</span>
            <input
              type="password"
              value={pin}
              onChange={(event) => {
                const typed = otp.current.accept(event.target.value);
                setPin(typed.pin);
                // A touch before Restore types an OTP here; take it as Restore, then the key asks again.
                if (typed.touched && typed.pin) void submit(typed.pin);
              }}
              onKeyDown={(event) => {
                if (isImeComposing(event)) return;
                if (event.key !== 'Enter') return;
                if (otp.current.swallowEnter()) {
                  event.preventDefault();
                  return;
                }
                if (pin) void submit();
              }}
              autoComplete="off"
              autoFocus
              className={`${inputClass} block sm:max-w-xs`}
            />
            <span className="block text-[11px] text-neutral-600 dark:text-neutral-300">
              {t('identity.securityKeyRestoreHint')}
            </span>
          </label>
        )
      )}
      <div className="flex flex-wrap items-center gap-2">
        <BrutalButton
          type="button"
          variant="primary"
          size="sm"
          disabled={busy || !ready || !pin}
          onClick={() => void submit()}
        >
          {t('identity.restore')}
        </BrutalButton>
        <BrutalButton type="button" size="sm" surface="flat" disabled={busy} onClick={onCancel}>
          {cancelLabel ?? t('identity.restoreCancel')}
        </BrutalButton>
      </div>
      {ready && !busy && !name.trim() && (
        <p className="text-xs">{t('identity.securityKeyRestoreName', { name: restoredName })}</p>
      )}
      {error && <p className="text-xs font-bold text-brutal-red">{error}</p>}
    </div>
  );
}
