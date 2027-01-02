---
name: suzent-desktop
description: Setup, OS accessibility/screen-recording troubleshooting, and custom canvas/game reference for Suzent's desktop CUA plugin. Routine `desktop` tool calls do not need this skill because the `desktop` tool schema is self-contained.
---

# Desktop CUA troubleshooting & advanced recipes

## Setup & permission diagnostics

- If `desktop` reports `cua-driver` is unavailable, tell the user to install/enable the **Desktop** plugin in **Settings → Plugins** (or run `suzent plugin install desktop`).
- On macOS, `denied:` on `observe` or `act` indicates missing **Accessibility** or **Screen Recording** permission for the host terminal / Suzent app in **System Settings → Privacy & Security**.

## Waiting for a visual region

Observe a specific window first. In `execute_lines`, use one wait alone or as the final line, e.g. `click #3` followed by `wait_change 100 200 800 600 1500`.

- `wait_change x0 y0 x1 y1 [timeout_ms]` compares against a recent matching pre-action frame when available, otherwise the first fresh sample.
- `wait_stable x0 y0 x1 y1 [timeout_ms] [stable_ms]` waits for fresh samples to stay visually similar. Stability defaults to 250 ms or half the timeout, whichever is shorter; specify 50 ms to less than the timeout.

Use ordered top-left and bottom-right corners on the observed 0–1000 grid. Timeout is 100–5000 ms (default 2000). These thumbnail checks are approximate, not proof of success. On timeout or scope mismatch, observe again rather than blindly repeating the action. Waits do not grant input permissions.

## Custom canvas, game, and non-UIA surfaces

- DirectX / OpenGL / SDL / Canvas apps often expose `0` in-app UIA controls. Batch semantic `@"visual target"` lines in one `desktop(action="act", app="...", lines=[...])` call so multiple targets on the same screen are grounded together in a single vision pass.
- For overlapped items (fanned cards, stacked tabs) or continuous sliders, describe the visible region or percentage directly (e.g. `click @"底部进度条约 30% 处"`).
- Supported `lines` verbs (1–12 per call): `open`, `focus`, `click`, `double`, `right`, `hover`, `drag`, `type`, `press`, `scroll`, `wait`.

## Bounded navigation

Batch known steps with `act`. For uncertain navigation in one observed window, `perform` (vision, Auto/Full) chooses from 1–5 distinct single-use grid clicks, hovers or scrolls. Supply `app`, `window_id`, `objective`, `expected` and `lines`. Each input is rechecked and gated separately. Optionally set `after_action_wait` to one region wait as above; it runs in the same batch after each input. Timeout stops the task.

Use `expected_title="Preferences"` only if that exact, case-sensitive window title is the entire success criterion. The scoped title is checked before selection and after each action; a match needs no model confirmation. A title cannot prove that a setting was saved. Otherwise omit it and inspect the actor's report and current image. A small visual update may include the immediately preceding image for comparison; neither change nor stability proves success. Comparison images are task-local.

## Guardrails

- Password inputs, shell/terminal apps (`cmd`, `powershell`, `bash`, `Terminal`), and OS run launchers (`Win+R`, `Alt+F2`) are hard-blocked.
- Ask the user before clicking controls that send external messages, delete data, complete purchases, or alter security settings.
