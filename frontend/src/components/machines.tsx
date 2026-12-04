import React from 'react';
import {
  CheckIcon,
  ChevronUpDownIcon,
  Cog6ToothIcon,
  ComputerDesktopIcon,
} from '@heroicons/react/24/outline';

import { useI18n } from '../i18n';
import { fetchIdentity, fetchPeers, type UserIdentity } from '../lib/api';
import { IdentityAvatar } from './identity/IdentityAvatar';

export const LOCAL_MACHINE = 'local';

export interface Machine {
  id: string;
  name: string;
  online: boolean;
  route?: 'direct' | 'relay' | null;
}

/** The computers that hold at least one of these chats, this one first. */
export function machinesIn(items: { machine?: MachineRef | null }[]): Machine[] {
  const seen = new Map<string, Machine>();
  for (const item of items) {
    if (item.machine && !seen.has(item.machine.id)) {
      seen.set(item.machine.id, {
        id: item.machine.id,
        name: item.machine.name,
        online: item.machine.online !== false,
      });
    }
  }
  return [...seen.values()].sort((a, b) => a.name.localeCompare(b.name));
}

export function onMachine(
  item: { machine?: MachineRef | null },
  machineId: string | null
): boolean {
  if (!machineId) return true;
  if (machineId === LOCAL_MACHINE) return !item.machine;
  return item.machine?.id === machineId;
}

type MachineRef = { id: string; name: string; online?: boolean };

/** A project on another computer names it, small, beside its name. */
export function MachineTag({
  machine,
}: {
  machine?: MachineRef | null;
}): React.ReactElement | null {
  const { t } = useI18n();
  if (!machine) return null;
  const offline = machine.online === false;
  return (
    <span
      title={offline ? t('machines.offlineTitle', { name: machine.name }) : machine.name}
      className={`inline-flex max-w-[5.5rem] shrink-0 items-center gap-0.5 border px-1 text-[9px] font-bold leading-[14px] ${
        offline
          ? 'border-neutral-300 text-neutral-400 dark:border-zinc-600 dark:text-neutral-500'
          : 'border-neutral-400 text-neutral-600 dark:border-zinc-500 dark:text-neutral-300'
      }`}
    >
      <ComputerDesktopIcon className="h-2.5 w-2.5 shrink-0 stroke-2" aria-hidden="true" />
      <span className="truncate">{machine.name}</span>
    </span>
  );
}

/** Projects grouped by the computer that holds them, this one first. */
export function projectsByMachine<T extends { machine?: MachineRef | null }>(
  projects: T[]
): { machine: MachineRef | null; projects: T[] }[] {
  const local = projects.filter((project) => !project.machine);
  const remote = new Map<string, { machine: MachineRef; projects: T[] }>();
  for (const project of projects) {
    if (!project.machine) continue;
    const bucket = remote.get(project.machine.id) ?? { machine: project.machine, projects: [] };
    bucket.projects.push(project);
    remote.set(project.machine.id, bucket);
  }
  return [
    { machine: null, projects: local },
    ...[...remote.values()].sort((a, b) => a.machine.name.localeCompare(b.machine.name)),
  ].filter((section) => section.projects.length > 0);
}

/** A section heading for one computer's projects. */
export function MachineHeading({ machine }: { machine: MachineRef | null }): React.ReactElement {
  const { t } = useI18n();
  const online = !machine || machine.online !== false;
  return (
    <div className="flex items-center gap-1.5 px-2 pb-0.5 pt-2 text-[10px] font-extrabold tracking-[0.08em] text-neutral-400 dark:text-neutral-500">
      <span
        className={`h-1.5 w-1.5 shrink-0 ${online ? 'bg-green-600' : 'bg-neutral-300'}`}
        aria-hidden="true"
      />
      <span className="truncate">{machine ? machine.name : t('machines.thisComputer')}</span>
      {!online && <span>· {t('machines.offline')}</span>}
    </div>
  );
}

/** A computer filter inside the list's organize menu. */
export function MachineMenuSection({
  machines,
  value,
  onChange,
}: {
  machines: Machine[];
  value: string | null;
  onChange: (id: string | null) => void;
}): React.ReactElement | null {
  const { t } = useI18n();
  if (machines.length === 0) return null;
  const options: { id: string | null; label: string }[] = [
    { id: null, label: t('machines.allComputers') },
    { id: LOCAL_MACHINE, label: t('machines.thisComputer') },
    ...machines.map((machine) => ({ id: machine.id, label: machine.name })),
  ];
  return (
    <>
      <div role="separator" className="my-1 h-px bg-neutral-200 dark:bg-zinc-700" />
      <div className="px-3 py-1.5 text-[9px] font-extrabold uppercase tracking-[0.14em] text-neutral-400 dark:text-neutral-500">
        {t('machines.sectionTitle')}
      </div>
      {options.map((option) => (
        <button
          key={option.id ?? 'all'}
          type="button"
          role="menuitemradio"
          aria-checked={value === option.id}
          onClick={() => onChange(option.id)}
          className="flex w-full items-center gap-2 px-3 py-2 text-left text-xs font-bold text-brutal-black hover:bg-brutal-yellow dark:text-white dark:hover:text-brutal-black"
        >
          <span className="flex h-4 w-4 items-center justify-center">
            {value === option.id && <CheckIcon className="h-4 w-4 stroke-[2.5]" />}
          </span>
          {option.label}
        </button>
      ))}
    </>
  );
}

/** Which of the prototype layouts to show; only for comparing them. */
export type MachineListVariant =
  'tags' | 'sections' | 'footer' | 'header' | 'avatarSplit' | 'avatarMenu';

export function machineListVariant(): MachineListVariant {
  try {
    const saved = localStorage.getItem('suzent-machine-list-variant');
    return saved === 'sections' ||
      saved === 'footer' ||
      saved === 'header' ||
      saved === 'avatarSplit' ||
      saved === 'avatarMenu'
      ? saved
      : 'tags';
  } catch {
    return 'tags';
  }
}

let currentMachine: string = LOCAL_MACHINE;
const machineListeners = new Set<() => void>();

/** The computer whose projects the sidebar shows, shared by the switcher and the list. */
export function useCurrentMachine(): [string, (id: string) => void] {
  const value = React.useSyncExternalStore(
    (listener) => {
      machineListeners.add(listener);
      return () => machineListeners.delete(listener);
    },
    () => currentMachine
  );
  const set = React.useCallback((id: string) => {
    currentMachine = id;
    machineListeners.forEach((listener) => listener());
  }, []);
  return [value, set];
}

/** The user's other computers, as the roster made them peers. */
export function useOwnMachines(): Machine[] {
  const [machines, setMachines] = React.useState<Machine[]>([]);
  React.useEffect(() => {
    let alive = true;
    void fetchPeers().then((peers) => {
      if (!alive) return;
      setMachines(
        peers
          .filter((peer) => peer.device_key)
          .map((peer) => ({
            id: peer.peer_id,
            name: peer.name,
            online: !!peer.online,
            route: peer.route,
          }))
      );
    });
    return () => {
      alive = false;
    };
  }, []);
  return machines;
}

/** Switches the whole sidebar between the user's computers, like a workspace. */
export function ComputerSwitcher({
  placement,
}: {
  placement: 'footer' | 'header';
}): React.ReactElement | null {
  const { t } = useI18n();
  const machines = useOwnMachines();
  const [current, setCurrent] = useCurrentMachine();
  const [open, setOpen] = React.useState(false);
  const ref = React.useRef<HTMLDivElement>(null);
  React.useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => {
      if (!ref.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, [open]);
  if (machines.length === 0) return null;
  const all: Machine[] = [
    { id: LOCAL_MACHINE, name: t('machines.thisComputer'), online: true },
    ...machines,
  ];
  const selected = all.find((machine) => machine.id === current) ?? all[0];
  const status = (machine: Machine): string =>
    machine.id === LOCAL_MACHINE
      ? t('machines.here')
      : !machine.online
        ? t('machines.offline')
        : machine.route === 'relay'
          ? t('machines.viaRelay')
          : t('machines.sameNetwork');
  const dot = (machine: Machine): string =>
    !machine.online
      ? 'bg-neutral-300'
      : machine.route === 'relay'
        ? 'bg-brutal-blue'
        : 'bg-green-600';
  const footer = placement === 'footer';
  return (
    <div
      ref={ref}
      className={`relative ${footer ? 'shrink-0 border-t border-neutral-200 dark:border-zinc-700' : ''}`}
    >
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
        className={
          footer
            ? 'flex h-[44px] w-full items-center gap-2.5 bg-white px-4 text-left hover:bg-neutral-50 dark:bg-zinc-800 dark:hover:bg-zinc-700/80'
            : 'inline-flex items-center gap-1 text-[10px] font-extrabold tracking-[0.08em] text-neutral-500 hover:text-brutal-black dark:text-neutral-400 dark:hover:text-white'
        }
      >
        {footer && (
          <ComputerDesktopIcon
            className="h-[18px] w-[18px] shrink-0 text-neutral-500"
            aria-hidden="true"
          />
        )}
        <span className={`h-1.5 w-1.5 shrink-0 ${dot(selected)}`} aria-hidden="true" />
        <span className={footer ? 'min-w-0 flex-1 truncate text-xs font-bold' : 'truncate'}>
          {selected.name}
        </span>
        {footer && <span className="text-[10px] text-neutral-400">{status(selected)}</span>}
        <svg
          className={`h-3 w-3 shrink-0 transition-transform ${open ? '' : 'rotate-180'}`}
          fill="none"
          stroke="currentColor"
          viewBox="0 0 24 24"
          strokeWidth={3}
          aria-hidden="true"
        >
          <path strokeLinecap="round" strokeLinejoin="round" d="M5 15l7-7 7 7" />
        </svg>
      </button>
      {open && (
        <div
          role="menu"
          className={`absolute z-40 w-64 border-2 border-brutal-black bg-white text-brutal-black normal-case tracking-normal shadow-brutal-overlay dark:bg-zinc-800 dark:text-white ${
            footer ? 'bottom-full left-2 mb-1' : 'left-0 top-full mt-1'
          }`}
        >
          <div className="px-3 py-1.5 text-[9px] font-extrabold uppercase tracking-[0.14em] text-neutral-400">
            {t('machines.switchTitle')}
          </div>
          {all.map((machine) => (
            <button
              key={machine.id}
              type="button"
              role="menuitemradio"
              aria-checked={machine.id === selected.id}
              disabled={!machine.online}
              onClick={() => {
                setCurrent(machine.id);
                setOpen(false);
              }}
              className={`flex w-full items-center gap-2 px-3 py-2 text-left disabled:cursor-not-allowed disabled:opacity-40 ${
                machine.id === selected.id
                  ? 'bg-brutal-yellow text-brutal-black'
                  : 'hover:bg-neutral-100 dark:text-white dark:hover:bg-zinc-700'
              }`}
            >
              <span className={`h-1.5 w-1.5 shrink-0 ${dot(machine)}`} aria-hidden="true" />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-xs font-bold">{machine.name}</span>
                <span className="block text-[10px] opacity-60">{status(machine)}</span>
              </span>
              {machine.id === selected.id && <CheckIcon className="h-4 w-4 stroke-[2.5]" />}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

/** The sidebar's last row: who you are, which computer you are on, and settings. */
export function AccountFooter({
  layout,
  onOpenSettings,
}: {
  layout: 'split' | 'menu';
  onOpenSettings: () => void;
}): React.ReactElement {
  const { t } = useI18n();
  const machines = useOwnMachines();
  const [current, setCurrent] = useCurrentMachine();
  const [identity, setIdentity] = React.useState<UserIdentity | null>(null);
  const [open, setOpen] = React.useState(false);
  const ref = React.useRef<HTMLDivElement>(null);
  React.useEffect(() => {
    void fetchIdentity()
      .then((state) => setIdentity(state.identity))
      .catch(() => setIdentity(null));
  }, []);
  React.useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => {
      if (!ref.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, [open]);
  const all: Machine[] = [
    { id: LOCAL_MACHINE, name: t('machines.thisComputer'), online: true },
    ...machines,
  ];
  const selected = all.find((machine) => machine.id === current) ?? all[0];
  const dot = (machine: Machine): string =>
    !machine.online
      ? 'bg-neutral-300'
      : machine.route === 'relay'
        ? 'bg-brutal-blue'
        : 'bg-green-600';
  const avatar = identity ? (
    <IdentityAvatar userKey={identity.user_key} size={28} />
  ) : (
    <span className="h-7 w-7 shrink-0 rounded-full border-2 border-dashed border-neutral-400" />
  );
  const name = identity?.profile.name ?? t('sidebar.settings');
  const machineList = all.map((machine) => (
    <button
      key={machine.id}
      type="button"
      role="menuitemradio"
      aria-checked={machine.id === selected.id}
      disabled={!machine.online}
      onClick={() => {
        setCurrent(machine.id);
        setOpen(false);
      }}
      className={`flex w-full items-center gap-2 px-3 py-2 text-left disabled:cursor-not-allowed disabled:opacity-40 ${
        machine.id === selected.id
          ? 'bg-brutal-yellow text-brutal-black'
          : 'hover:bg-neutral-100 dark:text-white dark:hover:bg-zinc-700'
      }`}
    >
      <span className={`h-1.5 w-1.5 shrink-0 ${dot(machine)}`} aria-hidden="true" />
      <span className="min-w-0 flex-1 truncate text-xs font-bold">{machine.name}</span>
      {!machine.online && <span className="text-[10px] opacity-60">{t('machines.offline')}</span>}
      {machine.id === selected.id && <CheckIcon className="h-4 w-4 stroke-[2.5]" />}
    </button>
  ));
  const menu = open && (
    <div
      role="menu"
      className="absolute bottom-full left-2 right-2 z-40 mb-1 border-2 border-brutal-black bg-white text-brutal-black shadow-brutal-overlay dark:bg-zinc-800 dark:text-white"
    >
      {machines.length > 0 && (
        <>
          <div className="px-3 py-1.5 text-[9px] font-extrabold uppercase tracking-[0.14em] text-neutral-400">
            {t('machines.switchTitle')}
          </div>
          {machineList}
        </>
      )}
      {layout === 'menu' && (
        <>
          <div role="separator" className="my-1 h-px bg-neutral-200 dark:bg-zinc-700" />
          <button
            type="button"
            role="menuitem"
            onClick={() => {
              setOpen(false);
              onOpenSettings();
            }}
            className="flex w-full items-center gap-2 px-3 py-2 text-left text-xs font-bold hover:bg-brutal-yellow hover:text-brutal-black"
          >
            <Cog6ToothIcon className="h-4 w-4 stroke-2" aria-hidden="true" />
            {t('sidebar.settings')}
          </button>
        </>
      )}
    </div>
  );
  if (layout === 'menu') {
    return (
      <div ref={ref} className="relative shrink-0 border-t border-neutral-200 dark:border-zinc-700">
        {menu}
        <button
          type="button"
          aria-haspopup="menu"
          aria-expanded={open}
          onClick={() => setOpen((value) => !value)}
          className="flex h-[52px] w-full items-center gap-2.5 bg-white px-3 text-left hover:bg-neutral-50 dark:bg-zinc-800 dark:hover:bg-zinc-700/80"
        >
          {avatar}
          <span className="min-w-0 flex-1">
            <span className="block truncate text-xs font-bold dark:text-white">{name}</span>
            {machines.length > 0 && (
              <span className="flex items-center gap-1 text-[10px] text-neutral-500">
                <span className={`h-1.5 w-1.5 shrink-0 ${dot(selected)}`} aria-hidden="true" />
                <span className="truncate">{selected.name}</span>
              </span>
            )}
          </span>
          <ChevronUpDownIcon className="h-4 w-4 shrink-0 text-neutral-400" aria-hidden="true" />
        </button>
      </div>
    );
  }
  return (
    <div
      ref={ref}
      className="relative flex h-[52px] shrink-0 items-center gap-1 border-t border-neutral-200 bg-white px-2 dark:border-zinc-700 dark:bg-zinc-800"
    >
      {menu}
      <button
        type="button"
        onClick={onOpenSettings}
        title={t('sidebar.settings')}
        className="flex min-w-0 flex-1 items-center gap-2.5 px-1 py-1.5 text-left hover:bg-neutral-100 dark:hover:bg-zinc-700"
      >
        {avatar}
        <span className="min-w-0 truncate text-xs font-bold dark:text-white">{name}</span>
      </button>
      {machines.length > 0 && (
        <button
          type="button"
          aria-haspopup="menu"
          aria-expanded={open}
          onClick={() => setOpen((value) => !value)}
          className="flex max-w-[50%] shrink-0 items-center gap-1.5 border border-neutral-300 px-2 py-1 text-[11px] font-bold text-neutral-600 hover:border-brutal-black hover:text-brutal-black dark:border-zinc-600 dark:text-neutral-300"
        >
          <span className={`h-1.5 w-1.5 shrink-0 ${dot(selected)}`} aria-hidden="true" />
          <span className="truncate">{selected.name}</span>
          <ChevronUpDownIcon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        </button>
      )}
    </div>
  );
}
