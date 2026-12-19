import React, { useEffect, useState } from 'react';
import {
  BeakerIcon,
  CheckIcon,
  GlobeAltIcon,
  PencilIcon,
  PlusIcon,
  TrashIcon,
  XMarkIcon,
} from '@heroicons/react/24/outline';

import { useI18n } from '../../i18n';
import {
  addMcpServer,
  updateMcpServer,
  fetchMcpServers,
  removeMcpServer,
  setMcpServerEnabled,
  testMcpServer,
  type McpProbeResult,
  type McpServerHealth,
} from '../../lib/api';
import { BrutalSelect } from '../BrutalSelect';
import { SettingsHeader } from './SettingsHeader';
import {
  SectionCardHeader,
  SettingsCard,
  Badge,
  SettingsPage,
} from './SettingsCard';
import { BrutalOnOff } from '../BrutalOnOff';
import { BrutalButton, BrutalIconButton } from '../BrutalButton';
import { formatKeyValueList, parseKeyValueList } from '../../lib/mcpKeyValue';
import { hoverText } from '../../lib/hoverText';
import { McpRegistryPanel } from './McpRegistryPanel';

type MCPUrlServer = {
  type: 'url';
  name: string;
  url: string;
  headers?: Record<string, string>;
  enabled: boolean;
};

type MCPStdioServer = {
  type: 'stdio';
  name: string;
  command: string;
  args?: string[];
  env?: Record<string, string>;
  enabled: boolean;
};

type MCPServer = MCPUrlServer | MCPStdioServer;

interface McpTabProps {
  serverList: MCPServer[];
  onServerListChange: (servers: MCPServer[]) => void;
  onMcpServersRefresh: (data: {
    urls: Record<string, string>;
    stdio: Record<string, any>;
    enabled: Record<string, boolean>;
  }) => void;
  /** Render under another page's header, e.g. the Services page. */
  embedded?: boolean;
}

export function McpTab({
  serverList,
  onServerListChange,
  onMcpServersRefresh,
  embedded = false,
}: McpTabProps): React.ReactElement {
  const { t } = useI18n();
  const [srvName, setSrvName] = useState('');
  const [srvUrl, setSrvUrl] = useState('');
  const [srvHeaders, setSrvHeaders] = useState('');
  const [stdioCmd, setStdioCmd] = useState('');
  const [stdioArgs, setStdioArgs] = useState('');
  const [stdioEnv, setStdioEnv] = useState('');
  const [addType, setAddType] = useState<'url' | 'stdio'>('url');
  const [loading, setLoading] = useState(false);
  const [activePanel, setActivePanel] = useState<'none' | 'registry' | 'add'>('none');
  // In-progress inline edit for one server, or null. Transport mirrors the
  // server's own type (the name and transport kind are not editable here).
  type EditDraft = {
    name: string;
    type: 'url' | 'stdio';
    url: string;
    headers: string;
    command: string;
    args: string;
    env: string;
  };
  const [editDraft, setEditDraft] = useState<EditDraft | null>(null);
  const [editLoading, setEditLoading] = useState(false);
  // Per-server probe results, keyed by server name. `testing` flags an in-flight probe.
  const [probes, setProbes] = useState<Record<string, McpProbeResult & { testing?: boolean }>>({});
  // Which servers have their tool list expanded.
  const [expandedTools, setExpandedTools] = useState<Record<string, boolean>>({});
  // Servers that are not ready yet, from the backend's background warm-up.
  const [health, setHealth] = useState<Record<string, McpServerHealth>>({});
  const anyWarming = Object.values(health).some((h) => h.state === 'warming');

  useEffect(() => {
    let cancelled = false;
    const load = async (): Promise<void> => {
      try {
        const data = await fetchMcpServers();
        if (!cancelled) setHealth(data.status ?? {});
      } catch {
        // The list itself reports load failures; status is best-effort.
      }
    };
    void load();
    if (!anyWarming)
      return () => {
        cancelled = true;
      };
    const timer = window.setInterval(() => void load(), 5000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [anyWarming]);

  const clearAddForm = () => {
    setSrvName('');
    setSrvUrl('');
    setSrvHeaders('');
    setStdioCmd('');
    setStdioArgs('');
    setStdioEnv('');
  };

  const refreshServerList = async () => {
    const data = await fetchMcpServers();
    onMcpServersRefresh(data);
    setHealth(data.status ?? {});
    const urls = data.urls || {};
    const stdio = data.stdio || {};
    const headers = data.headers || {};
    const enabled = data.enabled || {};
    const urlServers: MCPServer[] = Object.entries(urls).map(([name, url]) => ({
      type: 'url',
      name,
      url: String(url),
      headers: headers[name],
      enabled: !!enabled[name],
    }));
    const stdioServers: MCPServer[] = Object.entries(stdio).map(
      ([name, params]: [string, any]) => ({
        type: 'stdio',
        name,
        command: params.command,
        args: params.args,
        env: params.env,
        enabled: !!enabled[name],
      })
    );
    onServerListChange([...urlServers, ...stdioServers]);
  };

  const startEdit = (server: MCPServer) => {
    setEditDraft(
      server.type === 'url'
        ? {
            name: server.name,
            type: 'url',
            url: server.url,
            headers: formatKeyValueList(server.headers),
            command: '',
            args: '',
            env: '',
          }
        : {
            name: server.name,
            type: 'stdio',
            url: '',
            headers: '',
            command: server.command,
            args: (server.args || []).join(', '),
            env: formatKeyValueList(server.env),
          }
    );
  };

  const handleAddServer = async () => {
    setLoading(true);
    try {
      let addedName: string;
      let probe: McpProbeResult | undefined;
      if (addType === 'url') {
        if (!srvUrl.trim()) return;
        try {
          new URL(srvUrl);
        } catch {
          return;
        }
        const headers = parseKeyValueList(srvHeaders);
        addedName = srvName.trim() || new URL(srvUrl).host;
        probe = await addMcpServer(addedName, srvUrl.trim(), undefined, headers);
      } else {
        if (!stdioCmd.trim()) return;
        const args = stdioArgs.trim()
          ? stdioArgs
              .split(',')
              .map((s) => s.trim())
              .filter(Boolean)
          : undefined;
        const env = parseKeyValueList(stdioEnv);
        addedName = srvName.trim() || stdioCmd.trim();
        probe = await addMcpServer(addedName, undefined, { command: stdioCmd.trim(), args, env });
      }
      if (probe) setProbes((prev) => ({ ...prev, [addedName]: probe! }));
      clearAddForm();
      setActivePanel('none');
      await refreshServerList();
    } finally {
      setLoading(false);
    }
  };

  const handleSaveEdit = async () => {
    if (!editDraft) return;
    setEditLoading(true);
    try {
      const name = editDraft.name;
      let probe: McpProbeResult | undefined;
      if (editDraft.type === 'url') {
        if (!editDraft.url.trim()) return;
        try {
          new URL(editDraft.url);
        } catch {
          return;
        }
        probe = await updateMcpServer(
          name,
          editDraft.url.trim(),
          undefined,
          parseKeyValueList(editDraft.headers)
        );
      } else {
        if (!editDraft.command.trim()) return;
        const args = editDraft.args.trim()
          ? editDraft.args
              .split(',')
              .map((s) => s.trim())
              .filter(Boolean)
          : undefined;
        probe = await updateMcpServer(name, undefined, {
          command: editDraft.command.trim(),
          args,
          env: parseKeyValueList(editDraft.env),
        });
      }
      if (probe) setProbes((prev) => ({ ...prev, [name]: probe! }));
      setEditDraft(null);
      await refreshServerList();
    } finally {
      setEditLoading(false);
    }
  };

  const handleToggleServer = async (server: MCPServer) => {
    setLoading(true);
    try {
      await setMcpServerEnabled(server.name, !server.enabled);
      onServerListChange(
        serverList.map((s) => (s.name === server.name ? { ...s, enabled: !s.enabled } : s))
      );
      // Switching a stdio server on starts its background install.
      const data = await fetchMcpServers();
      setHealth(data.status ?? {});
    } finally {
      setLoading(false);
    }
  };

  const handleRemoveServer = async (server: MCPServer) => {
    setLoading(true);
    try {
      await removeMcpServer(server.name);
      onServerListChange(serverList.filter((s) => s.name !== server.name));
      setProbes((prev) => {
        const next = { ...prev };
        delete next[server.name];
        return next;
      });
    } finally {
      setLoading(false);
    }
  };

  const handleTestServer = async (server: MCPServer) => {
    setProbes((prev) => ({ ...prev, [server.name]: { ok: false, testing: true } }));
    try {
      const result = await testMcpServer(server.name);
      setProbes((prev) => ({ ...prev, [server.name]: result }));
    } catch (e) {
      setProbes((prev) => ({ ...prev, [server.name]: { ok: false, error: String(e) } }));
    }
  };

  const togglePanel = (panel: 'registry' | 'add') => {
    setActivePanel((current) => (current === panel ? 'none' : panel));
  };

  const card = (
    <SettingsCard className="space-y-4">
      <SectionCardHeader
        title={embedded ? t('settings.mcp.title') : t('settings.mcp.configuredServersTitle')}
        description={embedded ? t('settings.mcp.subtitle') : undefined}
        className="mb-0!"
        actions={
          <>
            <BrutalButton
              type="button"
              variant="default"
              surface="flat"
              size="xs"
              isActive={activePanel === 'registry'}
              aria-expanded={activePanel === 'registry'}
              onClick={() => togglePanel('registry')}
            >
              <GlobeAltIcon className="h-3.5 w-3.5" aria-hidden="true" />
              {t('registry.mcp.browseButton')}
            </BrutalButton>
            <BrutalButton
              type="button"
              variant="default"
              surface="flat"
              size="xs"
              isActive={activePanel === 'add'}
              aria-expanded={activePanel === 'add'}
              onClick={() => togglePanel('add')}
            >
              <PlusIcon className="h-3.5 w-3.5" aria-hidden="true" />
              {t('common.add')}
            </BrutalButton>
          </>
        }
      />

      {activePanel === 'registry' && (
        <div className="space-y-3 border border-neutral-200 bg-neutral-50/70 p-4 dark:border-zinc-700 dark:bg-zinc-800/40">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-semibold text-neutral-900 dark:text-white">
              {t('registry.mcp.discoverTitle')}
            </span>
            <BrutalButton
              type="button"
              variant="default"
              surface="flat"
              size="xs"
              onClick={() => setActivePanel('none')}
            >
              {t('registry.common.close')}
            </BrutalButton>
          </div>
          <McpRegistryPanel
            inline
            onInstalled={async (name, probe) => {
              if (probe) setProbes((prev) => ({ ...prev, [name]: probe }));
              await refreshServerList();
            }}
          />
        </div>
      )}

      {activePanel === 'add' && (
        <div className="space-y-3 border border-neutral-200 bg-neutral-50/70 p-4 dark:border-zinc-700 dark:bg-zinc-800/40">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-semibold text-neutral-900 dark:text-white">
              {t('settings.mcp.addNewServerTitle')}
            </span>
            <BrutalButton
              type="button"
              variant="default"
              surface="flat"
              size="xs"
              onClick={() => setActivePanel('none')}
            >
              {t('common.close')}
            </BrutalButton>
          </div>
          <div className="flex gap-2">
            <BrutalSelect
              value={addType}
              onChange={(val) => setAddType(val as 'url' | 'stdio')}
              options={[
                { value: 'url', label: t('config.mcp.url') },
                { value: 'stdio', label: t('config.mcp.stdio') },
              ]}
              className="w-32"
            />
            <input
              value={srvName}
              onChange={(e) => setSrvName(e.target.value)}
              placeholder={t('settings.mcp.nameOptionalPlaceholder')}
              className="w-40 bg-white dark:bg-zinc-900 border border-neutral-300 dark:border-zinc-600 px-3 py-2 font-mono text-xs focus:outline-hidden focus:border-neutral-500 dark:focus:border-zinc-400 focus:bg-neutral-50 dark:focus:bg-zinc-800 dark:text-white dark:placeholder-neutral-500"
            />
          </div>

          {addType === 'url' ? (
            <div className="space-y-2">
              <input
                value={srvUrl}
                onChange={(e) => setSrvUrl(e.target.value)}
                placeholder="https://host/path"
                className="w-full bg-white dark:bg-zinc-900 border border-neutral-300 dark:border-zinc-600 px-3 py-2 font-mono text-xs focus:outline-hidden focus:border-neutral-500 dark:focus:border-zinc-400 focus:bg-neutral-50 dark:focus:bg-zinc-800 dark:text-white dark:placeholder-neutral-500"
              />
              <input
                value={srvHeaders}
                onChange={(e) => setSrvHeaders(e.target.value)}
                placeholder={t('settings.mcp.headersPlaceholder')}
                className="w-full bg-white dark:bg-zinc-900 border border-neutral-300 dark:border-zinc-600 px-3 py-2 font-mono text-xs focus:outline-hidden focus:border-neutral-500 dark:focus:border-zinc-400 focus:bg-neutral-50 dark:focus:bg-zinc-800 dark:text-white dark:placeholder-neutral-500"
              />
            </div>
          ) : (
            <div className="space-y-2">
              <input
                value={stdioCmd}
                onChange={(e) => setStdioCmd(e.target.value)}
                placeholder={t('settings.mcp.commandPlaceholder')}
                className="w-full bg-white dark:bg-zinc-900 border border-neutral-300 dark:border-zinc-600 px-3 py-2 font-mono text-xs focus:outline-hidden focus:border-neutral-500 dark:focus:border-zinc-400 focus:bg-neutral-50 dark:focus:bg-zinc-800 dark:text-white dark:placeholder-neutral-500"
              />
              <input
                value={stdioArgs}
                onChange={(e) => setStdioArgs(e.target.value)}
                placeholder={t('settings.mcp.argsPlaceholder')}
                className="w-full bg-white dark:bg-zinc-900 border border-neutral-300 dark:border-zinc-600 px-3 py-2 font-mono text-xs focus:outline-hidden focus:border-neutral-500 dark:focus:border-zinc-400 focus:bg-neutral-50 dark:focus:bg-zinc-800 dark:text-white dark:placeholder-neutral-500"
              />
              <input
                value={stdioEnv}
                onChange={(e) => setStdioEnv(e.target.value)}
                placeholder={t('settings.mcp.envPlaceholder')}
                className="w-full bg-white dark:bg-zinc-900 border border-neutral-300 dark:border-zinc-600 px-3 py-2 font-mono text-xs focus:outline-hidden focus:border-neutral-500 dark:focus:border-zinc-400 focus:bg-neutral-50 dark:focus:bg-zinc-800 dark:text-white dark:placeholder-neutral-500"
              />
            </div>
          )}

          <BrutalButton
            variant="dark"
            surface="flat"
            size="sm"
            onClick={handleAddServer}
            disabled={loading || (addType === 'url' ? !srvUrl.trim() : !stdioCmd.trim())}
          >
            {loading ? t('settings.mcp.adding') : t('settings.mcp.addServer')}
          </BrutalButton>
        </div>
      )}

      {serverList.length === 0 ? (
        <div className="border border-dashed border-neutral-200 dark:border-zinc-700 py-8 text-center text-xs text-neutral-500 dark:text-neutral-400">
          {t('settings.mcp.noServersConfigured')}
        </div>
      ) : (
        <div className="divide-y divide-neutral-200 border border-neutral-200 bg-white dark:divide-zinc-800 dark:border-zinc-700 dark:bg-zinc-900">
          {serverList.map((server) => (
            <div key={server.name}>
              <div className="flex flex-col md:flex-row items-start md:items-center gap-3 px-4 py-3 relative overflow-hidden">
                <div className="relative z-10 shrink-0">
                  <BrutalOnOff
                    size="sm"
                    checked={server.enabled}
                    onChange={() => handleToggleServer(server)}
                    disabled={loading}
                  />
                </div>
                <div className="flex-1 min-w-0 relative z-10 w-full">
                  <div className="flex items-center gap-2">
                    <span className="text-sm font-semibold text-neutral-900 dark:text-white truncate">
                      {server.name}
                    </span>
                    <span className="text-[11px] font-mono text-neutral-400 dark:text-zinc-500">
                      {server.type === 'url' ? t('config.mcp.url') : t('config.mcp.stdio')}
                    </span>
                  </div>
                  <div className="mt-0.5 text-xs font-mono text-neutral-500 dark:text-neutral-400 truncate">
                    {server.type === 'url' ? (
                      <span title={server.url}>{server.url}</span>
                    ) : (
                      <span title={`${server.command} ${server.args?.join(' ') || ''}`}>
                        {server.command}
                        {server.args && server.args.length > 0 && ` ${server.args.join(' ')}`}
                      </span>
                    )}
                  </div>

                  {!probes[server.name] && server.enabled && health[server.name] && (
                    <div className="mt-2">
                      <Badge>
                        {health[server.name].state === 'warming'
                          ? t('settings.mcp.preparing')
                          : `${t('settings.mcp.unreachable')}: ${health[server.name].error ?? ''}`}
                      </Badge>
                    </div>
                  )}
                  {probes[server.name] && (
                    <div className="mt-2">
                      {probes[server.name].testing ? (
                        <div className="text-[11px] font-medium text-neutral-500 dark:text-neutral-400">
                          {t('settings.mcp.testing')}...
                        </div>
                      ) : probes[server.name].ok ? (
                        <div className="flex items-center gap-2">
                          <Badge tone="green">
                            {t('settings.mcp.reachable')} ({probes[server.name].count ?? 0})
                          </Badge>
                          {(probes[server.name].tools?.length ?? 0) > 0 && (
                            <button
                              type="button"
                              onClick={() =>
                                setExpandedTools((prev) => ({
                                  ...prev,
                                  [server.name]: !prev[server.name],
                                }))
                              }
                              className="text-[11px] font-medium text-neutral-600 underline hover:text-neutral-900 dark:text-zinc-400 dark:hover:text-white"
                            >
                              {expandedTools[server.name] ? '[-]' : '[+]'}{' '}
                              {t('settings.mcp.viewTools')}
                            </button>
                          )}
                        </div>
                      ) : (
                        <Badge tone="red">
                          {t('settings.mcp.unreachable')}: {probes[server.name].error}
                        </Badge>
                      )}
                    </div>
                  )}
                  {probes[server.name]?.ok &&
                    expandedTools[server.name] &&
                    (probes[server.name].tools?.length ?? 0) > 0 && (
                      <ul className="mt-3 space-y-1 bg-neutral-50 dark:bg-zinc-800 border border-neutral-200 dark:border-zinc-700 p-3 max-h-48 overflow-y-auto">
                        {probes[server.name].tools!.map((tool) => (
                          <li
                            key={tool.name}
                            className="flex flex-col gap-0.5 text-[11px] font-mono border-b border-neutral-200 dark:border-zinc-700 pb-1 last:border-0 last:pb-0"
                            title={hoverText(tool.description || tool.name)}
                          >
                            <span className="font-semibold text-neutral-900 dark:text-white">
                              {tool.name}
                            </span>
                            {tool.description && (
                              <span className="text-neutral-500 dark:text-neutral-400 truncate">
                                {tool.description}
                              </span>
                            )}
                          </li>
                        ))}
                      </ul>
                    )}
                </div>
                <div className="flex gap-1.5 shrink-0 relative z-10 w-full md:w-auto justify-end md:ml-3">
                  <BrutalIconButton
                    variant="default"
                    onClick={() => handleTestServer(server)}
                    disabled={loading || probes[server.name]?.testing}
                    label={t('settings.mcp.test')}
                  >
                    <BeakerIcon className="h-4 w-4 stroke-[1.75]" />
                  </BrutalIconButton>
                  <BrutalIconButton
                    variant="default"
                    isActive={editDraft?.name === server.name}
                    onClick={() =>
                      editDraft?.name === server.name ? setEditDraft(null) : startEdit(server)
                    }
                    disabled={loading}
                    label={t('common.edit')}
                  >
                    <PencilIcon className="h-4 w-4 stroke-[1.75]" />
                  </BrutalIconButton>
                  <BrutalIconButton
                    variant="default"
                    onClick={() => handleRemoveServer(server)}
                    disabled={loading}
                    label={t('common.remove')}
                    className="hover:border-red-300! hover:bg-red-50! hover:text-red-600! dark:hover:border-red-500/40! dark:hover:bg-red-950/30! dark:hover:text-red-400!"
                  >
                    <TrashIcon className="h-4 w-4 stroke-[1.75]" />
                  </BrutalIconButton>
                </div>
              </div>

              {editDraft?.name === server.name && (
                <div className="space-y-3 border-t border-neutral-200 bg-neutral-50 p-4 dark:border-zinc-700 dark:bg-zinc-800/60">
                  <div className="text-xs font-semibold text-neutral-900 dark:text-white flex items-center gap-2">
                    <span>{t('settings.mcp.editServerTitle')}</span>
                    <span className="text-neutral-400">—</span>
                    <span className="font-mono text-neutral-600 dark:text-zinc-300">
                      {server.name}
                    </span>
                  </div>
                  {editDraft.type === 'url' ? (
                    <div className="space-y-2">
                      <input
                        value={editDraft.url}
                        onChange={(e) => setEditDraft({ ...editDraft, url: e.target.value })}
                        placeholder="https://host/path"
                        className="w-full border border-neutral-300 bg-white px-3 py-2 font-mono text-xs transition-colors focus:border-neutral-500 focus:bg-neutral-50 focus:outline-hidden dark:border-zinc-600 dark:bg-zinc-900 dark:text-white dark:placeholder-neutral-500 dark:focus:border-zinc-400 dark:focus:bg-zinc-800"
                      />
                      <input
                        value={editDraft.headers}
                        onChange={(e) => setEditDraft({ ...editDraft, headers: e.target.value })}
                        placeholder={t('settings.mcp.headersPlaceholder')}
                        className="w-full border border-neutral-300 bg-white px-3 py-2 font-mono text-xs transition-colors focus:border-neutral-500 focus:bg-neutral-50 focus:outline-hidden dark:border-zinc-600 dark:bg-zinc-900 dark:text-white dark:placeholder-neutral-500 dark:focus:border-zinc-400 dark:focus:bg-zinc-800"
                      />
                    </div>
                  ) : (
                    <div className="space-y-2">
                      <input
                        value={editDraft.command}
                        onChange={(e) => setEditDraft({ ...editDraft, command: e.target.value })}
                        placeholder={t('settings.mcp.commandPlaceholder')}
                        className="w-full border border-neutral-300 bg-white px-3 py-2 font-mono text-xs transition-colors focus:border-neutral-500 focus:bg-neutral-50 focus:outline-hidden dark:border-zinc-600 dark:bg-zinc-900 dark:text-white dark:placeholder-neutral-500 dark:focus:border-zinc-400 dark:focus:bg-zinc-800"
                      />
                      <input
                        value={editDraft.args}
                        onChange={(e) => setEditDraft({ ...editDraft, args: e.target.value })}
                        placeholder={t('settings.mcp.argsPlaceholder')}
                        className="w-full border border-neutral-300 bg-white px-3 py-2 font-mono text-xs transition-colors focus:border-neutral-500 focus:bg-neutral-50 focus:outline-hidden dark:border-zinc-600 dark:bg-zinc-900 dark:text-white dark:placeholder-neutral-500 dark:focus:border-zinc-400 dark:focus:bg-zinc-800"
                      />
                      <input
                        value={editDraft.env}
                        onChange={(e) => setEditDraft({ ...editDraft, env: e.target.value })}
                        placeholder={t('settings.mcp.envPlaceholder')}
                        className="w-full border border-neutral-300 bg-white px-3 py-2 font-mono text-xs transition-colors focus:border-neutral-500 focus:bg-neutral-50 focus:outline-hidden dark:border-zinc-600 dark:bg-zinc-900 dark:text-white dark:placeholder-neutral-500 dark:focus:border-zinc-400 dark:focus:bg-zinc-800"
                      />
                    </div>
                  )}
                  <div className="flex gap-2 pt-1">
                    <BrutalIconButton
                      variant="dark"
                      onClick={handleSaveEdit}
                      disabled={
                        editLoading ||
                        (editDraft.type === 'url'
                          ? !editDraft.url.trim()
                          : !editDraft.command.trim())
                      }
                      label={editLoading ? t('settings.mcp.saving') : t('settings.mcp.saveServer')}
                    >
                      <CheckIcon className="h-4 w-4 stroke-2" />
                    </BrutalIconButton>
                    <BrutalIconButton
                      variant="default"
                      onClick={() => setEditDraft(null)}
                      disabled={editLoading}
                      label={t('common.cancel')}
                    >
                      <XMarkIcon className="h-4 w-4 stroke-2" />
                    </BrutalIconButton>
                  </div>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </SettingsCard>
  );

  if (embedded) return card;

  return (
    <SettingsPage>
      <SettingsHeader title={t('settings.mcp.title')} subtitle={t('settings.mcp.subtitle')} />
      {card}
    </SettingsPage>
  );
}
