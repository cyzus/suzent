import React, { useEffect, useState } from 'react';

import { useI18n } from '../../i18n';
import {
  fetchLocalEnoxianIdentity,
  joinLocalEnoxianIdentity,
  type IdentityState,
  type LocalEnoxianIdentity,
} from '../../lib/api';
import { verifyUser } from '../../lib/desktop';
import { BrutalButton } from '../BrutalButton';
import { confirmSensitive } from './identityEvents';

interface EnoxianJoinOfferProps {
  deviceName: string;
  onJoined: (state: IdentityState) => void;
}

/**
 * Offered before creating an identity when enoxian on this computer already
 * has one: joining it keeps one identity across both programs.
 */
export function EnoxianJoinOffer({
  deviceName,
  onJoined,
}: EnoxianJoinOfferProps): React.ReactElement | null {
  const { t } = useI18n();
  const [found, setFound] = useState<LocalEnoxianIdentity | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchLocalEnoxianIdentity()
      .then(setFound)
      .catch(() => setFound(null));
  }, []);

  if (!found) return null;
  const name = found.name || found.fingerprint;

  const join = async (): Promise<void> => {
    setBusy(true);
    setError(null);
    try {
      const ok = await confirmSensitive(
        verifyUser,
        t('identity.enoxianJoinReason', { name }),
        t('identity.enoxianJoinConfirm', { name, fingerprint: found.fingerprint })
      );
      if (!ok) return;
      onJoined(await joinLocalEnoxianIdentity(deviceName.trim()));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mb-4 space-y-2 border-2 border-brutal-black bg-white p-3 dark:border-zinc-600 dark:bg-zinc-800">
      <p className="text-sm font-bold">{t('identity.enoxianJoinTitle')}</p>
      <p className="text-sm text-neutral-700 dark:text-neutral-300">
        {t('identity.enoxianJoinBody', { name, fingerprint: found.fingerprint })}
      </p>
      {found.refusal ? (
        <p className="text-xs text-neutral-600 dark:text-neutral-300">
          {t('identity.enoxianJoinRefused', { reason: found.refusal })}
        </p>
      ) : (
        <BrutalButton
          type="button"
          variant="primary"
          size="sm"
          disabled={busy}
          onClick={() => void join()}
        >
          {busy ? t('identity.enoxianJoining') : t('identity.enoxianJoin')}
        </BrutalButton>
      )}
      {error && <p className="text-xs font-bold text-brutal-red">{error}</p>}
    </div>
  );
}
