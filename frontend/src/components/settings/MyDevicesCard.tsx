import React, { useCallback, useEffect, useState } from 'react';
import { ComputerDesktopIcon, DevicePhoneMobileIcon, LinkIcon } from '@heroicons/react/24/outline';

import { useI18n } from '../../i18n';
import {
  fetchIdentity,
  revokeIdentityDevice,
  setIdentityDevicePreset,
  type ConnectedNode,
  type ControlledPeer,
  type IdentityDevice,
  type IdentityPreset,
  type UserIdentity,
} from '../../lib/api';
import { isDesktop, verifyUser } from '../../lib/desktop';
import { BrutalSelect } from '../BrutalSelect';
import { AddDeviceFlow } from '../identity/AddDeviceFlow';
import {
  confirmSensitive,
  notifyIdentityChanged,
  onIdentityChanged,
} from '../identity/identityEvents';
import {
  Badge,
  SectionCardHeader,
  SettingsCard,
  SettingsListAction,
  SettingsListItem,
} from './SettingsCard';
import { LocalAttestRequests } from './LocalAttestRequests';
import { NodeInvokePanel, PeerInvokePanel } from './NodeInvokePanel';
import { PeerTriggerPanel } from './PeerTriggerPanel';

const PRESETS: IdentityPreset[] = ['full', 'chat', 'read'];

function deviceOrigin(
  device: IdentityDevice,
  devices: IdentityDevice[],
  t: (key: string, params?: Record<string, string | number>) => string
): string {
  if (device.first) return t('identity.originFirst');
  if (!device.added_by) return t('identity.originPhrase');
  const by = devices.find((other) => other.device_key === device.added_by);
  return by ? t('identity.originBy', { name: by.name }) : t('identity.originRemoved');
}

/** How this computer reaches another one of the identity, for its status chip. */
function routeOf(peer: ControlledPeer | undefined): 'direct' | 'relay' | 'offline' | 'waiting' {
  if (!peer) return 'waiting';
  if (!peer.online) return 'offline';
  return peer.route === 'relay' ? 'relay' : 'direct';
}

const ROUTE_TONE = {
  direct: 'green',
  relay: 'blue',
  offline: 'neutral',
  waiting: 'neutral',
} as const;

function DeviceRow({
  device,
  origin,
  busy,
  peer,
  localNode,
  myPreset,
  onPreset,
  onRevoke,
}: {
  device: IdentityDevice;
  origin: string;
  busy: boolean;
  /** The link to this computer, made from the roster; phones have none. */
  peer?: ControlledPeer;
  /** This computer's own capabilities, on its own row. */
  localNode?: ConnectedNode;
  /** What this computer may do on the others. */
  myPreset?: IdentityPreset;
  onPreset: (preset: IdentityPreset) => void;
  onRevoke: () => void;
}): React.ReactElement {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const computer = !device.platform && !device.app && !device.this_device;
  const route = routeOf(peer);
  const canOpen =
    (computer && peer && route !== 'offline' && myPreset !== 'read') ||
    (device.this_device && (localNode?.capabilities.length ?? 0) > 0);
  return (
    <SettingsListItem>
      <div className="flex w-full flex-col">
        <div className="flex flex-wrap items-center gap-3 px-3 py-2.5">
          {device.app ? (
            <LinkIcon className="h-5 w-5 shrink-0 stroke-2" />
          ) : device.platform ? (
            <DevicePhoneMobileIcon className="h-5 w-5 shrink-0 stroke-2" />
          ) : (
            <ComputerDesktopIcon className="h-5 w-5 shrink-0 stroke-2" />
          )}
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="truncate text-sm font-bold">{device.name}</span>
              {device.this_device && <Badge tone="blue">{t('identity.thisDevice')}</Badge>}
              {computer && <Badge tone={ROUTE_TONE[route]}>{t(`identity.route_${route}`)}</Badge>}
              {device.app && (
                <Badge tone="neutral">{t('identity.appDevice', { app: device.app })}</Badge>
              )}
            </div>
            <div className="text-[11px] text-neutral-500">
              <span className="font-mono">{device.fingerprint}</span> · {origin}
            </div>
          </div>
          {canOpen && (
            <SettingsListAction tone="blue" onClick={() => setOpen((value) => !value)}>
              {open ? t('identity.controlHide') : t('identity.controlShow')}
            </SettingsListAction>
          )}
          {device.this_device ? (
            <span className="text-xs font-bold uppercase">
              {t(`identity.preset_${device.preset}`)}
            </span>
          ) : device.app ? (
            <SettingsListAction tone="red" disabled={busy || !isDesktop()} onClick={onRevoke}>
              {t('identity.revoke')}
            </SettingsListAction>
          ) : (
            <>
              <BrutalSelect
                value={device.preset}
                ariaLabel={t('identity.presetLabel')}
                disabled={busy || !isDesktop()}
                onChange={(value) => onPreset(value as IdentityPreset)}
                options={PRESETS.map((preset) => ({
                  value: preset,
                  label: t(`identity.preset_${preset}`),
                  hint: t(`identity.presetHint_${preset}`),
                }))}
                menuAlign="end"
                className="w-40"
              />
              <SettingsListAction tone="red" disabled={busy || !isDesktop()} onClick={onRevoke}>
                {t('identity.revoke')}
              </SettingsListAction>
            </>
          )}
        </div>
        {open && canOpen && (
          <div className="space-y-3 border-t-2 border-brutal-black px-3 py-3 dark:border-zinc-600">
            {peer && <PeerTriggerPanel peerId={peer.peer_id} paused={false} />}
            {peer && myPreset === 'full' && <PeerInvokePanel peerId={peer.peer_id} />}
            {device.this_device && localNode && (
              <NodeInvokePanel nodeId={localNode.node_id} capabilities={localNode.capabilities} />
            )}
          </div>
        )}
      </div>
    </SettingsListItem>
  );
}

/** Settings → Devices: the devices that belong to the user's identity. */
export function MyDevicesCard({
  peers = [],
  localNode,
}: {
  peers?: ControlledPeer[];
  localNode?: ConnectedNode;
}): React.ReactElement | null {
  const { t } = useI18n();
  const [identity, setIdentity] = useState<UserIdentity | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [keysAtRisk, setKeysAtRisk] = useState<{ name: string; count: number } | null>(null);

  const load = useCallback(() => {
    fetchIdentity()
      .then((state) => setIdentity(state.identity))
      .catch(() => setIdentity(null));
  }, []);

  useEffect(() => {
    load();
    return onIdentityChanged(load);
  }, [load]);

  const act = async (action: () => Promise<{ identity: UserIdentity | null } | void>) => {
    setBusy(true);
    setError(null);
    try {
      const next = await action();
      if (next) {
        setIdentity(next.identity);
        notifyIdentityChanged();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  if (!identity) {
    // Outside an identity, this computer's own hardware controls still belong here.
    if (!localNode?.capabilities.length) return null;
    return (
      <SettingsCard>
        <SectionCardHeader
          icon={<ComputerDesktopIcon className="h-5 w-5 stroke-2" />}
          title={t('identity.thisDevice')}
          description={t('identity.localToolsDescription')}
        />
        <NodeInvokePanel nodeId={localNode.node_id} capabilities={localNode.capabilities} />
      </SettingsCard>
    );
  }
  const myPreset = identity.devices.find((device) => device.this_device)?.preset;
  const peerFor = (deviceKey: string): ControlledPeer | undefined =>
    peers.find((peer) => peer.device_key === deviceKey);

  return (
    <SettingsCard>
      <SectionCardHeader
        icon={<ComputerDesktopIcon className="h-5 w-5 stroke-2" />}
        title={t('identity.devicesTitle')}
        description={t('identity.devicesDescription')}
      />
      <div className="space-y-2">
        {identity.devices.map((device) => (
          <DeviceRow
            key={device.device_key}
            device={device}
            origin={deviceOrigin(device, identity.devices, t)}
            busy={busy}
            peer={peerFor(device.device_key)}
            localNode={device.this_device ? localNode : undefined}
            myPreset={myPreset}
            onPreset={(preset) =>
              void act(async () => {
                // Full control can add devices, so raising to it needs the owner.
                if (preset === 'full') {
                  const ok = await confirmSensitive(
                    verifyUser,
                    t('identity.raiseReason', { name: device.name }),
                    t('identity.raiseConfirm', { name: device.name })
                  );
                  if (!ok) return;
                }
                return setIdentityDevicePreset(device.device_key, preset);
              })
            }
            onRevoke={() =>
              void act(async () => {
                const ok = await confirmSensitive(
                  verifyUser,
                  t('identity.revokeReason', { name: device.name }),
                  t('identity.revokeConfirm', { name: device.name })
                );
                if (!ok) return;
                const next = await revokeIdentityDevice(device.device_key);
                setKeysAtRisk(
                  next.api_keys_at_risk ? { name: device.name, count: next.api_keys_at_risk } : null
                );
                return next;
              })
            }
          />
        ))}
      </div>
      {keysAtRisk && (
        <p
          role="status"
          className="mt-2 border-2 border-brutal-black bg-[#FFF4E5] p-3 text-xs dark:border-zinc-500 dark:bg-zinc-800"
        >
          {t('identity.revokedKeysWarning', keysAtRisk)}
        </p>
      )}
      {isDesktop() && <LocalAttestRequests />}
      {isDesktop() && <AddDeviceFlow />}
      {error && <p className="mt-2 text-xs font-bold text-brutal-red">{error}</p>}
    </SettingsCard>
  );
}
