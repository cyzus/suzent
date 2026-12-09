import { importPrivateKey, signJwt } from "./jwt";
import type { PushEnv, Subscription } from "./store";

export type DeliveryResult = "delivered" | "gone" | "unavailable";

export const ALERT_KINDS = ["attention", "approval", "question", "reply", "inbox"] as const;
export type AlertKind = (typeof ALERT_KINDS)[number];

/** The English text, which is also the iOS loc-key the app translates. */
/** Android string resources the system notification is built from, so a frozen app still shows it. */
export const ANDROID_TEXT: Record<AlertKind, { body: string; channel: string }> = {
  attention: { body: "alert_body", channel: "alerts" },
  approval: { body: "alert_body_approval", channel: "alerts" },
  question: { body: "alert_body_question", channel: "alerts" },
  reply: { body: "alert_body_reply", channel: "alerts" },
  inbox: { body: "alert_body_inbox", channel: "inbox" },
};

export const ALERT_TEXT: Record<AlertKind, string> = {
  attention: "Something is waiting for you. Open Suzent to review it.",
  approval: "Suzent needs your approval to continue.",
  question: "Suzent has a question for you.",
  reply: "A reply is ready. Open Suzent to read it.",
  inbox: "Something new is in your inbox. Open Suzent to see it.",
};

/** The provider refused the alert for a reason other than a dead token. */
export class ProviderRefused extends Error {}

export interface Provider {
  deliver(subscription: Subscription, notificationId: string, kind: AlertKind): Promise<DeliveryResult>;
}

export interface ProviderEnv {
  APNS_TEAM_ID?: string;
  APNS_KEY?: string;
  APNS_KEY_ID?: string;
  APNS_KEY_SANDBOX?: string;
  APNS_KEY_ID_SANDBOX?: string;
  APNS_KEY_PRODUCTION?: string;
  APNS_KEY_ID_PRODUCTION?: string;
  FCM_SERVICE_ACCOUNT?: string;
}

type Fetch = typeof fetch;

// Workers throw "Illegal invocation" when fetch is called as a method of another object.
const defaultFetch: Fetch = (input, init) => fetch(input, init);

const APNS_HOST: Record<PushEnv, string> = {
  sandbox: "https://api.sandbox.push.apple.com",
  production: "https://api.push.apple.com",
};
// Apple rejects provider tokens older than an hour and throttles refreshes under 20 minutes.
const APNS_TOKEN_SECONDS = 40 * 60;
const ALERT_TTL_SECONDS = 6 * 60 * 60;

interface CachedToken {
  value: string;
  expires: number;
}

const now = () => Math.floor(Date.now() / 1000);

export class Apns implements Provider {
  private readonly cache = new Map<PushEnv, CachedToken>();

  constructor(
    private readonly env: ProviderEnv,
    private readonly fetcher: Fetch = defaultFetch,
  ) {}

  private credentials(pushEnv: PushEnv): { key: string; keyId: string } | null {
    const key = pushEnv === "sandbox" ? this.env.APNS_KEY_SANDBOX : this.env.APNS_KEY_PRODUCTION;
    const keyId = pushEnv === "sandbox" ? this.env.APNS_KEY_ID_SANDBOX : this.env.APNS_KEY_ID_PRODUCTION;
    if (key && keyId) return { key, keyId };
    if (this.env.APNS_KEY && this.env.APNS_KEY_ID) return { key: this.env.APNS_KEY, keyId: this.env.APNS_KEY_ID };
    return null;
  }

  private async token(pushEnv: PushEnv): Promise<string | null> {
    const cached = this.cache.get(pushEnv);
    if (cached && cached.expires > now()) return cached.value;
    const credentials = this.credentials(pushEnv);
    if (!credentials || !this.env.APNS_TEAM_ID) return null;
    const key = await importPrivateKey(credentials.key, "ES256");
    const issued = now();
    const value = await signJwt({ kid: credentials.keyId }, { iss: this.env.APNS_TEAM_ID, iat: issued }, key, "ES256");
    this.cache.set(pushEnv, { value, expires: issued + APNS_TOKEN_SECONDS });
    return value;
  }

  async deliver(subscription: Subscription, notificationId: string, kind: AlertKind): Promise<DeliveryResult> {
    const token = await this.token(subscription.env);
    if (!token) return "unavailable";
    const response = await this.fetcher(`${APNS_HOST[subscription.env]}/3/device/${subscription.push_token}`, {
      method: "POST",
      headers: {
        authorization: `bearer ${token}`,
        "apns-topic": subscription.app,
        "apns-push-type": "alert",
        "apns-priority": kind === "inbox" ? "5" : "10",
        "apns-collapse-id": notificationId,
        "apns-expiration": String(now() + ALERT_TTL_SECONDS),
        "content-type": "application/json",
      },
      body: JSON.stringify({
        aps: {
          alert: { "title-loc-key": "Suzent", "loc-key": ALERT_TEXT[kind] },
          sound: "default",
          "thread-id": "suzent",
        },
        suzent: { type: kind, subscription_id: subscription.id, notification_id: notificationId },
      }),
    });
    if (response.ok) return "delivered";
    const reason = await response
      .json<{ reason?: string }>()
      .then((body) => body.reason ?? "")
      .catch(() => "");
    if (response.status === 410 || (response.status === 400 && reason === "BadDeviceToken")) return "gone";
    if (response.status === 403) this.cache.delete(subscription.env);
    throw new ProviderRefused(`APNs ${response.status} ${reason}`.trim());
  }
}

interface ServiceAccount {
  client_email: string;
  private_key: string;
  project_id: string;
}

export class Fcm implements Provider {
  private cached: CachedToken | null = null;

  constructor(
    private readonly env: ProviderEnv,
    private readonly fetcher: Fetch = defaultFetch,
  ) {}

  private account(): ServiceAccount | null {
    if (!this.env.FCM_SERVICE_ACCOUNT) return null;
    return JSON.parse(this.env.FCM_SERVICE_ACCOUNT) as ServiceAccount;
  }

  private async accessToken(account: ServiceAccount): Promise<string | null> {
    if (this.cached && this.cached.expires > now()) return this.cached.value;
    const key = await importPrivateKey(account.private_key, "RS256");
    const issued = now();
    const assertion = await signJwt(
      {},
      {
        iss: account.client_email,
        scope: "https://www.googleapis.com/auth/firebase.messaging",
        aud: "https://oauth2.googleapis.com/token",
        iat: issued,
        exp: issued + 3600,
      },
      key,
      "RS256",
    );
    const response = await this.fetcher("https://oauth2.googleapis.com/token", {
      method: "POST",
      headers: { "content-type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({ grant_type: "urn:ietf:params:oauth:grant-type:jwt-bearer", assertion }),
    });
    if (!response.ok) {
      console.warn(`Google token exchange failed: ${response.status}`);
      return null;
    }
    const body = await response.json<{ access_token: string; expires_in: number }>();
    this.cached = { value: body.access_token, expires: issued + Math.min(body.expires_in, 3600) - 300 };
    return body.access_token;
  }

  async deliver(subscription: Subscription, notificationId: string, kind: AlertKind): Promise<DeliveryResult> {
    const account = this.account();
    if (!account) return "unavailable";
    const token = await this.accessToken(account);
    if (!token) return "unavailable";
    const response = await this.fetcher(
      `https://fcm.googleapis.com/v1/projects/${account.project_id}/messages:send`,
      {
        method: "POST",
        headers: { authorization: `Bearer ${token}`, "content-type": "application/json" },
        body: JSON.stringify({
          message: {
            token: subscription.push_token,
            android: {
              priority: kind === "inbox" ? "NORMAL" : "HIGH",
              ttl: `${ALERT_TTL_SECONDS}s`,
              notification: {
                title_loc_key: "alert_title",
                body_loc_key: ANDROID_TEXT[kind].body,
                channel_id: ANDROID_TEXT[kind].channel,
                tag: notificationId,
                notification_priority: kind === "inbox" ? "PRIORITY_DEFAULT" : "PRIORITY_HIGH",
              },
            },
            data: { type: kind, subscription_id: subscription.id, notification_id: notificationId },
          },
        }),
      },
    );
    if (response.ok) return "delivered";
    const body = await response.text();
    if (response.status === 404 || body.includes("UNREGISTERED")) return "gone";
    if (response.status === 401) this.cached = null;
    throw new ProviderRefused(`FCM ${response.status}`);
  }
}
