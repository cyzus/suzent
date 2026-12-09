import { ALERT_KINDS, type AlertKind, type DeliveryResult, type Provider } from "./providers";
import type { Limits, Platform, PushEnv, Store, Subscription } from "./store";
import { bearer, newSubscriptionId, newToken, sha256Hex, tokenKind } from "./tokens";

export const ALERT_LIMITS: Limits = { windowSeconds: 600, perWindow: 20, perDay: 300 };
export const UNSEEN_SECONDS = 180 * 86400;

export interface Limiter {
  limit(options: { key: string }): Promise<{ success: boolean }>;
}

export interface Deps {
  store: Store;
  providers: Record<Platform, Provider>;
  allowedApps: Set<string>;
  registerLimiter?: Limiter;
  authFailureLimiter?: Limiter;
  now?: () => number;
}

const PUSH_TOKEN: Record<Platform, RegExp> = {
  ios: /^[0-9a-f]{64,200}$/,
  android: /^[A-Za-z0-9_:\-.]{100,4096}$/,
};
const NOTIFICATION_ID = /^[0-9a-f]{24}$/;

class HttpError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", "cache-control": "no-store" },
  });
const empty = (status: number) => new Response(null, { status, headers: { "cache-control": "no-store" } });

async function readBody(request: Request, allowed: readonly string[]): Promise<Record<string, unknown>> {
  let body: unknown;
  try {
    body = await request.json();
  } catch {
    throw new HttpError(400, "Body must be JSON");
  }
  if (typeof body !== "object" || body === null || Array.isArray(body)) throw new HttpError(400, "Body must be an object");
  const unknown = Object.keys(body).filter((key) => !allowed.includes(key));
  if (unknown.length) throw new HttpError(400, `Unknown field: ${unknown[0]}`);
  return body as Record<string, unknown>;
}

function clientIp(request: Request): string {
  return request.headers.get("CF-Connecting-IP") ?? "unknown";
}

async function limited(limiter: Limiter | undefined, key: string): Promise<boolean> {
  return limiter ? !(await limiter.limit({ key })).success : false;
}

export function createApp(deps: Deps) {
  const now = deps.now ?? (() => Math.floor(Date.now() / 1000));

  async function authenticate(request: Request, kinds: ("send" | "phone")[]): Promise<Subscription> {
    const token = bearer(request);
    const kind = token ? tokenKind(token) : null;
    const subscription =
      token && kind && kinds.includes(kind)
        ? await (kind === "send" ? deps.store.bySendHash : deps.store.byPhoneHash).call(deps.store, await sha256Hex(token))
        : null;
    if (subscription) return subscription;
    if (await limited(deps.authFailureLimiter, clientIp(request))) throw new HttpError(429, "Too many requests");
    // A well-formed token that matches nothing was deleted; anything else is not a credential.
    throw kind && kinds.includes(kind) ? new HttpError(404, "No such subscription") : new HttpError(401, "Unauthorized");
  }

  async function register(request: Request): Promise<Response> {
    if (await limited(deps.registerLimiter, clientIp(request))) throw new HttpError(429, "Too many requests");
    const body = await readBody(request, ["platform", "env", "app", "push_token"]);
    const platform = body.platform;
    if (platform !== "ios" && platform !== "android") throw new HttpError(400, "Unknown platform");
    const env = body.env ?? "production";
    if (env !== "sandbox" && env !== "production") throw new HttpError(400, "Unknown env");
    if (platform === "android" && env !== "production") throw new HttpError(400, "Android uses production");
    if (typeof body.app !== "string" || !deps.allowedApps.has(body.app)) throw new HttpError(400, "Unknown app");
    if (typeof body.push_token !== "string" || !PUSH_TOKEN[platform].test(body.push_token)) {
      throw new HttpError(400, "Invalid push token");
    }
    const sendToken = newToken("send");
    const phoneSecret = newToken("phone");
    const id = newSubscriptionId();
    await deps.store.create(
      {
        id,
        platform,
        env: env as PushEnv,
        app: body.app,
        push_token: body.push_token,
        send_hash: await sha256Hex(sendToken),
        phone_hash: await sha256Hex(phoneSecret),
      },
      now(),
    );
    return json({ subscription_id: id, send_token: sendToken, phone_secret: phoneSecret }, 201);
  }

  async function update(request: Request): Promise<Response> {
    const subscription = await authenticate(request, ["phone"]);
    const body = await readBody(request, ["push_token"]);
    if (body.push_token !== undefined) {
      if (typeof body.push_token !== "string" || !PUSH_TOKEN[subscription.platform].test(body.push_token)) {
        throw new HttpError(400, "Invalid push token");
      }
    }
    await deps.store.touch(subscription.id, now(), body.push_token as string | undefined);
    return empty(204);
  }

  async function remove(request: Request): Promise<Response> {
    const subscription = await authenticate(request, ["send", "phone"]);
    await deps.store.delete(subscription.id);
    return empty(204);
  }

  async function alert(request: Request): Promise<Response> {
    const subscription = await authenticate(request, ["send"]);
    const body = await readBody(request, ["notification_id", "kind"]);
    if (typeof body.notification_id !== "string" || !NOTIFICATION_ID.test(body.notification_id)) {
      throw new HttpError(400, "Invalid notification_id");
    }
    const kind = body.kind ?? "attention";
    if (!ALERT_KINDS.includes(kind as AlertKind)) throw new HttpError(400, "Unknown kind");
    if (!(await deps.store.consume(subscription.id, now(), ALERT_LIMITS))) throw new HttpError(429, "Too many alerts");
    let result: DeliveryResult;
    try {
      result = await deps.providers[subscription.platform].deliver(subscription, body.notification_id, kind as AlertKind);
    } catch (error) {
      const detail = error instanceof Error ? error.message : String(error);
      console.warn(`Delivery failed: ${detail}`);
      return json({ error: "The push service refused the alert", detail }, 502);
    }
    switch (result) {
      case "delivered":
        return empty(202);
      case "gone":
        await deps.store.delete(subscription.id);
        return json({ error: "The phone is no longer registered" }, 410);
      case "unavailable":
        return json({ error: "Push is not configured for this platform" }, 503);
    }
  }

  const routes: Record<string, (request: Request) => Promise<Response>> = {
    "POST /v1/subscriptions": register,
    "PATCH /v1/subscriptions/self": update,
    "DELETE /v1/subscriptions/self": remove,
    "POST /v1/alerts": alert,
  };

  return {
    async fetch(request: Request): Promise<Response> {
      const handler = routes[`${request.method} ${new URL(request.url).pathname}`];
      if (!handler) return json({ error: "Not found" }, 404);
      try {
        return await handler(request);
      } catch (error) {
        if (error instanceof HttpError) return json({ error: error.message }, error.status);
        console.error(`Unhandled error: ${error instanceof Error ? error.message : String(error)}`);
        return json({ error: "Internal error" }, 500);
      }
    },
    async sweep(): Promise<number> {
      return deps.store.deleteUnseenSince(now() - UNSEEN_SECONDS);
    },
  };
}
