---
sidebar_position: 4
title: Making it yours
description: What to set up after your first chat, in the order most people need it, from cheaper models to backups.
---

# Making it yours

The [Quickstart](../01-getting-started/quickstart.md) gets you chatting with one
model. These are the next things worth setting up, roughly in the order most
people want them. Open **Settings** from the gear (**Settings**) icon at the
bottom-right of the left sidebar footer (beside the account/computer switcher);
[Settings pages](../07-reference/settings.md) lists them all.

## Spend less on routine work

Suzent runs small jobs in the background, such as titling chats and saving
memories. By default they use your main model. Set a cheaper, faster model as
the **Cheap** role in **Settings → Model Roles**, and those jobs use it
instead. See [Model roles](../04-models/model-roles.md).

To see what you're spending, open **Settings → Usage**, or type `/status` in a
chat.

## Keep your work safe

- **Choose a default permission mode.** The mode you pick on the new-chat
  screen, before sending anything, becomes the default for new chats. You can
  still change it in any chat. See [Permissions & approvals](../03-features/tools/human-in-the-loop.md).
- **Run code in a sandbox.** With Docker installed, turn the sandbox on in
  **Settings → Security** so commands run in an isolated container instead of
  on your computer. See [Using the sandbox](../03-features/filesystem.md#using-the-sandbox).

## Teach it about you

Tell the agent about yourself and your work in a chat; it remembers across
conversations. Check what it has kept in the **Memory** panel and correct
anything wrong. See [Memory](../03-features/memory/README.md).

For things you do often, open the **Plugins** view in the left sidebar to manage
[skills](../03-features/skills.md), [MCP Connections](../03-features/tools/mcp.md),
and built-in or service [plugins](../03-features/plugins.md) (such as Email,
Google Calendar, and GitHub). You can also configure connected services and
plugins under **Settings → Services** and **Settings → Plugins**.

## Reach it from anywhere

- **Across your own devices:** set up your cryptographic
  [Identity](../03-features/identity.md) under **Settings → Identity** (a
  24-word recovery phrase, with optional YubiKey support) to link your computers
  and phones, sync API keys securely, and switch computers from the sidebar
  footer.
- **From your phone or another computer:** see
  [Desktop, phone, and browser](../01-getting-started/platforms.md).
- **From a chat app** such as Telegram or Slack: see
  [Chat apps](../05-chat-apps/README.md).
- **Keep it running** after you quit, so chat apps and scheduled tasks keep
  working: turn on **Settings → Background Service**. See
  [Automation](../03-features/automation.md#keep-suzent-running-in-the-background).

## Back it up

Under **Settings → Memory System**, you can point your memory vault at a
cloud-synced or Obsidian folder, or sync it with a private Git repository you
own. Local version history is recorded automatically and can be browsed in
**Memory → Vault**. Your settings and skills travel inside the vault, while API
keys sync directly between devices sharing your [Identity](../03-features/identity.md).
See [Sync between computers](../03-features/github-sync.md).

## Look and language

**Settings → Appearance** switches between English and 简体中文, light or dark
theme, and the accent colors. It also sets how chats read:

- **Interface font** and **Reply font**, including any font installed on your
  computer (**Choose from device…**).
- **Text size** for the whole app: **Small**, **Default**, or **Large**.
- **Chat history width**: **Narrow**, **Medium**, or **Wide**.
- **Motion**: **Follow system**, or **Reduced** to calm the animations.

## Notifications

Open **Settings → Notifications** to choose which events trigger desktop
notifications and whether they play a sound.
