---
sidebar_position: 11
title: Services
description: Connect built-in hosted services like Google Calendar, GitHub, Notion, Linear, Cloudflare, and Stripe with credentials kept in your system keychain.
---

# Services

Services are built-in integrations with external apps you already use, connected
through each provider's official MCP server. Set them up in **Settings →
Services** or from the unified **Plugins** page.

**Sovereign credentials.** Sign-ins, tokens, and OAuth credentials stay on this
computer in your operating system's keychain and are never shown to the agent.
Read-only actions run straight away; changes to your data still go through your
normal [permission mode](./human-in-the-loop.md).

## Available services

| Service | What the agent can do | Sign-in method | Tool prefix |
|---|---|---|---|
| **Google Calendar** | Check availability and manage personal events | Bring your own Google Desktop OAuth client | `google_calendar_` |
| **GitHub** | Work with repositories, issues, and pull requests | Fine-grained personal access token | None |
| **Notion** | Search and edit your Notion workspace | One-click browser OAuth | None |
| **Linear** | Read and update Linear issues and projects | One-click browser OAuth | None |
| **Cloudflare** | Look up and change DNS, Workers, R2, and the Cloudflare API | One-click browser OAuth | `cloudflare_` |
| **Stripe** | Look up customers, payments, and subscriptions, and make approved changes | One-click browser OAuth | `stripe_` |

Services whose hosted servers expose generic tool names are prefixed so you and
the agent can tell where each tool came from.

**Email** also lives under **Settings → Services**, though it connects directly
to your mailbox over IMAP/SMTP instead of a hosted MCP server; see
[Email](./email.md). For any other MCP server, see [MCP servers](./mcp.md).

## Connecting a service

Open **Settings → Services** (or open **Plugins**, click **Browse → Plugins**,
and add the service there), click **Add** on the service you want, and then
connect your account. How you sign in depends on the service:

### One-click browser sign-in (Notion, Linear, Cloudflare, Stripe)

1. Click **Sign in** on the service card.
2. Finish signing in and granting access in the browser window that opens.
   For **Stripe**, Stripe's consent page lets you choose the account (sandbox
   or live) and what the agent may do there.
3. Return to Suzent; the card updates to **Connected**.

### Personal access token (GitHub)

GitHub does not support automatic OAuth registration for desktop apps, so you
give Suzent a fine-grained token whose permissions bound what the agent can do:

1. Click **Create a token** on the GitHub card (or open GitHub's fine-grained
   personal access token page) and choose only the repositories and permissions
   you want the agent to have.
2. Paste the token into the field on the GitHub card and click **Save**.

### Google Calendar (Desktop OAuth client)

Google's personal Calendar MCP endpoint requires your own Desktop app OAuth
client credentials. You can supply them in any of three ways:

1. **Enter Client ID and Secret:** Click **Get credentials** on the Google
   Calendar card to open Google's quick setup wizard, select or create a
   project, name the client (keep **AI-powered agent** checked), and click
   Continue. Paste the **OAuth Client ID** and **OAuth Client Secret** into the
   card and click **Sign in**.
2. **Import Desktop OAuth JSON:** If you downloaded a Desktop app credential
   JSON from Google Cloud (not a Web app credential), click **Import JSON** to
   fill the fields, then click **Sign in**.
3. **Environment variable:** Set `SUZENT_GOOGLE_CALENDAR_CLIENT_FILE` to the
   path of your downloaded Desktop app OAuth JSON file before starting Suzent,
   then click **Sign in**.

Your client credentials are stored in your system keychain; use **Change
credentials** or **Clear credentials** on the card if you need to replace or
remove them.

To disconnect any service later, click **Disconnect** on its card (or **Remove**
to disable the plugin completely).

## Using services in a chat

Once connected, each service appears in the right sidebar's **Tools** tab under
**Services** (marked with a **Plugin** badge).

- **Turning a service on or off:** Click its row in the **Tools** tab to toggle
  it. That switch applies globally across chats and stays in sync with
  Settings.
- **Inspecting available tools:** Click the expand arrow at the right end of a
  service row to see the tools it provides. Tools appear once the agent has
  connected to that service.
