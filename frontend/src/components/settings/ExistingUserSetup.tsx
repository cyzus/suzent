import React, { useCallback, useEffect, useState } from 'react';

import { useI18n } from '../../i18n';
import { fetchSecurityKeys, type IdentityState } from '../../lib/api';
import { BrutalButton } from '../BrutalButton';
import { EnoxianJoinOffer } from '../identity/EnoxianJoinOffer';
import { IdentityForm } from '../identity/IdentityForm';
import { JoinIdentityFlow } from '../identity/JoinIdentityFlow';
import { NotebookJoinPrompt } from './NotebookSection';

type Method = 'join' | 'phrase' | 'key';

/**
 * Setup for someone who already uses Suzent elsewhere: bring this computer into
 * their identity and point it at their synced memory vault.
 */
export function ExistingUserSetup({
  identityState,
  onIdentity,
  onBack,
  onContinue,
}: {
  /** Null where identities cannot be changed, such as in a browser. */
  identityState: IdentityState | null;
  onIdentity: (state: IdentityState) => void;
  onBack: () => void;
  onContinue: () => void;
}): React.ReactElement {
  const { t } = useI18n();
  const [method, setMethod] = useState<Method | null>(null);
  const [keysAvailable, setKeysAvailable] = useState(false);
  const identity = identityState?.identity;
  const deviceName = identityState?.device.name;

  useEffect(() => {
    if (!identityState) return;
    fetchSecurityKeys()
      .then((result) => setKeysAvailable(result.available))
      .catch(() => setKeysAvailable(false));
  }, [identityState]);

  const joined = useCallback(
    (state: IdentityState): void => {
      setMethod(null);
      onIdentity(state);
    },
    [onIdentity]
  );

  if (method === 'join')
    return (
      <JoinIdentityFlow
        suggestedDeviceName={deviceName}
        onJoined={joined}
        onBack={() => setMethod(null)}
      />
    );
  if (method)
    return (
      <IdentityForm
        only={method}
        suggestedDeviceName={deviceName}
        onCreated={joined}
        onJoinInstead={() => setMethod('join')}
        onBack={() => setMethod(null)}
      />
    );

  const methods: Method[] = keysAvailable ? ['join', 'phrase', 'key'] : ['join', 'phrase'];
  return (
    <div className="space-y-4">
      {identity ? (
        <p
          role="status"
          className="border border-neutral-200 p-5 text-sm font-bold dark:border-zinc-700"
        >
          ✓ {t('onboarding.existingJoined', { name: identity.profile.name })}
        </p>
      ) : (
        identityState && (
          <>
            <EnoxianJoinOffer deviceName={deviceName ?? ''} onJoined={joined} />
            <div className="grid gap-3">
              {methods.map((id) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => setMethod(id)}
                  className="border border-neutral-200 bg-white p-4 text-left transition-colors hover:border-neutral-400 hover:bg-neutral-50 dark:border-zinc-700 dark:bg-zinc-900 dark:hover:border-zinc-500 dark:hover:bg-zinc-800"
                >
                  <span className="block font-bold">{t(`onboarding.method_${id}`)}</span>
                  <span className="mt-1 block text-xs leading-relaxed text-neutral-500 dark:text-neutral-400">
                    {t(`onboarding.method_${id}_desc`)}
                  </span>
                </button>
              ))}
            </div>
          </>
        )
      )}
      <NotebookJoinPrompt />
      <div className="flex flex-wrap justify-between gap-3 border-t border-neutral-200 pt-5 dark:border-zinc-700">
        <BrutalButton surface="flat" onClick={onBack}>
          {t('onboarding.back')}
        </BrutalButton>
        <BrutalButton variant="dark" onClick={onContinue}>
          {t('onboarding.continue')}
        </BrutalButton>
      </div>
    </div>
  );
}
