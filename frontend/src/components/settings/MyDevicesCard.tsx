import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ComputerDesktopIcon,
  DevicePhoneMobileIcon,
  PencilIcon,
  QrCodeIcon,
  TrashIcon,
} from '@heroicons/react/24/outline';

import { useI18n } from '../../i18n';
import {
  fetchIdentity,
  revokeIdentityDevice,
  setIdentityDevicePreset,
  type ConnectedNode,
  type ControlledPeer,
  type IdentityDevice,
  type IdentityPreset,
  type NodeAuthConfig,
  type UserIdentity,
} from '../../lib/api';
import { isDesktop, verifyUser } from '../../lib/desktop';
import { isImeComposing } from '../../lib/ime';
import { mobileRequest, type MobileDevice } from '../../lib/mobileApi';
import { BrutalButton, BrutalIconButton } from '../BrutalButton';
import { BrutalSelect } from '../BrutalSelect';
import { AddDeviceFlow } from '../identity/AddDeviceFlow';
import {
  confirmSensitive,
  notifyIdentityChanged,
  onIdentityChanged,
} from '../identity/identityEvents';
import { Badge, SectionCardHeader, SettingsCard, SettingsListAction } from './SettingsCard';
import { LocalAttestRequests } from './LocalAttestRequests';
import { MobileAccessCard } from './MobileAccessCard';
import { RejoinRequests } from './RejoinRequests';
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
  mobileDevice,
  localNode,
  myPreset,
  onPreset,
  onRenameMobile,
  onRevoke,
}: {
  device: IdentityDevice;
  origin: string;
  busy: boolean;
  /** The link to this computer, made from the roster; phones have none. */
  peer?: ControlledPeer;
  /** Matching local mobile pairing record for an identity phone, when paired to this computer. */
  mobileDevice?: MobileDevice;
  /** This computer's own capabilities, on its own row. */
  localNode?: ConnectedNode;
  /** What this computer may do on the others. */
  myPreset?: IdentityPreset;
  onPreset: (preset: IdentityPreset) => void;
  onRenameMobile?: (name: string) => Promise<void>;
  onRevoke: () => void;
}): React.ReactElement {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [renaming, setRenaming] = useState(false);
  const [renameDraft, setRenameDraft] = useState('');
  const computer = !device.platform && !device.this_device;
  const route = routeOf(peer);
  const canOpen =
    (computer && peer && route !== 'offline' && myPreset !== 'read') ||
    (device.this_device && (localNode?.capabilities.length ?? 0) > 0);
  const displayName = mobileDevice?.custom_name || device.name;
  const platformLabel =
    device.platform === 'ios' ? 'iOS' : device.platform === 'android' ? 'Android' : null;
  return (
    <div className="flex w-full flex-col">
      <div className="flex flex-wrap items-center gap-3 px-4 py-3">
        {device.platform ? (
          <DevicePhoneMobileIcon className="h-4 w-4 shrink-0 text-neutral-500 dark:text-zinc-400" />
        ) : (
          <ComputerDesktopIcon className="h-4 w-4 shrink-0 text-neutral-500 dark:text-zinc-400" />
        )}
        <div className="min-w-0 flex-1">
          {renaming && mobileDevice && onRenameMobile ? (
            <form
              className="flex items-center gap-2"
              onSubmit={(event) => {
                event.preventDefault();
                void onRenameMobile(renameDraft).then(() => setRenaming(false));
              }}
            >
              <input
                autoFocus
                aria-label={t('mobileAccess.renameLabel')}
                className="min-w-0 flex-1 border border-neutral-300 bg-transparent px-2 py-1 text-xs focus:border-neutral-500 focus:outline-hidden dark:border-zinc-600 dark:focus:border-zinc-400"
                maxLength={100}
                placeholder={mobileDevice.display_name}
                value={renameDraft}
                disabled={busy}
                onChange={(event) => setRenameDraft(event.target.value)}
                onKeyDown={(event) => {
                  if (isImeComposing(event)) return;
                  if (event.key === 'Escape') setRenaming(false);
                }}
              />
              <BrutalButton size="xs" variant="primary" type="submit" disabled={busy}>
                {t('mobileAccess.savePermissions')}
              </BrutalButton>
              <BrutalButton
                size="xs"
                surface="flat"
                type="button"
                disabled={busy}
                onClick={() => setRenaming(false)}
              >
                {t('mobileAccess.cancelEdit')}
              </BrutalButton>
            </form>
          ) : (
            <div className="flex flex-wrap items-center gap-2">
              <span
                className="truncate text-sm font-semibold text-neutral-900 dark:text-white"
                title={displayName}
              >
                {displayName}
              </span>
              {device.this_device && <Badge tone="neutral">{t('identity.thisDevice')}</Badge>}
              {computer && <Badge tone={ROUTE_TONE[route]}>{t(`identity.route_${route}`)}</Badge>}
              {device.classical_only && (
                <Badge tone="amber" title={t('identity.classicalOnlyHint')}>
                  {t('identity.classicalOnly')}
                </Badge>
              )}
            </div>
          )}
          <div className="mt-0.5 text-xs text-neutral-500 dark:text-zinc-400">
            {platformLabel && `${platformLabel} · `}
            <span className="font-mono">{device.fingerprint}</span> · {origin}
          </div>
        </div>
        {!renaming && (
          <div className="flex shrink-0 items-center gap-2">
            {canOpen && (
              <SettingsListAction tone="blue" onClick={() => setOpen((value) => !value)}>
                {open ? t('identity.controlHide') : t('identity.controlShow')}
              </SettingsListAction>
            )}
            {mobileDevice && onRenameMobile && (
              <BrutalIconButton
                variant="default"
                disabled={busy}
                onClick={() => {
                  setRenameDraft(mobileDevice.custom_name ?? '');
                  setRenaming(true);
                }}
                label={t('mobileAccess.rename')}
              >
                <PencilIcon className="h-3.5 w-3.5" />
              </BrutalIconButton>
            )}
            {device.this_device ? (
              <span className="inline-flex h-7 items-center px-1.5 text-xs text-neutral-500 dark:text-zinc-400">
                {t(`identity.preset_${device.preset}`)}
              </span>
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
                  size="sm"
                  menuSize="compact"
                  menuMinWidth={200}
                  menuAlign="end"
                  className="w-28"
                />
                <BrutalIconButton
                  variant="default"
                  disabled={busy || !isDesktop()}
                  onClick={onRevoke}
                  label={t('identity.revoke')}
                  className="hover:border-red-300 hover:bg-red-50/70 hover:text-red-700 dark:hover:border-red-400/50 dark:hover:bg-red-950/30 dark:hover:text-red-300"
                >
                  <TrashIcon className="h-3.5 w-3.5" />
                </BrutalIconButton>
              </>
            )}
          </div>
        )}
      </div>
      {open && canOpen && (
        <div className="space-y-3 border-t border-neutral-200 bg-neutral-50/40 px-4 py-3 dark:border-zinc-800 dark:bg-zinc-950/30">
          {peer && <PeerTriggerPanel peerId={peer.peer_id} paused={false} />}
          {peer && myPreset === 'full' && <PeerInvokePanel peerId={peer.peer_id} />}
          {device.this_device && localNode && (
            <NodeInvokePanel nodeId={localNode.node_id} capabilities={localNode.capabilities} />
          )}
        </div>
      )}
    </div>
  );
}

/** Settings → Devices: the devices that belong to the user's identity. */
export function MyDevicesCard({
  peers = [],
  localNode,
  config = null,
  identity: controlledIdentity,
  onIdentityChange,
}: {
  peers?: ControlledPeer[];
  localNode?: ConnectedNode;
  config?: NodeAuthConfig | null;
  identity?: UserIdentity | null;
  onIdentityChange?: (next: UserIdentity | null) => void;
}): React.ReactElement | null {
  const { t } = useI18n();
  const isControlled = controlledIdentity !== undefined;
  const [internalIdentity, setInternalIdentity] = useState<UserIdentity | null>(null);
  const identity = isControlled ? controlledIdentity : internalIdentity;
  const updateIdentity = useCallback(
    (next: UserIdentity | null) => {
      if (isControlled) onIdentityChange?.(next);
      else setInternalIdentity(next);
    },
    [isControlled, onIdentityChange]
  );

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [keysAtRisk, setKeysAtRisk] = useState<{ name: string; count: number } | null>(null);
  const [mobileDevices, setMobileDevices] = useState<MobileDevice[]>([]);
  const [pairingPhoneOpen, setPairingPhoneOpen] = useState(false);

  const load = useCallback(() => {
    if (isControlled) return;
    fetchIdentity()
      .then((state) => setInternalIdentity(state.identity))
      .catch(() => setInternalIdentity(null));
  }, [isControlled]);

  useEffect(() => {
    if (isControlled) return;
    load();
    return onIdentityChanged(load);
  }, [isControlled, load]);

  const identityDeviceKeys = useMemo(
    () => new Set((identity?.devices ?? []).map((device) => device.device_key)),
    [identity]
  );

  const act = async (action: () => Promise<{ identity: UserIdentity | null } | void>) => {
    setBusy(true);
    setError(null);
    try {
      const next = await action();
      if (next) {
        updateIdentity(next.identity);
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
  const mobileFor = (deviceKey: string): MobileDevice | undefined =>
    mobileDevices.find((device) => device.device_key === deviceKey);

  const pairPhoneButton = (
    <BrutalButton
      size="sm"
      surface="flat"
      isActive={pairingPhoneOpen}
      onClick={() => setPairingPhoneOpen((open) => !open)}
    >
      <QrCodeIcon className="mr-1.5 inline h-4 w-4" aria-hidden="true" />
      {t('mobileAccess.generate')}
    </BrutalButton>
  );

  return (
    <SettingsCard>
      <SectionCardHeader
        icon={<ComputerDesktopIcon className="h-5 w-5 stroke-2" />}
        title={t('identity.devicesTitle')}
        description={t('identity.devicesDescription')}
      />
      <div className="divide-y divide-neutral-200 border border-neutral-200 bg-white dark:divide-zinc-800 dark:border-zinc-700 dark:bg-zinc-900">
        {identity.devices.map((device) => {
          const mobileDevice = mobileFor(device.device_key);
          return (
            <DeviceRow
              key={device.device_key}
              device={device}
              origin={deviceOrigin(device, identity.devices, t)}
              busy={busy}
              peer={peerFor(device.device_key)}
              mobileDevice={mobileDevice}
              localNode={device.this_device ? localNode : undefined}
              myPreset={myPreset}
              onRenameMobile={
                mobileDevice
                  ? (name) =>
                      act(async () => {
                        await mobileRequest(`devices/${mobileDevice.device_id}/rename`, { name });
                        notifyIdentityChanged();
                      })
                  : undefined
              }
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
                    next.api_keys_at_risk
                      ? { name: device.name, count: next.api_keys_at_risk }
                      : null
                  );
                  return next;
                })
              }
            />
          );
        })}
      </div>
      {keysAtRisk && (
        <p role="status" className="mt-2 text-xs text-neutral-600 dark:text-neutral-400">
          {t('identity.revokedKeysWarning', keysAtRisk)}
        </p>
      )}
      {isDesktop() && (
        <RejoinRequests
          onChanged={(next) => {
            updateIdentity(next.identity);
            notifyIdentityChanged();
          }}
        />
      )}
      {isDesktop() && <LocalAttestRequests />}
      {isDesktop() ? (
        <AddDeviceFlow extraTrigger={pairPhoneButton} />
      ) : (
        <div className="mt-3">{pairPhoneButton}</div>
      )}
      <MobileAccessCard
        config={config}
        embedded={{
          identityDeviceKeys,
          pairingOpen: pairingPhoneOpen,
          onPairingOpenChange: setPairingPhoneOpen,
          onDevicesChange: setMobileDevices,
        }}
      />
      {error && <p className="mt-2 text-xs font-bold text-brutal-red">{error}</p>}
    </SettingsCard>
  );
}
