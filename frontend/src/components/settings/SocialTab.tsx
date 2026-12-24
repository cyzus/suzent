import React, { useCallback, useEffect, useState } from 'react';
import { ChevronDownIcon, MagnifyingGlassIcon } from '@heroicons/react/24/outline';
import QRCode from 'qrcode';

import { useI18n } from '../../i18n';
import {
  PairingRequest,
  SocialConfig,
  WeChatLoginSession,
  approvePairing,
  denyPairing,
  fetchPairings,
  pollWeChatLogin,
  startWeChatLogin,
} from '../../lib/api';
import { BrutalMultiSelect } from '../BrutalMultiSelect';
import { BrutalOnOff } from '../BrutalOnOff';
import { BrutalSegmentedTabs } from '../BrutalSegmentedTabs';
import { BotSetupPanel, isBotSetupPlatform } from './BotSetupPanel';
import { FeishuConnectPanel } from './FeishuConnectPanel';
import { SettingsHeader } from './SettingsHeader';
import { Badge, SettingsCard, SectionCardHeader, SettingsPage } from './SettingsCard';
import { SocialPlatformBadge, SocialPlatformIcon, socialPlatformLabel } from './SocialPlatformIcon';

interface McpServersData {
  urls: Record<string, string>;
  stdio: Record<string, any>;
  enabled: Record<string, boolean>;
}

interface SocialTabProps {
  socialConfig: SocialConfig;
  tools: string[];
  mcpServers: McpServersData | null;
  useCustomTools: boolean;
  useCustomMcp: boolean;
  onConfigChange: (config: SocialConfig) => void;
  onUseCustomToolsChange: (use: boolean) => void;
  onUseCustomMcpChange: (use: boolean) => void;
}

function buildWeChatQrImageSrc(content?: string | null): string | null {
  const trimmed = content?.trim();
  if (!trimmed) return null;

  if (trimmed.startsWith('data:image/')) return trimmed;

  if (trimmed.startsWith('<svg') || trimmed.startsWith('<?xml') || trimmed.includes('<svg')) {
    return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(trimmed)}`;
  }

  const compact = trimmed.replace(/\s+/g, '');
  if (!/^[A-Za-z0-9+/=]+$/.test(compact)) return null;

  let mime = 'image/png';
  if (compact.startsWith('/9j/')) mime = 'image/jpeg';
  if (compact.startsWith('R0lGOD')) mime = 'image/gif';
  if (compact.startsWith('PHN2Zy')) mime = 'image/svg+xml';

  return `data:${mime};base64,${compact}`;
}

function getWeChatQrUrl(login?: WeChatLoginSession | null): string | null {
  const explicitUrl = login?.qrcode_url?.trim();
  if (explicitUrl) return explicitUrl;

  const content = login?.qrcode_img_content?.trim();
  if (content?.startsWith('http://') || content?.startsWith('https://')) {
    return content;
  }
  return null;
}

function getWeChatQrGenerationContent(login?: WeChatLoginSession | null): string | null {
  const content = login?.qrcode_img_content?.trim();
  if (content?.startsWith('http://') || content?.startsWith('https://')) {
    return content;
  }
  return getWeChatQrUrl(login);
}

export function SocialTab({
  socialConfig,
  tools,
  mcpServers,
  useCustomTools,
  useCustomMcp,
  onConfigChange,
  onUseCustomToolsChange,
  onUseCustomMcpChange,
}: SocialTabProps): React.ReactElement {
  const { t } = useI18n();

  const handshakeEnabled = !!(socialConfig.handshake as any)?.enabled;
  const [channelQuery, setChannelQuery] = useState('');
  const [channelSections, setChannelSections] = useState<Record<string, 'connection' | 'access'>>(
    {}
  );
  const channels = Object.entries(socialConfig).filter(
    ([key, value]) =>
      ![
        'allowed_users',
        'model',
        'memory_enabled',
        'tools',
        'mcp_enabled',
        'handshake',
        'regent_direct_messages',
      ].includes(key) &&
      value !== null &&
      typeof value === 'object' &&
      !Array.isArray(value)
  );
  const enabledCount = channels.filter(([, config]) => config.enabled).length;

  const [pairings, setPairings] = useState<PairingRequest[]>([]);
  const [wechatLogin, setWechatLogin] = useState<WeChatLoginSession | null>(null);
  const [wechatLoginBusy, setWechatLoginBusy] = useState(false);
  const [wechatLoginError, setWechatLoginError] = useState<string | null>(null);
  const [wechatQrImageFailed, setWechatQrImageFailed] = useState(false);
  const [wechatGeneratedQrSrc, setWechatGeneratedQrSrc] = useState<string | null>(null);

  const refreshPairings = useCallback(async () => {
    if (!handshakeEnabled) return;
    try {
      setPairings(await fetchPairings());
    } catch {
      // Ignore transient polling failures
    }
  }, [handshakeEnabled]);

  useEffect(() => {
    void refreshPairings();
    if (!handshakeEnabled) return;
    const timer = window.setInterval(() => {
      void refreshPairings();
    }, 5000);
    return () => window.clearInterval(timer);
  }, [handshakeEnabled, refreshPairings]);

  const handleApprove = async (token: string) => {
    await approvePairing(token);
    await refreshPairings();
  };

  const handleDeny = async (token: string) => {
    await denyPairing(token);
    await refreshPairings();
  };

  const beginWeChatLogin = async (baseUrl?: string) => {
    setWechatLoginBusy(true);
    setWechatLoginError(null);
    try {
      const session = await startWeChatLogin(baseUrl);
      setWechatQrImageFailed(false);
      setWechatLogin(session);
    } catch (error) {
      setWechatLoginError(error instanceof Error ? error.message : String(error));
    } finally {
      setWechatLoginBusy(false);
    }
  };

  useEffect(() => {
    if (!wechatLogin?.session_id) return;

    let cancelled = false;
    const interval = window.setInterval(async () => {
      try {
        const status = await pollWeChatLogin(wechatLogin.session_id);
        if (cancelled) return;
        setWechatQrImageFailed(false);
        setWechatLogin(status);

        if (status.status === 'confirmed' && status.bot_token) {
          window.clearInterval(interval);
          setWechatLogin(null);
          setWechatLoginError(null);
          const existing = (socialConfig.wechat as any) || {};
          const allowedUsers = [...(existing.allowed_users || [])];
          if (status.authorized_user_id && !allowedUsers.includes(status.authorized_user_id)) {
            allowedUsers.push(status.authorized_user_id);
          }
          onConfigChange({
            ...socialConfig,
            wechat: {
              ...existing,
              enabled: true,
              bot_token: status.bot_token,
              base_url: status.base_url || existing.base_url,
              allowed_users: allowedUsers,
            },
          });
        }
      } catch (error) {
        if (!cancelled) {
          setWechatLoginError(error instanceof Error ? error.message : String(error));
        }
      }
    }, 2000);

    return () => {
      cancelled = true;
      window.clearInterval(interval);
    };
  }, [wechatLogin?.session_id, onConfigChange, socialConfig]);

  useEffect(() => {
    const qrSrc = buildWeChatQrImageSrc(wechatLogin?.qrcode_img_content);
    const qrContent = qrSrc ? null : getWeChatQrGenerationContent(wechatLogin);
    let cancelled = false;
    setWechatGeneratedQrSrc(null);

    if (!qrContent) return;

    QRCode.toDataURL(qrContent, {
      errorCorrectionLevel: 'M',
      margin: 1,
      width: 256,
    })
      .then((dataUrl: string) => {
        if (!cancelled) setWechatGeneratedQrSrc(dataUrl);
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setWechatLoginError(error instanceof Error ? error.message : String(error));
        }
      });

    return () => {
      cancelled = true;
    };
  }, [wechatLogin?.qrcode_img_content, wechatLogin?.qrcode_url]);

  const renderWeChatAuthPanel = (platformConfig: any): React.ReactElement => {
    const hasToken = !!platformConfig.bot_token && platformConfig.bot_token !== '********';
    const qrSrc = buildWeChatQrImageSrc(wechatLogin?.qrcode_img_content);
    const qrUrl = getWeChatQrUrl(wechatLogin);
    const displayQrSrc = qrSrc || wechatGeneratedQrSrc;

    return (
      <div className="space-y-3 border border-neutral-200 bg-neutral-50 dark:border-zinc-700 dark:bg-zinc-900 p-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="text-xs font-semibold text-neutral-900 dark:text-neutral-100">
              {t('settings.social.wechatAuthTitle')}
            </div>
            <p className="text-xs text-neutral-600 dark:text-neutral-400 mt-1">
              {hasToken
                ? t('settings.social.wechatConnected')
                : t('settings.social.wechatAuthDesc')}
            </p>
          </div>
          <button
            onClick={() => beginWeChatLogin(platformConfig.base_url)}
            disabled={wechatLoginBusy}
            className="shrink-0 px-3 py-2 text-xs font-bold uppercase border border-neutral-300 dark:border-zinc-600 bg-white dark:bg-zinc-800 text-neutral-800 dark:text-white shadow-none hover:border-neutral-400 hover:bg-neutral-50 dark:hover:border-zinc-500 dark:hover:bg-zinc-700 disabled:opacity-50 transition-colors"
          >
            {wechatLoginBusy
              ? t('settings.social.wechatStarting')
              : t('settings.social.wechatLogin')}
          </button>
        </div>

        {wechatLogin && (
          <div className="flex flex-col sm:flex-row gap-3 items-start">
            {displayQrSrc && !wechatQrImageFailed ? (
              <img
                src={displayQrSrc}
                alt={t('settings.social.wechatQrAlt')}
                onError={() => setWechatQrImageFailed(true)}
                className="w-40 h-40 border border-neutral-200 dark:border-zinc-700 bg-white object-contain"
              />
            ) : qrUrl ? (
              <a
                href={qrUrl}
                target="_blank"
                rel="noreferrer"
                className="w-40 min-h-24 border border-neutral-200 dark:border-zinc-700 bg-white dark:bg-zinc-800 p-3 text-xs font-mono break-all text-neutral-700 underline underline-offset-2 dark:text-zinc-300"
              >
                {qrUrl}
              </a>
            ) : (
              <div className="w-40 min-h-24 border border-neutral-200 dark:border-zinc-700 bg-white dark:bg-zinc-800 p-3 text-xs font-mono break-all">
                {wechatLogin.qrcode}
              </div>
            )}
            <div className="space-y-1 text-xs font-mono text-neutral-600 dark:text-neutral-400">
              <div>{t('settings.social.wechatWaiting')}</div>
              <div>
                {t('settings.social.wechatStatus')}: {wechatLogin.status}
              </div>
            </div>
          </div>
        )}

        {wechatLoginError && (
          <div className="border border-red-300 bg-red-50 dark:border-red-500/40 dark:bg-red-950/30 p-2 text-xs font-mono text-red-800 dark:text-red-200">
            {wechatLoginError}
          </div>
        )}
      </div>
    );
  };

  return (
    <SettingsPage>
      <SettingsHeader
        title={t('settings.social.title')}
        actions={
          <Badge tone={enabledCount ? 'green' : 'neutral'}>
            {t('settings.social.enabledCount', { enabled: enabledCount, total: channels.length })}
          </Badge>
        }
      />

      <div className="relative">
        <MagnifyingGlassIcon
          className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-neutral-400 dark:text-zinc-500"
          aria-hidden="true"
        />
        <input
          type="search"
          value={channelQuery}
          onChange={(event) => setChannelQuery(event.target.value)}
          aria-label={t('settings.social.searchChannels')}
          placeholder={t('settings.social.searchChannels')}
          className="w-full border border-neutral-300 bg-white py-2 pl-9 pr-3 text-sm focus:border-neutral-500 focus:outline-hidden dark:border-zinc-600 dark:bg-zinc-900 dark:text-white dark:focus:border-zinc-400"
        />
      </div>
      {!channels.some(([key]) =>
        `${socialPlatformLabel(key)} ${key}`
          .toLowerCase()
          .includes(channelQuery.trim().toLowerCase())
      ) && (
        <p className="text-sm text-neutral-500 dark:text-neutral-400">
          {t('settings.social.noMatchingChannels')}
        </p>
      )}
      <div className="divide-y divide-neutral-200 border border-neutral-200 bg-white dark:divide-zinc-800 dark:border-zinc-700 dark:bg-zinc-900">
        {channels.map(([key, value]) => {
          const platformConfig = value as any;
          const isEnabled = !!platformConfig.enabled;
          const section = channelSections[key] ?? 'connection';
          const visible = `${socialPlatformLabel(key)} ${key}`
            .toLowerCase()
            .includes(channelQuery.trim().toLowerCase());
          const panelId = `social-channel-${key}`;

          return (
            <details
              key={key}
              className={`${visible ? '' : 'hidden'} group bg-white dark:bg-zinc-900 dark:text-white`}
            >
              <summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-4 py-3 transition-colors hover:bg-neutral-50 group-open:bg-neutral-50/70 focus-visible:outline-solid focus-visible:outline-1 focus-visible:-outline-offset-1 focus-visible:outline-neutral-400 dark:hover:bg-zinc-800/50 dark:group-open:bg-zinc-800/40 dark:focus-visible:outline-zinc-500 [&::-webkit-details-marker]:hidden">
                <span className="flex min-w-0 flex-1 items-center gap-3">
                  <SocialPlatformBadge id={key} />
                  <span className="truncate text-sm font-semibold text-neutral-900 dark:text-white">
                    {socialPlatformLabel(key)}
                  </span>
                </span>
                <span className="flex shrink-0 items-center gap-3">
                  {isEnabled && (
                    <span className="inline-flex items-center gap-1.5 text-xs text-neutral-600 dark:text-zinc-300">
                      <span
                        aria-hidden="true"
                        className="h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-500/80 dark:bg-emerald-400/80"
                      />
                      <span>{t('settings.social.channelEnabled')}</span>
                    </span>
                  )}
                  <ChevronDownIcon
                    className="h-4 w-4 shrink-0 text-neutral-400 transition-transform duration-150 group-open:rotate-180 dark:text-zinc-500"
                    aria-hidden="true"
                  />
                </span>
              </summary>
              <div className="space-y-4 border-t border-neutral-200 bg-neutral-50/40 p-4 dark:border-zinc-800 dark:bg-zinc-950/30">
                <BrutalSegmentedTabs<'connection' | 'access'>
                  tabs={[
                    {
                      id: 'connection',
                      label: t('settings.social.connectionTab'),
                      controlsId: `${panelId}-connection`,
                    },
                    {
                      id: 'access',
                      label: t('settings.social.accessTab'),
                      controlsId: `${panelId}-access`,
                    },
                  ]}
                  value={section}
                  onChange={(next) =>
                    setChannelSections((current) => ({ ...current, [key]: next }))
                  }
                  className="w-full"
                  tabClassName="flex-1 px-3 py-1.5 text-xs font-semibold normal-case tracking-normal"
                />
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <span className="text-xs font-semibold text-neutral-800 dark:text-zinc-200">
                    {t('settings.social.enable')}
                  </span>
                  <BrutalOnOff
                    checked={isEnabled}
                    onChange={(checked) =>
                      onConfigChange({
                        ...socialConfig,
                        [key]: { ...platformConfig, enabled: checked },
                      })
                    }
                  />
                </div>
                <div
                  id={`${panelId}-connection`}
                  hidden={section !== 'connection'}
                  className="space-y-4"
                >
                  {key === 'wechat' && renderWeChatAuthPanel(platformConfig)}
                  {isBotSetupPlatform(key) && (
                    <BotSetupPanel
                      platform={key}
                      config={platformConfig}
                      onConnected={(userId) => {
                        const allowedUsers: string[] = platformConfig.allowed_users || [];
                        onConfigChange({
                          ...socialConfig,
                          [key]: {
                            ...platformConfig,
                            enabled: true,
                            allowed_users:
                              userId && !allowedUsers.includes(userId)
                                ? [...allowedUsers, userId]
                                : allowedUsers,
                          },
                        });
                      }}
                    />
                  )}
                  {key === 'feishu' && (
                    <FeishuConnectPanel
                      hasApp={!!platformConfig.app_id}
                      onConnected={(app) => {
                        const allowedUsers: string[] = platformConfig.allowed_users || [];
                        onConfigChange({
                          ...socialConfig,
                          feishu: {
                            ...platformConfig,
                            enabled: true,
                            app_id: app.app_id,
                            app_secret: app.app_secret,
                            domain: app.domain ?? '',
                            allowed_users:
                              app.authorized_user_id &&
                              !allowedUsers.includes(app.authorized_user_id)
                                ? [...allowedUsers, app.authorized_user_id]
                                : allowedUsers,
                          },
                        });
                      }}
                    />
                  )}

                  {Object.entries(platformConfig).map(([fieldKey, fieldVal]) => {
                    if (fieldKey === 'enabled' || fieldKey === 'allowed_users') return null;

                    const isSecret =
                      fieldKey.includes('token') ||
                      fieldKey.includes('secret') ||
                      fieldKey.includes('key');

                    return (
                      <div key={fieldKey} className="space-y-1">
                        <label
                          htmlFor={`${panelId}-${fieldKey}`}
                          className="text-[10px] font-bold uppercase text-neutral-500 dark:text-neutral-400 tracking-wider"
                        >
                          {t(`settings.social.fields.${fieldKey}`) ===
                          `settings.social.fields.${fieldKey}`
                            ? fieldKey.replace(/_/g, ' ')
                            : t(`settings.social.fields.${fieldKey}`)}
                        </label>
                        <input
                          id={`${panelId}-${fieldKey}`}
                          autoComplete="off"
                          spellCheck={false}
                          type={isSecret ? 'password' : 'text'}
                          value={fieldVal == null ? '' : String(fieldVal)}
                          onChange={(e) =>
                            onConfigChange({
                              ...socialConfig,
                              [key]: { ...platformConfig, [fieldKey]: e.target.value },
                            })
                          }
                          className="w-full bg-white dark:bg-zinc-900 border border-neutral-300 dark:border-zinc-600 px-3 py-2 font-mono text-xs focus:outline-hidden focus:border-neutral-500 dark:focus:border-zinc-400 focus:bg-neutral-50 dark:focus:bg-zinc-800 dark:text-white dark:placeholder-neutral-500"
                        />
                      </div>
                    );
                  })}
                </div>
                <div id={`${panelId}-access`} hidden={section !== 'access'} className="space-y-2">
                  <p className="text-xs leading-relaxed text-neutral-500 dark:text-neutral-400">
                    {t('settings.social.accessHint')}
                  </p>
                  <label
                    htmlFor={`${panelId}-allowed-users`}
                    className="text-[10px] font-bold uppercase text-neutral-500 dark:text-neutral-400 tracking-wider"
                  >
                    {t('settings.social.allowedUsersSpecific')}
                  </label>
                  <input
                    id={`${panelId}-allowed-users`}
                    type="text"
                    value={(platformConfig.allowed_users || []).join(', ')}
                    onChange={(e) =>
                      onConfigChange({
                        ...socialConfig,
                        [key]: {
                          ...platformConfig,
                          allowed_users: e.target.value
                            .split(',')
                            .map((s) => s.trim())
                            .filter(Boolean),
                        },
                      })
                    }
                    placeholder={t('settings.social.allowedUsersSpecificPlaceholder')}
                    className="w-full bg-white dark:bg-zinc-900 border border-neutral-300 dark:border-zinc-600 px-3 py-2 font-mono text-xs focus:outline-hidden focus:border-neutral-500 dark:focus:border-zinc-400 focus:bg-neutral-50 dark:focus:bg-zinc-800 dark:text-white dark:placeholder-neutral-500"
                  />
                </div>
              </div>
            </details>
          );
        })}
      </div>

      {/* Agent Capabilities Card */}
      <SettingsCard>
        <SectionCardHeader
          iconTone="blue"
          icon={
            <svg className="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z"
              />
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M15 12a3 3 0 11-6 0 3 3 0 016 0z"
              />
            </svg>
          }
          title={t('settings.social.agentCapabilitiesTitle')}
        />

        <div className="space-y-5">
          {/* Memory Toggle */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <label className="text-sm font-medium text-neutral-800 dark:text-neutral-200">
              {t('settings.social.enableMemoryTools')}
            </label>
            <BrutalOnOff
              checked={socialConfig.memory_enabled !== false}
              onChange={(checked) => onConfigChange({ ...socialConfig, memory_enabled: checked })}
            />
          </div>

          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <label className="text-sm font-medium text-neutral-800 dark:text-neutral-200">
                {t('settings.social.regentDirectMessages')}
              </label>
              <BrutalOnOff
                checked={socialConfig.regent_direct_messages === true}
                onChange={(checked) =>
                  onConfigChange({ ...socialConfig, regent_direct_messages: checked })
                }
              />
            </div>
            <p className="text-xs text-neutral-500 dark:text-neutral-400">
              {t('settings.social.regentDirectMessagesHint')}
            </p>
          </div>

          {/* Tools Section */}
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <label className="text-sm font-medium text-neutral-800 dark:text-neutral-200">
                {t('settings.social.tools')}
              </label>
              <BrutalSegmentedTabs<'all' | 'custom'>
                value={useCustomTools ? 'custom' : 'all'}
                onChange={(mode) => {
                  if (mode === 'all') {
                    onUseCustomToolsChange(false);
                    onConfigChange({ ...socialConfig, tools: null });
                  } else {
                    onUseCustomToolsChange(true);
                    onConfigChange({ ...socialConfig, tools: socialConfig.tools || [] });
                  }
                }}
                tabs={[
                  { id: 'all', label: t('settings.social.allTools') },
                  { id: 'custom', label: t('settings.social.custom') },
                ]}
              />
            </div>
            {useCustomTools && (
              <BrutalMultiSelect
                variant="list"
                value={socialConfig.tools || []}
                onChange={(newVal) => onConfigChange({ ...socialConfig, tools: newVal })}
                options={tools.map((t) => ({ value: t, label: t }))}
                emptyMessage={t('settings.social.noToolsAvailable')}
                dropdownClassName="max-h-48"
              />
            )}
          </div>

          {/* MCP Section */}
          {mcpServers &&
            Object.keys(mcpServers.urls).length + Object.keys(mcpServers.stdio).length > 0 && (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <label className="text-sm font-medium text-neutral-800 dark:text-neutral-200">
                    {t('settings.social.mcpServers')}
                  </label>
                  <BrutalSegmentedTabs<'default' | 'custom'>
                    value={useCustomMcp ? 'custom' : 'default'}
                    onChange={(mode) => {
                      if (mode === 'default') {
                        onUseCustomMcpChange(false);
                        onConfigChange({ ...socialConfig, mcp_enabled: null });
                      } else {
                        onUseCustomMcpChange(true);
                        onConfigChange({
                          ...socialConfig,
                          mcp_enabled: socialConfig.mcp_enabled || { ...mcpServers.enabled },
                        });
                      }
                    }}
                    tabs={[
                      { id: 'default', label: t('settings.social.systemDefault') },
                      { id: 'custom', label: t('settings.social.custom') },
                    ]}
                  />
                </div>
                {useCustomMcp && (
                  <div className="space-y-2 border border-neutral-200 dark:border-zinc-700 p-3 bg-neutral-50 dark:bg-zinc-900">
                    {[...Object.keys(mcpServers.urls), ...Object.keys(mcpServers.stdio)].map(
                      (name) => (
                        <div key={name} className="flex items-center justify-between gap-3">
                          <span className="font-mono text-xs font-bold truncate">{name}</span>
                          <BrutalOnOff
                            size="sm"
                            checked={
                              socialConfig.mcp_enabled?.[name] ?? mcpServers.enabled[name] ?? true
                            }
                            onChange={(checked) =>
                              onConfigChange({
                                ...socialConfig,
                                mcp_enabled: {
                                  ...(socialConfig.mcp_enabled || {}),
                                  [name]: checked,
                                },
                              })
                            }
                          />
                        </div>
                      )
                    )}
                  </div>
                )}
              </div>
            )}
        </div>
      </SettingsCard>

      {/* Pairing / Handshake card — always shown */}
      <SettingsCard>
        <SectionCardHeader
          className={handshakeEnabled ? 'mb-3' : 'mb-0!'}
          iconTone="neutral"
          icon={
            <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M15 7a2 2 0 012 2m4 0a6 6 0 01-7.743 5.743L11 17H9v2H7v2H4a1 1 0 01-1-1v-2.586a1 1 0 01.293-.707l5.964-5.964A6 6 0 1121 9z"
              />
            </svg>
          }
          title={t('settings.social.pairingTitle')}
          description={t('settings.social.pairingDesc')}
          actions={
            <BrutalOnOff
              checked={handshakeEnabled}
              onChange={(checked) =>
                onConfigChange({
                  ...socialConfig,
                  handshake: { ...((socialConfig.handshake as any) || {}), enabled: checked },
                })
              }
            />
          }
        />

        {handshakeEnabled &&
          (pairings.length === 0 ? (
            <p className="text-xs text-neutral-500 dark:text-zinc-400">
              {t('settings.social.noPendingRequests')}
            </p>
          ) : (
            <div className="space-y-3">
              {pairings.map((p) => (
                <div
                  key={p.token}
                  className="border border-neutral-200 dark:border-zinc-700 p-3 bg-neutral-50 dark:bg-zinc-900 flex flex-wrap items-start justify-between gap-3"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-mono text-base font-black tracking-widest bg-neutral-100 text-neutral-900 dark:bg-zinc-700 dark:text-white border border-neutral-300 dark:border-zinc-600 px-2 py-0.5">
                        {p.token}
                      </span>
                      <span className="inline-flex items-center gap-1 text-xs font-bold uppercase bg-neutral-200 dark:bg-zinc-700 px-1">
                        <SocialPlatformIcon id={p.platform} className="w-3.5 h-3.5" />
                        {socialPlatformLabel(p.platform)}
                      </span>
                      <span className="font-mono text-sm font-bold">{p.sender_name}</span>
                      <span className="font-mono text-xs text-neutral-500 dark:text-neutral-400">
                        {p.sender_id}
                      </span>
                    </div>
                    {p.intro && (
                      <p className="text-sm text-neutral-700 dark:text-neutral-300 mt-1 truncate">
                        {p.intro}
                      </p>
                    )}
                  </div>
                  <div className="flex gap-1.5 shrink-0">
                    <button
                      type="button"
                      onClick={() => handleApprove(p.token)}
                      className="px-2.5 py-1 text-xs font-medium border border-neutral-900 bg-neutral-900 text-white hover:bg-neutral-800 dark:border-zinc-200 dark:bg-zinc-100 dark:text-zinc-900 dark:hover:bg-white transition-colors"
                    >
                      {t('settings.social.approve')}
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDeny(p.token)}
                      className="px-2.5 py-1 text-xs font-medium border border-neutral-300 bg-white text-neutral-700 hover:border-red-300 hover:bg-red-50 hover:text-red-700 dark:border-zinc-600 dark:bg-zinc-900 dark:text-zinc-300 dark:hover:border-red-500/40 dark:hover:bg-red-950/30 dark:hover:text-red-300 transition-colors"
                    >
                      {t('settings.social.deny')}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          ))}
      </SettingsCard>
    </SettingsPage>
  );
}
