---
sidebar_position: 12
title: Use Suzent from other agents
description: Let Claude Code, Codex, Cursor and other AI apps on your computer use your Suzent memory and past chats, and notify you, with the permissions you choose.
---

# Use Suzent from other agents

Suzent knows who you are, what you prefer, what worked last time, and what you
have talked about. Other AI apps you use can draw on that too, so you don't have to
explain yourself again in Claude Code, Codex or Cursor. They can also tell you
through Suzent when a long job has finished.

Your data stays sovereign. The other app talks to the Suzent running on the same
computer, Suzent stays the only one that keeps your files, and you choose what each
app may do. Keep in mind that whatever an app reads is sent to that app's own AI
model.

## Connect an app

Suzent needs to be running. Then add it to the app as an MCP server.

**Claude Code**

```bash
claude mcp add suzent -- suzent mcp serve
```

**Codex**

```bash
codex mcp add suzent -- suzent mcp serve
```

**Gemini CLI**

```bash
gemini mcp add suzent suzent mcp serve
```

**Cursor, Claude Desktop, Windsurf and others** keep their MCP servers in a JSON
settings file: `~/.cursor/mcp.json` for Cursor, and for Claude Desktop the file
that **Settings → Developer → Edit Config** opens. Add this:

```json
{
  "mcpServers": {
    "suzent": { "command": "suzent", "args": ["mcp", "serve"] }
  }
}
```

**Any other MCP app**: add a local (stdio) server with the command `suzent` and the
arguments `mcp serve`.

These examples are also in **Settings → External Agents → Other agents (MCP)**, each
with a button to copy it.

## Choose what apps may do

In **Settings → External Agents → Other agents (MCP)**, turn each one on or off.
The switches apply to every app you connect.

| Switch | Tools the app gets | Starts |
|---|---|---|
| Search your memory | `memory_search` finds memories by meaning; `memory_profile` reads who you are, your preferences and key facts. | On |
| Save memories | `memory_remember` adds a memory. | Off |
| Search past chats | `chat_search` finds your earlier conversations with Suzent; `chat_read` reads one. | Off |
| Send you notifications | `notify_user` shows a Suzent notification, for example "tests passed". | Off |

When something is off, the app is told it isn't allowed and carries on without it.

**Saved memories** are marked with the app that wrote them, such as `claude-code`,
so you can always tell them apart from what you said to Suzent yourself. Suzent files
them into your notes like everything else, and what you tell Suzent directly still
wins if the two disagree. An app can only add: it can't change or delete anything
that is already there. To correct a memory, tell Suzent.

**Notifications** show up like Suzent's own, with the app's name, and stay in the
Mailbox. They don't start any work in Suzent.

## Teach the app when to use Suzent

The tools work on their own, but a skill tells the app when to look things up, when
to save, and when to notify you. Install it for Claude Code with:

```bash
suzent mcp skill --dir ~/.claude/skills
```

For Codex, use `--dir ~/.codex/skills`. Run `suzent mcp skill` without `--dir` to
print the skill and paste it wherever your app keeps its instructions.

## Other ways to connect

- To use Suzent itself as the agent inside an editor such as Zed, see
  [**Editor connections**](./nodes.md#use-suzent-from-your-editor-acp) on the
  same settings page (`suzent acp`).
- To let Suzent drive Claude Code or Codex for you, add them under
  **Settings → External Agents**.

## Troubleshooting

**"Cannot connect to Suzent server"**: start Suzent first, with the app or
`suzent start`.

**"Suzent has not allowed this for other agents"**: turn on the matching switch in
**Settings → External Agents → Other agents (MCP)**.

**The app says `suzent` is not found**: the app can't see the `suzent` command.
Use its full path instead. Run `which suzent` (macOS and Linux) or `where suzent`
(Windows) in a terminal to find it.

Apps on another computer can't connect yet. The server only talks to the Suzent on
the same machine.
