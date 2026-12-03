---
sidebar_position: 9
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
| Your own skills | Inside the vault, in its hidden `.suzent/skills/` folder |
| Settings: chosen model, model roles, tools, thinking, memory settings, providers you added | Inside the vault, in its hidden `.suzent/config/` folder |
| API keys | Sent directly from one of your computers to another, encrypted |
| Which skills are on, folder paths, mounted folders, voice settings | Stay on each computer |
| Chats, the device key, paired phones | Stay on each computer |

## Set it up

1. **Share the vault.** Follow
   [Syncing with a Git repository](memory/README.md#syncing-with-a-git-repository),
   or keep the vault in a synced folder such as OneDrive or iCloud Drive. Your
   skills and settings move into the vault the next time Suzent starts, and
   travel with it from then on.
2. **Add the computers to your identity.** In **Settings → Devices**, choose
   **Add device** on a computer you already use and follow the steps on the new
   one. See [Devices](nodes.md).

That's all. When two of your computers can reach each other, on the same
network or over Tailscale, the one that is missing an API key gets it from the
other.

## How API keys travel

API keys never go into the vault or any Git history, so a repository that
leaks, or GitHub itself, never sees them. Instead:

- Your computers check in with each other every few minutes when they can
  reach each other.
- A computer that lacks a provider's key asks the other for it. The answer is
  encrypted for that one request and signed with the sending computer's device
  key, so only your own computers can read it.
- Only computers in your identity with **Full control** receive keys.
- A computer only fills in keys it doesn't have. A key you set on it yourself
  is never replaced, and removing a key on one computer doesn't remove it on
  the others.

Until the key arrives, a computer whose synced settings name a model it can't
use starts new chats with a model it can, and says which key is missing.

## Moving from the old GitHub sync

Earlier versions synced settings, skills and memory through a separate
`suzent-brain` repository under **Settings → Data & Sync**. That sync is
retired: everything it carried now travels with the vault. Your settings,
skills and memory stay on the computer, and the vault's sync card says so the
first time. Connect the vault to a Git repository (Suzent suggests a new
private `suzent-vault` repository) to keep syncing. The old repository is left
as it was; delete it on GitHub when you no longer need it.
