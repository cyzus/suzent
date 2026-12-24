---
sidebar_position: 5
title: Discord
description: Connect a Discord bot so you can talk to your agent in DMs and server channels.
---

# Discord

## Set up

1. In the [Discord Developer Portal](https://discord.com/developers/applications),
   click **New Application**, then open the **Bot** tab.
2. Click **Reset Token** and copy the **bot token**.
3. In Suzent, open **Settings → Social Channels → Discord**, paste the token and
   click **Check and connect**.
4. Click **Invite to a server** and choose your server.

Suzent turns on **Message Content Intent** for you and adds the application's
owner to **Allowed users**. If Discord refuses the intent, turn it on yourself
under **Bot → Privileged Gateway Intents**.

To allow someone else, turn on **Developer Mode** in Discord (**User Settings →
Advanced**), right-click their name, choose **Copy User ID**, and add it to
**Allowed users**.

The agent can attach files when replying, while inbound Discord file
attachments are not yet saved to `uploads`.

Once it's connected, see [Chat apps](./README.md) for who can talk to the bot
and keeping it online.
