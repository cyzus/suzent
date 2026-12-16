import React, { useCallback, useEffect, useRef, useState } from 'react';

import { useI18n } from '../../i18n';
import {
  cancelJoinIdentity,
  confirmJoinIdentity,
  fetchJoinIdentity,
  startJoinIdentity,
  type IdentityState,
  type JoinState,
} from '../../lib/api';
import { verifyUser } from '../../lib/desktop';
import { BrutalButton } from '../BrutalButton';
import { confirmSensitive } from './identityEvents';

const POLL_MS = 1000;
const ACTIVE = new Set(['waiting', 'confirm', 'sending']);
const inputClass =
  'w-full border-2 border-brutal-black bg-white px-3 py-2 text-sm focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-brutal-blue dark:bg-zinc-800 dark:text-white';

/** "Join from another device": wait to be picked nearby, or type the four words. */
export function JoinIdentityFlow({
  suggestedDeviceName,
  onJoined,
  onBack,
}: {
  suggestedDeviceName?: string;
  onJoined: (state: IdentityState) => void;
  onBack: () => void;
}): React.ReactElement {
  const { t } = useI18n();
  const [words, setWords] = useState('');
  const [deviceName, setDeviceName] = useState(suggestedDeviceName ?? '');
  const [address, setAddress] = useState('');
  const [showAddress, setShowAddress] = useState(false);
  const [usePublic, setUsePublic] = useState(false);
  const [state, setState] = useState<JoinState | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const status = state?.status ?? null;
  const announced = useRef(false);

  useEffect(() => {
    if (!status || !ACTIVE.has(status)) return;
    const timer = window.setInterval(() => {
      fetchJoinIdentity()
        .then((next) => {
          setState(next);
          if (next.status === 'done' && next.device) {
            onJoined({ device: next.device, identity: next.identity ?? null });
          }
        })
        .catch(() => undefined);
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [status, onJoined]);

  const run = useCallback(async (action: () => Promise<JoinState | void>) => {
    setBusy(true);
    setError(null);
    try {
      const next = await action();
      if (next) setState(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }, []);

  // Opening "Join" is the same as raising a hand: wait to be picked nearby.
  useEffect(() => {
    if (announced.current) return;
    announced.current = true;
    void run(() => startJoinIdentity('', suggestedDeviceName ?? ''));
  }, [run, suggestedDeviceName]);

  const askHere = status === 'confirm' && state?.nearby && !state.confirmed;

  if (status && status !== 'failed' && status !== 'cancelled') {
    return (
      <div className="space-y-3">
        {status === 'waiting' && state?.nearby && (
          <>
            <p className="text-sm font-bold">
              {t('identity.joinNearbyWaiting', { name: state.device_label ?? '' })}
            </p>
            <p className="text-xs text-neutral-600 dark:text-neutral-300">
              {t('identity.joinNearbyHint')}
            </p>
          </>
        )}
        {status === 'waiting' && !state?.nearby && (
          <p className="text-sm">{t('identity.joinSearching')}</p>
        )}
        {status === 'confirm' && (
          <>
            {askHere && state?.adder && (
              <p className="text-sm font-bold">
                {t('identity.joinNearbyFrom', { name: state.adder })}
              </p>
            )}
            <p className="text-sm">
              {askHere ? t('identity.joinNearbyCompare') : t('identity.joinCompare')}
            </p>
            <div className="font-mono text-4xl font-black tracking-widest">
              {state?.confirmation}
            </div>
            {!askHere && <p className="text-sm">{t('identity.joinWaiting')}</p>}
            <div className="flex flex-wrap gap-2">
              {askHere && (
                <BrutalButton
                  size="sm"
                  variant="primary"
                  disabled={busy}
                  onClick={() =>
                    void run(async () => {
                      const name = state?.adder ?? '';
                      const ok = await confirmSensitive(
                        verifyUser,
                        t('identity.joinNearbyReason', { name }),
                        t('identity.joinNearbyAgreeConfirm', { name })
                      );
                      if (ok) return confirmJoinIdentity(true);
                    })
                  }
                >
                  {t('identity.joinAgree')}
                </BrutalButton>
              )}
              <BrutalButton
                size="sm"
                surface="flat"
                disabled={busy}
                onClick={() => void run(() => confirmJoinIdentity(false))}
              >
                {t('identity.addDeviceMismatch')}
              </BrutalButton>
            </div>
          </>
        )}
        {status === 'sending' && <p className="text-sm">{t('identity.joinWaiting')}</p>}
        {status !== 'confirm' && (
          <BrutalButton
            size="sm"
            surface="flat"
            disabled={busy}
            onClick={() => void run(cancelJoinIdentity)}
          >
            {status === 'waiting' && state?.nearby
              ? t('identity.joinNearbyUseWords')
              : t('identity.cancel')}
          </BrutalButton>
        )}
        {error && <p className="text-xs font-bold text-brutal-red">{error}</p>}
      </div>
    );
  }

  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault();
        if (words.trim()) {
          void run(() =>
            startJoinIdentity(words.trim(), deviceName.trim(), address.trim(), usePublic)
          );
        }
      }}
    >
      <p className="text-sm text-neutral-700 dark:text-neutral-300">{t('identity.joinIntro')}</p>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="block space-y-1">
          <span className="text-xs font-bold uppercase">{t('identity.joinWords')}</span>
          <input
            value={words}
            onChange={(event) => setWords(event.target.value)}
            placeholder="atom cargo salsa civic"
            className={`${inputClass} font-mono`}
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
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
      {showAddress ? (
        <label className="block space-y-1">
          <span className="text-xs font-bold uppercase">{t('identity.joinAddress')}</span>
          <input
            value={address}
            onChange={(event) => setAddress(event.target.value)}
            placeholder="192.168.1.20:25314 / https://relay.example.com"
            className={`${inputClass} font-mono`}
            autoComplete="off"
            spellCheck={false}
          />
        </label>
      ) : (
        <button
          type="button"
          className="text-xs underline opacity-70 hover:opacity-100"
          onClick={() => setShowAddress(true)}
        >
          {t('identity.joinAddressToggle')}
        </button>
      )}
      <label className="flex items-start gap-2 text-xs">
        <input
          type="checkbox"
          checked={usePublic}
          onChange={(event) => setUsePublic(event.target.checked)}
          className="mt-0.5 h-4 w-4"
        />
        <span>{t('identity.joinPublic')}</span>
      </label>
      {status === 'failed' && state?.error && (
        <p className="text-xs font-bold text-brutal-red">{state.error}</p>
      )}
      {error && <p className="text-xs font-bold text-brutal-red">{error}</p>}
      <div className="flex flex-wrap gap-2">
        <BrutalButton type="submit" size="sm" variant="primary" disabled={busy || !words.trim()}>
          {t('identity.joinStart')}
        </BrutalButton>
        <BrutalButton
          type="button"
          size="sm"
          surface="flat"
          disabled={busy}
          onClick={() => void run(() => startJoinIdentity('', deviceName.trim()))}
        >
          {t('identity.joinNearbyStart')}
        </BrutalButton>
        <BrutalButton type="button" size="sm" surface="flat" onClick={onBack}>
          {t('identity.joinBack')}
        </BrutalButton>
      </div>
    </form>
  );
}
