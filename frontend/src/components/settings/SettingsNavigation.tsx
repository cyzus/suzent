import React from 'react';
import {
  SpeakerWaveIcon,
  AdjustmentsHorizontalIcon,
  BoltIcon,
  ChartBarIcon,
  ChatBubbleLeftRightIcon,
  CircleStackIcon,
  ClockIcon,
  BellIcon,
  ComputerDesktopIcon,
  Cog6ToothIcon,
  CpuChipIcon,
  FingerPrintIcon,
  GlobeAltIcon,
  InformationCircleIcon,
  PaintBrushIcon,
  PuzzlePieceIcon,
  ServerStackIcon,
  ShareIcon,
  ShieldCheckIcon,
  WrenchScrewdriverIcon,
  XMarkIcon,
} from '@heroicons/react/24/outline';

import { useI18n } from '../../i18n';
import { BrutalIconButton } from '../BrutalButton';
import { BrutalSelect } from '../BrutalSelect';
import { isWeb } from '../../lib/runtime';
import { IdentityNavItem } from './IdentityNavItem';
import { shownComputer, shownComputerName } from '../../lib/api';

export type SettingsCategory =
  | 'providers'
  | 'roles'
  | 'audio'
  | 'memory'
  | 'automation'
  | 'social'
  | 'mcp'
  | 'acp-agents'
  | 'plugins'
  | 'identity'
  | 'devices'
  | 'mesh'
  | 'appearance'
  | 'notifications'
  | 'service'
  | 'browser'
  | 'security'
  | 'usage'
  | 'ops'
  | 'about';

/** Every category id, for tests that check the console's list against it. */
export const SETTINGS_CATEGORY_IDS: readonly SettingsCategory[] = [
  'providers',
  'roles',
  'audio',
  'memory',
  'automation',
  'social',
  'mcp',
  'acp-agents',
  'plugins',
  'identity',
  'devices',
  'mesh',
  'appearance',
  'notifications',
  'service',
  'browser',
  'security',
  'usage',
  'ops',
  'about',
];

type CategoryDefinition = {
  id: SettingsCategory;
  labelKey: string;
  icon: React.ComponentType<React.SVGProps<SVGSVGElement>>;
  /** Driven by Tauri commands, so it has nothing to show in a browser. */
  desktopOnly?: boolean;
  /** The browser's answer to a desktop-only category, read over HTTP instead. */
  webOnly?: boolean;
  /** Settings of this app, not of a backend, so hidden while another computer is shown. */
  localOnly?: boolean;
};

type CategoryGroup = {
  id: 'account' | 'agent' | 'connections' | 'application';
  labelKey: string;
  categories: CategoryDefinition[];
};

const ALL_CATEGORY_GROUPS: CategoryGroup[] = [
  {
    // Who the user is, shown as their avatar above the other groups.
    id: 'account',
    labelKey: 'settings.groups.account',
    categories: [
      { id: 'identity', labelKey: 'settings.categories.identity', icon: FingerPrintIcon },
    ],
  },
  {
    id: 'agent',
    labelKey: 'settings.groups.agent',
    categories: [
      { id: 'providers', labelKey: 'settings.categories.providers', icon: ServerStackIcon },
      { id: 'roles', labelKey: 'settings.categories.roles', icon: AdjustmentsHorizontalIcon },
      { id: 'audio', labelKey: 'speech.title', icon: SpeakerWaveIcon },
      { id: 'memory', labelKey: 'settings.categories.memory', icon: CircleStackIcon },
      { id: 'automation', labelKey: 'settings.categories.automation', icon: ClockIcon },
    ],
  },
  {
    id: 'connections',
    labelKey: 'settings.groups.connections',
    categories: [
      { id: 'social', labelKey: 'settings.categories.social', icon: ChatBubbleLeftRightIcon },
      { id: 'mcp', labelKey: 'settings.categories.services', icon: WrenchScrewdriverIcon },
      { id: 'plugins', labelKey: 'settings.categories.plugins', icon: PuzzlePieceIcon },
      {
        id: 'browser',
        labelKey: 'settings.browser.title',
        icon: GlobeAltIcon,
        // The /browser/* routes gate on local_setup_request, which trusts only
        // the Tauri origins and the Vite dev origin -- the same-origin web UI
        // is rejected, so the tab could only report 403s.
        desktopOnly: true,
      },
      { id: 'acp-agents', labelKey: 'settings.categories.acpAgents', icon: BoltIcon },
      { id: 'devices', labelKey: 'settings.categories.devices', icon: ComputerDesktopIcon },
      { id: 'mesh', labelKey: 'settings.categories.mesh', icon: ShareIcon },
    ],
  },
  {
    id: 'application',
    labelKey: 'settings.groups.application',
    categories: [
      {
        id: 'appearance',
        labelKey: 'settings.categories.appearance',
        icon: PaintBrushIcon,
        localOnly: true,
      },
      {
        id: 'notifications',
        labelKey: 'settings.categories.notifications',
        icon: BellIcon,
        localOnly: true,
      },
      {
        id: 'service',
        labelKey: 'settings.categories.service',
        icon: CpuChipIcon,
        desktopOnly: true,
        localOnly: true,
      },
      // The background service tab drives Tauri commands; a browser asks the
      // same questions of the host over /ops/*.
      { id: 'ops', labelKey: 'console.nav.ops', icon: CpuChipIcon, webOnly: true },
      { id: 'security', labelKey: 'settings.categories.security', icon: ShieldCheckIcon },
      { id: 'usage', labelKey: 'settings.categories.usage', icon: ChartBarIcon },
      { id: 'about', labelKey: 'settings.categories.about', icon: InformationCircleIcon },
    ],
  },
];

/** Which computer these settings belong to, while another one is shown. */
function ShownComputerNote(): React.ReactElement | null {
  const { t } = useI18n();
  if (!shownComputer()) return null;
  return (
    <div
      role="status"
      className="flex items-center gap-2 border border-amber-300 bg-amber-50 px-2 py-1.5 text-amber-900 dark:border-amber-500/40 dark:bg-amber-950/30 dark:text-amber-200"
    >
      <ComputerDesktopIcon className="h-4 w-4 shrink-0 stroke-2" aria-hidden="true" />
      <span className="min-w-0">
        <span className="block text-[10px] font-bold uppercase tracking-[0.12em] opacity-70">
          {t('account.settingsOf')}
        </span>
        <span className="block truncate text-xs font-bold">
          {shownComputerName() ?? t('account.otherComputer')}
        </span>
      </span>
    </div>
  );
}

function isAvailable(category: CategoryDefinition, web: boolean): boolean {
  if (category.localOnly && shownComputer()) return false;
  return web ? !category.desktopOnly : !category.webOnly;
}

/** Whether this shell has a page for the category. */
export function isCategoryAvailable(id: SettingsCategory): boolean {
  const category = ALL_CATEGORY_GROUPS.flatMap((group) => group.categories).find(
    (candidate) => candidate.id === id
  );
  return category !== undefined && isAvailable(category, isWeb());
}

/** The label and icon a category is listed with. */
export function categoryDefinition(id: SettingsCategory): CategoryDefinition | undefined {
  return ALL_CATEGORY_GROUPS.flatMap((group) => group.categories).find(
    (candidate) => candidate.id === id
  );
}

// Computed per render rather than at module load: `isWeb()` reads `window`,
// which does not exist when a test or a build tool merely imports this file.
export function visibleCategoryGroups(): CategoryGroup[] {
  const web = isWeb();
  return ALL_CATEGORY_GROUPS.map((group) => ({
    ...group,
    categories: group.categories.filter((category) => isAvailable(category, web)),
  })).filter((group) => group.categories.length > 0);
}

interface SettingsNavigationProps {
  activeCategory: SettingsCategory;
  onCategoryChange: (category: SettingsCategory) => void;
  onClose: () => void;
  embedded?: boolean;
}

function SettingsTitle({ onClose }: { onClose: () => void }): React.ReactElement {
  const { t } = useI18n();

  return (
    <div className="flex h-12 shrink-0 items-center justify-between gap-3 border-b border-neutral-200 dark:border-zinc-800 bg-white px-4 text-brutal-black dark:bg-zinc-900 dark:text-white">
      <div className="flex min-w-0 items-center gap-2.5">
        <Cog6ToothIcon className="h-5 w-5 shrink-0 stroke-2" aria-hidden="true" />
        <h1 className="truncate font-brutal text-lg font-bold uppercase tracking-tight">
          {t('settings.title')}
        </h1>
      </div>
      <BrutalIconButton
        type="button"
        onClick={onClose}
        label={t('common.close')}
        className="-mr-1.5 shrink-0 text-neutral-600 dark:text-zinc-300"
      >
        <XMarkIcon className="h-5 w-5 stroke-2" aria-hidden="true" />
      </BrutalIconButton>
    </div>
  );
}

export function SettingsNavigation({
  activeCategory,
  onCategoryChange,
  onClose,
  embedded = false,
}: SettingsNavigationProps): React.ReactElement {
  const { t } = useI18n();
  const groups = visibleCategoryGroups();

  return (
    <aside
      className={
        embedded
          ? 'flex h-full min-h-0 flex-col bg-white dark:bg-zinc-800'
          : 'hidden w-60 shrink-0 flex-col border-r border-neutral-200 dark:border-zinc-700 bg-white dark:bg-zinc-800 md:flex lg:w-64'
      }
    >
      <SettingsTitle onClose={onClose} />
      <nav
        className="flex-1 overflow-y-auto px-3 py-3 scrollbar-thin"
        aria-label={t('settings.title')}
      >
        <div className="space-y-3">
          {groups.map((group) =>
            group.id === 'account' ? (
              <div key={group.id} className="space-y-2">
                <IdentityNavItem
                  active={activeCategory === 'identity'}
                  onSelect={() => onCategoryChange('identity')}
                />
                <ShownComputerNote />
              </div>
            ) : (
              <section key={group.id} aria-labelledby={`settings-group-${group.id}`}>
                <h2
                  id={`settings-group-${group.id}`}
                  className="mb-1.5 px-2 font-mono text-[10px] font-bold uppercase tracking-[0.18em] text-neutral-500 dark:text-neutral-400"
                >
                  {t(group.labelKey)}
                </h2>
                <div className="space-y-0.5">
                  {group.categories.map(({ id, labelKey, icon: Icon }) => {
                    const active = activeCategory === id;
                    return (
                      <button
                        key={id}
                        type="button"
                        onClick={() => onCategoryChange(id)}
                        aria-current={active ? 'page' : undefined}
                        className={`group flex w-full items-center gap-3 border-l-2 px-3 py-1.5 text-left text-sm transition-colors ${
                          active
                            ? 'border-neutral-900 bg-neutral-200/80 font-semibold text-neutral-900 dark:border-zinc-200 dark:bg-zinc-700/80 dark:text-white'
                            : 'border-transparent font-medium text-neutral-700 hover:bg-neutral-100 dark:text-neutral-200 dark:hover:bg-zinc-800/70'
                        }`}
                      >
                        <Icon className="h-5 w-5 shrink-0" aria-hidden="true" />
                        <span className="min-w-0 truncate">{t(labelKey)}</span>
                      </button>
                    );
                  })}
                </div>
              </section>
            )
          )}
        </div>
      </nav>
    </aside>
  );
}

export function SettingsMobileNavigation({
  activeCategory,
  onCategoryChange,
  onClose,
  embedded = false,
}: SettingsNavigationProps): React.ReactElement {
  const { t } = useI18n();
  const options = visibleCategoryGroups().flatMap((group) =>
    group.categories.map((category) => ({
      value: category.id,
      label: t(category.labelKey),
      group: t(group.labelKey),
    }))
  );

  return (
    <div
      className={`shrink-0 border-b border-neutral-200 dark:border-zinc-700 bg-white dark:bg-zinc-800 ${embedded ? '' : 'md:hidden'}`}
    >
      <SettingsTitle onClose={onClose} />
      <div className="space-y-2 p-3">
        <ShownComputerNote />
        <BrutalSelect
          value={activeCategory}
          onChange={(value) => onCategoryChange(value as SettingsCategory)}
          options={options}
          label={t('settings.category')}
          buttonClassName="py-2"
        />
      </div>
    </div>
  );
}
