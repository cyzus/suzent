---
sidebar_position: 14
title: enoxian joining the identity
---

# enoxian joining the identity

On a computer where Suzent belongs to an [identity](identity.md) and the
enoxian daemon also runs, enoxian can prove in circles that it belongs to the
same user key as Suzent, with no second pairing and no recovery phrase.
Suzent's identity is the single source of truth. `enox link` stays for
computers without Suzent, and the recovery phrase is for recovery only.

enoxian owns the whole flow and Suzent is only asked. enoxian is a program on
this computer, not a device of its own, so it never enters the roster: once
the user allows it, this computer's Suzent signs it a short-lived **agent
certificate** (suzent-identity spec §6). The certificate lets enoxian show
circles that it acts for the user. It gives no access to Suzent.

## Flow

1. The enoxian daemon (`src/suzent_link.rs` in enoxian) asks
   `POST /identity/local-attest` at start, every 10 minutes, and every 15
   seconds while the user has yet to answer. It sends
   `{device_pubkey_hex, label, proof}`. `proof` is enoxian's device key
   signature over `framed("suzent-local-attest-request-v1", device key bytes)`,
   which shows it holds the key it asks about. It finds Suzent at
   `ENOXIAN_SUZENT_URL` (default `http://127.0.0.1:25314`; `off` disables it).
2. Suzent (`suzent.identity.local_attest`) answers with `status` and its own
   device key as `signer_pubkey_hex`:
   - `pending`: the key has not been allowed for this identity yet. It is
     listed in Settings → Devices (`LocalAttestRequests.tsx`) with its label
     and fingerprint, the first 16 hex characters of SHA-256 over the key. This
     is the same fingerprint `enox identity show` prints.
   - `attested`: the key is allowed. Suzent (`suzent.identity.certs`) issues a
     fresh certificate and sends `{handle, user_pubkey_hex, cert, roster}`.
     `cert` is `{body, sig}`: issuer this device, subject enoxian's key, name
     `enoxian @ <label>`, scopes `["identity:read"]`, empty audience, valid for
     24 hours, signed over `framed("suzent-agent-cert-v1", canonical JSON of
     the body)`. `roster` is the public roster (spec §4.3): the roster without
     `sync_key`, signed by this device, and for a version 2 identity its
     version 1 copy. `handle` is the profile name.
   - `denied`: the user refused, or disconnected it.
   - `not_allowed`: this device may not issue certificates. Issuing needs
     preset `full`, and the public roster needs `can_link`.
   - `no_identity`: Suzent left the identity or was removed from it.
3. enoxian checks the certificate against the roster, keeps both, and
   re-publishes its `OwnerClaim` in every open circle. `verified_user` in
   enoxian's members API then equals Suzent's `user_key`. On `no_identity`,
   `denied` or `not_allowed` it drops a certificate this device issued.
   Every request renews the certificate, so it never runs out while Suzent
   keeps answering.

## Revoking

- **Disconnect** in Settings → Devices stops the renewals. enoxian drops the
  certificate the next time it asks, and any copy elsewhere expires within a
  day.
- **Removing this computer** from the roster voids every certificate it
  issued, wherever a newer roster is seen.
- Spec §6.3's `revoked_certs` is not used: it would change the roster format,
  which every device would have to read first, and short lifetimes cover the
  same need.

## Guards

- **Only from this computer, never from a web page.** The route refuses
  non-loopback clients, and any request that carries an `Origin` header,
  because browsers always send one and a daemon does not. Any program on this
  computer can still ask, which is why signing waits for the user.
- **The user's approval is what counts.** Allowing a key goes through
  `verifyUser` (Touch ID or Windows Hello), the same as raising a device to
  full control. The approval is stored in `config/local_attest.json` with the
  user key it was given under, so it does not carry into another identity
  this computer later joins.
- **At most 8 pending requests**, oldest dropped first, so a flood cannot bury
  the real one. Pending requests live in memory only, and enoxian asks again
  anyway.
- **Replacing a claim** is enoxian's decision. A device that can prove it
  belongs to another user moves only with
  `enox identity link-suzent --replace`.

## API

| Method | Path | Access | Does |
|---|---|---|---|
| `POST` | `/identity/local-attest` | loopback, no `Origin` | enoxian's request, answered as above |
| `GET` | `/identity/local-attest/requests` | local desktop app | `pending`, `approved` and `denied` keys, each with label and fingerprint |
| `POST` | `/identity/local-attest/decide` | local desktop app | `{device_key, allow}`: allow, refuse, or disconnect |

## enoxian side

- `GET /api/identity` reports `device_pubkey_hex`, `device_fingerprint`,
  `user_pubkey_hex`, `attestation: {status, hops, signer_pubkey_hex,
  expires_at, note}` with `status` set to `unlinked`, `valid`, `certified`
  (a current certificate from Suzent), `legacy` or `invalid`, and `suzent`,
  the last answer from Suzent.
- Owner claims carry `agent_cert` and `roster` in place of a chain. A circle
  accepts one when the roster verifies and is the user's, and the certificate
  comes from a `full` device in it, is for the claiming key, covers
  `identity:read` and is in its window. A certificate whose issuer any roster
  seen in the circle revoked no longer counts.
- `POST /api/identity/suzent` and `enox identity link-suzent [--replace]`
  ask now instead of waiting for the next check.
- `legacy` marks an attestation written before chains existed. Those were
  signed over the device key, label and issue time, without the
  `enoxian-device-attestation-v1` domain tag, so they can never verify. enoxian
  keeps the original field while that link is still the chain, so
  `enox identity show` and the API can say "from an older version, link
  again" instead of a bare "does not verify".

## Known gaps

- Until a circle sees a newer roster, a certificate from a removed computer
  keeps counting there until it expires, at most a day.
- `GET /identity/roster.json` does not exist yet, so a verifier only learns of
  newer rosters from claims in the circle.
