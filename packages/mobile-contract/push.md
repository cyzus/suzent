# Phone alert protocol (1)

A chat that stops on the user (a tool approval or an `ask_question`) can ping
the user's phone while the Suzent app there is suspended. The alert carries no
chat content: it only wakes the user, who opens Suzent and reads the item over
the existing authenticated connection.

The desktop (`src/suzent/core/phone_alerts.py`) can send through two kinds of
outlet, both optional and both usable at once:

- **The Suzent app itself**, through the official forwarder (below). This is the
  default: the user turns alerts on in the phone app, nothing else to install.
- **A push app the user already has**: ntfy, Bark or a webhook, set up on the
  desktop.

## Events

| Kind       | Raised when                                                  | Item id        |
|------------|--------------------------------------------------------------|----------------|
| `approval` | a tool call is persisted to the chat's `_pending_approvals`  | `toolCallId`   |
| `question` | `ask_question` opens a pending surface                       | `surface_id`   |
| `reply`    | a chat run ends normally (not stopped, no approval pending)  | `chat_id`      |
| `inbox`    | a desktop notification is queued through `core/notify_gate.py` (Mailbox items, scheduled task results, Regent reports) | its notification id |

On the phone these are three **categories**: `attention` (`approval` and
`question`), `reply` and `inbox`. A phone chooses which it wants per desktop;
`attention` is always on. Push app targets (ntfy, Bark, webhook) only get
`attention`.

`reply` and `inbox` skip the grace period and the "still waiting" check: they
are sent at once unless the chat (or, for `inbox`, the Mailbox) is on screen on
the desktop. A `reply` alert's id is per chat and is not de-duplicated, so a
newer reply in the same chat replaces the older notification on the phone.
Chats bound to a chat app (Telegram, Slack and so on) raise no `reply` alert;
the answer already arrives there. The desktop cannot tell when the user is reading the
chat on the phone, so the app drops a `reply` alert that arrives while it is in
the foreground.

## When an alert is sent

1. The event schedules a check after a grace period (`GRACE_SECONDS`, 20 s).
2. No alert if the desktop reports that chat on screen (`core/presence.py`).
3. No alert if the item was answered or cancelled during the grace period.
4. No alert if no phone has alerts on and no push app is set up. Phones only
   get alerts for chats their grant can read.
5. `notification_id = sha256(desktop_hint ‖ kind ‖ item_id)[:24]`, where
   `desktop_hint` is the push app target's hint, or the desktop's
   `SUZENT_PUSH::salt` when only phones are subscribed. An id that
   was already sent within `DEDUPE_SECONDS` (6 h) is not sent again, so a
   retried or resumed approval doesn't ping twice. A failed send releases the
   id, so a later retry can go out.

The dedupe table is in memory: a desktop restart can alert again for an item
that is still waiting. That is acceptable for stage 1.

## Payload

All outlets send the same fixed text in the user's UI language
(`en`: “Something is waiting for you. Open Suzent to review it.”, `zh`:
“有待处理事项，请打开 Suzent 查看。”). They never include chat titles, message
text, tool names, arguments or the event kind.

### ntfy

`POST {server}/{topic}`: body is the alert text, headers `Title: Suzent`,
`Priority: high`, `Tags: bell`, plus `Authorization: Bearer {token}` when set.
The topic is the credential for the public ntfy server.

### Bark

`POST {server}/push` with JSON
`{"device_key", "title", "body", "group": "Suzent", "level": "timeSensitive"}`.

### Webhook

`POST {server}` with JSON:

```json
{
  "type": "attention",
  "desktop_hint": "Yq3…",
  "notification_id": "9f1c…",
  "title": "Suzent",
  "body": "Something is waiting for you. Open Suzent to review it."
}
```

`Authorization: Bearer {token}` is sent when a token is set. A 2xx response
counts as delivered.

`desktop_hint` is a random id made once per desktop and kept when the target is
edited. A phone paired with several desktops uses it to open the right one. It
reveals nothing about the desktop.

## Storage and settings

The whole target (kind, server, topic or device key, token, language, hint) is
one JSON value in the secret store under `SUZENT_PUSH::target`. That prefix is
private: the value is never exported to the environment that agent commands
inherit.

Host-only routes, not reachable with mobile client grants:

| Route                            | Purpose                                                    |
|----------------------------------|------------------------------------------------------------|
| `GET /config/phone-alerts`       | `{configured, kind, server, topic (masked), hasToken, language}` |
| `PUT /config/phone-alerts`       | Save. A blank `token` keeps the stored one for the same kind |
| `DELETE /config/phone-alerts`    | Turn off and forget the target                             |
| `POST /config/phone-alerts/test` | Send one alert now; `502` when the service refuses it. Body `{"to": "phones"}` tests subscribed phones instead |

`GET`, `PUT` and `DELETE` also return `phones`: `[{device_id, name, platform}]`
for paired phones that have alerts on.

## Revocation

- **Turn off** on the desktop deletes the target. Suzent stops sending at once.
  Whether a Bark key or ntfy topic stops working on the service's side depends
  on that service.
- Re-pairing a phone does not touch push app targets, which belong to the
  desktop rather than to a pairing.
- A phone that turns **Alerts** off, forgets the desktop or is revoked loses its
  forwarder subscription (see below); its `send_token` is useless afterwards.

## Suzent app alerts (official forwarder)

The Suzent app on the phone can receive alerts itself, with no other push app.
Apple and Google only deliver to an app through a server that holds the app's
push keys, so this goes through one forwarder that Suzent runs:
`services/push-forwarder`, a Cloudflare Worker at `https://push.suzent.com`
(desktop override: `SUZENT_PUSH_FORWARDER_URL`). Users never deploy it. The
APNs key is Topic Specific to the Suzent bundle id and the FCM service account
belongs to the Suzent Firebase project; both exist only as Worker secrets.

### Credentials

| Name           | Format                         | Held by            | Allows                                    |
|----------------|--------------------------------|--------------------|-------------------------------------------|
| `send_token`   | `szp_` + 43 base64url chars    | one paired desktop | send an alert to that one subscription; delete it |
| `phone_secret` | `szr_` + 43 base64url chars    | the phone          | update or delete its subscription         |

Both carry 32 random bytes from a CSPRNG. The forwarder stores only their
SHA-256 (hex) and compares by looking the hash up. They travel only in
`Authorization: Bearer …`, never in a URL. One subscription is made **per
desktop pairing**, so revoking one desktop never affects another.

### Forwarder API (v1)

All bodies are JSON. Unknown fields are rejected with `400`.

`POST /v1/subscriptions` (no auth; rate limited per IP)

```json
{"platform": "ios", "env": "production", "app": "com.suzent.mobile", "push_token": "…"}
```

- `platform`: `ios` or `android`.
- `env`: `sandbox` or `production` for iOS (Debug builds use `sandbox`);
  always `production` for Android.
- `app`: the bundle id or application id; must be on the forwarder's
  allowlist. iOS uses it as `apns-topic`.
- `push_token`: the APNs device token (hex) or FCM registration token.

`201` → `{"subscription_id": "sub_…", "send_token": "szp_…", "phone_secret": "szr_…"}`.

`PATCH /v1/subscriptions/self` (Bearer `phone_secret`), body
`{"push_token": "…"}`: replaces the provider token after it rotates. `204`.
An empty body `{}` is allowed and only marks the subscription as seen; phones
call it at launch so idle subscriptions can expire.

`DELETE /v1/subscriptions/self` (Bearer `phone_secret` or `send_token`): `204`,
or `404` when it is already gone. Either side may revoke.

`POST /v1/alerts` (Bearer `send_token`), body
`{"notification_id": "<24 hex>", "kind": "approval" | "question" | "reply" | "inbox" | "attention"}`.
`kind` defaults to `attention` (a generic text, used by the settings page's
test); any other value is `400`.

| Status | Meaning                                         | Desktop does                 |
|--------|-------------------------------------------------|------------------------------|
| `202`  | handed to APNs/FCM                              | nothing                      |
| `404`  | no such subscription                            | forgets the `send_token`     |
| `410`  | the phone's push token is dead; subscription deleted | forgets the `send_token` |
| `429`  | over the per-subscription limit                 | drops this alert             |
| `502`/`503` | provider error or key missing             | may retry the alert later    |

Any `401` (missing or malformed credential) counts toward a per-IP failure
limit.

### What the phone receives

The desktop never chooses the text, and the forwarder sends none: the phone
shows its own localized string, so a leaked `send_token` can only ever produce
the fixed alert.

| `kind`      | English (also the iOS `loc-key`)                             | 中文                             |
|-------------|--------------------------------------------------------------|----------------------------------|
| `approval`  | Suzent needs your approval to continue.                      | Suzent 需要你批准才能继续。        |
| `question`  | Suzent has a question for you.                               | Suzent 有问题要问你。              |
| `attention` | Something is waiting for you. Open Suzent to review it.      | 有待处理事项，请打开 Suzent 查看。 |
| `reply`     | A reply is ready. Open Suzent to read it.                    | 回复已完成，请打开 Suzent 查看。   |
| `inbox`     | Something new is in your inbox. Open Suzent to see it.       | 收件箱有新消息，请打开 Suzent 查看。 |

- **iOS**: an `alert` push, `apns-priority: 10` (`5` for `inbox`),
  `apns-collapse-id` = `notification_id`, `apns-expiration` = now + 6 h:
  ```json
  {"aps": {"alert": {"title-loc-key": "Suzent",
                     "loc-key": "Something is waiting for you. Open Suzent to review it."},
           "sound": "default", "thread-id": "suzent"},
   "suzent": {"type": "attention", "subscription_id": "sub_…", "notification_id": "…"}}
  ```
  `type` and `loc-key` follow `kind`. The keys are the English text, so a build
  without a translation shows English; `zh-Hans.lproj/Localizable.strings`
  translates them.
- **Android**: an FCM message with `android.priority: HIGH` (`NORMAL` for
  `inbox`), `ttl: 21600s`, and an `android.notification` that names the app's
  own string resources instead of text: `title_loc_key: "alert_title"`,
  `body_loc_key` = `alert_body_approval` / `alert_body_question` /
  `alert_body_reply` / `alert_body_inbox` / `alert_body` (`attention`),
  `channel_id` = `alerts` (`inbox` for `inbox`), `tag` = `notification_id`.
  The Firebase SDK in the app shows it even when the app isn't running; on a
  Pixel it arrives in deep Doze with no battery exemption. China-market ROMs
  are different: HyperOS freezes a third-party app about 15 s after it leaves
  the screen and then denies its FCM delivery whatever the payload. Reaching
  those phones needs vendor push channels, which are not built yet.
  `data = {"type": <kind>, "subscription_id": "sub_…", "notification_id": "…"}`
  comes back as the tap intent's extras. In the foreground the app gets the
  message itself and builds the same notification; an unknown `type` is shown
  as `attention`. The app creates both channels at start, since a system-built
  notification needs its channel to exist. Either way the tag makes a repeat
  replace rather than stack.

Tapping the alert opens Suzent on the desktop whose subscription it came from
(the phone keeps `subscription_id → desktop`). If that desktop is no longer
paired, the app just opens.

### Desktop API

`/mobile/capabilities` advertises `"push_alerts": 2` (`1` meant `attention`
only, without `events`). Phone-authenticated routes (any client grant):

- `PUT /mobile/client/push`, body
  `{"send_token": "szp_…", "events": ["reply", "inbox"]}`: store it for this
  device, replacing any earlier token and choice. `events` lists the optional
  categories the phone wants; missing means none. Phones send it again with the
  same token when the user changes a category. `200 {"ok": true}`.
- `DELETE /mobile/client/push`: forget it. `200 {"ok": true}`.

The desktop keeps `device_id → send_token` in the secret store under
`SUZENT_PUSH::devices`, never in agent environments. When an item is still
waiting after the grace period it sends one `POST /v1/alerts` per subscribed
phone whose grant can read that chat and that chose the alert's category, and
to the stage-1 target if one is set (`attention` only). An `inbox` alert with no
chat only goes to phones whose grant has `all_chats`.
A device revoked on the desktop (or roster) is dropped at the next alert or
start, with a best-effort `DELETE /v1/subscriptions/self` using its
`send_token`; failed deletes stay queued under `SUZENT_PUSH::revocations` and
are retried.

### Phone flow

1. The user turns on **Alerts** for a desktop in the app's settings.
2. The app asks for notification permission, then gets its APNs or FCM token.
3. It registers with the forwarder and saves `{subscription_id, phone_secret, send_token}`
   for that desktop in secure storage (Keychain / Keystore-encrypted prefs).
4. It sends `send_token` to the desktop with `PUT /mobile/client/push`. If that
   fails it deletes the subscription again and leaves the switch off.
5. When the provider token changes, and at each launch, it calls `PATCH` for
   every saved subscription; a `401`/`404` there means the subscription is gone,
   so the switch turns off.
6. Turning the switch off or forgetting the desktop calls
   `DELETE /mobile/client/push` (best effort) and `DELETE /v1/subscriptions/self`.
   A desktop that does not advertise `push_alerts` hides the switch.
7. Under **Alerts**, two more switches choose the optional categories for that
   desktop: **Replies** (on by default) and **Inbox** (off by default). Changing
   one repeats `PUT /mobile/client/push` with the saved `send_token`, which the
   phone keeps with the subscription for this. A desktop with `push_alerts: 1`
   hides them.

### Abuse limits (forwarder)

- Per subscription: at most 20 alerts in 10 minutes and 300 a day; more → `429`.
- `POST /v1/subscriptions`: 10 a minute per IP (Workers rate limiting binding).
- Bad credentials: 30 a minute per IP, then `429` for that IP.
- `app` must be on the allowlist; `push_token` length and alphabet are checked.
- APNs `410 Unregistered` / `400 BadDeviceToken` and FCM `UNREGISTERED`
  delete the subscription. The subscription's own `env` picks the APNs host and
  key, so a sandbox token is never judged against production.
- Subscriptions not seen for 180 days are deleted by a daily cron.

App Attest / Play Integrity are not required in v1; they can be added to
`POST /v1/subscriptions` without changing the other calls.

### Privacy

The forwarder sees the phone's provider token, the desktop's and phone's IP
addresses and when alerts happen. It never sees chats, chat ids, device names
or which desktop is which beyond an opaque subscription. It keeps no request
logs beyond Cloudflare's defaults.

## Acceptance

- Phone locked, approval raised at the desktop and left alone: one alert
  within about 30 s.
- Approve on the desktop within the grace period: no alert.
- The same approval resumed or retried: no second alert.
- Turn off on the desktop, then raise an approval: no alert.
- Suzent app, iOS and Android, phone locked: turn on **Alerts**, raise an
  approval on the desktop and leave it: one alert from Suzent itself.
- Tap the alert with two desktops paired: the app opens on the desktop that sent it.
- A phone limited to one chat gets no alert for another chat.
- Revoke the phone on the desktop, then raise an approval: no alert, and the
  forwarder subscription is gone.
