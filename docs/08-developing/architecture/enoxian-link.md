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

enoxian owns the whole flow and Suzent is only asked. Suzent does nothing in
the background for enoxian. It answers one request, and only signs once the
user has allowed it.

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
   - `pending`: the key has not been allowed yet. It is listed in
     Settings → Devices (`LocalAttestRequests.tsx`) with its label and
     fingerprint, the first 16 hex characters of SHA-256 over the key. This is
     the same fingerprint `enox identity show` prints.
   - `attested`: the key is allowed. Suzent calls `extend_chain` on its own
     roster chain for that key and sends `{handle, user_pubkey_hex,
     attestation_chain}`. Every link is in its classical form, because enoxian
     reads only the three classical fields, and in a hybrid link the classical
     signature covers the same bytes. `handle` is the identity's profile name.
   - `denied`: the user refused, or withdrew an earlier approval.
   - `not_allowed`: this device may not vouch (its roster entry lacks
     `can_link`, or its chain is already at the four-hop limit).
   - `no_identity`: Suzent left the identity or was removed from it.
3. enoxian checks the chain against its own key (`adopt_chain`), saves it, and
   re-publishes its `OwnerClaim` in every open circle. `verified_user` in
   enoxian's members API then equals Suzent's `user_key`. On `no_identity`,
   `denied` or `not_allowed` it drops its chain, but only if Suzent's key
   signed the last link. A chain made by `enox link` is left alone.

## Guards

- **Only from this computer, never from a web page.** The route refuses
  non-loopback clients, and any request that carries an `Origin` header,
  because browsers always send one and a daemon does not. Any program on this
  computer can still ask, which is why signing waits for the user.
- **The user's approval is what counts.** Allowing a key goes through
  `verifyUser` (Touch ID or Windows Hello), the same as raising a device to
  full control. The approval is stored in `config/local_attest.json` and kept
  across restarts. After that, Suzent signs the key again silently, for
  example after a roster upgrade. Withdrawing the approval makes enoxian drop
  the chain the next time it asks.
- **At most 8 pending requests**, oldest dropped first, so a flood cannot bury
  the real one. Pending requests live in memory only, and enoxian asks again
  anyway.
- **Replacing a claim** is enoxian's decision. It mirrors `enox link`'s guard:
  a device that can prove it belongs to another user moves only with
  `enox identity link-suzent --replace`, while a claim that cannot prove itself
  (a pre-chain attestation from an older version, or a broken chain) is
  replaced without asking.

## API

| Method | Path | Access | Does |
|---|---|---|---|
| `POST` | `/identity/local-attest` | loopback, no `Origin` | enoxian's request, answered as above |
| `GET` | `/identity/local-attest/requests` | local desktop app | `pending`, `approved` and `denied` keys, each with label and fingerprint |
| `POST` | `/identity/local-attest/decide` | local desktop app | `{device_key, allow}`: allow, refuse, or withdraw an approval |

## enoxian side

- `GET /api/identity` reports `device_pubkey_hex`, `device_fingerprint`,
  `user_pubkey_hex`, `attestation: {status, hops, signer_pubkey_hex, note}`
  with `status` set to `unlinked`, `valid`, `legacy` or `invalid`, and
  `suzent`, the last answer from Suzent.
- `POST /api/identity/suzent` and `enox identity link-suzent [--replace]`
  ask now instead of waiting for the next check.
- `legacy` marks an attestation written before chains existed. Those were
  signed over the device key, label and issue time, without the
  `enoxian-device-attestation-v1` domain tag, so they can never verify. enoxian
  keeps the original field while that link is still the chain, so
  `enox identity show` and the API can say "from an older version, link
  again" instead of a bare "does not verify".

## Known gaps

- enoxian has no device-level revocation. After Suzent stops vouching, only
  the local daemon drops the chain and re-publishes its claim. A copy of the
  old claim elsewhere stays valid until it is replaced, or until a circle
  admin distrusts the whole user key.
- Approvals are keyed by enoxian's device key, not by identity. If this
  computer later joins or creates a different identity, an allowed enoxian is
  vouched for in that identity too.
