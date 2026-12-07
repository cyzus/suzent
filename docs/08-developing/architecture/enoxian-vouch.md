---
sidebar_position: 14
title: Vouching for enoxian
---

# Vouching for enoxian

On a computer where Suzent belongs to an [identity](identity.md) and the
enoxian daemon runs too, Suzent vouches for enoxian. It extends its own
attestation chain by one link for enoxian's device key and hands the result
to the daemon. Circles then prove that this computer belongs to the same user
key as Suzent, so the Circle UI can draw the same celestial avatar for it as
Suzent does. Nothing else is paired, and the recovery phrase is not used.

Suzent's identity is the single source of truth. `enox link` stays for
computers without Suzent, and the recovery phrase is only for recovery.

## Flow

1. `suzent.identity.enoxian_vouch.EnoxianVouch` runs as a background task
   from the server lifespan. It checks at startup, after every roster change
   (`IdentityStore.on_change`: creating, restoring, joining, syncing, removing
   or leaving), and every ten minutes so a daemon started later is picked up.
2. It reads `GET /api/identity` from the daemon at `SUZENT_ENOXIAN_URL`
   (default `http://127.0.0.1:36521`), with the bearer token from
   `$ENOXIAN_HOME/api.token` (default `~/.enoxian`). The token is read again
   on every call, because a restarted daemon writes a new one.
3. When enoxian already proves this identity's user key, nothing happens.
   Otherwise Suzent calls `extend_chain` on this device's chain from the
   roster, with `subject` set to enoxian's `device_pubkey_hex`. Every link is
   sent in its classical form, because enoxian reads only the three classical
   fields; in a hybrid link the classical signature covers the same bytes.
4. It posts `{handle, user_pubkey_hex, attestation_chain, replace}` to
   `POST /api/identity/vouch`. enoxian checks the chain against its own key
   (`DeviceIdentity::adopt_chain`), saves it, and re-signs and re-publishes
   its `OwnerClaim` in every open circle, so the circle shows the proof
   without a restart. `verified_user` in enoxian's members API then equals
   Suzent's `user_key`.

The handle is the identity's profile name.

## Guards

- **Who may vouch.** Only a device whose roster entry has `can_link` vouches,
  the same rule as linking a device into the roster. The chain stays within
  the shared four-hop limit, so a device three hops from the user key cannot
  vouch.
- **Replacing a claim.** If enoxian can prove a different user key, Suzent
  leaves it alone and reports `other_user`. `POST /identity/enoxian/vouch`
  with `{"replace": true}` moves it, and the daemon enforces the same rule
  (409 `claimed_by_other_user` without `replace`). A claim that cannot prove
  itself, such as a pre-chain attestation or a broken chain, protects nothing
  and is replaced without asking. This mirrors `enox link`'s guard against
  stranding a device.
- **Removal.** When this device leaves the identity, or another device removes
  it (the roster that removed it is kept until the user dismisses it), Suzent
  calls `POST /api/identity/unvouch` with the user key and its own device key.
  enoxian drops its chain only if the chain names that user and its last link
  was signed by that key. A chain made by `enox link` is never touched. When
  enoxian's chain is signed by a key in the roster's `revoked` list, Suzent
  withdraws it and vouches again from its own key.

## Status API

| Method | Path | Access | Does |
|---|---|---|---|
| `GET` | `/identity/enoxian` | any authorized client | The last check: `state` (`no_identity`, `unavailable`, `outdated`, `not_allowed`, `proven`, `vouched`, `other_user`, `failed`), enoxian's device key, user key and attestation status, hops, and the circles that were updated |
| `POST` | `/identity/enoxian/vouch` | local desktop app only | Check and vouch now; `{"replace": true}` moves a daemon that proves another identity |

There is no Settings → Enoxian page on `main` yet. The status and a "Vouch
now" button belong on that page in the enoxian circles integration branch.
That branch has its own client in `suzent.enoxian`, which can replace the
small client here.

## enoxian side

- `GET /api/identity` adds `device_pubkey_hex`, `user_pubkey_hex` and
  `attestation: {status, hops, signer_pubkey_hex, note}`, where `status` is
  `unlinked`, `valid`, `legacy` or `invalid`.
- `legacy` marks an attestation written before chains existed. Those were
  signed over the device key, label and issue time, without the
  `enoxian-device-attestation-v1` domain tag, so `migrate_chain` folds them
  into a link that can never verify. enoxian keeps the original
  `user_attestation_hex` in `identity.toml` while that link is still the
  chain, so `enox identity show` and the API can say "made by an older
  version, link again" instead of a bare "does not verify". A vouch replaces
  such a link without `replace`.

## Known gaps

- enoxian has no device-level revocation. A chain stays cryptographically
  valid after its signer is removed from Suzent's roster. Withdrawal works
  only through the local daemon on the same computer. Circles elsewhere keep
  trusting the chain until this device's claim is re-published, or until a
  circle admin distrusts the whole user key.
- A withdrawal is missed if the daemon is down when the device is removed and
  the user dismisses the removal notice before the daemon comes back.
