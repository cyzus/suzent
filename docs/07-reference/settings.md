---
sidebar_position: 3
title: Settings pages
description: Every page in Suzent's settings, what it's for, and where to read more.
---

# Settings pages

Open **Settings** from the gear icon at the bottom-right of the left sidebar
footer (beside the account and computer switcher). Pages are grouped into
**Account**, **Agent**, **Connections**, and **Application**.

## All settings pages

| Page | What it's for | More |
|---|---|---|
| **Identity** | Create or restore your identity, back it up on a YubiKey, manage linked devices, and change your display name. Shown at the top under **Account**. | [Identity](../03-features/identity.md) |
| **Providers** | Add API keys, sign in to providers, and choose which models are available. | [Models & Providers](../04-models/README.md) |
| **Model Roles** | Pick which model handles each kind of work (with backups), toggle **Input suggestions**, and turn on **Code mode**. | [Model roles](../04-models/model-roles.md) |
| **Voice & audio** | Choose how the agent's speech sounds and plays, and the model and voice for voice mode. | [Speech](../03-features/tools/media.md#speech), [Voice mode](../02-using/conversations.md#talk-instead-of-typing) |
| **Memory System** | Choose the memory vault folder location, check sync status and devices sharing the vault, open the vault in Obsidian, and set up Git remote sync. | [Memory](../03-features/memory/README.md) |
| **Automation** | Create and manage scheduled tasks, toggle **Resume interrupted runs after restart**, and choose **Heartbeat Tool Approvals** (tools heartbeats may run without review). | [Automation](../03-features/automation.md) |
| **Social Channels** | Connect Telegram, Slack, Discord, Feishu, or WeChat, and control who may chat. | [Chat apps](../05-chat-apps/README.md) |
| **Services** | Connect Google Calendar, Notion, Linear, GitHub, Cloudflare, Stripe, and your mailboxes, and add your own MCP servers. | [Services](../03-features/tools/services.md), [Email](../03-features/tools/email.md), [MCP servers](../03-features/tools/mcp.md) |
| **Plugins** | Install or remove plugins such as Desktop control, Camera, Wake word, Security key, and third-party plugins. The main sidebar also has a unified **Plugins** view combining Skills, Connections, and Plugins. | [Plugins](../03-features/plugins.md) |
| **Browser** | Choose how the agent connects to a browser. | [Browser](../03-features/tools/browser.md) |
| **External Agents** | Set up coding agents such as Claude Code or Codex to use in chats, and connect editors to Suzent. | [Working with your agent](../02-using/conversations.md#bring-in-another-coding-agent) |
| **Devices** | Manage **My devices**, **Shared API keys**, **Relay**, **Screens and accessories**, and **Other links**. | [Devices & other agents](../03-features/nodes.md) |
| **Mesh** | Make this computer reachable on your network, and work with other agents. | [Devices & other agents](../03-features/nodes.md) |
| **Notifications** | Choose when a finished task notifies you (**Always**, **Only in background**, or **Never**) and which sound plays, and set up **Phone alerts** for approvals, questions, finished replies and the inbox. Pop-up notifications only appear in the desktop app. | [Below](#notifications) |
| **Appearance** | Theme, color scheme, language, fonts, chat text size and width, and motion. | [Making it yours](../02-using/make-it-yours.md#look-and-language) |
| **Background Service** | Keep Suzent running after you quit, start it at sign-in, and choose what closing the window does. | [Automation](../03-features/automation.md#keep-suzent-running-in-the-background) |
| **Security** | Turn the sandbox on for every chat, and create host tokens for remote administration. | [Workspace & sandbox](../03-features/filesystem.md), [Permissions & approvals](../03-features/tools/human-in-the-loop.md) |
| **Usage** | See what you've spent and how many tokens you've used. | [FAQ](./faq.md#how-much-am-i-spending) |
| **About** | Restart the **Setup guide**, compare **This device** and **Connected backend** versions, inspect **Build source** and runtime info, and toggle automatic updates (Microsoft Store builds update through the Store instead). | [Updating](../01-getting-started/updating.md) |

Permission modes and approval rules aren't on a settings page. You set the mode
per chat, under the message box, and save rules as you answer requests (see
[Permissions & approvals](../03-features/tools/human-in-the-loop.md)).

### Viewing another computer's settings

When you switch to another computer from the sidebar footer, Settings shows a
**Settings of `<computer>`** banner so you know which backend you are editing.
Pages that apply only to this desktop app—**Appearance**, **Notifications**,
and **Background Service**—are hidden while viewing another computer.

### In the web console

When you use Suzent in a web browser instead of the desktop app, settings
pages are listed in the console's own sidebar. Two pages work differently
there:

- **Browser** isn't shown.
- **Background Service** is replaced by **Operations**, which shows the
  background service's status, lets you restart it, and shows its log.

## Notifications

When a chat finishes while you're looking elsewhere, Suzent can tell you.
Under **Task completion notifications**, choose **Always**, **Only in background** (only when
the Suzent window isn't in front), or **Never**. Under **Sound**, choose
**Chime**, **Ping**, **Bell**, **Resonance**, **Success**, or **None**.
**Resonance** uses a different cue depending on how the reply ended, for
example when it needs your approval or failed.

Clicking a notification brings Suzent to the front. In a web browser only the
sound plays.

### Phone alerts

**Phone alerts** make your phone buzz when a chat stops to wait for your
approval or your answer, even when the Suzent app on the phone is closed. In
the Suzent app you can also turn on alerts for finished replies and new inbox
items.

- **Suzent app**: turn on **Alerts** in the Suzent app's settings on the phone
  (see [Get alerts on your phone](../03-features/mobile.md#get-alerts-on-your-phone)).
  Phones that have alerts on are listed here with what each one chose; click **Send test to phones** to
  check one arrives.
- **Another push app** (optional): send alerts through a push app you already
  use as well:
  - **ntfy**: install the ntfy app, subscribe to a long, random topic, then
    enter the same topic here. Anyone who knows the topic can read the alerts,
    so don't pick a guessable name. If you run your own ntfy server, change
    **Server** and add its access token.
  - **Bark** (iPhone): install Bark, copy the device key it shows, and paste it
    here.
  - **Webhook**: Suzent posts a small JSON message to the URL you enter, for
    your own forwarding service.

  Click **Send test** to check the alert arrives, and **Turn off** to stop
  using that app.

An alert only says that something is waiting; open Suzent to see it. Nothing
from the chat leaves your computer. If you answer on the computer within about
20 seconds, or the chat is already on screen, the phone stays quiet.
