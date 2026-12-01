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

## Relay key binding

The relay's end-to-end encryption uses a P-256 key (`relay_identity.pem`),
because phone secure hardware supports P-256 and not Ed25519. The device key
adopts it by signing `"suzent-comms-key-binding-v1"`, then the 65-byte
uncompressed point prefixed by its length as a big-endian u32. A peer that trusts
the device key can therefore trust the relay key without a separate pairing.
