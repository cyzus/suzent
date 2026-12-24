---
sidebar_position: 9
title: Identity
description: One cryptographic identity across all your computers and phones — no cloud account, backed by a 24-word recovery phrase and a signed device list.
---

# Identity

**Sovereign authority.** Your identity belongs to you, not to a cloud account or
a server. Instead of signing in to a Suzent service, you create one
cryptographic identity and let your computers and phones vouch for each other
with their own keys. See [what makes an agent sovereign](https://suzent.com/sovereign).

With a Suzent identity:

- Each device generates its own private key and keeps it in your system keyring.
- Your devices share a signed device list (roster) that records who belongs to
  your identity and what each device may do.
- You back it up offline with a **24-word recovery phrase** that is
  interoperable with [enoxian](https://github.com/suzent/enoxian)—the same 24
  words give the same identity in both.
- Your computers can trust each other automatically, switch between one another
  in the sidebar, and share API keys end-to-end without storing them in your
  memory vault.

## Create or restore your identity

Identity changes can only be made from the desktop app on your computer (paired
phones and the web UI can view your identity, not change it).

### Start a new identity

The setup guide offers this on a new installation. To do it later:

1. Open **Settings → Identity**.
2. Enter **Your name** (how your devices display you) and a name for **This
   device** (for example, `Laptop`).
3. Click **Create my identity**.
4. **Write down your 24-word recovery phrase** in order and keep it offline.
   Suzent shows the phrase only once and never stores it—anyone with these words
   can add devices as you. You can click **Copy all words** to paste into a
   password manager (the clipboard clears automatically after 30 seconds).
5. Click **I wrote them down**, then enter the three words Suzent asks for to
   confirm your backup.

### Restore an existing identity

If you already have a 24-word recovery phrase from another Suzent or from
enoxian:

1. Open **Settings → Identity** and click **I already have a recovery phrase**.
2. Enter **Your name**, **This device**, and your 24 words separated by spaces.
3. Click **Use this identity**.

Restoring from the phrase starts a fresh device list with this computer as its
first member. If you already have another computer running Suzent with your
identity, [add this computer from it](#add-another-computer) instead so it joins
your existing device list.

### Back to your other devices after a restore

If other devices still use your identity when you restore (with the phrase or a
security key), they offer to take the restored computer back:

1. Keep Suzent open on the restored computer. **Settings → Identity** shows
   **Back to your other devices** while it looks for them.
2. On one of your other devices, on the same network or with the
   [relay](./relay.md) on, open **Settings → Devices**. The restored computer
   appears there; click **Take back** and confirm.
3. On the restored computer, check which device answered and which devices
   you will sync with, then click **Join**.

Both sides have to agree. If the device that answered is one you lost, click
**Don't join** and remove it from another device first.

### Profile and what Suzent knows about you

Once your identity is set up, **Settings → Identity** shows your star chart
(your avatar, display name, fingerprint, and linked devices):

- Click **Change name** to update the display name shown across your devices.
- Below the star chart, **What Suzent knows about you** shows and edits
  `user.md` from your memory vault, which Suzent reads in every chat.

### Upgrade to post-quantum signatures

New identities are protected against future quantum computers from the start.
An identity created with an older version, or restored from its phrase, shows
a **Post-quantum signatures** card on **Settings → Identity**:

1. Update Suzent on your other computers first and open it on each, so every
   device can take part. The card names any computer that still needs this.
2. Click **Upgrade**, enter your 24 words once, and confirm.

Your fingerprint changes. For a while the old one is shown in small text under
the new one, so you can still match it on devices you set up before. Phones
that can't use the new signatures yet (iPhones before iOS 26) keep working and
show a **Classic only** badge in My devices; they can't add other
devices.

## Add another computer

Any computer in your identity with **Full control** can add another computer.
Nothing secret travels during pairing: neither your recovery phrase nor either
computer's private key leaves its machine.

Before pairing on your home network, make sure **Settings → Mesh → Network
access** is turned on for the existing computer. To pair computers on different
networks, set up your [relay](./relay.md) on the existing computer first.

### On the same network (nearby discovery)

1. On the new computer, open **Settings → Identity** and click **Join from
   another device**. It announces itself automatically on the local network
   (`_suzent-join._tcp`).
2. On your existing computer, open **Settings → Devices** and click **Add
   device**. The new computer appears under **Computers nearby waiting to
   join** with a 6-digit confirmation number.
3. Choose the access level for the new computer, check that the 6-digit number
   matches on both screens, and pick the computer.
4. Confirm with Touch ID or Windows Hello (where available) on the existing
   computer, then click **Agree** on the new computer to finish.

### With the 4-word pairing code (Tailscale or via relay)

1. On your existing computer, open **Settings → Devices** and click **Add
   device** to get a 4-word pairing code.
2. On the new computer, open **Settings → Identity → Join from another device**,
   click **Use the 4 words instead**, and type the 4 words.
   - On the same network or Tailscale, the computers find each other
     automatically.
   - On different networks, click **Can't find the other device? Type its
     address or your relay's** and paste the [relay](./relay.md) address shown
     on the existing computer (or its direct address).
   - On different networks with no relay, turn on **Use the public pairing
     server** under the words on the existing computer, and **Also look on the
     public pairing server** on the new one. The server
     (relay.enoxian.com) only passes sealed data along, but it sees both
     computers' IP addresses. It's off unless you turn it on.
3. Check that both screens show the same 6-digit confirmation number, then
   click **Numbers match, add it** on the existing computer and confirm.

## Phones and access levels

Phones pair by scanning the QR code under **Settings → Devices → Mobile
access** (see [Mobile app](./mobile.md#your-phone-as-one-of-your-devices)). Any
phone paired with one of the three preset access levels joins your identity's
device list automatically and shows up on all your computers. It can then
connect to your other computers from the app without scanning their QR codes,
with the same access level. A phone with **Custom** per-chat permissions stays
a separate guest.

Under **Settings → Devices → Your devices**, each computer and phone has one of
three access levels:

| Level | What the device can do |
|---|---|
| **Full control** | Everything, including adding or removing devices, switching to your other computers, and (for computers) sharing API keys. |
| **Chat only** | Read conversations and talk to the agent, without changing devices or sharing keys. |
| **Read only** | View conversations or offered capabilities without making changes. |

Raising a device to **Full control** asks for OS verification (Touch ID or
Windows Hello).

### Switch between your computers

Click your name at the bottom-left of the sidebar to open the account menu and
pick another of your computers. The app switches to that computer's chats,
projects, memory, and settings—over the local network or through your relay.
Switching requires **Full control** on the computer you are sitting at. See
[Switch to another computer](./nodes.md#switch-to-another-computer).

## Automatic API-key sharing

Computers in your identity with **Full control** keep your model provider API
keys in sync automatically—directly on the same network or Tailscale, and
through your [relay](./relay.md) when apart—so keys never go into your memory
vault or Git history.

- Keys are encrypted end-to-end with post-quantum hybrid encryption
  (**X25519 + ML-KEM-768**) and signed by the sending computer. Your relay only
  sees sealed data.
- Each computer's device key never leaves that machine, and phones never
  receive API keys.
- Manage shared keys under **Settings → Devices → API keys shared between your
  computers**. Switch on **Only here** for any key that should stay on one
  machine (for example, a work key).

See [How API keys travel](./github-sync.md#how-api-keys-travel) for details.

## Security keys (optional)

With the built-in **Security key** [plugin](./plugins.md#security-key) turned on
(Windows and macOS), a **YubiKey 5** (firmware 5.2.3 or later) can hold your
identity in its OpenPGP signing slot with touch required.

- **Put your identity on a YubiKey:** open **Settings → Identity → Security
  key**, click **Put my identity on it**, and enter your 24-word recovery phrase
  and the YubiKey's OpenPGP admin PIN. Suzent imports the derived key and
  forgets the words. You can load a spare YubiKey too, and your written phrase
  keeps working. If the signing slot already holds another key (such as for Git
  or email), Suzent warns you before replacing it.
- **Restore on a new computer:** on **Settings → Identity**, click **Restore
  with a security key**, enter your YubiKey PIN, click **Use this identity**, and
  touch the YubiKey when it blinks—no recovery phrase needed. Your display name
  comes from the YubiKey (keys written before this was added ask you, or use
  "Me", which you can change later). Your other devices then
  [offer to take the computer back](#back-to-your-other-devices-after-a-restore).

Day-to-day device changes never require plugging in the YubiKey.

## Removing a device or leaving an identity

### Remove a device

Open **Settings → Devices → Your devices**, click **Remove** next to the device,
and confirm with Touch ID or Windows Hello.

- Removal cannot be undone for that device key. Any other device that was added
  by the removed device also loses access.
- Your other devices stop trusting it as soon as the updated device list syncs
  (immediately on the same network, or within a few minutes through a relay).
- If a removed **Full control** computer was lost or stolen, cancel any shared
  API keys at each provider and create new ones; the new keys will sync to your
  remaining computers automatically.

### Leave an identity on this computer

Open **Settings → Identity** and click **Leave this identity**.

- Suzent warns you if this is your only device or the last device that can add
  others (in which case only your recovery phrase or security key can bring the
  identity back).
- If other computers sent API keys to this one, Suzent asks whether to delete
  those received keys too; keys you set locally stay.
- Leaving removes the identity from this computer only. Your other devices keep
  listing it until you remove it there.

## Command line

```bash
suzent identity show                                  # device key, fingerprint, identity, and device list
suzent identity create --name "Alex"                  # create an identity and print the 24-word phrase
suzent identity restore --name "Alex"                 # restore from a 24-word phrase (Suzent or enoxian)
suzent identity rename "Alex Chen"                    # change your display name
suzent identity upgrade                               # upgrade to post-quantum signatures (asks for the phrase)
suzent identity preset <fingerprint> <full|chat|read> # change a device's access level
suzent identity revoke <fingerprint>                  # remove a device (--yes skips confirmation)

suzent identity key check                             # list plugged-in YubiKeys and their status
suzent identity key write                             # write your identity to a YubiKey (--serial, --overwrite)
suzent identity key restore --name "Alex"             # restore on this computer with a YubiKey
```

## See also

- [Mobile app](./mobile.md) — pairing phones and viewing your devices on mobile.
- [Devices & other agents](./nodes.md) — switching computers and running tasks across them.
- [Your own relay](./relay.md) — pairing and syncing across different networks.
- [Sync between computers](./github-sync.md) — syncing your vault, settings, skills, and API keys.
- [Identity architecture](../08-developing/architecture/identity.md) — cryptographic formats, attestation chains, and enoxian compatibility.
