import React from 'react';
import { useI18n } from '../../i18n';
import type { PluginInfo } from '../../lib/api';
import { AddButton } from './AddButton';
import { pluginItem, type CatalogItem } from './catalog';
import { CatalogIcon } from './CatalogRow';

interface BrowsePluginsProps {
  plugins: PluginInfo[];
  query: string;
  busyId: string | null;
  onInstall: (plugin: PluginInfo) => void;
  onOpen: (item: CatalogItem) => void;
}

function PluginOffer({
  plugin,
  busy,
  onInstall,
  onOpen,
}: {
  plugin: PluginInfo;
  busy: boolean;
  onInstall: () => void;
  onOpen: (item: CatalogItem) => void;
}): React.ReactElement {
  const { t } = useI18n();
  const item = pluginItem(plugin, t);
  return (
    <div className="flex items-center gap-3 px-3 py-3">
      <button
        type="button"
        onClick={() => onOpen(item)}
        className="flex min-w-0 flex-1 items-center gap-3 text-left focus:outline-hidden focus-visible:ring-1 focus-visible:ring-neutral-400"
      >
        <CatalogIcon item={item} />
        <span className="min-w-0 flex-1">
          <span className="block truncate font-sans text-sm font-medium text-neutral-900 dark:text-zinc-100">
            {plugin.name}
          </span>
          {plugin.description && (
            <span className="mt-0.5 block truncate font-sans text-xs text-neutral-500 dark:text-zinc-400">
              {plugin.description}
            </span>
          )}
        </span>
      </button>
      <AddButton name={plugin.name} added={plugin.enabled} busy={busy} onClick={onInstall} />
    </div>
  );
}

export function BrowsePlugins({
  plugins,
  query,
  busyId,
  onInstall,
  onOpen,
}: BrowsePluginsProps): React.ReactElement {
  const { t } = useI18n();
  const needle = query.trim().toLowerCase();
  const shown = plugins.filter(
    (plugin) =>
      !needle ||
      plugin.name.toLowerCase().includes(needle) ||
      plugin.description.toLowerCase().includes(needle)
  );
  const byName = (left: PluginInfo, right: PluginInfo): number =>
    left.name.localeCompare(right.name, undefined, { sensitivity: 'base' });
  const sections = [
    {
      id: 'builtin',
      title: t('pluginsView.browse.builtIn'),
      hint: t('pluginsView.browse.builtInHint'),
      plugins: shown.filter((plugin) => plugin.source === 'builtin').sort(byName),
    },
    {
      id: 'community',
      title: t('pluginsView.browse.community'),
      hint: t('pluginsView.browse.communityHint'),
      plugins: shown.filter((plugin) => plugin.source !== 'builtin').sort(byName),
    },
  ].filter((section) => section.plugins.length > 0);

  if (sections.length === 0) {
    return (
      <p className="py-16 text-center font-sans text-xs text-neutral-500 dark:text-zinc-400">
        {needle ? t('pluginsView.noMatches') : t('pluginsView.browse.noPlugins')}
      </p>
    );
  }

  return (
    <div className="space-y-8">
      {sections.map((section) => (
        <section key={section.id} aria-label={section.title}>
          <div className="flex items-baseline gap-3 border-b border-neutral-200 pb-2 dark:border-zinc-800">
            <h3 className="font-sans text-xs font-semibold text-neutral-800 dark:text-zinc-100">
              {section.title}
              <span className="ml-1.5 font-mono text-[11px] font-normal tabular-nums text-neutral-400">
                {section.plugins.length}
              </span>
            </h3>
            <p className="min-w-0 truncate font-sans text-xs text-neutral-500 dark:text-zinc-400">
              {section.hint}
            </p>
          </div>
          <div className="divide-y divide-neutral-200 dark:divide-zinc-800">
            {section.plugins.map((plugin) => (
              <PluginOffer
                key={plugin.id}
                plugin={plugin}
                busy={busyId === plugin.id}
                onInstall={() => onInstall(plugin)}
                onOpen={onOpen}
              />
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}
