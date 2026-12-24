import React, { useEffect, useRef, useState } from 'react';
import QRCode from 'qrcode';

import { useI18n } from '../../i18n';
import { BotSetup, BotSetupError, getBotClaim, setUpBot } from '../../lib/api';
import { BrutalButton, BrutalLink } from '../BrutalButton';
import { SLACK_CREATE_APP_URL } from './slackManifest';

const POLL_INTERVAL_MS = 2000;

export type BotSetupPlatform = 'telegram' | 'discord' | 'slack';

const CREATE_BOT_URL: Record<BotSetupPlatform, string> = {
  telegram: 'https://t.me/botfather',
  discord: 'https://discord.com/developers/applications',
  slack: SLACK_CREATE_APP_URL,
};

const TOKEN_FIELDS: Record<BotSetupPlatform, string[]> = {
  telegram: ['token'],
  discord: ['token'],
  slack: ['app_token', 'bot_token'],
};

export function isBotSetupPlatform(platform: string): platform is BotSetupPlatform {
  return platform in CREATE_BOT_URL;
}

type ClaimStatus = 'connecting' | 'waiting' | 'claimed' | 'expired';

interface BotSetupPanelProps {
  platform: BotSetupPlatform;
  config: Record<string, unknown>;
  /** Turns the channel on and, once known, allows the person's own account. */
  onConnected: (userId?: string) => void;
}

export function BotSetupPanel({
  platform,
  config,
  onConnected,
}: BotSetupPanelProps): React.ReactElement {
  const { t } = useI18n();
  const [setup, setSetup] = useState<BotSetup | null>(null);
  const [claimStatus, setClaimStatus] = useState<ClaimStatus>('connecting');
  const [qrSrc, setQrSrc] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const onConnectedRef = useRef(onConnected);
  useEffect(() => {
    onConnectedRef.current = onConnected;
  });

  const tokens = Object.fromEntries(
    TOKEN_FIELDS[platform].map((key) => [key, String(config[key] ?? '')])
  );
  const hasTokens = Object.values(tokens).every((token) => token.trim());

  const start = async (): Promise<void> => {
    setBusy(true);
    setError(null);
    setSetup(null);
    setQrSrc(null);
    setClaimStatus('connecting');
    try {
      const next = await setUpBot(platform, tokens);
      if (platform === 'telegram') {
        setQrSrc(await QRCode.toDataURL(next.link, { margin: 1, width: 320 }));
      }
      setSetup(next);
      onConnectedRef.current(next.owner_id ?? undefined);
    } catch (err) {
      const key = `settings.social.setupErrors.${err instanceof BotSetupError ? err.code : 'failed'}`;
      const message = t(key);
      setError(message === key ? t('settings.social.setupErrors.failed') : message);
    } finally {
      setBusy(false);
    }
  };

  const claimId = setup?.claim?.id;
  useEffect(() => {
    if (!claimId) return;
    let cancelled = false;
    let timer = 0;

    const poll = async (): Promise<void> => {
      try {
        const claim = await getBotClaim(claimId);
        if (cancelled) return;
        setClaimStatus(claim.status);
        if (claim.status === 'claimed') onConnectedRef.current(claim.user_id);
        if (claim.status === 'claimed' || claim.status === 'expired') return;
      } catch {
        // The backend may be restarting; the code stays valid.
        if (cancelled) return;
      }
      timer = window.setTimeout(poll, POLL_INTERVAL_MS);
    };

    void poll();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [claimId]);

  return (
    <div className="space-y-3 border border-neutral-200 bg-neutral-50 p-3 text-xs text-neutral-600 dark:border-zinc-700 dark:bg-zinc-900 dark:text-neutral-400">
      <div className="font-semibold text-neutral-900 dark:text-neutral-100">
        {t('settings.social.setupTitle')}
      </div>
      <p className="leading-relaxed">{t(`settings.social.setupSteps.${platform}`)}</p>
      <div className="flex flex-wrap gap-2">
        <BrutalLink
          size="sm"
          href={CREATE_BOT_URL[platform]}
          target="_blank"
          rel="noopener noreferrer"
        >
          {t(`settings.social.setupCreate.${platform}`)}
        </BrutalLink>
        <BrutalButton size="sm" onClick={() => void start()} disabled={busy || !hasTokens}>
          {busy ? t('settings.social.setupChecking') : t('settings.social.setupConnect')}
        </BrutalButton>
      </div>

      {setup && platform === 'discord' && (
        <div className="space-y-2" role="status">
          <p>
            {t(
              setup.owner_id
                ? 'settings.social.setupDiscordReady'
                : 'settings.social.setupDiscordNoOwner',
              { bot: setup.bot_name }
            )}
          </p>
          {!setup.reads_messages && <p>{t('settings.social.setupDiscordIntent')}</p>}
          <BrutalLink size="sm" href={setup.link} target="_blank" rel="noopener noreferrer">
            {t('settings.social.setupDiscordInvite')}
          </BrutalLink>
        </div>
      )}

      {setup?.claim && claimStatus === 'connecting' && (
        <p role="status">{t('settings.social.setupConnecting', { bot: setup.bot_name })}</p>
      )}

      {setup?.claim && claimStatus === 'waiting' && (
        <div className="flex flex-col items-start gap-3 sm:flex-row">
          {qrSrc && (
            <img
              src={qrSrc}
              alt={t('settings.social.setupQrAlt')}
              className="h-40 w-40 border border-neutral-200 bg-white object-contain dark:border-zinc-700"
            />
          )}
          <div className="space-y-2">
            <p>{t(`settings.social.setupClaim.${platform}`, { bot: setup.bot_name })}</p>
            {platform === 'slack' && (
              <p className="select-all font-mono text-base text-neutral-900 dark:text-white">
                {setup.claim.code}
              </p>
            )}
            <a
              href={setup.link}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-block underline underline-offset-2"
            >
              {t('settings.social.setupOpenBot', { bot: setup.bot_name })}
            </a>
          </div>
        </div>
      )}

      {setup?.claim && claimStatus === 'claimed' && (
        <p role="status" className="text-neutral-800 dark:text-neutral-200">
          {t('settings.social.setupDone', { bot: setup.bot_name })}
        </p>
      )}

      {(error || (setup?.claim && claimStatus === 'expired')) && (
        <p
          role="alert"
          className="border border-red-300 bg-red-50 p-2 text-red-800 dark:border-red-500/40 dark:bg-red-950/30 dark:text-red-200"
        >
          {error ?? t('settings.social.setupExpired')}
        </p>
      )}
    </div>
  );
}
