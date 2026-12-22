---
sidebar_position: 11
title: Devices & other agents
description: Use your phone and other computers together, add screens and accessories, delegate to A2A agents, and use Suzent from your editor.
---

# Devices & other agents

**Sovereign vessel.** Stretching an agent across devices is where most systems
quietly hand control to a cloud relay. Suzent connects only the devices you
pair, over links you approve, with each device declaring what it can do. See
[what makes an agent sovereign](https://suzent.com/sovereign).

Suzent can reach beyond the computer it runs on:

- **Your phone** can chat with your agent through the Suzent app.
- **Your other computers** running Suzent can be asked to do work with their
  own files and memory.
- **Screens and accessories** (a TV browser, a tablet, a small server) can lend
  the agent their hardware, such as a screen or speaker.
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

## Your other computers

To add another computer to your [identity](./identity.md), open **Settings →
Identity → Join from another device** on the new computer and **Settings →
Devices → Add device** on a computer already in your identity. On the same
local network, the new computer appears automatically for nearby pairing; on
Tailscale or across different networks, type the 4-word pairing code (and your
[relay](./relay.md) address if needed) and verify the 6-digit confirmation
number on both screens.

Computers in your identity under **Settings → Devices → Your devices**
trust each other from then on. There is nothing else to pair or approve: each
computer gets access to the others on its own, and what it may do follows the
level you gave it in that list:

- **Full control**: everything, including switching to the other computer
  from the account menu (see below), talking to its agent and using its
  hardware, such as its speaker or screen.
- **Chat only**: talk to the other computer's agent.
- **Read only**: see what the other computer offers.

Each computer in the list shows how it is reached right now: **Same network**,
**Via relay** (when you set up a [relay](./relay.md), computers on different
networks still reach each other, end-to-end encrypted), or **Offline**. Click
**Use** on a computer to send its agent a request or run one of its
capabilities. Or just ask your agent, for example, "ask my desktop to summarize
~/notes". The other computer's reply streams back, and the conversation
appears in its chat list too.

From the command line, with files attached:

```bash
suzent nodes trigger "Desktop" "summarize these" --file ./notes.txt
```

Sending files works when both computers are on the same network.

### Switch to another computer

Click your name at the bottom of the sidebar to open the account menu. It lists
your computers, then **Settings**. Pick another computer and the whole app
switches to it: its projects, chats, memory and settings, as if you were sitting
at it. The row under your name shows which computer you are using. Pick **This
computer** to come back.

Switching works on the same network and through the relay. It needs **Full
control** for the computer you are on: if this computer has a lower level, the
other computers are greyed out in the menu.

Changing a computer's level, or removing it from the list, takes effect on
every computer at the next sync, which happens right away on the same network
and within a few minutes through the relay.

### enoxian on the same computer

If enoxian also runs on this computer, it asks to join your identity, and a
request appears under **Your devices**. Check that its code matches the one
`enox identity show` prints, then click **Allow**. Circles then show enoxian
as you. It isn't added as a separate device, and it gets no access to Suzent
or your other computers. Click **Disconnect** to stop it: circles stop
showing it as you within a day.

If you set up enoxian first, Suzent offers to join enoxian's identity when
you open **Settings → Identity**, instead of creating a second one. Click
**Join this identity** and confirm.

Your devices are one list, whichever program you use. A computer you add
with `enox link` shows up here, and you can add a computer running enoxian
from Suzent: run `enox link` there and type its four words into **Add
device** here, or the other way round. `enox link` waits on enoxian's public
pairing server (relay.enoxian.com) by default, while Suzent uses only your own
network and relay. When the two are on different networks with no relay,
choose **Use the public pairing server** under the words on the computer
showing them, or tick it when typing them in. The server only passes sealed
data along, but it sees your IP address, so compare the six-digit number
carefully. Removing a device works from either side too (`enox identity
remove-device` in enoxian), and the change reaches your other devices as they
sync.

Links made before your computers shared an identity, and host tokens, appear
under **Other connections**. They keep working until you remove them. To
operate a computer fully from elsewhere, create a host token in **Settings →
Security**. It grants complete access, is shown only once, and can be revoked
there. Treat it like a password.

## Screens and accessories

Phones, tablets, TVs and small servers that don't run Suzent can still lend
this computer their hardware, such as a camera or speaker. They appear under
**Settings → Devices → Screens and accessories**.

- **To add a phone, tablet, or TV without installing anything**, open **Add
  screen** and scan the QR code with that device's camera.
- **To connect a headless server**, open **Pair a device from the command
  line**, run the command shown on the server, then approve its pairing code in
  the same section.

Approval is a one-time step. The device remembers its access and reconnects on
its own until you remove it.

Once connected, just ask: "show this on the living-room TV", or "play this on
the kitchen speaker". Click a device to see what it can do.

A computer's webcam is offered only once the **Camera**
[plugin](./plugins.md) is installed on it.

## Work with other agents (A2A)

[A2A](https://a2a-protocol.org/) is an open standard that lets agents built by
different people delegate work to each other.

- **To delegate to an external agent,** open **Settings → Mesh → Agents**,
  expand **Add an external agent**, and add its address. Your agent can then
  hand it tasks, and you can follow them under **Delegated work**.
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
3. Choose **Approve in your browser** or **Pair in a terminal** when your editor
   asks you to sign in. Suzent opens an approval page in your browser. Tick the
   box confirming you just started this sign-in and select **Approve**. If
   your editor or login terminal shows a pairing code, check that it matches
   the one on the page. Return to the editor and reconnect after login
   succeeds.

If no browser opens (for example over SSH), the page's address and the code are
printed in the login terminal or the editor's agent log; open it in a browser
on the computer running Suzent. You can also approve the request in
**Settings → External Agents → Editor connections**. Alternatively run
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
Suzent can use other coding agents, such as Claude Code, Codex, Gemini CLI or
Antigravity, in its chats and as helpers. On the same **Settings → External Agents** page, you can also
let Claude Code, Codex, Cursor, and other AI apps read your Suzent memory, past
chats, and notifications over MCP; see
[Use Suzent from other agents](./other-agents.md).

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

If you've used Claude Code, Codex or Antigravity in a terminal, Suzent finds
those sessions. They show under **External CLI sessions** in the sidebar,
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
