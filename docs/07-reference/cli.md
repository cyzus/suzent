---
sidebar_position: 1
title: Command line
description: Every suzent command you can run in a terminal, grouped by what it is for, with its most useful options.
---

# Command line

Suzent installs a `suzent` command. Everything the desktop app does can also be
started, checked, or changed from a terminal. Add `--help` to any command to see
all of its options, for example `suzent cron add --help`.

| Option | What it does |
|---|---|
| `--version`, `-V` | Show the installed Suzent version. |
| `--verbose`, `-v` | Print detailed logs while the command runs. |
| `--help` | List commands, or the options of one command. |

Most commands talk to a running Suzent. If one reports that it can't reach the
server, start Suzent first with `suzent start` or the
[background service](../03-features/automation.md#keep-suzent-running-in-the-background).

## Running Suzent

| Command | What it does | Key options |
|---|---|---|
| `suzent start` | Open the desktop app. It runs in the background, so your terminal is free again once it has started. | `--port`, `--debug` |
| `suzent stop` | Stop the Suzent server running on this computer, even one that is still starting. It asks the server to shut down cleanly and ends it, with any programs it started, only if it has not stopped after about 20 seconds. | `--port` |
| `suzent restart` | Stop Suzent, then start it again. | `--port`, `--debug` |
| `suzent serve` | Run the Suzent server in this terminal without the desktop window. Press Ctrl+C to stop it. It won't start while the desktop app's own server is running. | `--host`, `--port`, `--debug` |
| `suzent web` | Open Suzent in your web browser. Uses the background service, and offers to install it if it isn't installed yet. | `--no-open`, `--install` / `--no-install`, `--foreground`, `--debug` |
| `suzent ui` | Open only the desktop window, connecting to a server that is already running. | `--port`, `-p` |
| `suzent logs` | Show the log of a Suzent process started from the terminal. | `--desktop`, `--follow` / `-f`, `--lines` / `-n` (default 200) |
| `suzent doctor` | Check that the tools Suzent needs are installed. | |

The default port is `25314`. Set the `SUZENT_PORT` environment variable to
change it for every command.

`suzent web --foreground` runs a one-off server in the terminal instead of the
background service. Only then do `--port`, `--host`, and `--debug` apply. Binding to
anything other than `127.0.0.1` exposes Suzent to your network.

`suzent logs --desktop` shows the desktop app's log. Without an option,
`suzent logs` shows the log of a server started in development mode. The
background service keeps its own log; see `suzent service logs` below.

## Background service

The background service keeps Suzent running after you quit, so scheduled
tasks and chat apps keep working. The same switch is in
**Settings → Background Service**. See
[Keep Suzent running in the background](../03-features/automation.md#keep-suzent-running-in-the-background).

| Command | What it does | Key options |
|---|---|---|
| `suzent service install` | Install the service, start it at sign-in, and start it now. | `--no-start` to install without starting |
| `suzent service uninstall` | Stop and remove the service. Your data is kept. | |
| `suzent service start` | Start the installed service. | |
| `suzent service stop` | Stop the service. | |
| `suzent service restart` | Restart the service. | |
| `suzent service status` | Show whether it is installed, running, and ready, and how much memory it uses. | `--json` |
| `suzent service run` | Run the service in the foreground for debugging or external supervision. | |
| `suzent service doctor` | Diagnose a service that won't start. | |
| `suzent service logs` | Print where the service log file is. | |

## Updating

See [Updating Suzent](../01-getting-started/updating.md) for details. The desktop app
updates itself, so in an app installed with the desktop installer or the setup
command, `suzent update`, `suzent upgrade`, `suzent repair` and
`suzent auto-update` don't apply.

| Command | What it does | Key options |
|---|---|---|
| `suzent check-update` | Check whether a newer release is available. | `--json`, `--cached` |
| `suzent update` | Update Suzent and the desktop app to the latest release. | `--headless` to update in the terminal without a window; `--prefetch` to only download it; `--apply-staged` to install a downloaded release silently |
| `suzent auto-update` | Turn silent background updates on or off. | `on`, `off`, `status` |
| `suzent upgrade` | Same as `suzent update`. | `--headless` |
| `suzent repair` | Reinstall the current release, for example after an update was interrupted. | `--headless` |
| `suzent migrate-to-desktop` | Migrate a source checkout or older installer to the Electron desktop app, keeping your data in `~/.suzent`. | `--yes` / `-y`, `--version`, `--headless` |
| `suzent shortcuts` | Create or repair the app's menu entry and shortcuts. | `--desktop` / `--no-desktop`, `--menu` / `--no-menu`, `--remove`, `--json` |

## Chatting from the terminal

| Command | What it does | Key options |
|---|---|---|
| `suzent agent chat [message]` | Chat with your agent in the terminal. It continues your last terminal conversation. | `--new` to start a new conversation |
| `suzent agent current` | Show which conversation the terminal is using. | |
| `suzent agent clear` | Detach the terminal from its conversation. The next chat starts a new one. | |
| `suzent agent status` | Check that the server is running, and show how many tools and connected devices it has. | |
| `suzent agent approve <id>` | Approve a pending tool request. | |
| `suzent agent deny <id>` | Deny a pending tool request. | |

Inside `suzent agent chat`, type `/` to see the
[slash commands](./slash-commands.md) available in the terminal. When the agent
asks for permission, you are asked to allow it right there. Type `exit` or press
Ctrl+C to leave.

## Running one task without a terminal session

`suzent run "<task>"` sends one task, prints the reply, and exits. It never
opens a chat prompt and never asks a question, so it suits scripts and
scheduled jobs. If Suzent is not running, the command starts it and stops it
again when the task is done.

| Option | What it does |
|---|---|
| `--cwd <folder>` | The folder the agent works in. Defaults to the folder you run the command from. |
| `--model`, `-m` | The model to use. It must be one of your enabled models. Defaults to your default model. |
| `--permission-mode <mode>` | The permission mode for this run. Defaults to your saved mode. |
| `--tools <names>` | A comma-separated list of the tools the agent may use for this run, for example `ReadFileTool,RunCommandTool`. Defaults to your saved tools. The agent gets exactly these tools and no others, so include the file tools (`ReadFileTool`, `GlobTool`, `GrepTool`) if it should read files. Leave out the memory tools and the run also skips your saved memory. |
| `--code-mode` / `--no-code-mode` | Turn code mode on or off for this run. Defaults to your saved setting. |
| `--json` | Print one JSON object when the task is done, with the reply, the token usage, and the conversation ID. |
| `--keep-background-processes` | Leave commands the agent started in the background running after the run ends, for example a server the task asks for. Without it they stop with the run. Only applies when the command starts Suzent itself. |
| `--startup-timeout <seconds>` | How long to wait for Suzent to start when the command has to start it. |
| `--append-instructions <file>` | A text file of extra instructions for this run only. The agent follows them after your own instructions from Settings, which stay as they are. |
| `--time-budget <seconds>` | How long the run may take. The agent is told how much time it has and is reminded as it runs low, so it saves a working result early and wraps up in time. Shortly before the time is up the run is stopped, and whatever the agent saved by then is kept. You can also set it with the `SUZENT_TIME_BUDGET` environment variable. |
| `--atif <file>` | Write everything the agent did to a JSON file: its messages, its reasoning, each tool call with its result, and the token usage. The file uses [ATIF](https://harborframework.com/), the format the Harbor benchmark tools read. It is also written when the run fails or is stopped. It can contain anything the agent read, so check it before you share it. |

Leave out the task to read it from standard input, for example
`cat task.md | suzent run`.

Each run is saved as a conversation named `[run]` followed by the start of the
task. Suzent does not rename it, so a run makes no extra model call for a
title.

Nobody is there to approve tool requests during a run. A tool that would ask
for permission is denied, and the command lists what it denied when it
finishes. Pass `--permission-mode full_access` to let the agent use every tool
without asking. Only do that in a folder and on a machine where you accept
whatever the agent does.

The command exits with `0` when the task finished or was stopped because its
time budget ran out, `1` when the run failed, and `2` when the command was
given a bad option. With `--json`, a run stopped by its time budget reports
`"stop_reason": "time_budget"`. A run ended from outside with `SIGTERM` exits
with `143`, after Suzent has shut down.

### On a server or in a container

For Linux machines without a desktop, each
[release](https://github.com/cyzus/suzent/releases) has a
`Suzent-CLI-<version>-linux-x64.tar.gz`. It contains everything Suzent needs,
including Python, so there is nothing else to install. It runs on Debian 10,
Ubuntu 20.04, Red Hat Enterprise Linux 8, and anything newer. Alpine does not
work.

```bash
tar -xzf Suzent-CLI-<version>-linux-x64.tar.gz
export SUZENT_SECRET_BACKEND=encrypted_sqlite
export DEEPSEEK_API_KEY=...
./Suzent-CLI-<version>-linux-x64/bin/suzent run "Fix the failing tests"
```

`SUZENT_SECRET_BACKEND=encrypted_sqlite` keeps saved keys in an encrypted file,
since such a machine usually has no system keychain. Pass `--model` to choose
the model. The archive does not update itself: to update, download the new one.

## Configuration

| Command | What it does |
|---|---|
| `suzent config show` | Print the settings the running server reports. |
| `suzent config get <key>` | Print one of those settings, for example `suzent config get defaultModel`. |
| `suzent config set <key> <value>` | Change a saved preference, for example `suzent config set sandbox_enabled true`. |

`config set` accepts the preferences the app saves: `model`, `agent`, `tools`,
`memory_enabled`, `thinking`, `sandbox_enabled`, `sandbox_volumes`, `code_mode`,
`embedding_model`, and `extraction_model`. Values such as `true`, `42`, or a
JSON list are converted automatically. For everything else, see
[Configuration files](./configuration.md).

## Skills

| Command | What it does |
|---|---|
| `suzent skill list` | List every skill Suzent found, with where it came from and whether it is on. |
| `suzent skill toggle <name>` | Switch a skill on or off. |
| `suzent skill reload` | Rescan the skill folders after adding or editing skills. |

To install or write a skill, ask the agent. See [Skills](../03-features/skills.md).

## Plugins

| Command | What it does | Key options |
|---|---|---|
| `suzent plugin list` | List all discovered plugins and whether each is enabled. | |
| `suzent plugin install <name>` | Enable a plugin (by ID or alias) and install the packages and programs it needs. Applies immediately if Suzent is running. | `--yes` to download needed programs without prompting |
| `suzent plugin remove <name>` | Disable a plugin. If Suzent is running, it unloads immediately. | |
| `suzent plugin sync` | Install any missing packages needed by enabled plugins. | |
| `suzent plugin status` | Show enabled plugins, any missing packages, and the upgrade sync command. | |

See [Plugins](../03-features/plugins.md).

## MCP servers

| Command | What it does | Key options |
|---|---|---|
| `suzent mcp list` | List MCP servers and whether each is enabled. | |
| `suzent mcp add <name>` | Add a server, either by URL or by the command that starts it. | `--url` with `--header` / `-H`, or `--command` with `--args` and `--env` / `-e` |
| `suzent mcp test <name>` | Check that a server answers, and list its tools. | |
| `suzent mcp enable <name>` | Enable a server. | |
| `suzent mcp disable <name>` | Disable a server. | |
| `suzent mcp remove <name>` | Remove a server. | |
| `suzent mcp serve` | Let another agent, such as Claude Code or Codex, use Suzent: your memory, past chats and notifications, as you allow. You don't run this yourself: add it to that app as an MCP server. See [Use Suzent from other agents](../03-features/other-agents.md). | `--agent`, `--server-url`, `--log-level` |
| `suzent mcp skill` | Print the skill that teaches other agents when to use Suzent, or install it. | `--dir` |

For example:

```bash
suzent mcp add sqlite --command npx --args "-y,@modelcontextprotocol/server-sqlite,/db"
suzent mcp add docs --url https://example.com/mcp --header "Authorization: Bearer <token>"
```

`--args` takes a comma-separated list. `--header` and `--env` can be repeated.
See [MCP servers](../03-features/tools/mcp.md).

## Scheduled tasks

The same tasks as in **Settings → Automation**. See
[Automation](../03-features/automation.md).

| Command | What it does | Key options |
|---|---|---|
| `suzent cron list` | List your scheduled tasks. | `--verbose` / `-v` |
| `suzent cron add` | Create a task. | See below |
| `suzent cron edit <id>` | Change a task. | `--name` / `-n`, `--cron` / `-c`, `--prompt` / `-p`, `--delivery` / `-d`, `--model` / `-m` (`none` clears it) |
| `suzent cron trigger <id>` | Run a task now. | |
| `suzent cron toggle <id>` | Switch a task on or off. | |
| `suzent cron remove <id>` | Delete a task. | |
| `suzent cron history <id>` | Show a task's recent runs. | `--limit` / `-l` (default 10) |
| `suzent cron status` | Show whether the scheduler is running and how many tasks there are. | |
| `suzent cron webhook-url <id>` | Issue a new URL for a [webhook](../03-features/automation.md#webhooks) task. The old URL stops working. | |
| `suzent cron install-presets` | Install or update declarative `CRON_PRESETS` configured in YAML (notebook upkeep is handled automatically by the memory organizer). | `--activate-existing` |

`suzent cron add` needs a `--name` (`-n`), a `--prompt` (`-p`), and exactly one schedule:

| Option | What it does |
|---|---|
| `--cron`, `-c` | Run on a [cron expression](../03-features/automation.md#cron-expressions), such as `"0 9 * * 1-5"`. |
| `--every` | Run every N minutes. |
| `--at` | Run once at a time, such as `"2026-01-02T09:00"`. |
| `--webhook` | Run whenever the task's [webhook URL](../03-features/automation.md#webhooks) is called. The URL is printed once. |
| `--chat` | Run inside an existing conversation instead of the task's own chat. |
| `--quiet` | With `--chat`, leave the conversation untouched when there is nothing to report. |
| `--timezone` | Time zone for a cron schedule, such as `Asia/Shanghai`. |
| `--jitter` | Spread the start time over up to N random seconds. |
| `--catch-up` | After downtime, `skip` missed runs (default) or `run_once` to make one up. |
| `--delivery`, `-d` | `announce` (default) shows the result in the app's status bar; `none` only keeps it in the task's history. |
| `--model`, `-m` | Use a specific model for this task. |
| `--inactive` | Create the task switched off. |

## Heartbeat

A heartbeat is a regular check-in inside one conversation. See
[Heartbeat](../03-features/automation.md#heartbeat).

| Command | What it does |
|---|---|
| `suzent heartbeat status` | Show whether the heartbeat is on. |
| `suzent heartbeat enable` | Turn it on. |
| `suzent heartbeat disable` | Turn it off. |
| `suzent heartbeat run` | Run a check-in now. |
| `suzent heartbeat interval <minutes>` | Change how often it runs. |

Each takes `--chat <id>` (or `-c`) to choose the conversation. Without it, the
conversation your terminal is using is picked.

## Memory

Check your memory files and draft fixes for them. See
[Memory](../03-features/memory/README.md#checking-and-tidying-your-memory-files).

| Command | What it does |
|---|---|
| `suzent memory lint` | List problems in `MEMORY.md`, `user.md`, `persona.md`, `heartbeat.md` and oversized notebook pages. |
| `suzent memory cleanup` | Write suggested fixes to a dated folder under the notebook's `.state/cleanup/`, with a `README.md` and a diff to review. Your files are not changed. |

## Chat app pairing

Handle requests from people asking to use your bot. See
[Access control & pairing](../05-chat-apps/access-control.md).

| Command | What it does |
|---|---|
| `suzent pair list` | List pending requests, with their codes. |
| `suzent pair approve <code>` | Approve a request. |
| `suzent pair deny <code>` | Deny a request. |

## Devices

Pair other computers and phones, and let devices use each other. See
[Devices & other agents](../03-features/nodes.md).

| Command | What it does | Key options |
|---|---|---|
| `suzent nodes discover` | Find Suzent devices on your network and your Tailscale network. | `--timeout` / `-t` (seconds, default 2) |
| `suzent nodes list` | List everything this computer is linked to. | |
| `suzent nodes status` | Show a summary of connected devices. | |
| `suzent nodes describe <device>` | Show what a device can do. | |
| `suzent nodes invoke <device> <command> [key=value ...]` | Run one of a device's commands, such as `speaker.speak text="Hello"`. | `--params` / `-p` (JSON), `--timeout` / `-t` |
| `suzent nodes trigger <peer> <prompt>` | Ask another Suzent's agent to do something, and show its reply. | `--chat-id`, `--file` (repeatable) |
| `suzent nodes pending` | List devices waiting for your approval. | |
| `suzent nodes approve <code>` | Approve a waiting device. | |
| `suzent nodes deny <code>` | Refuse a waiting device. | |
| `suzent nodes devices` | List approved devices. | |
| `suzent nodes revoke <device_id>` | Remove an approved device. It must pair again to reconnect. | |
| `suzent nodes connect <url>` | Join another Suzent as a device, for example from a headless server. | `--name` / `-n` |
| `suzent nodes connections` | List the connections this computer started. | |
| `suzent nodes disconnect <url>` | Stop one of those connections. | |
| `suzent nodes host` | Offer this computer's speaker and camera to Suzent, until you press Ctrl+C. The camera needs the Camera plugin (`suzent plugin install camera`). | `--name` / `-n`, `--capabilities` / `-c`, `--url` |

## Identity

| Command | What it does | Key options |
| --- | --- | --- |
| `suzent identity show` | Show this device's public key and fingerprint, whether it vouches for the relay key, and the identity and devices it belongs to. | |
| `suzent identity create --name <name>` | Create your identity on this device and print its 24-word recovery phrase. It is shown only this once; Suzent does not keep it. | `--device-name` |
| `suzent identity restore --name <name>` | Use an identity you already have by typing its 24-word recovery phrase, from another Suzent or from enoxian. | `--device-name` |
| `suzent identity key check` | Show the plugged-in YubiKeys and whether each holds your identity. Needs the Security key plugin (`suzent plugin install security-key`). | |
| `suzent identity key write` | Put your identity on a YubiKey 5 (firmware 5.2.3 or later): type your recovery phrase and the YubiKey's admin PIN. Signing with it then needs a touch. | `--serial`, `--overwrite` (replaces a key already in the signing slot) |
| `suzent identity key restore --name <name>` | Restore your identity on this device with a YubiKey that holds it, its PIN and a touch, instead of the recovery phrase. | `--device-name`, `--serial` |
| `suzent identity rename <name>` | Change the display name your devices show for you. | |
| `suzent identity preset <device> full\|chat\|read` | Change what a device may do on your other devices. `<device>` is its fingerprint from `show`. | |
| `suzent identity revoke <device>` | Remove a device for good, along with any device that only it had linked. | `--yes` (skip confirmation) |

To link additional devices to your identity, use **Settings → Identity** or **Settings → Devices**.

## Editors (ACP)

| Command | What it does | Key options |
|---|---|---|
| `suzent acp` | Let an editor that supports the Agent Client Protocol, such as Zed, use Suzent as its agent. Your editor runs this command; you don't run it yourself. | `--permission-mode` (defaults to `auto`, with `default` accepted as an alias; `full_access` skips classification), `--log-level` |
| `suzent acp --login` | Request editor access, approve the matching code on the page that opens in your browser (or under Settings → External Agents → Editor connections), then reconnect your editor. | `--client-name`, `--server-url` |

Editor pairing is required by default. Use `--client-name` matching your editor's
reported name when signing in manually. `--server-url` selects a local backend;
Suzent must already be running. `--no-require-auth` disables pairing and chat
isolation for trusted local integrations. See [editor setup](../03-features/nodes.md#use-suzent-from-your-editor-acp).

See [Use Suzent from your editor](../03-features/nodes.md#use-suzent-from-your-editor-acp).

## For developers

`suzent start --dev` and `suzent restart --dev` run Suzent from a source
checkout in development mode, and `suzent update --dev` updates that checkout
to the latest development version. `suzent logs --frontend`
reads the development window's log, and `suzent setup-build-tools` installs
the Windows build tools needed to compile the desktop app. See the
[development guide](../08-developing/contributing/development-guide.md).

`suzent chats read <chat_id> --offset 0 --limit 20` reads a page of visible messages
without assistant reasoning traces. Use the returned `next_offset` to continue;
`null` means there are no more messages.

`suzent chats show <chat_id>` prints a conversation from its file in
`~/.suzent/chats/`. `suzent chats verify` checks that the index in `chats.db` matches every
conversation file in `~/.suzent/chats/`, and lists any that do not.
`suzent chats rebuild-index` rewrites every conversation in `chats.db` from
those files; quit Suzent before running it. See
[chat storage](../08-developing/architecture/chat-storage.md).
