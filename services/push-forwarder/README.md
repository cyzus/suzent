# Suzent push forwarder

The Cloudflare Worker that turns a desktop's "something is waiting" signal into
an APNs or FCM push for the Suzent app. Suzent runs one instance at
`https://push.suzent.com`; users never deploy it. The protocol is in
[`packages/mobile-contract/push.md`](../../packages/mobile-contract/push.md).

It holds the APNs key and the FCM service account, so it is the only place that
can push to the Suzent app. It never sees chat content: the desktop sends only
an opaque `notification_id`, and the phone shows its own localized text.

## Layout

| Path                    | What                                                    |
|-------------------------|---------------------------------------------------------|
| `src/app.ts`            | Routes, validation, rate limits                         |
| `src/providers.ts`      | APNs (ES256 provider token) and FCM HTTP v1 (OAuth)     |
| `src/store.ts`          | D1 storage; only credential hashes are kept             |
| `src/tokens.ts`         | `szp_` / `szr_` credentials and hashing                 |
| `migrations/`           | D1 schema                                               |

```bash
npm ci
npm test
```

`wrangler dev` cannot reach APNs (local workerd does not negotiate HTTP/2 with
Apple); test real pushes against the staging Worker.

## One-time setup

1. **Apple**: in Certificates, Identifiers & Profiles, enable Push
   Notifications for `com.suzent.mobile`, then create an APNs key restricted
   to that topic. Note the Key ID and your Team ID. One key can serve both
   environments; separate keys per environment are also supported.
2. **Firebase**: create a project, add the Android apps `com.suzent.mobile`
   and `com.suzent.mobile.dev`, and create a service account with the
   *Firebase Cloud Messaging API Admin* role. Download its JSON key.
3. **Cloudflare**: the databases exist and their ids are in `wrangler.toml`. For a fresh account, create them and replace the ids:
   ```bash
   npx wrangler d1 create push-forwarder
   ```
   ```bash
   npx wrangler d1 create push-forwarder-staging
   ```
4. **Secrets** (never in the repo or CI):
   ```bash
   npx wrangler secret put APNS_TEAM_ID --env=""
   ```
   ```bash
   npx wrangler secret put APNS_KEY_ID --env=""
   ```
   ```bash
   npx wrangler secret put APNS_KEY --env="" < AuthKey_XXXXXXXXXX.p8
   ```
   ```bash
   npx wrangler secret put FCM_SERVICE_ACCOUNT --env="" < service-account.json
   ```
   Repeat with `--env staging` for the staging Worker. To use different keys
   per APNs environment, set `APNS_KEY_SANDBOX` / `APNS_KEY_ID_SANDBOX` and
   `APNS_KEY_PRODUCTION` / `APNS_KEY_ID_PRODUCTION` instead.
5. **First deploy**: `npm run migrate && npm run deploy`. The custom domain
   `push.suzent.com` needs the `suzent.com` zone on the same Cloudflare account.
6. **Automatic deploys** use Cloudflare Workers Builds, so no Cloudflare token
   is stored in GitHub. In the dashboard: Workers & Pages →
   `suzent-push-forwarder` → Settings → Build → Connect, pick `cyzus/suzent`,
   then set:

   | Setting                        | Value |
   |--------------------------------|-------|
   | Production branch              | `main` |
   | Root directory                 | `services/push-forwarder` |
   | Build command                  | `npm ci` |
   | Deploy command                 | `npx wrangler d1 migrations apply push-forwarder --remote --env="" && npx wrangler deploy --env=""` |
   | Non-production branch builds   | off (previews would share the production database and keys) |
   | Build watch paths              | include `services/push-forwarder/*` |

   `.github/workflows/push-forwarder.yml` still tests every pull request that
   touches this folder.

Use the Workers Paid plan for production: on the free plan, requests past
100,000 a day fail until midnight UTC, so alerts would be dropped.

## Limits

- 6 alerts per subscription per 10 minutes, 100 per day.
- 10 registrations per IP per minute; 30 bad credentials per IP per minute.
- Subscriptions the phone has not refreshed for 180 days are removed daily.
