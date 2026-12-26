---
sidebar_position: 1
---

# Development Guide

## Quick Start

Get SUZENT running in development mode in under 2 minutes.

```bash
# 1. Install Python dependencies (including dev + social extras)
uv sync --all-extras

# 2. Launch the full development environment (backend + desktop window)
uv run suzent start --dev
```

`suzent start --dev` starts the debug backend, then runs the Electron shell in
`apps/desktop` on the Vite dev server, so frontend edits hot-reload in the
window. It installs the `frontend/` and `apps/desktop/` npm dependencies when
they are missing. `suzent stop` ends both.

Plain `suzent start` in a source checkout runs the same shell on the built web
UI (`frontend/dist`) instead; build it with `npm run build` in `frontend/` and
then in `apps/desktop/`. For a headless debug backend only, use
`uv run suzent serve --debug`.

To update an existing development checkout, run:

```bash
uv run suzent update
```

This fast-forwards the current branch from its configured upstream, installs the
Python and npm dependencies from the lockfiles, and rebuilds the web UI and the
desktop shell. Suzent detects that this is a source checkout and selects the
development channel automatically.

CLI development updates require a clean working tree and a configured upstream.
Untracked files, unfinished Git operations, detached HEAD, or divergent history
must be handled manually. Updates do not switch branches or stash your work.

`uv sync --all-extras` installs every optional dependency group in
`pyproject.toml` (chat apps via `social`, `camera`, `dev`, plus `wake` and
`security-key` on non-Linux platforms). The `all` extra (`uv sync --extra all`)
covers `social`, `camera`, and `dev` only, omitting `wake` and `security-key`.
For a minimal runtime without dev tooling, use `uv sync`; chat apps and optional
plugins install their packages when they are set up, as in a normal install.

To set up a fresh developer checkout with the setup script instead, run it with
`SUZENT_DEV_SETUP=1` and `--source`; it installs the npm dependencies and builds
the web UI and the desktop shell.

## Prerequisites

- **Node.js** 20.x or higher
- **Python** 3.12 or higher, managed with [uv](https://docs.astral.sh/uv/)

The desktop shell is Electron, so developing it needs no Rust toolchain or
platform webview packages. Rust is only needed to work on the setup window
(`apps/desktop-setup`), the Microsoft Store helper (`apps/desktop/store-cli`) or
the legacy Tauri code (`src-tauri`, `apps/suzent-installer`).

## Development Modes

### One command

```bash
uv run suzent start --dev
```

### Separate terminals

**Terminal 1** - Start Python backend:
```bash
uv run python src/suzent/server.py
```

Expected output:
```
INFO:     Starting Suzent server on http://127.0.0.1:25314
INFO:     Application startup complete.
```

**Terminal 2** - Start the desktop app (Electron):
```bash
cd apps/desktop
npm install
npm run dev
```

This will:
1. Compile the shell
2. Start the Vite dev server (frontend), or reuse one already running on port 18080
3. Open the desktop window on it, so frontend edits hot-reload
4. Attach to the backend from Terminal 1, or start one from the checkout if none is running

Closing the window also stops the Vite server it started. `npm start` opens the
shell on the last `frontend/dist` build instead.

### Browser only

`npm run dev` in `frontend/` serves the web console at `http://127.0.0.1:18080`
against the running backend. See [Web UI](web-ui.md).

### Local Ports

Default local endpoints for development:

- Backend API: `http://127.0.0.1:25314`
- Frontend dev server: `http://127.0.0.1:18080` (`server.port` in
  `frontend/vite.config.ts`, and `SUZENT_DEV_URL` for the shell)

## Configuration

### Environment Variables

| Variable | Purpose |
|----------|---------|
| `SUZENT_PORT` | Backend port (0 = OS picks) |
| `SUZENT_HOST` | Bound to `127.0.0.1` in production |
| `SUZENT_DIR` | Source checkout the desktop shell runs the backend from |
| `SUZENT_DEV_URL` | Page the desktop shell loads instead of the built web UI |
| `SUZENT_DATA_DIR` | User data directory (defaults to `~/.suzent`) |
| `CHATS_DB_PATH` | SQLite database path |
| `LANCEDB_URI` | LanceDB vector store path |
| `SANDBOX_DATA_PATH` | Sandbox data directory |
| `SKILLS_DIR` | Advanced extra skills directory override |
| `SUZENT_CAPABILITIES_TO_REPO` | Explicit maintainer opt-in that writes capability data into tracked `config/capabilities/` files instead of the user-data overlay. Normal and developer modes do not set it. See [Model Capabilities](../architecture/model-capabilities.md). |

## Hot Reload Behavior

| Component | Hot reload | Action on change |
|-----------|------------|------------------|
| Frontend (React) | Yes | Automatic |
| Backend (Python) | No | Restart manually |
| Desktop shell (`apps/desktop/src`) | No | Run `npm run dev` again |

## Architecture Notes

Suzent uses `pydantic-ai` directly for provider execution, streaming, history
processing, and deferred tool discovery, but keeps product-specific wrappers
where they preserve local behavior. Tools still route through Suzent's registry,
permission engine, sandbox/path policy, frontend events, and persisted replay
contracts before execution.

Do not replace shell, filesystem, MCP, web, image, or skill behavior with a
native provider primitive unless the replacement preserves cross-provider
fallback, permission policy, cancellation, persisted tool-call replay, and the
existing frontend event contract.

## Before adding an agent tool

A new tool is the last option, not the first. Every tool is one more choice the
agent can get wrong, and one more thing to describe, permission, test and keep
working on every surface. Check these in order and stop at the first that works:

1. **Nothing new.** The agent can already do it with the tools it has, such as
   reading files, running a command or asking the user.
2. **Context.** If the agent only needs to know something, tell it in the prompt
   or a [system reminder](../architecture/system-reminders.md).
3. **A skill.** If it is a procedure built from existing tools, write it as a skill.
4. **An existing tool.** Add a parameter or a result field when the job is the
   same and the description stays clear.
5. **A new tool.** Only for something the agent cannot otherwise do, or that
   needs its own permission, privacy or waiting behavior.

A pull request that adds a tool says why options 1 to 4 were not enough. Leave
the tool out of the always-loaded set unless most chats need it.

## Command Reference

| Task | Command |
|------|---------|
| Install dependencies | `uv sync --all-extras` |
| Start backend | `uv run python src/suzent/server.py` |
| Start everything for development | `uv run suzent start --dev` |
| Start the desktop shell with hot reload | `cd apps/desktop && npm run dev` |
| Run the shell's unit tests | `cd apps/desktop && npm test` |
| Build the bundled Python runtime | `uv run --no-project python scripts/build_desktop_runtime.py` |
| Build installers for this platform | `cd apps/desktop && npm run dist` |

## Installer Build

Release CI builds every installer (`.github/workflows/desktop-installers.yml`).
To build one locally for the platform you are on:

```bash
cd frontend && npm ci && npm run build && cd ..
uv run --no-project python scripts/build_desktop_runtime.py
cd apps/desktop && npm ci && npm run dist
```

The installers land in `apps/desktop/release/`. Each carries a relocatable
CPython with Suzent installed in it, so the app needs nothing else on the
machine. Data lives in `~/.suzent`, shared with every other way of running
Suzent. See [Desktop shell](../architecture/desktop-shell.md) for how the shell
finds its backend.

## Surface, border, and shadow hierarchy

Suzent's calm neo-brutalist identity comes from sharp `0px` corners, crisp hairline
pane rules, monospace metadata, and disciplined monochrome ink with deliberate
yellow/black selection accents — not from putting hard drop shadows and `2px–3px`
black boxes around every element. Desktop (`frontend/`) and mobile
(`packages/presentation/`) surfaces pair a three-tier shadow budget with selective
border discipline:

| Tier | Shadow token | Border rule | Allowed on |
| --- | --- | --- | --- |
| **L0 · Calm chrome, chat flow & editorial sections** | `shadow-none` | **Chrome icon actions (`BrutalIconButton` default `variant="ghost"`, close `×`, row delete)** & **desktop user message bubbles (`UserMessage`)**: `0px` borderless (`UserMessage` uses a flat `bg-neutral-100` / `dark:bg-zinc-800` tinted surface with `0px` corners).<br/>**Shared primitives, shell dividers & cards**: `1px` neutral/semantic hairlines (`border-neutral-200` / `border-neutral-300`, `dark:border-zinc-600`–`dark:border-zinc-800`) across `BrutalButton surface="flat"`, `BrutalIconButton` non-ghost variants, `BrutalSegmentedTabs` (light neutral track with crisp `bg-white shadow-xs` / `dark:bg-zinc-700` active slider), `BrutalSelect`, `BrutalMultiSelect`, `BrutalOnOff` (monochrome ink-filled ON state, muted neutral OFF state), desktop shell dividers, `SettingsCard` section separators, Memory panels/cards, workspace footers, sidebar Git/PR cards, inline attachments/images, and A2UI surfaces.<br/>**Settings item cards & icon stamps**: uniform `2px` `border-brutal-black` (`dark:border-zinc-600`) without drop shadows (`SettingsListItem`, `GridCard`, `SectionCardHeader` icon tiles, `ProviderIcon`, `CopyButton`). | Header/toolbar icons, shell pane boundaries, shared buttons/tabs/selects/switches, chat bubbles & inline cards, Memory views, settings pages, filter bars, search inputs |
| **L1 · Primary action / focal surface** | Subtle `shadow-xs` (`BrutalButton surface="raised"`) or `shadow-sm` (desktop composer `ChatInputPanel`); mobile retains `shadowOffset` (`2px`) | `1px` neutral/semantic (`border-neutral-300`/`border-neutral-900`, `dark:border-zinc-600`) | Primary CTAs (`Save`, composer send, approval decision, `+ Add`), desktop composer, and mobile user bubbles |
| **L2 · Floating overlay** | Soft `shadow-sm`/`shadow-md`/`shadow-lg`/`shadow-xl` on unified floating overlays (`BrutalSelect`/`BrutalMultiSelect` menus, `ContextMenu`, `InformationPopover`, `BrutalDialog`, `ComposerEnginePicker`, `ComposerAddMenu`, slash/`@mention` popovers, `NewChatView` project menu, `SelectionQuoteButton`, inspector popover, thinking assembly-line strip) | `1px` `border-neutral-200`/`border-neutral-300` (`dark:border-zinc-600`/`dark:border-zinc-700`) | Context menus, dropdown panels, popovers, dialogs, sticky status strips, and floating actions detached from document flow |

Where calm neo-brutalist framing stays sharp and deliberate:

- **Lightweight desktop shell hairlines (`1px`).** Major column and header boundaries
  (left sidebar trailing edge, right sidebar and peek panel leading edge, top app/panel
  headers, settings rail, and status bar) use `1px` neutral hairlines
  (`border-neutral-200` / `dark:border-zinc-700` or `dark:border-zinc-800`) and `0px`
  radii so the workspace stays airy while retaining crisp orthogonal geometry.
- **Monochrome ink-first actions, notifications & empty states.** Primary CTA buttons
  (`BrutalButton variant="primary"`), unread indicators, inbox/sidebar counters, filter tabs,
  and delivery/status badges follow a unified monochrome ink rule (`bg-zinc-900 text-white` /
  `dark:bg-zinc-100 dark:text-zinc-900` for primary or active emphasis, `1px` neutral borders
  for passive states) — never glaring electric `#0066FF` blue buttons or mixed yellow/black
  chrome. Avoid generic "bordered square tile wrapping an icon" (`h-10 w-10 border`) empty
  states; prefer clean, quiet typography. Keep semantic red (`#C93B3B` light / `#D85E5E` dark)
  and blue (`#2B5EA7`) desaturated and reserved for destructive/error feedback and links/focus
  rings.
- **Borderless & `1px` chat reading stream.** Desktop user message bubbles stay
  borderless and shadowless (`bg-neutral-100 dark:bg-zinc-800`, `0px` corners); inline
  attachments, image tiles, and A2UI surfaces use `1px` neutral hairlines without drop
  shadows; floating text-selection actions (`SelectionQuoteButton`) use a quiet `1px`
  gray-bordered white/zinc-900 surface with soft `shadow-md`.
- **No `1px` black hover/focus/selection outlines.** Never use `1px` solid black lines
  (`hover:border-brutal-black`, `focus:border-brutal-black`, `ring-1 ring-brutal-black`,
  `border border-brutal-black bg-white`, or browser-default `:focus` black rings) to
  indicate hover, focus, or selected states. Use neutral border deepens
  (`hover:border-neutral-400` / `hover:bg-neutral-50`), filled ink/tinted surfaces for
  selected states, and soft blue `:focus-visible` outlines (suppressed on pointer clicks
  via `:focus:not(:focus-visible)` in `styles.css`).
- **Uniform `1px` sidebar status cards.** Git repository and linked pull-request status
  cards (`EnvironmentGitCard`, `PullRequestCard`) share `1px` neutral outlines
  (`border border-neutral-200 dark:border-zinc-700/80`) — never mixing `2px` black boxes
  below `1px` hairline status cards.
- **No outer-section box nesting, uniform `2px` control borders.** Settings sections
  (`SettingsCard`) carry no outer 4-sided box so discrete cards (`SettingsListItem`,
  `GridCard`, `<details>`), colored icon stamps, inputs, selects, and `surface="flat"`
  buttons inside them share a single consistent `2px` `border-brutal-black` weight — never
  mixing `1px` gray outlines next to `2px` black controls or jumping border width on expand.
- **Single-bar panel headers & full-bleed panes.** Merge view-level toggles (`Edit` /
  `Preview` / `Wrap`) into the panel's header bar before a `1px` vertical divider and
  borderless `BrutalIconButton` actions; align code gutters, tables, and page headings
  flush with the content edge.
- **Token enforcement.** `frontend/src/brutalShadows.test.ts` rejects arbitrary
  `shadow-[...]` box-shadow classes; always use the `packages/presentation/tokens.json`
  scale via Tailwind tokens or `BrutalButton`.

## Logo standard

Use [`SuzentLogo`](../../../frontend/src/components/SuzentLogo.tsx) for UI placements:

```tsx
import { SuzentLogo } from '@/components/SuzentLogo';

<SuzentLogo className="h-7 w-7" />
<SuzentLogo className="h-7 w-7" interactive />
```

`className` controls size; `interactive` defaults to false and enables cursor-following
eyes. Use 28 px (`h-7 w-7`) in headers and 64 px or larger on splash screens.
Avoid interactive instances in large lists.

The canonical 24 × 24 geometry is a black rounded square (`rx=4`) with white
5 × 5 eyes at `(5,8)` and `(14,8)`, each with `rx=1.5`. Change the component first,
then synchronize `frontend/public/favicon.svg` and the `RobotFace` primitive in
`frontend/src/components/chat/RobotAvatar.tsx`. RobotAvatar retains its own
primitive for its animation variants. Do not inline new copies of the logo or
add an outer white border.

## Memory implementation

Memory documentation has one entry point under [Memory](../../03-features/memory/README.md).
Contributors should read [Architecture](../architecture/memory-architecture.md)
for invariants and [Internals](../architecture/memory-internals.md) for classes,
storage layout, and failure behavior.

## Troubleshooting

**Backend not responding**

Verify backend is running:
```bash
curl http://localhost:25314/config
```
Should return JSON configuration.

**Frontend shows connection errors**

1. Verify backend is running: `curl http://localhost:25314/config`
2. Open DevTools in the window and check the console for the actual error
3. Ensure CORS is working (should be by default)

**Changes not appearing**

- Frontend changes: Should auto-reload. Try a hard refresh (Ctrl+Shift+R).
- Backend changes: Restart the backend (Ctrl+C, then restart).
- Desktop shell changes: Close the window and run `npm run dev` again.

**`suzent start` says no desktop build was found**

Run `npm install` and `npm run build` in `frontend/` and then in
`apps/desktop/`, or use `suzent start --dev`.
