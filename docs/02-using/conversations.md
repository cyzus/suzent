---
sidebar_position: 1
title: Working with your agent
description: How to hand your agent a task, give it what it needs, steer it while it works, and recover when a turn goes wrong.
---

# Working with your agent

Suzent is an agent, not just a chatbot: it reads files, runs commands, searches
the web, and keeps going until the job is done. This page is about working with
it well.

## Hand it a task

Say what you want done and what "done" looks like. "Summarize these three
reports into a one-page brief in `brief.md`" gets better results than
"look at these reports".

- **One job per chat.** A chat keeps its whole history in view, so unrelated
  work in the same chat only adds noise. Start a new chat for a new job, and
  group related chats into a [project](./projects.md).
- **Archive what's finished.** Right-click a chat (or a selection of chats)
  and choose **Archive chat** to clear it out of the sidebar without deleting
  it. Archived chats still show up in search. To list them, hover over
  **Projects** in the sidebar, open the **…** menu that appears, and choose
  **Show archived chats**; they collect under
  **Archived** at the bottom of the sidebar, where **Unarchive chat** brings one
  back.
  The mobile app doesn't list archived chats.
- **Find an earlier chat.** Click the search button at the end of the
  **New chat** row in the sidebar, or press Ctrl+K (⌘K on a Mac). Search covers
  chats, artifacts, memory, projects, scheduled tasks and sessions from other
  coding agents; the tabs at the top narrow it to one kind.
- **Tell it what you know.** Mention constraints, preferences, and where things
  are. What it learns about you is kept in [memory](../03-features/memory/README.md),
  so you don't have to repeat yourself next time.
- **Bigger jobs can run on their own.** For work that takes many steps, set a
  goal with `/goal` and the agent keeps working until it's met. For work that
  should repeat, schedule it. See [Automation](../03-features/automation.md).
- **Take the suggested reply.** After each answer, a guess at your next
  message may appear in grey in the chat box. Press **Tab** or **→** to accept
  it, keep typing to ignore it, or press **Esc** to hide it. The guess is saved
  with the chat, so it's still there when you reopen the chat, restart the app
  or open it on another device, until the conversation moves on. Turn it off
  by opening the **Input Suggestion** row in **Settings → Model Roles**.

## Give it the right material

The agent only sees what you give it.

| You want it to use | Do this |
|---|---|
| A document or image you have | Attach it with **+ → Attach files**, or paste any file or image straight from your clipboard into the message box. It's kept in the project's folder. |
| A file it can already reach | Type `@` and part of the file name to point at it exactly. You can also drag a file or folder from the **Files** panel into the chat, or right-click it and choose **Reference in chat**. |
| Part of an earlier reply | Select the text in the conversation and click **Quote** (or right-click and choose **Quote in chat** in the desktop app). Quotes preserve rendered LaTeX math and can be stacked above the message box until you send; remove any quote with its **×**. |
| Another conversation | Type `@`, choose **Chats**, and select a conversation. Suzent receives its title and reference, then reads its messages only when needed. |
| A folder on your computer | Open it with **+ → Working Dir** for this chat. |
| Something on the web | Just ask. It searches and reads pages on its own, and can use [a browser](../03-features/tools/browser.md). |

The **+** menu in the composer toolbar also gives quick access to **Slash commands** and **Mention a file or chat**. See [Workspace & sandbox](../03-features/filesystem.md) for what the agent can reach and where its files go.

## Pick the model and effort for the job

Each chat has its own model, so you can use a strong model for hard work and a
fast, cheap one for quick questions. The unified model/engine picker in the
composer toolbar groups your **★ Starred** models, provider models, and
**External agents**, with **Thinking** inside the same picker. **Thinking** sets
how long the model reasons first (more effort is slower but more careful),
adapts to what each model supports—hidden for non-reasoning models and shown as
an on/off toggle for toggle-only models—and is remembered per model.

Background work, such as titling chats and saving memories, uses the models you
set in [Model roles](../04-models/model-roles.md), not the chat's model.

## Decide how much it may do alone

Reading is always allowed. Before the agent changes anything, the chat's
permission mode decides whether it asks you:

- **Ask** when you want to see every change, for example in a folder you care
  about.
- **Smart** for everyday work: low-risk actions run, and a reviewer model checks
  the rest.
- **Full Access** only for work you'd be happy to let run unattended.

When it does ask, you can allow once, for the session, or always. See
[Permissions & approvals](../03-features/tools/human-in-the-loop.md).

## Steer while it works

You don't have to wait for a turn to finish. Type while the agent is working
and press Enter to send it as a **Redirect**: the agent keeps what it has done
so far and continues with your correction.

If it isn't a correction, just the next thing to do, press Cmd+Enter (Ctrl+Enter
on Windows and Linux) instead. The message waits under **Queued messages** and
is sent when the turn ends. You can drag queued messages—or use the Up/Down
arrow keys on the handle—to reorder them, edit one (click the pencil or
double-click its text, then Enter to save or Esc to cancel; the queue waits while
you edit), cancel a message, click **Cancel all** to clear the queue, or click
**Send now** to send one right away as a redirect.
You can redirect or stop a single sub-agent the same way, from its box in the
chat.

## Find what it made

What the agent delivered in a chat is collected under **Artifacts** in the side
panel: images it generated or edited, videos and speech it made, files it sent
you, and files it saved into the project library's `artifacts/` folder. Newest
comes first, and a file saved several times is listed once. Images show as
thumbnails you can open full size, videos and audio play right in the panel,
and clicking a file opens it under **Files**. Above a file open there, the
folder button shows it in Finder or File Explorer, and the clipboard button
copies where it is saved on your computer.

Ordinary edits, such as code or notes it changed while working, aren't listed
here; the file tool blocks in the reply show them, and Git status in the chat's
right side panel under **Overview → Environment** counts them when the folder is
a repository. The **Overview** shows how many artifacts there are and the latest
few images.

To see everything it has made across all your chats, click **Artifacts** in the
left sidebar. Files are grouped by project, so pick a project on the left to see
only its files, or filter to images, video and audio, or other files, and search
by file name or chat title. Each file shows the chat that made it; click the chat
name to jump back to that conversation. Files you put in a project's
`artifacts/` folder yourself show up too, marked as in the project library.

## Talk instead of typing

There are two ways to use your voice, with two buttons at the bottom right of
the message box:

- **Dictate** (the microphone) turns what you say into text in the message box,
  so you can fix it before sending. Good for long instructions or anything you
  want to check first.
- **Voice mode** (the waveform) is a live spoken conversation. Good when your
  hands are busy or you want to think out loud.

### Dictate a message

Click the microphone and speak. A bar above the text shows that Suzent is
listening and for how long. Click **Insert text** (or the red microphone) when
you're done: the words are added where your text ends, ready to edit and send.
Press Esc or click **✕** to throw the recording away. A recording stops by
itself after 3 minutes.

In **Settings → Voice & audio → Dictation**, choose **TinyASR** on supported desktops for offline dictation, or pick a speech-to-text model, such as one of OpenAI's
transcribe models or a Gemini model. If you choose **Auto**, Suzent uses your
Cheap or Primary model when that model can hear audio (Gemini can), or a
speech model you starred; it never guesses one for you.
The language is detected from what you say, and Chinese and English can mix.

With a live transcription model, such as Gemini's `transcribe-live` models,
your words show in the bar while you speak, and the finished text goes into
the box when you click **Insert text**. Other models show the text only after
you stop.

### Voice mode

When the message box is empty, the send button shows a waveform. Click it to
start voice mode, and just speak. As soon as you type, it turns back into the
send button. A fast voice model answers you out loud and hands
anything that needs real work to your agent, which does it in the chat as
usual, with its tools, memory, and the chat's permission mode. While it works
you can keep talking: add to the request, correct it, or say "stop". Ask
"what are you doing?" to hear where it stands, or ask it to talk you through
each step as it goes; ask again to turn that off. When it's
done, the voice reads you a short summary and leaves code, links, and long
lists in the chat. **Mute microphone** on the voice bar stops it hearing you
until you click again. To end the call, click the **✕**, or say goodbye and ask
it to hang up; switching to another chat ends it too. With the
[Desktop plugin](../03-features/tools/desktop.md#with-your-voice) on, it can
also look at your screen and use your apps while you talk.

Voice mode needs an OpenAI, Google Gemini, xAI, or DashScope (Qwen) API key. Under
**Settings → Voice & audio → Realtime voice** you can pick the model, its
voice (from the provider's list, or a **Custom voice ID**), and how sensitive
it is to speech. **Speaking style & tone** tells it how to sound, for example
"warm, calm, concise"; with OpenAI you can also set the **Speaking speed**.
Click **Preview** to hear the voice before you save. If Suzent hears its own voice from
your speakers, set sensitivity to **Low** (Gemini only), or use headphones.

### Start voice mode without clicking

Under **Settings → Voice & audio → Hands-free start**:

- **Wake word.** Turn it on and Suzent listens for a phrase such as
  "你好 Suzent" or "Hey Suzent", then starts voice mode in the chat you have
  open. The listening happens on your computer with a small offline model;
  no audio leaves it until voice mode starts. While it is listening, the
  empty message box reads "Type, or say …" with your phrase; if it can't
  listen, a line under the message box says why. The first time you turn it on, Suzent installs the Wake
  word plugin and downloads its model (about 25 MB together). Type a phrase
  and press Enter to add it, up to 8; phrases can be Chinese, English, or
  mixed. If an English word has no known pronunciation, its phrase turns red.
  Raise the sensitivity if it misses you, lower it if it wakes by mistake. It
  listens only while Suzent is open, and only while the Wake word plugin is
  installed: removing it under **Settings → Plugins** stops the listening.
- **Voice shortcut** (desktop app). Click the box and press a key combination,
  such as Ctrl+Shift+Space (⌘⇧Space on a Mac), to start or end voice mode from
  any app. **Remove** turns it off. Hovering the voice mode button reminds you
  of the shortcut and the wake phrase.

## When a turn goes wrong

| What happened | What to do |
|---|---|
| The answer missed the point | Edit your last message and resend it, or **Retry**. The conversation is rolled back to before that turn and runs again. Files the agent changed stay as they are. |
| The file edits are wrong | Ask the agent to put them back, or restore them yourself, for example with Git. Retry doesn't undo file changes. |
| You want to try another direction and keep this one | **Branch from here** under any reply starts an independent copy from that point. |
| The chat has drifted too far | Start a new chat. Memory and the project folder carry over. |
| The model stopped responding or the connection dropped | Usually nothing: Suzent sends the request again by itself, up to three times, and says so in the reply. Work the agent already finished is kept. If it still fails, the message under the reply says why; fix that and press **Retry**. |

Only the most recent turn can be retried or edited. If the chat's folder is a
Git repository, the chat's right side panel shows its branch under
**Environment**, and the **Git Status** card at the bottom shows how many files
have changed; click it to see which. When the agent pushes a branch or opens a
pull request, the card also shows the pull request with its checks and review
state, and a pull request link in a reply shows whether it is open, merged,
closed or a draft. Right-click that link to open it on GitHub, copy it, or
refresh its status. See
[Retrying the last turn](../03-features/filesystem.md#undoing-the-last-turn-retry).

## Bring in another coding agent

A chat can be answered by Claude Code, Codex, or another installed coding agent
instead of one of your models: choose it under **External agents** in the
unified model/engine picker. In a new chat it simply takes over. In a chat that
has already started, switching between your models and another agent (or between
two agents) asks to **Create branch**: the original chat stays as it is, and a
new branch carries the whole conversation over to the new one. When an external
agent offers settings of its own, its model and effort controls sit inside the
engine picker, while its mode selector sits next to **+** in the composer
toolbar. See [Devices & other agents](../03-features/nodes.md#use-suzent-from-your-editor-acp).

All typed commands are listed in [Slash commands](../07-reference/slash-commands.md).
