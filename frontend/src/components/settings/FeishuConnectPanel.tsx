import React, { useEffect, useRef, useState } from 'react';
import QRCode from 'qrcode';

import { useI18n } from '../../i18n';
import { FeishuLoginSession, pollFeishuLogin, startFeishuLogin } from '../../lib/api';
import { BrutalButton } from '../BrutalButton';

const POLL_INTERVAL_MS = 2000;

interface FeishuConnectPanelProps {
  hasApp: boolean;
  onConnected: (app: FeishuLoginSession) => void;
}

export function FeishuConnectPanel({
  hasApp,
  onConnected,
}: FeishuConnectPanelProps): React.ReactElement {
  const { t } = useI18n();
  const [session, setSession] = useState<FeishuLoginSession | null>(null);
  const [qrSrc, setQrSrc] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const onConnectedRef = useRef(onConnected);
  useEffect(() => {
    onConnectedRef.current = onConnected;
  });

  const waiting = session?.status === 'pending';
  const sessionId = session?.session_id;

  const start = async (): Promise<void> => {
    setBusy(true);
    setError(null);
    setSession(null);
    setQrSrc(null);
    try {
      const next = await startFeishuLogin();
      setQrSrc(await QRCode.toDataURL(next.qr_url, { margin: 1, width: 320 }));
      setSession(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    if (!sessionId || !waiting) return;
    let cancelled = false;
    let timer = 0;

    const poll = async (): Promise<void> => {
      try {
        const next = await pollFeishuLogin(sessionId);
        if (cancelled) return;
        if (next.status !== 'pending') {
          setSession(next);
          if (next.status === 'confirmed') onConnectedRef.current(next);
          return;
        }
      } catch (err) {
        if (cancelled) return;
        // A dropped connection to the backend is retried; an answered error is final.
        if (!(err instanceof TypeError)) {
          setSession(null);
          setError(err instanceof Error ? err.message : String(err));
          return;
        }
      }
      timer = window.setTimeout(poll, POLL_INTERVAL_MS);
    };

    timer = window.setTimeout(poll, POLL_INTERVAL_MS);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [sessionId, waiting]);

  const problem =
    error ??
    (session?.status === 'denied'
      ? t('settings.social.feishuDenied')
      : session?.status === 'expired'
        ? t('settings.social.feishuExpired')
        : null);

  return (
    <div className="space-y-3 border border-neutral-200 bg-neutral-50 p-3 dark:border-zinc-700 dark:bg-zinc-900">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="text-xs font-semibold text-neutral-900 dark:text-neutral-100">
            {t('settings.social.feishuConnectTitle')}
          </div>
          <p className="mt-1 text-xs text-neutral-600 dark:text-neutral-400">
            {hasApp ? t('settings.social.feishuConnected') : t('settings.social.feishuConnectDesc')}
          </p>
        </div>
        <BrutalButton size="sm" onClick={() => void start()} disabled={busy}>
          {busy ? t('settings.social.feishuStarting') : t('settings.social.feishuConnect')}
        </BrutalButton>
      </div>

      {waiting && qrSrc && (
        <div className="flex flex-col items-start gap-3 sm:flex-row">
          <img
            src={qrSrc}
            alt={t('settings.social.feishuQrAlt')}
            className="h-40 w-40 border border-neutral-200 bg-white object-contain dark:border-zinc-700"
          />
          <div className="space-y-2 text-xs text-neutral-600 dark:text-neutral-400">
            <p>{t('settings.social.feishuWaiting')}</p>
            <a
              href={session.qr_url}
              target="_blank"
              rel="noreferrer"
              className="inline-block underline underline-offset-2"
            >
              {t('settings.social.feishuOpenLink')}
            </a>
          </div>
        </div>
      )}

      {session?.status === 'confirmed' && (
        <p role="status" className="text-xs text-neutral-800 dark:text-neutral-200">
          {session.authorized_user_id
            ? t('settings.social.feishuDone')
            : t('settings.social.feishuDoneNoUser')}
        </p>
      )}

      {problem && (
        <p
          role="alert"
          className="border border-red-300 bg-red-50 p-2 text-xs text-red-800 dark:border-red-500/40 dark:bg-red-950/30 dark:text-red-200"
        >
          {problem}
        </p>
      )}
    </div>
  );
}
