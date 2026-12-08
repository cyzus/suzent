---
sidebar_position: 5
title: Plugins
description: Add chat apps, tools, slash commands and skills with plugins, and keep them across upgrades.
---

# Plugins

A plugin adds something to Suzent and brings along whatever it needs to run.
Some plugins only bring packages: each chat app (Telegram, Slack, Discord and
Feishu/Lark) is its own built-in plugin, so you only download the packages for
the apps you use. The built-in **Camera** plugin lets the agent take photos
with this computer's webcam; it's off until you install it. Others add tools,
slash commands and skills of their own.

Suzent remembers which plugins you installed, so an upgrade keeps them, and a
plugin you removed stays removed. Your setup stays yours: nothing is turned on
unless you turn it on.

## Install or remove a plugin

Open **Plugins** in the main sidebar for the unified view of everything
extending your agent: filter by **Skills**, **Connections** (MCP servers), and
**Plugins**, click **Browse** to discover and install built-in or community
items, or click **Add** to add a custom connection or reload a local skill.

You can also manage plugins in **Settings → Plugins** (and install or configure
connected services under **Settings → Services** and chat apps under **Settings
→ Social Channels**).

From a terminal, you can use a plugin's name or any of its other names. For
example, `lark` means the Feishu / Lark plugin:

```bash
suzent plugin list                     # what's available, and what's on
suzent plugin install telegram         # turn a plugin on and download what it needs
suzent plugin install <name> --yes     # install without interactive confirmation prompts
suzent plugin remove slack             # turn it off
suzent plugin status                   # anything missing?
suzent plugin sync                     # download whatever enabled plugins are missing
```

Changes take effect straight away, with no restart, whether you use Settings
or the terminal. New tools, commands and skills are available from your next
message. Removing a plugin turns it off at once; the packages it downloaded are
cleaned up at the next upgrade. If Suzent isn't running, the terminal commands
save your choice and Suzent loads it the next time it starts.

## Chat apps

Chat-app plugins are off until you use them. Setting up an app under
**Settings → Social Channels** installs its plugin for you, so chat apps are
not listed on the Plugins page. If you already had an app set
up before plugins existed, its plugin is on after the upgrade and keeps
working.

Removing a chat-app plugin also switches that app off under Social Channels.
WeChat needs no extra packages, so it has no plugin and always works.

## Notion, Linear, GitHub, Cloudflare, Stripe, and Google Calendar

These built-in plugins connect the agent to your account on each service.
They are managed under **Settings → Services** (see
[Services](./tools/services.md) for full setup and usage details), and each one
is off until you add it and connect your account.

| Plugin | What the agent can do |
|---|---|
| Notion | Search and edit pages and databases. |
| Linear | Read and update issues, projects and comments. |
| GitHub | Work with repositories, issues and pull requests. |
| Cloudflare | Look up and change anything in the Cloudflare API, such as DNS records, Workers, R2 buckets and analytics, plus search Cloudflare's docs. |
| Stripe | Look up customers, payments, invoices and subscriptions, search Stripe's docs, and make changes such as creating a refund or a payment link. |
| Google Calendar | Check your schedule, find free time, and create or update calendar events. |

1. Open **Settings → Services** and choose **Add** on the service.
2. Connect your account:
   - **Notion, Linear, Cloudflare and Stripe:** choose **Sign in**. A browser window opens on the
     service's own sign-in page. Do this on the computer that runs Suzent.
   - **GitHub:** create a fine-grained personal access token (the **Create a
     token** link opens GitHub's page), paste it and choose **Save**. Give the
     token only the repositories and permissions you want the agent to have.
   - **Google Calendar:** see [Google Calendar](#google-calendar) below.

When you sign in to Cloudflare or Stripe, their own page asks which account
and which permissions to give. With Stripe you can connect a sandbox instead
of your live account while you try it out. Stripe still asks you to confirm
some actions, such as refunds, in its dashboard.

A newly connected service starts out off, so its tools don't reach the agent
yet. To turn it on, open the sidebar in a chat, choose the **Tools** tab, and
switch it on under **Services**. It then stays on for every chat until you
switch it off again.

You stay signed in after a restart. Your sign-in and tokens are kept in your
system keychain. The agent never sees them, and they are not passed to
commands the agent runs.

Anything that changes your data, such as creating a page or commenting on an
issue, asks for your approval first, the same as other tools. Lookups the
service marks as read-only run without asking. Your permission mode and
**Always allow** choices apply as usual.

If a sign-in expires or the service can't be reached, chats keep working
without that service's tools, and the Services page shows **Sign in again**.
Choose **Disconnect** to sign out and forget the token.

### Google Calendar

Google Calendar requires your own Google Cloud OAuth Desktop client (no app verification or consent-screen setup needed for personal use):

1. Open Google's [personal-mode Desktop AI Agent quick setup wizard](https://console.cloud.google.com/auth/overview/personal?apis=ws,wsmcp,tasksmcp&clientType=desktop&isAgent=true) (pre-selects **Desktop app**, **AI-powered agent**, and the Workspace MCP APIs) and select or create a project.
2. Enter a name for the client, accept the policy, and click **Continue**.
3. Copy the generated **Client ID** and **Client Secret**, open **Settings → Services → Google Calendar**, paste them in (or choose **Import JSON** if you downloaded the file), and click **Sign in**.

Suzent keeps your OAuth client credentials and tokens in your system keychain, so you don't need to keep a JSON file or restart Suzent. (Power users can still point `SUZENT_GOOGLE_CALENDAR_CLIENT_FILE` at a Desktop OAuth JSON file as an optional fallback.)

Enable the service for your chat. Try “Find a free half hour tomorrow afternoon” or “Add a personal event called Reading tomorrow from 3 to 3:30 pm.” This connection uses Google's personal-calendar toolset. Your organization's policies can limit available operations.
## Desktop apps

The Desktop plugin lets the agent read and operate native apps on this
computer. It is off until you install it. The agent-desktop program it needs
is downloaded only after you confirm, from its card in Settings or when
`suzent plugin install desktop` asks. See [Desktop apps](./tools/desktop.md).

## Email

The Email plugin lets the agent search and read your mailboxes, save drafts,
and send mail you approve. Turn it on from **Settings → Services**, which also
installs the himalaya mail program it uses. See [Email](./tools/email.md).

Any plugin that needs a program on your computer works the same way: its
card shows an **Install** button for that program, and nothing is
downloaded until you agree. The download is pinned to one version and
checked against a hash the plugin carries, and in mainland China it comes
from npmmirror first.

## Wake word

The Wake word plugin listens for a phrase such as "Hey Suzent" and starts
voice mode. Turning the wake word on under **Settings → Voice & audio**
installs it and downloads its model. Removing the plugin stops the listening
entirely, even if the setting is still on. See
[Start voice mode without clicking](../02-using/conversations.md#start-voice-mode-without-clicking).

## Security key

The Security key plugin lets a YubiKey 5 (firmware 5.2.3 or later) hold your
identity. Once it is installed, **Settings → Identity → Security key** shows
the plugged-in YubiKey: choose **Put my identity on it**, type your recovery
phrase and the YubiKey's admin PIN. On a new computer, **Restore with a
security key** brings your identity back with the YubiKey, its PIN and a
touch, without the phrase. You can put the same identity on a spare YubiKey,
and your phrase keeps working.

It uses the YubiKey's OpenPGP signing slot. If you already sign git commits or
mail with that YubiKey, Suzent asks before replacing that key. It works on
Windows and macOS; Linux is not supported yet.

## Plugins from other people

Put the plugin's folder (the one holding `plugin.yaml`) in the `plugins` folder
inside Suzent's data folder (`~/.suzent/plugins` by default on macOS, Windows,
and Linux), then install it as above:

| System | Default plugins folder |
|---|---|
| macOS | `~/.suzent/plugins` |
| Windows | `%USERPROFILE%\.suzent\plugins` (`~/.suzent/plugins`) |
| Linux | `~/.suzent/plugins` |

If you set `SUZENT_DATA_DIR`, Suzent looks in `$SUZENT_DATA_DIR/plugins`
instead. You can also point `SUZENT_PLUGINS_DIR` at one or more extra plugin
folders (separated by your system's path separator) to load plugins in place
during development.

Plugins published as Python packages work too: install the package into the
same environment as Suzent and it shows up in the list.

**Only install plugins you trust.** A plugin that adds tools or commands runs
its code inside Suzent with your permissions. Plugins from other people stay
off until you install them, and Suzent asks you to confirm first.

If a plugin fails to load, Suzent keeps running without it, and the Plugins
page and `suzent plugin list` show the error.

## Writing your own

See [Plugins](../08-developing/architecture/plugins.md) in the developer docs,
and the example plugin in `examples/plugins/dice` in the repository.
