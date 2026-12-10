import React, { useEffect, useState } from 'react';
import { ArrowPathIcon, ArrowUturnLeftIcon } from '@heroicons/react/24/outline';

import { useI18n } from '../../i18n';
import { answerRejoinOffer, fetchIdentity, type IdentityState } from '../../lib/api';
import { isDesktop, verifyUser } from '../../lib/desktop';
import { BrutalButton } from '../BrutalButton';
import { SectionCardHeader, SettingsCard } from '../settings/SettingsCard';
import { confirmSensitive } from './identityEvents';

// An answer comes with the next roster sync on the other device.
const RECHECK_MS = 10_000;

/** A restored computer finding its way back to the user's other devices. */
export function RejoinOfferCard({
  rejoin,
  onChanged,
  onRefreshed,
}: {
  rejoin: NonNullable<IdentityState['rejoin']>;
  onChanged: (state: IdentityState) => void;
  onRefreshed: (state: IdentityState) => void;
}): React.ReactElement {
  const { t } = useI18n();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const offer = rejoin.offer;

  useEffect(() => {
    if (offer) return;
    const timer = window.setInterval(() => {
      fetchIdentity()
        .then(onRefreshed)
        .catch(() => {});
    }, RECHECK_MS);
    return () => window.clearInterval(timer);
  }, [offer, onRefreshed]);

  const answer = async (accept: boolean): Promise<void> => {
    setBusy(true);
    setError(null);
    try {
      if (accept && offer) {
        const ok = await confirmSensitive(
          verifyUser,
          t('identity.rejoinOfferReason', { name: offer.by }),
          t('identity.rejoinOfferConfirm', { name: offer.by })
        );
        if (!ok) return;
      }
      onChanged(await answerRejoinOffer(accept));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <SettingsCard>
      <SectionCardHeader
        icon={<ArrowUturnLeftIcon className="h-5 w-5 stroke-2" />}
        title={t('identity.rejoinTitle')}
        description={offer ? undefined : t('identity.rejoinWaiting')}
      />
      {offer ? (
        <div className="space-y-3 text-sm">
          <p className="font-bold">{t('identity.rejoinOffer', { name: offer.by })}</p>
          {offer.devices.length > 0 && (
            <p>{t('identity.rejoinOfferDevices', { names: offer.devices.join(', ') })}</p>
          )}
          <p className="text-xs text-neutral-600 dark:text-neutral-300">
            {t('identity.rejoinOfferWarning', { name: offer.by })}
          </p>
          {isDesktop() && (
            <div className="flex flex-wrap items-center gap-2">
              <BrutalButton
                size="sm"
                variant="primary"
                disabled={busy}
                onClick={() => void answer(true)}
              >
                {t('identity.rejoinOfferAccept')}
              </BrutalButton>
              <BrutalButton
                size="sm"
                surface="flat"
                disabled={busy}
                onClick={() => void answer(false)}
              >
                {t('identity.rejoinOfferDecline')}
              </BrutalButton>
            </div>
          )}
        </div>
      ) : (
        <div className="flex items-center gap-2 text-xs text-neutral-600 dark:text-neutral-300">
          <ArrowPathIcon className="h-4 w-4 shrink-0 animate-spin stroke-2" />
          {t('identity.rejoinLooking')}
        </div>
      )}
      {error && <p className="mt-2 text-xs font-bold text-brutal-red">{error}</p>}
    </SettingsCard>
  );
}
