import React, { useEffect, useRef, useState } from 'react';
import {
  CheckIcon,
  ChevronUpDownIcon,
  Cog6ToothIcon,
  FingerPrintIcon,
} from '@heroicons/react/24/outline';

import { useBackendHealth } from '../../hooks/useBackendHealth';
import { useI18n } from '../../i18n';
import {
  computerUsable,
  getLocalApiBase,
  shownComputer,
  showComputer,
  type ControlledPeer,
  type IdentityPreset,
  type UserIdentity,
} from '../../lib/api';
import { isWeb } from '../../lib/runtime';
import { IdentityAvatar } from '../identity/IdentityAvatar';
import { onIdentityChanged } from '../identity/identityEvents';

interface Computer {
  id: string | null;
  name: string;
  online: boolean;
  route?: 'direct' | 'relay' | null;
}

const HEALTH_DOT: Record<string, string> = {
  checking: 'bg-neutral-400',
  online: 'bg-brutal-green',
  offline: 'bg-brutal-red',
};

function routeDot(computer: Computer): string {
  if (!computer.online) return 'bg-neutral-300 dark:bg-zinc-600';
  return computer.route === 'relay' ? 'bg-brutal-blue' : 'bg-brutal-green';
}

/** Who the user is and which computer the app shows; reads this computer only. */
function useAccount(): {
  identity: UserIdentity | null;
  myPreset: IdentityPreset | undefined;
  computers: Computer[];
} {
  const [identity, setIdentity] = useState<UserIdentity | null>(null);
  const [peers, setPeers] = useState<ControlledPeer[]>([]);
  useEffect(() => {
    const base = getLocalApiBase();
    const load = () => {
      fetch(`${base}/identity`)
        .then((res) => (res.ok ? res.json() : null))
        .then((state) => setIdentity(state?.identity ?? null))
        .catch(() => setIdentity(null));
      fetch(`${base}/nodes/peers`)
        .then((res) => (res.ok ? res.json() : { peers: [] }))
        .then((data) => setPeers(data.peers ?? []))
        .catch(() => setPeers([]));
    };
    load();
    return onIdentityChanged(load);
  }, []);
  return {
    identity,
    myPreset: identity?.devices.find((device) => device.this_device)?.preset,
    computers: peers
      .filter((peer) => peer.device_key)
      .map((peer) => ({
        id: peer.peer_id,
        name: peer.name,
        online: !!peer.online,
        route: peer.route,
      })),
  };
}

/**
 * The sidebar's last row: the user's avatar, name, and active computer switcher
 * on the left, paired with a standalone settings icon button on the bottom-right.
 * The drop-up menu lists computers/hosts only.
 */
export function AccountFooter({
  onOpenSettings,
}: {
  onOpenSettings: () => void;
}): React.ReactElement {
  const { t } = useI18n();
  const health = useBackendHealth();
  const { identity, myPreset, computers } = useAccount();
  const [open, setOpen] = useState(false);
  const [switching, setSwitching] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const ref = useRef<HTMLDivElement>(null);
  const shown = shownComputer();

  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => {
      if (!ref.current?.contains(event.target as Node)) setOpen(false);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', escape);
    return () => {
      document.removeEventListener('mousedown', close);
      document.removeEventListener('keydown', escape);
    };
  }, [open]);

  const here: Computer = { id: null, name: t('account.thisComputer'), online: true };
  const all = [here, ...computers];
  const current = all.find((computer) => computer.id === shown) ?? here;
  const canSwitch = myPreset === 'full';
  const hasMenu = computers.length > 0 || !!shown;

  const pick = async (computer: Computer): Promise<void> => {
    if (computer.id === shown) {
      setOpen(false);
      return;
    }
    setError(null);
    if (computer.id) {
      setSwitching(computer.id);
      if (!(await computerUsable(computer.id))) {
        setSwitching(null);
        setError(t('account.unreachable', { name: computer.name }));
        return;
      }
    }
    showComputer(computer.id, computer.id ? computer.name : undefined);
  };

  const subtitle = shown ? (
    <span className="flex min-w-0 items-center gap-1 text-[10px] font-bold text-brutal-black dark:text-white">
      <span className={`h-1.5 w-1.5 shrink-0 ${routeDot(current)}`} aria-hidden="true" />
      <span className="truncate">{t('account.showing', { name: current.name })}</span>
    </span>
  ) : isWeb() ? (
    <span
      className="flex min-w-0 items-center gap-1 text-[10px] text-neutral-500 dark:text-neutral-400"
      title={`${window.location.host} - ${t(`console.health.${health}`)}`}
    >
      <span
        className={`h-1.5 w-1.5 shrink-0 rounded-full ${HEALTH_DOT[health]}`}
        aria-hidden="true"
      />
      <span className="truncate font-mono">{window.location.host}</span>
      <span className="sr-only">{t(`console.health.${health}`)}</span>
    </span>
  ) : computers.length > 0 ? (
    <span className="flex min-w-0 items-center gap-1 text-[10px] text-neutral-500 dark:text-neutral-400">
      <span className={`h-1.5 w-1.5 shrink-0 ${routeDot(here)}`} aria-hidden="true" />
      <span className="truncate">{here.name}</span>
    </span>
  ) : null;

  return (
    <div
      ref={ref}
      className="relative z-20 shrink-0 border-t border-neutral-200 dark:border-zinc-700"
    >
      {open && (
        <div
          role="menu"
          className="absolute bottom-full left-2 right-2 mb-1 border border-neutral-300 bg-white text-zinc-900 shadow-lg dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-100"
        >
          <div className="border-b border-neutral-100 px-3 py-1.5 text-[11px] font-medium text-neutral-500 dark:border-zinc-800 dark:text-zinc-400">
            {t('account.computers')}
          </div>
          {all.map((computer) => {
            const selected = computer.id === current.id;
            const disabled =
              !selected && (!computer.online || (computer.id !== null && !canSwitch));
            return (
              <button
                key={computer.id ?? 'here'}
                type="button"
                role="menuitemradio"
                aria-checked={selected}
                disabled={disabled || switching !== null}
                onClick={() => void pick(computer)}
                className={`flex w-full items-center gap-2 px-3 py-2 text-left transition-colors disabled:cursor-not-allowed disabled:opacity-40 ${
                  selected
                    ? 'bg-neutral-100 text-zinc-900 dark:bg-zinc-800 dark:text-white'
                    : 'hover:bg-neutral-50 dark:hover:bg-zinc-800/60'
                }`}
              >
                <span className={`h-1.5 w-1.5 shrink-0 ${routeDot(computer)}`} aria-hidden="true" />
                <span className="min-w-0 flex-1 truncate text-xs font-medium">{computer.name}</span>
                {switching !== null && switching === computer.id ? (
                  <span className="text-[10px] opacity-60">{t('account.connecting')}</span>
                ) : !computer.online ? (
                  <span className="text-[10px] opacity-60">{t('account.offline')}</span>
                ) : computer.route === 'relay' ? (
                  <span className="text-[10px] opacity-60">{t('account.viaRelay')}</span>
                ) : null}
                {selected && <CheckIcon className="h-3.5 w-3.5 shrink-0 stroke-[2.25]" />}
              </button>
            );
          })}
          {!canSwitch && computers.length > 0 && (
            <p className="px-3 pb-2 pt-1 text-[10px] leading-snug text-neutral-500 dark:text-neutral-400">
              {t('account.needsFull')}
            </p>
          )}
          {error && (
            <p className="px-3 pb-2 pt-1 text-[10px] font-bold leading-snug text-brutal-red">
              {error}
            </p>
          )}
        </div>
      )}
      <div
        className={`flex h-[52px] w-full items-center gap-1 pr-2 transition-colors ${
          shown ? 'bg-yellow-50 dark:bg-zinc-700' : 'bg-white dark:bg-zinc-800'
        }`}
      >
        <button
          type="button"
          aria-haspopup={hasMenu ? 'menu' : undefined}
          aria-expanded={hasMenu ? open : undefined}
          onClick={() => (hasMenu ? setOpen((value) => !value) : onOpenSettings())}
          title={hasMenu ? t('account.computers') : t('sidebar.settings')}
          className={`group flex h-full min-w-0 flex-1 items-center gap-2.5 pl-3 pr-2 text-left transition-colors ${
            shown
              ? 'hover:bg-yellow-100 dark:hover:bg-zinc-600'
              : 'hover:bg-neutral-50 dark:hover:bg-zinc-700/80'
          }`}
        >
          {identity ? (
            <IdentityAvatar userKey={identity.user_key} size={28} />
          ) : (
            <span className="flex h-7 w-7 shrink-0 items-center justify-center text-neutral-500 dark:text-neutral-400">
              <FingerPrintIcon className="h-5 w-5" aria-hidden="true" />
            </span>
          )}
          <span className="min-w-0 flex-1">
            <span className="block truncate text-xs font-bold text-neutral-700 group-hover:text-brutal-black dark:text-neutral-200 dark:group-hover:text-white">
              {identity ? identity.profile.name : t('account.thisComputer')}
            </span>
            {subtitle}
          </span>
          {hasMenu && (
            <ChevronUpDownIcon
              className="h-3.5 w-3.5 shrink-0 text-neutral-400 transition-colors group-hover:text-neutral-600 dark:group-hover:text-neutral-200"
              aria-hidden="true"
            />
          )}
        </button>

        <button
          type="button"
          onClick={() => {
            setOpen(false);
            onOpenSettings();
          }}
          aria-label={t('sidebar.settings')}
          title={t('sidebar.settings')}
          className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-neutral-500 transition-colors dark:text-neutral-400 ${
            shown
              ? 'hover:bg-yellow-200/70 hover:text-brutal-black dark:hover:bg-zinc-600 dark:hover:text-white'
              : 'hover:bg-neutral-200/75 hover:text-brutal-black dark:hover:bg-zinc-700 dark:hover:text-white'
          }`}
        >
          <Cog6ToothIcon className="h-[18px] w-[18px] stroke-[1.9]" aria-hidden="true" />
        </button>
      </div>
    </div>
  );
}
