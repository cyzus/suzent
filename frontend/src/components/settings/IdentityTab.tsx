import React, { useCallback, useEffect, useState } from 'react';
import { ArrowRightStartOnRectangleIcon, FingerPrintIcon } from '@heroicons/react/24/outline';

import { useI18n } from '../../i18n';
import {
  dismissIdentityRemoved,
  fetchIdentity,
  fetchSharedApiKeys,
  leaveIdentity,
  renameIdentity,
  type IdentityState,
} from '../../lib/api';
import { isDesktop, verifyUser } from '../../lib/desktop';
import { useMemory } from '../../hooks/useMemory';
import { BrutalButton } from '../BrutalButton';
import { IdentityStarChart } from '../identity/IdentityStarChart';
import { IdentityForm } from '../identity/IdentityForm';
import { JoinIdentityFlow } from '../identity/JoinIdentityFlow';
import { PhraseBackup } from '../identity/PhraseBackup';
import { PostQuantumCard } from '../identity/PostQuantumCard';
import { RejoinOfferCard } from '../identity/RejoinOfferCard';
import { SecurityKeyCard } from '../identity/SecurityKeyCard';
import { CoreMemoryBlock } from '../memory/CoreMemoryBlock';
import { notifyIdentityChanged } from '../identity/identityEvents';
import { SettingsHeader } from './SettingsHeader';
import { SectionCardHeader, SettingsCard, SettingsPage } from './SettingsCard';

function CreateIdentity({
  suggestedDeviceName,
  onCreated,
}: {
  suggestedDeviceName?: string;
  onCreated: (state: IdentityState, phrase: string | null) => void;
}): React.ReactElement {
  const { t } = useI18n();
  const [joining, setJoining] = useState(false);

  return (
    <SettingsCard>
      <SectionCardHeader
        icon={<FingerPrintIcon className="h-5 w-5 stroke-2" />}
        title={t('identity.createTitle')}
        description={t('identity.createDescription')}
      />
      {!isDesktop() ? (
        <p className="text-sm text-neutral-600 dark:text-neutral-300">
          {t('identity.desktopOnly')}
        </p>
      ) : joining ? (
        <JoinIdentityFlow
          suggestedDeviceName={suggestedDeviceName}
          onJoined={(state) => onCreated(state, null)}
          onBack={() => setJoining(false)}
        />
      ) : (
        <IdentityForm
          suggestedDeviceName={suggestedDeviceName}
          onCreated={onCreated}
          onJoinInstead={() => setJoining(true)}
        />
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
