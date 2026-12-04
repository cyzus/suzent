---
slug: an-identity-you-own
title: "One Identity for All Your Devices, and No Account Anywhere"
description: "Suzent now has a single identity that ties your computers and phones together. It is a key you hold, not an account on a server: a recovery phrase you write down once, devices that vouch for each other, and a signed device list that syncs over your own network or your own relay."
authors: [suzent]
tags: [sovereignty, identity, security, devices, relay]
date: 2026-12-04T12:00:00
---

Every app that spans more than one device eventually asks you to sign in. The
sign-in is what lets your phone find your laptop, what lets a new computer pick
up your settings, and what lets you revoke a lost device. It is also the moment
the app's company becomes the owner of the thing that ties your devices
together. They can reset it, suspend it, read who your devices are, and decide
one day that the free tier is over.

Suzent now has an identity that does all of the useful parts and none of that.
Your computers and phones belong to **you**, proven by keys that live on those
devices, with a root that only you hold. There is no Suzent account to create,
no server that knows your devices, and nothing we could switch off.

<!-- truncate -->

## Why an agent needs an identity at all

Until now, every link in Suzent was its own little pairing. A phone scanned a
QR code and got a token. One computer that wanted to drive another asked for a
grant and waited for approval. API keys had to be typed into each computer by
hand. Removing a device meant finding every place it had been paired and
cleaning up each one.

That works with one computer and one phone. It stops working once your agent
lives across a desktop, a laptop, a phone and a box under the desk. What you
want is the thing an account normally gives you: **these are my devices, they
trust each other, and I can add or remove one in a single place.**

So we built that, without the account.

## What your identity is

<img src="/img/identity-keys.svg" width="880" height="400" alt="A 24-word recovery phrase gives your user key. The user key vouches for your first device, and each device can vouch for the next. A signed device list names every device, its access level, and the devices that were removed." />

There are three pieces.

**A recovery phrase.** When you create your identity in **Settings →
Identity**, Suzent shows you 24 words. They are the root of everything: your
user key is derived from them. Suzent shows them **exactly once** and keeps no
copy at all, not on disk, not in the keychain, not on any server. Your written
copy is the only one. The page asks you to type a few words back, so you know
the copy is right before you close it.

**A key for every device.** Each computer and phone makes its own device key
and keeps the private half in the operating system's secure storage (the
keychain on a Mac, the Windows credential store, the phone's secure keystore).
It never leaves that device. Your user key vouches for your first device, and
from then on a device you trust vouches for the next one. A device belongs to
you when a short chain of those signatures leads back to your user key.

**A signed device list.** Suzent keeps a list of your devices: each one's name,
what it may do (**Full control**, **Chat** or **Read only**), and which devices
were removed. Every change to the list is signed by a device that is allowed to
make it, and every device checks the signatures before it accepts a new
version. A device that only has Chat access cannot sign itself up to Full
control, and a removal can never be quietly undone.

Your identity also has a face: a small celestial drawing, a ringed planet or a
comet or an eclipse, generated from your user key. Nobody picks it, and no two
identities share one. On the identity page your devices orbit it as moons.

<IdentityStarChartDemo />

## Adding a device

Adding a device is where an account usually earns its keep, because the new
device has to be told who you are. Here, one of your existing devices does the
telling, and you confirm it on both screens. There are three ways, depending
on where the new device is.

<img src="/img/identity-pairing.svg" width="880" height="380" alt="Three ways to add a device. On the same network, pick the new computer by name and compare a 6-digit number. On another network, type 4 words and the two computers meet on your relay. A phone scans a QR code. In every case the existing device confirms with Touch ID or Windows Hello and signs the newcomer into your device list." />

**A computer next to you.** On the new computer, open **Settings → Identity →
Join from another device**. On a computer that already has your identity, open
**Settings → Devices → Add device**. The new computer shows up by name, like
AirDrop, with a 6-digit number beside it. Pick the one whose number matches
the new computer's screen, and confirm with Touch ID or Windows Hello. The new
computer asks you to agree as well, since joining lets your other computers
control it.

**A computer somewhere else.** If the two computers are not on the same
network, **Add device** also shows four short words. Type them on the new
computer. The two find each other on your network, over Tailscale, or through
your [relay](https://suzent.com/docs/features/relay), and you compare the same
6-digit number before anything is signed.

**A phone.** Phones still scan the QR code from **Settings → Devices → Mobile
access**. The phone makes its own key, and when you approve it, it joins your
device list with the access you chose. Phones can use your computers, but they
never add other devices.

The 6-digit number is the part that does the real work. The two devices agree
on a secret with a key exchange, and the number is derived from that secret.
Anyone who tried to sit in the middle, including a relay, would end up with a
different secret and so a different number, and you would see that the two
screens disagree. On the same network, where anyone nearby can see who is
waiting, the new computer also commits to its key before it sees the other
side's, so an attacker gets exactly one guess in a million.

Nothing secret crosses the wire. Not the phrase, not a private key. The
existing device signs the new key into your list and sends back the signed
list, and the new device checks every signature before it accepts it.

## Keeping every device in step

<img src="/img/identity-sync.svg" width="880" height="360" alt="Your devices pass the signed device list to each other directly when they share a network. Devices that never meet leave it in a sealed box on your own relay. The relay stores bytes it cannot read and cannot forge." />

When you change your device list, the device you changed it on sends the new
version to the others straight away if they share a network, and every device
checks again every few minutes.

Devices that never share a network, say a desktop at home and a laptop at the
office, meet through your relay. The relay holds one small box per identity,
sealed with a key that only your devices know. The relay can store the box and
hand it back, and that is all: it cannot read the list, and because every
version is signed, it cannot forge one either.

If two devices change the list at the same time, the next sync merges both:
every device either side added stays, every removal wins, and for a device both
sides edited, the later edit counts. A device that was removed finds out at its
next sync and shows that it is no longer part of your identity.

## What it unlocks

The identity is not a feature you use much on its own. It is what the rest of
Suzent now stands on.

- **Your computers trust each other.** Computers in your identity get access to
  one another automatically, with the level you gave them. There is no second
  pairing step. Change a computer's level and every computer follows it at the
  next sync. Remove it and its access ends there.
- **Switch the whole app to another computer.** Click your name at the bottom
  of the sidebar and pick another computer: its projects, chats, memory and
  settings, as if you were sitting at it. It works on your network and through
  your relay, and it needs Full control.
- **API keys follow you.** Add a model provider's key on one computer, and your
  other Full-control computers receive it, encrypted from one device to the
  other. Keys never go into your memory vault or any Git history. The latest
  change wins, and any key can be kept on one computer only.
- **A new computer is ready at once.** Your memory, skills and settings travel
  in your memory vault, through your own Git remote or cloud folder. Add the
  identity and the keys on top, and a freshly added computer knows what the
  others know.

## What "sovereign" means here

Suzent's promise is that the agent is yours: memory in plain files you own,
models you choose, a runtime on your hardware, and a relay you deploy yourself.
An identity held by a server would have broken that promise at its root,
because whoever holds the root decides which devices are yours.

So there is no root but yours:

- **No account.** There is nothing to sign up for and nothing to sign in to.
  Your identity is a key, and it exists on your devices and on your piece of
  paper.
- **No server that knows your devices.** On your own network, devices talk to
  each other directly. Elsewhere, they meet on a relay you run, which carries
  sealed boxes it cannot open.
- **Nobody can lock you out or let someone else in.** We cannot reset your
  identity, recover it, or add a device to it. Neither can your relay's host.

That last point cuts both ways, and it is worth being plain about it. If you
lose every one of your devices **and** your written phrase, your identity is
gone, and nobody can get it back for you, including us. As long as you still
have one computer with Full control, you can add new devices from it (a phone
or a computer with less access cannot). As long as you have the phrase,
you can restore your identity on a fresh computer with **I already have a
recovery phrase**. Write it down.

The identity format is shared with [enoxian](https://github.com/suzent/enoxian),
a peer-to-peer project with the same view of who should hold the keys. The same
24 words give the same identity in both, and each checks the other's
signatures, so your identity is not even tied to Suzent.

## Getting started

1. Update to Suzent desktop 0.30 and, for your phone, mobile app 0.12.
2. Open **Settings → Identity** and choose **Create my identity**. Write the 24
   words down on paper, in order, and type back the ones it asks for.
3. On each of your other computers, open **Settings → Identity → Join from
   another device**, then add it from **Settings → Devices → Add device** on a
   computer that already has your identity.
4. Pair your phone from **Settings → Devices → Mobile access**. A phone you
   paired earlier asks to join by itself; approve it there.
5. If your devices are not always on the same network, set up
   [your own relay](https://suzent.com/docs/features/relay) so they can still
   find each other.

Your devices, your keys, your list. Nobody else in the middle.

---

[Devices docs](https://suzent.com/docs/features/nodes) ·
[Relay docs](https://suzent.com/docs/features/relay) ·
[suzent-relay](https://github.com/cyzus/suzent-relay) ·
[Source](https://github.com/cyzus/suzent) (Apache-2.0)
