---
sidebar_position: 8
title: Devices & other agents
description: Pair your phone and other computers, let one Suzent drive another, delegate to A2A agents, and use Suzent from your editor.
---

# Devices & other agents

**Sovereign vessel.** Stretching an agent across devices is where most systems
quietly hand control to a cloud relay. Suzent connects only the devices you
pair, over links you approve, with each device declaring what it can do. See
[what makes an agent sovereign](https://suzent.com/sovereign).

Suzent can reach beyond the computer it runs on:

- **Your phone** can chat with your agent through the Suzent app.
- **Other devices** (laptops, servers, phones, even a TV browser) can lend the
  agent their hardware, such as a camera or speaker.
- **Another Suzent** on a different computer can be asked to do work with its
  own files and memory.
- **Other agents** that speak the open A2A standard can take on delegated work.
- **Your code editor** can use Suzent as its agent through ACP.

Everything here is managed in **Settings → Devices** and **Settings → Mesh**.

## Step 1: Make this computer reachable

Out of the box, Suzent only listens to your own computer, so other devices
can't reach it. To change that, open **Settings → Mesh → Network access**, turn
it on, and restart Suzent. Your other devices can then find it on your home
network or your [Tailscale](https://tailscale.com/) network.

Being reachable doesn't open anything up by itself: every device still has to
be approved by you, and an approved device can only do what you granted.

:::warning
Only do this on a network you trust, such as your home Wi-Fi or Tailscale.
Letting another device drive your agent is close to letting it run code on
your computer.
:::

## Pair your phone

The Suzent app for Android and iOS pairs from **Settings → Devices → Mobile
access**, with its own permissions for each phone. See
[Mobile app](./mobile.md).

## Connect another device

Open **Settings → Devices → Discover**. Suzent lists devices on your local
network and your Tailscale network.

- **To use a device's hardware**, click **Connect** on it. A pairing code
  appears, and whoever owns that device approves it in their **Settings →
  Devices**.
- **To add a phone, tablet, or TV without installing anything**, use **Add a
  screen (phone, tablet, TV)** and scan the QR code with that device's camera.
- **To connect a headless server**, run this on the server, then approve the
  pairing code on your main computer:

  ```bash
  suzent nodes host --name "My Server"
  ```

Approval is a one-time step. The device remembers its access and reconnects on
its own until you revoke it.

Once connected, just ask: "take a photo with my phone", or "play this on the
living-room speaker". You can see each device's abilities in the device list.

A computer's webcam is offered only once the **Camera**
[plugin](./plugins.md) is installed on it.

## Drive another Suzent

If both computers run Suzent, one can ask the other's agent to do work using
that computer's own files, memory, and tools.

1. On the computer that will give the orders, open **Settings → Devices →
   Discover** and click **Control** on the other one.
2. On the other computer, approve the request in **Settings → Devices**.
3. Now ask your agent, for example, "ask my desktop to summarize ~/notes". The
   other computer's reply streams back, and the conversation appears in its
   chat list too.

From the command line, with files attached:

```bash
suzent nodes trigger "Desktop" "summarize these" --file ./notes.txt
```

A control grant lets the other computer run its agent for you, and nothing
else: it can't read your settings or files directly. Each link has two
independent directions, so "I can control them" and "they can control me" are
granted and revoked separately. Pause or remove a link at any time in the
device list.

To operate a computer fully from elsewhere, create a host token in **Settings →
Security**. It grants complete access, is
shown only once, and can be revoked like any device. Treat it like a password.

## Work with other agents (A2A)

[A2A](https://a2a-protocol.org/) is an open standard that lets agents built by
different people delegate work to each other.

- **To delegate to an external agent,** add its address under **Settings →
  Mesh → Agents in your mesh**. Your agent can then hand it tasks, and you can
  follow them under **Delegated work**.
- **To let other agents find this device,** turn on **This device** in
  **Settings → Mesh**. That publishes a card describing your agent. Publishing
  is off by default, and it grants nothing: another agent still needs a grant
  you approve before it can send work. Work sent to you appears under **Work
  given to you**.

## Use Suzent from your editor (ACP)

Editors and tools that support the
[Agent Client Protocol](https://agentclientprotocol.com/), such as Zed, can use
Suzent as their AI agent. Each session is a real Suzent conversation, with your
memory, skills, models, and permission rules, and it shows up in the desktop
app too.

1. Keep Suzent running (`suzent start`, or the
   [background service](./automation.md#keep-suzent-running-in-the-background)).
2. In your editor's settings for external agents, add a custom agent with the
   command `suzent` and the argument `acp`. If [uv](https://docs.astral.sh/uv/)
   is installed, the command `uvx` with the argument `suzent-acp` also works,
   and finds Suzent even when your editor doesn't see your terminal's `PATH`.
3. Choose **Pair with Suzent** when your editor asks you to sign in. In
   **Settings → External Agents → Editor connections**, compare the code with the
   login terminal, check the confirmation box, and approve the request.
   Return to the editor and reconnect after login succeeds.

Editors without terminal login can choose **Approve in Suzent settings**;
the code appears in their agent log. Alternatively run
`suzent acp --login --client-name "<editor name>"` yourself, using the name
reported by the editor, then reconnect. Requests expire after five minutes.

Each authorization can resume only the conversations it created. It uses your
Suzent memory, skills and workspace tools, and the editor handles tool approval
prompts. Only approve editors you trust. Revoke a connection from the same
settings section to block further requests and stop active work. A new login
creates a new authorization; it does not recover the old authorization's chats.
Credentials are saved per backend address and editor name, so instances using
the same name and address share an authorization. Changing either requires login
again. Existing unpaired ACP conversations remain available in Suzent itself.

For existing trusted local integrations, `suzent acp --no-require-auth` explicitly
opts out of pairing. This also opts out of authorization-based chat isolation.

The editor's open folder becomes the agent's working folder. When the agent
needs permission, the editor asks you. To skip those prompts for unattended
use, add `--permission-mode auto` or `--permission-mode full_access` to the
arguments.

It also works the other way around: under **Settings → External Agents**,
Suzent can use other coding agents, such as Claude Code or Codex, in its chats
and as helpers.

The page lists agents under **Installed & Ready**, and more under **Available
in Agent Registry**; type in the filter box to find one. Click **Enable** to set
an agent up: Suzent installs the small adapter it needs to talk to the agent
(it also does this the first time you use one). **Install Guide** links to the
agent's own instructions if the agent itself isn't installed yet.

Opening the page checks the installed agents. An agent that passes the check
shows **Signed in**; **Probe** checks it again.

To sign in, click **Sign in** beside an installed agent (or **Sign in again**).
Finish the agent's login flow in the browser or terminal that opens on the
computer running Suzent. The page shows progress, lets you cancel, and checks
the connection again when login finishes. If the agent offers several sign-in
methods, pick one from the list first. Suzent keeps the saved conversation
when authentication expires; it does not start a new one just because login
is required.

Signing in from this page requires access from the same computer. On a host
without a graphical terminal, click **Copy Login** to copy the login command,
run it on that host, then click **Probe**. A successful probe confirms the agent
can start a session, not that every model or tool is available.

### Pick up a session you started in a terminal

If you've used Claude Code, Codex or another external agent in a terminal, Suzent
finds those sessions. They show under **External CLI sessions** in the sidebar,
in search, and on the new-chat screen when you pick that agent, where
**Enter Session ID** also loads one by its ID. Choose one and click **Take over** to continue it as a Suzent
chat, with its history. A session can be open in only one chat at a time; if
it already is, Suzent offers to open that chat instead.

## Command line reference

```bash
suzent nodes discover               # find devices on your network and Tailscale
suzent nodes list                   # connected devices
suzent nodes describe <name>        # what a device can do
suzent nodes pending                # pairing codes waiting for approval
suzent nodes approve <code>
suzent nodes devices                # approved devices
suzent nodes revoke <device_id>     # remove a device; it must pair again
```
