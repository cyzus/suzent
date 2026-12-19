import React, { useCallback, useEffect, useState } from 'react';
import { ComputerDesktopIcon, PlusIcon } from '@heroicons/react/24/outline';

import { useI18n } from '../../i18n';
import {
  addNearbyComputer,
  decideAddDevice,
  fetchAddDevice,
  fetchNearbyComputers,
  startAddDevice,
  type AddDeviceState,
  type IdentityPreset,
  type NearbyComputer,
} from '../../lib/api';
import { verifyUser } from '../../lib/desktop';
import { BrutalButton } from '../BrutalButton';
import { BrutalSelect } from '../BrutalSelect';
import { confirmSensitive, notifyIdentityChanged } from './identityEvents';

const PRESETS: IdentityPreset[] = ['full', 'chat', 'read'];
const POLL_MS = 1000;
// Each listing listens on the network for about 1.5 seconds.
const NEARBY_POLL_MS = 2500;
const ACTIVE = new Set(['waiting', 'confirm', 'sending']);

function useSecondsLeft(expiresAt?: number): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  return expiresAt ? Math.max(0, Math.round(expiresAt - now / 1000)) : 0;
}

/** "Add device": shows a code, then the confirmation number to compare. */
export function AddDeviceFlow({
  extraTrigger,
}: {
  /** Optional sibling button rendered beside "Add device" when idle (e.g. "Pair a phone"). */
  extraTrigger?: React.ReactNode;
} = {}): React.ReactElement {
  const { t } = useI18n();
  const [state, setState] = useState<AddDeviceState | null>(null);
  const [name, setName] = useState('');
  const [preset, setPreset] = useState<IdentityPreset>('full');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [nearby, setNearby] = useState<NearbyComputer[]>([]);
  const secondsLeft = useSecondsLeft(state?.expires_at);
  const status = state?.status ?? null;
  const listing = status === 'waiting' && !state?.nearby;

  useEffect(() => {
    if (!listing) return;
    let stopped = false;
    let timer = 0;
    const poll = (): void => {
      fetchNearbyComputers()
        .then((found) => {
          if (!stopped) setNearby(found);
        })
        .catch(() => undefined)
        .finally(() => {
          if (!stopped) timer = window.setTimeout(poll, NEARBY_POLL_MS);
        });
    };
    poll();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, [listing]);

  useEffect(() => {
    if (!status || !ACTIVE.has(status)) return;
    const timer = window.setInterval(() => {
      fetchAddDevice()
        .then((next) => {
          setState(next);
          if (next.status === 'done') notifyIdentityChanged();
        })
        .catch(() => undefined);
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [status]);

  useEffect(() => {
    if (status === 'confirm' && state?.device_label) setName(state.device_label);
  }, [status, state?.device_label]);

  const run = useCallback(async (action: () => Promise<AddDeviceState | void>) => {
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

  const start = (): void => {
    setPreset('full');
    void run(startAddDevice);
  };

  if (!status || status === 'cancelled') {
    return (
      <div className="mt-3 space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <BrutalButton size="sm" variant="primary" disabled={busy} onClick={start}>
            <PlusIcon className="mr-1 inline h-4 w-4 stroke-2" />
            {t('identity.addDevice')}
          </BrutalButton>
          {extraTrigger}
        </div>
        {error && <p className="text-xs font-bold text-brutal-red">{error}</p>}
      </div>
    );
  }

  return (
    <div className="mt-3 space-y-3 border border-neutral-200 bg-neutral-50/70 p-4 dark:border-zinc-700 dark:bg-zinc-900">
      {status === 'waiting' && state?.nearby && (
        <p className="text-sm">{t('identity.addDeviceNearbyConnecting', { name: state.nearby })}</p>
      )}

      {listing && (
        <div className="space-y-2">
          <p className="text-xs font-bold uppercase">{t('identity.addDeviceNearbyTitle')}</p>
          {nearby.length === 0 ? (
            <p className="text-xs text-neutral-600 dark:text-neutral-300">
              {t('identity.addDeviceNearbyEmpty')}
            </p>
          ) : (
            <>
              <p className="text-xs text-neutral-600 dark:text-neutral-300">
                {t('identity.addDeviceNearbyPick')}
              </p>
              <div className="flex flex-wrap gap-2">
                {nearby.map((computer) => (
                  <BrutalButton
                    key={computer.id}
                    size="sm"
                    surface="flat"
                    disabled={busy || !computer.confirmation}
                    title={
                      computer.fingerprint
                        ? t('identity.addDeviceNearbyFingerprint', {
                            fingerprint: computer.fingerprint,
                          })
                        : undefined
                    }
                    onClick={() =>
                      void run(async () => {
                        const ok = await confirmSensitive(
                          verifyUser,
                          t('identity.addDeviceReason', { name: computer.name }),
                          t('identity.addDeviceConfirm', { name: computer.name })
                        );
                        if (ok) return addNearbyComputer(computer.id, preset);
                      })
                    }
                  >
                    <ComputerDesktopIcon className="mr-1 inline h-4 w-4 stroke-2" />
                    {computer.name}
                    <span className="ml-2 font-mono font-black tracking-widest">
                      {computer.confirmation ?? t('identity.addDeviceNearbyConnectingShort')}
                    </span>
                  </BrutalButton>
                ))}
              </div>
              <div className="max-w-xs space-y-1">
                <span className="text-xs font-bold uppercase">{t('identity.presetLabel')}</span>
                <BrutalSelect
                  value={preset}
                  ariaLabel={t('identity.presetLabel')}
                  onChange={(value) => setPreset(value as IdentityPreset)}
                  options={PRESETS.map((value) => ({
                    value,
                    label: t(`identity.preset_${value}`),
                    hint: t(`identity.presetHint_${value}`),
                  }))}
                />
              </div>
            </>
          )}
        </div>
      )}

      {status === 'waiting' && state?.code && (
        <>
          <p className="text-sm">{t('identity.addDeviceOrWords')}</p>
          <div
            className="select-all font-mono text-2xl font-black tracking-wide"
            data-testid="pairing-code"
          >
            {state.code}
          </div>
          <p className="text-xs text-neutral-600 dark:text-neutral-300">
            {t('identity.addDeviceExpires', { seconds: secondsLeft })}
          </p>
          {state.reachable && state.addresses.length > 0 && (
            <p className="text-xs text-neutral-600 dark:text-neutral-300">
              {t('identity.addDeviceAddresses', { addresses: state.addresses.join(' / ') })}
            </p>
          )}
          {state.relay && (
            <p className="text-xs text-neutral-600 dark:text-neutral-300">
              {t('identity.addDeviceRelay', { relay: state.relay })}
            </p>
          )}
          {state.relay_status === 'failed' && state.relay_error && (
            <p className="text-xs text-neutral-600 dark:text-neutral-300">
              {t('identity.addDeviceRelayFailed', {
                error: t(`identity.relayError_${state.relay_error}`),
              })}
            </p>
          )}
          {!state.reachable && !state.relay && state.relay_status !== 'opening' && (
            <p className="text-xs font-bold text-brutal-red">
              {t('identity.addDeviceUnreachable')}
            </p>
          )}
          {state.public_mailbox ? (
            <p className="text-xs text-neutral-600 dark:text-neutral-300">
              {t('identity.addDevicePublicOn')}
            </p>
          ) : (
            <button
              type="button"
              className="text-xs underline opacity-70 hover:opacity-100"
              disabled={busy}
              onClick={() => void run(() => startAddDevice(true))}
            >
              {t('identity.addDevicePublicToggle')}
            </button>
          )}
        </>
      )}

      {status === 'confirm' && state && (
        <>
          <p className="text-sm">{t('identity.addDeviceCompare')}</p>
          <div className="font-mono text-4xl font-black tracking-widest">{state.confirmation}</div>
          <p className="text-xs text-neutral-600 dark:text-neutral-300">
            {t('identity.addDeviceWho', {
              name: state.device_label ?? '',
              fingerprint: state.device_fingerprint ?? '',
            })}
          </p>
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="block space-y-1">
              <span className="text-xs font-bold uppercase">{t('identity.deviceName')}</span>
              <input
                value={name}
                maxLength={64}
                onChange={(event) => setName(event.target.value)}
                className="w-full border border-neutral-300 bg-white px-3 py-2 text-sm focus:border-neutral-500 focus:outline-hidden dark:border-zinc-600 dark:bg-zinc-900 dark:text-white dark:focus:border-zinc-400"
              />
            </label>
            <div className="space-y-1">
              <span className="text-xs font-bold uppercase">{t('identity.presetLabel')}</span>
              <BrutalSelect
                value={preset}
                ariaLabel={t('identity.presetLabel')}
                onChange={(value) => setPreset(value as IdentityPreset)}
                options={PRESETS.map((value) => ({
                  value,
                  label: t(`identity.preset_${value}`),
                  hint: t(`identity.presetHint_${value}`),
                }))}
              />
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <BrutalButton
              size="sm"
              variant="primary"
              disabled={busy}
              onClick={() =>
                void run(async () => {
                  const ok = await confirmSensitive(
                    verifyUser,
                    t('identity.addDeviceReason', { name: name || state.device_label || '' }),
                    t('identity.addDeviceConfirm', { name: name || state.device_label || '' })
                  );
                  if (ok) return decideAddDevice(true, name, preset);
                })
              }
            >
              {t('identity.addDeviceMatch')}
            </BrutalButton>
            <BrutalButton
              size="sm"
              surface="flat"
              disabled={busy}
              onClick={() => void run(() => decideAddDevice(false))}
            >
              {t('identity.addDeviceMismatch')}
            </BrutalButton>
          </div>
        </>
      )}

      {status === 'sending' && <p className="text-sm">{t('identity.addDeviceSending')}</p>}

      {status === 'done' && (
        <p className="text-sm font-bold">
          {state?.nearby
            ? t('identity.addDeviceNearbyDone', { name: state.device_label ?? state.nearby })
            : t('identity.addDeviceDone', { name })}
        </p>
      )}

      {status === 'failed' && <p className="text-sm font-bold text-brutal-red">{state?.error}</p>}

      {error && <p className="text-xs font-bold text-brutal-red">{error}</p>}

      <div className="flex flex-wrap gap-2">
        {(status === 'done' || status === 'failed') && (
          <BrutalButton size="sm" surface="flat" disabled={busy} onClick={start}>
            {t('identity.addAnother')}
          </BrutalButton>
        )}
        {status !== 'confirm' && (
          <BrutalButton
            size="sm"
            surface="flat"
            disabled={busy}
            onClick={() =>
              status === 'waiting' ? void run(() => decideAddDevice(false)) : setState(null)
            }
          >
            {status === 'waiting' ? t('identity.cancel') : t('identity.close')}
          </BrutalButton>
        )}
      </div>
    </div>
  );
}
