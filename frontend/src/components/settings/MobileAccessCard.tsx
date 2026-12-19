import { resourcePaths } from '../../lib/resourceAPI.generated';
import React, { useCallback, useEffect, useId, useState, useRef } from 'react';
import QRCode from 'qrcode';
import {
  AdjustmentsHorizontalIcon,
  DevicePhoneMobileIcon,
  PencilIcon,
  QrCodeIcon,
  TrashIcon,
  XMarkIcon,
} from '@heroicons/react/24/outline';
import { useI18n } from '../../i18n';
import { getApiBase, type NodeAuthConfig } from '../../lib/api';
import { isImeComposing } from '../../lib/ime';
import {
  mobileRequest,
  cancelMobileInvitation,
  mobilePairingPayload,
  mobilePairingOrigins,
  MobileRequestError,
  type MobileDevice,
  type MobileInvitation,
  type MobileJoinRequest,
  type MobilePending,
  type MobilePermissions,
} from '../../lib/mobileApi';
import { BrutalButton, BrutalIconButton } from '../BrutalButton';
import { BrutalMultiSelect } from '../BrutalMultiSelect';
import { Badge, SectionCardHeader, SettingsCard } from './SettingsCard';
import { CopyButton } from './CopyButton';
import { verifyUser } from '../../lib/desktop';
import {
  confirmSensitive,
  notifyIdentityChanged,
  onIdentityChanged,
} from '../identity/identityEvents';

const emptyPermissions = (): MobilePermissions => ({
  chat_ids: [],
  all_chats: false,
  create_chats: false,
  manage_chats: false,
  send: false,
  stop: false,
  approve_tools: false,
});

const PERMISSION_KEYS = [
  'all_chats',
  'create_chats',
  'manage_chats',
  'send',
  'stop',
  'approve_tools',
] as const;

type PermissionPreset = 'full' | 'chat' | 'read';

const PRESETS: Record<PermissionPreset, () => MobilePermissions> = {
  full: () => ({
    ...emptyPermissions(),
    all_chats: true,
    create_chats: true,
    manage_chats: true,
    send: true,
    stop: true,
    approve_tools: true,
  }),
  chat: () => ({
    ...emptyPermissions(),
    all_chats: true,
    create_chats: true,
    send: true,
    stop: true,
  }),
  read: () => ({ ...emptyPermissions(), all_chats: true }),
};

const fullPermissions = PRESETS.full;

function presetOf(permissions: MobilePermissions): PermissionPreset | 'custom' {
  const match = (Object.keys(PRESETS) as PermissionPreset[]).find((preset) => {
    const expected = PRESETS[preset]();
    return PERMISSION_KEYS.every((key) => permissions[key] === expected[key]);
  });
  return match ?? 'custom';
}

function PermissionPicker({
  permissions,
  setPermissions,
  chats,
  busy,
}: {
  permissions: MobilePermissions;
  setPermissions: (value: MobilePermissions) => void;
  chats: { id: string; title: string }[];
  busy: boolean;
}): React.ReactElement {
  const { t } = useI18n();
  const groupName = useId();
  const matched = presetOf(permissions);
  const [customizing, setCustomizing] = useState(matched === 'custom');
  const selected = customizing ? 'custom' : matched;
  return (
    <div className="space-y-3">
      <div role="radiogroup" aria-label={t('mobileAccess.accessSettings')} className="grid gap-2">
        {(['full', 'chat', 'read', 'custom'] as const).map((preset) => (
          <label
            key={preset}
            className={`flex cursor-pointer items-start gap-2 border p-2 text-sm transition-colors ${
              selected === preset
                ? 'border-neutral-900 bg-neutral-100 dark:border-zinc-300 dark:bg-zinc-800'
                : 'border-neutral-200 hover:border-neutral-300 dark:border-zinc-700 dark:hover:border-zinc-600'
            } ${busy ? 'cursor-not-allowed opacity-60' : ''}`}
          >
            <input
              type="radio"
              name={groupName}
              className="mt-1"
              disabled={busy}
              checked={selected === preset}
              onChange={() => {
                setCustomizing(preset === 'custom');
                if (preset !== 'custom') setPermissions(PRESETS[preset]());
              }}
            />
            <span>
              <span className="block font-bold">{t(`mobileAccess.preset_${preset}`)}</span>
              <span className="block text-xs text-neutral-500 dark:text-neutral-400">
                {t(`mobileAccess.preset_${preset}_help`)}
              </span>
            </span>
          </label>
        ))}
      </div>
      {selected === 'custom' && (
        <BrutalMultiSelect
          variant="list"
          disabled={busy}
          value={PERMISSION_KEYS.filter((key) => permissions[key])}
          options={PERMISSION_KEYS.map((key) => ({ value: key, label: t(`mobileAccess.${key}`) }))}
          onChange={(selected) =>
            setPermissions({
              ...permissions,
              ...Object.fromEntries(PERMISSION_KEYS.map((key) => [key, selected.includes(key)])),
            })
          }
        />
      )}
      {selected === 'custom' && !permissions.all_chats && (
        <BrutalMultiSelect
          variant="list"
          label={t('mobileAccess.sharedChats')}
          disabled={busy}
          value={permissions.chat_ids}
          options={chats.map((chat) => ({ value: chat.id, label: chat.title }))}
          onChange={(chat_ids) => setPermissions({ ...permissions, chat_ids })}
        />
      )}
      <p className="text-xs text-neutral-500 dark:text-neutral-400">
        {t('mobileAccess.toolPolicy')}
      </p>
    </div>
  );
}

function ApprovePhone({
  device,
  chats,
  busy,
  decide,
}: {
  device: MobilePending;
  chats: { id: string; title: string }[];
  busy: boolean;
  decide: (id: string, permissions: MobilePermissions | null) => void;
}): React.ReactElement {
  const { t } = useI18n();
  const [permissions, setPermissions] = useState<MobilePermissions>(fullPermissions);
  return (
    <div className="border border-neutral-200 dark:border-zinc-700 p-4 space-y-3">
      <strong>
        {device.display_name} · {device.platform}
      </strong>
      <PermissionPicker
        permissions={permissions}
        setPermissions={setPermissions}
        chats={chats}
        busy={busy}
      />
      <div className="flex gap-2">
        <BrutalButton
          disabled={busy}
          variant="primary"
          size="sm"
          onClick={() => decide(device.pairing_id, permissions)}
        >
          {t('mobileAccess.approve')}
        </BrutalButton>
        <BrutalButton
          surface="flat"
          size="sm"
          disabled={busy}
          onClick={() => decide(device.pairing_id, null)}
        >
          {t('mobileAccess.deny')}
        </BrutalButton>
      </div>
    </div>
  );
}

const SETTLED_KEY = 'suzent-mobile-replace-settled';
const SETTLED_LIMIT = 50;
/** A phone paired this recently may have replaced another one the computer could not recognize. */
const REPLACE_WINDOW_SECONDS = 60 * 60;

function readSettled(): string[] {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(SETTLED_KEY) ?? '[]');
    return Array.isArray(value) ? value.filter((item) => typeof item === 'string') : [];
  } catch {
    return [];
  }
}

export interface EmbeddedMobileOptions {
  /** Device keys already rendered on the identity roster, so phones aren't listed twice. */
  identityDeviceKeys: ReadonlySet<string>;
  /** Controls whether the inline QR pairing panel is open. */
  pairingOpen: boolean;
  onPairingOpenChange: (open: boolean) => void;
  /** Syncs local paired phone records back to MyDevicesCard (for inline rename). */
  onDevicesChange?: (devices: MobileDevice[]) => void;
}

export function MobileAccessCard({
  config,
  embedded,
}: {
  config: NodeAuthConfig | null;
  embedded?: EmbeddedMobileOptions;
}): React.ReactElement | null {
  const { t } = useI18n();
  const [origin, setOrigin] = useState('');
  const [permissions, setPermissions] = useState<MobilePermissions>(fullPermissions);
  const invitationRef = useRef<MobileInvitation | null>(null);
  const mounted = useRef(true);
  const knownKeysRef = useRef<string | null>(null);
  const onDevicesChangeRef = useRef(embedded?.onDevicesChange);
  onDevicesChangeRef.current = embedded?.onDevicesChange;
  useEffect(() => {
    mounted.current = true;
    const discard = () => {
      const active = invitationRef.current;
      invitationRef.current = null;
      if (active) void cancelMobileInvitation(active.pairing_id).catch(() => {});
    };
    window.addEventListener('pagehide', discard);
    return () => {
      mounted.current = false;
      window.removeEventListener('pagehide', discard);
      discard();
    };
  }, []);
  const [invitation, setInvitation] = useState<MobileInvitation | null>(null);
  const [payload, setPayload] = useState('');
  const [qr, setQR] = useState('');
  const [now, setNow] = useState(Date.now());
  const [pending, setPending] = useState<MobilePending[]>([]);
  const [joinRequests, setJoinRequests] = useState<MobileJoinRequest[]>([]);
  const [devices, setDevices] = useState<MobileDevice[]>([]);
  const [chats, setChats] = useState<{ id: string; title: string }[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [editing, setEditing] = useState<{
    deviceId: string;
    permissions: MobilePermissions;
  } | null>(null);
  const [renaming, setRenaming] = useState<{ deviceId: string; name: string } | null>(null);
  const [settled, setSettled] = useState<string[]>(readSettled);
  const settle = (deviceId: string) => {
    const next = [...settled, deviceId].slice(-SETTLED_LIMIT);
    setSettled(next);
    try {
      localStorage.setItem(SETTLED_KEY, JSON.stringify(next));
    } catch {
      // The question comes back after a reload; nothing is lost.
    }
  };
  useEffect(() => {
    if (config?.lan_host)
      setOrigin((current) => current || `http://${config.lan_host}:${config.port}`);
  }, [config]);
  const refresh = useCallback(async () => {
    const [pendingResult, deviceResult, joinResult] = await Promise.all([
      mobileRequest<{ pending: MobilePending[] }>('pairing/pending'),
      mobileRequest<{ devices: MobileDevice[] }>('devices'),
      mobileRequest<{ requests: MobileJoinRequest[] }>('identity/requests').catch(() => ({
        requests: [],
      })),
    ]);
    setPending(pendingResult.pending);
    setJoinRequests(joinResult.requests);
    setDevices(deviceResult.devices);
    onDevicesChangeRef.current?.(deviceResult.devices);
    const keySig = deviceResult.devices
      .map((d) => d.device_key ?? '')
      .filter(Boolean)
      .sort()
      .join(',');
    if (knownKeysRef.current !== null && knownKeysRef.current !== keySig) {
      notifyIdentityChanged();
    }
    knownKeysRef.current = keySig;
    setEditing((current) =>
      current && !deviceResult.devices.some((device) => device.device_id === current.deviceId)
        ? null
        : current
    );
    setRenaming((current) =>
      current && !deviceResult.devices.some((device) => device.device_id === current.deviceId)
        ? null
        : current
    );
  }, []);
  useEffect(() => {
    let alive = true;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try {
        if (alive) await refresh();
      } catch {
        if (alive) setError(t('mobileAccess.loadError'));
      }
      if (alive) timer = setTimeout(poll, 2000);
    };
    void poll();
    const stopIdentity = onIdentityChanged(() => void refresh().catch(() => undefined));
    const clock = setInterval(() => setNow(Date.now()), 1000);
    void fetch(`${getApiBase()}${resourcePaths.chats()}?limit=1000`)
      .then(async (response) => {
        if (!response.ok) throw new Error();
        const result = await response.json();
        if (alive) setChats(result.chats);
      })
      .catch(() => {
        if (alive) setError(t('mobileAccess.loadError'));
      });
    return () => {
      alive = false;
      clearTimeout(timer);
      clearInterval(clock);
      stopIdentity();
    };
  }, [refresh, t]);
  const act = async (operation: () => Promise<void>) => {
    setBusy(true);
    setError('');
    try {
      await operation();
      await refresh();
    } catch (failure) {
      const reason = failure instanceof MobileRequestError ? failure.reason : undefined;
      setError(
        reason === 'revoked'
          ? t('mobileAccess.joinRevoked')
          : reason === 'cannot_link'
            ? t('mobileAccess.joinCannotLink')
            : t('mobileAccess.actionError')
      );
    } finally {
      setBusy(false);
    }
  };
  const clearInvitation = () => {
    invitationRef.current = null;
    setInvitation(null);
    setPayload('');
    setQR('');
  };
  const cancelActive = async () => {
    const active = invitationRef.current;
    if (active) await cancelMobileInvitation(active.pairing_id);
    clearInvitation();
  };
  const generate = () =>
    void act(async () => {
      const candidates = mobilePairingOrigins(origin, config?.addresses);
      mobilePairingPayload(origin, { pairing_id: '', invitation: '', expires_at: 0 }, candidates);
      await cancelActive();
      // Permissions go with the desktop's approval, so a leaked QR code grants nothing on its own.
      const next = await mobileRequest<MobileInvitation>('pairing/invite', {
        local_tls: new URL(origin).protocol !== 'https:',
      });
      if (!mounted.current) {
        await cancelMobileInvitation(next.pairing_id);
        return;
      }
      invitationRef.current = next;
      try {
        const value = mobilePairingPayload(origin, next, candidates);
        // Shown on a screen, not printed, so damage tolerance matters less than density.
        const image = await QRCode.toDataURL(value, {
          errorCorrectionLevel: 'L',
          margin: 4,
          scale: 6,
          color: { dark: '#000000ff', light: '#ffffffff' },
        });
        if (!mounted.current || invitationRef.current !== next) return;
        setInvitation(next);
        setPayload(value);
        setQR(image);
      } catch (error) {
        await cancelMobileInvitation(next.pairing_id);
        invitationRef.current = null;
        throw error;
      }
    });
  const decide = (id: string, permissions: MobilePermissions | null) =>
    void act(async () => {
      // Detach before sending: leaving the page mid-request must not cancel what is being decided.
      const active = invitationRef.current;
      const detached = active?.pairing_id === id;
      if (detached) invitationRef.current = null;
      try {
        await mobileRequest(`pairing/${id}/decide`, { permissions });
      } catch (error) {
        if (detached && mounted.current) invitationRef.current = active;
        throw error;
      }
      if (detached) clearInvitation();
    });
  const expired = invitation !== null && invitation.expires_at * 1000 <= now;
  const invitationActive = invitation !== null && !expired;
  const scanned = invitationActive
    ? pending.find((device) => device.pairing_id === invitation.pairing_id)
    : undefined;
  const activeJoinRequests = joinRequests.filter((request) => request.expires_at * 1000 > now);
  const activePending = pending.filter(
    (device) => device.expires_at * 1000 > now && device !== scanned
  );
  // In embedded mode, phones already listed on the identity roster are managed there.
  const visibleDevices = embedded
    ? devices.filter(
        (device) => !device.device_key || !embedded.identityDeviceKeys.has(device.device_key)
      )
    : devices;
  // Replacement prompt applies to any just-paired phone, including one that already joined identity.
  const replacePrompts = devices.filter(
    (device) =>
      now / 1000 - device.approved_at < REPLACE_WINDOW_SECONDS &&
      !settled.includes(device.device_id) &&
      devices.some((other) => other.approved_at < device.approved_at)
  );
  const showPairingPanel =
    !embedded || embedded.pairingOpen || invitationActive || !!scanned || expired;

  const closePairing = () => {
    void act(cancelActive);
    embedded?.onPairingOpenChange(false);
  };

  const renderPermissionSummary = (device: MobileDevice) => {
    if (presetOf(device.permissions) !== 'custom') {
      return t(`mobileAccess.preset_${presetOf(device.permissions)}`);
    }
    const parts: string[] = [
      device.permissions.all_chats
        ? t('mobileAccess.shortAllChats')
        : t('mobileAccess.chatCount', { count: device.permissions.chat_ids.length }),
      ...PERMISSION_KEYS.filter((key) => key !== 'all_chats' && device.permissions[key]).map(
        (key) => t(`mobileAccess.short_${key}`)
      ),
    ];
    if (PERMISSION_KEYS.every((key) => key === 'all_chats' || !device.permissions[key])) {
      parts.push(t('mobileAccess.readOnly'));
    }
    return parts.join(' · ');
  };

  if (
    embedded &&
    !showPairingPanel &&
    !error &&
    activeJoinRequests.length === 0 &&
    activePending.length === 0 &&
    replacePrompts.length === 0 &&
    visibleDevices.length === 0
  ) {
    return null;
  }

  const pairingPanel = (
    <div
      className={
        embedded
          ? 'space-y-4 border border-neutral-200 bg-neutral-50/50 p-4 dark:border-zinc-700 dark:bg-zinc-900/60'
          : 'space-y-4'
      }
    >
      {embedded && (
        <div className="flex items-center justify-between gap-2">
          <span className="text-sm font-semibold text-neutral-900 dark:text-white">
            {t('mobileAccess.ready')}
          </span>
          {!scanned && (
            <BrutalIconButton
              variant="default"
              disabled={busy}
              onClick={closePairing}
              label={t('mobileAccess.cancelEdit')}
            >
              <XMarkIcon className="h-3.5 w-3.5" aria-hidden="true" />
            </BrutalIconButton>
          )}
        </div>
      )}
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(240px,0.8fr)]">
        <div className="min-w-0 space-y-3">
          <p className="text-xs leading-relaxed text-neutral-600 dark:text-zinc-400">
            1. {t('mobileAccess.prepareStep')} · 2. {t('mobileAccess.scanStep')} · 3.{' '}
            {t('mobileAccess.confirmStep')}
          </p>
          <details className="border border-neutral-200 bg-white px-3 py-2.5 dark:border-zinc-700 dark:bg-zinc-900">
            <summary className="cursor-pointer text-xs font-semibold text-neutral-800 dark:text-zinc-200">
              {t('mobileAccess.accessSettings')}
            </summary>
            <div className="space-y-3 pt-3">
              <PermissionPicker
                permissions={permissions}
                setPermissions={setPermissions}
                chats={chats}
                busy={busy || (invitationActive && !scanned)}
              />
            </div>
          </details>
          <details className="border border-neutral-200 bg-white px-3 py-2.5 dark:border-zinc-700 dark:bg-zinc-900">
            <summary className="cursor-pointer text-xs font-semibold text-neutral-800 dark:text-zinc-200">
              {t('mobileAccess.networkSettings')}
            </summary>
            <div className="space-y-3 pt-3">
              <label className="block space-y-1 text-xs">
                <span className="font-medium text-neutral-700 dark:text-zinc-300">
                  {t('mobileAccess.origin')}
                </span>
                <input
                  className="w-full border border-neutral-300 bg-white px-2.5 py-1.5 font-mono text-xs focus:border-neutral-500 focus:outline-hidden dark:border-zinc-600 dark:bg-zinc-900 dark:focus:border-zinc-400"
                  value={origin}
                  disabled={busy || invitationActive}
                  onChange={(event) => setOrigin(event.target.value)}
                />
              </label>
              <p className="text-xs leading-relaxed text-neutral-500 dark:text-zinc-400">
                {t('mobileAccess.network')}
              </p>
              {config?.addresses?.map((address) => (
                <p
                  key={address.gateway_url}
                  className="break-all font-mono text-[11px] text-neutral-500 dark:text-zinc-400"
                >
                  {address.label}: {address.host}
                </p>
              ))}
            </div>
          </details>
        </div>
        <div className="flex flex-col items-center justify-center gap-3 border border-neutral-200 bg-white p-4 text-center dark:border-zinc-700 dark:bg-zinc-900">
          {scanned ? (
            <>
              <Badge tone="amber">{t('mobileAccess.requestBadge')}</Badge>
              <DevicePhoneMobileIcon
                className="h-10 w-10 text-neutral-700 dark:text-zinc-300"
                aria-hidden="true"
              />
              <div className="space-y-0.5" role="status">
                <p className="text-sm font-semibold break-all">{scanned.display_name}</p>
                <p className="text-xs text-neutral-500 dark:text-neutral-400">
                  {scanned.platform === 'ios' ? 'iOS' : 'Android'}
                </p>
              </div>
              <p className="text-xs text-neutral-600 dark:text-zinc-400">
                {t('mobileAccess.requestAccess')}{' '}
                <Badge>{t(`mobileAccess.preset_${presetOf(permissions)}`)}</Badge>
              </p>
              <div className="flex gap-2">
                <BrutalButton
                  variant="primary"
                  size="sm"
                  disabled={busy}
                  onClick={() => decide(scanned.pairing_id, permissions)}
                >
                  {t('mobileAccess.approve')}
                </BrutalButton>
                <BrutalButton
                  surface="flat"
                  size="sm"
                  disabled={busy}
                  onClick={() => decide(scanned.pairing_id, null)}
                >
                  {t('mobileAccess.deny')}
                </BrutalButton>
              </div>
              <p className="font-mono text-xs text-neutral-500 dark:text-zinc-400">
                {t('mobileAccess.expires', {
                  seconds: Math.max(0, Math.ceil(scanned.expires_at - now / 1000)),
                })}
              </p>
            </>
          ) : invitationActive ? (
            <>
              <Badge tone="amber">{t('mobileAccess.waiting')}</Badge>
              <img
                src={qr}
                alt={t('mobileAccess.qrAlt')}
                className="block h-auto w-full max-w-64 bg-white [image-rendering:pixelated]"
              />
              <p className="font-mono text-xs text-neutral-500 dark:text-zinc-400">
                {t('mobileAccess.expires', {
                  seconds: Math.max(0, Math.ceil(invitation!.expires_at - now / 1000)),
                })}
              </p>
              <p className="max-w-xs text-xs leading-relaxed text-neutral-500 dark:text-zinc-400">
                {t('mobileAccess.scan')}
              </p>
              <div className="flex items-center gap-2 text-xs text-neutral-600 dark:text-zinc-300">
                <span>{t('mobileAccess.copy')}</span>
                <CopyButton value={payload} label={t('mobileAccess.copy')} />
              </div>
            </>
          ) : (
            <>
              <QrCodeIcon
                className="h-10 w-10 text-neutral-400 dark:text-zinc-500"
                aria-hidden="true"
              />
              <p className="text-xs font-medium text-neutral-600 dark:text-zinc-300" role="status">
                {t(expired ? 'mobileAccess.expired' : 'mobileAccess.ready')}
              </p>
              <BrutalButton
                variant="primary"
                size="sm"
                disabled={busy || !origin.trim()}
                onClick={generate}
              >
                {t(
                  busy
                    ? 'mobileAccess.generating'
                    : expired
                      ? 'mobileAccess.regenerate'
                      : 'mobileAccess.generate'
                )}
              </BrutalButton>
            </>
          )}
          {invitation && !scanned && (
            <button
              type="button"
              disabled={busy}
              onClick={() => void act(cancelActive)}
              className="text-xs font-medium text-neutral-500 underline decoration-neutral-300 underline-offset-4 transition-colors hover:text-neutral-900 hover:decoration-current disabled:cursor-not-allowed disabled:opacity-50 dark:text-zinc-400 dark:decoration-zinc-600 dark:hover:text-white"
            >
              {t('mobileAccess.cancelInvitation')}
            </button>
          )}
        </div>
      </div>
    </div>
  );

  const content = (
    <div className={embedded ? 'mt-3 space-y-3' : 'space-y-4'}>
      {!embedded && (
        <SectionCardHeader
          icon={<DevicePhoneMobileIcon className="h-5 w-5" />}
          title={t('mobileAccess.title')}
          actions={
            devices.length > 0 ? (
              <Badge>{t('mobileAccess.deviceCount', { count: devices.length })}</Badge>
            ) : undefined
          }
        />
      )}
      {error && (
        <p
          role="alert"
          className="border border-red-300 bg-red-50 p-3 text-xs text-red-800 dark:border-red-500/40 dark:bg-red-950/30 dark:text-red-200"
        >
          {error}
        </p>
      )}
      {showPairingPanel && pairingPanel}
      {activeJoinRequests.map((request) => (
        <div
          key={request.device_id}
          className="space-y-2 border border-neutral-200 bg-white p-4 dark:border-zinc-700 dark:bg-zinc-900"
        >
          <strong className="block text-sm font-semibold">
            {t('mobileAccess.joinRequestTitle', { name: request.name })}
          </strong>
          <p className="text-xs text-neutral-500 dark:text-zinc-400">
            {t('mobileAccess.joinRequestHelp', {
              preset: t(`mobileAccess.preset_${request.preset}`),
            })}{' '}
            <span className="font-mono">{request.fingerprint}</span>
          </p>
          <div className="flex gap-2">
            <BrutalButton
              disabled={busy}
              variant="primary"
              size="sm"
              onClick={() =>
                void act(async () => {
                  const ok = await confirmSensitive(
                    verifyUser,
                    t('mobileAccess.joinReason', { name: request.name }),
                    t('mobileAccess.joinConfirm', { name: request.name })
                  );
                  if (!ok) return;
                  await mobileRequest(`identity/requests/${request.device_id}/decide`, {
                    approve: true,
                  });
                  notifyIdentityChanged();
                })
              }
            >
              {t('mobileAccess.joinApprove')}
            </BrutalButton>
            <BrutalButton
              surface="flat"
              size="sm"
              disabled={busy}
              onClick={() =>
                void act(() =>
                  mobileRequest(`identity/requests/${request.device_id}/decide`, {
                    approve: false,
                  })
                )
              }
            >
              {t('mobileAccess.deny')}
            </BrutalButton>
          </div>
        </div>
      ))}
      {activePending.map((device) => (
        <ApprovePhone
          key={device.pairing_id}
          device={device}
          chats={chats}
          busy={busy}
          decide={decide}
        />
      ))}
      {replacePrompts.map((device) => (
        <div
          key={`replace:${device.device_id}`}
          className="space-y-2 border border-amber-300 bg-amber-50 p-3 text-amber-950 dark:border-amber-500/40 dark:bg-amber-950/30 dark:text-amber-100"
        >
          <p className="text-xs font-medium">{t('mobileAccess.replaceAsk')}</p>
          <div className="flex flex-wrap gap-2">
            {devices
              .filter((other) => other.approved_at < device.approved_at)
              .map((other) => (
                <BrutalButton
                  key={other.device_id}
                  size="xs"
                  surface="flat"
                  disabled={busy}
                  onClick={() =>
                    void act(async () => {
                      await mobileRequest(`devices/${other.device_id}/revoke`, {});
                      notifyIdentityChanged();
                      settle(device.device_id);
                    })
                  }
                >
                  {t('mobileAccess.replaceWith', {
                    name: other.custom_name ?? other.display_name,
                  })}
                </BrutalButton>
              ))}
            <BrutalButton
              size="xs"
              surface="flat"
              disabled={busy}
              onClick={() => settle(device.device_id)}
            >
              {t('mobileAccess.replaceNo')}
            </BrutalButton>
          </div>
        </div>
      ))}
      {(!embedded || visibleDevices.length > 0) && (
        <div className="space-y-2">
          {!embedded && (
            <div className="border-t border-neutral-200 pt-4 dark:border-zinc-700">
              <h4 className="text-xs font-medium text-neutral-500 dark:text-zinc-400">
                {t('mobileAccess.pairedDevices')}
              </h4>
              {visibleDevices.length === 0 && (
                <p className="mt-1 text-xs text-neutral-500 dark:text-zinc-400">
                  {t('mobileAccess.noDevices')}
                </p>
              )}
            </div>
          )}
          {visibleDevices.length > 0 && (
            <div className="divide-y divide-neutral-200 border border-neutral-200 bg-white dark:divide-zinc-800 dark:border-zinc-700 dark:bg-zinc-900">
              {visibleDevices.map((device) => (
                <div key={device.device_id} className="flex w-full flex-col">
                  <div className="flex flex-wrap items-center gap-3 px-4 py-3">
                    <DevicePhoneMobileIcon
                      className="h-4 w-4 shrink-0 text-neutral-500 dark:text-zinc-400"
                      aria-hidden="true"
                    />
                    <div className="min-w-0 flex-1">
                      {renaming?.deviceId === device.device_id ? (
                        <form
                          className="flex items-center gap-2"
                          onSubmit={(event) => {
                            event.preventDefault();
                            const name = renaming.name;
                            void act(async () => {
                              await mobileRequest(`devices/${device.device_id}/rename`, { name });
                              setRenaming(null);
                            });
                          }}
                        >
                          <input
                            autoFocus
                            aria-label={t('mobileAccess.renameLabel')}
                            className="min-w-0 flex-1 border border-neutral-300 bg-transparent px-2 py-1 text-xs focus:border-neutral-500 focus:outline-hidden dark:border-zinc-600 dark:focus:border-zinc-400"
                            maxLength={100}
                            placeholder={device.display_name}
                            value={renaming.name}
                            disabled={busy}
                            onChange={(event) =>
                              setRenaming({ deviceId: device.device_id, name: event.target.value })
                            }
                            onKeyDown={(event) => {
                              if (isImeComposing(event)) return;
                              if (event.key === 'Escape') setRenaming(null);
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
                            onClick={() => setRenaming(null)}
                          >
                            {t('mobileAccess.cancelEdit')}
                          </BrutalButton>
                        </form>
                      ) : (
                        <>
                          <div className="flex flex-wrap items-center gap-2">
                            <span
                              className="truncate text-sm font-semibold text-neutral-900 dark:text-white"
                              title={device.custom_name ?? device.display_name}
                            >
                              {device.custom_name ?? device.display_name}
                            </span>
                            {!embedded && device.device_key && (
                              <Badge tone="neutral">{t('mobileAccess.inIdentity')}</Badge>
                            )}
                          </div>
                          <div className="mt-0.5 truncate text-xs text-neutral-500 dark:text-zinc-400">
                            {device.platform === 'ios' ? 'iOS' : 'Android'}
                            {device.custom_name ? ` · ${device.display_name}` : ''} ·{' '}
                            {renderPermissionSummary(device)}
                          </div>
                        </>
                      )}
                    </div>
                    {renaming?.deviceId !== device.device_id && (
                      <div className="flex shrink-0 items-center gap-1.5">
                        <BrutalIconButton
                          variant="default"
                          disabled={busy || editing !== null}
                          onClick={() =>
                            setEditing({
                              deviceId: device.device_id,
                              permissions: {
                                ...device.permissions,
                                chat_ids: [...device.permissions.chat_ids],
                              },
                            })
                          }
                          label={t('mobileAccess.editPermissions')}
                        >
                          <AdjustmentsHorizontalIcon className="h-3.5 w-3.5" aria-hidden="true" />
                        </BrutalIconButton>
                        <BrutalIconButton
                          variant="default"
                          disabled={busy || renaming !== null}
                          onClick={() =>
                            setRenaming({
                              deviceId: device.device_id,
                              name: device.custom_name ?? '',
                            })
                          }
                          label={t('mobileAccess.rename')}
                        >
                          <PencilIcon className="h-3.5 w-3.5" aria-hidden="true" />
                        </BrutalIconButton>
                        <BrutalIconButton
                          variant="default"
                          disabled={busy}
                          onClick={() =>
                            void act(async () => {
                              await mobileRequest(`devices/${device.device_id}/revoke`, {});
                              notifyIdentityChanged();
                            })
                          }
                          label={t('mobileAccess.revoke')}
                          className="hover:border-red-300 hover:bg-red-50/70 hover:text-red-700 dark:hover:border-red-400/50 dark:hover:bg-red-950/30 dark:hover:text-red-300"
                        >
                          <TrashIcon className="h-3.5 w-3.5" aria-hidden="true" />
                        </BrutalIconButton>
                      </div>
                    )}
                  </div>
                  {editing?.deviceId === device.device_id && (
                    <div className="space-y-3 border-t border-neutral-200 bg-neutral-50/40 px-4 py-3 dark:border-zinc-800 dark:bg-zinc-950/30">
                      <PermissionPicker
                        permissions={editing.permissions}
                        chats={chats}
                        busy={busy}
                        setPermissions={(permissions) =>
                          setEditing({ deviceId: device.device_id, permissions })
                        }
                      />
                      <div className="flex justify-end gap-2">
                        <BrutalButton
                          size="xs"
                          surface="flat"
                          disabled={busy}
                          onClick={() => setEditing(null)}
                        >
                          {t('mobileAccess.cancelEdit')}
                        </BrutalButton>
                        <BrutalButton
                          size="xs"
                          variant="primary"
                          disabled={busy}
                          onClick={() =>
                            void act(async () => {
                              await mobileRequest(`devices/${device.device_id}/permissions`, {
                                permissions: editing.permissions,
                              });
                              setEditing(null);
                            })
                          }
                        >
                          {t('mobileAccess.savePermissions')}
                        </BrutalButton>
                      </div>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );

  return embedded ? content : <SettingsCard>{content}</SettingsCard>;
}
