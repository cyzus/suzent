import React, { useEffect, useState } from 'react';
import { openUrl } from '../../lib/desktop';
import { useI18n } from '../../i18n';
import { getApiBase } from '../../lib/api';
import { BrutalButton } from '../BrutalButton';

const STORES = {
  chrome: {
    name: 'settings.browser.extensionStoreChrome',
    url: 'https://chromewebstore.google.com/detail/suzent-browser/mjfjhclnoepglnjjmheollfpbngjebno',
  },
  edge: {
    name: 'settings.browser.extensionStoreEdge',
    url: 'https://microsoftedge.microsoft.com/addons/detail/suzent-browser/hobapppkcjggdhbbpnokgcoiddailnib',
  },
} as const;

export function BrowserExtensionSetup(): React.ReactElement {
  const { t } = useI18n();
  const [connected, setConnected] = useState(false);
  const [error, setError] = useState(false);
  const [busy, setBusy] = useState(false);
  const [pairUrl, setPairUrl] = useState('');
  const [sourceDir, setSourceDir] = useState('');

  useEffect(() => {
    let active = true;
    const check = async (): Promise<void> => {
      try {
        const response = await fetch(`${getApiBase()}/browser/extension`);
        if (!response.ok) throw new Error();
        const result = await response.json();
        if (active) {
          setConnected(result.connected);
          setSourceDir(result.source_dir ?? '');
          if (result.connected) setPairUrl('');
        }
      } catch {
        if (active) setConnected(false);
      }
    };
    void check();
    const timer = setInterval(() => void check(), 2000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, []);

  const openExternal = openUrl;

  const action = async (
    kind: 'chrome' | 'edge' | 'download' | 'pair' | 'revoke'
  ): Promise<void> => {
    setBusy(true);
    setError(false);
    try {
      if (kind === 'chrome' || kind === 'edge') await openExternal(STORES[kind].url);
      else if (kind === 'download')
        await openExternal(`${getApiBase()}/browser/extension/download`);
      else {
        const response = await fetch(`${getApiBase()}/browser/extension`, {
          method: kind === 'pair' ? 'POST' : 'DELETE',
          headers: { 'X-Suzent-Browser-Setup': '1' },
        });
        if (!response.ok) throw new Error();
        if (kind === 'pair') {
          const { url } = await response.json();
          setPairUrl(url);
          await openExternal(url);
        } else {
          setConnected(false);
          setPairUrl('');
        }
      }
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 border border-neutral-200 bg-neutral-50 p-3 dark:border-zinc-700 dark:bg-zinc-900">
        <div className="flex items-center gap-3" role="status">
          <span
            aria-hidden="true"
            className={`h-2 w-2 shrink-0 rounded-full ${
              connected
                ? 'bg-emerald-500/80 dark:bg-emerald-400/80'
                : 'bg-neutral-300 dark:bg-zinc-600'
            }`}
          />
          <span className="text-sm font-bold">
            {t(`settings.browser.extension${connected ? 'Connected' : 'Disconnected'}`)}
          </span>
        </div>
        {connected && (
          <BrutalButton size="sm" disabled={busy} onClick={() => void action('revoke')}>
            {t('settings.browser.extensionRevoke')}
          </BrutalButton>
        )}
      </div>
      {!connected && (
        <ol className="grid gap-4 sm:grid-cols-2">
          <li className="min-w-0 space-y-2.5 border border-neutral-200 p-4 dark:border-zinc-700">
            <h3 className="flex items-center gap-2 text-sm font-semibold">
              <span
                aria-hidden="true"
                className="flex h-5 w-5 shrink-0 items-center justify-center bg-neutral-200 text-xs font-mono text-neutral-800 dark:bg-zinc-700 dark:text-white"
              >
                1
              </span>
              {t('settings.browser.extensionInstallTitle')}
            </h3>
            <p className="text-xs leading-relaxed text-neutral-500 dark:text-neutral-400">
              {t('settings.browser.extensionInstall')}
            </p>
            <div className="flex flex-wrap gap-2">
              {(['chrome', 'edge'] as const).map((kind) => (
                <BrutalButton
                  key={kind}
                  size="sm"
                  variant={kind === 'chrome' ? 'primary' : 'default'}
                  surface="flat"
                  disabled={busy}
                  onClick={() => void action(kind)}
                >
                  {t('settings.browser.extensionStore', { store: t(STORES[kind].name) })}
                </BrutalButton>
              ))}
            </div>
          </li>
          <li className="min-w-0 space-y-2.5 border border-neutral-200 p-4 dark:border-zinc-700">
            <h3 className="flex items-center gap-2 text-sm font-semibold">
              <span
                aria-hidden="true"
                className="flex h-5 w-5 shrink-0 items-center justify-center bg-neutral-200 text-xs font-mono text-neutral-800 dark:bg-zinc-700 dark:text-white"
              >
                2
              </span>
              {t('settings.browser.extensionPairTitle')}
            </h3>
            <p className="text-xs leading-relaxed text-neutral-500 dark:text-neutral-400">
              {t('settings.browser.extensionPair')}
            </p>
            <BrutalButton
              size="sm"
              variant="primary"
              disabled={busy}
              onClick={() => void action('pair')}
            >
              {t('settings.browser.extensionPairButton')}
            </BrutalButton>
          </li>
        </ol>
      )}
      {pairUrl && (
        <div className="space-y-2">
          <p className="text-xs text-neutral-600 dark:text-neutral-400">
            {t('settings.browser.extensionOtherBrowser')}
          </p>
          <input
            className="w-full border border-neutral-300 bg-neutral-50 p-2 font-mono text-xs focus:border-neutral-500 focus:outline-hidden dark:border-zinc-600 dark:bg-zinc-900 dark:focus:border-zinc-400"
            aria-label={t('settings.browser.extensionPairButton')}
            readOnly
            value={pairUrl}
            onFocus={(event) => event.target.select()}
          />
        </div>
      )}
      <details className="border-t border-neutral-200 pt-3 text-xs dark:border-zinc-700">
        <summary className="cursor-pointer font-medium text-neutral-500 hover:text-neutral-900 dark:text-zinc-400 dark:hover:text-white">
          {t('settings.browser.extensionDetails')}
        </summary>
        <div className="mt-3 space-y-3 text-neutral-600 dark:text-neutral-400">
          <p>{t('settings.browser.extensionDownloadHelp')}</p>
          {sourceDir && (
            <input
              className="w-full min-w-0 border border-neutral-300 bg-neutral-50 p-2 font-mono text-xs focus:border-neutral-500 focus:outline-hidden dark:border-zinc-600 dark:bg-zinc-900 dark:focus:border-zinc-400"
              aria-label={t('settings.browser.extensionSource')}
              title={sourceDir}
              readOnly
              value={sourceDir}
              onFocus={(event) => event.target.select()}
            />
          )}
          <div className="flex flex-wrap gap-2">
            <BrutalButton
              size="sm"
              surface="flat"
              disabled={busy}
              onClick={() => void action('download')}
            >
              {t('settings.browser.extensionDownload')}
            </BrutalButton>
            {!connected && (
              <BrutalButton
                size="sm"
                surface="flat"
                disabled={busy}
                onClick={() => void action('revoke')}
              >
                {t('settings.browser.extensionRevoke')}
              </BrutalButton>
            )}
          </div>
        </div>
      </details>
      {error && (
        <p role="alert" className="text-sm font-bold">
          {t('settings.browser.error')}
        </p>
      )}
    </div>
  );
}
