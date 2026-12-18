---
name: suzent-desktop
description: Setup, OS accessibility/screen-recording troubleshooting, and custom canvas/game reference for Suzent's desktop CUA plugin. Routine `desktop` tool calls do not need this skill because the `desktop` tool schema is self-contained.
---

# Desktop CUA troubleshooting & advanced recipes

## Setup & permission diagnostics

- If `desktop` reports `cua-driver` is unavailable, tell the user to install/enable the **Desktop** plugin in **Settings → Plugins** (or run `suzent plugin install desktop`).
- On macOS, `denied:` on `observe` or `act` indicates missing **Accessibility** or **Screen Recording** permission for the host terminal / Suzent app in **System Settings → Privacy & Security**.

## Custom canvas, game, and non-UIA surfaces

- DirectX / OpenGL / SDL / Canvas apps often expose `0` in-app UIA controls. Batch semantic `@"visual target"` lines in one `desktop(action="act", app="...", lines=[...])` call so multiple targets on the same screen are grounded together in a single vision pass.
- For overlapped items (fanned cards, stacked tabs) or continuous sliders, describe the visible region or percentage directly (e.g. `click @"底部进度条约 30% 处"`).
- Supported `lines` verbs (1–12 per call): `open`, `focus`, `click`, `double`, `right`, `hover`, `drag`, `type`, `press`, `scroll`, `wait`.

## Guardrails

- Password inputs, shell/terminal apps (`cmd`, `powershell`, `bash`, `Terminal`), and OS run launchers (`Win+R`, `Alt+F2`) are hard-blocked.
- Ask the user before clicking controls that send external messages, delete data, complete purchases, or alter security settings.
