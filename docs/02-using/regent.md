---
sidebar_position: 3
title: Suzent Regent, the agent at the top of the sidebar
description: Talk to Regent to see every project at once, hand work to project sessions, and hear only about what needs you.
---

# Suzent Regent, the agent at the top of the sidebar

**Suzent Regent**, or Regent for short, sits above your chats in the sidebar. It is the one conversation
that watches all of your projects: you tell it what you want done, it hands
the work to a session in the right project, follows up while you are away,
and tells you when something needs your decision.

Use it when you don't want to open each project to see where things stand,
or when you want to say "get this done" and come back later.

## How it differs from your other chats

| | Regent | A chat in a project | A chat in Home |
|---|---|---|---|
| How many | Exactly one, always there | As many as you like per project | As many as you like |
| What it can see | Every project, its sessions and tasks | Its own project | Its own conversation |
| Does the work itself | No: it hands work to project sessions and follows up | Yes: edits files, runs commands, uses your tools | Yes, with the tools you pick |
| Reaches out to you | Yes: check-ins, reminders, and anything waiting on you | Only in its own chat | Only in its own chat |
| Tools | A fixed set, shown in its **Tools** tab | The ones you pick | The ones you pick |

The short version: chats in a project do the work; Regent keeps track of all
of it for you.

## Hand it work

Tell Regent what you want, and which project it belongs to if that isn't
obvious. It either:

- **sends the work to a session already in that project**, waking it up with
  your request, or
- **starts a new session in the project** to take it on, with a task on the
  project's task list.

It can also hand the work to a coding agent you've set up under
**Settings → External Agents**, such as Codex or Claude Code: say "have Codex fix
this in the website project" and Regent starts a session in that project that
runs on Codex.

It can also message Suzent on your other paired devices, for example to run
something on your laptop. It sends the message and moves on; the reply comes
back to it later.

Regent forwards your words verbatim in hand-offs, so your request shows up at
the start of the session and you can open it any time to see what was asked.
The session then works on its own. When it finishes, or gets stuck on something
only you can answer, it reports back to Regent, and Regent tells you.

:::caution
Sessions that Regent starts run in **Smart** mode: low-risk actions go ahead,
and the security model reviews the rest using that delegated brief as scope
(overridden if you speak directly in the session), asking you when needed.
Your deny rules and the built-in safety checks apply as usual. To have a
session ask before every change, open it and switch its mode to **Ask**. See
[Permission modes](../03-features/tools/human-in-the-loop.md#permission-modes).

Sessions on a coding agent start in **Ask** mode instead, since there is no
security model to review their actions. Open the session to approve what it
asks; a request nobody answers is denied after a while, and the agent reports
that back.
:::

## See what's going on

The first time you look at Regent each day, a short brief under the conversation
lists what finished or moved on since the last day you were here, with each
session's pull request. Click an item to open its session. Once you
write to Regent, the brief moves to the bottom of the to-do panel on the right,
folded. Click it there to read it again.

The Regent card in the sidebar shows, at a glance, how many chats are
**waiting on you** and how many are **running**.

Projects and chats holding something that waits on you get a badge in the
sidebar too.

Regent can also look through your [Mailbox](../03-features/mailbox.md#ask-regent-about-it):
ask it what came in, and it can send an event on to a project or to you.

Regent sits at the very top of the sidebar, above everything else, like a
pinned contact; **New chat** and **Search** sit just above your projects. Open
Regent and the left sidebar switches to Regent's console: a hero card with
**Back** (or `Esc`) that shrinks as you scroll, and two tabs. **Threads** lists
the chats in your projects by last activity, with search and a project filter;
each row is the chat's state, title, project and time, and where its pull
request stands if it has one. **Projects** lists
your projects. Clicking a session lets you peek it beside Regent or switch to
it. The header shows Regent's name and a small tag for what needs you; with the
sidebar collapsed, Regent's picture takes the logo's place in the header.

The left side tells you where things are; Regent's side panel on the right tells
you what to do next. It has two tabs:

- **To do** lists what is yours to deal with, one item per chat, in two groups:
  **Needs your answer**, where work has stopped until you reply, and **Ready for
  you to look at**, where the work is finished but you should see it or pick
  what happens to it. The first item is open and shows the question, where the
  work stands, and what you need to decide: a comparison, a chart, or a short
  list of facts, taken from what the chat last showed you. Click another item to
  open that one instead.

  When the chat's question has clear answers, they are buttons, with the
  suggested one first. Clicking one sends it to that chat as your reply and the
  work goes on; replying in the chat yourself does the same. **Already handled**
  and **Seen it** take an item off without a reply. In the session itself, the
  question appears below the latest reply. Pick an option to add it to your
  draft, then edit and send it when ready. Expand a long option to read it in full.

  Below them, **Suggested next** holds up to three things Regent thinks are
  worth starting, each with its reason. Nothing begins until you press
  **Start**, which hands it to Regent as if you had asked for it. **Not this
  one** removes it, and Regent won't suggest the same thing again for two weeks.

  While you peek a session, **Back to to-dos** shows how many are left.
  Filtering the left list to one project filters this list too.
- **Runtime & Context** shows Regent's workspace, instructions, memory,
  scheduled wake-ups, heartbeat, and context window.

Artifacts and the Mailbox have their own pages, at the bottom of the left
sidebar.

### The board

The **Tasks** side panel on Regent's chat lists the chats in your projects by
where they stand for you. Pick one project from the dropdown to narrow it down.

- **Waiting on you**: the chat asked you something, wants a tool approved, has
  a task stuck on you, or its last reply leaves the next move to you.
- **Running**: it's working right now.
- **Idle**: nothing is happening and nothing needs you.
- **Resolved**: you marked it done. This group starts folded.

Each row shows the project, what the chat needs from you when it waits, and a
one-line note on where the work stands. Idle and resolved chats leave the board
after a week without activity.

You decide when a chat is resolved: right-click it on the board and choose
**Mark resolved**, or open it from the board and click **✓** next to its title
in the header. Resolving doesn't touch the chat's tasks. If the chat starts
working again or needs you again, it leaves **Resolved** by itself.

Suzent's **Decision** model (**Settings → Model Roles**) reads the end of each
reply to tell whether the chat is waiting on you, to write the one-line note,
and to fill in the to-do item.

Regent's picture tells you its state at a glance, here and on the sidebar card:

- **Still:** nothing needs you.
- **Eyes scanning:** it's checking in on sessions or answering you.
- **Orange gem:** something is waiting on your decision.
- **A small nod:** it just said something new.

If your system is set to reduce motion, the picture stays still.

Open a session from the board and Suzent switches to it: the sidebar opens
that session's project and briefly highlights it, and the header reads
**Regent / session title**. Click **Regent** there to go back.

## It checks in on its own

Regent has a [heartbeat](../03-features/automation.md#heartbeat) that is on from
the start and runs every 30 minutes. A check-in looks for sessions that have
stalled, for questions you haven't answered in a while, and for finished work
you haven't looked at after a few hours. When your sessions have moved on and
**Suggested next** on your to-do panel is empty, it also looks for work worth
starting and puts it there, without messaging you about it. It does this at most
every three hours. When everything is fine, it stays quiet and nothing is
added to the chat. If it nudged a stalled
session along the way, the check-in stays in the chat so Regent remembers it,
but you aren't notified.

To change what it looks for, edit `heartbeat.md`, change the interval, or turn
heartbeat off from the heartbeat indicator popover in the top header (you can
also toggle it in the **Environment** side panel). Turning it off sticks.
Regent looks for finished work and suggestions whatever your `heartbeat.md` says.
If you don't want that, write it there, for example "don't suggest next steps":
your list wins.

During its heartbeat, Regent also automatically summarizes unread
[Mailbox](../03-features/mailbox.md) notifications once 5 or more pile up.

The [memory organizer](../03-features/memory/README.md) also reports to Regent
after it tidies your notebook, when it notices something worth your attention,
such as lessons that could become a skill. Regent weighs these like any other
report and only brings you what matters.

## Reminders and follow-ups

Ask Regent to remind you of something, or to check back on some work later:

> Remind me at 5pm to send the weekly update.
>
> Check on the docs rewrite in an hour and tell me if it's stuck.

A **reminder** always tells you. A **check** only tells you if there is
something worth saying. Both are listed under **Scheduled wake-ups** in
Regent's **Tools** tab, where you can cancel them.

When Regent says something while you are elsewhere, its card shows the new
message and desktop notifications fire one by one (they are skipped when Regent
is already open on screen). When several sessions report back at the same time,
Regent batches those reports into a single turn.

Regent keeps its replies short—using multiple short bubbles and emoji reactions
on desktop as well as on your phone—and only brings you what needs you. When a
session reports back or finishes and there is nothing for you to do, Regent
notes it in the chat as **Nothing needed from you**, without a notification or
an unread badge. Work that is blocked on you always notifies you, and so does
a session that stops to wait for you or fails while running in the background.

Each notification arrives on its own. There's no popup for the chat or the
Mailbox you already have on screen. When five or more Mailbox notifications pile
up unread, Regent's next check-in sums them up for you.

## What it remembers about working with you

Regent keeps its own short notes on how you want it to work: what to bring to
you and what to handle itself, what counts as urgent, when not to disturb you,
which project you mean by a nickname, and how you like your reports. Tell it a
rule ("don't ping me about tests failing, just restart them") and it writes it
down; it also notes rules you keep repeating.

The notes start with empty sections, **Bring to the user**, **Handle without
asking**, **Don't disturb**, **Project names**, and **Reports**, and each rule
goes under the one it belongs to. Regent reads them at the start of every turn.
They never hold project or task status, which it looks up fresh each time; for
what a project is about, it reads a line from that project's own context
instead of keeping a copy. To read or change them
yourself, open Regent's **Context** tab and click **Edit**.

What it learns about *you* in general goes to your
[memory](../03-features/memory/README.md), like any other chat.

## What it won't do

Regent can open a file, search the web and your memory, and read what your
sessions have done. Apart from its own notes it can't edit files, and it can't
search through your files, load skills, run commands, or use MCP servers. The
tool picker doesn't apply to it; its **Tools** tab lists everything it has. That keeps one agent with a view of every
project from making changes in all of them at once: the work happens in a
project session, where you can see and steer it.

Regent sees all recent and active project chats on the board (including ACP
sessions it started), along with their status, summary, and the last thing you
said there. **Social** chats and chats that have been idle or resolved for over
a week are excluded.

## Regent on your phone

The iOS and Android apps show Regent above your other conversations when your
phone has **All conversations** access. It is the same Regent conversation as on
your computer, with the same history and project context. Opening Regent for the
first time also sets up its usual check-ins.

The crowned mark moves while Regent works. An orange gem means something needs
you, and a badge shows unread messages. Regent's separate replies and reactions
appear in the conversation, alongside expandable activity and tool approvals.
Animations pause in the background and respect reduced-motion settings. The
chats Regent's board tracks lead the phone's **Recent** list, under **Waiting on
you** and **Running**, with **Resolved** folded at the end of the list.

Open Regent on your phone to see the **Daily brief** when conversations have
moved forward. Tap a summary to open its conversation. After you write to
Regent, open **Tasks** and expand the brief there. The day starts at 5 a.m.
on your phone. The brief uses the conversation history loaded on your phone
and shows up to five updates from the past week.

Under **Tasks**, **Ready for review** lists finished work that needs your
attention. **Suggested next steps** shows what Regent recommends and why.
Tap a suggestion to add the full request to your Regent draft. Your existing
text stays in place. Review or edit the draft before sending. Sending the
suggestion alone unchanged starts it. If you edit it or combine it with
other text, it goes out as a regular message.

To start immediately, press and hold a suggestion and choose **Start**.
To dismiss it, swipe left and tap **Not this one** on iOS or **Dismiss** on
Android. Starting requires permission to send messages. Dismissing requires
permission to manage conversations. If neither action appears, check your
phone’s permissions and update Suzent on your computer.

When a conversation offers replies, tap one below the last message or on
the board to add it to the conversation’s draft. You can edit it before
sending. Phones with access to selected conversations can use reply cards
inside those conversations if they have permission to send.

Phones restricted to selected conversations cannot open Regent, because Regent
can read and coordinate work across projects. Sending, stopping and approving
still require their corresponding phone permissions. Your computer must be
running and reachable. To hear about chats that wait on you while the app is
closed, turn on [alerts on your phone](../03-features/mobile.md#get-alerts-on-your-phone).

Regent's phone conversation accepts text. Attachments and ordinary conversation
actions such as moving, deleting or branching Regent are unavailable. Use the
project conversation when you need those actions. The offline demo includes a
Regent example with scripted replies.

**New conversation** opens an independent chat even while Regent is working or
waiting for approval. Its existing work continues; return to Regent to follow up.

Completed replies keep the answer visible and fold the process under **Worked
for…** (or **Activity** when timing is unavailable). Expand it to inspect the
activity timeline, then open individual tools for their input, output and status.
Running tools animate while the app is visible.
