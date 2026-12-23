---
sidebar_position: 2
title: Slash commands
description: Every command you can type into a chat, what it does, and whether it works in the desktop app, chat apps, or the terminal.
---

# Slash commands

Type a slash command as a message, starting with `/`. Suzent handles it
directly instead of sending it to the model. In the desktop app, typing `/`
in the message box shows the ones that do something the app has no button for,
and `/help` lists every command anywhere. `/help`, `/status`, `/model`, and
`/fork` are left out of the desktop menu because the app already covers them, but
they still work when typed.

A command you pick from the menu becomes a single unit in the message box, like a
file mention. For `/skill`, the unit includes the skill's name. Press Backspace
right after it to turn it back into text.

The **Works in** column uses these names:

- **Desktop**: the chat in the desktop app or web browser.
- **Chat apps**: Telegram, Slack, Discord, Feishu, and WeChat. See
  [Chat apps](../05-chat-apps/README.md).
- **Terminal**: `suzent agent chat`. See [Command line](./cli.md#chatting-from-the-terminal).

A command typed where it doesn't work is sent to the agent as an ordinary
message. So is a sentence that starts with a command that takes no text, such as
`/status of the build?`.

## Conversation

| Command | What it does | Works in |
|---|---|---|
| `/help` (also `/h`, `/?`) | List the commands available here. | Everywhere |
| `/status` (also `/stat`) | Show Suzent's health, plus this conversation's model, context use, tokens, and cost. | Everywhere |
| `/model` | Show the model this conversation uses. On chat apps that support buttons, shows an interactive picker to switch models. | Everywhere |
| `/model ls` | List your enabled models (with interactive picker buttons on chat apps that support them). | Everywhere |
| `/model <model-id>` | Switch this conversation to another model. Part of a name is enough if it matches only one model. | Everywhere |
| `/compact [focus]` | Summarize the conversation so far to free up context. Add text to say what the summary should focus on. | Everywhere |
| `/clear` (also `/reset`) | Clear this conversation's messages and what the model remembers of them, so new messages start fresh. This can't be undone, and the last turn can no longer be retried. | Desktop, Terminal |
| `/fork` | Make an independent copy of this conversation. You are switched to the copy, except in the terminal. | Everywhere |
| `/exit` | Leave `suzent agent chat` (same as typing `exit` or pressing Ctrl+C). | Terminal |

## Skills

| Command | What it does | Works in |
|---|---|---|
| `/skill` (also `/skills`) | List your enabled skills. | Everywhere |
| `/skill <name> [task]` | Give the agent that skill's full instructions with your message, then have it do the task. Without a task, the agent says what the skill does and asks what you want. In the desktop app, typing `/skill ` suggests your skill names. | Everywhere |

Unlike other commands, `/skill <name>` goes to the agent, so it starts a normal
turn. The agent gets the whole skill right away instead of deciding whether to
read it. Using the same skill again sends it again, so any edits you made to it
since are picked up. See [Skills](../03-features/skills.md).

## Retry

| Command | What it does | Works in |
|---|---|---|
| `/retry` | Roll the conversation back to before the last turn and run your message again. Files the agent changed stay as they are. The retry button under the agent's reply does the same. | Everywhere |
| `/retry-edit <text>` | Like `/retry`, but runs `<text>` instead of your original message. Editing your last message in the desktop app does this. | Everywhere |

Only the last turn can be retried, and file changes aren't rolled back. See [Retrying the last turn](../03-features/filesystem.md#undoing-the-last-turn-retry).

## Goals

Goal mode keeps the agent working across turns until an objective is met. See
[Goal mode](../03-features/automation.md#goal-mode).

| Command | What it does | Works in |
|---|---|---|
| `/goal <objective>` | Set a goal. The agent starts working on it right away. | Everywhere |
| `/goal` or `/goal status` | Show the current goal and its progress. | Everywhere |
| `/goal pause` | Pause the goal. | Everywhere |
| `/goal resume` | Resume it with a fresh turn budget. | Everywhere |
| `/goal clear` | Remove the goal. | Everywhere |
| `/subgoal <text>` | Add a condition that must also be met. | Everywhere |
| `/subgoal` | List the extra conditions. | Everywhere |
| `/subgoal remove <N>` | Remove condition number N. | Everywhere |
| `/subgoal clear` | Remove all extra conditions. | Everywhere |

## Chat apps only

These commands exist because a chat app has no buttons for switching
conversations or answering a permission request.

| Command | What it does | Works in |
|---|---|---|
| `/approve [id]` (also `/y`, `/yes`, `/allow`) | Approve the action the agent is waiting on. | Chat apps |
| `/ya` | Approve it and remember the answer for the rest of the conversation. | Chat apps |
| `/deny [id]` (also `/n`, `/no`, `/reject`) | Refuse the action. | Chat apps |
| `/new [title]` | Start a new conversation and switch to it. | Chat apps |
| `/sess ls` | List your conversations. | Chat apps |
| `/sess switch <id>` | Switch to another conversation. | Chat apps |
| `/sess new [title]` | Same as `/new`. | Chat apps |
| `/sess info` or `/sess` | Show the current conversation. | Chat apps |
| `/sess reset` | Go back to the default conversation (Regent, if direct messages go to Regent). | Chat apps |
| `/steer <message>` (also `/redirect <message>`) | Steer an in-progress reply with new instructions without waiting for it to finish. | Chat apps |

In the desktop app and the terminal, you answer permission requests when they
appear instead. See [Permissions & approvals](../03-features/tools/human-in-the-loop.md).

## Devices

In the desktop app, use **Settings → Devices** instead.

| Command | What it does | Works in |
|---|---|---|
| `/node list` | List connected devices. | Terminal |
| `/node status` | Show device connectivity. | Terminal |
| `/node describe <device>` | Show what a device can do. | Terminal |
| `/node invoke <device> [command] [params]` | Run one of a device's commands (`command` defaults to `system.wake`), with optional JSON `params`. | Terminal |

See [Devices & other agents](../03-features/nodes.md).
