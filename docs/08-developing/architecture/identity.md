---
sidebar_position: 16
title: Identity
---

# Identity

Suzent is moving every device-to-device check (phone pairing, device
pairing, Suzent controlling Suzent, the relay, and the memory hub) onto one
user-owned identity that it shares with [enoxian](https://github.com/suzent/enoxian).
This page describes what exists today. Planned steps are listed in the
[roadmap](../roadmap.md#unified-identity).

The formats are written down as an open spec with shared test vectors, and
checked by the `suzent-identity` package on PyPI, so other programs can verify
a Suzent identity. Suzent uses that package for every check it makes (recovery
phrase, fingerprints, chains, rosters); `suzent.identity` keeps the parts that
hold secrets or change state: signing, storage, pairing and sync.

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
Like enoxian, Suzent never stores the seed or the phrase: the answer that
creates the identity carries the phrase once, and the user's written copy is
the only one. The user key signs the first roster and the founding device's
attestation; after that, devices with `can_link` sign roster changes with
their own keys.

`suzent identity restore` (or "I already have a recovery phrase" in
Settings) takes an existing phrase instead, including one created by
`enox`. It starts a new roster with this device as its only member.

## Security key

A YubiKey 5 can hold the user key (`suzent.identity.security_key`, behind the
optional `security-key` extra that the Security key plugin installs). The key
the phrase derives is imported into the OpenPGP signature slot (Ed25519,
firmware 5.2.3 or later) with touch required, so a signature from the YubiKey
is a signature from the phrase and enoxian accepts it. Importing rather than
generating on the YubiKey lets one phrase fill a spare.

- Writing (`POST /identity/security-key/write`, `suzent identity key write`)
  takes the phrase and the admin PIN. It refuses a phrase for another identity
  than this computer's, and a signature slot that already holds a different
  key unless the caller asks to overwrite it, since that key may sign the
  user's git commits or mail. It reads the public key back to confirm.
- Restoring (`POST /identity/security-key/restore`, `suzent identity key
  restore`) has the YubiKey sign only the attestation for this device, a
  short domain-framed message; this device then signs roster version 1 as its
  first `can_link` member. The result is the same as restoring from the
  phrase.
- `GET /identity/security-key` lists plugged-in YubiKeys and whether each
  holds this identity; reading the public key needs no PIN.
- Writing also puts the roster's display name in the OpenPGP login data
  object (`suzent-name\0` + UTF-8, at most 254 bytes), unless something else
  already uses it; anyone can read it without the PIN, and restoring takes it
  when the user leaves the name empty.

All three routes are local-only. Errors carry a `code` (`wrong_pin` with
`attempts`, `pin_blocked`, `slot_in_use`, `not_this_identity`, `unsupported`,
`no_key`, `several_keys`, `empty`, `mismatch`, `card_error`, `unavailable`)
for the UI to translate. Day-to-day roster changes never need the YubiKey.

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
`link`, `set_preset`, `set_profile`, and `revoke`. Linking a device that is
still listed replaces its entry.
`leave` takes this device out of the identity locally (it deletes
`identity.json` and signs nothing); the other devices list it until they
remove it. Removals are permanent per key, so a computer outside any identity
takes a new device key each time it starts joining (`renew_device_key`), and
a device that left and was then removed can join again as a new entry. An
adding device refuses an offered key that the roster has revoked.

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
- Both keep the same roster and sign changes to it the same way (spec §4.4;
  enoxian uses the `roster_edit` module of the suzent-identity crate, checked
  against `vectors/roster-edit.json`, which Suzent's `merge_bodies` also
  matches). enoxian reads and signs only version 1 rosters: for a version 2
  identity it keeps the version 1 copy and changes nothing.
- Neither stores the phrase.

Either program can stand alone with a fully verified identity, and either can
add or remove devices. On a computer that runs both, whichever came first
holds the identity: enoxian asks Suzent for a certificate, or Suzent joins
enoxian's identity. See [enoxian joining the identity](enoxian-link.md).

## Settings page and API

The identity is the first row of the settings sidebar (`IdentityNavItem`,
the avatar and name). Its page (`IdentityTab.tsx`) creates or restores the
identity and walks the user through writing the phrase down (it shows the
phrase once and asks for three of the words back). Its top is a star chart
(`IdentityStarChart.tsx`): the avatar as a planet, the user's devices as
moons, and the name and fingerprint beside it. Below it, "What Suzent knows about you" shows and edits the
memory vault's `user.md` through `/memory/core`. The user's
devices and their presets are the first card of Settings → Devices
(`MyDevicesCard.tsx`); Mesh keeps agents that belong to other people. The avatar is drawn in the browser by
`components/identity/celestialAvatar.ts` from `sha256("sky" + user key bytes)`;
those drawing rules are style `celestial`, version 1, so any change to their
output needs a new version.

`GET /identity` returns the device key and the roster summary to any
authorized client. Every change (`POST /identity`, `/identity/profile`,
`/identity/devices/{key}/preset`, `DELETE /identity/devices/{key}`,
`POST /identity/leave`) answers
only the local desktop app (`local_setup_request` plus an `x-suzent-identity: 1`
header), so the web UI and paired phones can read the identity but not change
it. Before removing a device the desktop app asks the OS
to confirm the user (`verify_user`: Touch ID on macOS, Windows Hello on
Windows) and falls back to an in-app confirmation where neither is available.
Leaving the identity always shows its warning first (the only device, the
last device that can add others, or still listed elsewhere) and then asks
`verify_user`.

## Adding a device

A device joins the identity by pairing with one that is already in it and may
link (`can_link`, which only Full control devices get). The protocol is
enoxian's `enox link` version 1, ported byte for byte in
`suzent.identity.pairing`; `tests/identity/fixtures/enoxian_pairing_vectors.json`
was produced by enoxian's `pairing.rs` and `test_pairing.py` checks the code
words, mailbox id, session id, confirmation number and transcript hash against
it.

1. The existing device (source) draws a code of four words from the EFF short
   wordlist (1296 words, vendored as `eff_short_wordlist.txt`), so about 41
   bits. HKDF-SHA256 over the code's 8-byte big-endian value gives the mailbox
   id, the session id and the offer key. The source puts its X25519 ephemeral
   key in the mailbox's `hello` slot.
2. The new device (target) finds `hello` on the addresses it was given or on
   the ones `discover_all` finds on the LAN and Tailscale, then puts an `offer`
   sealed with the offer key: its ephemeral key, its device key and a label.
   Suzent adds `device_proof`, an HMAC of the device key under a key derived
   from the X25519 secret (info `suzent-pair-v1/device-proof`). The offer key
   comes from the code alone, so without this anyone who learned the code could
   reseal the offer with their own device key while keeping the ephemeral key,
   and both screens would still show the same number. The source refuses an
   offer without a valid proof. enoxian sends it too, and an enoxian source
   checks it when present (older enoxian builds send none).
3. Both derive the confirmation number (`ddd-ddd`) and a reply key from the
   X25519 secret, salted with the code. The user compares the numbers. An
   attacker who raced to the mailbox holds a different secret and so shows a
   different number. Only the source asks for approval, since it decides who
   joins; the target shows the number with a button that cancels if it
   differs, and otherwise finishes when the reply arrives.
4. On the source the user picks the name and preset and confirms with
   `verify_user`. The source signs the key into the roster (`store.link`) and
   puts a sealed `reply` holding the transcript hash, the user key, the chain
   and the signed roster (`roster`). An enoxian source signs the new device
   into its roster the same way, so a Suzent can join from `enox link`, and an
   enoxian target keeps the roster it receives. For a version 2
   identity `roster` is the version 1 copy and `roster_v2` the roster, and
   the chain is sent without its ML-DSA fields. The offer's `pq` field
   carries the joining device's ML-DSA key announcement.
5. The target checks the transcript hash, that the roster's user key matches,
   that it is a member, and its chain, then adopts the roster (`store.accept`).

The roster carries the identity's `sync_key`, so Suzent adds ML-KEM-768 to keep
a recorded pairing closed to a future quantum computer. The target's offer also
carries `kem` (base64 ML-KEM-768 encapsulation key) and `kem_proof`, an HMAC of
`kem` under a key from the X25519 secret (info `suzent-pair-v2/kem-proof`), so
someone who knows the code cannot swap it. The source encapsulates to it and
puts the 1088-byte ciphertext in front of the sealed reply. The reply key is
HKDF over the ML-KEM secret followed by the X25519 secret, salted with the code
(info `suzent-pair-v2/reply-key`), and the transcript hash adds the ML-KEM key,
ciphertext and secret (info `suzent-pair-v2/transcript`). The confirmation
number stays X25519-only, because the target shows it before the reply comes.
An enoxian or older Suzent source ignores `kem` and replies the classical way,
which the target still accepts; the payload's `version` stays 1. Nearby, the
code is announced in the open, so someone on the network could reseal the offer
without `kem`; the announcement therefore also carries `kem`, a SHA-256
commitment to the ML-KEM key (domain `suzent-nearby-v2/kem-commit`), and a
source that saw it refuses an offer whose key does not match. When the same
commitment is announced twice, the copy with `kem` wins.

Nothing secret is sent: no phrase and no private key. All sealing is
ChaCha20-Poly1305 with the mailbox id as associated data.

The mailbox (`suzent.identity.mailbox`) lives in the source's server at
`/pair/{mailbox_id}/{hello|offer|reply}`. It needs no token, since a new device
has none; the auth boundary exempts the prefix. Each slot is written once,
a mailbox lasts 120 seconds, a slot holds at most 256 KiB, the server keeps at
most 1024 mailboxes, and a source address (an IPv6 /64) gets 60 requests per
10 seconds. For another computer to reach it, the source must accept LAN
connections (Settings → Mesh), or the user must have a relay.

With a relay set up (Settings → Devices → Relay), the source also opens the
same mailbox on the relay (`RelayService.pairing_endpoint`, suzent-relay 1.4 or
later): it writes `hello` there with the registration key as a bearer token,
polls `offer` in both places, and writes `reply` wherever the offer came from.
The relay needs the key for `hello` and `reply` but not for `offer`, so the new
device needs only the relay's address. The panel shows that address; the new
device searches its own relay automatically, and its address field also takes
a relay URL. The relay only sees the mailbox id and sealed bytes, and a relay
that answers in the new device's place shows a different number. If the relay
refuses or is too old, pairing nearby still works and the panel says why.

Only when the user turns it on for one pairing (`public_mailbox: true` on
`POST /identity/link/add` or `/link/join`), the source also opens the mailbox
on enoxian's public pairing server (`link.public_mailboxes()`:
`https://relay.enoxian.com/pair`, then the same mailboxes on its plain port
`36521` for a server not yet serving HTTPS; where `enox link` meets by
default), best effort
and without a token, and polls it for the offer; a new device searches it
after the LAN and the relay. It is off by default because it is not the
user's own server: it sees IP addresses and timing, and the six-digit number
is what stops it from answering in the other device's place. That is how the
four words typed into `enox link`, or shown by it, find a Suzent on another
network. `SUZENT_PUBLIC_MAILBOX` names another server, or `off` never uses
one. Its slots hold at most 64 KiB,
so a version 2 roster too big for that only pairs through the other places.

### Nearby pairing

On the same LAN the user picks the new computer by name instead of typing the
code (`suzent.identity.nearby`). Opening "Join from another device" starts a
`JoinIdentity` with no code: it draws one, makes its X25519 key, and announces
`_suzent-join._tcp` over mDNS with TXT `v=1`, `name`, `code` (16 hex digits)
and `commit` = SHA-256 of `"suzent-nearby-v1/commit"` followed by its X25519
public key. It then looks for the mailbox as usual and waits up to ten
minutes. Add device lists these announcements (`GET /identity/link/nearby`)
and starts a key exchange with each one right away (`LinkManager.seen_nearby`,
at most eight), so the list shows every computer's confirmation number before
the user picks. `POST /identity/link/add` with `{nearby: id, preset}` is the
approval: the user picks the entry whose number matches the new computer's
screen and verifies with Touch ID or Windows Hello, and the source signs it in
with no further step.

The code is public here, so two things replace its secrecy:

- The source refuses an offer whose X25519 key does not match the announced
  commitment. The joining computer commits before it sees the source's key,
  and the source's key is fixed before it sees the joining computer's, so a
  man in the middle cannot try keys until both numbers match; it gets one
  chance in a million.
- Anyone on the network could pick a computer that is waiting, so the joining
  computer also asks the user to confirm the number, and verify with Touch ID
  or Windows Hello, before it adopts the roster: once it joins, the other
  devices can control it. It shows the name of the computer that reached it
  (from discovery, so only the number proves it). With the four words only the
  source asks, since only someone who saw the code can start a pairing.

mDNS stays on one link, so computers that only share a Tailscale network, or
reach each other through the relay, use the four words.

`suzent.identity.link` runs each side as a background task the UI polls
(`AddDevice`, `JoinIdentity`, one of each at a time in `LinkManager`). The
desktop app drives them through local-only routes:

| Route | Side | Purpose |
|---|---|---|
| `POST/GET /identity/link/add` | source | Start, or add the nearby computer picked (`{nearby: id, preset}`), or read the code, number and status |
| `GET /identity/link/nearby` | source | Computers on the LAN waiting to join, with their numbers |
| `POST /identity/link/add/decide` | source | `{approve, name, preset}` |
| `POST/GET /identity/link/join` | target | Start with `{words, device_name, address?}` (no words: wait nearby), or read status |
| `POST /identity/link/join/confirm` | target | `{accepted: false}` cancels when the numbers differ |
| `POST /identity/link/join/cancel` | target | Stop looking |

In the UI the source is Settings → Devices → Add device (`AddDeviceFlow.tsx`);
the target is the identity page's "Join from another device"
(`JoinIdentityFlow.tsx`). Raising a device to Full control also asks
`verify_user`.

## Phones

Phones pair with the QR code as before (`docs/08-developing/architecture/mobile.md`)
and join the roster on the way (`suzent.mobile.identity`):

- The phone keeps an Ed25519 device key and sends `device_key` and
  `key_proof` with `POST /mobile/pairing/claim`. The proof signs
  `"suzent-phone-key-v1"` followed by the length-prefixed
  `claim:<pairing_id>:<device_key hex>`.
- When the approved permissions match a preset (all chats, no per-chat list),
  `collect` links the key with that preset, `can_link: false` and `platform`
  (`ios` or `android`; computers leave it out, and the signing message drops
  it when empty so older rosters still verify), binds the phone's grant to the
  key (kept in `mobile_clients.keys.json`, so older builds can still read
  `mobile_clients.json` after a downgrade), and returns
  `identity: {user_key, device_key, chain, roster}`.
- The grant then follows the roster (`follow_roster`, a roster change
  listener): a new preset becomes the grant's permissions, a revoked key loses
  its grant, and a key no longer listed (this computer left the identity) is
  untied but keeps working. Editing a bound phone's permissions under Mobile
  access sets its preset in the roster (custom sets get `409`), and revoking
  it there revokes the key.
- Re-pairing comes back with a new key (a reinstall or new phone makes one).
  When the computer recognizes the phone (same installation, or a repair
  proof), the new grant is provisional and its key is bound to that grant only;
  `POST /mobile/client/pairing/confirm` retires the predecessor grants
  (`PairingStore.confirm_retiring`) and revokes their phone keys in the roster
  (`retire_phone_keys`). When it can't, Mobile access asks on a phone paired
  within the last hour whether it replaces an older phone, and revokes the one
  picked through the usual revoke route.
- A phone paired before it had a key calls `POST /mobile/client/identity/join`
  with its credential and a proof over `join:<device_id>:<key>`. The request
  waits in memory for 10 minutes; the computer lists it at
  `GET /mobile/identity/requests` and approves with
  `POST /mobile/identity/requests/{device_id}/decide` after `verify_user`.
  A declined phone is refused until the computer restarts; an unanswered
  request expires, and the phone asks again at most once a day.
- `GET /mobile/client/identity` gives the phone `joined` with its roster and
  chain, `pending`, `declined`, `none`, or `unavailable` (no identity here).
  The roster is always version 1: the version 1 copy of a version 2 roster.
- A phone in the roster announces its ML-DSA-65 key once to each computer with
  `POST /mobile/client/identity/pq-key` (`{"pq": announcement}`, the same
  announcement computers make; vectors in
  `packages/mobile-contract/phone-pq-key-vectors.json`). Android does this on
  every version, iPhones from iOS 26. The computer keeps it and passes it on
  with the roster; in a version 2 roster a computer that may link signs the
  phone in again with a hybrid link (`store.sign_in_pq_members`, also run
  when roster sync brings a new announcement). Linking a device again, as
  re-pairing does, reuses the key it announced before.
- `/mobile/capabilities` lists `identity: 1` and `pq_key: 1`.

### Version 2 rosters

Version 2 rosters (spec §11.7 in `suzent/identity`, verified by
`suzent_identity.verify_any_roster`) add ML-DSA-65 next to every Ed25519
signature. The body gains `user_pq_key`, each chain link gains
`subject_pq_key` and `pq_sig`, and the roster carries `pq_sig`; both
signatures cover `"suzent-roster-v2"` and the canonical body.

- Each device's ML-DSA key comes from its device key seed
  (`derive_secret("suzent-device-ml-dsa-65-v1")`), and the user's from the
  phrase seed, so nothing new is stored.
- A device proves its ML-DSA key with an announcement
  (`store.pq_announcement`): the key plus Ed25519 and ML-DSA signatures over
  `"suzent-device-pq-key-v1"`, the device key and the ML-DSA key. Devices keep
  what they hear in `identity.pq-keys.json`.
- `store.upgrade(phrase)` relinks every device one hop from the user key,
  bumps the version and signs with both user keys. A device with no announced
  ML-DSA key stays as a classical-only member (allowed until 2028, never
  `can_link`); `UpgradeBlocked` stops the upgrade while a device that links
  has not announced one.
- Every version 2 roster is saved with a version 1 copy of the same version
  (`identity.v1.json`, `store.compat_roster`), signed with Ed25519 only, for
  devices and phones that read only version 1. Once a device holds version 2
  it ignores version 1 rosters.
- In a version 2 roster `link` makes a hybrid link when the new device sent
  its announcement (the pairing offer's `pq` field), and a classical-only
  member that may not link otherwise.
- A new identity (`POST /identity` without a phrase, `suzent identity
  create`) starts as version 2. A restore from the phrase stays version 1,
  because a fresh version 2 roster would replace the device lists that other
  devices still hold; the user upgrades it afterwards.
- `POST /identity/upgrade` (`{phrase}`, local desktop app only, like every
  other change) calls `store.upgrade`. It answers 409 with
  `{code: "blocked", devices}` on `UpgradeBlocked` and 400 for wrong words.
  `suzent identity upgrade` does the same from the command line.
- `GET /identity` adds `post_quantum`, `upgrade` (version 1 only:
  `blocked`, linking devices without an announced key, and `classical`, the
  ones that will stay classical-only) and `classical_only` per device. Its
  `fingerprint` is the first 16 hex characters of `hybrid_id` for version 2;
  `legacy_fingerprint` (the version 1 fingerprint) is set only while some
  device has no ML-DSA key, and never after 2028-01-01.
- The identity page shows an upgrade card (`PostQuantumCard.tsx`) that takes
  the 24 words once, the old fingerprint in small text under the new one, and
  a "Classic only" badge on such devices in My devices.

## Joining enoxian's identity

When enoxian on this computer already has an identity and Suzent has none,
the identity page offers to join it (`EnoxianJoinOffer.tsx`) instead of
creating a second one. `suzent.identity.enoxian_local` talks to the enoxian
daemon's loopback API (`ENOXIAN_API`, default `http://127.0.0.1:36521`) with
the token in `~/.enoxian/api.token` (or `$ENOXIAN_HOME`). That token already
lets any program of this user act as the daemon, as does the device seed next
to it, so holding it is what shows the request comes from this computer.

1. `GET /identity/enoxian` asks enoxian's `GET /api/identity` and returns the
   identity's name, user key fingerprint, device count, and why enoxian may
   not add devices, if it may not (it is not in its roster with `can_link`,
   or the identity is version 2).
2. The user confirms with `verifyUser`. `POST /identity/enoxian/join` takes a
   fresh device key, as joining by code does, and posts
   `{device_pubkey_hex, label, proof}` to enoxian's
   `POST /api/identity/local-join`, `proof` signing
   `framed("suzent-local-join-request-v1", device key bytes)`.
3. enoxian extends its chain to the key, signs it into its roster as a `full`
   device and answers `{status: "joined", handle, user_pubkey_hex,
   attestation_chain, roster}`, the roster with `sync_key` when enoxian has
   one. Suzent checks the roster's user key, that it lists this device and
   the chain, then adopts it (`store.accept`). A roster without `sync_key`
   gains one at the next change made here.

enoxian then finds itself listed in Suzent's roster, so its local-attest
requests are answered without asking the user.

## Agent certificates

A program on one of the user's computers that keeps its own key, such as
enoxian's daemon, is not a device and never enters the roster. A `full`
device signs it a short-lived certificate instead (spec §6,
`suzent.identity.certs`): `{body, sig}` with `v`, `id`, `user_key`, `issuer`,
`subject`, `name`, `scopes`, `audience`, `not_before` and `expires_at`, signed
over `framed("suzent-agent-cert-v1", canonical JSON of the body)`. A
certificate holds while its issuer is a `full` device in the roster and the
time is within its window, give or take 300 seconds. It is not part of any
chain and grants nothing on its own: a verifier reads its scopes.

`IdentityStore.public_roster()` gives the roster without `sync_key`, signed by
this device (spec §4.3), so others can check a certificate's issuer; for a
version 2 identity it is the version 1 copy. How enoxian gets its
certificate is in [enoxian joining the identity](enoxian-link.md).

## Keeping the roster in sync

`suzent.identity.sync.RosterSync` keeps every device's roster current. It
pushes as soon as the local roster changes (`store.on_change`), and pulls at
start and every 300 seconds. Peers are the Suzents `discover_all` finds on the
LAN and Tailscale.

Before sending anything, a device asks the peer to prove who it is:
`GET /identity/device?nonce=…` returns the peer's device key and a signature
over `"suzent-roster-hello-v1"` and the nonce. The roster goes only to devices
listed in our own roster. `POST /identity/roster` takes a signed roster
(at most 256 KiB), runs `store.receive` on it, and answers with the server's
own roster, so one exchange updates both sides. The auth boundary exempts
these routes, because the roster is signed and the challenge proves membership.

The hello also returns `roster_swap: 2` from devices that know version 2
rosters. Those swap an envelope at `POST /identity/roster/v2`:
`{"roster", "copy", "pq_keys"}`, the roster, its version 1 copy when it is
version 2, and the announcements of devices whose ML-DSA key the roster does
not hold yet. The answer is the same envelope plus `status`. A device only
keeps announcements for devices in its own roster. Older devices still get
`POST /identity/roster`, which now answers with the version 1 copy.

Devices that never share a network use a box on the user's relay
(`RelayBox`, suzent-relay 1.5 or later, `GET/PUT /roster/<id>` with the relay
key). Each roster carries `sync_key`, 32 random bytes made with the identity
(and added by the next change to a roster that lacks it). The box id is
HKDF-SHA256 of it with info `suzent-roster-box-v1/id`, and the box holds the
signed roster sealed with ChaCha20-Poly1305 under info
`suzent-roster-box-v1/seal`, with the id as associated data. On every sync a
device reads the box, runs `store.receive` on it, and writes its own roster
back unless the box already says the same. A second box, with info
`suzent-roster-box-v2/…`, holds the version 2 envelope; the first keeps the
version 1 copy for older devices. `sync_key` is never shown by
`GET /identity`; it travels only inside rosters, so a removed device still
knows it and could read the list, but cannot change it. A roster without
`sync_key` leaves the field out of what it signs, so rosters signed before it
existed still verify. Devices meet only if they use the same relay.

`store.receive` checks the roster on its own and refuses another user's
roster. It uses a roster only when the signer may change the roster according
to our own copy (the user key or a device with `can_link`), so a restricted
device cannot raise its own preset by signing a roster that says so. A signer
our copy does not list at all is also heard when the user key itself vouched
for it and its chain holds (`roster.vouched_newcomer`, spec §4.4): a device
set up with the 24 words, for example an enoxian device from before rosters
that added itself. A device that another device linked is not heard until a
device our copy trusts lists it, because the preset in its own roster is its
own word. Its roster is never adopted as it is: this device merges it and signs
the result, or keeps its own if it may not link. A
roster that removes this device is adopted whatever else changed. When a
device that may link adopts a roster signed by someone else, it signs the
same body again itself, so devices that have not yet heard of the original
signer still accept it. Otherwise:

- `same`: the content matches ours.
- `adopted`: theirs already includes everything we have and passes the usual
  checks against ours, so we take it as is.
- `merged`: both sides changed. The merge (`roster.merge_bodies`) takes the
  union of devices and of revocations, drops revoked devices and any device
  whose chain now passes through a revoked key, keeps the later-issued entry
  where both list a device (and the later profile), and gets version
  max + 1. This device signs it if it may link.
- `kept`: ours already includes theirs, the signer is not one we trust, or
  this device may not link and so waits for a device that can. The route
  still answers with our roster, which is how a removed device learns it was
  removed.

When a received roster no longer lists this device, `identity.json` moves to
`identity.removed.json` and `GET /identity` reports `"removed": true`. The
identity page then shows a notice until the user dismisses it
(`POST /identity/removed/dismiss`, local only) or joins again.

## Rejoining after a restore

A restore (`POST /identity` with a phrase, the security key restore, or the
CLI) starts a roster with only this computer and a new `sync_key`, so the
devices that still hold the old roster never meet it. `suzent.identity.rejoin`
brings them together through what both sides know without a secret: the user
public key.

- The restored computer keeps `identity.rejoin.json` (one-time X25519 and
  ML-KEM-768 keys, 90 days). Its request is its public roster (no
  `sync_key`), the two public keys signed by its device key over
  `"suzent-rejoin-request-v1"`, and its ML-DSA announcement. It serves the
  request at `GET /identity/rejoin` and writes it to a relay box whose id and
  seal come from HKDF over the user key (`suzent-rejoin-box-v1/request`).
- Each roster sync, the other devices read that box and ask every LAN or
  Tailscale peer at `GET /identity/rejoin`. `check_request` takes a request
  only for the same user key, from a device the user key vouched for directly
  (`vouched_newcomer`: chain of one link, `can_link`, not listed, not
  revoked), with a valid signature over the one-time keys. Settings → Devices
  lists it (`GET/POST /identity/rejoin/requests`, local only).
- When the user agrees there (`verify_user`), that device links the computer
  as a full member and seals `roster_envelope` to the one-time keys (X25519 and
  ML-KEM combined, HKDF `suzent-rejoin-v1/answer`). It posts the answer to
  `POST /identity/rejoin/answer` on the LAN and to the relay box
  `answer/<device key>`, again at each sync for 7 days.
- The restored computer keeps an answer that opens and lists it as an offer.
  The identity page shows who answered and the devices it would sync with,
  and only when the user agrees there (`POST /identity/rejoin/offer`) does
  `store.rejoin` replace its own roster. The second confirmation is what keeps
  a lost device that still holds a valid chain from capturing a restored
  computer: the user sees which device answered.

Leaving the identity drops the request. Both auth-exempt routes act only on
sealed or signed data.

## Passing API keys between computers

API keys never go into the memory vault or any Git history; this is the only
way they move. Only `full` devices in the roster send or receive them.

### The ledger

`identity/key_ledger.py` keeps `config/identity-keys.json`, per computer: for
every provider secret name (`shareable_key_names()`: each provider's `env_keys`
and `secret` fields) a version `v`, the device key `by` that made it, whether
it is a deletion, an HMAC digest of the value under a local salt (never the
value), whether it was `received` from another computer, and `local_only`.

- `refresh` notices edits made here by comparing digests, so nothing that
  saves a key needs to report it. A changed or new value gets
  `v = max(v + 1, now in ms)` (a hybrid clock: later edits win across
  computers, and a slow clock still moves forward); a removed one becomes a
  tombstone, kept 90 days. Keys found the first time get `v = 0`.
- `wins(v, by, entry)`: higher `v` wins; on a tie, the larger `by`, except
  that `v = 0` never replaces anything. So two computers that held different
  keys before the ledger keep their own until the user edits one.
- `manifest()` is `{name: [v, by, deleted, local_only]}`; `newer_than(manifest)`
  are the records `{name: {v, by, value}}` (value `None` for a deletion, sent
  only to a computer that still lists the key) that beat it; `apply(records)`
  takes in those that beat the local entry and returns the changes.
- A `local_only` key is never sent or replaced. Turning it off resets the entry
  to version 0, so it rejoins without overriding anything.
- `forget_received` deletes, here only, the keys that came from another
  computer and were not changed here since.

### Directly, after a roster swap

`RosterSync`'s `after_swap` hook runs `exchange_keys`:

1. The asker refreshes its ledger and sends `POST /identity/keys` with its
   device key, a fresh X25519 public key, its `manifest` and an Ed25519
   signature over `"suzent-key-share-request-v2"`, the ephemeral key and the
   canonical JSON of the manifest.
2. The answerer checks the signature and that both sides are `full`, makes its
   own X25519 key, derives a ChaCha20-Poly1305 key with HKDF-SHA256 (info binds
   both ephemeral keys), and seals `newer_than(manifest)` with both device keys
   as associated data. It signs `"suzent-key-share-reply-v2"`, both ephemeral
   keys and the hash of the nonce and ciphertext.
3. The asker checks the reply came from the device it swapped with, decrypts
   and `apply`s.

The auth boundary exempts the route like the roster routes: an answer is
useful only to the device that holds the request's ephemeral key.

### Through the relay

After the roster box, `RosterSync`'s `after_sync` hook runs
`exchange_through_relay`. It uses a second box on the relay's `/roster/<id>`
store (no relay change), at an id derived from the roster's `sync_key` with
`"suzent-key-box-v1/id"` and sealed with a key derived with
`"suzent-key-box-v1/seal"`. The box holds:

- `devices`: per device, an X25519 public key derived from its device key
  (`DeviceIdentity.derive_secret("suzent-key-box-v1/enc")`), its manifest and
  a device-key signature over `"suzent-key-box-device-v1"`, the device key,
  the X25519 key and the manifest. Entries of devices that are not `full` in
  the reader's roster, or with a bad signature, are dropped.
- `offers[recipient][sender]`: `newer_than(recipient's manifest)`, sealed with
  an ephemeral X25519 key against the recipient's box key (HKDF info binds
  both device keys and both X25519 keys, associated data both device keys),
  plus `covers` (`[name, v, by, deleted]` of each record, in the clear) and a
  sender signature over `"suzent-key-box-offer-v1"`, both device keys, the
  ephemeral key, nonce, ciphertext hash and `covers`.

Each round a device opens the offers addressed to it (checking signature and
that the plaintext matches `covers`), applies them and removes them, writes its
own entry, and leaves an offer for every device whose manifest is behind,
keeping an existing one when its `covers` are unchanged. It writes the box only
when something changed. Concurrent writers can drop each other's changes; the
next round puts them back. Versions make a replayed offer harmless, and phones
in the roster, which can open the box, find manifests and offers they cannot
decrypt. Recipient keys are long-lived here, so unlike the direct path a later
leak of a device key exposes the offers still in the box.

### Post-quantum key exchange

API keys stay valuable for years, so ciphertext recorded today must not open
once a large quantum computer can break X25519 (identity spec §11.8). Both
paths, and the access tokens below, add ML-KEM-768 (`suzent.identity.hybrid`)
and derive the ChaCha20-Poly1305 key from both shared secrets: HKDF over the
ML-KEM secret followed by the X25519 secret, with the ML-KEM ciphertext hash
in the info.

- Direct: the request also carries `kem` (a fresh ML-KEM encapsulation key)
  and `kem_sig` over `"suzent-key-share-request-v3"`, the X25519 key, `kem`
  and the manifest. The answer adds `kem_ct` and signs
  `"suzent-key-share-reply-v3"` over both X25519 keys and the hashes of
  `kem_ct` and of the nonce and ciphertext.
- Relay box: each entry also publishes `kem`, an ML-KEM key from the 64-byte
  seed `derive_secret("suzent-key-box-v2/kem-1") ||
  derive_secret("suzent-key-box-v2/kem-2")`, with `kem_sig` over
  `"suzent-key-box-device-v2"`. Offers to such an entry add `kem_ct` and are
  signed over `"suzent-key-box-offer-v2"`.

A computer on an older version sends no `kem`, keeps checking only `sig`, and
gets the X25519-only exchange. Every hybrid signature covers `kem_ct`, so a
hybrid answer cannot be cut down to X25519 alone; an older-style answer only
comes from an older computer, because its signature binds the asker's fresh
key. An active attacker on the path could still remove `kem` from a request
so that a newer computer answers with X25519 alone; version 2 (ML-DSA-65)
rosters have shipped, and closing this downgrade completely requires pinning
each device's ML-KEM key in the roster and retiring the v1 X25519-only fallback.

### Telling the user

Changes and deletions from another computer go to the Mailbox
(`source_kind="identity"`); filling in a missing key is logged only.
`GET /identity/keys/status` lists the keys stored here, where each came from
and `local_only`; `POST /identity/keys/local` sets it. `POST /identity/leave`
with `forget_keys` also runs `forget_received`. `DELETE /identity/devices/{key}`
reports `api_keys_at_risk`, the shared keys a removed `full` device may hold,
so the page can tell the user to replace them at the provider.

## Access between computers

Computers in the same identity control each other without a separate pairing
(`suzent.identity.peer_access`). After each roster swap, the asking computer
sends `POST /identity/access` with a fresh X25519 key, the time, and an Ed25519
signature with its device key over `"suzent-peer-access-request-v1"` followed
by that key, the target's device key and the time. The target answers only a
computer (no `platform`) its roster lists, within five minutes of the stated
time, with an access token sealed to that key (X25519 + HKDF + ChaCha20-Poly1305,
as for API keys) and signed by its own device key. Like the API key exchange it
is hybrid with ML-KEM-768 when the request carries `kem` (domains
`"suzent-peer-access-request-v2"` and `"suzent-peer-access-reply-v2"`; see
[Post-quantum key exchange](#post-quantum-key-exchange)).

The token is an ordinary peer grant in `node_devices.json`, marked with
`node_identity = "identity:<device key>"`, and its scope follows the asking
computer's preset: `full` gets `full` (host access, the same as a loopback
caller), `chat` gets `chat` (agent only), `read` gets `read` (capability list). The asking computer
keeps it as a peer in `node_peers.json` under the same mark, so the peer
features (trigger, invoke, files, the Agent tools) work unchanged. A roster
listener revokes tokens of computers no longer listed, rescopes the rest, and
drops peers that left (`follow_roster`).

### Using another computer

The app switches to another of the user's computers by sending every request
to `/computers/<peer_id>/<path>` on its own backend (`proxy_own_computer`).
That route forwards only to peers carrying the `identity:` mark, swaps the
caller's credentials (`Authorization`, `Cookie`, a `token` query parameter) for
the peer's access token, goes direct or through the relay with `peer_client`,
and streams the answer back. The frontend keeps the chosen peer in
`sessionStorage["suzent-computer"]` and adds the prefix in `getApiBase()`;
health checks and local hardware websockets keep using `getLocalApiBase()`.
The other computer only accepts it with a `full` token, so only a computer the
roster gives Full control can switch.

A phone switches the same way through the computer it paired with. That
computer lists the peers it can pass the phone on to at `GET /api/v1/computers`
and forwards `/api/v1/computers/<peer_id>/<path>` to `/api/v1/<path>` on the
peer (`suzent.mobile.computers`, sharing `forward_to_computer` with the desktop
route). It does so only for a phone with the full preset that is in the roster,
and only when the roster gives the forwarding computer Full control. It adds
`X-Suzent-For-Phone`: the phone's grant (permissions without chat ids) as
base64url JSON. The other computer honors that header only with a `full` token
and not from its mobile gateway, and then answers as it would answer a phone
with that grant (`Principal.passed_on`): phone-shaped responses, no host-only
operations, and nothing written to its own phone store. Revoking the phone on
the paired computer ends its open streams there. Voice and push alerts stay on
the paired computer; the apps hide voice while another computer is shown.

### Through the relay

Computers that never share a network meet on the relay. Each computer opens a
third relay channel, `peers`, served only through the end-to-end tunnel
(`E2EEndpoint`), where the auth boundary checks each request's access token as
it would on the same network, and writes how to reach it (relay
URL, channel token, static P-256 key) into the identity's **contacts box**: one
relay box (the same `/roster/<id>` store) at an id derived from the roster's
`sync_key` with `"suzent-contacts-box-v1/id"`, sealed with a key derived with
`"suzent-contacts-box-v1/seal"`. Each entry is signed by its computer's device
key; readers keep only entries from computers their roster lists, and writers
drop entries of computers no longer listed.

A computer that finds another's contact asks it for access through that
channel and stores the contact on the peer record. `suzent.relay.peer_client`
plays the phone's part of the tunnel as an httpx transport, so every peer call
tries the direct address first and falls back to the relay when it cannot
connect. Sending files to a peer still needs the direct route, because the
receiving computer downloads them from the sender.

## Relay key binding

The relay's end-to-end encryption uses a P-256 key (`relay_identity.pem`),
because phone secure hardware supports P-256 and not Ed25519. The device key
adopts it by signing `"suzent-comms-key-binding-v1"`, then the 65-byte
uncompressed point prefixed by its length as a big-endian u32. A peer that trusts
the device key can therefore trust the relay key without a separate pairing.
