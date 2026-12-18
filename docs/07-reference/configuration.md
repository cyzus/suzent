---
sidebar_position: 4
title: Configuration files
description: Where Suzent keeps your data and settings, the settings you can edit by hand, and the environment variables it reads.
---

# Configuration files

Almost everything can be changed in **Settings**, and that is the easiest way.
This page is for the settings that have no screen yet, and for knowing where
your files are. Your memory, skills, and settings are plain files you can read,
edit, and back up.

## The data folder

Suzent keeps your data in a `.suzent` folder in your home folder: `~/.suzent`
on macOS and Linux, `C:\Users\<you>\.suzent` on Windows. To keep it somewhere
else, set the `SUZENT_DATA_DIR` environment variable before starting Suzent.

| Path | What it holds |
|---|---|
| `config/` | Your settings files (see below). |
| `chats/` | Your conversations, one plain-text file each. This is the master copy. |
| `chats.db` | An index of your conversations, plus your projects, tasks, and schedules. Suzent rebuilds the conversations in it from `chats/` if it goes missing. |
| `sandbox/projects/<project>/` | Each [project's library](../03-features/filesystem.md#where-files-go). |
| `sandbox/shared/` | The folder shared by all projects. |
| `notebook/` | The [notebook](../03-features/memory/llm-wiki.md) vault. |
| `notebook.git` | Local Git version history for the memory vault, kept outside the vault so cloud sync apps don't touch it. |
| `notebook-backups/` | Backups of the default notebook saved when you move to a different vault folder. |
| `memory/` | The memory search index, rebuilt from the Markdown files. |
| `skills/` | Drop a skill folder here and it moves into your memory vault. See [Skills](../03-features/skills.md). |
| `plugins/` | Installed third-party plugins and plugin-managed binaries. See [Plugins](../03-features/plugins.md). |
| `cache/` | Cached files and metadata. |
| `updater/` | Staged downloads and state for updates. |
| `runtime/` | Logs. `server.log` is the background service's log. |
| `browser_profile/` | The agent's own browser profile, when it remembers logins. |

API keys are not kept in these files. Suzent stores them in your system's
keychain, or in an encrypted `secrets.db` in this folder when no keychain is
available.

## The Suzent folder

A few files live in the folder Suzent is installed in (`~/suzent` if you
installed with the terminal script), not in the data folder:

| File | What it holds |
|---|---|
| `.env` | Environment variables read when the server starts, such as `SEARXNG_BASE_URL`. |
| `config/social.example.json` | A template showing every option for `~/.suzent/config/social.json`. |

## Settings files

These are in `~/.suzent/config/`:

| File | What it holds |
|---|---|
| `default.yaml` | Your own settings, for anything without a screen in the app. Moves into `<vault>/sovereign-brain/config/` once a vault exists and syncs with it. |
| `local.yaml` | Settings that only make sense on this computer, such as folder paths. Never synced. |
| `config.yaml` | Preferences the app saves for you. Moves into `<vault>/sovereign-brain/config/` once a vault exists and syncs with it. Let the app manage it. |
| `providers.user.json` | Configured providers, custom endpoints, and starred models. Moves into `<vault>/sovereign-brain/config/` once a vault exists and syncs with it. |
| `social.json` | Chat app connections and allowed users (**Settings → Social Channels**). See `config/social.example.json` in the Suzent folder for every option. |
| `mcp_servers.json` | Configured MCP servers and whether each is enabled. |
| `plugins.json` | Which plugins are switched on or off. |
| `skills.json` | Which skills are switched on or off. |
| `permissions.yaml` | Your "always allow" rules and the default permission mode. See [Permissions & approvals](../03-features/tools/human-in-the-loop.md#where-rules-are-kept). |
| `permission-audit.jsonl` | A log of every permission decision. |
| `identity.json` | Your signed identity roster and linked devices. |
| `device_key.pub` | This device's public signing key (its private key stays in your keychain or `secrets.db`). |
| `relay_identity.pem` | End-to-end encryption key used for relay connections. |

Once a memory vault exists, shared configuration files (`config.yaml`,
`default.yaml`, and `providers.user.json`) move into
`<vault>/sovereign-brain/config/` so they travel with your vault across
computers. Computer-specific files such as `local.yaml` stay in
`~/.suzent/config/`.

Suzent reads its settings in this order, and a later file wins:

1. `config/default.example.yaml` in the Suzent folder, which ships the defaults.
2. `config/default.yaml` in the Suzent folder, if you made one.
3. `~/.suzent/config/default.yaml`.
4. `~/.suzent/config/local.yaml`.

Keep your changes in `~/.suzent/config/` so updates never touch them. Setting
names are not case-sensitive. Restart Suzent after editing a file.

A list set in a later file replaces the whole list from an earlier one. This
matters for `sandbox_volumes`: choosing a notebook folder in
**Settings → Memory System** writes `sandbox_volumes` to `local.yaml`, and from
then on any `sandbox_volumes` in `default.yaml` is ignored. Keep all your
mounted folders in `local.yaml`.

## Common settings

### Workspace and sandbox

See [Workspace & sandbox](../03-features/filesystem.md).

| Setting | Default | What it does | In the app |
|---|---|---|---|
| `sandbox_enabled` | `false` | Run commands in a Docker sandbox for every conversation. | **Settings → Security** |
| `sandbox_image` | `python:3.11-slim` | The Docker image the sandbox uses. | |
| `sandbox_network` | `bridge` | `bridge` lets the sandbox use the internet, `none` blocks it. | |
| `sandbox_idle_timeout_minutes` | `30` | Stop a sandbox after this many idle minutes. | |
| `sandbox_setup_command` | `""` | A command run once when a sandbox is created, such as installing packages. | |
| `sandbox_env` | `{}` | Extra environment variables inside the sandbox. | |
| `sandbox_volumes` | | Folders from your computer to mount in every conversation, as `"host folder:path the agent sees"`. Put this in `local.yaml`. | **Settings → Memory System** sets the notebook mount |
| `sandbox_data_path` | `~/.suzent/sandbox` | Where project libraries and the shared folder are kept. Put this in `local.yaml`. | |
| `scratch_max_mb` | `2048` | Size limit for each project's `scratch/` folder. Past it, the oldest files are removed. | |
| `shell_denied_env_patterns` | `[]` | Environment variables hidden from commands the agent runs in host mode, such as `OPENAI_*`. | |

### Memory

See [Memory](../03-features/memory/README.md). More tuning is on
[Advanced memory settings](../03-features/memory/configuration.md).

| Setting | Default | What it does | In the app |
|---|---|---|---|
| `memory_enabled` | `true` | Turn long-term memory on or off. | |
| `markdown_memory_enabled` | `true` | Write remembered facts to Markdown files. | |
| `vector_memory_enabled` | `false` | Search memory by meaning with an embedding model, on top of word matching. Kept in `local.yaml`. | **Settings → Memory System** |
| `embedding_model` | | The model used for vector search. | **Settings → Model Roles** |
| `extraction_model` | | The model that picks out facts to remember. | **Settings → Model Roles** |
| `notebook_dir` | `~/.suzent/notebook` | Where the notebook vault is kept. | |
| `memory_consolidation_enabled` | `true` | Let Suzent tidy memory into the notebook in the background. | |
| `memory_lint_enabled` | `true` | Let Suzent audit the notebook for contradictions and broken links. | |
| `lancedb_uri` | `~/.suzent/memory` | Where the memory search index is kept. Put this in `local.yaml`. | |

### Conversations

| Setting | Default | What it does |
|---|---|---|
| `max_context_tokens` | `0` | Cap the context budget. `0` uses whatever the model supports. |
| `context_compaction_trigger` | `0.80` | How full the context gets before older messages are summarized. |
| `context_compaction_trigger_tokens` | `500000` | Summarize older messages at this many tokens if that comes before the share above. `0` uses only the share. |
| `context_precompaction_trigger` | `0.50` | How full the context gets before the next summary is prepared in the background. `0` turns it off. |
| `context_precompaction_trigger_tokens` | `350000` | Start preparing the summary at this many tokens if that comes before the share above. `0` uses only the share. |
| `compaction_reuse_prompt_cache` | `true` | Write compaction summaries with the conversation's own model and prompt so the provider can serve history from its prompt cache. |
| `anthropic_prompt_cache_ttl` | `"5m"` | How long Anthropic keeps cached prompts: `"5m"` or `"1h"`. `"1h"` survives longer pauses at a higher cache-write price. |
| `resume_after_restart` | `true` | Resume interrupted chat runs from their last saved step after a restart, update, or crash. Also **Continue After Restart** in **Settings → Automation** (saved in `local.yaml`). |
| `goals_max_turns` | `20` | How many turns [goal mode](../03-features/automation.md#goal-mode) runs before pausing. |
| `session_daily_reset_hour` | `0` | UTC hour at which conversations reset each day. `0` turns it off. |
| `session_idle_timeout_minutes` | `0` | Reset a conversation after this many idle minutes. `0` turns it off. |
| `stream_idle_timeout_seconds` | `120` | How long to wait between model response updates when the provider has no default of its own. Tool execution has separate limits. |
| `stream_wait_notice_seconds` | `15` | Show a waiting notice after this many seconds without a model response update. You can still stop the response. |
| `stream_wait_slow_seconds` | `60` | Show a slow-response notice and offer more waiting time. |
| `stream_wait_extension_seconds` | `1200` | Maximum silence allowed after you choose Continue waiting, counted from the last response update. Choosing it again does not add more time. |
| `stream_idle_timeout_overrides` | `{}` | Override response waiting times, in seconds, by provider ID or full model ID. A model override takes priority. Google Gemini's provider default is 300 seconds. |

For example, add this to `local.yaml` to allow a provider 10 minutes between
response updates, with a longer wait for one model:

```yaml
stream_idle_timeout_overrides:
  gemini: 600
  gemini/gemini-4-argon: 900
```

All waiting times must be positive, finite numbers. These settings do not change
the time allowed for tools or the separate first-response waiting policy.

### Devices and other agents

See [Devices & other agents](../03-features/nodes.md). The app saves these in
`local.yaml`.

| Setting | Default | What it does | In the app |
|---|---|---|---|
| `node_lan_bind` | `false` | Let other devices on your network reach this computer. Takes effect after a restart. | **Settings → Mesh → Network access** |
| `node_discovery_enabled` | `true` | Announce this computer on your network so other devices can find it. | |
| `a2a_enabled` | `false` | Publish a card so other A2A agents can find this device. | **Settings → Mesh** |
| `a2a_agent_name` | `""` | The name on that card. Blank uses the computer's name. | **Settings → Mesh** |
| `external_agent_memory_read` | `true` | Let external agents (via `suzent mcp serve`) read and search your memory. | **Settings → External Agents** |
| `external_agent_memory_write` | `false` | Let external agents save new memories. | **Settings → External Agents** |
| `external_agent_chats_read` | `false` | Let external agents read your past conversations. | **Settings → External Agents** |
| `external_agent_notify` | `false` | Let external agents send notifications to you. | **Settings → External Agents** |

### Permissions

`default_permission_mode` in `permissions.yaml` sets the mode new
conversations start in: `default` (**Ask**), `auto` (**Smart**), or
`full_access` (**Full Access**). Choosing a mode in a new chat, before its
first message, saves it here.

## Changing settings from the terminal

`suzent config show` prints the settings the running server reports, and
`suzent config set <key> <value>` changes a saved preference such as
`sandbox_enabled` or `memory_enabled`. See
[Command line](./cli.md#configuration).

## Environment variables

Set these in your environment before starting Suzent. `SEARXNG_BASE_URL` can
also go in the `.env` file in the Suzent folder.

| Variable | What it does |
|---|---|
| `SUZENT_DATA_DIR` | Use a different data folder instead of `~/.suzent`. |
| `SUZENT_HOST` | The host address Suzent's server binds to or CLI commands connect to. Default `localhost`. |
| `SUZENT_PORT` | The port Suzent's server uses. Default `25314`. |
| `SEARXNG_BASE_URL` | Use your own [SearXNG](https://docs.searxng.org/) instance for web search instead of DuckDuckGo. |
| `SKILLS_DIR` | Extra folders to load skills from. Separate several with `:` (macOS, Linux) or `;` (Windows). |
| `SUZENT_PLUGINS_DIR` | Extra folders to load plugins from, for example while developing one. Separate several with `:` (macOS, Linux) or `;` (Windows). |
| `SUZENT_AUTO_UPDATE` | Set to `0`, `false`, or `off` to turn automatic background updates off. |
| `SUZENT_UPDATE_MIRROR` | Override the desktop app's fallback update mirror URL (`https://`), or set to `off` to disable mirror fallback. |
| `SUZENT_AGENT_DESKTOP_BIN` | Path to an `agent-desktop` executable to use for the Desktop plugin instead of the plugin-managed copy. |
| `SUZENT_SECRET_BACKEND` | Set to `encrypted_sqlite` to keep API keys in the encrypted `secrets.db` instead of your system's keychain. |
| `SUZENT_BROWSER_*` | Browser options when running without the desktop app. See [Browser](../03-features/tools/browser.md#running-suzent-from-the-command-line). |

Provider API keys, such as `OPENAI_API_KEY`, can also be set as environment
variables. Each provider's page lists its variable; see
[Models & Providers](../04-models/README.md).
