import { beforeEach, describe, expect, it } from "vitest";
import { ALERT_LIMITS, createApp, type Limiter } from "../src/app";
import { D1Store } from "../src/store";
import { sha256Hex } from "../src/tokens";
import { FakeProvider, sqliteD1 } from "./helpers";

const IOS_TOKEN = "a".repeat(64);
const ANDROID_TOKEN = "f".repeat(140) + ":APA91b";
const NID = "0123456789abcdef01234567";

let clock = 1_800_000_000;
let ios: FakeProvider;
let android: FakeProvider;
let store: D1Store;
let app: ReturnType<typeof createApp>;

function call(method: string, path: string, body?: unknown, token?: string, ip = "198.51.100.7") {
  const headers: Record<string, string> = { "CF-Connecting-IP": ip };
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["content-type"] = "application/json";
  return app.fetch(
    new Request(`https://push.suzent.com${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    }),
  );
}

async function subscribe(platform: "ios" | "android" = "ios") {
  const response = await call("POST", "/v1/subscriptions", {
    platform,
    env: "production",
    app: "com.suzent.mobile",
    push_token: platform === "ios" ? IOS_TOKEN : ANDROID_TOKEN,
  });
  expect(response.status).toBe(201);
  return response.json<{ subscription_id: string; send_token: string; phone_secret: string }>();
}

function build(limiters: { registerLimiter?: Limiter; authFailureLimiter?: Limiter } = {}) {
  ios = new FakeProvider();
  android = new FakeProvider();
  store = new D1Store(sqliteD1());
  app = createApp({
    store,
    providers: { ios, android },
    allowedApps: new Set(["com.suzent.mobile"]),
    now: () => clock,
    ...limiters,
  });
}

beforeEach(() => {
  clock = 1_800_000_000;
  build();
});

describe("registration", () => {
  it("returns prefixed credentials and stores only their hashes", async () => {
    const created = await subscribe();
    expect(created.subscription_id).toMatch(/^sub_[A-Za-z0-9_-]{22}$/);
    expect(created.send_token).toMatch(/^szp_[A-Za-z0-9_-]{43}$/);
    expect(created.phone_secret).toMatch(/^szr_[A-Za-z0-9_-]{43}$/);
    expect(await store.bySendHash(created.send_token)).toBeNull();
    expect(await store.bySendHash(await sha256Hex(created.send_token))).not.toBeNull();
  });

  it.each([
    [{ platform: "web", app: "com.suzent.mobile", push_token: IOS_TOKEN }, "Unknown platform"],
    [{ platform: "ios", app: "com.evil.app", push_token: IOS_TOKEN }, "Unknown app"],
    [{ platform: "ios", app: "com.suzent.mobile", push_token: "not-hex" }, "Invalid push token"],
    [{ platform: "android", env: "sandbox", app: "com.suzent.mobile", push_token: ANDROID_TOKEN }, "Android uses production"],
    [{ platform: "ios", app: "com.suzent.mobile", push_token: IOS_TOKEN, desktop: "x" }, "Unknown field: desktop"],
  ])("rejects %j", async (body, error) => {
    const response = await call("POST", "/v1/subscriptions", body);
    expect(response.status).toBe(400);
    expect(await response.json()).toEqual({ error });
  });

  it("is rate limited per IP", async () => {
    const keys: string[] = [];
    build({ registerLimiter: { limit: async ({ key }) => (keys.push(key), { success: false }) } });
    const response = await call("POST", "/v1/subscriptions", {});
    expect(response.status).toBe(429);
    expect(keys).toEqual(["198.51.100.7"]);
  });
});

describe("alerts", () => {
  it("delivers through the subscription's platform with only the notification id", async () => {
    const { send_token, subscription_id } = await subscribe("android");
    const response = await call("POST", "/v1/alerts", { notification_id: NID }, send_token);
    expect(response.status).toBe(202);
    expect(ios.sent).toHaveLength(0);
    expect(android.sent).toEqual([
      {
        subscription: { id: subscription_id, platform: "android", env: "production", app: "com.suzent.mobile", push_token: ANDROID_TOKEN },
        notificationId: NID,
        kind: "attention",
      },
    ]);
  });

  it("passes the alert kind through and rejects unknown kinds", async () => {
    const { send_token } = await subscribe();
    expect((await call("POST", "/v1/alerts", { notification_id: NID, kind: "reply" }, send_token)).status).toBe(202);
    expect(ios.sent[0]?.kind).toBe("reply");
    expect((await call("POST", "/v1/alerts", { notification_id: NID, kind: "approval" }, send_token)).status).toBe(202);
    expect(ios.sent[1]?.kind).toBe("approval");
    expect((await call("POST", "/v1/alerts", { notification_id: NID, kind: "marketing" }, send_token)).status).toBe(400);
    expect(ios.sent).toHaveLength(2);
  });

  it("refuses text from the desktop", async () => {
    const { send_token } = await subscribe();
    const response = await call("POST", "/v1/alerts", { notification_id: NID, body: "Click here" }, send_token);
    expect(response.status).toBe(400);
    expect(ios.sent).toHaveLength(0);
  });

  it("does not accept the phone secret", async () => {
    const { phone_secret } = await subscribe();
    expect((await call("POST", "/v1/alerts", { notification_id: NID }, phone_secret)).status).toBe(401);
  });

  it("answers 401 for malformed and 404 for unknown send tokens", async () => {
    expect((await call("POST", "/v1/alerts", { notification_id: NID }, "nope")).status).toBe(401);
    expect((await call("POST", "/v1/alerts", { notification_id: NID })).status).toBe(401);
    const unknown = "szp_" + "A".repeat(43);
    expect((await call("POST", "/v1/alerts", { notification_id: NID }, unknown)).status).toBe(404);
  });

  it("limits bad credentials per IP", async () => {
    build({ authFailureLimiter: { limit: async () => ({ success: false }) } });
    expect((await call("POST", "/v1/alerts", { notification_id: NID }, "nope")).status).toBe(429);
  });

  it("caps alerts per window and per day", async () => {
    const { send_token } = await subscribe();
    const send = () => call("POST", "/v1/alerts", { notification_id: NID }, send_token);
    for (let i = 0; i < ALERT_LIMITS.perWindow; i++) expect((await send()).status).toBe(202);
    expect((await send()).status).toBe(429);
    let sent = ALERT_LIMITS.perWindow;
    while (sent < ALERT_LIMITS.perDay) {
      clock += ALERT_LIMITS.windowSeconds;
      for (let i = 0; i < ALERT_LIMITS.perWindow && sent < ALERT_LIMITS.perDay; i++, sent++) {
        expect((await send()).status).toBe(202);
      }
    }
    clock += ALERT_LIMITS.windowSeconds;
    expect((await send()).status).toBe(429);
    clock += 86400;
    expect((await send()).status).toBe(202);
  });

  it("deletes the subscription when the provider says the phone is gone", async () => {
    const { send_token } = await subscribe();
    ios.result = "gone";
    expect((await call("POST", "/v1/alerts", { notification_id: NID }, send_token)).status).toBe(410);
    expect((await call("POST", "/v1/alerts", { notification_id: NID }, send_token)).status).toBe(404);
  });

  it.each([
    ["unavailable" as const, 503],
    [new Error("APNs 403 InvalidProviderToken"), 502],
  ])("maps %s to %i and keeps the subscription", async (result, status) => {
    const { send_token } = await subscribe();
    ios.result = result;
    expect((await call("POST", "/v1/alerts", { notification_id: NID }, send_token)).status).toBe(status);
    ios.result = "delivered";
    expect((await call("POST", "/v1/alerts", { notification_id: NID }, send_token)).status).toBe(202);
  });

  it("rejects a malformed notification id", async () => {
    const { send_token } = await subscribe();
    expect((await call("POST", "/v1/alerts", { notification_id: "x" }, send_token)).status).toBe(400);
  });
});

describe("managing a subscription", () => {
  it("lets the phone replace its push token", async () => {
    const { send_token, phone_secret } = await subscribe();
    const next = "b".repeat(64);
    expect((await call("PATCH", "/v1/subscriptions/self", { push_token: next }, phone_secret)).status).toBe(204);
    await call("POST", "/v1/alerts", { notification_id: NID }, send_token);
    expect(ios.sent[0]?.subscription.push_token).toBe(next);
  });

  it("does not let the desktop change the push token", async () => {
    const { send_token } = await subscribe();
    expect((await call("PATCH", "/v1/subscriptions/self", { push_token: "b".repeat(64) }, send_token)).status).toBe(401);
  });

  it.each(["phone_secret", "send_token"] as const)("can be deleted with the %s", async (credential) => {
    const created = await subscribe();
    expect((await call("DELETE", "/v1/subscriptions/self", undefined, created[credential])).status).toBe(204);
    expect((await call("DELETE", "/v1/subscriptions/self", undefined, created[credential])).status).toBe(404);
    expect((await call("POST", "/v1/alerts", { notification_id: NID }, created.send_token)).status).toBe(404);
  });

  it("keeps one desktop's subscription when another is deleted", async () => {
    const first = await subscribe();
    const second = await subscribe();
    await call("DELETE", "/v1/subscriptions/self", undefined, first.phone_secret);
    expect((await call("POST", "/v1/alerts", { notification_id: NID }, second.send_token)).status).toBe(202);
  });

  it("sweeps subscriptions the phone has not refreshed", async () => {
    const idle = await subscribe();
    const active = await subscribe();
    clock += 179 * 86400;
    expect((await call("PATCH", "/v1/subscriptions/self", {}, active.phone_secret)).status).toBe(204);
    clock += 2 * 86400;
    expect(await app.sweep()).toBe(1);
    expect((await call("POST", "/v1/alerts", { notification_id: NID }, idle.send_token)).status).toBe(404);
    expect((await call("POST", "/v1/alerts", { notification_id: NID }, active.send_token)).status).toBe(202);
  });
});

it("answers 404 for unknown routes", async () => {
  expect((await call("GET", "/")).status).toBe(404);
});
