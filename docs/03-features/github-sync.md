---
sidebar_position: 14
title: Sync between computers
description: Carry your agent's memory, skills, settings and API keys to your other computers.
---

# Sync between computers

**Sovereign continuity.** Portability is what lets an agent outlive the
computer it started on. Your agent travels with its memory vault, and its API
keys travel only between your own computers, never through a third party. See
[what makes an agent sovereign](https://suzent.com/sovereign).

## What goes where

| What | How it reaches your other computers |
| --- | --- |
| Memory | The memory vault, through a Git repository or a synced folder |
| Your own skills | Inside the vault, in its `sovereign-brain/skills/` folder |
| Settings: chosen model, model roles, tools, thinking, memory settings, providers you added | Inside the vault, in its `sovereign-brain/config/` folder |
| API keys | Sent directly from one of your computers to another, encrypted |
| Which skills are on, folder paths, mounted folders, voice settings | Stay on each computer |
| Chats, the device key, per-computer phone pairings | Stay on each computer (phones added to your [identity](./identity.md) still appear across your device list) |

## Set it up

1. **Share the vault.** Follow
   "Syncing with a Git repository" in [Memory](memory/README.md),
   or keep the vault in a synced folder such as OneDrive or iCloud Drive. Your
   settings move into the vault the next time Suzent starts, and travel with
   it from then on. Skills in the vault's `sovereign-brain/skills/` folder
   travel too; skills in `~/.suzent/skills/` stay on that computer.
2. **Add the computers to your identity.** In **Settings → Devices**, choose
   **Add device** on a computer you already use and follow the steps on the new
   one. See [Identity](./identity.md) and [Devices](./nodes.md).

That's all. Your computers pass API keys to each other directly when they are
on the same network or Tailscale, and through your [relay](relay.md) when they
are not.

## How API keys travel

API keys never go into the vault or any Git history, so a repository that
leaks, or GitHub itself, never sees them. Instead:

- Your computers check in with each other every few minutes, directly when
  they can reach each other and otherwise through your relay.
- Each computer knows which version of every key it holds. When you add,
  change or delete a key on one computer, the others follow. If you changed it
  on two computers, the latest change wins.
- Keys travel encrypted end-to-end with post-quantum hybrid encryption
  (**X25519 + ML-KEM-768**) so that only the receiving computer can read them,
  and signed by the sending computer, so only your own computers take part.
  Your relay only passes along sealed data. See [Identity](./identity.md#automatic-api-key-sharing).
- Only computers in your identity with **Full control** send or receive keys.
  Phones never do.
- Keys you already had on two computers before this feature stay as they are
  until you change one of them.
- When another computer changes or deletes one of your keys, you get a note in
  the Mailbox.

**Settings → Devices → API keys shared between your computers** shows how
many keys sync; click **Manage** to see each key and where it came from. Switch on **Only here** for a
key this computer should keep to itself, such as a work account's key: it is
neither sent nor replaced.

Until a key arrives, a computer whose synced settings name a model it can't
use starts new chats with a model it can, and says which key is missing.

### Leaving or removing a computer

- **Leave this identity** asks whether to also delete the keys your other
  computers sent to this one. Keys you set on it yourself stay.
- When you remove a computer from **Settings → Devices**, it keeps any keys it
  already received. Suzent tells you how many of your current keys that
  computer was seen holding (none, if it never synced keys). If it was lost or
  stolen, cancel those keys on each
  provider's site and create new ones; the new keys reach your other computers
  by themselves.

## Moving from the old GitHub sync

Earlier versions synced settings, skills and memory through a separate
`suzent-brain` repository under **Settings → Data & Sync**. That sync is
retired: everything it carried now travels with the vault. Your settings,
skills and memory stay on the computer, and the vault's sync card says so the
first time. Connect the vault to a Git repository (Suzent suggests a new
private `suzent-vault` repository) to keep syncing. The old repository is left
as it was; delete it on GitHub when you no longer need it.
