import React, { useEffect, useRef, useState } from 'react';
import { CheckIcon, ComputerDesktopIcon } from '@heroicons/react/24/outline';

import { useI18n } from '../i18n';
import { fetchPeers, type ControlledPeer } from '../lib/api';
import type { ChatSummary } from '../types/api';

export const LOCAL_MACHINE = 'local';

export interface Machine {
  id: string;
  name: string;
  online: boolean;
  route?: 'direct' | 'relay' | null;
}

/** The user's other computers, as the roster made them peers. */
export function useOwnMachines(): Machine[] {
  const [machines, setMachines] = useState<Machine[]>([]);
  useEffect(() => {
    let alive = true;
    void fetchPeers().then((peers: ControlledPeer[]) => {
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

/** The computers that hold at least one of these chats, this one first. */
export function machinesInChats(chats: ChatSummary[]): Machine[] {
  const seen = new Map<string, Machine>();
  for (const chat of chats) {
    if (chat.machine && !seen.has(chat.machine.id)) {
      seen.set(chat.machine.id, {
        id: chat.machine.id,
        name: chat.machine.name,
        online: chat.machine.online !== false,
      });
    }
  }
  return [...seen.values()].sort((a, b) => a.name.localeCompare(b.name));
}

export function chatOnMachine(chat: ChatSummary, machineId: string | null): boolean {
  if (!machineId) return true;
  if (machineId === LOCAL_MACHINE) return !chat.machine;
  return chat.machine?.id === machineId;
}

/** A chat that runs on another computer names it, small, beside its title. */
export function MachineTag({ chat }: { chat: ChatSummary }): React.ReactElement | null {
  const { t } = useI18n();
  if (!chat.machine) return null;
  const offline = chat.machine.online === false;
  return (
    <span
      title={offline ? t('machines.offlineTitle', { name: chat.machine.name }) : chat.machine.name}
      className={`inline-flex max-w-[5.5rem] shrink-0 items-center gap-0.5 border px-1 text-[9px] font-bold leading-[14px] ${
        offline
          ? 'border-neutral-300 text-neutral-400 dark:border-zinc-600 dark:text-neutral-500'
          : 'border-neutral-400 text-neutral-600 dark:border-zinc-500 dark:text-neutral-300'
      }`}
    >
      <ComputerDesktopIcon className="h-2.5 w-2.5 shrink-0 stroke-2" aria-hidden="true" />
      <span className="truncate">{chat.machine.name}</span>
    </span>
  );
}

/** Variant A: a row of chips under the list header. */
export function MachineFilterChips({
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
    { id: null, label: t('machines.all') },
    { id: LOCAL_MACHINE, label: t('machines.thisComputer') },
    ...machines.map((machine) => ({ id: machine.id, label: machine.name })),
  ];
  return (
    <div
      role="group"
      aria-label={t('machines.filterLabel')}
      className="flex flex-wrap gap-1 px-3 pb-2"
    >
      {options.map((option) => {
        const on = value === option.id;
        return (
          <button
            key={option.id ?? 'all'}
            type="button"
            aria-pressed={on}
            onClick={() => onChange(option.id)}
            className={`border px-1.5 py-0.5 text-[10px] font-bold transition-colors ${
              on
                ? 'border-brutal-black bg-brutal-black text-white dark:border-white dark:bg-white dark:text-brutal-black'
                : 'border-neutral-300 text-neutral-600 hover:border-brutal-black hover:text-brutal-black dark:border-zinc-600 dark:text-neutral-300 dark:hover:border-white dark:hover:text-white'
            }`}
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}

/** Variant B: a machine section inside the list's organize menu. */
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

/** Which computer a new chat runs on; fixed once the first message is sent. */
export function MachinePicker(): React.ReactElement | null {
  const { t } = useI18n();
  const machines = useOwnMachines();
  const [picked, setPicked] = useState<string>(LOCAL_MACHINE);
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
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
  const current = all.find((machine) => machine.id === picked) ?? all[0];
  const status = (machine: Machine): string =>
    machine.id === LOCAL_MACHINE
      ? t('machines.here')
      : !machine.online
        ? t('machines.offline')
        : machine.route === 'relay'
          ? t('machines.viaRelay')
          : t('machines.sameNetwork');
  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
        className={`inline-flex max-w-full items-center gap-2 border-2 border-brutal-black px-3 py-1.5 text-xs font-extrabold uppercase tracking-wider dark:text-white hover:bg-brutal-yellow ${
          current.id === LOCAL_MACHINE
            ? 'bg-white dark:bg-zinc-800'
            : 'bg-brutal-yellow text-brutal-black'
        }`}
      >
        <ComputerDesktopIcon className="h-3.5 w-3.5 stroke-[2.5]" aria-hidden="true" />
        <span className="shrink-0 opacity-60">{t('machines.runOn')}</span>
        <span className="min-w-0 truncate">{current.name}</span>
        <svg
          className={`h-3 w-3 transition-transform ${open ? 'rotate-180' : ''}`}
          fill="none"
          stroke="currentColor"
          viewBox="0 0 24 24"
          strokeWidth={3}
          aria-hidden="true"
        >
          <path strokeLinecap="round" strokeLinejoin="round" d="M19 9l-7 7-7-7" />
        </svg>
      </button>
      {open && (
        <div
          role="menu"
          className="absolute left-1/2 top-full z-30 mt-1 w-64 -translate-x-1/2 border-2 border-brutal-black bg-white text-left shadow-brutal-overlay dark:bg-zinc-800"
        >
          {all.map((machine) => (
            <button
              key={machine.id}
              type="button"
              role="menuitemradio"
              aria-checked={machine.id === current.id}
              disabled={!machine.online}
              onClick={() => {
                setPicked(machine.id);
                setOpen(false);
              }}
              className={`flex w-full items-center gap-2 px-3 py-2 text-left disabled:cursor-not-allowed disabled:opacity-40 ${
                machine.id === current.id
                  ? 'bg-brutal-yellow text-brutal-black'
                  : 'hover:bg-neutral-100 dark:text-white dark:hover:bg-zinc-700'
              }`}
            >
              <span className="min-w-0 flex-1">
                <span className="block truncate text-xs font-bold">{machine.name}</span>
                <span className="block text-[10px] opacity-60">{status(machine)}</span>
              </span>
              {machine.id === current.id && <CheckIcon className="h-4 w-4 stroke-[2.5]" />}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

/** Which of the prototype layouts to show; only for comparing them. */
export function machineListVariant(): 'A' | 'B' | 'C' {
  try {
    const saved = localStorage.getItem('suzent-machine-list-variant');
    return saved === 'B' || saved === 'C' ? saved : 'A';
  } catch {
    return 'A';
  }
}
