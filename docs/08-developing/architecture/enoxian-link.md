---
sidebar_position: 14
title: enoxian joining the identity
---

# enoxian joining the identity

Suzent and enoxian share one [identity](identity.md) and one roster, and
either can stand alone: enoxian on its own is fully verified, and either
program can add or remove devices (spec §4.4). On a computer that runs both,
whichever was set up first holds the identity:

- **Suzent first**: the enoxian daemon asks Suzent for an agent certificate,
  described below.
- **enoxian first**: Suzent joins enoxian's identity instead of creating one
  (see [Joining enoxian's identity](identity.md#joining-enoxians-identity)).

Between computers, `enox link` and Suzent's Add device are one protocol, so
any of the four pairings works. The recovery phrase is for recovery only.

In the Suzent-first case enoxian owns the flow and Suzent is only asked.
enoxian is a program on this computer, not a device of its own, so it never
enters the roster: once
the user allows it, this computer's Suzent signs it a short-lived **agent
certificate** (suzent-identity spec §6). The certificate lets enoxian show
circles that it acts for the user. It gives no access to Suzent.

## Flow

1. The enoxian daemon (`src/suzent_link.rs` in enoxian) asks
   `POST /identity/local-attest` at start, every 10 minutes, and every 15
   seconds while the user has yet to answer. It sends
   `{device_pubkey_hex, label, proof, roster}`. `proof` is enoxian's device key
   signature over `framed("suzent-local-attest-request-v1", device key bytes)`,
   which shows it holds the key it asks about. `roster` is the public roster
   enoxian keeps, if any, which Suzent takes in with `store.receive`: this is
   how a device enoxian added or removed reaches Suzent, and from there every
   Suzent. It finds Suzent at `ENOXIAN_SUZENT_URL` (default
   `http://127.0.0.1:25314`; `off` disables it).
2. Suzent (`suzent.identity.local_attest`) answers with `status` and its own
   device key as `signer_pubkey_hex`:
   - A key the roster lists (enoxian that this Suzent joined) is one of the
     user's devices and is answered as allowed without asking.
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
   - `removed`: the roster revokes this key. The answer carries the public
     roster, which shows enoxian it was removed. The key is never listed as
     pending again.

   Every answer also says `post_quantum`: whether the identity uses version 2
   rosters. enoxian then only follows the roster, since Suzent ignores version
   1 rosters for such an identity.
3. enoxian checks the certificate against the roster, keeps both, and
   re-publishes its `OwnerClaim` in every open circle. `verified_user` in
   enoxian's members API then equals Suzent's `user_key`. On `no_identity`,
   `denied` or `not_allowed` it drops a certificate this device issued.
   Every request renews the certificate, so it never runs out while Suzent
   keeps answering. enoxian also takes the roster into its own copy, from any
   answer that carries one. If that roster removed enoxian's device, enoxian
   leaves the identity and records it in `identity.removed.json`.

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
| `GET` | `/identity/enoxian` | local desktop app | the identity enoxian here has, while Suzent has none |
| `POST` | `/identity/enoxian/join` | local desktop app | `{device_name}`: join it, after `verifyUser` in the app |

## enoxian side

- enoxian keeps the roster in `~/.enoxian/identity.toml` (`roster_json`,
  with `roster_sync_key` for a `sync_key` it must not drop) and takes in every
  roster it meets (`src/roster.rs` in enoxian): a newer one from a trusted
  signer replaces its copy, a fork is merged and signed when it may link, and
  one that drops it makes it leave the identity, keeping that roster in
  `identity.removed.json`. A device with a chain and no roster starts one
  listing itself; rosters that started apart merge when they meet.
- Owner claims of devices with a chain carry the public roster too. The
  daemon looks at the claims in every circle each minute
  (`src/roster_sync.rs`), takes in the user's rosters, adds devices that show
  only a chain (linked by an older `enox link`), and republishes its claims
  when its roster changes.
- `enox link` sends `device_proof`, keeps the roster from the reply, and as
  the source signs the new device in (`--preset full|chat|read`). It opens
  and searches the mailbox on its default server and on every `--server`,
  which also takes a Suzent address (`192.168.1.20:25314`) or the relay
  address Suzent shows.
- `enox identity devices` lists the roster; `enox identity remove-device`
  revokes a device and signs the new roster.
- `POST /api/identity/local-join` (API token required) is the other end of
  Suzent joining enoxian's identity.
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

- Two of the user's computers that share no circle, no Suzent and no relay
  only catch up when they next meet.
- enoxian cannot change a version 2 identity. It learns the identity is
  version 2 from Suzent (the pairing reply, or `post_quantum` here); an
  enoxian that only ever saw the version 1 copy in circles may still sign
  changes, which other enoxian devices follow and Suzent ignores.
- A device with no roster yet takes the first valid roster of its user it
  sees, with nothing to judge its signer against.

- Until a circle sees a newer roster, a certificate from a removed computer
  keeps counting there until it expires, at most a day.
- `GET /identity/roster.json` does not exist yet, so a verifier only learns of
  newer rosters from claims in the circle.
