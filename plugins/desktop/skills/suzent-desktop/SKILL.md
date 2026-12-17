---
name: suzent-desktop
description: Drive native desktop applications with Suzent's in-process CUA driver, projected #N element tables, and 3-tier UI grounding. Use when asked to open, inspect, or operate any desktop app on this computer.
---

# Desktop computer use

Use the `desktop` tool. Every call runs directly on the host desktop via in-process native bindings (`cua-driver`) — never shell out and never run GUI automation inside the Docker sandbox.

If the tool reports `cua-driver` is not installed, tell the user to install/enable the **Desktop** plugin in **Settings → Plugins** (or `suzent plugin install desktop`).

## Core workflow (1-2 turns, not 6+)

1. **Observe once** (or open + act directly when you already know the visible label):
   - `desktop(action="observe", app="网易云音乐")` returns the active window's numbered element table projected onto a `0..1000` coordinate grid:
     ```
     #3 textfield "搜索音乐、视频、歌词" @285,52
     #14 button "播放全部" @180,240
     #22 statictext "La Mamá de la Mamá" @240,365
     ```
   - `desktop(action="windows")` lists all open windows (`window_id`, `pid`, `app`, `title`, `minimized`).
2. **Batch predictable steps into ONE `act` call**:
   - `desktop(action="act", app="网易云音乐", lines=['click #3', 'type "周杰伦"', 'press enter'])`
   - Or use semantic `@"target"` grounding (resolved automatically through **Tier 1 AX fuzzy/ordinal -> Tier 2 Choice model -> Tier 3 Vision grounder**):
     `desktop(action="act", lines=['open "网易云音乐"', 'wait 400', 'double @"La Mamá de la Mamá"'])`
   - `act` automatically appends `[NO_CHANGE]` / `[REPEAT_WARNING]` / `[WARN]` diagnostics plus the updated `#N` element table (`observe_after=True`), so you do NOT need a separate `observe` call after acting.
3. **Verify & never stall half-done**:
   - Never assume `"ok:"` alone means the user's goal succeeded. Check the updated `#N` controls (or call `desktop(action="check", app="...", question="Is track 02 currently playing?")` when visual pixel verification is needed).
   - If `[NO_CHANGE: ...]` appears, try an alternative control or shortcut immediately; never repeat the exact same ineffective action 3 times (`stuck:`), and never stop without either finishing the task or reporting the specific blocker.

## Command line syntax (`lines`)

Each entry in `lines` (up to 12 per call) is one concise command:

- `open "App Name"` — focus running app (restoring from minimized/tray) or launch installed app
- `focus "App Name"` — bring an existing window to the foreground
- `click #14` | `click @"搜索框"` | `click 285 52` (0..1000 grid)
- `double #22` | `double @"La Mamá de la Mamá"`
- `right #22` | `right @"文件名"`
- `type #3 "search text"` | `type @"搜索框" "search text"` | `type "text"` (single line; follow with `press enter` to submit)
- `press enter` | `press space` | `press ctrl+l` | `press alt+left`
- `scroll down 4` | `scroll up 3` | `scroll @"歌单列表" down 6`
- `wait 300` (milliseconds, 0..5000)

## Safety & guardrails

- Password fields, terminal/shell launches (`cmd`, `powershell`, `bash`, `Terminal`), and system run shortcuts (`Win+R`, `Alt+F2`) are unconditionally blocked.
- Stop and ask the user before clicking buttons that send messages, delete files, make purchases, or alter system/account security.
