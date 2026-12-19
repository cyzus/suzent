import React, { useCallback, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';

import { useI18n } from '../../i18n';
import { getApiBase, shownComputer } from '../../lib/api';
import { isDesktop, openExternal, openUrl } from '../../lib/desktop';
import { pickHostDirectory } from '../../lib/hostPathPicker';
import { isImeComposing } from '../../lib/ime';
import { BrutalButton } from '../BrutalButton';
import { Badge, SectionCardHeader, SettingsCard } from './SettingsCard';
import { VaultRemoteSection } from './VaultRemoteSection';

export interface NotebookDevice {
  name: string;
  thisDevice: boolean;
  tidiedAt: string | null;
  lastLog: string | null;
}

export interface NotebookStatus {
  path: string;
  exists: boolean;
  isDefault: boolean;
  provider: string | null;
  obsidian: boolean;
  gitRemote?: boolean;
  conflicts: number;
  onlineOnly: number;
  devices: NotebookDevice[];
  switching: boolean;
}

type FolderKind = 'current' | 'empty' | 'suzent' | 'obsidian' | 'other';
type MergeMode = 'merge' | 'use_theirs';

export interface FolderInspection {
  path: string;
  kind: FolderKind;
  pages: number;
  provider: string | null;
  last_device: string | null;
}

interface MergeReport {
  copied: number;
  unchanged: number;
  merged: number;
  conflict_copies: string[];
  kept_in_backup: string[];
  backup: string | null;
}

type Notice = { text: string; tone: 'ok' | 'error' };

const PROVIDER_NAMES: Record<string, string> = {
  onedrive: 'OneDrive',
  icloud: 'iCloud Drive',
  dropbox: 'Dropbox',
  google_drive: 'Google Drive',
  nutstore: 'Nutstore',
  nextcloud: 'Nextcloud',
  syncthing: 'Syncthing',
};
// Services that can leave files online-only until something opens them.
const ON_DEMAND_PROVIDERS = new Set(['onedrive', 'icloud', 'dropbox', 'google_drive']);

async function postJson<T>(path: string, body: unknown): Promise<T> {
  const response = await fetch(`${getApiBase()}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data?.error || response.statusText);
  return data as T;
}

function FolderIcon(): React.ReactElement {
  return (
    <svg
      aria-hidden="true"
      className="h-5 w-5"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      viewBox="0 0 24 24"
    >
      <path
        strokeLinecap="round"
        strokeLinejoin="round"
        d="M3 7a2 2 0 012-2h4l2 2h8a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2z"
      />
    </svg>
  );
}

/** Pick a folder, look at it, and move the notebook there once the user confirms. */
function useNotebookMove(onMoved: (status: NotebookStatus) => void): {
  inspection: FolderInspection | null;
  moving: boolean;
  notice: Notice | null;
  setNotice: (notice: Notice | null) => void;
  chooseFolder: () => Promise<void>;
  move: (mode: MergeMode) => Promise<void>;
  cancel: () => void;
} {
  const { t } = useI18n();
  const [inspection, setInspection] = useState<FolderInspection | null>(null);
  const [moving, setMoving] = useState(false);
  const [notice, setNotice] = useState<Notice | null>(null);

  const summarize = (report: MergeReport): string => {
    const parts = [t('settings.data.notebook.movedDone')];
    if (report.conflict_copies.length > 0) {
      parts.push(
        t('settings.data.notebook.movedConflicts', {
          count: String(report.conflict_copies.length),
        })
      );
    }
    if (report.backup) {
      parts.push(t('settings.data.notebook.movedBackup', { path: report.backup }));
    }
    return parts.join(' ');
  };

  const chooseFolder = async (): Promise<void> => {
    setNotice(null);
    let selected: string | string[] | null;
    try {
      selected = await pickHostDirectory({ multiple: false });
    } catch (err) {
      console.error('Failed to pick a notebook folder', err);
      return;
    }
    const path = Array.isArray(selected) ? selected[0] : selected;
    if (!path) return;
    try {
      const found = await postJson<FolderInspection>('/memory/notebook/inspect', { path });
      if (found.kind === 'current') {
        setNotice({ text: t('settings.data.notebook.alreadyHere'), tone: 'ok' });
        return;
      }
      setInspection(found);
    } catch (err) {
      setNotice({ text: err instanceof Error ? err.message : String(err), tone: 'error' });
    }
  };

  const move = async (mode: MergeMode): Promise<void> => {
    if (!inspection) return;
    setMoving(true);
    try {
      const result = await postJson<{ report: MergeReport; status: NotebookStatus }>(
        '/memory/notebook/location',
        { path: inspection.path, mode }
      );
      setInspection(null);
      setNotice({ text: summarize(result.report), tone: 'ok' });
      onMoved(result.status);
    } catch (err) {
      setNotice({ text: err instanceof Error ? err.message : String(err), tone: 'error' });
    } finally {
      setMoving(false);
    }
  };

  return {
    inspection,
    moving,
    notice,
    setNotice,
    chooseFolder,
    move,
    cancel: () => setInspection(null),
  };
}

function NoticeBox({ notice }: { notice: Notice }): React.ReactElement {
  return (
    <div
      role="status"
      className={`mt-4 border p-3 text-sm ${notice.tone === 'error' ? 'border-red-300 bg-red-50 text-red-800 dark:bg-red-400/10 dark:text-red-300 dark:border-red-400/25' : 'border-emerald-200 bg-emerald-50 text-emerald-900 dark:bg-emerald-400/10 dark:text-emerald-300 dark:border-emerald-400/25'}`}
    >
      {notice.text}
    </div>
  );
}

/**
 * Optional first-run prompt: a second computer joins the notebook the first one
 * keeps in a synced folder, so it starts with the memory the user already has.
 */
export function NotebookJoinPrompt(): React.ReactElement {
  const { t } = useI18n();
  const [joined, setJoined] = useState(false);
  const { inspection, moving, notice, chooseFolder, move, cancel } = useNotebookMove(() =>
    setJoined(true)
  );
  return (
    <div className="space-y-3 border border-neutral-200 p-5 dark:border-zinc-700">
      <p className="text-sm font-bold">{t('onboarding.notebookQuestion')}</p>
      <p className="text-xs leading-relaxed text-neutral-500 dark:text-neutral-400">
        {t('onboarding.notebookHint')}
      </p>
      {!joined && (
        <BrutalButton type="button" size="sm" surface="flat" onClick={() => void chooseFolder()}>
          {t('onboarding.notebookChoose')}
        </BrutalButton>
      )}
      {notice && <NoticeBox notice={notice} />}
      {inspection && (
        <NotebookMoveDialog
          inspection={inspection}
          currentIsDefault
          busy={moving}
          onCancel={cancel}
          onConfirm={(mode) => void move(mode)}
        />
      )}
    </div>
  );
}

export function NotebookSection(): React.ReactElement {
  const { t } = useI18n();
  const [status, setStatus] = useState<NotebookStatus | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const { inspection, moving, notice, setNotice, chooseFolder, move, cancel } =
    useNotebookMove(setStatus);

  const refresh = useCallback(async () => {
    try {
      const response = await fetch(`${getApiBase()}/memory/notebook`);
      if (!response.ok) throw new Error(response.statusText);
      setStatus((await response.json()) as NotebookStatus);
      setLoadError(null);
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : String(err));
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const openFolder = async (): Promise<void> => {
    try {
      await postJson('/memory/notebook/open', {});
    } catch (err) {
      setNotice({ text: err instanceof Error ? err.message : String(err), tone: 'error' });
    }
  };

  const openInObsidian = async (): Promise<void> => {
    if (!status) return;
    const url = `obsidian://open?path=${encodeURIComponent(status.path)}`;
    if (!isDesktop()) return openUrl(url);
    try {
      await openExternal(url);
    } catch {
      setNotice({ text: t('settings.data.notebook.obsidianFailed'), tone: 'error' });
    }
  };

  const providerName = status?.provider
    ? (PROVIDER_NAMES[status.provider] ?? status.provider)
    : null;

  return (
    <SettingsCard>
      <SectionCardHeader
        icon={<FolderIcon />}
        iconTone="black"
        title={t('settings.data.notebook.title')}
        description={t('settings.data.notebook.description')}
        actions={
          providerName ? (
            <Badge tone="blue">
              {t('settings.data.notebook.syncedBy', { name: providerName })}
            </Badge>
          ) : status?.gitRemote ? (
            <Badge tone="blue">{t('settings.data.notebook.syncedByGit')}</Badge>
          ) : status ? (
            <Badge>{t('settings.data.notebook.localOnly')}</Badge>
          ) : null
        }
      />

      {loadError && !status && (
        <p className="text-sm text-brutal-red dark:text-red-300">{loadError}</p>
      )}

      {status && (
        <div className="space-y-4">
          <div className="break-all border border-neutral-200 bg-neutral-50 px-3 py-2 font-mono text-xs dark:border-zinc-700 dark:bg-zinc-950">
            {status.path}
          </div>

          <div className="flex flex-wrap gap-2">
            <BrutalButton
              type="button"
              size="sm"
              surface="flat"
              onClick={() => void openFolder()}
              disabled={!status.exists || !!shownComputer()}
              title={shownComputer() ? t('account.revealElsewhere') : undefined}
            >
              {t('settings.data.notebook.openFolder')}
            </BrutalButton>
            {status.exists && status.obsidian && !shownComputer() && (
              <BrutalButton
                type="button"
                size="sm"
                surface="flat"
                onClick={() => void openInObsidian()}
              >
                {t('settings.data.notebook.openObsidian')}
              </BrutalButton>
            )}
            <BrutalButton
              type="button"
              size="sm"
              surface="flat"
              onClick={() => void chooseFolder()}
              disabled={moving || status.switching}
            >
              {t('settings.data.notebook.change')}
            </BrutalButton>
          </div>

          {status.provider && ON_DEMAND_PROVIDERS.has(status.provider) && (
            <p className="text-xs leading-relaxed text-neutral-600 dark:text-neutral-400">
              {t('settings.data.notebook.keepOnDevice', { name: providerName ?? '' })}
            </p>
          )}

          <NotebookStatusLine status={status} onChoose={() => void chooseFolder()} />

          {status.devices.length > 0 && <DeviceList devices={status.devices} />}

          <VaultRemoteSection cloudProvider={status.exists ? providerName : null} />
        </div>
      )}

      {notice && <NoticeBox notice={notice} />}

      {inspection && status && (
        <NotebookMoveDialog
          inspection={inspection}
          currentIsDefault={status.isDefault}
          busy={moving}
          onCancel={cancel}
          onConfirm={(mode) => void move(mode)}
        />
      )}
    </SettingsCard>
  );
}

function NotebookStatusLine({
  status,
  onChoose,
}: {
  status: NotebookStatus;
  onChoose: () => void;
}): React.ReactElement {
  const { t } = useI18n();
  let dot = 'bg-emerald-500/80 dark:bg-emerald-400/80';
  let alert = false;
  let text =
    status.devices.length > 1
      ? t('settings.data.notebook.statusOkShared', { count: String(status.devices.length) })
      : t('settings.data.notebook.statusOk');
  if (!status.exists) {
    dot = 'bg-red-500';
    alert = true;
    text = t('settings.data.notebook.statusMissing');
  } else if (status.conflicts > 0) {
    dot = 'bg-amber-500';
    alert = true;
    text = t('settings.data.notebook.statusConflicts', { count: String(status.conflicts) });
  } else if (status.onlineOnly > 0) {
    dot = 'bg-neutral-500 dark:bg-zinc-400';
    alert = true;
    text = t('settings.data.notebook.statusOnlineOnly', { count: String(status.onlineOnly) });
  }
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs">
      <span aria-hidden="true" className={`h-2 w-2 shrink-0 rounded-full ${dot}`} />
      <span
        className={
          alert
            ? 'font-medium text-neutral-900 dark:text-white'
            : 'text-neutral-600 dark:text-zinc-400'
        }
      >
        {text}
      </span>
      {!status.exists && (
        <BrutalButton type="button" size="xs" surface="flat" onClick={onChoose}>
          {t('settings.data.notebook.chooseAgain')}
        </BrutalButton>
      )}
    </div>
  );
}

function DeviceList({ devices }: { devices: NotebookDevice[] }): React.ReactElement {
  const { t } = useI18n();
  const when = (device: NotebookDevice): string => {
    if (device.tidiedAt) {
      return t('settings.data.notebook.tidiedAt', {
        time: new Date(device.tidiedAt).toLocaleString(),
      });
    }
    if (device.lastLog) return t('settings.data.notebook.lastNote', { date: device.lastLog });
    return t('settings.data.notebook.notTidied');
  };
  return (
    <div className="space-y-2">
      <h4 className="text-xs font-medium text-neutral-500 dark:text-zinc-400">
        {t('settings.data.notebook.devicesTitle')}
      </h4>
      <ul className="divide-y divide-neutral-200 border border-neutral-200 dark:divide-zinc-800 dark:border-zinc-700">
        {devices.map((device) => (
          <li
            key={device.name}
            className="flex flex-wrap items-center gap-2 px-3 py-2 text-xs"
          >
            <span className="font-mono font-medium text-neutral-900 dark:text-white">
              {device.name}
            </span>
            {device.thisDevice && (
              <Badge tone="green">{t('settings.data.notebook.thisDevice')}</Badge>
            )}
            <span className="ml-auto text-xs text-neutral-500 dark:text-zinc-400">
              {when(device)}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

interface NotebookMoveDialogProps {
  inspection: FolderInspection;
  currentIsDefault: boolean;
  busy: boolean;
  onCancel: () => void;
  onConfirm: (mode: MergeMode) => void;
}

export function NotebookMoveDialog({
  inspection,
  currentIsDefault,
  busy,
  onCancel,
  onConfirm,
}: NotebookMoveDialogProps): React.ReactElement {
  const { t } = useI18n();
  const [mode, setMode] = useState<MergeMode>('merge');
  const cardRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (isImeComposing(e)) return;
      if (e.key === 'Escape' && !busy) onCancel();
    };
    document.addEventListener('keydown', onKey);
    const focus = setTimeout(() => {
      cardRef.current?.querySelector<HTMLButtonElement>('button[data-primary="true"]')?.focus();
    }, 0);
    return () => {
      document.removeEventListener('keydown', onKey);
      clearTimeout(focus);
    };
  }, [busy, onCancel]);

  const kind = inspection.kind;
  const pages = String(inspection.pages);
  const headline =
    kind === 'empty'
      ? t('settings.data.notebook.move.emptyHeadline')
      : kind === 'suzent'
        ? inspection.last_device
          ? t('settings.data.notebook.move.suzentHeadlineDevice', {
              pages,
              device: inspection.last_device,
            })
          : t('settings.data.notebook.move.suzentHeadline', { pages })
        : kind === 'obsidian'
          ? t('settings.data.notebook.move.obsidianHeadline', { pages })
          : t('settings.data.notebook.move.otherHeadline', { pages });
  const body =
    kind === 'empty'
      ? t('settings.data.notebook.move.emptyBody')
      : kind === 'suzent'
        ? t('settings.data.notebook.move.suzentBody')
        : t('settings.data.notebook.move.folderBody');
  const leaveBehind = currentIsDefault
    ? t('settings.data.notebook.move.oldDefault')
    : t('settings.data.notebook.move.oldKept');
  const confirmLabel =
    kind === 'empty'
      ? t('settings.data.notebook.move.confirmMove')
      : kind === 'suzent' && mode === 'use_theirs'
        ? t('settings.data.notebook.move.confirmUse')
        : kind === 'suzent'
          ? t('settings.data.notebook.move.confirmMerge')
          : t('settings.data.notebook.move.confirmUse');

  const choices: { mode: MergeMode; label: string; desc: string }[] = [
    {
      mode: 'merge',
      label: t('settings.data.notebook.move.mergeLabel'),
      desc: t('settings.data.notebook.move.mergeDesc'),
    },
    {
      mode: 'use_theirs',
      label: t('settings.data.notebook.move.theirsLabel'),
      desc: t('settings.data.notebook.move.theirsDesc'),
    },
  ];

  return createPortal(
    <div
      className="fixed inset-0 z-9998 flex items-center justify-center p-4"
      style={{ backgroundColor: 'rgba(0,0,0,0.4)' }}
      onMouseDown={(e) => {
        if (e.target === e.currentTarget && !busy) onCancel();
      }}
    >
      <div
        ref={cardRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="notebook-move-title"
        className="w-full max-w-xl border border-neutral-300 bg-white shadow-xl dark:border-zinc-600 dark:bg-zinc-900 dark:text-white"
      >
        <div className="space-y-2 border-b border-neutral-200 px-5 py-4 dark:border-zinc-700">
          <h2 id="notebook-move-title" className="text-base font-extrabold uppercase">
            {t('settings.data.notebook.move.title')}
          </h2>
          <div className="break-all border border-neutral-200 bg-neutral-50 px-3 py-2 font-mono text-xs dark:border-zinc-700 dark:bg-zinc-950">
            {inspection.path}
          </div>
        </div>

        <div className="space-y-4 px-5 py-4 text-sm leading-relaxed">
          <div>
            <p className="font-bold">{headline}</p>
            <p className="mt-1 text-neutral-700 dark:text-neutral-300">{body}</p>
          </div>

          {kind === 'suzent' && (
            <fieldset className="space-y-2">
              <legend className="sr-only">{t('settings.data.notebook.move.chooseLegend')}</legend>
              {choices.map((choice) => (
                <label
                  key={choice.mode}
                  className={`flex cursor-pointer items-start gap-3 border px-3 py-2 transition-colors ${mode === choice.mode ? 'border-neutral-900 bg-neutral-100 dark:border-zinc-300 dark:bg-zinc-800' : 'border-neutral-200 dark:border-zinc-700'}`}
                >
                  <input
                    type="radio"
                    name="notebook-merge-mode"
                    className="mt-1 accent-neutral-900 dark:accent-zinc-200"
                    checked={mode === choice.mode}
                    onChange={() => setMode(choice.mode)}
                  />
                  <span>
                    <span className="block font-bold">{choice.label}</span>
                    <span className="block text-xs text-neutral-600 dark:text-neutral-400">
                      {choice.desc}
                    </span>
                  </span>
                </label>
              ))}
            </fieldset>
          )}

          <ul className="list-disc space-y-1 pl-5 text-xs text-neutral-700 dark:text-neutral-300">
            {kind !== 'empty' && mode === 'merge' && (
              <li>{t('settings.data.notebook.move.neverOverwrite')}</li>
            )}
            <li>{leaveBehind}</li>
            <li>{t('settings.data.notebook.move.localStays')}</li>
          </ul>
        </div>

        <div className="flex justify-end gap-2 border-t border-neutral-200 px-5 py-3 dark:border-zinc-700">
          <BrutalButton type="button" size="sm" surface="flat" onClick={onCancel} disabled={busy}>
            {t('settings.data.notebook.move.cancel')}
          </BrutalButton>
          <BrutalButton
            type="button"
            size="sm"
            variant="primary"
            data-primary="true"
            onClick={() => onConfirm(kind === 'suzent' ? mode : 'merge')}
            disabled={busy}
          >
            {busy ? t('settings.data.notebook.move.working') : confirmLabel}
          </BrutalButton>
        </div>
      </div>
    </div>,
    document.body
  );
}
