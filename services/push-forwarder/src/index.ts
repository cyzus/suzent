import { createApp, type Limiter } from "./app";
import { Apns, Fcm, type ProviderEnv } from "./providers";
import { D1Store } from "./store";

interface Env extends ProviderEnv {
  DB: D1Database;
  ALLOWED_APPS: string;
  REGISTER_LIMITER?: Limiter;
  AUTH_FAILURE_LIMITER?: Limiter;
}

// Provider tokens are cached per isolate, so the providers outlive a request.
let providers: { ios: Apns; android: Fcm } | null = null;

function app(env: Env) {
  providers ??= { ios: new Apns(env), android: new Fcm(env) };
  return createApp({
    store: new D1Store(env.DB),
    providers,
    allowedApps: new Set(env.ALLOWED_APPS.split(",").map((app) => app.trim()).filter(Boolean)),
    registerLimiter: env.REGISTER_LIMITER,
    authFailureLimiter: env.AUTH_FAILURE_LIMITER,
  });
}

export default {
  fetch(request: Request, env: Env): Promise<Response> {
    return app(env).fetch(request);
  },
  async scheduled(_controller: ScheduledController, env: Env): Promise<void> {
    const removed = await app(env).sweep();
    console.log(`Removed ${removed} idle subscriptions`);
  },
} satisfies ExportedHandler<Env>;
