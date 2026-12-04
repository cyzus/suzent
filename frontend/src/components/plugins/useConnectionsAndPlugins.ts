import { useCallback, useEffect, useState, type Dispatch, type SetStateAction } from 'react';
import { fetchMcpServers, fetchPlugins, type PluginInfo } from '../../lib/api';
import type { McpConnection } from './catalog';

interface ConnectionsAndPlugins {
  connections: McpConnection[];
  plugins: PluginInfo[];
  loading: boolean;
  error: string | null;
  /** Reload both lists; `quiet` keeps the current lists and spinner as they are. */
  load: (quiet?: boolean) => Promise<void>;
  setConnections: Dispatch<SetStateAction<McpConnection[]>>;
  setPlugins: Dispatch<SetStateAction<PluginInfo[]>>;
}

async function loadConnections(): Promise<{ list: McpConnection[]; warming: boolean }> {
  const data = await fetchMcpServers();
  const enabled = data.enabled || {};
  const status = data.status || {};
  const list: McpConnection[] = [
    ...Object.entries(data.urls || {}).map(([name, url]) => ({
      name,
      transport: 'url' as const,
      target: String(url),
      enabled: !!enabled[name],
      health: status[name],
    })),
    ...Object.entries(data.stdio || {}).map(([name, params]) => ({
      name,
      transport: 'stdio' as const,
      target: [params.command, ...(params.args ?? [])].join(' '),
      enabled: !!enabled[name],
      health: status[name],
    })),
  ];
  return { list, warming: Object.values(status).some((h) => h.state === 'warming') };
}

/** Plugins set up under Chat apps are left to that page. */
function listedPlugins(plugins: PluginInfo[]): PluginInfo[] {
  return plugins.filter((plugin) => !plugin.channel);
}

export function useConnectionsAndPlugins(): ConnectionsAndPlugins {
  const [connections, setConnections] = useState<McpConnection[]>([]);
  const [plugins, setPlugins] = useState<PluginInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [warming, setWarming] = useState(false);

  const load = useCallback(async (quiet = false): Promise<void> => {
    if (!quiet) setLoading(true);
    const [mcp, pluginList] = await Promise.allSettled([loadConnections(), fetchPlugins()]);
    if (mcp.status === 'fulfilled') {
      setConnections(mcp.value.list);
      setWarming(mcp.value.warming);
    }
    if (pluginList.status === 'fulfilled') setPlugins(listedPlugins(pluginList.value));
    const failure = [mcp, pluginList].find((result) => result.status === 'rejected');
    if (!quiet || !failure)
      setError(
        failure && failure.status === 'rejected'
          ? failure.reason instanceof Error
            ? failure.reason.message
            : String(failure.reason)
          : null
      );
    if (!quiet) setLoading(false);
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  // A first launch installs packages in the background; follow it until ready.
  useEffect(() => {
    if (!warming) return;
    const timer = window.setInterval(() => void load(true), 5000);
    return () => window.clearInterval(timer);
  }, [warming, load]);

  return { connections, plugins, loading, error, load, setConnections, setPlugins };
}
