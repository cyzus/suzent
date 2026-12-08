---
sidebar_position: 1
title: Chat apps
description: Talk to your agent from Telegram, Slack, Discord, Feishu (Lark), or WeChat.
---

# Chat apps

Talk to your agent from the chat apps you already use. It's the same agent,
with the same memory and files, whether you're at your desk or on your phone.

| App | Supports |
|---|---|
| [Telegram](./telegram.md) | Text, photos, files |
| [Slack](./slack.md) | Text, threads, outgoing files |
| [Discord](./discord.md) | Text, DMs and channels, outgoing files |
| [Feishu (Lark)](./feishu.md) | Text, images, files |
| [WeChat](./wechat.md) | Text, incoming images |

## How it works

1. Create a bot in the app. Each app's page has the steps.
2. In Suzent, open **Settings → Social Channels**, pick the app, paste the
   bot's credentials on the **Connection** tab, and enable it.
3. On the **Access control** tab, add your own user ID to **Allowed users**.

Suzent keeps these settings in `~/.suzent/config/social.json`, which you can
also edit by hand. `config/social.example.json` shows every option.

**Only people you allow can talk to your agent.** Messages from anyone not on
the app's allowed list are refused. See [Access control & pairing](./access-control.md)
for letting others in, and for choosing which tools chat apps may use.

**Conversations persist.** Each chat becomes a regular Suzent conversation that
remembers its history, even after a restart. Receiving uploaded images and
files works on Telegram and Feishu (images and files) and WeChat (images only):
images are read by the model if it supports vision, and uploaded files are saved
to the project library's `uploads` folder where the agent can open them.
Receiving uploaded files on Slack and Discord is not yet supported. Files the
agent sends you with `send_file` come back to the same conversation on Telegram,
Slack, Discord, and Feishu (see
[Receiving files](../03-features/tools/interaction.md#receiving-files)); WeChat
can't receive outgoing files yet.

**Message updates arrive as separate messages.** When the agent sends you a
note while it works, it shows up in the chat app as its own message, and its
emoji reactions show on your message in Telegram, Slack and Discord.

## Talk to Regent from any chat app

By default each chat app, and each group, has its own conversation. To have
your direct messages from every chat app go to
[Regent](../02-using/regent.md) instead, open **Settings → Social Channels**
and turn on **Direct messages go to Regent** under **Agent Capabilities**.

- Wherever you write from, you continue the same conversation, and Regent
  answers in the app you wrote from.
- `/sess switch <id>` moves that one conversation to another session for all
  your chat apps at once, and `/sess reset` brings it back to Regent.
- Group chats keep their own sessions.
- Everyone you allow on a chat app joins this conversation, so leave it off if
  you have let other people in.

## Commands in a chat app

Send these as messages to the bot:

| Command | What it does |
|---|---|
| `/approve` (or `/y`) | Approve the action the agent is waiting on. `/ya` also allows it for the rest of the conversation. |
| `/deny` (or `/n`) | Refuse it. |
| `/new [title]` | Start a fresh conversation. |
| `/sess ls`, `/sess switch <id>`, `/sess info` | List your conversations, switch to another, or show the current one. Your choice is kept after a restart. |
| `/sess reset` | Go back to the default conversation. |
| `/model [id]` | Show or change the model for this conversation. |
| `/compact [focus]` | Summarize the conversation so far to free up context. |
| `/fork` | Make an independent copy of this conversation and switch to it. |
| `/skill [name [task]]` | List enabled skills, or run a task with a skill's instructions. |
| `/goal <goal>` | Give the agent a [goal](../03-features/automation.md#goal-mode) to keep working on. |
| `/subgoal <text>` | Add, list, or remove extra conditions on the current goal. |
| `/steer <message>` | Interrupt an active run and redirect the agent with a new message. |
| `/status` | Check that Suzent is healthy. |
| `/help` | List every command. |

## Keep it online

Chat apps only work while Suzent is running. On Windows and macOS, closing
the window leaves Suzent in the notification area or the menu bar. To keep
chat apps available after you quit, turn on the
[background service](../03-features/automation.md#keep-suzent-running-in-the-background).
