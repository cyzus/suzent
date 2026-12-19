import { useI18n } from '../../i18n';
import React, { useCallback, useEffect, useState } from 'react';
import { LinkIcon, TrashIcon, TvIcon } from '@heroicons/react/24/outline';
import { BrutalIconButton } from '../BrutalButton';

import {
  fetchIdentity,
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
  type UserIdentity,
} from '../../lib/api';
import { onIdentityChanged } from '../identity/identityEvents';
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
          <SettingsListItem
            key={`pending:${p.pairing_code}`}
            className="border-neutral-400 p-3 dark:border-zinc-500"
          >
            <div className="flex w-full items-center justify-between gap-3">
              <div className="min-w-0">
                <div className="truncate font-semibold">
                  {p.display_name}{' '}
                  <span className="font-normal text-neutral-400">({p.platform})</span>
                </div>
                <div className="truncate font-mono text-xs text-neutral-600 dark:text-zinc-300">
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
                    <span className="h-2 w-2 shrink-0 rounded-full bg-emerald-500/80 dark:bg-emerald-400/80" />
                    <span className="truncate font-semibold">{node.display_name}</span>
                    <span className="text-sm text-neutral-400">{node.platform}</span>
                  </div>
                  {token && (
                    <BrutalIconButton
                      variant="default"
                      disabled={busy === token.device_id}
                      onClick={() => act(token.device_id, () => revokeDevice(token.device_id))}
                      label={t('settings.concise.remove')}
                      className="hover:border-red-300! hover:bg-red-50! hover:text-red-600! dark:hover:border-red-500/40! dark:hover:bg-red-950/30! dark:hover:text-red-400!"
                    >
                      <TrashIcon className="h-4 w-4 stroke-[1.75]" aria-hidden="true" />
                    </BrutalIconButton>
                  )}
                </div>
                {node.capabilities.length > 0 && (
                  <div className="border-t border-neutral-200 px-3 py-3 dark:border-zinc-700">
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
                <span className="h-2 w-2 shrink-0 rounded-full bg-neutral-300 dark:bg-zinc-600" />
                <span className="truncate font-semibold">{d.display_name}</span>
                <span className="text-sm text-neutral-400">{d.platform}</span>
              </div>
              <BrutalIconButton
                variant="default"
                disabled={busy === d.device_id}
                onClick={() => act(d.device_id, () => revokeDevice(d.device_id))}
                label={t('settings.concise.remove')}
                className="hover:border-red-300! hover:bg-red-50! hover:text-red-600! dark:hover:border-red-500/40! dark:hover:bg-red-950/30! dark:hover:text-red-400!"
              >
                <TrashIcon className="h-4 w-4 stroke-[1.75]" aria-hidden="true" />
              </BrutalIconButton>
            </div>
          </SettingsListItem>
        ))}

        {nodes.length === 0 && offline.length === 0 && pending.length === 0 && (
          <p className="font-mono text-xs text-neutral-500 dark:text-neutral-400">
            {t('settings.concise.accessoriesEmpty')}
          </p>
        )}

        {selected?.host && (
          <div className="border border-neutral-200 bg-neutral-50 dark:border-zinc-700 dark:bg-zinc-900">
            <button
              type="button"
              className="flex w-full items-center justify-between gap-3 px-3 py-2 text-left text-xs font-semibold hover:bg-neutral-100 dark:hover:bg-zinc-800"
              aria-expanded={showScreen}
              onClick={() => setShowScreen((open) => !open)}
            >
              <span>{t('settings.concise.addScreen')}</span>
              <span aria-hidden="true">{showScreen ? '−' : '+'}</span>
            </button>
            {showScreen && (
              <div className="border-t border-neutral-200 p-3 dark:border-zinc-700">
                {addressPicker && <div className="mb-3">{addressPicker}</div>}
                <BrowserNodeQR host={selected.host} port={config?.port ?? 25314} />
              </div>
            )}
          </div>
        )}

        <details className="group">
          <summary className="cursor-pointer text-xs font-medium text-neutral-500 hover:text-neutral-900 dark:text-neutral-400 dark:hover:text-white">
            {t('settings.concise.pairManually')}
          </summary>
          <div className="mt-2 space-y-2">
            <p className="font-mono text-[11px] text-neutral-400">
              {t('settings.concise.pairManuallyHint')}
            </p>
            {addressPicker}
            <div className="flex items-start gap-2">
              <pre className="flex-1 overflow-x-auto whitespace-pre-wrap break-all border border-neutral-200 bg-neutral-50 px-3 py-2 font-mono text-xs dark:border-zinc-700 dark:bg-zinc-900">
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
      <div className="space-y-3">
        {(peers.length > 0 || grants.length > 0) && (
          <div className="divide-y divide-neutral-200 border border-neutral-200 bg-white dark:divide-zinc-800 dark:border-zinc-700 dark:bg-zinc-900">
            {peers.map((peer) => (
              <div
                key={`peer:${peer.peer_id}`}
                className="flex items-center justify-between gap-3 px-4 py-3"
              >
                <div className="min-w-0">
                  <div className="truncate text-sm font-semibold">{peer.name}</div>
                  <div className="truncate font-mono text-xs text-neutral-500 dark:text-zinc-400">
                    {t('settings.concise.otherLinkControls', { address: peer.base_url })}
                  </div>
                </div>
                <BrutalIconButton
                  variant="default"
                  disabled={busy === peer.peer_id}
                  onClick={() => act(peer.peer_id, () => removePeer(peer.peer_id))}
                  label={t('settings.concise.remove')}
                  className="hover:border-red-300 hover:bg-red-50/70 hover:text-red-700 dark:hover:border-red-400/50 dark:hover:bg-red-950/30 dark:hover:text-red-300"
                >
                  <TrashIcon className="h-3.5 w-3.5" aria-hidden="true" />
                </BrutalIconButton>
              </div>
            ))}
            {grants.map((grant) => (
              <div
                key={`grant:${grant.device_id}`}
                className="flex items-center justify-between gap-3 px-4 py-3"
              >
                <div className="min-w-0">
                  <div className="truncate text-sm font-semibold">{grant.display_name}</div>
                  <div className="truncate font-mono text-xs text-neutral-500 dark:text-zinc-400">
                    {grant.scope === 'full'
                      ? t('settings.concise.otherLinkHostToken', { hint: grant.token_hint ?? '' })
                      : t('settings.concise.otherLinkControlsMe')}
                    {grant.last_triggered_at
                      ? ` · ${t('settings.concise.otherLinkLastUsed', { when: relativeTime(grant.last_triggered_at) })}`
                      : ''}
                  </div>
                </div>
                <BrutalIconButton
                  variant="default"
                  disabled={busy === grant.device_id}
                  onClick={() => act(grant.device_id, () => revokeDevice(grant.device_id))}
                  label={t('settings.concise.revoke')}
                  className="hover:border-red-300 hover:bg-red-50/70 hover:text-red-700 dark:hover:border-red-400/50 dark:hover:bg-red-950/30 dark:hover:text-red-300"
                >
                  <TrashIcon className="h-3.5 w-3.5" aria-hidden="true" />
                </BrutalIconButton>
              </div>
            ))}
          </div>
        )}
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
  const [identity, setIdentity] = useState<UserIdentity | null>(null);
  const [nodes, setNodes] = useState<ConnectedNode[]>([]);
  const [pending, setPending] = useState<PendingNode[]>([]);
  const [tokens, setTokens] = useState<ApprovedDevice[]>([]);
  const [peers, setPeers] = useState<ControlledPeer[]>([]);
  const [unauthorized, setUnauthorized] = useState<UnauthorizedTrigger[]>([]);
  const [config, setConfig] = useState<NodeAuthConfig | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadIdentity = useCallback(() => {
    fetchIdentity()
      .then((state) => setIdentity(state.identity))
      .catch(() => setIdentity(null));
  }, []);

  useEffect(() => {
    loadIdentity();
    return onIdentityChanged(loadIdentity);
  }, [loadIdentity]);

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
        <div className="border border-red-300 bg-red-50 px-3 py-2 font-mono text-xs text-red-800 dark:border-red-500/40 dark:bg-red-950/30 dark:text-red-200">
          {error}
        </div>
      )}

      {/* Network status — the toggle lives in Mesh; this is read-only. */}
      <NetworkAccessStrip />
      <MyDevicesCard
        peers={ownComputers}
        localNode={nodes.find(isLocalNode)}
        config={config}
        identity={identity}
        onIdentityChange={setIdentity}
      />
      <SharedKeysCard />
      {!identity && <MobileAccessCard config={config} />}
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
