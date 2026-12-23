---
sidebar_position: 15
title: Circles
---

# Circles

Circles are enoxian's shared groups (chat, shared folder, tasks), shown in
Suzent as native group chat. Suzent does not implement any of the transport:
enoxian's daemon does the peer-to-peer sync (iroh QUIC) and group encryption
(MLS). Suzent is a client of the daemon's loopback API, the same way
[enoxian joining the identity](./enoxian-link.md) already is.

## Pieces

- **`plugins/circles/`**, off by default.
  - `daemon.py` finds `enox` (`SUZENT_ENOX_BIN`, then `PATH`, then the
    installer's folders) and starts it with `enox start`, then waits for
    `GET /circles` to answer. Address and token come from
    `suzent.identity.enoxian_local` (`ENOXIAN_API`, `ENOXIAN_HOME`,
    `~/.enoxian/api.token`).
  - `routes.py` serves `/plugins/circles/api/<path>` and forwards each call to
    the daemon. The set is an allowlist: status, start, list, create
    (`/api/init`), join (`/api/enter`), info, chat (read and post), stream,
    who, members, files, tasks, channels, agents (`/api/agent-cards`),
    activity (`/api/chat/activity`, read) and invite. The daemon API's agent,
    push and member-management routes are not reachable through Suzent.
  - The circle id is a query parameter (`?circle=`), checked against
    `^[A-Za-z0-9_-]{1,128}$`, because plugin routes match exact paths.
  - Posting ignores any `agent_id` the page sends and uses the daemon's own
    name for this device (`/circles/{id}/api/status`).
  - Posting to `activity` only sets this person's typing flag, again under
    the daemon's own name; agent states are written by the daemon itself.
  - `stream` proxies `/circles/{id}/api/chat/stream` (server-sent events of
    `CircleEvent` JSON) without parsing it.
- **Auth.** Plugin APIs need loopback or a full-access token. Because the
  browser's `EventSource` cannot set headers, `/plugins/<id>/api/stream` may
  carry its token in the query string (`auth_boundary.is_plugin_event_stream`).
- **Frontend** (`frontend/src/components/circles/`).
  - `CirclesProvider` sits at the app root so the sidebar can show unread
    counts. It checks status once at start (a 404 means the plugin is off),
    then every 30 s only while the page is open or the daemon is running. It
    opens one `EventSource` per circle, re-fetches the chat on every (re)open
    to catch up, and merges by message id. Last-read times are kept per circle
    in `localStorage`.
  - `CirclesSidebar` replaces the chat list in the left sidebar while
    `mainView === 'circles'`, the same swap the Settings navigation uses.
  - `CirclesView` is the setup screen (plugin off, `enox` missing, daemon
    stopped, no circles) or the chat with a read-only side panel.

## Testing locally

Two daemons and one Suzent on one machine:

```bash
HOME=/tmp/b enox daemon run --port 36522 &
HOME=/tmp/a SUZENT_DATA_DIR=/tmp/data SUZENT_ENOX_BIN=$(which enox) suzent serve
```

Turn Circles on in the UI (this starts daemon A on 36521 under `/tmp/a`),
create a circle, `POST /plugins/circles/api/invite?circle=<id>`, then
`HOME=/tmp/b enox enter <invite_uri>` and restart daemon B. Messages posted on
either side appear on the other.
