import React, { useCallback, useEffect, useRef, useState } from 'react';
import { isDesktop, openUrl } from '../../lib/desktop';
import {
  ArrowPathIcon,
  CalendarDaysIcon,
  CameraIcon,
  ChatBubbleLeftRightIcon,
  EnvelopeIcon,
  KeyIcon,
  MicrophoneIcon,
  PlusIcon,
  PuzzlePieceIcon,
  TrashIcon,
} from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import {
  connectPluginIntegration,
  disconnectPluginIntegration,
  fetchPlugins,
  installPluginBinary,
  setPluginInstalled,
} from '../../lib/api';
import type { PluginBinary, PluginInfo, PluginIntegration } from '../../lib/api';
import { BrutalIconButton } from '../BrutalButton';
import { RefreshButton } from '../RefreshButton';
import { MailAccounts } from './MailAccounts';
import {
  Badge,
  SectionCardHeader,
  SettingsCard,
  SettingsListAction,
  SettingsPage,
} from './SettingsCard';
import { SettingsHeader } from './SettingsHeader';
import { ListSkeleton } from '../PageLoading';

/** Plugins that ship no logo of their own. */
const FALLBACK_ICONS: Record<string, React.ComponentType<React.SVGProps<SVGSVGElement>>> = {
  camera: CameraIcon,
  'wake-word': MicrophoneIcon,
  'security-key': KeyIcon,
  slack: ChatBubbleLeftRightIcon,
  feishu: ChatBubbleLeftRightIcon,
  email: EnvelopeIcon,
  'google-calendar': CalendarDaysIcon,
};

/** Settings a loaded plugin needs beyond install, programs and sign-in. */
const PLUGIN_SETTINGS: Record<string, React.ComponentType<{ openLink: (url: string) => void }>> = {
  email: MailAccounts,
};

function PluginIcon({ plugin }: { plugin: PluginInfo }): React.ReactElement {
  const Fallback = FALLBACK_ICONS[plugin.id] ?? PuzzlePieceIcon;
  return (
    <div
      aria-hidden="true"
      className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center text-neutral-600 dark:text-zinc-300"
    >
      {plugin.icon ? (
        <img src={plugin.icon} alt="" className="h-5 w-5 object-contain" />
      ) : (
        <Fallback className="h-5 w-5" />
      )}
    </div>
  );
}

function PluginAction({
  plugin,
  busy,
  disabled,
  onClick,
  t,
  installLabel,
}: {
  plugin: PluginInfo;
  busy: boolean;
  disabled: boolean;
  onClick: () => void;
  t: (key: string) => string;
  installLabel: string;
}): React.ReactElement {
  const retry = plugin.enabled && plugin.missing.length > 0;
  if (plugin.enabled && !retry) {
    return (
      <BrutalIconButton
        variant="default"
        disabled={disabled}
        onClick={onClick}
        label={t('settings.plugins.remove')}
        className="shrink-0 self-start hover:border-red-300! hover:bg-red-50! hover:text-red-600! dark:hover:border-red-500/40! dark:hover:bg-red-950/30! dark:hover:text-red-400!"
      >
        {busy ? (
          <ArrowPathIcon className="h-4 w-4 animate-spin stroke-[1.75]" aria-hidden="true" />
        ) : (
          <TrashIcon className="h-4 w-4 stroke-[1.75]" aria-hidden="true" />
        )}
      </BrutalIconButton>
    );
  }
  const [Icon, label] = retry
    ? [ArrowPathIcon, t('settings.plugins.retry')]
    : [PlusIcon, installLabel];
  return (
    <SettingsListAction
      tone="neutral"
      disabled={disabled}
      onClick={onClick}
      className="inline-flex shrink-0 items-center gap-1.5 self-start"
    >
      {busy ? (
        <ArrowPathIcon className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
      ) : (
        <Icon className="h-3.5 w-3.5" aria-hidden="true" />
      )}
      {busy ? t('settings.plugins.working') : label}
    </SettingsListAction>
  );
}

function StatusBadge({
  plugin,
  t,
}: {
  plugin: PluginInfo;
  t: (key: string) => string;
}): React.ReactElement | null {
  if (plugin.status === 'error')
    return <Badge tone="red">{t('settings.plugins.statusError')}</Badge>;
  if (!plugin.enabled) return null;
  if (plugin.missing.length > 0)
    return <Badge tone="amber">{t('settings.plugins.statusMissing')}</Badge>;
  if (plugin.restartRequired)
    return <Badge tone="amber">{t('settings.plugins.statusRestart')}</Badge>;
  // Plugins with their own integration row already display connection state below.
  if ((plugin.integrations?.length ?? 0) > 0) return null;
  return (
    <span
      title={t('settings.plugins.statusOn')}
      aria-label={t('settings.plugins.statusOn')}
      className="h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-500/80 dark:bg-emerald-400/80"
    />
  );
}

const INPUT_CLASS =
  'w-full min-w-0 bg-white dark:bg-zinc-900 border border-neutral-300 dark:border-zinc-600 px-3 py-2 font-mono text-xs focus:outline-hidden focus:border-neutral-500 dark:focus:border-zinc-400 dark:text-white dark:placeholder-neutral-500';

async function openExternal(url: string, popup: Window | null): Promise<void> {
  if (isDesktop()) {
    popup?.close();
    await openUrl(url);
  } else if (popup) popup.location.href = url;
  else window.open(url, '_blank', 'noopener,noreferrer');
}

function parseDesktopOAuthJson(raw: string): { clientId: string; clientSecret: string } | null {
  try {
    const parsed = JSON.parse(raw) as Record<string, unknown>;
    if (!parsed || typeof parsed !== 'object') return null;
    if ('web' in parsed && !('installed' in parsed)) return null;
    const node = ('installed' in parsed ? parsed.installed : parsed) as Record<string, unknown>;
    if (!node || typeof node !== 'object') return null;
    const clientId = typeof node.client_id === 'string' ? node.client_id.trim() : '';
    const clientSecret = typeof node.client_secret === 'string' ? node.client_secret.trim() : '';
    if (!clientId || !clientSecret) return null;
    return { clientId, clientSecret };
  } catch {
    return null;
  }
}

/** Sign-in, or token entry, for one service a plugin connects. */
export function IntegrationRow({
  pluginId,
  pluginName,
  integration,
  onChange,
  t,
}: {
  pluginId: string;
  pluginName?: string;
  integration: PluginIntegration;
  onChange: () => Promise<void>;
  t: (key: string) => string;
}): React.ReactElement {
  const [token, setToken] = useState('');
  const [clientId, setClientId] = useState('');
  const [clientSecret, setClientSecret] = useState('');
  const [editingClient, setEditingClient] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const waiting = integration.signIn?.state === 'waiting';
  const showOAuthClientForm =
    integration.auth === 'oauth' &&
    Boolean(integration.requiresOAuthClient) &&
    !integration.connected &&
    (!integration.oauthClientConfigured || editingClient);

  // While the browser sign-in is open, poll until it finishes.
  useEffect(() => {
    if (!waiting) return;
    const timer = window.setInterval(() => void onChange(), 2000);
    return () => window.clearInterval(timer);
  }, [waiting, onChange]);

  const run = async (action: () => Promise<void>): Promise<void> => {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
      await onChange();
    }
  };

  const signIn = (credentials?: { clientId: string; clientSecret: string }): Promise<void> =>
    run(async () => {
      // Opened before the request so the browser treats it as the click's popup.
      const popup = isDesktop() ? null : window.open('', '_blank');
      // The sign-in page must not be able to steer this window.
      if (popup) popup.opener = null;
      try {
        const result = await connectPluginIntegration(pluginId, integration.id, credentials);
        if (credentials) {
          setClientId('');
          setClientSecret('');
          setEditingClient(false);
        }
        if (result.authorizeUrl) await openExternal(result.authorizeUrl, popup);
        else popup?.close();
      } catch (err) {
        popup?.close();
        throw err;
      }
    });

  const handleJsonFile = async (event: React.ChangeEvent<HTMLInputElement>): Promise<void> => {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file) return;
    const parsed = parseDesktopOAuthJson(await file.text());
    if (!parsed) {
      setError(t('settings.plugins.oauthClientInvalidJson'));
      return;
    }
    setError(null);
    setClientId(parsed.clientId);
    setClientSecret(parsed.clientSecret);
  };

  const saveToken = (): Promise<void> =>
    run(async () => {
      await connectPluginIntegration(pluginId, integration.id, token.trim());
      setToken('');
    });

  const disconnect = (clearClient = false): Promise<void> =>
    run(async () => {
      await disconnectPluginIntegration(
        pluginId,
        integration.id,
        clearClient ? { clearClient: true } : undefined
      );
      if (clearClient) setEditingClient(false);
    });

  const problem = error || integration.error || integration.signIn?.error;
  const hideDuplicateName =
    pluginName !== undefined &&
    pluginName.trim().toLowerCase() === integration.name.trim().toLowerCase();
  const showHint =
    integration.auth === 'token'
      ? !integration.connected
      : showOAuthClientForm || !integration.connected || Boolean(integration.error);

  return (
    <div className="space-y-2 border-t border-neutral-200/80 pt-3 dark:border-zinc-800">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          {!hideDuplicateName && (
            <span className="text-xs font-semibold text-neutral-800 dark:text-zinc-200">
              {integration.name}
            </span>
          )}
          {integration.connected ? (
            <span className="inline-flex items-center gap-1.5 text-xs text-neutral-600 dark:text-zinc-300">
              <span
                aria-hidden="true"
                className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                  integration.error
                    ? 'bg-amber-500/80 dark:bg-amber-400/80'
                    : 'bg-emerald-500/80 dark:bg-emerald-400/80'
                }`}
              />
              {t('settings.plugins.connected')}
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 text-xs text-neutral-400 dark:text-zinc-500">
              <span
                aria-hidden="true"
                className="h-1.5 w-1.5 shrink-0 rounded-full bg-neutral-300 dark:bg-zinc-600"
              />
              {t('settings.plugins.notConnected')}
            </span>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          {integration.auth === 'oauth' &&
            !showOAuthClientForm &&
            (!integration.connected || integration.error) && (
              <SettingsListAction
                tone="neutral"
                disabled={busy || waiting}
                onClick={() => void signIn()}
              >
                {busy || waiting
                  ? t('settings.plugins.working')
                  : integration.connected
                    ? t('settings.plugins.reconnect')
                    : t('settings.plugins.connect')}
              </SettingsListAction>
            )}
          {integration.connected && (
            <SettingsListAction tone="red" disabled={busy} onClick={() => void disconnect()}>
              {t('settings.plugins.disconnect')}
            </SettingsListAction>
          )}
        </div>
      </div>
      {showOAuthClientForm && (
        <form
          className="space-y-2"
          onSubmit={(event) => {
            event.preventDefault();
            if (clientId.trim() && clientSecret.trim()) {
              void signIn({ clientId: clientId.trim(), clientSecret: clientSecret.trim() });
            }
          }}
        >
          <div className="space-y-1.5 border border-neutral-200 bg-neutral-50 p-2.5 text-xs text-neutral-700 dark:border-zinc-700 dark:bg-zinc-900/70 dark:text-neutral-300">
            <ol className="list-decimal space-y-0.5 pl-4">
              <li>
                {t('settings.plugins.oauthSetupStep1')}{' '}
                {integration.oauthHelpUrl && (
                  <button
                    type="button"
                    className="font-bold underline"
                    onClick={() => void openExternal(integration.oauthHelpUrl as string, null)}
                  >
                    {t('settings.plugins.oauthSetupGuide')} →
                  </button>
                )}
              </li>
              <li>{t('settings.plugins.oauthSetupStep2')}</li>
              <li>{t('settings.plugins.oauthSetupStep3')}</li>
            </ol>
          </div>
          <input
            ref={fileInputRef}
            type="file"
            accept=".json,application/json"
            className="hidden"
            onChange={(event) => void handleJsonFile(event)}
          />
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            <input
              type="text"
              autoComplete="off"
              aria-label={t('settings.plugins.oauthClientIdPlaceholder')}
              placeholder={t('settings.plugins.oauthClientIdPlaceholder')}
              value={clientId}
              onChange={(event) => setClientId(event.target.value)}
              className={INPUT_CLASS}
            />
            <input
              type="password"
              autoComplete="off"
              aria-label={t('settings.plugins.oauthClientSecretPlaceholder')}
              placeholder={t('settings.plugins.oauthClientSecretPlaceholder')}
              value={clientSecret}
              onChange={(event) => setClientSecret(event.target.value)}
              className={INPUT_CLASS}
            />
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <SettingsListAction
              type="button"
              disabled={busy || waiting}
              onClick={() => fileInputRef.current?.click()}
            >
              {t('settings.plugins.importOAuthJson')}
            </SettingsListAction>
            <SettingsListAction
              tone="blue"
              type="submit"
              disabled={busy || waiting || !clientId.trim() || !clientSecret.trim()}
            >
              {busy || waiting ? t('settings.plugins.working') : t('settings.plugins.connect')}
            </SettingsListAction>
            {editingClient && integration.oauthClientConfigured && (
              <SettingsListAction
                type="button"
                disabled={busy}
                onClick={() => {
                  setEditingClient(false);
                  setError(null);
                }}
              >
                {t('settings.plugins.cancel')}
              </SettingsListAction>
            )}
          </div>
        </form>
      )}
      {integration.auth === 'token' && !integration.connected && (
        <form
          className="flex flex-col gap-2 sm:flex-row"
          onSubmit={(event) => {
            event.preventDefault();
            if (token.trim()) void saveToken();
          }}
        >
          <input
            type="password"
            autoComplete="off"
            aria-label={t('settings.plugins.tokenPlaceholder')}
            placeholder={t('settings.plugins.tokenPlaceholder')}
            value={token}
            onChange={(event) => setToken(event.target.value)}
            className={INPUT_CLASS}
          />
          <SettingsListAction tone="blue" type="submit" disabled={busy || !token.trim()}>
            {busy ? t('settings.plugins.working') : t('settings.plugins.saveToken')}
          </SettingsListAction>
        </form>
      )}
      {waiting && (
        <p className="text-xs text-neutral-600 dark:text-zinc-300">
          {t('settings.plugins.waitingForBrowser')}
        </p>
      )}
      {problem && !waiting && (
        <p role="alert" className="text-xs text-red-700 dark:text-red-300">
          {problem}
        </p>
      )}
      {showHint && (
        <p className="text-xs text-neutral-500 dark:text-neutral-400">
          {integration.auth === 'token' ? (
            <>
              {t('settings.plugins.tokenHint')}{' '}
              {integration.tokenHelpUrl && (
                <button
                  type="button"
                  className="underline"
                  onClick={() => void openExternal(integration.tokenHelpUrl as string, null)}
                >
                  {t('settings.plugins.createToken')}
                </button>
              )}
            </>
          ) : showOAuthClientForm ? (
            t('settings.plugins.oauthClientHint')
          ) : (
            <>
              {t('settings.plugins.signInHint')}
              {integration.requiresOAuthClient && !integration.connected && (
                <>
                  {' '}
                  <button type="button" className="underline" onClick={() => setEditingClient(true)}>
                    {t('settings.plugins.changeCredentials')}
                  </button>
                  {integration.oauthClientSource === 'stored' && (
                    <>
                      {' · '}
                      <button
                        type="button"
                        className="underline"
                        disabled={busy}
                        onClick={() => void disconnect(true)}
                      >
                        {t('settings.plugins.clearCredentials')}
                      </button>
                    </>
                  )}
                </>
              )}
            </>
          )}
        </p>
      )}
    </div>
  );
}

/** Plugins that connect a hosted service; listed on the Services page. */
type Translate = (key: string, params?: Record<string, unknown>) => string;

/** A program the plugin runs on this computer, downloaded only after a yes. */
export function BinaryRow({
  pluginId,
  binary,
  onChange,
  t,
}: {
  pluginId: string;
  binary: PluginBinary;
  onChange: () => Promise<void>;
  t: Translate;
}): React.ReactElement {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const params = {
    name: binary.name,
    version: binary.version,
    package: binary.package ?? binary.name,
  };

  const install = async (): Promise<void> => {
    const consent = [
      t('settings.plugins.confirmBinary', params),
      binary.notice,
      t('settings.plugins.confirmBinaryQuestion', params),
    ]
      .filter(Boolean)
      .join('\n\n');
    if (!window.confirm(consent)) return;
    setBusy(true);
    setError(null);
    try {
      await installPluginBinary(pluginId, binary.name);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
      await onChange();
    }
  };

  if (binary.installed) {
    return (
      <div
        className="flex items-center gap-2 border-t border-neutral-200/80 pt-2.5 text-xs text-neutral-500 dark:border-zinc-800 dark:text-zinc-400"
        title={binary.path ?? undefined}
      >
        <span
          aria-hidden="true"
          className="h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-500/80 dark:bg-emerald-400/80"
        />
        <span className="font-mono font-medium text-neutral-700 dark:text-zinc-300">
          {binary.name}
        </span>
        {binary.version && (
          <span className="font-mono text-[11px] text-neutral-400 dark:text-zinc-500">
            v{binary.version}
          </span>
        )}
      </div>
    );
  }

  return (
    <div className="space-y-2 border-t border-neutral-200/80 pt-3 dark:border-zinc-800">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <span className="font-mono text-xs font-semibold text-neutral-800 dark:text-zinc-200">
            {binary.name}
          </span>
          <Badge tone="amber">{t('settings.plugins.statusMissing')}</Badge>
        </div>
        {binary.supported && (
          <SettingsListAction onClick={() => void install()} disabled={busy}>
            {busy ? t('settings.plugins.working') : t('settings.plugins.installBinary', params)}
          </SettingsListAction>
        )}
      </div>
      <p className="text-xs text-neutral-500 dark:text-neutral-400">
        {binary.supported
          ? t('settings.plugins.binaryMissing', params)
          : t('settings.plugins.binaryUnsupported', params)}
      </p>
      {error && <p className="text-xs text-red-700 dark:text-red-300">{error}</p>}
    </div>
  );
}

export function isServicePlugin(plugin: PluginInfo): boolean {
  return plugin.category === 'service';
}

interface PluginsTabProps {
  /**
   * `services`: the hosted services, for the Services page. `extensions`:
   * everything else except chat apps, which the chat apps page installs.
   */
  scope?: 'extensions' | 'services';
  /** Render only the list card, inside another page. */
  embedded?: boolean;
  /** Called after a plugin is turned on or off, so tool lists can reload. */
  onPluginsChanged?: () => Promise<void> | void;
}

export function PluginsTab({
  scope = 'extensions',
  embedded = false,
  onPluginsChanged,
}: PluginsTabProps): React.ReactElement {
  const { t } = useI18n();
  const prefix = scope === 'services' ? 'settings.services' : 'settings.plugins';
  const [plugins, setPlugins] = useState<PluginInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (): Promise<void> => {
    setLoading(true);
    try {
      setPlugins(await fetchPlugins());
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  // A quiet reload, for sign-in progress, that keeps the list on screen.
  const refresh = useCallback(async (): Promise<void> => {
    try {
      setPlugins(await fetchPlugins());
    } catch {
      // The next poll or a manual refresh retries.
    }
  }, []);

  const toggle = async (plugin: PluginInfo): Promise<void> => {
    const installing = !plugin.enabled || plugin.missing.length > 0;
    if (installing && plugin.hasCode && plugin.source !== 'builtin') {
      if (!window.confirm(t('settings.plugins.confirmThirdParty'))) return;
    }
    setBusy(plugin.id);
    setError(null);
    try {
      const updated = await setPluginInstalled(plugin.id, installing);
      setPlugins((previous) => previous.map((p) => (p.id === updated.id ? updated : p)));
      await onPluginsChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      await load();
    } finally {
      setBusy(null);
    }
  };

  const shown = plugins.filter((plugin) =>
    scope === 'services' ? isServicePlugin(plugin) : !isServicePlugin(plugin) && !plugin.channel
  );

  const card = (
    <SettingsCard className="space-y-3">
      <SectionCardHeader
        title={t(`${prefix}.listTitle`)}
        actions={
          <RefreshButton
            variant="default"
            spinning={loading}
            disabled={loading || busy !== null}
            onClick={() => void load()}
          />
        }
      />
      {error && (
        <p
          role="alert"
          className="whitespace-pre-wrap border border-red-300 bg-red-50 p-3 text-sm text-red-800 dark:border-red-500/40 dark:bg-red-950/30 dark:text-red-200"
        >
          {error}
        </p>
      )}
      <p className="text-xs text-neutral-600 dark:text-neutral-400">{t(`${prefix}.helpCode`)}</p>

      {loading && plugins.length === 0 ? (
        <div role="status" aria-label={t('common.loading')}>
          <ListSkeleton rows={3} />
        </div>
      ) : shown.length === 0 ? (
        <div className="py-8 text-center text-xs text-neutral-500 dark:text-neutral-400">
          {t(`${prefix}.empty`)}
        </div>
      ) : (
        <div className="divide-y divide-neutral-200 border border-neutral-200 bg-white dark:divide-zinc-800 dark:border-zinc-700 dark:bg-zinc-900">
          {shown.map((plugin) => (
            <div key={plugin.id} className="p-4 space-y-3">
              <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                <div className="flex min-w-0 flex-1 gap-3">
                  <PluginIcon plugin={plugin} />
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-semibold text-neutral-900 dark:text-white">
                        {plugin.name}
                      </span>
                      <StatusBadge plugin={plugin} t={t} />
                    </div>
                    {plugin.description && (
                      <p className="text-xs leading-relaxed text-neutral-500 dark:text-neutral-400">
                        {plugin.description}
                      </p>
                    )}
                    {plugin.error && (
                      <p className="text-xs text-red-700 dark:text-red-300">{plugin.error}</p>
                    )}
                    {plugin.missing.length > 0 && (
                      <p className="text-xs text-amber-700 dark:text-amber-300">
                        {t('settings.plugins.missing')} {plugin.missing.join(', ')}
                      </p>
                    )}
                    {plugin.enabled && plugin.restartRequired && (
                      <p className="text-xs text-amber-700 dark:text-amber-300">
                        {t('settings.plugins.restartHint')}
                      </p>
                    )}
                  </div>
                </div>
                <PluginAction
                  plugin={plugin}
                  busy={busy === plugin.id}
                  disabled={busy !== null || plugin.status === 'error'}
                  onClick={() => void toggle(plugin)}
                  t={t}
                  installLabel={t(`${prefix}.install`)}
                />
              </div>
              {plugin.enabled &&
                plugin.binaries?.map((binary) => (
                  <BinaryRow
                    key={binary.name}
                    pluginId={plugin.id}
                    binary={binary}
                    onChange={refresh}
                    t={t}
                  />
                ))}
              {plugin.enabled &&
                plugin.integrations?.map((integration) => (
                  <IntegrationRow
                    key={integration.id}
                    pluginId={plugin.id}
                    pluginName={plugin.name}
                    integration={integration}
                    onChange={refresh}
                    t={t}
                  />
                ))}
              {plugin.status === 'loaded' &&
                (plugin.binaries ?? []).every((binary) => binary.installed) &&
                PLUGIN_SETTINGS[plugin.id] &&
                React.createElement(PLUGIN_SETTINGS[plugin.id], {
                  openLink: (url: string) => void openExternal(url, null),
                })}
            </div>
          ))}
        </div>
      )}
    </SettingsCard>
  );

  if (embedded) return card;
  return (
    <SettingsPage>
      <SettingsHeader title={t('settings.plugins.title')} />
      {card}
    </SettingsPage>
  );
}
