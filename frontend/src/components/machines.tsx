import React from 'react';
import { CheckIcon, ComputerDesktopIcon } from '@heroicons/react/24/outline';

import { useI18n } from '../i18n';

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
export function machineListVariant(): 'tags' | 'sections' {
  try {
    return localStorage.getItem('suzent-machine-list-variant') === 'sections' ? 'sections' : 'tags';
  } catch {
    return 'tags';
  }
}
