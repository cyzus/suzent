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

enoxian owns the whole flow and Suzent is only asked. Allowing it lists
enoxian's daemon in the roster as an **app device** (see
[App devices](identity.md#app-devices)): it holds its own key, proves it is the
user's, and is revoked like any other device. It gets no access to Suzent.

## Flow

1. The enoxian daemon (`src/suzent_link.rs` in enoxian) asks
   `POST /identity/local-attest` at start, every 10 minutes, and every 15
   seconds while the user has yet to answer. It sends
   `{device_pubkey_hex, label, proof, app}`. `proof` is enoxian's device key
   signature over `framed("suzent-local-attest-request-v1", device key bytes)`,
   which shows it holds the key it asks about. `app` defaults to `enoxian`. It
   finds Suzent at `ENOXIAN_SUZENT_URL` (default `http://127.0.0.1:25314`;
   `off` disables it).
2. Suzent (`suzent.identity.local_attest`) answers with `status` and its own
   device key as `signer_pubkey_hex`:
   - `pending`: the key is not in the roster yet. It is listed in
     Settings → Devices (`LocalAttestRequests.tsx`) with its label and
     fingerprint, the first 16 hex characters of SHA-256 over the key. This is
     the same fingerprint `enox identity show` prints.
   - `attested`: the key is an app device in the roster. Suzent sends
     `{handle, user_pubkey_hex, attestation_chain, roster}`. The chain is the
     device's roster chain with every link in its classical form, because
     enoxian reads only the three classical fields, and in a hybrid link the
     classical signature covers the same bytes. `roster` is the public roster
     (spec §4.3): the roster without `sync_key`, signed by this device, and for
     a version 2 identity its version 1 copy. `handle` is the profile name.
   - `revoked`: the key was removed from the roster.
   - `denied`: the user refused it and has not allowed it since.
   - `no_identity`: Suzent left the identity or was removed from it.
3. enoxian checks the chain against its own key, saves it with the public
   roster, and re-publishes its `OwnerClaim` in every open circle.
   `verified_user` in enoxian's members API then equals Suzent's `user_key`.
   On `no_identity`, `revoked` or `denied` it drops its chain, but only if
   Suzent's key signed the last link. A chain made by `enox link` is left
   alone.

Allowing a key (`POST /identity/local-attest/decide`) calls
`IdentityStore.link_app`: a classical link from this device, preset `read`,
`can_link: false`, no `platform`, and `app` set. Removing it is the device
row's ordinary Remove, which revokes the key and syncs to every device.

## Guards

- **Only from this computer, never from a web page.** The route refuses
  non-loopback clients, and any request that carries an `Origin` header,
  because browsers always send one and a daemon does not. Any program on this
  computer can still ask, which is why signing waits for the user.
- **The user's approval is what counts.** Allowing a key goes through
  `verifyUser` (Touch ID or Windows Hello), the same as raising a device to
  full control. After that the roster is the record; Suzent keeps only refused
  keys, in `config/local_attest.json`.
- **Only a device that may link can allow one.** `link_app` fails on a device
  without `can_link`, or whose chain is at the four-hop limit.
- **Every device must read app devices first.** Versions before this one
  reject a roster that lists one. `link_app` raises `UpdateNeeded` with the
  names of devices that have not announced `app` in `roster_features` (see
  [App devices](identity.md#app-devices)), and the settings page shows it.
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
| `GET` | `/identity/local-attest/requests` | local desktop app | `pending` and `denied` keys, each with label, app and fingerprint |
| `POST` | `/identity/local-attest/decide` | local desktop app | `{device_key, allow}`: add the key to the roster, or refuse it |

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

- Phones do not announce `roster_features` yet, so an identity with a phone
  cannot list an app device until the mobile app does.
- `roster_features` rides in the unsigned part of the `/identity/device`
  hello. Someone on the path can only make Suzent believe a device reads
  fewer features, which delays an app device; a device that really cannot
  read one would reject the roster and keep its own.
- Until enoxian checks the public roster in circles, a revoked enoxian's old
  claim stays valid where it was copied, until it is replaced.
