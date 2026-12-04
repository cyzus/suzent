import { useI18n } from '../../i18n';
import React, { useCallback, useEffect, useState } from 'react';
import { LinkIcon, TvIcon } from '@heroicons/react/24/outline';

import {
  fetchNodes,
  fetchPendingNodes,
  fetchApprovedDevices,
  fetchUnauthorizedTriggers,
  fetchNodeConfig,
  approvePendingNode,
  denyPendingNode,
  revokeDevice,
  fetchPeers,
  removePeer,
  type ConnectedNode,
  type PendingNode,
  type ApprovedDevice,
  type NodeAuthConfig,
  type ControlledPeer,
  type UnauthorizedTrigger,
} from '../../lib/api';
import { BrutalSelect } from '../BrutalSelect';
import { SettingsHeader } from './SettingsHeader';
import { MyDevicesCard } from './MyDevicesCard';
import { SharedKeysCard } from './SharedKeysCard';
import { NodeInvokePanel } from './NodeInvokePanel';
import { CopyButton } from './CopyButton';
import { MobileAccessCard } from './MobileAccessCard';
import { RelayCard } from './RelayCard';
import { BrowserNodeQR } from './BrowserNodeQR';
import { NetworkAccessStrip } from './NetworkAccessCard';
import {
  SectionCardHeader,
  SettingsCard,
  SettingsListItem,
  SettingsListAction,
  SettingsPage,
} from './SettingsCard';
import { relativeTime } from '../../lib/chatUtils';

const POLL_MS = 4000;

function isLocalNode(node: ConnectedNode): boolean {
  return node.node_id.startsWith('local-');
}

/** Screens and other non-Suzent devices that lend this computer their hardware. */
function AccessoriesCard({
  nodes,
  pending,
  tokens,
  config,
  busy,
  act,
}: {
  nodes: ConnectedNode[];
  pending: PendingNode[];
  tokens: ApprovedDevice[];
  config: NodeAuthConfig | null;
  busy: string | null;
  act: (key: string, fn: () => Promise<void>) => void;
}): React.ReactElement {
  const { t } = useI18n();
  const [addrHost, setAddrHost] = useState<string | null>(null);
  const [showScreen, setShowScreen] = useState(false);
  const addresses = config?.addresses ?? [];
  const selected = addresses.find((a) => a.host === addrHost) ?? addresses[0] ?? null;
  const gatewayUrl =
    selected?.gateway_url ?? config?.gateway_url ?? 'ws://<this-machine>:25314/ws/node';
  const hostCommand = `suzent node host --name "My Device" --url ${gatewayUrl}`;
  const connected = new Set(nodes.map((n) => n.display_name));
  const offline = tokens.filter((d) => d.scope === 'node' && !connected.has(d.display_name));
  const addressPicker = addresses.length > 1 && (
    <BrutalSelect
      value={selected?.host ?? ''}
      onChange={setAddrHost}
      options={addresses.map((a) => ({ value: a.host, label: `${a.label} · ${a.host}` }))}
    />
  );

  return (
    <SettingsCard>
      <SectionCardHeader
        icon={<TvIcon className="h-5 w-5 stroke-2" />}
        iconTone="neutral"
        title={t('settings.concise.accessoriesTitle')}
        description={t('settings.concise.accessoriesDescription')}
      />
      <div className="space-y-3">
        {pending.map((p) => (
          <SettingsListItem key={`pending:${p.pairing_code}`} className="border-brutal-blue p-3">
            <div className="flex w-full items-center justify-between gap-3">
              <div className="min-w-0">
                <div className="truncate font-bold">
                  {p.display_name}{' '}
                  <span className="font-normal text-neutral-400">({p.platform})</span>
                </div>
                <div className="truncate font-mono text-xs text-brutal-blue">
                  {t('settings.concise.accessoryWantsToConnect', { code: p.pairing_code })}
                </div>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                <SettingsListAction
                  tone="blue"
                  disabled={busy === p.pairing_code}
                  onClick={() => act(p.pairing_code, () => approvePendingNode(p.pairing_code))}
                >
                  {t('settings.concise.approve')}
                </SettingsListAction>
                <SettingsListAction
                  tone="red"
                  disabled={busy === p.pairing_code}
                  onClick={() => act(p.pairing_code, () => denyPendingNode(p.pairing_code))}
                >
                  {t('settings.concise.deny')}
                </SettingsListAction>
              </div>
            </div>
          </SettingsListItem>
        ))}

        {nodes.map((node) => {
          const token = tokens.find((d) => d.display_name === node.display_name);
          return (
            <SettingsListItem key={node.node_id}>
              <div className="flex w-full flex-col">
                <div className="flex items-center justify-between gap-3 px-3 py-2.5">
                  <div className="flex min-w-0 items-center gap-2">
                    <span className="h-3 w-3 shrink-0 border border-brutal-black bg-brutal-green" />
                    <span className="truncate font-bold">{node.display_name}</span>
                    <span className="text-sm text-neutral-400">{node.platform}</span>
                  </div>
                  {token && (
                    <SettingsListAction
                      tone="red"
                      disabled={busy === token.device_id}
                      onClick={() => act(token.device_id, () => revokeDevice(token.device_id))}
                    >
                      {t('settings.concise.remove')}
                    </SettingsListAction>
                  )}
                </div>
                {node.capabilities.length > 0 && (
                  <div className="border-t-2 border-brutal-black px-3 py-3 dark:border-zinc-600">
                    <NodeInvokePanel nodeId={node.node_id} capabilities={node.capabilities} />
                  </div>
                )}
              </div>
            </SettingsListItem>
          );
        })}

        {offline.map((d) => (
          <SettingsListItem key={d.device_id} className="p-3">
            <div className="flex w-full items-center justify-between gap-3">
              <div className="flex min-w-0 items-center gap-2">
                <span className="h-3 w-3 shrink-0 border border-brutal-black bg-neutral-300 dark:bg-zinc-700" />
                <span className="truncate font-bold">{d.display_name}</span>
                <span className="text-sm text-neutral-400">{d.platform}</span>
              </div>
              <SettingsListAction
                tone="red"
                disabled={busy === d.device_id}
                onClick={() => act(d.device_id, () => revokeDevice(d.device_id))}
              >
                {t('settings.concise.remove')}
              </SettingsListAction>
            </div>
          </SettingsListItem>
        ))}

        {nodes.length === 0 && offline.length === 0 && pending.length === 0 && (
          <p className="font-mono text-xs text-neutral-500 dark:text-neutral-400">
            {t('settings.concise.accessoriesEmpty')}
          </p>
        )}

        {selected?.host && (
          <div className="border-2 border-brutal-black bg-neutral-50 dark:border-white dark:bg-zinc-900">
            <button
              type="button"
              className="flex w-full items-center justify-between gap-3 px-3 py-2 text-left text-xs font-black uppercase tracking-wide hover:bg-neutral-100 dark:hover:bg-zinc-800"
              aria-expanded={showScreen}
              onClick={() => setShowScreen((open) => !open)}
            >
              <span>{t('settings.concise.addScreen')}</span>
              <span aria-hidden="true">{showScreen ? '−' : '+'}</span>
            </button>
            {showScreen && (
              <div className="border-t-2 border-brutal-black p-3 dark:border-white">
                {addressPicker && <div className="mb-3">{addressPicker}</div>}
                <BrowserNodeQR host={selected.host} port={config?.port ?? 25314} />
              </div>
            )}
          </div>
        )}

        <details className="group">
          <summary className="cursor-pointer text-xs font-bold uppercase text-neutral-500 hover:text-brutal-black dark:text-neutral-400 dark:hover:text-white">
            {t('settings.concise.pairManually')}
          </summary>
          <div className="mt-2 space-y-2">
            <p className="font-mono text-[11px] text-neutral-400">
              {t('settings.concise.pairManuallyHint')}
            </p>
            {addressPicker}
            <div className="flex items-start gap-2">
              <pre className="flex-1 overflow-x-auto whitespace-pre-wrap break-all border-2 border-brutal-black bg-neutral-50 px-3 py-2 font-mono text-xs dark:border-white dark:bg-zinc-900">
                {hostCommand}
              </pre>
              <CopyButton value={hostCommand} tone="blue" />
            </div>
          </div>
        </details>
      </div>
    </SettingsCard>
  );
}

/** Links made before the identity: kept working, shown so they can be removed. */
function OtherLinksCard({
  peers,
  grants,
  unauthorized,
  busy,
  act,
}: {
  peers: ControlledPeer[];
  grants: ApprovedDevice[];
  unauthorized: UnauthorizedTrigger[];
  busy: string | null;
  act: (key: string, fn: () => Promise<void>) => void;
}): React.ReactElement | null {
  const { t } = useI18n();
  if (peers.length === 0 && grants.length === 0 && unauthorized.length === 0) return null;
  return (
    <SettingsCard>
      <SectionCardHeader
        icon={<LinkIcon className="h-5 w-5 stroke-2" />}
        iconTone="neutral"
        title={t('settings.concise.otherLinksTitle')}
        description={t('settings.concise.otherLinksDescription')}
      />
      <div className="space-y-2">
        {peers.map((peer) => (
          <SettingsListItem key={`peer:${peer.peer_id}`} className="p-3">
            <div className="flex w-full items-center justify-between gap-3">
              <div className="min-w-0">
                <div className="truncate font-bold">{peer.name}</div>
                <div className="truncate font-mono text-[11px] text-neutral-500">
                  {t('settings.concise.otherLinkControls', { address: peer.base_url })}
                </div>
              </div>
              <SettingsListAction
                tone="red"
                disabled={busy === peer.peer_id}
                onClick={() => act(peer.peer_id, () => removePeer(peer.peer_id))}
              >
                {t('settings.concise.remove')}
              </SettingsListAction>
            </div>
          </SettingsListItem>
        ))}
        {grants.map((grant) => (
          <SettingsListItem key={`grant:${grant.device_id}`} className="p-3">
            <div className="flex w-full items-center justify-between gap-3">
              <div className="min-w-0">
                <div className="truncate font-bold">{grant.display_name}</div>
                <div className="truncate font-mono text-[11px] text-neutral-500">
                  {grant.scope === 'full'
                    ? t('settings.concise.otherLinkHostToken', { hint: grant.token_hint ?? '' })
                    : t('settings.concise.otherLinkControlsMe')}
                  {grant.last_triggered_at
                    ? ` · ${t('settings.concise.otherLinkLastUsed', { when: relativeTime(grant.last_triggered_at) })}`
                    : ''}
                </div>
              </div>
              <SettingsListAction
                tone="red"
                disabled={busy === grant.device_id}
                onClick={() => act(grant.device_id, () => revokeDevice(grant.device_id))}
              >
                {t('settings.concise.revoke')}
              </SettingsListAction>
            </div>
          </SettingsListItem>
        ))}
        {unauthorized.length > 0 && (
          <details className="font-mono text-[11px] text-neutral-400">
            <summary className="cursor-pointer select-none hover:text-neutral-500 dark:hover:text-neutral-300">
              {t('settings.concise.blockedTriggers', { count: unauthorized.length })}
            </summary>
            <div className="mt-1 space-y-0.5 pl-3">
              {unauthorized
                .slice(-5)
                .reverse()
                .map((u, i) => (
                  <div key={i} className="truncate">
                    {relativeTime(u.at)} · {u.client_host}
                    {u.claimed_id ? ` (${u.claimed_id})` : ''}
                  </div>
                ))}
            </div>
          </details>
        )}
      </div>
    </SettingsCard>
  );
}

export function DevicesTab(): React.ReactElement {
  const { t } = useI18n();
  const [nodes, setNodes] = useState<ConnectedNode[]>([]);
  const [pending, setPending] = useState<PendingNode[]>([]);
  const [tokens, setTokens] = useState<ApprovedDevice[]>([]);
  const [peers, setPeers] = useState<ControlledPeer[]>([]);
  const [unauthorized, setUnauthorized] = useState<UnauthorizedTrigger[]>([]);
  const [config, setConfig] = useState<NodeAuthConfig | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    const [n, p, d, pe, ua] = await Promise.all([
      fetchNodes(),
      fetchPendingNodes(),
      fetchApprovedDevices(),
      fetchPeers(),
      fetchUnauthorizedTriggers(),
    ]);
    setNodes(n);
    setPending(p);
    setTokens(d);
    setPeers(pe);
    setUnauthorized(ua);
  }, []);

  useEffect(() => {
    void refresh();
    fetchNodeConfig()
      .then(setConfig)
      .catch(() => undefined);
    const id = setInterval(() => void refresh(), POLL_MS);
    return () => clearInterval(id);
  }, [refresh]);

  const act = (key: string, fn: () => Promise<void>): void => {
    setBusy(key);
    setError(null);
    fn()
      .then(refresh)
      .catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)))
      .finally(() => setBusy(null));
  };

  const ownComputers = peers.filter((peer) => peer.device_key);
  const otherPeers = peers.filter((peer) => !peer.device_key);
  const otherGrants = tokens.filter(
    (d) => d.scope !== 'node' && !(d.node_identity ?? '').startsWith('identity:')
  );

  return (
    <SettingsPage>
      <SettingsHeader title={t('settings.categories.devices')} />

      {error && (
        <div className="border-2 border-brutal-red bg-red-50 px-3 py-2 font-mono text-xs text-brutal-red dark:bg-red-900/20">
          {error}
        </div>
      )}

      {/* Network status — the toggle lives in Mesh; this is read-only. */}
      <NetworkAccessStrip />
      <MyDevicesCard peers={ownComputers} localNode={nodes.find(isLocalNode)} />
      <SharedKeysCard />
      <MobileAccessCard config={config} />
      <RelayCard />
      <AccessoriesCard
        nodes={nodes.filter((node) => !isLocalNode(node))}
        pending={pending}
        tokens={tokens}
        config={config}
        busy={busy}
        act={act}
      />
      <OtherLinksCard
        peers={otherPeers}
        grants={otherGrants}
        unauthorized={unauthorized}
        busy={busy}
        act={act}
      />
    </SettingsPage>
  );
}
