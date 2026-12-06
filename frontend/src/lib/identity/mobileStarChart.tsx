import React from 'react';
import { createRoot } from 'react-dom/client';

import { IdentityStarChart } from '../../components/identity/IdentityStarChart';
import { I18nContext, type Locale } from '../../i18n';
import type { UserIdentity } from '../api';

// The desktop's own `identity` strings, picked out at build time so the phones skip the whole catalog.
declare const __STAR_CHART_MESSAGES__: Record<Locale, Record<string, string>>;

/** What the phone apps send: the identity as the roster lists it, the theme and the app's language. */
interface MobileStarChartState {
  identity: Omit<UserIdentity, 'fingerprint'>;
  dark?: boolean;
  locale?: Locale;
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

Object.assign(window, {
  async updateStarChart(next: MobileStarChartState) {
    document.documentElement.classList.toggle('dark', Boolean(next.dark));
    const locale: Locale = next.locale === 'zh-CN' ? 'zh-CN' : 'en';
    const identity: UserIdentity = {
      ...next.identity,
      fingerprint: await fingerprint(next.identity.user_key),
    };
    root?.render(
      <I18nContext.Provider value={{ locale, setLocale: () => {}, t: translator(locale) }}>
        <IdentityStarChart identity={identity} canEdit={false} onRename={() => {}} stageOnly />
      </I18nContext.Provider>
    );
  },
});
