import React, { useCallback, useEffect, useState } from 'react';
import { useChatCoreStore } from '../../hooks/useChatStore';
import { useActivatedToolsStore } from '../../hooks/useActivatedToolsStore';
import {
  deactivateTool,
  fetchMcpServers,
  fetchPlugins,
  setMcpServerEnabled,
  setPluginIntegrationEnabled,
  testMcpServer,
  type McpToolInfo,
} from '../../lib/api';
import { CapabilityToolPicker } from '../tools/CapabilityToolPicker';
import { useI18n } from '../../i18n';

/** A service a plugin connected, such as Notion, keyed like the agent keys it. */
type ConnectedService = {
  key: string;
  pluginId: string;
  integrationId: string;
  name: string;
  icon?: string | null;
  enabled: boolean;
  /** Null until the agent has connected to it once. */
  tools: McpToolInfo[] | null;
};

type MCPServer = {
  name: string;
  type: 'url' | 'stdio';
  url?: string;
  command?: string;
  args?: string[];
  enabled: boolean;
  /** Undefined until the server has been reached once. */
  tools?: McpToolInfo[];
};

/** A connection to the server made only to list its tools. */
type ToolListing = { loading: boolean; error?: string };

export function ToolsPanel(): React.ReactElement | null {
  const { t } = useI18n();
  const { config, setConfig, backendConfig, currentChatId } = useChatCoreStore();
  const { activatedByAI, removeActivatedTool } = useActivatedToolsStore();
  const [servers, setServers] = useState<MCPServer[]>([]);
  const [mcpLoading, setMcpLoading] = useState(false);
  const [services, setServices] = useState<ConnectedService[]>([]);
  const [expanded, setExpanded] = useState<ReadonlySet<string>>(new Set());
  const [listings, setListings] = useState<Record<string, ToolListing>>({});

  // Also called when a service is expanded: its tools are only known once the
  // agent has connected to it, which may have happened since the last listing.
  const loadServices = useCallback((): void => {
    fetchPlugins()
      .then((plugins) =>
        setServices(
          plugins
            .filter((plugin) => plugin.enabled)
            .flatMap((plugin) =>
              (plugin.integrations ?? [])
                .filter((integration) => integration.connected)
                .map((integration) => ({
                  key: `${plugin.id}.${integration.id}`,
                  pluginId: plugin.id,
                  integrationId: integration.id,
                  name: integration.name,
                  icon: plugin.icon,
                  enabled: integration.enabled !== false,
                  tools: integration.tools ?? null,
                }))
            )
        )
      )
      .catch(() => {});
  }, []);

  useEffect(() => {
    loadServices();
  }, [backendConfig, loadServices]);

  useEffect(() => {
    fetchMcpServers()
      .then((data) => {
        const urls = data.urls || {};
        const stdio = data.stdio || {};
        const enabled = data.enabled || {};
        const tools = data.tools || {};
        const urlServers: MCPServer[] = Object.entries(urls).map(([name, url]) => ({
          type: 'url',
          name,
          url: String(url),
          enabled: !!enabled[name],
          tools: tools[name],
        }));
        const stdioServers: MCPServer[] = Object.entries(stdio).map(
          ([name, params]: [string, any]) => ({
            type: 'stdio',
            name,
            command: params.command,
            args: params.args,
            enabled: !!enabled[name],
            tools: tools[name],
          })
        );
        setServers([...urlServers, ...stdioServers]);
      })
      .catch(() => {});
  }, [backendConfig]);

  const toggleExpanded = useCallback((key: string) => {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }, []);

  // A server the agent has not reached yet has no remembered tools; connect once to list them.
  const expandMcp = (server: MCPServer): void => {
    const key = `mcp:${server.name}`;
    toggleExpanded(key);
    if (expanded.has(key) || server.tools !== undefined || listings[server.name]?.loading) return;
    setListings((prev) => ({ ...prev, [server.name]: { loading: true } }));
    testMcpServer(server.name)
      .then((probe) => {
        if (probe.ok) {
          setServers((prev) =>
            prev.map((s) => (s.name === server.name ? { ...s, tools: probe.tools ?? [] } : s))
          );
          setListings((prev) => ({ ...prev, [server.name]: { loading: false } }));
        } else {
          setListings((prev) => ({
            ...prev,
            [server.name]: { loading: false, error: probe.error ?? '' },
          }));
        }
      })
      .catch((error: unknown) =>
        setListings((prev) => ({
          ...prev,
          [server.name]: { loading: false, error: String(error) },
        }))
      );
  };

  const update = useCallback(
    (patch: Partial<typeof config>) => {
      setConfig((prev) => ({ ...prev, ...patch }));
    },
    [setConfig]
  );

  if (!backendConfig)
    return (
      <div className="flex h-full items-center justify-center font-sans text-xs text-neutral-500 dark:text-zinc-400">
        {t('toolsPanel.loading')}
      </div>
    );

  const rawTools = Array.isArray(backendConfig.tools) ? backendConfig.tools : [];
  const available: string[] = rawTools;
  const selected: string[] = config.tools || [];

  const toggleMcp = async (name: string) => {
    setMcpLoading(true);
    try {
      const server = servers.find((s) => s.name === name);
      if (!server) return;
      await setMcpServerEnabled(name, !server.enabled);
      const updated = servers.map((s) => (s.name === name ? { ...s, enabled: !s.enabled } : s));
      setServers(updated);
      const mcp_enabled: Record<string, boolean> = { ...config.mcp_enabled };
      const mcp_urls: Record<string, string> = {};
      for (const s of updated) {
        mcp_enabled[s.name] = s.enabled;
        if (s.enabled && s.type === 'url' && s.url) mcp_urls[s.name] = s.url;
      }
      update({ mcp_enabled, mcp_urls });
    } finally {
      setMcpLoading(false);
    }
  };

  const serviceOn = (service: ConnectedService): boolean =>
    config.mcp_enabled?.[service.key] ?? service.enabled;

  const toggleService = async (service: ConnectedService): Promise<void> => {
    const on = !serviceOn(service);
    setMcpLoading(true);
    try {
      await setPluginIntegrationEnabled(service.pluginId, service.integrationId, on);
      setServices((prev) => prev.map((s) => (s.key === service.key ? { ...s, enabled: on } : s)));
      // The switch is global: drop this chat's own choice so it follows the switch.
      if (config.mcp_enabled && service.key in config.mcp_enabled) {
        const { [service.key]: _dropped, ...rest } = config.mcp_enabled;
        update({ mcp_enabled: rest });
      }
    } finally {
      setMcpLoading(false);
    }
  };

  if (available.length === 0)
    return (
      <div className="flex h-full items-center justify-center px-4 text-center font-sans text-xs text-neutral-500 dark:text-zinc-400">
        {t('toolsPanel.noTools')}
      </div>
    );

  return (
    <div className="flex h-full min-h-0 flex-col">
      {/* Tools section */}
      <div className="flex items-center justify-between border-b border-neutral-200 px-3 py-2 dark:border-zinc-800">
        <span className="font-sans text-xs font-semibold text-zinc-900 dark:text-zinc-100">
          {t('toolsPanel.tools')}
        </span>
        <span className="font-mono text-[10px] tabular-nums text-neutral-400 dark:text-zinc-500">
          {available.length}
        </span>
      </div>
      <div className="flex flex-1 flex-col overflow-y-auto scrollbar-thin">
        <CapabilityToolPicker
          backendConfig={backendConfig}
          selected={selected}
          activatedByAI={activatedByAI}
          onChange={(tools) => update({ tools })}
          onDeactivate={(tool) => {
            removeActivatedTool(tool);
            deactivateTool(currentChatId || '', tool);
          }}
          denied={config.denied_tools ?? []}
          onDeniedChange={(tools, denied_tools) => {
            update({ tools, denied_tools });
            for (const tool of denied_tools) removeActivatedTool(tool);
          }}
          compact
        />

        {services.length > 0 && (
          <>
            <div className="mt-1 flex items-center justify-between border-t border-neutral-200 px-3 pt-3 pb-1.5 dark:border-zinc-800">
              <span className="font-sans text-xs font-semibold text-zinc-900 dark:text-zinc-100">
                {t('toolsPanel.services')}
              </span>
              <span className="font-mono text-[10px] tabular-nums text-neutral-400 dark:text-zinc-500">
                {services.length}
              </span>
            </div>
            <div className="flex flex-col gap-1.5 px-2.5 pb-3">
              {services.map((service) => {
                const key = `svc:${service.key}`;
                return (
                  <div key={service.key} className="flex flex-col">
                    <ToggleRow
                      label={service.name}
                      on={serviceOn(service)}
                      disabled={mcpLoading}
                      onClick={() => !mcpLoading && toggleService(service)}
                      icon={service.icon}
                      badge={t('toolsPanel.serviceBadge')}
                      count={service.tools?.length}
                      expanded={expanded.has(key)}
                      onExpand={() => {
                        if (!expanded.has(key)) loadServices();
                        toggleExpanded(key);
                      }}
                    />
                    {expanded.has(key) && (
                      <ToolList
                        tools={service.tools ?? undefined}
                        emptyText={t(
                          service.tools ? 'toolsPanel.toolsNone' : 'toolsPanel.toolsUnknown'
                        )}
                      />
                    )}
                  </div>
                );
              })}
            </div>
          </>
        )}

        {/* MCP Servers section */}
        {servers.length > 0 && (
          <>
            <div className="mt-1 flex items-center justify-between border-t border-neutral-200 px-3 pt-3 pb-1.5 dark:border-zinc-800">
              <span className="font-sans text-xs font-semibold text-zinc-900 dark:text-zinc-100">
                {t('toolsPanel.mcpServers')}
              </span>
              <span className="font-mono text-[10px] tabular-nums text-neutral-400 dark:text-zinc-500">
                {servers.length}
              </span>
            </div>
            <div className="flex flex-col gap-1.5 px-2.5 pb-3">
              {servers.map((server) => {
                const key = `mcp:${server.name}`;
                const listing = listings[server.name];
                return (
                  <div key={server.name} className="flex flex-col">
                    <ToggleRow
                      label={server.name}
                      monoLabel
                      on={server.enabled}
                      disabled={mcpLoading}
                      onClick={() => !mcpLoading && toggleMcp(server.name)}
                      badge="MCP"
                      count={server.tools?.length}
                      expanded={expanded.has(key)}
                      onExpand={() => expandMcp(server)}
                    />
                    {expanded.has(key) && (
                      <ToolList
                        tools={server.tools}
                        emptyText={
                          listing?.loading
                            ? t('toolsPanel.toolsLoading')
                            : listing?.error !== undefined
                              ? t('toolsPanel.toolsFailed', { error: listing.error })
                              : t('toolsPanel.toolsNone')
                        }
                      />
                    )}
                  </div>
                );
              })}
            </div>
          </>
        )}
      </div>
    </div>
  );
}

function ToggleRow({
  label,
  monoLabel = false,
  on,
  onClick,
  badge,
  icon,
  disabled,
  count,
  expanded,
  onExpand,
}: {
  label: string;
  monoLabel?: boolean;
  on: boolean;
  onClick: () => void;
  badge: string;
  icon?: string | null;
  disabled?: boolean;
  /** How many tools it offers, once known. */
  count?: number;
  expanded: boolean;
  onExpand: () => void;
}): React.ReactElement {
  const { t } = useI18n();
  return (
    <div
      className={`flex w-full border transition-colors ${
        on
          ? 'border-neutral-300 bg-neutral-50 text-zinc-900 hover:border-neutral-400 dark:border-zinc-700 dark:bg-zinc-800/70 dark:text-zinc-100 dark:hover:border-zinc-500'
          : 'border-neutral-200 bg-white text-zinc-700 hover:border-neutral-400 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300 dark:hover:border-zinc-500'
      }`}
    >
      <button
        type="button"
        onClick={onClick}
        disabled={disabled}
        aria-pressed={on}
        className="flex min-w-0 flex-1 items-center gap-2.5 px-2.5 py-2 text-left transition-colors hover:bg-neutral-100/60 focus:outline-hidden disabled:opacity-50 dark:hover:bg-zinc-800/60"
      >
        <div
          className={`flex h-3.5 w-3.5 shrink-0 items-center justify-center border transition-colors ${
            on
              ? 'border-zinc-900 bg-zinc-900 text-white dark:border-zinc-100 dark:bg-zinc-100 dark:text-zinc-900'
              : 'border-neutral-300 bg-white dark:border-zinc-600 dark:bg-zinc-900'
          }`}
        >
          {on && (
            <svg
              className="h-2.5 w-2.5"
              fill="none"
              viewBox="0 0 24 24"
              stroke="currentColor"
              strokeWidth={3}
            >
              <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
            </svg>
          )}
        </div>
        {icon && (
          <img
            src={icon}
            alt=""
            aria-hidden="true"
            className="h-3.5 w-3.5 shrink-0 bg-white object-contain"
          />
        )}
        <span
          className={`flex-1 truncate ${monoLabel ? 'font-mono text-[11px]' : 'font-sans text-xs'} ${on ? 'font-semibold' : 'font-medium'}`}
        >
          {label}
        </span>
        {count !== undefined && (
          <span className="shrink-0 font-mono text-[10px] tabular-nums text-neutral-400 dark:text-zinc-500">
            {count}
          </span>
        )}
        <span
          className={`shrink-0 border px-1.5 py-px font-sans text-[10px] font-medium ${
            on
              ? 'border-neutral-300 bg-white text-zinc-700 dark:border-zinc-600 dark:bg-zinc-900 dark:text-zinc-300'
              : 'border-neutral-200 bg-neutral-50 text-neutral-500 dark:border-zinc-700 dark:bg-zinc-800/80 dark:text-zinc-400'
          }`}
        >
          {badge}
        </span>
      </button>
      <button
        type="button"
        onClick={onExpand}
        aria-expanded={expanded}
        aria-label={t(expanded ? 'toolsPanel.hideTools' : 'toolsPanel.showTools', {
          name: label,
        })}
        title={t(expanded ? 'toolsPanel.hideTools' : 'toolsPanel.showTools', { name: label })}
        className="flex w-7 shrink-0 items-center justify-center border-l border-neutral-200 text-neutral-500 transition-colors hover:bg-neutral-100 hover:text-zinc-900 focus:outline-hidden dark:border-zinc-800 dark:text-zinc-400 dark:hover:bg-zinc-700/60 dark:hover:text-zinc-100"
      >
        <svg
          className={`h-3 w-3 transition-transform ${expanded ? 'rotate-180' : ''}`}
          fill="none"
          viewBox="0 0 24 24"
          stroke="currentColor"
          strokeWidth={2}
          aria-hidden="true"
        >
          <path strokeLinecap="round" strokeLinejoin="round" d="M6 9l6 6 6-6" />
        </svg>
      </button>
    </div>
  );
}

/** The tools a server or service offers, read-only: they follow its switch. */
function ToolList({
  tools,
  emptyText,
}: {
  tools?: McpToolInfo[];
  emptyText: string;
}): React.ReactElement {
  if (!tools || tools.length === 0) {
    return (
      <p className="mt-1 ml-3 border-l border-neutral-200 px-2.5 py-1.5 font-sans text-[11px] font-normal leading-snug text-neutral-500 dark:border-zinc-800 dark:text-zinc-400">
        {emptyText}
      </p>
    );
  }
  return (
    <ul className="mt-1 ml-3 flex flex-col border-l border-neutral-200 dark:border-zinc-800">
      {tools.map((tool) => (
        <li key={tool.name} className="px-2.5 py-1.5" title={tool.description || undefined}>
          <span className="block break-all font-mono text-[11px] font-medium text-zinc-900 dark:text-zinc-100">
            {tool.name}
          </span>
          {tool.description && (
            <span className="mt-0.5 line-clamp-2 block font-sans text-[11px] font-normal leading-snug text-neutral-500 dark:text-zinc-400">
              {tool.description}
            </span>
          )}
        </li>
      ))}
    </ul>
  );
}
