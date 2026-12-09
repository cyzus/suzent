# Phone alert protocol (draft 1)

A chat that stops on the user (a tool approval or an `ask_question`) can ping
the user's phone while the Suzent app there is suspended. The alert carries no
chat content: it only wakes the user, who opens Suzent and reads the item over
the existing authenticated connection.

Stage 1, implemented in `src/suzent/core/phone_alerts.py`, sends through a push
service the user already has: ntfy, Bark or a webhook. Stage 2 adds an official
forwarder for native APNs/FCM pushes behind the same `webhook` outlet. Nothing
on the desktop changes for that step.

## Events

| Kind       | Raised when                                                  | Item id        |
|------------|--------------------------------------------------------------|----------------|
| `approval` | a tool call is persisted to the chat's `_pending_approvals`  | `toolCallId`   |
| `question` | `ask_question` opens a pending surface                       | `surface_id`   |

Regent reports, failed scheduled tasks and high-priority Mailbox items are
planned for later and will use the same outlet.

## When an alert is sent

1. The event schedules a check after a grace period (`GRACE_SECONDS`, 20 s).
2. No alert if the desktop reports that chat on screen (`core/presence.py`).
3. No alert if the item was answered or cancelled during the grace period.
4. No alert if phone alerts are not set up.
5. `notification_id = sha256(desktop_hint ‖ kind ‖ item_id)[:24]`. An id that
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
| `POST /config/phone-alerts/test` | Send one alert now; `502` when the service refuses it      |

## Revocation

- **Turn off** on the desktop deletes the target. Suzent stops sending at once.
  Whether a Bark key or ntfy topic stops working on the service's side depends
  on that service.
- Re-pairing a phone does not touch stage-1 targets, which belong to the
  desktop rather than to a pairing.

## Stage 2: official forwarder (not implemented)

Notes from the design discussion so the webhook outlet stays compatible:

- The phone registers its APNs/FCM token with the forwarder and gets one
  `{send_token, revoke_secret}` pair **per desktop pairing**. It hands
  `send_token` to the desktop over the paired connection. Revoking A never
  affects B.
- The forwarder binds `desktop_hint` at registration and fills it in on
  delivery, so A's token can only alert as A. Either side can revoke: the
  phone with `revoke_secret`, or the desktop with its own `send_token` when it
  unpairs a lost phone. A desktop that is offline keeps the revocation and
  retries it later.
- After re-pairing, subscriptions under the old pairing stop delivering
  immediately. The user turns alerts on again for the new pairing.
- APNs keys are Topic Specific (Suzent bundle id only) and stored only as
  Worker secrets, separately for Sandbox and Production. The phone reports
  `env` at registration, and the forwarder picks the matching host and key.
  `BadDeviceToken` deletes a subscription only when the environments match.
- Android uses data-only FCM messages and builds the notification locally with
  `notification_id` as its tag. FCM `collapse_key` only folds undelivered
  messages, so it can't be relied on for de-duplication.
- Tapping an alert should open the app on the desktop named by `desktop_hint`.
  If that pairing is gone, the app says so. Neither app registers a
  `suzent://` URL scheme yet, which is why stage-1 alerts carry no click URL.

## Acceptance (stage 1)

- Phone locked, approval raised at the desktop and left alone: one alert
  within about 30 s.
- Approve on the desktop within the grace period: no alert.
- The same approval resumed or retried: no second alert.
- Turn off on the desktop, then raise an approval: no alert.
