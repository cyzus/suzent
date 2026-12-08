---
sidebar_position: 3
title: Desktop, phone, and browser
description: The ways to run and reach Suzent, from the desktop app to your phone, a browser, or a headless server.
---

# Desktop, phone, and browser

Suzent runs on one computer you own. That computer keeps the agent's memory,
files, and keys; every other way of reaching it is a window onto that same
agent. If you run Suzent on more than one computer under the same
[Identity](../03-features/identity.md), you can switch between them directly
from the account/computer switcher at the bottom-left of the desktop sidebar.

| | What it is | Start here |
|---|---|---|
| **Desktop app** | The main app for Windows, macOS, and Linux. | [Quickstart](./quickstart.md) |
| **Phone** | The Suzent app for Android and iOS, paired with your computer. | [Mobile app](../03-features/mobile.md) |
| **Browser** | The same interface in a web browser, served by Suzent itself. | [Browser](#browser) |
| **Headless server** | Suzent running as a background service with no window. | [Headless server](#headless-server) |
| **Chat apps** | Telegram, Slack, Discord, Feishu, or WeChat. | [Chat apps](../05-chat-apps/README.md) |

On Windows, closing the desktop window asks whether to **Minimize to tray**
or **Quit Suzent**; tick **Remember my choice** to stop being asked. On macOS,
closing the window leaves Suzent in the menu bar. You can change what closing
does under **Settings → Background Service → When you close the window**.

While Suzent sits in the notification area or menu bar, its icon lists the
chats that are working or waiting on you; click one to open it. **Open** brings
the window back, and so does clicking the dock icon or opening the app again.
**Quit** exits. Until you quit, work Suzent already started keeps running. On
Linux, closing the window quits. To keep Suzent running after you quit — on any
system — use the
[background service](../03-features/automation.md#keep-suzent-running-in-the-background).

## Phone

The Suzent app for Android and iOS, on Google Play and the App Store, is a remote control
for the agent on your computer. Nothing runs on the phone itself, so your
memory and keys stay home. To get it and pair it, see
[Mobile app](../03-features/mobile.md). To look around before you pair, the app
has an [offline demo](../03-features/mobile.md#try-it-without-a-computer).

On your home Wi-Fi the phone reaches your computer directly. Away from home,
use [Tailscale](https://tailscale.com/) or
[a relay you deploy yourself](../03-features/relay.md), so there's still no
Suzent cloud in between.

## Browser

Run this on the computer where Suzent is installed:

```bash
suzent web
```

It opens Suzent in your browser. If the [background service](../03-features/automation.md#keep-suzent-running-in-the-background)
isn't installed yet, it offers to install it, so the page keeps working after
you close the terminal.

The browser version looks like the desktop app, with the same chats and
settings. In Settings, **Operations** takes the place of **Background Service**:
it shows the service's status and latest log, and can restart it. A few things
only the desktop app can do, such as updating itself; to update, open the
desktop app on that computer, or for a source install run `suzent update`
there (see [Updating](./updating.md)).

### Opening it from another computer

If both computers share your [Identity](../03-features/identity.md)
(**Settings → Identity**), you don't need a browser or a host token: open the
account/computer switcher at the bottom-left of the desktop sidebar and pick
the other computer to connect directly on your network or through your relay.

To reach Suzent from a browser on another computer without the desktop app,
requests from the same computer are trusted, while a remote browser has to
present a device token, just like any other device:

1. Make the computer reachable, as described in
   [Devices & other agents](../03-features/nodes.md#step-1-make-this-computer-reachable).
2. Create a host token in **Settings → Security**. It grants full access, so
   treat it like a password.
3. Open `http://<your-computer>:25314/?token=<token>` once. The browser keeps
   the token and removes it from the address bar.

Only do this on a network you trust, such as your home Wi-Fi or Tailscale.

## Headless server

To run Suzent on a machine you never sit in front of, install it as a
background service. It starts at sign-in and restarts itself if it crashes:

```bash
suzent service install
```

Then reach it from a browser as above, from your phone, or through a chat app.
`suzent service status` and `suzent logs` tell you how it's doing.
