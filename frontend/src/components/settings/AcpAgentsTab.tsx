import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowPathIcon,
  ArrowTopRightOnSquareIcon,
  CheckIcon,
  CommandLineIcon,
  KeyIcon,
  MagnifyingGlassIcon,
} from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { fetchAcpAgents, installAcpAgentAdapter, probeAcpAgent } from '../../lib/api';
import type { AcpProbeResult } from '../../lib/api';
import type { AcpAgentDescriptor } from '../../types/api';
import { BrutalSelect } from '../BrutalSelect';
import { RefreshButton } from '../RefreshButton';
import { BrutalButton, BrutalIconButton } from '../BrutalButton';
import { SectionCardHeader, SettingsCard, SettingsPage } from './SettingsCard';
import { SettingsHeader } from './SettingsHeader';
import { AcpAgentIcon } from '../AcpAgentIcon';
import { AcpConnections } from './AcpConnections';
import { McpServeCard } from './McpServeCard';
import { fetchAcpLogins, startAcpLogin, cancelAcpLogin, isLoginActive } from '../../lib/acpLogin';
import type { AcpLoginState } from '../../lib/acpLogin';
import { hoverText } from '../../lib/hoverText';
import { invalidateAcpAgents } from '../../hooks/useAcpAgents';
import { ListSkeleton } from '../PageLoading';

// ---------------------------------------------------------------------------
// Tab component — clean, single-layer rows with lightweight inline actions
// ---------------------------------------------------------------------------

type ProbeState =
  | { status: 'probing' }
  | { status: 'ok'; data: AcpProbeResult }
  | { status: 'error'; message: string };

export function AcpAgentsTab(): React.ReactElement {
  const { t } = useI18n();
  const [agents, setAgents] = useState<AcpAgentDescriptor[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [probes, setProbes] = useState<Record<string, ProbeState>>({});
  const [installing, setInstalling] = useState<Record<string, boolean>>({});
  const [installErrors, setInstallErrors] = useState<Record<string, string>>({});
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [authenticating, setAuthenticating] = useState<Record<string, boolean>>({});
  const [logins, setLogins] = useState<Record<string, AcpLoginState>>({});
  const [methods, setMethods] = useState<Record<string, string>>({});
  const [loginError, setLoginError] = useState(false);
  const completed = useRef<Record<string, number>>({});

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async (): Promise<void> => {
      try {
        const next = await fetchAcpLogins();
        if (cancelled) return;
        setLogins(next);
        setLoginError(false);
        for (const [id, state] of Object.entries(next)) {
          if (state.result && !isLoginActive(state) && completed.current[id] !== state.attempt) {
            completed.current[id] = state.attempt;
            setProbes((previous) => ({ ...previous, [id]: { status: 'ok', data: state.result! } }));
          }
        }
      } catch {
        if (!cancelled) setLoginError(true);
      } finally {
        if (!cancelled) timer = setTimeout(() => void poll(), 1500);
      }
    };
    void poll();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, []);

  const handleProbe = useCallback(async (agent: AcpAgentDescriptor) => {
    setProbes((prev) => ({ ...prev, [agent.id]: { status: 'probing' } }));
    try {
      if (agent.probe) {
        const ok = await agent.probe();
        setProbes((prev) => ({
          ...prev,
          [agent.id]: ok
            ? { status: 'ok', data: { status: 'ready', authMethods: [] } }
            : { status: 'error', message: 'probe returned false' },
        }));
        return;
      }
      const data = await probeAcpAgent(agent.id);
      setProbes((prev) => ({ ...prev, [agent.id]: { status: 'ok', data } }));
    } catch (e) {
      setProbes((prev) => ({
        ...prev,
        [agent.id]: { status: 'error', message: String(e) },
      }));
    }
  }, []);

  const loadAgents = useCallback(async () => {
    setLoading(true);
    setRefreshing(true);
    try {
      const loaded = await fetchAcpAgents();
      setAgents(loaded);
      const currentLogins = await fetchAcpLogins();
      const pending = loaded.filter(
        (agent) => agent.status === 'ready' && !isLoginActive(currentLogins[agent.id])
      );
      setProbes(
        Object.fromEntries(pending.map((agent) => [agent.id, { status: 'probing' as const }]))
      );
      setLoading(false);
      const checkConnections = async (): Promise<void> => {
        let agent: AcpAgentDescriptor | undefined;
        while ((agent = pending.shift())) await handleProbe(agent);
      };
      await Promise.all([checkConnections(), checkConnections()]);
    } catch (e) {
      console.error('Failed to fetch agents', e);
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [handleProbe]);

  const handleInstallAdapter = async (agent: AcpAgentDescriptor): Promise<void> => {
    setInstalling((prev) => ({ ...prev, [agent.id]: true }));
    setInstallErrors((prev) => {
      const next = { ...prev };
      delete next[agent.id];
      return next;
    });
    try {
      const res = await installAcpAgentAdapter(agent.id);
      invalidateAcpAgents();
      if (res.agent) {
        setAgents((prev) => prev.map((a) => (a.id === agent.id ? { ...a, ...res.agent } : a)));
        await handleProbe({ ...agent, ...res.agent });
      } else {
        await loadAgents();
      }
    } catch (e) {
      setInstallErrors((prev) => ({ ...prev, [agent.id]: String(e) }));
    } finally {
      setInstalling((prev) => ({ ...prev, [agent.id]: false }));
    }
  };

  const handleAuthenticate = async (id: string, methodId?: string): Promise<void> => {
    setAuthenticating((prev) => ({ ...prev, [id]: true }));
    try {
      const data = await startAcpLogin(id, methodId);
      setLogins((prev) => ({ ...prev, [id]: data }));
      setProbes((prev) => {
        const next = { ...prev };
        delete next[id];
        return next;
      });
    } catch {
      setLoginError(true);
    } finally {
      setAuthenticating((prev) => ({ ...prev, [id]: false }));
    }
  };

  const handleCancelLogin = async (id: string): Promise<void> => {
    try {
      const data = await cancelAcpLogin(id);
      setLogins((prev) => ({ ...prev, [id]: data }));
    } catch {
      setLoginError(true);
    }
  };

  const handleCopy = (id: string, text: string) => {
    navigator.clipboard.writeText(text);
    setCopiedId(id);
    setTimeout(() => setCopiedId((prev) => (prev === id ? null : prev)), 1500);
  };

  useEffect(() => {
    void loadAgents();
  }, [loadAgents]);

  const isReady = (agent: AcpAgentDescriptor) => agent.status === 'ready';

  const filteredAgents = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return agents;
    return agents.filter(
      (a) =>
        a.name.toLowerCase().includes(q) ||
        a.id.toLowerCase().includes(q) ||
        (a.description && a.description.toLowerCase().includes(q))
    );
  }, [agents, searchQuery]);

  const installedAgents = useMemo(() => filteredAgents.filter((a) => isReady(a)), [filteredAgents]);
  const catalogAgents = useMemo(() => filteredAgents.filter((a) => !isReady(a)), [filteredAgents]);

  const renderAgentCard = (agent: AcpAgentDescriptor) => {
    const probe = probes[agent.id];
    const login = logins[agent.id];
    const isInstalling = !!installing[agent.id];
    const installErr = installErrors[agent.id];
    const busy = authenticating[agent.id] || isLoginActive(login) || isInstalling;
    const authMethods =
      probe?.status === 'ok'
        ? probe.data.authMethods.filter((method) => ['agent', 'terminal'].includes(method.type))
        : [];
    const ready = isReady(agent);
    const probing = probe?.status === 'probing';
    const signedIn =
      ready &&
      !busy &&
      (probe ? probe.status === 'ok' && probe.data.status === 'ready' : agent.auth_status === 'ok');
    const needsAuth =
      ready &&
      !signedIn &&
      !probing &&
      (probe?.status === 'ok'
        ? probe.data.status === 'auth_required'
        : !!agent.auth_status && agent.auth_status !== 'ok' && agent.auth_status !== 'unknown');
    const adapter = agent.adapter_package;
    const customInstall = agent.install_command?.join(' ');
    const loginCmd = agent.login_command?.join(' ');
    const loginCopied = copiedId === `login-${agent.id}`;

    const ghostIconClass =
      'h-7! w-7! p-0! text-neutral-400 hover:text-neutral-900 dark:text-zinc-500 dark:hover:text-white';

    return (
      <div key={agent.id} className="px-4 py-3 space-y-2">
        <div className="flex flex-col gap-2.5 sm:flex-row sm:items-center sm:justify-between sm:gap-4">
          {/* Identity: icon + name + description */}
          <div className="flex min-w-0 flex-1 items-start gap-3">
            <div
              className={`mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center ${
                ready
                  ? 'text-neutral-900 dark:text-zinc-100'
                  : 'text-neutral-400 dark:text-zinc-500'
              }`}
              title={agent.executable_path || adapter || agent.id}
            >
              <AcpAgentIcon id={agent.id} />
            </div>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                <span
                  className="text-sm font-semibold text-neutral-900 dark:text-white wrap-break-word"
                  title={agent.executable_path || adapter || agent.id}
                >
                  {agent.name}
                </span>
                {!agent.builtin && (
                  <span className="text-[11px] text-neutral-400 dark:text-zinc-500">
                    {t('settings.acp.custom')}
                  </span>
                )}
                {agent.usage_summary && (
                  <span className="bg-neutral-100 px-1.5 py-0.5 text-[11px] text-neutral-500 dark:bg-zinc-800 dark:text-zinc-400">
                    {agent.usage_summary}
                  </span>
                )}
              </div>
              {agent.description && (
                <p className="mt-0.5 text-xs text-neutral-500 dark:text-neutral-400">
                  {agent.description}
                </p>
              )}
            </div>
          </div>

          {/* Right: single status indicator + lightweight inline controls */}
          <div className="flex shrink-0 flex-wrap items-center gap-1.5 pl-8 sm:justify-end sm:pl-0">
            {ready ? (
              <>
                {probing ? (
                  <span className="mr-1 text-xs text-neutral-400 dark:text-zinc-500">
                    {t('settings.acp.probing')}
                  </span>
                ) : signedIn ? (
                  <span className="mr-1 inline-flex items-center gap-1.5 text-xs text-neutral-500 dark:text-zinc-400">
                    <span
                      aria-hidden="true"
                      className="h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-500/80 dark:bg-emerald-400/80"
                    />
                    {t('settings.acp.authOk')}
                  </span>
                ) : needsAuth ? (
                  <span className="mr-1 inline-flex items-center gap-1.5 text-xs text-amber-700 dark:text-amber-300">
                    <span
                      aria-hidden="true"
                      className="h-1.5 w-1.5 shrink-0 rounded-full bg-amber-500/80"
                    />
                    {t('settings.acp.authMissing')}
                  </span>
                ) : probe?.status === 'error' ? (
                  <span
                    title={hoverText(probe.message)}
                    className="mr-1 inline-flex items-center gap-1.5 text-xs text-red-600 dark:text-red-400"
                  >
                    <span
                      aria-hidden="true"
                      className="h-1.5 w-1.5 shrink-0 rounded-full bg-red-500/80"
                    />
                    {t('settings.acp.probeFailed')}
                  </span>
                ) : (
                  <span className="mr-1 inline-flex items-center gap-1.5 text-xs text-neutral-500 dark:text-zinc-400">
                    <span
                      aria-hidden="true"
                      className="h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-500/80 dark:bg-emerald-400/80"
                    />
                    {t('settings.acp.ready')}
                  </span>
                )}

                {!signedIn && authMethods.length > 1 && (
                  <BrutalSelect
                    size="sm"
                    menuSize="compact"
                    disabled={busy}
                    value={methods[agent.id] || ''}
                    onChange={(value) => setMethods((prev) => ({ ...prev, [agent.id]: value }))}
                    options={[
                      { value: '', label: t('settings.acp.loginAutomatic') },
                      ...authMethods.map((method) => ({
                        value: method.id,
                        label: method.name,
                      })),
                    ]}
                    className="w-32"
                  />
                )}

                {!signedIn && (
                  <BrutalButton
                    size="xs"
                    surface="flat"
                    variant={needsAuth ? 'primary' : 'default'}
                    disabled={busy || probing}
                    onClick={() =>
                      void handleAuthenticate(agent.id, methods[agent.id] || undefined)
                    }
                    className="h-7"
                  >
                    {busy ? t('settings.acp.loggingIn') : t('settings.acp.login')}
                  </BrutalButton>
                )}

                {isLoginActive(login) && (
                  <BrutalButton
                    size="xs"
                    surface="flat"
                    variant="ghost"
                    onClick={() => void handleCancelLogin(agent.id)}
                    className="h-7 text-neutral-500 hover:text-neutral-900 dark:text-zinc-400 dark:hover:text-white"
                  >
                    {t('common.cancel')}
                  </BrutalButton>
                )}

                <div className="flex items-center gap-0.5">
                  <BrutalIconButton
                    label={probing ? t('settings.acp.probing') : t('settings.acp.probe')}
                    disabled={probing || busy}
                    onClick={() => void handleProbe(agent)}
                    className={ghostIconClass}
                  >
                    <ArrowPathIcon
                      className={`h-3.5 w-3.5 ${probing ? 'animate-spin' : ''}`}
                      aria-hidden="true"
                    />
                  </BrutalIconButton>

                  {signedIn && (
                    <BrutalIconButton
                      label={t('settings.acp.signInAgain')}
                      disabled={busy || probing}
                      onClick={() =>
                        void handleAuthenticate(agent.id, methods[agent.id] || undefined)
                      }
                      className={ghostIconClass}
                    >
                      <KeyIcon className="h-3.5 w-3.5" aria-hidden="true" />
                    </BrutalIconButton>
                  )}

                  {loginCmd && (
                    <BrutalIconButton
                      label={loginCopied ? t('settings.acp.copied') : t('settings.acp.copyLogin')}
                      title={
                        loginCopied
                          ? t('settings.acp.copied')
                          : `${t('settings.acp.copyLogin')}: ${loginCmd}`
                      }
                      onClick={() => handleCopy(`login-${agent.id}`, loginCmd)}
                      className={ghostIconClass}
                    >
                      {loginCopied ? (
                        <CheckIcon
                          className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400"
                          aria-hidden="true"
                        />
                      ) : (
                        <CommandLineIcon className="h-3.5 w-3.5" aria-hidden="true" />
                      )}
                    </BrutalIconButton>
                  )}

                  {agent.docs_url && (
                    <a
                      href={agent.docs_url}
                      target="_blank"
                      rel="noreferrer noopener"
                      title={t('settings.acp.docs')}
                      aria-label={t('settings.acp.docs')}
                      className="inline-flex h-7 w-7 items-center justify-center text-neutral-400 transition-colors hover:bg-neutral-100 hover:text-neutral-900 dark:text-zinc-500 dark:hover:bg-zinc-700 dark:hover:text-white"
                    >
                      <ArrowTopRightOnSquareIcon className="h-3.5 w-3.5" aria-hidden="true" />
                    </a>
                  )}
                </div>
              </>
            ) : (
              <>
                {adapter && (
                  <BrutalButton
                    size="xs"
                    surface="flat"
                    variant="default"
                    disabled={isInstalling}
                    onClick={() => void handleInstallAdapter(agent)}
                    className="h-7"
                  >
                    {isInstalling
                      ? t('settings.acp.installingAdapter')
                      : t('settings.acp.installAdapter')}
                  </BrutalButton>
                )}
                {agent.docs_url &&
                  (adapter ? (
                    <a
                      href={agent.docs_url}
                      target="_blank"
                      rel="noreferrer noopener"
                      title={t('settings.acp.installGuide')}
                      aria-label={t('settings.acp.installGuide')}
                      className="inline-flex h-7 w-7 items-center justify-center text-neutral-400 transition-colors hover:bg-neutral-100 hover:text-neutral-900 dark:text-zinc-500 dark:hover:bg-zinc-700 dark:hover:text-white"
                    >
                      <ArrowTopRightOnSquareIcon className="h-3.5 w-3.5" aria-hidden="true" />
                    </a>
                  ) : (
                    <a
                      href={agent.docs_url}
                      target="_blank"
                      rel="noreferrer noopener"
                      className="inline-flex h-7 items-center gap-1 px-2 text-xs font-medium text-neutral-500 transition-colors hover:bg-neutral-100 hover:text-neutral-900 dark:text-zinc-400 dark:hover:bg-zinc-800 dark:hover:text-white"
                    >
                      {t('settings.acp.installGuide')}
                      <ArrowTopRightOnSquareIcon className="h-3.5 w-3.5" aria-hidden="true" />
                    </a>
                  ))}
              </>
            )}
          </div>
        </div>

        {/* Custom install command chip only when a non-adapter custom command is specified */}
        {!ready && !adapter && customInstall && (
          <div className="pl-8">
            <CommandChip
              command={customInstall}
              copied={copiedId === `install-${agent.id}`}
              onCopy={() => handleCopy(`install-${agent.id}`, customInstall)}
              t={t}
            />
          </div>
        )}

        {/* Login / Probe / Install status & error feedback */}
        {login && !signedIn && login.status !== 'idle' && login.status !== 'ready' && (
          <p
            role={login.status === 'failed' ? 'alert' : 'status'}
            className={`border p-2.5 text-xs ${
              login.status === 'failed'
                ? 'border-red-300 bg-red-50 text-red-800 dark:border-red-500/40 dark:bg-red-950/30 dark:text-red-200'
                : 'border-neutral-200 bg-neutral-50 text-neutral-800 dark:border-zinc-700 dark:bg-zinc-800 dark:text-neutral-100'
            }`}
          >
            {t(`settings.acp.loginStates.${login.status}`)}
            {login.error && <> {t(`settings.acp.loginErrors.${login.error}`)}</>}
          </p>
        )}
        {probe?.status === 'error' && (
          <p role="alert" className="text-xs text-red-600 dark:text-red-400 wrap-break-word">
            {probe.message}
          </p>
        )}
        {installErr && (
          <p role="alert" className="text-xs text-red-600 dark:text-red-400 wrap-break-word">
            {installErr}
          </p>
        )}
      </div>
    );
  };

  return (
    <SettingsPage>
      <SettingsHeader title={t('settings.acp.title')} />

      {/* Outbound: External ACP Coding Agents */}
      <SettingsCard className="space-y-4">
        <SectionCardHeader
          className="mb-0!"
          title={t('settings.acp.registeredTitle')}
          actions={
            <RefreshButton
              variant="default"
              spinning={loading || refreshing}
              disabled={loading || refreshing}
              onClick={() => void loadAgents()}
            />
          }
        />

        {agents.length > 3 && (
          <div className="relative">
            <MagnifyingGlassIcon
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-neutral-400 dark:text-zinc-500"
              aria-hidden="true"
            />
            <input
              type="search"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder={t('settings.acp.searchPlaceholder')}
              className="w-full py-2 pl-9 pr-3 text-xs font-medium border border-neutral-300 bg-white dark:border-zinc-600 dark:bg-zinc-800 text-neutral-900 dark:text-white placeholder:text-neutral-400 focus:outline-hidden focus:border-neutral-500 dark:focus:border-zinc-400"
            />
          </div>
        )}

        {loginError && (
          <p
            role="alert"
            className="border border-red-300 bg-red-50 p-3 text-sm text-red-800 dark:border-red-500/40 dark:bg-red-950/30 dark:text-red-200"
          >
            {t('settings.acp.loginRequestError')}
          </p>
        )}

        {loading ? (
          <div role="status" aria-label={t('common.loading')}>
            <ListSkeleton rows={3} />
          </div>
        ) : agents.length === 0 ? (
          <div className="py-8 text-center text-xs text-neutral-500 dark:text-neutral-400">
            {t('settings.acp.noAgents')}
          </div>
        ) : filteredAgents.length === 0 ? (
          <div className="py-6 text-center text-xs text-neutral-500 dark:text-neutral-400">
            {t('settings.acp.noMatchingAgents')}
          </div>
        ) : (
          <div className="space-y-4">
            {installedAgents.length > 0 && (
              <div className="space-y-2">
                <div className="flex items-center justify-between text-xs font-medium text-neutral-500 dark:text-zinc-400">
                  <span>{t('settings.acp.installedSection')}</span>
                  <span className="tabular-nums">{installedAgents.length}</span>
                </div>
                <div className="divide-y divide-neutral-200 border border-neutral-200 bg-white dark:divide-zinc-800 dark:border-zinc-700 dark:bg-zinc-900">
                  {installedAgents.map(renderAgentCard)}
                </div>
              </div>
            )}

            {catalogAgents.length > 0 && (
              <div className="space-y-2">
                <div className="flex items-center justify-between text-xs font-medium text-neutral-500 dark:text-zinc-400">
                  <span>{t('settings.acp.catalogSection')}</span>
                  <span className="tabular-nums">{catalogAgents.length}</span>
                </div>
                <div className="divide-y divide-neutral-200 border border-neutral-200 bg-white dark:divide-zinc-800 dark:border-zinc-700 dark:bg-zinc-900">
                  {catalogAgents.map(renderAgentCard)}
                </div>
              </div>
            )}
          </div>
        )}
      </SettingsCard>

      {/* Inbound: Editor Connections (suzent acp) */}
      <AcpConnections />
      <McpServeCard />
    </SettingsPage>
  );
}

// ---------------------------------------------------------------------------
// Setup helpers
// ---------------------------------------------------------------------------

/** A terminal-looking command with the copy button attached to it. */
function CommandChip({
  command,
  copied,
  onCopy,
  t,
}: {
  command: string;
  copied: boolean;
  onCopy: () => void;
  t: (k: string) => string;
}): React.ReactElement {
  return (
    <div className="flex items-stretch border border-neutral-300 bg-white dark:border-zinc-600 dark:bg-zinc-800">
      <code className="flex-1 min-w-0 px-2.5 py-1.5 font-mono text-[11px] text-neutral-900 dark:text-white overflow-x-auto whitespace-nowrap">
        <span className="text-neutral-400 select-none">$ </span>
        {command}
      </code>
      <button
        type="button"
        onClick={onCopy}
        className={`shrink-0 border-l border-neutral-300 dark:border-zinc-600 px-2.5 text-xs font-medium transition-colors ${
          copied
            ? 'bg-emerald-50 text-emerald-700 dark:bg-emerald-400/15 dark:text-emerald-300'
            : 'text-neutral-600 dark:text-zinc-200 hover:bg-neutral-50 dark:hover:bg-zinc-700'
        }`}
      >
        {copied ? t('settings.acp.copied') : t('settings.acp.copyCommand')}
      </button>
    </div>
  );
}
