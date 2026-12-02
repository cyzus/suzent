---
sidebar_position: 13
title: Identity
---

# Identity

Suzent is moving every device-to-device check (phone pairing, device
pairing, Suzent controlling Suzent, the relay, and the memory hub) onto one
user-owned identity that it shares with [enoxian](https://github.com/suzent/enoxian).
This page describes what exists today. Planned steps are listed in the
[roadmap](../roadmap.md#unified-identity).

## Device key

Each install has one Ed25519 device key (`suzent.identity.device`).

- The 32-byte private seed is stored through the secret manager under
  `SUZENT_IDENTITY::device_key`, so it lives in the OS keyring (or the
  encrypted SQLite fallback), never in a file under `~/.suzent`. The
  `SUZENT_IDENTITY::` prefix is private: it is never exported to the
  environment that agent commands inherit.
- The public key is also written to `config/device_key.pub`. The secret
  backends report a failed read (locked keychain, wrong encryption key) as a
  missing value, so this record is what tells "never created" apart from
  "could not be read". An unreadable or missing seed with a record present
  raises instead of being replaced, because a new key would silently make this
  a different device.
- `/system/version` reports the public key as `device_key`;
  `suzent identity show` prints it with a 16-hex-digit fingerprint.

`node_identity` is unchanged for now. Existing peer links match on it, so it
stays until links authenticate with device keys.

## Encodings shared with enoxian

`suzent.identity.keys` writes keys and signed messages in enoxian's byte
format, so one attestation chain verifies in both:

| Item | Bytes |
| --- | --- |
| Public key | hex of `08 01 12 20` followed by the 32 raw Ed25519 bytes (libp2p protobuf) |
| Attestation (a signer vouches for a device) | `"enoxian-device-attestation-v1"`, then the encoded device key prefixed by its length as a big-endian u32 |
| User key | Ed25519 key from HKDF-SHA256 over the 32-byte seed, salt `"enoxian-user-v1"`, info `"user-root-key"` |
| Recovery phrase | The seed as 24 standard BIP-39 English words (`suzent.identity.phrase`, wordlist vendored) |
| Chain link | `signer_pubkey_hex`, `subject_pubkey_hex`, `sig` (enoxian's field names) |

## User key and recovery phrase

`suzent identity create` makes a random 32-byte seed, shows it once as the
recovery phrase, and derives the user key from it (`suzent.identity.user`).
Like enoxian, Suzent does not keep the phrase once it is written down. The
founding device holds the seed in the secret store under
`SUZENT_IDENTITY::user_seed` only until the user confirms the backup (three
words back in Settings, a yes in the CLI); then `forget_phrase` deletes it.
If the user leaves before that, the identity page asks them to finish. The
user key only vouches for devices; after the first roster, devices with
`can_link` sign roster changes with their own keys.

`suzent identity restore` (or "I already have a recovery phrase" in
Settings) takes an existing phrase instead, including one created by
`enox`. It starts a new roster with this device as its only member and never
stores the phrase.

## Attestation chains

A device belongs to the user when a chain of links leads from the user key to
its device key (`suzent.identity.chain`). The user key signs the first link
and any linked device can sign the next, up to four links. A chain that passes
through a revoked key is invalid, so revoking a device also disowns every
device it linked, unless the roster re-links them from another device. As in
enoxian, a key may be vouched for only once in a chain and never by itself.

## Roster

The roster (`suzent.identity.roster`) is the signed list of the user's
devices, kept in `config/identity.json`. Its body holds the user key, a
version, the user's profile, each device with its name, permission preset
(`full`, `chat`, `read`), whether it may link others, and its chain, plus the
revoked keys. The signature covers `"suzent-roster-v1"` followed by the
length-prefixed canonical JSON of the body (sorted keys, no spaces).

A device accepts a new roster only when:

- it is signed by the user key or by a device the current roster lets link
  others (a first roster is checked against itself, which is sound because
  every member needs a chain from the user key);
- its version is higher and the user key is the same;
- every listed device has a valid chain that avoids revoked keys;
- no revocation is dropped;
- only `full` devices may link, because linking can add a `full` device.

The profile holds the display name and the avatar. A generated avatar is
drawn from the user key, and `style` plus `version` pin the drawing rules, so
new designs never change an existing avatar. An uploaded image travels
separately; the roster signs its SHA-256 and media type.

Store operations (`suzent.identity.store`) sign each change with this
device's key: `create`, `accept` (adopt a newer roster from another device),
`link`, `set_preset`, `set_profile`, and `revoke`.

## Compatibility with enoxian

`tests/identity/fixtures/enoxian_vectors.json` was produced by enoxian's own
code (`UserIdentity`, `DeviceIdentity::attest`, `verify_chain`), and
`test_enoxian_compat.py` checks that Suzent derives the same user keys from the
same phrases, makes byte-identical attestations, and accepts enoxian's chains.
In the other direction, enoxian's `verify_chain` accepted chains made by
Suzent and rejected the wrong-user and cycle cases.

Differences that remain:

- Each program keeps its own device key. enoxian derives its device key with
  HKDF (salt `enoxian-device-v1`, info `circle/__device__`) from a seed in
  `~/.enoxian/identity.toml`; Suzent's lives in the OS keyring. On one computer
  they are two devices of the same user.
- The roster, presets, revocations and profile are Suzent's; enoxian checks
  only the chain.
- Neither keeps the phrase after it is written down.

## Settings page and API

The identity is the first row of the settings sidebar (`IdentityNavItem`,
the avatar and name). Its page (`IdentityTab.tsx`) creates or restores the
identity and walks the user through writing the phrase down (it asks for
three of the words back, then removes the phrase). Its top is a star chart
(`IdentityStarChart.tsx`): the avatar as a planet, the user's devices as
moons, and the name, fingerprint and phrase state beside it. One line under
the chart appears only when something needs the user, such as a phrase not yet
written down. Below it, "What Suzent knows about you" shows and edits the
memory vault's `user.md` through `/memory/core`. The user's
devices and their presets are the first card of Settings → Devices
(`MyDevicesCard.tsx`); Mesh keeps agents that belong to other people. The avatar is drawn in the browser by
`components/identity/celestialAvatar.ts` from `sha256("sky" + user key bytes)`;
those drawing rules are style `celestial`, version 1, so any change to their
output needs a new version.

`GET /identity` returns the device key and the roster summary to any
authorized client. Every change (`POST /identity`, `/identity/profile`,
`/identity/devices/{key}/preset`, `DELETE /identity/devices/{key}`) and the
phrase (`POST /identity/phrase`, `/identity/phrase/forget`) answer only the
local desktop app (`local_setup_request` plus an `x-suzent-identity: 1`
header), so the web UI and paired phones can read the identity but not change
it. Before showing the phrase or removing a device the desktop app asks the OS
to confirm the user (`verify_user`: Touch ID on macOS, Windows Hello on
Windows) and falls back to an in-app confirmation where neither is available.

## Relay key binding

The relay's end-to-end encryption uses a P-256 key (`relay_identity.pem`),
because phone secure hardware supports P-256 and not Ed25519. The device key
adopts it by signing `"suzent-comms-key-binding-v1"`, then the 65-byte
uncompressed point prefixed by its length as a big-endian u32. A peer that trusts
the device key can therefore trust the relay key without a separate pairing.
