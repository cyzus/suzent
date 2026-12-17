import React, { useEffect, useState } from 'react';
import { ArrowTopRightOnSquareIcon, XMarkIcon } from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { isImeComposing } from '../../lib/ime';
import { useTitleBarShade } from '../../lib/titleBarShade';
import { removeMcpServer, testMcpServer, type McpProbeResult } from '../../lib/api';
import { BrutalButton, BrutalIconButton } from '../BrutalButton';
import { BrutalDialog } from '../BrutalDialog';
import { BrutalOnOff } from '../BrutalOnOff';
import { MarkdownRenderer } from '../chat/MarkdownRenderer';
import { BinaryRow, IntegrationRow, isServicePlugin } from '../settings/PluginsTab';
import type { SettingsCategory } from '../settings/SettingsNavigation';
import type { CatalogItem } from './catalog';
import { CatalogIcon } from './CatalogRow';

interface CatalogDetailProps {
  item: CatalogItem;
  busy: boolean;
  onClose: () => void;
  onToggle: () => void;
  /** Quietly reload connections and plugins after a change made in here. */
  onChanged: () => Promise<void>;
  onOpenSettings?: (category: SettingsCategory) => void;
}

function Section({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}): React.ReactElement {
  return (
    <section className="space-y-2">
      <h4 className="font-mono text-[10px] font-bold uppercase tracking-[0.14em] text-neutral-500 dark:text-neutral-400">
        {label}
      </h4>
      {children}
    </section>
  );
}

function ConnectionBody({
  item,
  onChanged,
  onRemoved,
}: {
  item: Extract<CatalogItem, { kind: 'connection' }>;
  onChanged: () => Promise<void>;
  onRemoved: () => void;
}): React.ReactElement {
  const { t } = useI18n();
  const { connection } = item;
  const [probe, setProbe] = useState<McpProbeResult | null>(null);
  const [testing, setTesting] = useState(false);
  const [confirmRemove, setConfirmRemove] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const test = async (): Promise<void> => {
    setTesting(true);
    setProbe(null);
    try {
      setProbe(await testMcpServer(connection.name));
    } catch (err) {
      setProbe({ ok: false, error: err instanceof Error ? err.message : String(err) });
    } finally {
      setTesting(false);
      await onChanged();
    }
  };

  const remove = async (): Promise<void> => {
    try {
      await removeMcpServer(connection.name);
      await onChanged();
      onRemoved();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  return (
    <>
      <Section
        label={
          connection.transport === 'url'
            ? t('pluginsView.detail.url')
            : t('pluginsView.detail.command')
        }
      >
        <p className="break-all border-2 border-brutal-black bg-neutral-50 px-3 py-2 font-mono text-xs dark:bg-zinc-800">
          {connection.target}
        </p>
      </Section>
      {item.warning && (
        <p role="alert" className="text-xs text-brutal-red">
          {item.warning}
        </p>
      )}
      <Section label={t('pluginsView.detail.tools')}>
        {probe?.ok && probe.tools && probe.tools.length > 0 ? (
          <ul className="divide-y divide-neutral-200 dark:divide-zinc-700">
            {probe.tools.map((tool) => (
              <li key={tool.name} className="py-2">
                <p className="font-mono text-xs font-bold">{tool.name}</p>
                {tool.description && (
                  <p className="mt-0.5 line-clamp-2 text-xs text-neutral-600 dark:text-neutral-400">
                    {tool.description}
                  </p>
                )}
              </li>
            ))}
          </ul>
        ) : probe && !probe.ok ? (
          <p className="text-xs text-brutal-red">{probe.error}</p>
        ) : (
          <p className="text-xs text-neutral-500 dark:text-neutral-400">
            {probe?.ok ? t('pluginsView.detail.noTools') : t('pluginsView.detail.testHint')}
          </p>
        )}
      </Section>
      {error && <p className="text-xs text-brutal-red">{error}</p>}
      <div className="flex flex-wrap gap-2">
        <BrutalButton size="sm" surface="flat" disabled={testing} onClick={() => void test()}>
          {testing ? t('pluginsView.detail.testing') : t('pluginsView.detail.test')}
        </BrutalButton>
        <BrutalButton
          size="sm"
          surface="flat"
          variant="danger"
          onClick={() => setConfirmRemove(true)}
        >
          {t('pluginsView.detail.remove')}
        </BrutalButton>
      </div>
      <BrutalDialog
        open={confirmRemove}
        title={t('pluginsView.detail.removeTitle')}
        message={t('pluginsView.detail.removeMessage', { name: connection.name })}
        onClose={() => setConfirmRemove(false)}
        actions={[
          { label: t('common.cancel') },
          { label: t('pluginsView.detail.remove'), tone: 'danger', onClick: remove },
        ]}
      />
    </>
  );
}

function PluginBody({
  item,
  onChanged,
}: {
  item: Extract<CatalogItem, { kind: 'plugin' }>;
  onChanged: () => Promise<void>;
}): React.ReactElement {
  const { t } = useI18n();
  const { plugin } = item;
  return (
    <>
      {plugin.description && (
        <p className="text-sm text-neutral-700 dark:text-neutral-300">{plugin.description}</p>
      )}
      {item.warning && (
        <p role="alert" className="text-xs text-brutal-red">
          {item.warning}
          {plugin.missing.length > 0 && `: ${plugin.missing.join(', ')}`}
        </p>
      )}
      {plugin.enabled && plugin.restartRequired && (
        <p className="text-xs text-amber-700 dark:text-amber-300">
          {t('settings.plugins.restartHint')}
        </p>
      )}
      {plugin.enabled &&
        ((plugin.binaries?.length ?? 0) > 0 || (plugin.integrations?.length ?? 0) > 0) && (
          <Section label={t('pluginsView.detail.setup')}>
            <div className="space-y-3">
              {plugin.binaries?.map((binary) => (
                <BinaryRow
                  key={binary.name}
                  pluginId={plugin.id}
                  binary={binary}
                  onChange={onChanged}
                  t={t}
                />
              ))}
              {plugin.integrations?.map((integration) => (
                <IntegrationRow
                  key={integration.id}
                  pluginId={plugin.id}
                  integration={integration}
                  onChange={onChanged}
                  t={t}
                />
              ))}
            </div>
          </Section>
        )}
      {plugin.tools.length > 0 && (
        <Section label={t('pluginsView.detail.tools')}>
          <p className="font-mono text-xs leading-relaxed text-neutral-700 dark:text-neutral-300">
            {plugin.tools.join(' · ')}
          </p>
        </Section>
      )}
    </>
  );
}

function SkillBody({
  item,
}: {
  item: Extract<CatalogItem, { kind: 'skill' }>;
}): React.ReactElement {
  const { t } = useI18n();
  const { skill } = item;
  return (
    <>
      <Section label={t('skills.description')}>
        <MarkdownRenderer content={skill.description || ''} />
      </Section>
      <Section label={t('skills.mainBody')}>
        <MarkdownRenderer content={skill.body || ''} />
      </Section>
      <p className="break-all font-mono text-[10px] text-neutral-400 dark:text-neutral-500">
        {skill.hostPath || skill.path}
      </p>
    </>
  );
}

function settingsCategoryFor(item: CatalogItem): SettingsCategory | null {
  if (item.kind === 'connection') return 'mcp';
  if (item.kind === 'plugin') return isServicePlugin(item.plugin) ? 'mcp' : 'plugins';
  return null;
}

export function CatalogDetail({
  item,
  busy,
  onClose,
  onToggle,
  onChanged,
  onOpenSettings,
}: CatalogDetailProps): React.ReactElement {
  const { t } = useI18n();
  const settingsCategory = settingsCategoryFor(item);
  useTitleBarShade(true, 0.45);

  useEffect(() => {
    const onKey = (event: KeyboardEvent): void => {
      if (isImeComposing(event)) return;
      if (event.key !== 'Escape') return;
      // A confirmation open above this panel takes the Escape for itself.
      if (document.querySelectorAll('[role="dialog"][aria-modal="true"]').length > 1) return;
      onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="catalog-detail-title"
      onClick={onClose}
    >
      <div
        className="flex max-h-[88vh] w-full max-w-3xl flex-col overflow-hidden border-3 border-brutal-black bg-white shadow-brutal-overlay dark:bg-zinc-900"
        onClick={(event) => event.stopPropagation()}
      >
        <header className="flex items-center gap-4 border-b-3 border-brutal-black px-5 py-4 dark:bg-zinc-800">
          <CatalogIcon item={item} />
          <div className="min-w-0 flex-1">
            <h3
              id="catalog-detail-title"
              className="truncate font-brutal text-xl uppercase tracking-tight"
            >
              {item.name}
            </h3>
            <p className="mt-1 truncate font-mono text-[10px] uppercase tracking-wider text-neutral-500 dark:text-neutral-400">
              {item.meta.join(' · ')}
            </p>
          </div>
          <BrutalOnOff
            size="sm"
            checked={item.enabled}
            disabled={busy || !item.toggleable}
            onChange={onToggle}
            aria-label={item.enabled ? t('pluginsView.turnOff') : t('pluginsView.turnOn')}
          />
          <BrutalIconButton
            onClick={onClose}
            label={t('common.close')}
            className="-mr-1.5 shrink-0"
          >
            <XMarkIcon className="h-5 w-5 stroke-2" />
          </BrutalIconButton>
        </header>
        <div className="space-y-6 overflow-y-auto p-5 scrollbar-thin md:p-7">
          {item.kind === 'skill' && <SkillBody item={item} />}
          {item.kind === 'connection' && (
            <ConnectionBody item={item} onChanged={onChanged} onRemoved={onClose} />
          )}
          {item.kind === 'plugin' && <PluginBody item={item} onChanged={onChanged} />}
          {settingsCategory && onOpenSettings && (
            <button
              type="button"
              onClick={() => onOpenSettings(settingsCategory)}
              className="inline-flex items-center gap-1.5 text-xs font-bold underline-offset-2 hover:underline"
            >
              {t('pluginsView.detail.moreSettings')}
              <ArrowTopRightOnSquareIcon className="h-3.5 w-3.5 stroke-2" aria-hidden="true" />
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
