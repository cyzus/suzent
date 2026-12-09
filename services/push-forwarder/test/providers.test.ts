import { beforeAll, describe, expect, it } from "vitest";
import { Apns, Fcm } from "../src/providers";
import type { Subscription } from "../src/store";
import { decodeSegment, pem } from "./helpers";

const NID = "0123456789abcdef01234567";

interface Captured {
  url: string;
  init: RequestInit;
}

function fakeFetch(responses: Response[]) {
  const calls: Captured[] = [];
  const fetcher = (async (url: string, init: RequestInit) => {
    calls.push({ url, init });
    return responses.shift() ?? new Response(null, { status: 200 });
  }) as unknown as typeof fetch;
  return { calls, fetcher };
}

async function verifies(jwt: string, key: CryptoKey, params: AlgorithmIdentifier | EcdsaParams): Promise<boolean> {
  const [header, claims, signature] = jwt.split(".") as [string, string, string];
  return crypto.subtle.verify(
    params,
    key,
    Buffer.from(signature, "base64url"),
    new TextEncoder().encode(`${header}.${claims}`),
  );
}

const iosSub: Subscription = {
  id: "sub_abc",
  platform: "ios",
  env: "sandbox",
  app: "com.suzent.mobile.dev",
  push_token: "a".repeat(64),
};
const androidSub: Subscription = { ...iosSub, platform: "android", env: "production", push_token: "t".repeat(150) };

describe("APNs", () => {
  let keys: CryptoKeyPair;
  let env: Record<string, string>;

  beforeAll(async () => {
    keys = (await crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, true, ["sign", "verify"])) as CryptoKeyPair;
    env = { APNS_TEAM_ID: "TEAM123456", APNS_KEY_SANDBOX: await pem(keys.privateKey), APNS_KEY_ID_SANDBOX: "KEYSANDBOX" };
  });

  it("sends a localized-key alert with no chat text to the subscription's host", async () => {
    const { calls, fetcher } = fakeFetch([new Response(null, { status: 200 })]);
    expect(await new Apns(env, fetcher).deliver(iosSub, NID, "attention")).toBe("delivered");
    const [call] = calls;
    expect(call?.url).toBe(`https://api.sandbox.push.apple.com/3/device/${iosSub.push_token}`);
    const headers = call?.init.headers as Record<string, string>;
    expect(headers["apns-topic"]).toBe("com.suzent.mobile.dev");
    expect(headers["apns-push-type"]).toBe("alert");
    expect(headers["apns-collapse-id"]).toBe(NID);
    expect(JSON.parse(call?.init.body as string)).toEqual({
      aps: {
        alert: { "title-loc-key": "Suzent", "loc-key": "Something is waiting for you. Open Suzent to review it." },
        sound: "default",
        "thread-id": "suzent",
      },
      suzent: { type: "attention", subscription_id: "sub_abc", notification_id: NID },
    });
    const jwt = headers.authorization?.replace(/^bearer /, "") ?? "";
    const [header, claims] = jwt.split(".") as [string, string];
    expect(decodeSegment(header)).toEqual({ kid: "KEYSANDBOX", alg: "ES256", typ: "JWT" });
    expect(decodeSegment(claims)).toMatchObject({ iss: "TEAM123456" });
    expect(await verifies(jwt, keys.publicKey, { name: "ECDSA", hash: "SHA-256" })).toBe(true);
  });

  it("reuses its provider token", async () => {
    const { calls, fetcher } = fakeFetch([]);
    const apns = new Apns(env, fetcher);
    await apns.deliver(iosSub, NID, "attention");
    await apns.deliver(iosSub, NID, "attention");
    const auth = calls.map((c) => (c.init.headers as Record<string, string>).authorization);
    expect(auth[0]).toBe(auth[1]);
  });

  it("is unavailable without a key for the subscription's environment", async () => {
    const { calls, fetcher } = fakeFetch([]);
    expect(await new Apns(env, fetcher).deliver({ ...iosSub, env: "production" }, NID, "attention")).toBe("unavailable");
    expect(calls).toHaveLength(0);
  });

  it.each([
    [410, "Unregistered"],
    [400, "BadDeviceToken"],
  ] as const)("reports %i %s as gone", async (status, reason) => {
    const { fetcher } = fakeFetch([new Response(JSON.stringify({ reason }), { status })]);
    expect(await new Apns(env, fetcher).deliver(iosSub, NID, "attention")).toBe("gone");
  });

  it.each([
    [400, "BadCollapseId"],
    [429, "TooManyRequests"],
  ] as const)("refuses with %i %s as the detail", async (status, reason) => {
    const { fetcher } = fakeFetch([new Response(JSON.stringify({ reason }), { status })]);
    await expect(new Apns(env, fetcher).deliver(iosSub, NID, "attention")).rejects.toThrow(`APNs ${status} ${reason}`);
  });
});

describe("alert kinds", () => {
  it.each([
    ["approval", "Suzent needs your approval to continue.", "10"],
    ["question", "Suzent has a question for you.", "10"],
    ["reply", "A reply is ready. Open Suzent to read it.", "10"],
    ["inbox", "Something new is in your inbox. Open Suzent to see it.", "5"],
  ] as const)("APNs %s uses its own loc-key and priority", async (kind, text, priority) => {
    const keys = (await crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, true, ["sign"])) as CryptoKeyPair;
    const { calls, fetcher } = fakeFetch([]);
    await new Apns({ APNS_TEAM_ID: "T", APNS_KEY: await pem(keys.privateKey), APNS_KEY_ID: "K" }, fetcher).deliver(iosSub, NID, kind);
    const body = JSON.parse(calls[0]?.init.body as string);
    expect(body.aps.alert["loc-key"]).toBe(text);
    expect(body.suzent.type).toBe(kind);
    expect((calls[0]?.init.headers as Record<string, string>)["apns-priority"]).toBe(priority);
  });
});

describe("FCM", () => {
  let keys: CryptoKeyPair;
  let env: Record<string, string>;

  beforeAll(async () => {
    keys = (await crypto.subtle.generateKey(
      { name: "RSASSA-PKCS1-v1_5", modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]), hash: "SHA-256" },
      true,
      ["sign", "verify"],
    )) as CryptoKeyPair;
    env = {
      FCM_SERVICE_ACCOUNT: JSON.stringify({
        client_email: "push@suzent.iam.gserviceaccount.com",
        private_key: await pem(keys.privateKey),
        project_id: "suzent-app",
      }),
    };
  });

  const token = () => new Response(JSON.stringify({ access_token: "ya29.token", expires_in: 3599 }));

  it("exchanges a signed assertion and sends a notification built from app resources", async () => {
    const { calls, fetcher } = fakeFetch([token(), new Response("{}")]);
    expect(await new Fcm(env, fetcher).deliver(androidSub, NID, "attention")).toBe("delivered");
    const [exchange, send] = calls;
    expect(exchange?.url).toBe("https://oauth2.googleapis.com/token");
    const form = new URLSearchParams(String(exchange?.init.body));
    const assertion = form.get("assertion") ?? "";
    expect(decodeSegment(assertion.split(".")[1] ?? "")).toMatchObject({
      iss: "push@suzent.iam.gserviceaccount.com",
      scope: "https://www.googleapis.com/auth/firebase.messaging",
    });
    expect(await verifies(assertion, keys.publicKey, { name: "RSASSA-PKCS1-v1_5" })).toBe(true);
    expect(send?.url).toBe("https://fcm.googleapis.com/v1/projects/suzent-app/messages:send");
    expect((send?.init.headers as Record<string, string>).authorization).toBe("Bearer ya29.token");
    const message = JSON.parse(send?.init.body as string).message;
    expect(message).toEqual({
      token: androidSub.push_token,
      android: {
        priority: "HIGH",
        ttl: "21600s",
        notification: {
          title_loc_key: "alert_title",
          body_loc_key: "alert_body",
          channel_id: "alerts",
          tag: NID,
          notification_priority: "PRIORITY_HIGH",
        },
      },
      data: { type: "attention", subscription_id: "sub_abc", notification_id: NID },
    });
    expect(message.notification).toBeUndefined();
  });

  it("sends inbox alerts at normal priority with their kind", async () => {
    const { calls, fetcher } = fakeFetch([token(), new Response("{}")]);
    await new Fcm(env, fetcher).deliver(androidSub, NID, "inbox");
    const message = JSON.parse(calls[1]?.init.body as string).message;
    expect(message.android.priority).toBe("NORMAL");
    expect(message.data.type).toBe("inbox");
    expect(message.android.notification).toEqual({
      title_loc_key: "alert_title",
      body_loc_key: "alert_body_inbox",
      channel_id: "inbox",
      tag: NID,
      notification_priority: "PRIORITY_DEFAULT",
    });
    expect(JSON.stringify(message)).not.toContain("Open Suzent");
  });

  it("caches the access token", async () => {
    const { calls, fetcher } = fakeFetch([token(), new Response("{}"), new Response("{}")]);
    const fcm = new Fcm(env, fetcher);
    await fcm.deliver(androidSub, NID, "attention");
    await fcm.deliver(androidSub, NID, "attention");
    expect(calls.map((c) => c.url.split("/")[2])).toEqual(["oauth2.googleapis.com", "fcm.googleapis.com", "fcm.googleapis.com"]);
  });

  it("reports an unregistered token as gone", async () => {
    const body = JSON.stringify({ error: { status: "NOT_FOUND", details: [{ errorCode: "UNREGISTERED" }] } });
    const { fetcher } = fakeFetch([token(), new Response(body, { status: 404 })]);
    expect(await new Fcm(env, fetcher).deliver(androidSub, NID, "attention")).toBe("gone");
  });

  it("is unavailable without a service account", async () => {
    expect(await new Fcm({}, fakeFetch([]).fetcher).deliver(androidSub, NID, "attention")).toBe("unavailable");
  });
});

describe("default fetch", () => {
  it("is not called with the provider as this", async () => {
    const original = globalThis.fetch;
    let receiver: unknown = "unset";
    globalThis.fetch = function (this: unknown) {
      receiver = this;
      return Promise.resolve(new Response(null, { status: 200 }));
    } as typeof fetch;
    try {
      const keys = (await crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, true, ["sign"])) as CryptoKeyPair;
      const apns = new Apns({ APNS_TEAM_ID: "T", APNS_KEY: await pem(keys.privateKey), APNS_KEY_ID: "K" });
      expect(await apns.deliver(iosSub, NID, "attention")).toBe("delivered");
      expect(receiver).not.toBeInstanceOf(Apns);
    } finally {
      globalThis.fetch = original;
    }
  });
});
