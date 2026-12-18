import { resourcePaths } from '../../lib/resourceAPI.generated';
import React, { useCallback, useEffect, useId, useState, useRef } from 'react';
import QRCode from 'qrcode';
import { DevicePhoneMobileIcon, QrCodeIcon } from '@heroicons/react/24/outline';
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
import { BrutalButton } from '../BrutalButton';
import { BrutalMultiSelect } from '../BrutalMultiSelect';
import {
  Badge,
  SectionCardHeader,
  SettingsCard,
  SettingsGrid,
  SettingsListItem,
  SettingsListAction,
} from './SettingsCard';
import { CopyButton } from './CopyButton';
import { verifyUser } from '../../lib/desktop';
import { confirmSensitive, notifyIdentityChanged } from '../identity/identityEvents';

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
            className={`flex cursor-pointer items-start gap-2 border-2 p-2 text-sm ${
              selected === preset
                ? 'border-brutal-black bg-brutal-yellow/30 dark:border-brutal-yellow dark:bg-zinc-800'
                : 'border-neutral-300 dark:border-white/15'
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
    <div className="border-2 border-brutal-black dark:border-white/15 p-4 space-y-3">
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
          variant="warning"
          onClick={() => decide(device.pairing_id, permissions)}
        >
          {t('mobileAccess.approve')}
        </BrutalButton>
        <BrutalButton
          surface="flat"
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

export function MobileAccessCard({
  config,
}: {
  config: NodeAuthConfig | null;
}): React.ReactElement {
  const { t } = useI18n();
  const [origin, setOrigin] = useState('');
  const [permissions, setPermissions] = useState<MobilePermissions>(fullPermissions);
  const invitationRef = useRef<MobileInvitation | null>(null);
  const mounted = useRef(true);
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
  return (
    <SettingsCard>
      <div className="space-y-5">
        <SectionCardHeader
          icon={<DevicePhoneMobileIcon className="h-6 w-6" />}
          title={t('mobileAccess.title')}
          actions={<Badge>{t('mobileAccess.deviceCount', { count: devices.length })}</Badge>}
        />
        {error && (
          <p
            role="alert"
            className="border-2 border-brutal-red bg-red-50 p-3 text-sm text-brutal-red dark:bg-red-950/20"
          >
            {error}
          </p>
        )}
        <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(260px,0.85fr)]">
          <div className="min-w-0 space-y-4">
            <ol className="space-y-4">
              {(['prepareStep', 'scanStep', 'confirmStep'] as const).map((step, index) => (
                <li key={step} className="flex items-start gap-3">
                  <span
                    className="flex h-7 w-7 shrink-0 items-center justify-center border-2 border-brutal-black bg-neutral-200 text-sm font-black text-brutal-black dark:bg-zinc-700 dark:text-white"
                    aria-hidden="true"
                  >
                    {index + 1}
                  </span>
                  <p className="pt-1 text-sm font-bold">{t(`mobileAccess.${step}`)}</p>
                </li>
              ))}
            </ol>
            <details className="border-2 border-brutal-black p-3 dark:border-zinc-600">
              <summary className="cursor-pointer text-sm font-bold">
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
            <details className="border-2 border-brutal-black p-3 dark:border-zinc-600">
              <summary className="cursor-pointer text-sm font-bold">
                {t('mobileAccess.networkSettings')}
              </summary>
              <div className="space-y-3 pt-3">
                <label className="block space-y-1 text-sm">
                  <span>{t('mobileAccess.origin')}</span>
                  <input
                    className="w-full border-2 border-brutal-black bg-transparent p-2 dark:border-white/15"
                    value={origin}
                    disabled={busy || invitationActive}
                    onChange={(event) => setOrigin(event.target.value)}
                  />
                </label>
                <p className="text-xs leading-relaxed text-neutral-600 dark:text-neutral-400">
                  {t('mobileAccess.network')}
                </p>
                {config?.addresses?.map((address) => (
                  <p key={address.gateway_url} className="break-all font-mono text-xs">
                    {address.label}: {address.host}
                  </p>
                ))}
              </div>
            </details>
          </div>
          <div className="flex flex-col items-center justify-center gap-4 border-2 border-brutal-black bg-neutral-50 p-4 text-center dark:border-white/15 dark:bg-zinc-900">
            {scanned ? (
              <>
                <Badge tone="amber">{t('mobileAccess.requestBadge')}</Badge>
                <DevicePhoneMobileIcon className="h-16 w-16" aria-hidden="true" />
                <div className="space-y-1" role="status">
                  <p className="text-base font-black break-all">{scanned.display_name}</p>
                  <p className="text-xs text-neutral-500 dark:text-neutral-400">
                    {scanned.platform === 'ios' ? 'iOS' : 'Android'}
                  </p>
                </div>
                <p className="text-xs">
                  {t('mobileAccess.requestAccess')}{' '}
                  <Badge>{t(`mobileAccess.preset_${presetOf(permissions)}`)}</Badge>
                </p>
                <div className="flex gap-2">
                  <BrutalButton
                    variant="warning"
                    disabled={busy}
                    onClick={() => decide(scanned.pairing_id, permissions)}
                  >
                    {t('mobileAccess.approve')}
                  </BrutalButton>
                  <BrutalButton
                    surface="flat"
                    disabled={busy}
                    onClick={() => decide(scanned.pairing_id, null)}
                  >
                    {t('mobileAccess.deny')}
                  </BrutalButton>
                </div>
                <p className="font-mono text-xs">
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
                  className="block h-auto w-full max-w-96 bg-white [image-rendering:pixelated]"
                />
                <p className="font-mono text-xs">
                  {t('mobileAccess.expires', {
                    seconds: Math.max(0, Math.ceil(invitation!.expires_at - now / 1000)),
                  })}
                </p>
                <p className="max-w-sm text-xs leading-relaxed text-neutral-600 dark:text-neutral-400">
                  {t('mobileAccess.scan')}
                </p>
                <div className="flex items-center gap-2 text-xs">
                  <span>{t('mobileAccess.copy')}</span>
                  <CopyButton value={payload} label={t('mobileAccess.copy')} />
                </div>
              </>
            ) : (
              <>
                <QrCodeIcon className="h-16 w-16 text-neutral-400" aria-hidden="true" />
                <p className="text-sm font-bold" role="status">
                  {t(expired ? 'mobileAccess.expired' : 'mobileAccess.ready')}
                </p>
                <BrutalButton
                  variant="warning"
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
                className="text-xs font-medium text-neutral-500 underline decoration-neutral-300 underline-offset-4 transition-colors hover:text-brutal-black hover:decoration-current focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-offset-4 disabled:cursor-not-allowed disabled:opacity-50 dark:text-neutral-400 dark:decoration-neutral-600 dark:hover:text-white"
              >
                {t('mobileAccess.cancelInvitation')}
              </button>
            )}
          </div>
        </div>
        {joinRequests
          .filter((request) => request.expires_at * 1000 > now)
          .map((request) => (
            <div
              key={request.device_id}
              className="border-2 border-brutal-black dark:border-white/15 p-4 space-y-3"
            >
              <strong className="block">
                {t('mobileAccess.joinRequestTitle', { name: request.name })}
              </strong>
              <p className="text-xs text-neutral-600 dark:text-neutral-400">
                {t('mobileAccess.joinRequestHelp', {
                  preset: t(`mobileAccess.preset_${request.preset}`),
                })}{' '}
                <span className="font-mono">{request.fingerprint}</span>
              </p>
              <div className="flex gap-2">
                <BrutalButton
                  disabled={busy}
                  variant="warning"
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
        {pending
          .filter((device) => device.expires_at * 1000 > now && device !== scanned)
          .map((device) => (
            <ApprovePhone
              key={device.pairing_id}
              device={device}
              chats={chats}
              busy={busy}
              decide={decide}
            />
          ))}
        <div className="border-t-2 border-brutal-black pt-4 dark:border-white/15">
          <h4 className="text-sm font-black">{t('mobileAccess.pairedDevices')}</h4>
          {devices.length === 0 && (
            <p className="mt-2 text-xs text-neutral-600 dark:text-neutral-400">
              {t('mobileAccess.noDevices')}
            </p>
          )}
        </div>
        <SettingsGrid density="compact">
          {devices.map((device) => (
            <SettingsListItem key={device.device_id}>
              <div className="flex items-center gap-3 p-3">
                <div className="flex h-9 w-9 shrink-0 items-center justify-center border-2 border-brutal-black bg-white text-brutal-black dark:bg-zinc-800 dark:text-white">
                  <DevicePhoneMobileIcon className="h-5 w-5" aria-hidden="true" />
                </div>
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
                        className="min-w-0 flex-1 border-2 border-brutal-black bg-transparent px-2 py-1 text-sm dark:border-white/15"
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
                    <h5
                      className="truncate text-sm font-black"
                      title={device.custom_name ?? device.display_name}
                    >
                      {device.custom_name ?? device.display_name}
                    </h5>
                  )}
                  <p className="truncate text-xs text-neutral-500 dark:text-neutral-400">
                    {device.platform === 'ios' ? 'iOS' : 'Android'}
                    {device.custom_name && ` · ${device.display_name}`}
                  </p>
                </div>
              </div>
              <div className="flex flex-wrap gap-1.5 px-3 pb-3">
                {presetOf(device.permissions) === 'custom' ? (
                  <>
                    <Badge>
                      {device.permissions.all_chats
                        ? t('mobileAccess.shortAllChats')
                        : t('mobileAccess.chatCount', {
                            count: device.permissions.chat_ids.length,
                          })}
                    </Badge>
                    {PERMISSION_KEYS.filter(
                      (key) => key !== 'all_chats' && device.permissions[key]
                    ).map((key) => (
                      <Badge key={key}>{t(`mobileAccess.short_${key}`)}</Badge>
                    ))}
                    {PERMISSION_KEYS.every(
                      (key) => key === 'all_chats' || !device.permissions[key]
                    ) && <Badge>{t('mobileAccess.readOnly')}</Badge>}
                  </>
                ) : (
                  <Badge>{t(`mobileAccess.preset_${presetOf(device.permissions)}`)}</Badge>
                )}
                {device.device_key && <Badge tone="blue">{t('mobileAccess.inIdentity')}</Badge>}
              </div>
              {now / 1000 - device.approved_at < REPLACE_WINDOW_SECONDS &&
                !settled.includes(device.device_id) &&
                devices.some((other) => other.approved_at < device.approved_at) && (
                  <div className="space-y-2 border-t-2 border-brutal-black bg-brutal-yellow/20 p-3 dark:border-white/15 dark:bg-zinc-800">
                    <p className="text-xs font-bold">{t('mobileAccess.replaceAsk')}</p>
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
                )}
              <div className="flex flex-wrap items-start gap-x-3 gap-y-2 border-t-2 border-brutal-black bg-white p-3 dark:bg-zinc-800">
                <SettingsListAction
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
                >
                  {t('mobileAccess.editPermissions')}
                </SettingsListAction>
                <SettingsListAction
                  disabled={busy || renaming !== null}
                  onClick={() =>
                    setRenaming({ deviceId: device.device_id, name: device.custom_name ?? '' })
                  }
                >
                  {t('mobileAccess.rename')}
                </SettingsListAction>
                <SettingsListAction
                  tone="red"
                  className="ml-auto"
                  disabled={busy}
                  onClick={() =>
                    void act(async () => {
                      await mobileRequest(`devices/${device.device_id}/revoke`, {});
                    })
                  }
                >
                  {t('mobileAccess.revoke')}
                </SettingsListAction>
              </div>
              {editing?.deviceId === device.device_id && (
                <div className="space-y-3 border-t-2 border-brutal-black p-3">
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
            </SettingsListItem>
          ))}
        </SettingsGrid>
      </div>
    </SettingsCard>
  );
}
