# AGENTS.md

## Project Overview

Suzent is a personal AI agent — Python backend (FastAPI + pydantic-ai) with a React/TypeScript frontend and an Electron desktop shell (`apps/desktop`).

## Documentation

Full documentation lives in `docs/`. Each numbered folder is a sidebar section on the site:
- `01-getting-started/` — what Suzent is, quickstart, platforms, updating
- `02-using/` — how to work with the agent: tasks, projects, and setting it up
- `03-features/` — memory, tools, skills, workspace, automation, devices, GitHub sync
- `04-models/` — one page per provider, grouped into `cloud/` and `local/`, plus model roles
- `05-chat-apps/` — one page per chat app, plus access control
- `06-tutorials/` — task-oriented walkthroughs
- `07-reference/` — CLI, slash commands, settings pages, configuration, FAQ and troubleshooting
- `08-developing/` — contributor docs, grouped into `contributing/`, `architecture/` (how it works today), and `protocols/`; planned work and known gaps go in `roadmap.md`, not in those pages

`docs/` powers the user-facing site at suzent.com/docs. Keep `01` to `07` written for users (settings, steps, plain language; no class names, REST tables, or code internals) and put implementation detail in `08-developing/`.

## General Principles

- Follow OOP principles and write idiomatic, Pythonic code
- Use type hints everywhere in Python
- Keep functions focused on a single responsibility
- No unnecessary abstractions: three similar lines beat a premature helper
- Don't reach for a new agent tool first: use existing tools, context, a skill or an existing tool's parameter if one works, and say in the PR why they don't (`docs/08-developing/contributing/development-guide.md#before-adding-an-agent-tool`)

## Package Management

- Use `uv` for all Python dependency management (`uv sync`, `uv add`, `uv run`)
- Frontend: use `npm` inside `frontend/` or `apps/desktop/`

## Python Backend (`src/suzent/`)

- Python 3.12+; use modern syntax (`match`, `TypeAlias`, `type X = ...`)
- Async-first: prefer `async def` for I/O-bound operations
- Use `loguru` logger — follow log levels in `CONTRIBUTING.md`:
  - `DEBUG`: diagnostics, state transitions
  - `INFO`: lifecycle events, successful operations
  - `WARNING`: recoverable failures, fallbacks
  - `ERROR`: unrecoverable failures with `traceback.format_exc()`
- Never log secrets, credentials, or PII
- Use `pydantic` models for data validation at system boundaries
- Use `from suzent.logger import get_logger` then `logger = get_logger(__name__)` — never `from loguru import logger` directly. `get_logger` binds the module name that the configured log format renders; it returns the one centralized loguru logger rather than creating a new one

## Frontend (`frontend/src/`)

- React functional components with hooks only — no class components
- TypeScript strict mode; always type props and return values
- Follow existing component patterns in `frontend/src/components/`
- Respect the L0/L1/L2 calm neo-brutalist surface, border, and shadow hierarchy (`docs/08-developing/contributing/development-guide.md#surface-border-and-shadow-hierarchy` and `packages/presentation/README.md`): prefer styling via the unified shared primitives (`BrutalButton`, `BrutalIconButton`, `BrutalSegmentedTabs`, `BrutalSelect`, `BrutalMultiSelect`, `BrutalOnOff`, `InformationPopover`, `ContextMenu`, `BrutalDialog`) instead of per-page overrides; keep header/toolbar chrome icon buttons (`BrutalIconButton` with default `variant="ghost"`) and desktop user message bubbles (`UserMessage`) borderless and shadowless; use `1px` neutral/semantic hairlines (`border-neutral-200`/`border-neutral-300`, `dark:border-zinc-600`–`dark:border-zinc-800`) for shared primitives, desktop shell pane/header dividers, composer (`ChatInputPanel`), engine picker (`ComposerEnginePicker`), new-chat controls (`NewChatView`), workspace footers, sidebar Git/PR cards, Memory panels/cards, settings pages/cards, inline chat attachments/images, and A2UI surfaces; keep `BrutalSegmentedTabs` on its calm neutral track + `bg-white shadow-xs` (`dark:bg-zinc-700`) active slider and `BrutalOnOff` monochrome ink-first (low-glare, no neon fills); never use `1px` pure-black hover/focus/selection outlines (`hover:border-brutal-black`, `focus:border-brutal-black`, `ring-1 ring-brutal-black`, or raw browser black focus rings) — use neutral border deepens, tinted/filled active states, and soft blue `:focus-visible` outlines; use `1px` gray-bordered floating surfaces with soft shadow (`shadow-sm`/`shadow-md`/`shadow-lg`/`shadow-xl`) for popovers, menus, dialogs, and sticky strips; keep notification chrome (unread dots, counters, inbox/status badges) monochrome ink-first rather than mixing yellow and black
- Use `i18n` for all user-visible strings
- Return early on `isImeComposing(e)` (`frontend/src/lib/ime.ts`) in any key handler that can fire while typing text, including document/window listeners: on macOS the Enter that confirms an IME candidate otherwise sends or submits

## Testing (`tests/`)

- Write `pytest` unit tests for new functionality
- Use `pytest-asyncio` for async tests (`asyncio_mode = "auto"`)
- Mark appropriately: `@pytest.mark.sandbox` (requires Docker), `@pytest.mark.integration` (external services), `@pytest.mark.slow`
- Run: `uv run pytest` or `uv run pytest -m "not sandbox"` to skip Docker tests

## PR Titles and Releases

A merged PR's title becomes a line in the release notes of every product whose files it changes. Nothing else needs to be written for a release.

- Write the title for users: what they can now do, or what was fixed. `feat(mobile): Switch computers from the chat list` is shown as "Switch computers from the chat list"
- Use `feat`, `fix`, `perf` or `style` (or no prefix) for changes users can notice. `refactor`, `chore`, `build`, `ci`, `docs` and `test` are left out of the notes and do not start a release
- Squash-merge with the PR title as the commit title
- Do not add files under `.releases/changes/` and never change product versions in a feature PR
- Releases are patches. Only a maintainer decides that one is minor or major; do not add a version override unless they asked for it

Details: `docs/08-developing/contributing/releasing.md`.

## Code Style

- Run `pre-commit run --all-files` before committing
- Linter: `ruff` (configured in `pyproject.toml`)
- No commented-out code; no TODOs without a linked issue
- Comments only when the *why* is non-obvious — never explain what the code does

## Architecture Notes

- Agent logic lives in `src/suzent/core/` and `src/suzent/nodes/`
- Tools are registered in `src/suzent/tools/`
- Channel integrations (Telegram, Slack, Discord) live in `src/suzent/channels/`
- Memory system uses LanceDB (`src/suzent/memory/`)
- Sandbox execution uses Docker (`src/suzent/sandbox/`)
- Skills are in `skills/` at the repo root
