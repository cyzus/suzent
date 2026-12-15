import React from 'react';
import { createRoot } from 'react-dom/client';

import { IdentityStarChart } from '../../components/identity/IdentityStarChart';
import { I18nContext, type Locale } from '../../i18n';
import type { UserIdentity } from '../api';

// The desktop's own `identity` strings, picked out at build time so the phones skip the whole catalog.
declare const __STAR_CHART_MESSAGES__: Record<Locale, Record<string, string>>;

/**
 * What the phone apps send: the identity as the roster lists it, the theme, the app's language,
 * the device selected in the app's list, and which devices are reachable when the app knows.
 */
interface MobileStarChartState {
  identity: Omit<UserIdentity, 'fingerprint'>;
  dark?: boolean;
  locale?: Locale;
  selected?: string | null;
  status?: Record<string, 'online' | 'offline'>;
}

/** What the chart tells the app: the device the user tapped, or null when they cleared it. */
interface StarChartMessage {
  type: 'select';
  device_key: string | null;
}

interface StarChartBridges {
  webkit?: { messageHandlers?: { starChart?: { postMessage(message: StarChartMessage): void } } };
  SuzentStarChart?: { postMessage(message: string): void };
}

function post(message: StarChartMessage): void {
  const bridges = window as unknown as StarChartBridges;
  bridges.webkit?.messageHandlers?.starChart?.postMessage(message);
  bridges.SuzentStarChart?.postMessage(JSON.stringify(message));
}

function translator(locale: Locale): (key: string, params?: Record<string, unknown>) => string {
  return (key, params) => {
    const text = __STAR_CHART_MESSAGES__[locale][key] ?? __STAR_CHART_MESSAGES__.en[key] ?? key;
    return text.replace(/\{(\w+)\}/g, (_, name: string) => String(params?.[name] ?? ''));
  };
}

/** First 16 hex characters of SHA-256 over the encoded key, as `suzent_identity.fingerprint` shows it. */
async function fingerprint(keyHex: string): Promise<string> {
  const bytes = new Uint8Array(keyHex.match(/../g)?.map((h) => parseInt(h, 16)) ?? []);
  const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
  return Array.from(digest, (b) => b.toString(16).padStart(2, '0'))
    .join('')
    .slice(0, 16);
}

const container = document.getElementById('root');
const root = container ? createRoot(container) : null;
let shown: {
  identity: UserIdentity;
  locale: Locale;
  status?: MobileStarChartState['status'];
} | null = null;
let selected: string | null = null;

function render(): void {
  if (!shown) return;
  const { identity, locale, status } = shown;
  root?.render(
    <I18nContext.Provider value={{ locale, setLocale: () => {}, t: translator(locale) }}>
      <IdentityStarChart
        identity={identity}
        canEdit={false}
        onRename={() => {}}
        stageOnly
        selectedDeviceKey={selected}
        deviceStatus={status}
        onSelectDevice={(key) => {
          selected = key;
          render();
          post({ type: 'select', device_key: key });
        }}
      />
    </I18nContext.Provider>
  );
}

Object.assign(window, {
  async updateStarChart(next: MobileStarChartState) {
    document.documentElement.classList.toggle('dark', Boolean(next.dark));
    const locale: Locale = next.locale === 'zh-CN' ? 'zh-CN' : 'en';
    const identity: UserIdentity = {
      ...next.identity,
      fingerprint: await fingerprint(next.identity.user_key),
    };
    shown = { identity, locale, status: next.status };
    selected = next.selected ?? null;
    render();
  },
});
