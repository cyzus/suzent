import { resourcePaths } from '../lib/resourceAPI.generated';
import React, { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import {
  ClockIcon,
  FolderIcon,
  FolderPlusIcon,
  HomeIcon,
  PlusIcon,
  XMarkIcon,
} from '@heroicons/react/24/outline';
import type { Project } from '../types/api';
import { useI18n } from '../i18n';
import { isImeComposing } from '../lib/ime';
import { getApiBase } from '../lib/api';
import { pickHostDirectory } from '../lib/hostPathPicker';
import { readFolderHistory, rememberFolders } from '../lib/folderHistory';

export interface ProjectSettingsUpdate {
  name?: string;
  workingDirectory?: string | null;
  extraFolders?: string[];
}

interface ProjectSettingsDialogProps {
  project: Project;
  /** System projects (Home, Social) keep their name. */
  canRename: boolean;
  onSave: (update: ProjectSettingsUpdate) => Promise<{ success: boolean; error?: string }>;
  onClose: () => void;
  /** Extra data-* attributes stamped on the dialog root (e.g. for outside-click whitelisting). */
  rootDataAttrs?: Record<string, string>;
}

const SECTION_LABEL_CLASS =
  'block text-xs font-medium text-neutral-500 dark:text-zinc-400';
const ADD_BUTTON_CLASS =
  'flex items-center justify-center gap-1.5 w-full px-3 py-2 text-xs font-medium border border-dashed border-neutral-300 dark:border-zinc-700 text-neutral-700 dark:text-zinc-200 bg-white dark:bg-zinc-900 hover:border-neutral-400 hover:bg-neutral-50 dark:hover:border-zinc-500 dark:hover:bg-zinc-800 transition-colors focus:outline-hidden';

const MAX_SUGGESTIONS = 5;

/** System projects keep their name. */
export const SYSTEM_PROJECT_SLUGS: ReadonlySet<string> = new Set(['default', 'social']);

const folderName = (path: string): string => path.split(/[/\\]/).filter(Boolean).pop() || path;

const sameFolders = (a: string[], b: string[]): boolean =>
  a.length === b.length && a.every((value, index) => value === b[index]);

/**
 * Per-project settings. The first folder is the project's working directory,
 * the default cwd for every chat in it; the other folders are mounted for those
 * chats. A chat that has its own working directory keeps it.
 */
export const ProjectSettingsDialog: React.FC<ProjectSettingsDialogProps> = ({
  project,
  canRename,
  onSave,
  onClose,
  rootDataAttrs,
}) => {
  const { t } = useI18n();
  const initialFolders = [
    ...(project.workingDirectory ? [project.workingDirectory] : []),
    ...(project.extraFolders ?? []).filter((path) => path !== project.workingDirectory),
  ];
  const [name, setName] = useState(project.name);
  const [folders, setFolders] = useState<string[]>(initialFolders);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [projectFolders, setProjectFolders] = useState<string[]>([]);
  const nameRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetch(`${getApiBase()}${resourcePaths.projectFolders(project.id)}`)
      .then((res) => (res.ok ? res.json() : { folders: [] }))
      .then((data: { folders?: string[] }) => {
        if (!cancelled) setProjectFolders(data.folders ?? []);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [project.id]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (isImeComposing(e)) return;
      if (e.key === 'Escape') onClose();
    };
    document.addEventListener('keydown', onKey);
    const focus = setTimeout(() => nameRef.current?.focus(), 0);
    return () => {
      document.removeEventListener('keydown', onKey);
      clearTimeout(focus);
    };
  }, [onClose]);

  const addFolders = (paths: string[]) => {
    rememberFolders(paths);
    setFolders((prev) => [...prev, ...paths.filter((path) => path && !prev.includes(path))]);
  };
  const chooseFolders = async () => {
    try {
      const selected = await pickHostDirectory({ multiple: true });
      if (!selected) return;
      addFolders(Array.isArray(selected) ? selected : [selected]);
    } catch (err) {
      console.error('Failed to pick a host folder', err);
    }
  };

  // Folders to offer for adding: ones this project's chats used, then recent
  // picks from anywhere, leaving out what the project already has.
  const [recentFolders] = useState(() => readFolderHistory().map((item) => item.path));
  const suggestions = [
    ...projectFolders.map((path) => ({ path, recent: false })),
    ...recentFolders
      .filter((path) => !projectFolders.includes(path))
      .map((path) => ({ path, recent: true })),
  ]
    .filter(({ path }) => !folders.includes(path))
    .slice(0, MAX_SUGGESTIONS);
  const removeFolder = (index: number) => setFolders((prev) => prev.filter((_, i) => i !== index));
  const makePrimary = (index: number) =>
    setFolders((prev) => [prev[index], ...prev.filter((_, i) => i !== index)]);

  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    const update: ProjectSettingsUpdate = {};
    const trimmedName = name.trim();
    if (canRename && trimmedName && trimmedName !== project.name) update.name = trimmedName;
    if (!sameFolders(folders, initialFolders)) {
      update.workingDirectory = folders[0] ?? null;
      update.extraFolders = folders.slice(1);
    }
    if (Object.keys(update).length === 0) {
      onClose();
      return;
    }
    setSaving(true);
    setError(null);
    const result = await onSave(update);
    setSaving(false);
    if (result.success) onClose();
    else setError(result.error || t('projectSettings.saveFailed'));
  };

  const dialog = (
    <div
      className="fixed inset-0 z-9998 flex items-center justify-center p-4 animate-brutal-drop"
      style={{ backgroundColor: 'rgba(0,0,0,0.4)' }}
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      {...(rootDataAttrs || {})}
    >
      <form
        role="dialog"
        aria-modal="true"
        aria-labelledby="project-settings-title"
        onSubmit={save}
        className="relative flex max-h-full w-full max-w-lg flex-col border border-neutral-300 bg-white shadow-xl dark:border-zinc-700 dark:bg-zinc-900"
      >
        <div className="flex items-start gap-3 border-b border-neutral-200 bg-white px-5 py-4 dark:border-zinc-800 dark:bg-zinc-900">
          <div className="min-w-0 flex-1">
            <h2
              id="project-settings-title"
              className="text-sm font-semibold text-zinc-900 dark:text-zinc-100"
            >
              {t('projectSettings.title')}
            </h2>
            <p className="mt-0.5 truncate text-xs text-neutral-500 dark:text-zinc-400">
              {project.name}
            </p>
          </div>
          <button
            type="button"
            aria-label={t('common.cancel')}
            onClick={onClose}
            className="-mr-1 p-1 text-neutral-500 transition-colors hover:bg-neutral-100 hover:text-zinc-900 focus:outline-hidden dark:text-zinc-400 dark:hover:bg-zinc-800 dark:hover:text-zinc-100"
          >
            <XMarkIcon className="h-4 w-4" strokeWidth={2} />
          </button>
        </div>

        <div className="min-h-0 flex-1 space-y-5 overflow-y-auto px-5 py-5">
          {canRename && (
            <label className="block space-y-1.5">
              <span className={SECTION_LABEL_CLASS}>{t('projectSettings.name')}</span>
              <input
                ref={nameRef}
                value={name}
                onChange={(event) => setName(event.target.value)}
                className="w-full min-w-0 border border-neutral-300 bg-white px-3 py-2 text-sm text-zinc-900 transition-colors focus:border-neutral-500 focus:outline-hidden dark:border-zinc-700 dark:bg-zinc-950 dark:text-zinc-100 dark:focus:border-zinc-500"
              />
            </label>
          )}

          <section className="space-y-2.5">
            <div>
              <span className={SECTION_LABEL_CLASS}>{t('projectSettings.folders')}</span>
              <p className="mt-1 text-xs leading-relaxed text-neutral-500 dark:text-zinc-400">
                {t('projectSettings.foldersHelp')}
              </p>
            </div>

            {folders.length === 0 ? (
              <p className="border border-neutral-200 bg-neutral-50/70 px-3 py-4 text-center text-xs text-neutral-500 dark:border-zinc-800 dark:bg-zinc-800/40 dark:text-zinc-400">
                {t('projectSettings.noFolders')}
              </p>
            ) : (
              <ul className="divide-y divide-neutral-200 border border-neutral-200 dark:divide-zinc-800 dark:border-zinc-800">
                {folders.map((path, index) => {
                  const primary = index === 0;
                  return (
                    <li
                      key={path}
                      className={`group flex items-center gap-2.5 px-3 py-2.5 ${
                        primary
                          ? 'bg-neutral-50/90 dark:bg-zinc-800/50'
                          : 'bg-white dark:bg-zinc-900'
                      }`}
                    >
                      {primary ? (
                        <HomeIcon
                          className="h-4 w-4 shrink-0 text-zinc-700 dark:text-zinc-300"
                          strokeWidth={1.75}
                        />
                      ) : (
                        <FolderIcon
                          className="h-4 w-4 shrink-0 text-neutral-400 dark:text-zinc-500"
                          strokeWidth={1.75}
                        />
                      )}
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-2">
                          <span className="truncate text-xs font-medium text-zinc-900 dark:text-zinc-100">
                            {folderName(path)}
                          </span>
                          {primary && (
                            <span className="shrink-0 bg-zinc-900 px-1.5 py-0.5 text-[10px] font-medium text-white dark:bg-zinc-100 dark:text-zinc-900">
                              {t('projectSettings.workingDirectory')}
                            </span>
                          )}
                        </div>
                        <div
                          className="mt-0.5 truncate font-mono text-[11px] text-neutral-500 dark:text-zinc-400"
                          title={path}
                          dir="rtl"
                        >
                          <bdi>{path}</bdi>
                        </div>
                      </div>
                      {!primary && (
                        <button
                          type="button"
                          onClick={() => makePrimary(index)}
                          className="shrink-0 border border-neutral-200 bg-white px-2 py-1 text-[11px] font-medium text-neutral-600 opacity-0 transition-all hover:border-neutral-400 hover:bg-neutral-100 hover:text-zinc-900 focus:opacity-100 focus:outline-hidden group-hover:opacity-100 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-300 dark:hover:border-zinc-500 dark:hover:bg-zinc-800 dark:hover:text-zinc-100"
                        >
                          {t('projectSettings.makePrimary')}
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => removeFolder(index)}
                        aria-label={`${t('projectSettings.removeFolder')}: ${folderName(path)}`}
                        title={t('projectSettings.removeFolder')}
                        className="flex h-7 w-7 shrink-0 items-center justify-center text-neutral-400 transition-colors hover:bg-brutal-red/10 hover:text-brutal-red focus:outline-hidden dark:text-zinc-500 dark:hover:bg-brutal-red/15"
                      >
                        <XMarkIcon className="h-4 w-4" strokeWidth={2} />
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}

            {suggestions.length > 0 && (
              <div className="pt-1.5">
                <span className={SECTION_LABEL_CLASS}>{t('projectSettings.suggestions')}</span>
                <ul className="mt-1.5 divide-y divide-neutral-200 border-y border-neutral-200 dark:divide-zinc-800 dark:border-zinc-800">
                  {suggestions.map(({ path, recent }) => {
                    const Icon = recent ? ClockIcon : FolderIcon;
                    return (
                      <li key={path}>
                        <button
                          type="button"
                          onClick={() => addFolders([path])}
                          title={
                            recent
                              ? t('folderContext.recentFolders')
                              : t('folderContext.projectFolders')
                          }
                          className="group flex w-full items-center gap-2.5 px-1.5 py-2 text-left transition-colors hover:bg-neutral-50 focus:bg-neutral-50 focus:outline-hidden dark:hover:bg-zinc-800/70 dark:focus:bg-zinc-800/70"
                        >
                          <Icon className="h-4 w-4 shrink-0 text-neutral-400 group-hover:text-zinc-700 dark:text-zinc-500 dark:group-hover:text-zinc-200" />
                          <span className="shrink-0 text-xs text-zinc-800 dark:text-zinc-200">
                            {folderName(path)}
                          </span>
                          <span
                            className="min-w-0 flex-1 truncate font-mono text-[10.5px] text-neutral-500 dark:text-zinc-400"
                            dir="rtl"
                          >
                            <bdi>{path}</bdi>
                          </span>
                          <PlusIcon
                            className="h-3.5 w-3.5 shrink-0 text-neutral-400 group-hover:text-zinc-800 dark:text-zinc-500 dark:group-hover:text-zinc-100"
                            strokeWidth={2}
                          />
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </div>
            )}

            <button type="button" onClick={chooseFolders} className={ADD_BUTTON_CLASS}>
              <FolderPlusIcon className="h-4 w-4" strokeWidth={1.75} />
              {suggestions.length > 0
                ? t('folderContext.chooseDifferent')
                : t('projectSettings.addFolder')}
            </button>

            <p className="text-[11px] leading-relaxed text-neutral-500 dark:text-zinc-400">
              {t('projectSettings.chatOverrideNote')}
            </p>
          </section>

          {error && (
            <p
              role="alert"
              className="border border-brutal-red/40 bg-red-50/70 px-3 py-2 text-xs text-brutal-red dark:bg-red-950/20"
            >
              {error}
            </p>
          )}
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-neutral-200 px-5 py-3 dark:border-zinc-800">
          <button
            type="button"
            onClick={onClose}
            className="border border-neutral-300 bg-white px-3.5 py-1.5 text-xs font-medium text-neutral-700 transition-colors hover:border-neutral-400 hover:bg-neutral-50 focus:outline-hidden dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-200 dark:hover:border-zinc-500 dark:hover:bg-zinc-800"
          >
            {t('common.cancel')}
          </button>
          <button
            type="submit"
            disabled={saving}
            className="border border-zinc-900 bg-zinc-900 px-4 py-1.5 text-xs font-medium text-white transition-colors hover:bg-zinc-800 focus:outline-hidden disabled:opacity-45 dark:border-zinc-100 dark:bg-zinc-100 dark:text-zinc-900 dark:hover:bg-zinc-200"
          >
            {t('projectSettings.save')}
          </button>
        </div>
      </form>
    </div>
  );

  return createPortal(dialog, document.body);
};
