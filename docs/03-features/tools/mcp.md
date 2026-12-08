---
sidebar_position: 12
title: MCP servers
description: Connect tools from any MCP server, by URL or by the command that starts it, and choose which conversations use them.
---

# MCP servers

Suzent can use tools from any [MCP](https://modelcontextprotocol.io/) server,
such as a database, an issue tracker, or a company API. A server is either a web
address (URL) or a program on your computer that Suzent starts (stdio).

For built-in hosted services (Google Calendar, GitHub, Notion, Linear,
Cloudflare, and Stripe), see [Services](./services.md).

## Adding a server

### From the MCP Registry

You can browse and install servers from the **GitHub** and **Official** MCP
registries without typing commands or URLs by hand:

- Open the unified **Plugins** page, click **Browse → Connections** to search
  the registries, and manage installed connections under **Plugins →
  Connections**.
- Or open **Settings → Services** and expand **Discover MCP Registry** under
  **Custom MCP servers**.

Choose a server, pick its remote or package install option, fill in any
required variables or headers, and add it.

### Manually (URL or Stdio)

1. Open **Settings → Services** and, under **Custom MCP servers**, click **Add** on the **Add new server** card (or click **Add → Custom connection** on the **Plugins** page).
2. Choose **URL** or **Stdio** and, if you like, type a **Name (optional)**.
   Without one, Suzent uses the URL's host or the command.
3. Fill in the details for that kind of server:

| Kind | What to enter |
|---|---|
| **URL** | The server's address, such as `https://host/path`, plus any headers it needs, written as `Header-Name=value` and separated by commas. Use this for an API key, for example `Authorization=Bearer abc123`. |
| **Stdio** | The command that starts the server (such as `uv`, `npx`, or `python`), its arguments separated by commas, and any environment variables as `KEY=value, KEY2=value2`. |

4. Click **Add Server**. Suzent connects right away and shows **Reachable** with
   the number of tools it found, or **Unreachable** with the reason. The server
   is saved either way. It starts out off, so its tools reach the agent only
   after you turn it on (see below).

## Testing and editing

Each server in **Configured Servers** has three icon buttons, **Test**, **Edit**,
and **Remove** (hover to see their names). **Test** connects again and lists the server's tools.

A stdio server started with `npx` or `uv` may download its package the first
time it runs, so the check made when you add it can time out. Suzent keeps
installing it in the background, and the server shows **Preparing: installing
on first launch** until it is ready. You can also wait a minute and click
**Test**, which allows more time.

A server that can't start or can't be reached doesn't stop your chats. Its
card shows **Unreachable** with the reason, the agent works without its tools,
and Suzent tries it again on the next message.

## Choosing where a server is used

The switch next to each server in **Settings → Services** (or **Plugins →
Connections**) turns it on or off. You can also flip integrations from a chat:
open the sidebar, choose the **Tools** tab, and look below the built-in tools
— connected built-in services appear under **Services**, and servers you added
appear under **Custom MCP**. Flipping a server there changes the same switch in
Settings. Click the expand arrow on any service or server row to inspect its
available tools.

[Chat apps](../../05-chat-apps/README.md) can use a different set: in
**Settings → Social Channels**, under **MCP Servers**, pick **Custom** instead of
**System Default** and choose the servers.

## How the agent uses MCP tools

Every tool from an enabled server is available to the agent, named after the
server so you can tell where it came from. Individual MCP tools don't have
separate checkboxes in the tool picker — they follow their server's switch —
though you can expand a server's row in the **Tools** tab to inspect what it
offers.

MCP tools go through the same [permission checks](./human-in-the-loop.md) as
Suzent's own tools. A tool the server marks as read-only runs straight away.
Any other tool asks you first in Ask mode, is reviewed in Smart mode, and runs
without asking in Full Access. You can always allow or deny a tool when it
asks, as with any other tool. A server decides for itself which of its tools it
calls read-only, so only add servers you trust.

## From the command line

`suzent mcp` lists, adds, tests, enables, disables, and removes custom servers,
using the same list as Settings. You can also expose Suzent itself to other AI
apps (such as Claude Code, Codex, or Cursor) with `suzent mcp serve`, and print
or install the companion skill with `suzent mcp skill` (use `--dir` to install
into an agent's skills folder). See
[Use Suzent from other agents](../other-agents.md) and
[Command line](../../07-reference/cli.md#mcp-servers).
