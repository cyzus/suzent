---
sidebar_position: 9
title: Questions, canvas & messages
description: How the agent asks you a focused question, shows tables, forms, and buttons you can click, and sends messages through your chat apps.
---

# Questions, canvas & messages

Besides writing replies, the agent can ask you a question with clickable
answers, show you an interactive panel, hand you finished files, and send a
message through one of your chat apps.

## Questions

When the agent needs a decision from you, it can ask instead of guessing. The
question appears in the chat as a short paged form:

- Questions appear one page at a time with **Next →**, **← Back**, and
  **Submit** (or **Skip** to pass without answering).
- Choices can be single-select or multi-select (tick boxes), and you can pick
  an option with number-key shortcuts or choose **Type something else…** to
  write your own answer.

In ordinary chats, the agent pauses and waits as long as you need until you
answer. In Regent, asking a question is non-blocking: it ends the current turn
and delivers your reply as the next message. Where nobody can click an answer
(sub-agents, scheduled tasks, goals, and chats in a chat app), the agent asks
in its reply instead, or carries on with an assumption it states. Asking a
question needs no approval, and it is always on: the tool picker shows it
ticked under **Interaction**, and it can't be switched off.

## Your location

When you write from the [phone app](../mobile.md#share-your-location), the agent
can ask you to share your location once with **Phone location**. You decide on a
card each time. The agent turns the tool on by itself when it needs it; to rule
it out in a chat, [deny it](./README.md#denying-a-tool).

## The canvas: tables, forms, cards, and buttons

The agent can build a small interface for you: a table of results, a form to
fill in, cards, lists, progress bars, and buttons. For anything richer, such as
a chart or a custom dashboard, it can build a self-contained web page that runs
in a sealed-off frame.

These normally appear right in the chat. Each one has two buttons in its
header: **Open in side panel** moves a copy to the **Canvas** tab of the side
panel, so it stays in view while you keep chatting, and **Fullscreen** gives it
the whole window. When the agent shows a newer version of the same panel
later on, the older one folds down to a single line you can expand again.

For something you'll want to watch as work progresses, such as a live progress
board, the agent can put the panel straight into the Canvas tab and leave a
small card in the chat to reopen it from. When there are several on the
Canvas, a tab strip at the top switches between them.

Clicking a button or submitting a form sends your action and any form values
to the agent as a new message, and it responds. This tool is **Render UI** in
the **Interaction** group of the tool picker. It's off by default, but the
agent can switch it on when it needs it.

To keep a panel, such as a chart or a table of results, click **Save as a file
in artifacts/** (the download button in its header). It is saved as a web page
in the project's `artifacts/canvas/` folder, named after the panel, and shows
up on the **Artifacts** page. Buttons and forms are left out of the saved copy,
since they only work inside the chat. Saving the same panel again replaces the
file.

## Receiving files

When the agent finishes something you should have, such as a report, a
spreadsheet, a chart, a video or a recording, it hands it to you with **Send
File** (up to 10 files per call, with an optional short caption). Where it
arrives depends on where you're talking to it:

- **On the computer**, the file appears under the reply. Images, videos and
  audio play right there; other files show as a card with a button that opens
  their folder.
- **On your phone**, the same files appear under the reply. Images, videos and
  audio play in place; for other files, tap the download button, then share or
  open them with another app.
- **In a chat app**, the file is sent to that conversation: Telegram, Slack,
  Discord and Feishu receive it as a file or picture. WeChat can't receive
  files from Suzent yet, so the agent tells you where the file is saved
  instead. Each app has its own size limit (50 MB on Telegram, 30 MB on Feishu,
  10 MB on Discord); a file over it isn't sent, and the agent tells you why.

Send File is always on. It only sends files from the folders the conversation
may already read, such as the project workspace, and only to you in the
current conversation. To send something to someone else, the agent uses a
chat-app message, which asks first.

## Sending a message through a chat app

The agent can send a message through a [chat app](../../05-chat-apps/README.md)
you've connected, such as Telegram, Slack, Discord, Feishu, or WeChat. For
example: "Message me on Telegram when the backup finishes."

- **It asks first.** Sending a message counts as changing the outside world,
  so in **Ask** mode you approve each one, and in **Smart** mode the reviewer
  checks it (see [Permissions & approvals](./human-in-the-loop.md)).
- **Who it can reach.** The agent can see which apps are connected and the
  people from your recent chat-app conversations, and send to one of them.
- **In a chat-app conversation**, the agent's final reply is sent back to that
  conversation automatically. It uses this tool only for progress updates while
  it works, and it's switched on there for you.
- **Long messages are cut** to fit the app: 2,000 characters on Discord, 4,096
  on Telegram, 30,000 on Feishu and WeChat, and 40,000 on Slack. Sources the
  agent cites are written out as plain text.

Elsewhere, enable **Social Message** in the **Creative** group of the tool
picker.
