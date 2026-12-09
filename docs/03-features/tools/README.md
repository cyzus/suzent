---
sidebar_position: 1
title: Tools
description: What your agent can do, how to choose which tools a chat may use, and where to read about each one.
---

# Tools

Tools are the actions your agent can take: reading and writing files, running
commands, searching the web, driving a browser, and more. You choose which
ones each chat may use, and anything that changes your files or the outside
world asks first (see [Permissions & approvals](./human-in-the-loop.md)).

## What's available

| Group | What the agent can do | Read more |
|---|---|---|
| **Filesystem** | Read files, including PDFs and Office documents, write and edit them, and find files by name or content. | [Files](./files.md) |
| **Shell** | Run commands, or start long ones in the background and check on them later. | [Commands](./shell.md) |
| **Web** | Search the web, read pages, and drive a browser. | [Web search & pages](./web.md), [Browser](./browser.md) |
| **Desktop** | Read and operate native apps on this computer. Off until you install the Desktop plugin and agent-desktop. | [Desktop apps](./desktop.md) |
| **Orchestration** | Hand work to helper agents and load [skills](../skills.md). | [Sub-agents](./sub-agents.md) |
| **Tasks & goals** | Track tasks, pursue a goal across many turns, and schedule its own follow-ups. | [Tasks & planning](./tasks.md) |
| **Interaction** | Ask you a focused question, show tables, forms, and buttons you can answer, and hand you finished files. | [Questions, canvas & messages](./interaction.md) |
| **Creative** | Generate and edit images, make videos, speak, and send messages through your chat apps. | [Images, video & speech](./media.md) |
| **Memory & recall** | Search what it remembers and find past conversations. | [Memory](../memory/README.md) |
| **Services** | Connect Google Calendar, GitHub, Notion, Linear, Cloudflare, and Stripe with credentials kept in your system keychain. | [Services](./services.md) |
| **Email** | Search and read your mailboxes, save drafts, and send after you approve. | [Email](./email.md) |

Tools from custom [MCP servers](./mcp.md) you add appear alongside these.

To let the agent batch many look-ups in one step, turn on [Code mode](./code-mode.md).

## Choosing tools for a chat

Open the right sidebar with **Open Sidebar** and go to the **Tools** tab. Tick a
group to switch all its tools on or off, or tick tools one by one.

A sensible set is on by default: web search, files, commands (except **Restart
Suzent**, which starts off), tasks and goals, image generation and editing,
sub-agents, memory search and updates, and past session search. Six tools are
always on: **Read File**, **Glob**, **Grep**, **Skill**, **Ask Question**, and
**Send File**.

You don't have to switch everything on up front. When a task needs a tool
that's off, the agent can find it and turn it on for that chat by itself. Those
tools show an **AI** mark, with a **Deactivate** button if you'd rather it
didn't. A tool the agent turns on still asks for approval as usual.

The shell command tools (**Run command**, **Start command**, **Check command**,
**Stop command**) and **Social Message** are the exception: when you switch them
off, they show **Off** and the agent can't turn them back on.

### Denying a tool

Switching a tool off only keeps it out of the way. To make sure a chat never
uses a tool, press the **⊘** button at the end of its row. The tool shows
**Denied**: the agent can't use it, can't find it by searching, and neither
can any helper agent it starts. Press **⊘** again, or tick the tool, to allow
it again. The always-on tools can't be denied. A denial applies to that chat
only, and while a chat has any denied tools it can't hand work to an
[external ACP agent](./sub-agents.md), whose own tools Suzent can't restrict.
