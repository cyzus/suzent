import React, { useCallback, useEffect, useState } from 'react';
import { FingerPrintIcon } from '@heroicons/react/24/outline';

import { useI18n } from '../../i18n';
import { fetchIdentity, type UserIdentity } from '../../lib/api';
import { IdentityAvatar } from '../identity/IdentityAvatar';
import { onIdentityChanged } from '../identity/identityEvents';

/** The first row of the settings sidebar: the user's avatar and name. */
export function IdentityNavItem({
  active,
  onSelect,
}: {
  active: boolean;
  onSelect: () => void;
}): React.ReactElement {
  const { t } = useI18n();
  const [identity, setIdentity] = useState<UserIdentity | null>(null);

  const load = useCallback(() => {
    fetchIdentity()
      .then((state) => setIdentity(state.identity))
      .catch(() => setIdentity(null));
  }, []);

  useEffect(() => {
    load();
    return onIdentityChanged(load);
  }, [load]);

  return (
    <button
      type="button"
      onClick={onSelect}
      aria-current={active ? 'page' : undefined}
      className={`flex w-full items-center gap-3 border-l-4 px-2 py-2 text-left transition-colors ${
        active
          ? 'border-brutal-black bg-brutal-yellow text-brutal-black dark:border-brutal-yellow'
          : 'border-transparent text-neutral-800 hover:border-neutral-300 hover:bg-neutral-100 dark:text-neutral-100 dark:hover:border-zinc-500 dark:hover:bg-zinc-700'
      }`}
    >
      {identity ? (
        <IdentityAvatar userKey={identity.user_key} size={36} />
      ) : (
        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full border-2 border-dashed border-current">
          <FingerPrintIcon className="h-5 w-5" aria-hidden="true" />
        </span>
      )}
      <span className="min-w-0">
        <span className="block truncate text-sm font-bold">
          {identity ? identity.profile.name : t('identity.navCreate')}
        </span>
        <span className="block truncate text-[11px] opacity-70">{t('identity.navLabel')}</span>
      </span>
    </button>
  );
}
