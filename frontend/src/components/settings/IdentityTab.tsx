import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ArrowRightStartOnRectangleIcon, FingerPrintIcon } from '@heroicons/react/24/outline';

import { useI18n } from '../../i18n';
import {
  createIdentity,
  dismissIdentityRemoved,
  fetchIdentity,
  fetchSecurityKeys,
  fetchSharedApiKeys,
  leaveIdentity,
  renameIdentity,
  type IdentityState,
} from '../../lib/api';
import { isDesktop, verifyUser } from '../../lib/desktop';
import { useMemory } from '../../hooks/useMemory';
import { BrutalButton } from '../BrutalButton';
import { IdentityStarChart } from '../identity/IdentityStarChart';
import { EnoxianJoinOffer } from '../identity/EnoxianJoinOffer';
import { JoinIdentityFlow } from '../identity/JoinIdentityFlow';
import { PostQuantumCard } from '../identity/PostQuantumCard';
import { RejoinOfferCard } from '../identity/RejoinOfferCard';
import { SecurityKeyCard } from '../identity/SecurityKeyCard';
import { SecurityKeyRestore } from '../identity/SecurityKeyRestore';
import { CoreMemoryBlock } from '../memory/CoreMemoryBlock';
import { notifyIdentityChanged } from '../identity/identityEvents';
import { SettingsHeader } from './SettingsHeader';
import { SectionCardHeader, SettingsCard, SettingsPage } from './SettingsCard';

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
  suggestedDeviceName,
  onCreated,
}: {
  suggestedDeviceName?: string;
  onCreated: (state: IdentityState, phrase: string | null) => void;
}): React.ReactElement {
  const { t } = useI18n();
  const [name, setName] = useState('');
  // null until edited, so the suggestion fills in once the state loads.
  const [editedDeviceName, setDeviceName] = useState<string | null>(null);
  const deviceName = editedDeviceName ?? suggestedDeviceName ?? '';
  const [restoring, setRestoring] = useState(false);
  const [joining, setJoining] = useState(false);
  const [words, setWords] = useState('');
  const [withKey, setWithKey] = useState(false);
  const [keysAvailable, setKeysAvailable] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!isDesktop()) return;
    fetchSecurityKeys()
      .then((result) => setKeysAvailable(result.available))
      .catch(() => setKeysAvailable(false));
  }, []);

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
      {isDesktop() && joining ? (
        <JoinIdentityFlow
          suggestedDeviceName={suggestedDeviceName}
          onJoined={(state) => onCreated(state, null)}
          onBack={() => setJoining(false)}
        />
      ) : isDesktop() ? (
        <>
          <EnoxianJoinOffer deviceName={deviceName} onJoined={(state) => onCreated(state, null)} />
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
                <BrutalButton
                  type="button"
                  size="sm"
                  surface="flat"
                  onClick={() => {
                    setRestoring(false);
                    setWithKey(false);
                    setJoining(true);
                    setError(null);
                  }}
                >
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
                onCancel={() => setWithKey(false)}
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
                <BrutalButton
                  type="button"
                  size="sm"
                  surface="flat"
                  onClick={() => {
                    setJoining(true);
                    setError(null);
                  }}
                >
                  {t('identity.joinToggle')}
                </BrutalButton>
              )}
            </div>
            {error && !withKey && <p className="text-xs font-bold text-brutal-red">{error}</p>}
          </form>
        </>
      ) : (
        <p className="text-sm text-neutral-600 dark:text-neutral-300">
          {t('identity.desktopOnly')}
        </p>
      )}
    </SettingsCard>
  );
}

/** What Suzent reads about the user in every chat: the vault's `user.md`. */
function KnownAboutYou(): React.ReactElement {
  const { t } = useI18n();
  const coreMemory = useMemory((s) => s.coreMemory);
  const loading = useMemory((s) => s.coreMemoryLoading);
  const loadError = useMemory((s) => s.coreMemoryError);
  const loadCoreMemory = useMemory((s) => s.loadCoreMemory);
  const updateCoreMemoryBlock = useMemory((s) => s.updateCoreMemoryBlock);

  useEffect(() => {
    void loadCoreMemory();
  }, [loadCoreMemory]);

  return (
    <SettingsCard>
      {coreMemory ? (
        <CoreMemoryBlock
          label="user"
          content={coreMemory.user ?? ''}
          onUpdate={updateCoreMemoryBlock}
          titleOverride={t('identity.knownTitle')}
          descriptionOverride={t('identity.knownDescription')}
        />
      ) : (
        <p className="text-sm text-neutral-600 dark:text-neutral-300">
          {loading ? t('identity.knownLoading') : (loadError ?? t('identity.knownUnavailable'))}
        </p>
      )}
    </SettingsCard>
  );
}

/** Settings → Identity: one identity across all of the user's devices. */
export function IdentityTab({ onOpenDevices }: { onOpenDevices?: () => void }): React.ReactElement {
  const { t } = useI18n();
  const [state, setState] = useState<IdentityState | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [newPhrase, setNewPhrase] = useState<string | null>(null);
  const [justCreated, setJustCreated] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchIdentity()
      .then(setState)
      .catch((err) => setLoadError(err instanceof Error ? err.message : String(err)));
  }, []);

  const act = useCallback(async (action: () => Promise<IdentityState | void>) => {
    setError(null);
    try {
      const next = await action();
      if (next) {
        setState(next);
        notifyIdentityChanged();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, []);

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
        {state?.removed && isDesktop() && (
          <div
            role="status"
            className="mb-4 flex flex-wrap items-center gap-3 border border-amber-300 bg-amber-50 p-4 text-sm text-amber-950 dark:border-amber-500/40 dark:bg-amber-950/30 dark:text-amber-100"
          >
            <p className="min-w-0 flex-1">{t('identity.removedNotice')}</p>
            <BrutalButton
              size="sm"
              surface="flat"
              onClick={() =>
                void dismissIdentityRemoved()
                  .then(setState)
                  .catch(() => undefined)
              }
            >
              {t('identity.removedDismiss')}
            </BrutalButton>
          </div>
        )}
        <CreateIdentity
          suggestedDeviceName={state?.device.name}
          onCreated={(next, phrase) => {
            setState(next);
            notifyIdentityChanged();
            setJustCreated(true);
            setNewPhrase(phrase);
          }}
        />
      </SettingsPage>
    );
  }

  return (
    <SettingsPage>
      <SettingsHeader title={t('identity.title')} />

      <div className="space-y-2">
        <IdentityStarChart
          identity={identity}
          canEdit={isDesktop()}
          onRename={(name) => void act(() => renameIdentity(name))}
          onOpenDevices={onOpenDevices}
          justCreated={justCreated}
        />
        {error && <p className="text-xs font-medium text-red-700 dark:text-red-300">{error}</p>}
      </div>

      {state.rejoin && (
        <RejoinOfferCard
          rejoin={state.rejoin}
          onChanged={(next) => {
            setState(next);
            notifyIdentityChanged();
          }}
          onRefreshed={setState}
        />
      )}

      <PostQuantumCard
        identity={identity}
        onUpgraded={(next) => {
          setState(next);
          notifyIdentityChanged();
        }}
        onRefreshed={setState}
      />

      <KnownAboutYou />

      {isDesktop() && <SecurityKeyCard />}

      {isDesktop() && (
        <SettingsCard>
          <SectionCardHeader
            className="mb-0!"
            icon={<ArrowRightStartOnRectangleIcon className="h-5 w-5 stroke-2" />}
            title={t('identity.leaveTitle')}
            description={t('identity.leaveDescription')}
            actions={
              <BrutalButton
                size="sm"
                surface="flat"
                variant="danger"
                onClick={() =>
                  void act(async () => {
                    const others = identity.devices.filter((d) => !d.this_device);
                    const warning =
                      others.length === 0
                        ? t('identity.leaveOnly')
                        : others.some((d) => d.can_link)
                          ? t('identity.leaveOthers')
                          : t('identity.leaveLastLinker');
                    // The warning matters even when the OS can verify the user.
                    if (!window.confirm(warning)) return;
                    if ((await verifyUser(t('identity.leaveReason'))) === 'denied') return;
                    const received = await fetchSharedApiKeys()
                      .then((status) => status.received)
                      .catch(() => 0);
                    const forget =
                      received > 0 &&
                      window.confirm(t('identity.leaveForgetKeys', { count: received }));
                    return leaveIdentity(forget);
                  })
                }
              >
                {t('identity.leaveButton')}
              </BrutalButton>
            }
          />
        </SettingsCard>
      )}
    </SettingsPage>
  );
}
