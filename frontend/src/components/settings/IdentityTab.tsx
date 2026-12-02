import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ComputerDesktopIcon,
  FingerPrintIcon,
  KeyIcon,
  PencilSquareIcon,
} from '@heroicons/react/24/outline';

import { useI18n } from '../../i18n';
import {
  createIdentity,
  fetchIdentity,
  forgetRecoveryPhrase,
  renameIdentity,
  revealRecoveryPhrase,
  revokeIdentityDevice,
  setIdentityDevicePreset,
  type IdentityDevice,
  type IdentityPreset,
  type IdentityState,
} from '../../lib/api';
import { isDesktop, verifyUser } from '../../lib/desktop';
import { isImeComposing } from '../../lib/ime';
import { BrutalButton } from '../BrutalButton';
import { BrutalSelect } from '../BrutalSelect';
import { IdentityAvatar } from '../identity/IdentityAvatar';
import { SettingsHeader } from './SettingsHeader';
import {
  Badge,
  SectionCardHeader,
  SettingsCard,
  SettingsListAction,
  SettingsListItem,
  SettingsPage,
} from './SettingsCard';

const PRESETS: IdentityPreset[] = ['full', 'chat', 'read'];
const CHECK_COUNT = 3;
const inputClass =
  'w-full border-2 border-brutal-black bg-white px-3 py-2 text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-brutal-blue dark:bg-zinc-800 dark:text-white';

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
            className="flex items-baseline gap-2 border-2 border-brutal-black bg-white px-2 py-1.5 font-mono text-sm dark:border-zinc-600 dark:bg-zinc-800"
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
function PhraseBackup({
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

function CreateIdentity({
  onCreated,
}: {
  onCreated: (state: IdentityState, phrase: string | null) => void;
}): React.ReactElement {
  const { t } = useI18n();
  const [name, setName] = useState('');
  const [deviceName, setDeviceName] = useState('');
  const [restoring, setRestoring] = useState(false);
  const [words, setWords] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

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
    <SettingsCard>
      <SectionCardHeader
        icon={<FingerPrintIcon className="h-5 w-5 stroke-2" />}
        title={t('identity.createTitle')}
        description={t('identity.createDescription')}
      />
      {isDesktop() ? (
        <form
          className="space-y-3"
          onSubmit={(event) => {
            event.preventDefault();
            if (name.trim()) void submit();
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
          <div className="flex flex-wrap items-center gap-2">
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
          </div>
          {error && <p className="text-xs font-bold text-brutal-red">{error}</p>}
        </form>
      ) : (
        <p className="text-sm text-neutral-600 dark:text-neutral-300">
          {t('identity.desktopOnly')}
        </p>
      )}
    </SettingsCard>
  );
}

function DeviceRow({
  device,
  busy,
  onPreset,
  onRevoke,
}: {
  device: IdentityDevice;
  busy: boolean;
  onPreset: (preset: IdentityPreset) => void;
  onRevoke: () => void;
}): React.ReactElement {
  const { t } = useI18n();
  return (
    <SettingsListItem>
      <div className="flex flex-wrap items-center gap-3 px-3 py-2.5">
        <ComputerDesktopIcon className="h-5 w-5 shrink-0 stroke-2" />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="truncate text-sm font-bold">{device.name}</span>
            {device.this_device && <Badge tone="blue">{t('identity.thisDevice')}</Badge>}
          </div>
          <div className="font-mono text-[11px] text-neutral-500">{device.fingerprint}</div>
        </div>
        {device.this_device ? (
          <span className="text-xs font-bold uppercase">
            {t(`identity.preset_${device.preset}`)}
          </span>
        ) : (
          <>
            <BrutalSelect
              value={device.preset}
              ariaLabel={t('identity.presetLabel')}
              disabled={busy || !isDesktop()}
              onChange={(value) => onPreset(value as IdentityPreset)}
              options={PRESETS.map((preset) => ({
                value: preset,
                label: t(`identity.preset_${preset}`),
                hint: t(`identity.presetHint_${preset}`),
              }))}
              menuAlign="end"
              className="w-40"
            />
            <SettingsListAction tone="red" disabled={busy || !isDesktop()} onClick={onRevoke}>
              {t('identity.revoke')}
            </SettingsListAction>
          </>
        )}
      </div>
    </SettingsListItem>
  );
}

/** Settings → Identity: one identity across all of the user's devices. */
export function IdentityTab(): React.ReactElement {
  const { t } = useI18n();
  const [state, setState] = useState<IdentityState | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [newPhrase, setNewPhrase] = useState<string | null>(null);
  const [shownPhrase, setShownPhrase] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [draftName, setDraftName] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchIdentity()
      .then(setState)
      .catch((err) => setLoadError(err instanceof Error ? err.message : String(err)));
  }, []);

  const act = useCallback(async (action: () => Promise<IdentityState | void>) => {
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

  /** OS check first; an in-app confirmation where the system has none. */
  const confirmSensitive = useCallback(
    async (reason: string, fallback: string): Promise<boolean> => {
      const result = await verifyUser(reason);
      if (result === 'verified') return true;
      if (result === 'denied') return false;
      return window.confirm(fallback);
    },
    []
  );

  const identity = state?.identity;

  if (loadError) {
    return (
      <SettingsPage>
        <SettingsHeader title={t('identity.title')} />
        <p className="text-sm text-brutal-red">{loadError}</p>
      </SettingsPage>
    );
  }

  if (!state) {
    return (
      <SettingsPage>
        <SettingsHeader title={t('identity.title')} />
      </SettingsPage>
    );
  }

  if (newPhrase && identity) {
    return (
      <SettingsPage>
        <SettingsHeader title={t('identity.backupTitle')} />
        <SettingsCard>
          <PhraseBackup phrase={newPhrase} onDone={() => setNewPhrase(null)} />
        </SettingsCard>
      </SettingsPage>
    );
  }

  if (!identity) {
    return (
      <SettingsPage>
        <SettingsHeader title={t('identity.title')} subtitle={t('identity.subtitle')} />
        <CreateIdentity
          onCreated={(next, phrase) => {
            setState(next);
            setNewPhrase(phrase);
          }}
        />
      </SettingsPage>
    );
  }

  const saveName = (): void => {
    const name = draftName.trim();
    setEditing(false);
    if (!name || name === identity.profile.name) return;
    void act(() => renameIdentity(name));
  };

  return (
    <SettingsPage>
      <SettingsHeader title={t('identity.title')} subtitle={t('identity.subtitle')} />

      <SettingsCard>
        <div className="flex items-center gap-4">
          <IdentityAvatar
            userKey={identity.user_key}
            size={88}
            label={t('identity.avatarLabel', { name: identity.profile.name })}
          />
          <div className="min-w-0 flex-1">
            {editing ? (
              <input
                autoFocus
                value={draftName}
                maxLength={64}
                onChange={(event) => setDraftName(event.target.value)}
                onBlur={saveName}
                onKeyDown={(event) => {
                  if (isImeComposing(event)) return;
                  if (event.key === 'Enter') saveName();
                  if (event.key === 'Escape') setEditing(false);
                }}
                className={`${inputClass} max-w-xs text-lg font-bold`}
                aria-label={t('identity.name')}
              />
            ) : (
              <div className="flex items-center gap-2">
                <span className="truncate text-xl font-bold">{identity.profile.name}</span>
                {isDesktop() && (
                  <button
                    type="button"
                    className="p-1 text-neutral-500 hover:text-brutal-black dark:hover:text-white"
                    onClick={() => {
                      setDraftName(identity.profile.name);
                      setEditing(true);
                    }}
                    aria-label={t('identity.rename')}
                    title={t('identity.rename')}
                  >
                    <PencilSquareIcon className="h-4 w-4 stroke-2" />
                  </button>
                )}
              </div>
            )}
            <div className="mt-1 font-mono text-xs text-neutral-500">
              {t('identity.fingerprint')} {identity.fingerprint}
            </div>
          </div>
        </div>
        <p className="mt-3 text-xs text-neutral-600 dark:text-neutral-300">
          {t('identity.avatarNote')}
        </p>
      </SettingsCard>

      <SettingsCard>
        <SectionCardHeader
          icon={<ComputerDesktopIcon className="h-5 w-5 stroke-2" />}
          title={t('identity.devicesTitle')}
          description={t('identity.devicesDescription')}
        />
        <div className="space-y-2">
          {identity.devices.map((device) => (
            <DeviceRow
              key={device.device_key}
              device={device}
              busy={busy}
              onPreset={(preset) =>
                void act(() => setIdentityDevicePreset(device.device_key, preset))
              }
              onRevoke={() =>
                void act(async () => {
                  const ok = await confirmSensitive(
                    t('identity.revokeReason', { name: device.name }),
                    t('identity.revokeConfirm', { name: device.name })
                  );
                  if (ok) return revokeIdentityDevice(device.device_key);
                })
              }
            />
          ))}
        </div>
        <p className="mt-3 text-xs text-neutral-600 dark:text-neutral-300">
          {t('identity.addDeviceSoon')}
        </p>
      </SettingsCard>

      <SettingsCard>
        <SectionCardHeader
          icon={<KeyIcon className="h-5 w-5 stroke-2" />}
          iconTone="black"
          title={t('identity.phraseTitle')}
          description={identity.has_phrase ? t('identity.phraseKept') : t('identity.phraseNotKept')}
        />
        {shownPhrase && (
          <div className="mb-3">
            <PhraseGrid phrase={shownPhrase} />
          </div>
        )}
        {identity.has_phrase && isDesktop() && (
          <div className="flex flex-wrap gap-2">
            {shownPhrase ? (
              <BrutalButton size="sm" surface="flat" onClick={() => setShownPhrase(null)}>
                {t('identity.hidePhrase')}
              </BrutalButton>
            ) : (
              <BrutalButton
                size="sm"
                surface="flat"
                disabled={busy}
                onClick={() =>
                  void act(async () => {
                    const ok = await confirmSensitive(
                      t('identity.showPhraseReason'),
                      t('identity.showPhraseConfirm')
                    );
                    if (ok) setShownPhrase(await revealRecoveryPhrase());
                  })
                }
              >
                {t('identity.showPhrase')}
              </BrutalButton>
            )}
            <BrutalButton
              size="sm"
              surface="flat"
              disabled={busy}
              onClick={() =>
                void act(async () => {
                  if (!window.confirm(t('identity.forgetConfirm'))) return;
                  setShownPhrase(null);
                  return forgetRecoveryPhrase();
                })
              }
            >
              {t('identity.forgetPhrase')}
            </BrutalButton>
          </div>
        )}
      </SettingsCard>

      {error && (
        <p className="border-2 border-brutal-red bg-red-50 px-3 py-2 text-xs text-brutal-red dark:bg-red-900/20">
          {error}
        </p>
      )}
    </SettingsPage>
  );
}
