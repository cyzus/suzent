# Suzent Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [v0.34.8] - 2027-01-02

### Release notes
- Dictate chat messages offline on iOS and Android, with optional TinyASR on desktop
- Stabilize DashScope Qwen-Omni realtime sessions and error recovery
- Observe canvas changes while the actor is deciding
- Verify explicit title goals locally and compare bounded observations
- Choose models consistently across chat, Model Roles and Voice & audio
- Streamline PR hover card and add on-demand PR status lookup
- Scope heartbeat UX to Regent with idle-hidden header badge and live status
- Open cached conversations faster and keep streaming progress and pending approvals visible
- Use subtle rounded scrollbars in light and dark mode
- Collapse consecutive chat events and show details on demand
- Unblock event loop, shorten SQLite write locks, and fix P2 runtime bugs
- Restore EKG pulse animation, remove top-bar popover, and drop sidebar dividers
- Keep activity times and expand arrows next to session names
- Cache decision models & GoogleProvider per loop and offload create_agent
- Open long conversations and switch between chats faster
- Unify Runtime & Context inspector rows and add Workspace back button
- Show work before and after a restart in one activity timeline
- Keep dictation in-place without top bar or layout shift

## [v0.34.7] - 2027-01-02

### Release notes
- React to screen changes and interrupt desktop tasks by voice
- Align daily brief and resolved status mark colors across desktop and mobile
- Render resolved status marks as neutral borderless checkmarks
- Speed up desktop control in long chats and recheck targets on animated screens

## [v0.34.6] - 2026-12-31

### Release notes
- Filter model role choices by provider with quick search
- Auto-play TTS speech clips in the phone app

## [v0.34.5] - 2026-12-29

### Release notes
- Follow long jobs as a step-by-step checklist in the chat
- Follow the agent's checklist in one line above the message box
- Follow dialogs and alerts that a click opens in desktop control
- Let the agent know when you write from your phone
- Name circle chats after the agent and the channel, such as "suzent @ ops"
- Show pictures in canvas cards, and keep finished canvases in the reply
- See what to do next in Regent's side panel
- Answer sessions from Regent's to-do panel, and see finished work
- See what Regent suggests next, and start it with one click
- Start the day with a short brief from Regent, and read hand-offs and wake-ups at a glance
- Learn lessons from whole conversations overnight, and draft skills from them for you to turn on
- Share your location once when the agent asks
- Regent suggests what to do next whenever work moves on, not once a day
- Regent no longer searches files or loads skills itself, and its Tools tab lists everything it has
- Show the memories behind a reply next to its sources
- Web page loading bar now runs along the bottom of the tool row
- The side panel no longer shifts when something in it unfolds
- Question cards no longer look unanswered or mix up answers
- Keep phone connections alive through brief relay outages and isolate slow streams
- Edit suggested replies below the conversation and see Regent’s next steps on your phone
- Remove legacy yellow-and-black borders from approvals, activity rail, and chat chrome
- Read Regent’s daily brief and edit suggested next steps before sending
- Send suggested replies with one click or tap and edit them on right-click or long press
- Keep nested sub-agent and forked chats under their parent in the chat list

## [v0.34.4] - 2026-12-25

### Release notes
- Connect Feishu or Lark by scanning a QR code
- Set up Telegram, Discord and Slack bots in fewer steps
- Set up in two steps and create your identity along the way
- Run Suzent on Linux servers and in containers from one download, and save what a run did with `suzent run --atif`
- Use less context in long chats by not repeating unchanged goals, tasks and memories
- Show the turn number, such as 31/48, in the chat minimap preview
- Make GitHub and Notion icons visible in dark mode, and remove duplicate back arrows

## [v0.34.3] - 2026-12-24

### Release notes
- Ask what Suzent is doing during a voice call, or turn on live commentary
- Faster clicks and key presses in desktop control, especially on macOS
- Remove online skill search and install from the Plugins page

## [v0.34.2] - 2026-12-23

### Release notes
- Intelligent UI primitives, strict HTML CSP/themes, and inline a2ui streaming
- Prevent narrow-column kv overflow and metric clipping on long CJK values
- Fix voice settings saves by excluding read-only dictation metadata
- Tighten bullet lists and code block line height in replies
- Group chats started from outside under Inbound (来访), by source
- Send Qwen Omni screen frames through DashScope only during explicit voice sharing
- Show the header title for pinned and older chats
- Make /clear empty the model's history and trim the desktop menu
- Smooth out slash commands typed in the desktop app
- Show a picked slash command as a chip
- Approve tool requests with ⌘+Enter on Mac
- Fix the floating voice companion getting stuck when hidden during a drag
- Connect directly on the same Wi-Fi after your computer's address changes
- Prepare macOS and Linux for the move to the desktop app

## [v0.34.1] - 2026-12-22

### Release notes
- Add built-in Antigravity ACP agent support and zero-wakeup external CLI session discovery and transcript import.
- Prevent long chats from freezing the desktop app after repeated settings changes or renames.
- Speed up desktop CUA and Live-to-agent delegation with a lock-free screenshot-only FrameRing, direct multimodal post-action JPEG returns on DesktopTool(act), incremental canvas layout-shift baselines and direct Win32 game batch clicks, six-stage timing telemetry, and shared per-chat DesktopSession + live screen/action context handoff.
- Allowing a tool from your phone responds faster on long chats, and the button you tapped shows a spinner while it is sent.
- Prevent database write timeouts when agent inbox delivery overlaps with chat or task updates.
- Refine inline file chips with extension-specific icons, add status-aware GitHub pull request chips with hover cards and context menus, and fix mid-word wrapping in chat replies.
- Add an end_call tool for realtime Live Voice sessions that gracefully finishes the goodbye audio before disconnecting while keeping delegated background tasks running.
- Tool approval desktop notifications now include Allow and Deny buttons with a tool and command summary, so you can approve or deny requests without switching back to the Suzent window.
- Open a conversation in a new window from its sidebar menu.
- Keep Suzent responsive while loading project unread counts on large chat histories.
- Add a unified 3-preset Text size setting (Small / Default / Large) in Appearance settings, consolidating chat text size into a single global control.

## [v0.34.0] - 2026-12-20

### Release notes
- Keep multi-approval turns unified in a single assistant message across chat switches and slow reloads, restore missed pending approvals, and mark approved calls as user-allowed immediately.
- Returning to a chat restores pending tool approvals promptly, limits waits for stalled previews, and keeps completed replies visible during refresh.
- Add an icon-toggled word-wrap control to chat code blocks, fix inner code whitespace override, add thin scrollbars, and use CJK-safe sans-serif for line counts.
- Fix DPI-virtualized window screenshots, post-click HWND 0x0 false errors, 0-UIA game click hold timing, passthrough overlay filtering, and inline multimodal observe screenshots.
- Desktop control can open apps that aren't running yet on macOS and Linux again, using the same app list as the desktop driver.
- Fix Win32 Python thread Per-Monitor DPI v2 cursor scaling, multi-frame SendInput game/canvas click delivery, fast DWM game capture, Steam InstallLocation app discovery, and desktop overlay micro-button hit-testing.
- Replace voice overlay buttons with bidirectional mic mute, dynamic stop, and call hangup, and add live Light/Dark theme plus screen-backdrop luminance contrast adaptation.
- Return resized single images directly to vision-capable main models via multimodal ToolReturn in read_file and analyze_visual (with automatic independent-model fallback for text-only models), update independent vision model routing to explicit vision role -> active model -> strong vision fallback, and add non-mutating sliding-window reclamation for historical tool-returned images.
- Keep the vision role inheriting the primary model by default during provider model discovery unless the primary role has no vision-capable model.

## [v0.33.2] - 2026-12-19

<!-- highlights -->
### Highlights

- **Calm Neo-Brutalist UI unification across the desktop.** Design tokens, chat, sidebars, Regent queue dividers, background tasks, shell command details, citation popovers, browser, memory, and settings now share one cohesive monochrome-first style, with cleaner CJK-safe typography and `ask_question` forms kept out of the Canvas sidebar.
- **Upgraded image and video previews.** File and chat media gain a unified custom video player, a zoomable image stage, macOS-safe lightbox controls, and a dedicated footer so captions and gallery arrows never cover wide or tall images.
- **Clearer sub-agent tracking and Browser history.** Sub-chats started by a reply appear in a framed list with live status marks matching the chat list (no premature finished ticks), and the Browser sidebar restores newest-first web search and fetch history for AG-UI and Code Mode chats.
- **Refreshed companion phone apps.** Paired iOS and Android clients get rounded chats and composers, a calmer chat list with last-message previews and progress rings, and agent cards matching the desktop.

**中文版：**

- **桌面端界面全面统一为克制的 Neo-Brutalist 风格。** 设计 token、对话区、左右侧边栏、Regent 队列细分隔线、后台任务、shell 命令详情、引用气泡、浏览器、记忆与设置页面统一为一致的单色克制体系，优化中文排版，并防止 `ask_question` 表单误入 Canvas 侧栏。
- **图片与视频预览体验升级。** 新增统一自定义视频播放器、可缩放图片舞台与 macOS 适配的灯箱控件，宽图/长图的多图切换与标题移至底部栏，不再遮挡画面内容。
- **子会话状态与浏览器历史更清晰。** 回复派生的子会话以带框列表集中展示，采用与对话列表一致的实时状态标（不再误显已完成对勾）；浏览器侧栏恢复按最新优先排列的 AG-UI / Code Mode 搜索与网页抓取历史。
- **配套手机端同步焕新。** iOS 与 Android 端换上圆角对话与输入框、更清爽的末条消息预览与进度环，以及与桌面一致的 Agent 卡片与提问样式。
<!-- /highlights -->

### Release notes
- Align background task list, shell command detail view, sub-agent status badges, and agent avatars to Suzent's calm Neo-Brutalist style with monochrome icons, hairline dividers, cleaned descriptions, and CJK-safe sans-serif labels.
- Align image and video previews with the calm Neo-Brutalist design system, adding a unified custom video player, zoomable file image stage, and macOS-safe lightbox controls.
- Unify Suzent desktop UI into a calm Neo-Brutalist style across tokens, primitives, chat, sidebars, browser, memory, and settings; prevent ask_question forms from entering the Canvas sidebar; fix duplicate sub-agent user rows with image attachments.
- Restore web search and webpage fetch history in the Browser sidebar for AG-UI and Code Mode messages, remove the duplicate Return to browser button and invert history order to newest-first, and polish citation popovers and message footer icons to Suzent's calm Neo-Brutalist style.
- Refresh the phone apps' look: rounded chats, composer and buttons, a calmer chat list with last-message previews and progress rings, smoother navigation, and agent cards and questions that match the desktop.
- Replace dangling vertical thread spines in RegentQueue with clean horizontal hairline dividers, crisp idle status squares, CJK-safe sans-serif headings/timestamps, and monochrome toolbar controls.
- Sub-chats a reply started now appear in a framed list under it, each with its agent, task, status and a way in.
- Sub-chat status under a reply now uses the same marks as the chat list, and a delegated task no longer shows a finished tick while its sub-agent is still running or has stopped.
- User image attachments with wide or tall aspect ratios are no longer covered by overlaid captions or arrows; multi-image controls now sit in a footer below a framed image stage.

## [v0.33.1] - 2026-12-18

### Release notes
- Deduplicate and slim CUA prompts across realtime voice, DesktopTool schema/guidance, and vision/choice grounders.
- Fix desktop CUA click/drag screenshot_context_missing failure after UIA-only or screen-watch observations and expand post-action element preview.
- Dictation shows your words while you speak when the Transcription model is a live one, such as Gemini's transcribe-live models.
- A phone that was removed from your devices can join again: it asks with a new key, and the computer says why an approval failed instead of pointing at the connection.
- Desktop notifications, unread marks, and Regent waiting badges now share a monochrome ink style, with Inbox unread dots aligned on the right, borderless Inbox source icons, and centered sidebar status marks.
- On Windows, chats no longer stop loading after the backend has run for a while, caused by git status checks hanging on an inherited input pipe.

## [v0.33.0] - 2026-12-18

### Release notes
- Saving and restoring a long chat's agent state each turn is several times faster, and tool-batch checkpoints no longer rewrite their tool output on the next save.
- Approval cards appear about a second after a tool call is flagged, with the full reason streaming in afterwards, instead of waiting up to 20 seconds or more for it.
- A reply that stopped to ask for your approval now says it is waiting on you instead of looking finished and empty, and a turn still streaming is no longer saved twice when another Suzent process opens the same data folder.
- Feed bounded session approval precedents into the Auto Mode permission classifier (with read-only sub-agent inheritance and high-risk red-line exclusions) and recognize same-repository git worktrees as workspace paths to eliminate repeated manual approval prompts.
- Approving or denying a tool now updates its badge right away instead of after the resumed run gets going.
- Upgrade the thinking assembly-line animation to a faster 3-slab snap sequence with spring physics, dark-mode contrast, and uniform scaling.
- The server now exits as soon as its shutdown finishes, instead of sometimes lingering until it was force-killed.
- Background command results in chat now show a terminal icon, the task and how it ended, and their output without stray color codes, and they line up with the replies around them.
- Show live visual feedback when the agent browses — animated cursor trajectory, click ripples, target highlight boxes, masked action HUDs, a status bar in the built-in browser and preview pane, and a Release current tab button in the browser extension popup.
- Long chats open and save much faster: the chat log now records a snapshot of the conversation from time to time, so reading it no longer replays its whole history.
- Long chats no longer freeze the app at the end of a turn: opening a chat no longer holds up other chats' saves, and turn-end bookkeeping no longer runs on the server's main loop.
- Fix OpenGL/DirectX window screenshot fallback, skip redundant titlebar-only decision calls, and batch multi-target vision grounding.
- In-process cua-driver desktop computer use with Freefall-style 4-tier parallel grounding, click-through Electron cursor/target overlay, and refined realtime voice screen-watch UX.
- Prefer independent window-scoped background CUA input without moving the real OS mouse cursor, escalating to foreground only when required and immediately restoring the user's cursor position.
- Add Freefall-style post-action CUA verification (adaptive UI settle, [NO_CHANGE] & changed-region diagnostics, repeated-step stuck guard, and desktop_check / action='check' verifier) plus draggable 3D voxel overlay micro-controls (Stop, Captions toggle, Dismiss, selective hit-testing, and Ctrl+Shift+. emergency stop).
- Add an action-choreographed 24^3 WebGL2 Bayer-8 voxel companion and whisper-quiet live transcript & status HUD to the click-through desktop CUA overlay, with OS capture exclusion (setContentProtection) and automatic cursor/target dodge.
- The desktop app now waits for and connects to a Suzent backend that is still starting (for example one launched with suzent serve) instead of failing with "Another Suzent backend is already using".
- Reopening Suzent right after quitting it no longer gets stuck on the previous backend or silently does nothing: the window waits for the new backend, and a launch made while the app is still closing opens it again once it has closed.
- On Windows, the window buttons in the title bar now dim with the page behind confirmation dialogs, search and other pop-ups instead of staying bright white.
- Dictation works with Gemini's speech-to-text models such as gemini-transcribe-1.
- Dictate messages: a microphone button turns speech into text in the message box to edit before sending, next to a separate voice mode button for live conversation.
- Queued messages have a cleaner look, can be dragged by the whole row, and can be edited before they are sent.
- Fixed several-second freezes at the start of a turn in long chats and during voice calls.
- Fix Gemini 4 Live realtime voice tool responsiveness by applying the Gemini 3.8+ blocking tool profile, returning desktop CUA screenshots inline via FunctionResponse.parts, defaulting server VAD start sensitivity to auto alongside client-side EchoGate, and keeping spoken commands responsive over background media playback.
- Fix Windows 11 desktop overlay drag capture, DirectComposition alpha hit-testing, and instant micro-control button clicks.
- Show the desktop 3D voxel companion only while live voice is active and the Suzent window is not in the foreground.
- Fixed the app freezing after an agent ran a git command with a long -c option.
- `suzent stop` now asks the server to shut down cleanly, finds one that is still starting, and ends its child processes too instead of leaving them running.
- On Windows, the window buttons turn see-through while a dialog or the image viewer dims the page, and the image viewer keeps the picture below them.
- Opening a chat with many file edits is much faster: whole-file snapshots for edit diffs now load when you open a diff instead of with the chat.
- Opening or switching back to a chat that is still running shows its progress instead of replaying the opening animation.
- Speed up mobile Files and Inbox loading with cached O(1) artifact lookup, ETag/304, server-side image thumbnails, slimmed mailbox pages with on-demand raw payloads, inlined chat statuses, composite SQLite indexes, and lighter background polling.
- Align mobile iOS and Android chat lists with desktop ChatList sub-agent and fork hierarchy presentation: tree guide/elbow connectors, fork branch icons, boxed L4+ depth badges, semantic nested vs sub-agent fold chips, recursive collapsed subtree and project status rollup, and live fork title / ACP summary metadata.
- Stream Regent send_message bubbles live across desktop, iOS, and Android, fix desktop/mobile Regent thinking indicators and reconnect sync, align mobile Regent chat UI to desktop borderless prose with attachment support, dispatch links, and one-tap return navigation, and streamline the mobile Regent sheet with project filtering, swipe-to-resolve, and conditional swipe-to-cancel wake-ups.
- @ mentions of files, folders and chats now show as a light underlined link with a small icon, the same in the message box and in sent messages, and chat mentions are readable in dark mode.
- Track PRs created in chat shell commands (including manual git worktrees) and show PR state, CI checks, and review status in the right sidebar.
- Long chats no longer freeze the app at the start and end of each turn: checks that only need a chat's settings no longer load and re-serialize its whole history, which made the chat time out while loading.
- A finished reply now stops showing as running, and sends your queued messages, as soon as it is saved instead of after background cleanup.
- Unread and waiting counts on desktop and phone now share one badge style: a small dark tile that turns light in dark mode.
- A running sub-agent's chat now uses the same message box as every other chat: press Enter to redirect it and use the stop button to stop it.
- Vector search over memory is now off by default and has its own switch in Settings → Memory System; memory keeps working without it.
- Add provider preset voice selectors, custom voice ID support, speaking style instructions, OpenAI realtime speed control, and live voice preview to Voice & audio settings.

## [v0.32.3] - 2026-12-17

### Release notes
- A second Suzent backend no longer starts on a data folder another one is already using; the app now says which running Suzent holds it instead of both fighting over the same chats and logs.
- A stuck database write no longer freezes the whole backend: it now fails after two minutes, and the log names whatever is holding up background work.
- On Windows, the minimize, maximize and close buttons now dim along with the page while the full-screen image viewer is open.
- Settings, chat and Plugins now show a preview of the page loading in, with the cube animation on top, instead of a bare spinner or text.
- Evaluate parallel deferred tool approvals concurrently, offload agent inbox SQLite calls off the event loop to avoid 10s stalls, and log explicit decision-model timeouts.
- Upgrade the app's interface to React 19, with fewer stutters while a reply streams in.
- Long chats stay smoother: typing or a streaming reply no longer redraws every earlier message.
- Move the desktop interface to Tailwind CSS 4 for faster builds, and show the light yellow hover and highlight tints that never appeared before.

## [v0.32.2] - 2026-12-15

### Release notes
- Permission prompts stay compact: a long command scrolls in its own box, so the risk reason and the Allow and Decline buttons stay on screen.
- Auto permission review now uses the configured Decision model first to fast-path safe actions, calling the lightweight reviewer model only to explain flagged or low-confidence actions for user approval.
- Reduce delays when switching conversations while Suzent indexes project artifacts.
- Switching chats no longer aborts or drops updated messages behind stale cache, connects immediately over localhost on Windows, and avoids lingering on the Connecting to Neural Core screen.
- Chat minimap previews now render markdown and show background wake-ups (scheduled tasks, messages from other chats, goal mode, restarts) the way the chat does.
- Speed up conversation forking and switching into Claude Code/Codex sessions with single-transaction forks, zero-wakeup local transcript import, cached CLI discovery, optimistic fork/adopt switching, and debounced sidebar refreshes.
- A phone in your device list can connect directly to your other computers from My devices, without scanning their QR codes.
- Session auto-titling and Regent dispatch naming now produce concise sidebar-friendly titles, protect explicit channel/dispatched/user-renamed titles from being overwritten, refine low-signal openers once real context arrives, sync renamed cron task titles, and show full title tooltips in Regent's queue.
- A reply that started sub-agents now shows a sub-chat line under it, so you can open each sub-agent's chat beside the conversation in one click.
- Fix WAITING ON YOU false negatives and stale false positives: raise judge max_tokens for reasoning models (chat_status, goals, mailbox), add structured 4-way turn_outcome classification with optional Decision-model confidence gating, strip reminder wrappers and include Regent dispatch/bound-task context, prioritize session-bound tasks in plan_reminder_hook so they survive the reminder budget, and expire soft reply waits after 48 hours while keeping hard waits explicit.

## [v0.32.1] - 2026-12-15

### Release notes
- Conversations no longer get stuck on the loading screen while other chats are running or right after the backend restarts; a chat that still fails to load now offers a retry.
- Try again on the loading screen now reconnects right away instead of waiting for a stalled request to time out.
- Opening a conversation you had just hovered over in the sidebar no longer leaves it stuck on the loading screen.
- Sync Electron nativeTheme.themeSource with the app theme mode so Windows minimize and maximize caption buttons render contrasting hover highlights even when app and OS themes differ.

## [v0.32.0] - 2026-12-13

<!-- highlights -->
### Highlights

- **Regent's board and status console, redesigned.** Regent's left thread board and right status panel are rebuilt around what needs you: only real approvals and questions light up yellow, and chats opened beside Regent always show their title. The normal agent's right sidebar now puts the working folder and branch on top, with Git status that matches VS Code.
- **Forks and sub-agents nest under their chat.** Forked conversations and sub-agents sit under the chat they came from in a tree up to three levels deep, on desktop, Android and iOS, with status rolled up to the parent.
- **Longer, steadier runs.** Long tasks no longer stop after 50 model requests, replies cut off mid-reasoning are retried, `suzent run --time-budget` gives a one-shot run a time limit, and OpenAI-compatible providers such as Fireworks keep each chat on one server so more of every request comes from the prompt cache.
- **Phone approvals that don't stall, and a refreshed phone app.** Approving a tool from your phone no longer stalls the chat or asks twice. The phone app gets a triage-friendly inbox, a Files tab with everything the agent made, a chat list that opens like Regent's board, and new chats that start on your desktop's model.

**中文版：**

- **Regent 看板与状态面板全新设计。** Regent 左侧会话看板和右侧状态面板围绕"需要你处理的事"重做：只有真正的审批和提问才会亮黄色，在 Regent 旁边打开的对话总能显示标题。普通对话的右侧栏把工作目录和分支放在最上面，Git 状态与 VS Code 保持一致。
- **分叉对话和子代理归到原对话下面。** 桌面、Android 和 iOS 上，分叉出的对话和子代理都会嵌套在它们来自的对话下，最多三层，状态汇总到上层。
- **运行更久、更稳。** 长任务不再在 50 次模型请求后停下，推理被截断的回复会自动重试；`suzent run --time-budget` 可以给单次运行设时间上限；Fireworks 等 OpenAI 兼容服务会让同一对话固定在同一台服务器上，更多请求能命中提示缓存。
- **手机审批不再卡住，手机端全面更新。** 在手机上批准工具调用不会再卡住或重复询问。手机端新增便于分拣的收件箱、列出 Agent 产出的 Files 标签、像 Regent 看板一样排列的对话列表，新对话也会使用电脑上的默认模型。
<!-- /highlights -->

### Release notes
- Move streaming tool activity animations into a space-aware in-flow slot across desktop, iOS, and Android, middle-truncate long filenames, and use basenames in mobile tool labels so narrow panes never overlap text or step counts.
- Redesign the normal Agent right status bar (Environment with working directory and branch on top, flat non-collapsible sections with View all actions, Instructions & skills with inline expandable session memory replacing the standalone Memory block, and standalone Git status at the bottom) and align backend git status with VS Code by ignoring untracked nested Git repositories under -uall.
- OpenAI-compatible providers such as Fireworks now keep each chat on the same server, so more of every request is read from the prompt cache.
- Render canvas selections and form submissions as readable structured receipts in chat history instead of raw JSON.
- Chats opened beside Regent now show their title even when missing from the sidebar list.
- Raise chat status turn judgement token budget so multibyte JSON responses are not truncated.
- Nest forked conversations and sub-agents under their originating root chat in a real multi-level tree capped at 3 visual levels across desktop, Android, and iOS, with semantic fold defaults, recursive status rollup, and fork-safe cascade deletion.
- Runs limited to a named set of tools no longer carry prompt sections for memory, citations, sub-agent models, to-dos or tool search that they cannot use.
- Make grep_search respect .gitignore in both ripgrep and Python fallback to avoid timing out on cache directories.
- Removed the redundant Completed status banner above the composer in finished sub-agent conversations.
- Fix LanceDB delete_memories_by_source_file for non-ASCII filenames (matching both ASCII-escaped and UTF-8 JSON via literal contains()) and deduplicate identical content rows in archival memory search results so duplicate chunks cannot monopolize top-K recall slots.
- Fix mobile tool approval stalling and duplicate approval prompts by resolving and clearing pending approvals before chat_send returns 202, hiding native tool approvals while a chat is streaming, forwarding chat config on mobile approval resume, caching permission-state history decodes, offloading history restore off the event loop, and guarding mobile approval polling with an epoch and decided-ID filter.
- The phone's chat list now opens like Regent's board on the computer: chats waiting on you, running and resolved come first, and you can swipe to resolve or reopen them; Regent's conversation no longer shows the recent delegated conversations list.
- The phone's Files tab now lists the images and documents the agent made, with previews, sharing and a link back to each file's conversation.
- The phone inbox is easier to read and triage: Unread, All and Needs you views, day sections, message previews, swipe to mark read or archive with undo, and a clearer detail page with an Open conversation button.
- New conversations started from the phone now begin on the same model as new chats on your desktop, instead of the first model of the first connected provider.
- On phones, tap a device in the identity star chart to pause it and see a readable card with its status and permissions, in sync with the device list; the offline demo now shows a sample identity's star chart.
- Narrow desktop windows now keep the active conversation visible and open the modern sidebar as a slide-over drawer instead of switching to the full-screen mobile home layout.
- Redesign Regent's left thread board and right Activity & Assets / Runtime & Context status panel with pinned morphing 3D hero, interactive project-scoped Watching filter, and Option A status base plate + compact agent status overlay behavior.
- Align Regent right-sidebar task summaries, full board group/row markers, and header status pill with ChatStatusMark so only explicit approvals and questions light up yellow.
- Removed the duplicate Peek button from the global overview so chat titles have more room. Select a title to open the side panel.
- Removing a device now only warns about API keys that device actually received, and the shared API keys card on Settings → Devices is folded into one line.
- suzent run can take extra instructions for one run from a file with --append-instructions.
- Long tasks no longer stop after 50 model requests, and a reply whose reasoning runs out of output tokens is retried instead of ending the turn.
- `suzent run --time-budget` gives a one-shot run a time limit: the agent is told how much time it has, saves a working result early, wraps up before the limit, and the run stops cleanly with what it saved.
- Slim static system instructions, AgentTool session guidance, and large enabled-model prompt sections with on-demand model discovery via agent_list(status='models').
- Unified Git worktree storage under ~/.suzent/worktrees/<repo_key>/<slug> across sub-agents, regular chats, and Regent agent_dispatch, added non-blocking PR status lookup with live event-bus refresh and automatic safe worktree reclamation, and surfaced calm monochrome worktree and PR status in the right sidebar Environment panel with an opt-in NewChatView toggle for Git projects.
- Use an opaque Windows title bar overlay color matched to the active theme and scheme so minimize and maximize buttons show native hover feedback.

## [v0.31.0] - 2026-12-10

### Release notes
- Speed up desktop chat loading with fast transcript reads, persistent message cache, ETag/304 revalidation, loopback gzip skip, and slimmed FTS5 indexing.
- Add desktop chat message pagination (tail-first loading with seamless scrollback) and sidebar hover prefetch.
- Memory tidy-ups no longer freeze the app while a vault in OneDrive or iCloud downloads an online-only note.
- Joining the identity Enoxian already has works again instead of failing with an error.
- Suzent and enoxian now share one list of your devices: pair or remove a device from either one, let enoxian on the same computer join with one approval, or join the identity enoxian already has.
- Upgrade your identity to post-quantum signatures from Settings → Identity with your 24 words; new identities are post-quantum from the start and get a new fingerprint.
- A computer restored with your recovery phrase or YubiKey can rejoin your other devices once you agree on both, and a YubiKey now keeps your display name for restores.
- Joining an identity can no longer replace this computer's device key from anywhere but its own identity store.
- Suzent stays responsive while the memory indexer reads deletion records and archive watermarks from slow storage.
- Clicking the chat minimap now jumps to the chosen turn instead of snapping back to the bottom or landing on the wrong message.
- Clicking the topmost minimap ticks in a long chat now stays on the chosen turn while older messages load, instead of snapping to the bottom or back to where you were.
- The chat minimap now shows every turn of a long chat right away, and clicking a turn that has not loaded yet loads it and jumps there.
- Speed up mobile conversation loading with local caching, message windowing, ETag revalidation, gzip compression, and parallel sync.
- Phone alerts can now also tell you when a reply is ready or something new reaches your inbox; choose which in the Suzent app's settings.
- The Suzent phone app can now show alerts itself when a chat waits for your approval or answer: turn on Alerts in the app's settings, no other push app needed.
- When you turn on the public pairing server for adding a device, Suzent reaches it over HTTPS, falling back to its old plain address.
- Upgraded and slimmed Regent's control-plane tools and context architecture: added board governance (`manage_board`), merged session search/pagination/role filtering and live background activity visibility into `agent_list`/`agent_read`, added attachment pass-through and `model_override` to `agent_dispatch`, layered Regent notes into L1 `context.md` + on-demand L2 `notes/*.md` playbooks while stopping upload logs from bloating L1 `context.md`, and removed `glob_search`, `grep_search`, `session_search`, and `skill_execute` (plus Skills catalog injection) from Regent.
- Refresh desktop Regent presentation with mobile's RegentEngine physics on the 3D sidebar cube and latest chat turn, borderless Regent replies, crisp solid-ink dark mode marks, and clickable chat links on agent reply triggers.
- Running tools now act out what they are doing (a command types out and prints output, files get highlighted or written, searches crawl, speech ripples) instead of a dotted texture, and these animations use far less CPU.
- Snapshot files delivered with send_file so historical messages keep previewing and downloading their exact sent version even after the workspace file is edited or deleted, and prevent stale media caching across desktop, Artifacts, and mobile.
- `suzent serve` no longer starts a second backend while the desktop app's own backend is running, which hid running tasks from the phone.
- Soften inline code, markdown table, and code block colors across desktop, Android, and iOS chats.
- Edit Markdown notes directly in the wider Vault reader, with a stable layout when Memory sections expand.
- Vault notes open without waiting for backlinks, which load when you open the Linked from panel.
- Fix garbled Chinese and non-ASCII text in Windows PowerShell shell commands by initializing full UTF-8 I/O, passing commands losslessly without CLI quote or code page mangling, and preserving multi-byte UTF-8 boundaries when streaming output.
- Restoring or writing an identity with a YubiKey no longer gets stuck when the key is touched before choosing the button.

## [v0.30.3] - 2026-12-07

### Release notes
- Sub-agent and background-task results no longer stop reaching the agent after a brief database lock; delivery now resumes on its own.

## [v0.30.2] - 2026-12-07

<!-- highlights -->
### Highlights

- **Post-quantum protection across devices.** Computer-to-computer key and access sync, computer pairing, and phone relay sessions now layer ML-KEM-768 post-quantum encryption alongside classical keys (iOS 26+ on iPhone), while devices generate and share ML-DSA signing keys and read dual-signed v2 identity rosters. Identity verification also moves to the open `suzent-identity` package.
- **YubiKey 5 identity backup and browser-based ACP pairing.** Store your identity on a YubiKey 5 via the optional Security key plugin and restore on a new computer with the key, its PIN, and a touch instead of typing the recovery phrase. Editor sign-in for `suzent acp` now opens a local browser approval page, and local pairings survive backend port changes.
- **Sharper, quieter Regent orchestration and auto-review fixes.** Regent now hears when delegated chats wait on you or fail, passes your words along, handles reports as soon as they arrive, skips duplicate notifications for chats or Mailbox views already on screen, summarizes piled-up unread Mailbox items, and reuses its prompt cache via incremental board reminders. Smart approval also tracks whether your latest request or a Regent brief is newer so neither falsely blocks the other.
- **Smoother phone sync and model defaults.** Approving or declining a tool on your phone immediately updates the same chat open on your computer instead of leaving a stale approval card; desktop sessions now expose their `device_key` so the phone app can group all your computers under one identity; and background LLM utility calls drop hardcoded low temperatures for models like Gemini 3.

**中文版：**

- **跨设备后量子安全升级。** 电脑间 API Key 与访问令牌同步、电脑配对以及手机中继会话新增 ML-KEM-768 混合后量子加密（iPhone 需 iOS 26 及以上）；各设备可生成并共享 ML-DSA 后量子签名密钥，支持读取经典+后量子双签的 v2 身份设备清单；身份校验同步切换至开源 `suzent-identity` 包。
- **YubiKey 5 硬件备份身份与浏览器 ACP 授权。** 通过可选的 Security key 插件将身份写入 YubiKey 5，换机时用密钥 + PIN + 轻触即可恢复，无需手输助记词；`suzent acp` 编辑器配对改用本地浏览器确认页，且后端端口变化后本机配对依然有效。
- **更及时、更克制的 Regent 编排与自动审批修复。** Regent 现可感知子会话等待与失败并传递用户原话，收到回报即刻处理不再干等；当前正在查看的对话或 Mailbox 不再重复弹窗，积压未读由 Regent 汇总；看板更新改为增量提醒以复用 prompt cache；同时修复了新旧 Regent brief 与用户最新指令之间的自动审批范围误判。
- **跨端审批同步与模型兼容优化。** 在手机上批准或拒绝工具调用后，电脑端打开的同一对话会立即更新不再卡住；桌面端向移动端提供 `device_key` 以支持手机端统一身份视图；后台辅助模型调用移除硬编码低温参数，更好兼容 Gemini 3 等默认采样行为。
<!-- /highlights -->

### Release notes
- Editor sign-in for Suzent's ACP agent now opens an approval page in your browser, and local pairings keep working when the backend's port changes.
- Approving or declining a tool on your phone now updates the same chat open on your computer instead of leaving its approval card pending.
- Auto review no longer blocks your requests as out of scope because of an older task Regent sent the chat before you spoke.
- API keys and access between your own computers are now encrypted with post-quantum ML-KEM alongside X25519, so traffic recorded today stays safe from future quantum computers.
- Your identity now shows in the phone app: Settings opens with your avatar and name, and one identity page holds the desktop's living star chart in light and dark, your computers to switch between, your phones, and desktops that only share some conversations; the desktop tells the phone its device key so the phone can tell your computers apart.
- Background model calls (titles, suggestions, context compaction, permission checks, memory extraction, and decision routers) no longer send hardcoded low temperatures, letting models like Gemini 3 use their default sampling behavior.
- Phones make a post-quantum signing key and share it with your computers, so they can join a post-quantum identity as full members.
- Phone connections through your relay and adding a computer to your identity now use post-quantum encryption (ML-KEM-768) alongside the classical keys; on iPhone this needs iOS 26 or later.
- Regent reuses its prompt cache: changes to projects and chats now reach it as short updates instead of rewriting its instructions, so each wake-up costs less.
- Smart approval no longer blocks work Regent hands to a chat just because you asked that chat for something else earlier.
- Regent now hears when a chat it handed work to is waiting on you or fails, sees what you said in each chat, passes your own words on when it hands work over, and can keep notes for a project.
- No notification pops up for the chat or Mailbox you are already looking at, and when unread Mailbox notifications pile up Regent sums them up in one message.
- Regent handles a chat's report as soon as it arrives instead of waiting a minute for others; reports that queue up while it is busy still arrive together.
- Your devices now make post-quantum signing keys and share them with each other, and can read identities signed with both classic and post-quantum signatures.
- Identity checks now use the open suzent-identity package, the same code other programs use to verify a Suzent identity. Nothing changes for existing identities.
- Keep your identity on a YubiKey 5 and restore it on a new computer with the key, its PIN and a touch, instead of the recovery phrase (Security key plugin).

## [v0.30.1] - 2026-12-05

### Release notes
- Report an unreachable Suzent backend as an internal connection error in `suzent acp` instead of misreporting it as authorization required or a missing session.
- Resolve cross-turn citations on ACP and social channels, stop emitting Source unavailable footers or rewriting citation syntax inside code blocks, and strip raw citation markers from OS notifications and chat previews.
- The Identity star chart now floats your celestial body frameless inside a species-tailored sky with custom device companions, hover connections, and native wake animations for all eight celestial bodies.
- Animate the Identity star chart into an interactive 2.5D engraved orrery with living celestial avatars, hover-revealed fingerprint astrolabe seal, and density-adaptive multi-device orbits.
- After moving from a Git install to the desktop app, the welcome notice explains anything left to do in plain words, with the technical details folded away, and only offers Background Service settings when the service needs a look.
- Pairing a reinstalled or new phone replaces the old one in your devices instead of adding another entry.
- Place a standalone settings icon button at the bottom-right of the left sidebar footer and keep the computer switcher drop-up menu focused on hosts only.
- While you use another computer, the chat's status shows that computer's name as where it runs, instead of always This computer.
- Memory › Vault is less crowded: the file list shows notes only, page properties fold into one line, and links, history and Open in Obsidian are icon buttons that open a side panel on demand. On the Memory page, notes show as small page cards and links in core memory files open the note in the vault.

## [v0.30.0] - 2026-12-04

### Release notes
- Claude Code, Codex and other MCP apps on your computer can now use Suzent through `suzent mcp serve`: search your memory, and, once you allow each in Settings → External Agents, save memories, search your past chats and send you notifications.
- API keys now stay in step across your computers: changes and deletions follow the latest edit, keys also travel through your relay, a key can be kept on one computer only, and leaving an identity can delete the keys other computers sent.
- The desktop app now ships its own git, so the memory organizer can use the vault's history on Windows and on Macs without developer tools.
- Increase bottom spacing under the desktop chat composer so the bordered input box and shadow float cleanly above the window edge.
- Unify the desktop chat composer into a single-row toolbar with upward-opening permission/mode controls and icons, add a monochrome provider icon rail to the model picker, and embed capability-aware per-model thinking and ACP configuration controls directly inside the engine menu.
- Computers in your identity can now control each other without separate pairing, on the same network or through your relay, and Settings → Devices shows them in one list with screens and accessories in their own section.
- Each computer now has its own device identity key, kept in the system keychain, as the first step toward one identity across all your devices (see it with `suzent identity show`).
- Gemini visual analysis can now describe complex images and videos that previously returned an empty response after reaching Suzent's token limit.
- Add Google Calendar built-in service with in-app OAuth client setup, JSON import, and quick personal-mode onboarding.
- Add a computer to your identity from another network: with a relay set up, the new computer types the relay address shown next to the four words.
- Add another computer to your identity from Settings → Devices: type its four words on the new computer, compare the number on both screens, and confirm.
- When you create or join your identity, the device name now starts as this computer's own name.
- Adding a computer to your identity now needs approval only on the computer that is already in it; the new one just shows the number to compare.
- You can take a computer out of your identity from the identity page, and join again later.
- Add a computer on the same network by picking its name from a list, then checking the same number on both screens.
- You can use an identity you already have, from another Suzent or from enoxian, by entering its 24-word recovery phrase.
- Your devices keep their shared device list in sync through your relay when they are not on the same network.
- Your devices now keep their shared device list in sync on the same network, merge changes made on two devices at once, and tell a removed device that it was removed.
- You can create one identity for all your devices with `suzent identity create`, backed up by a 24-word recovery phrase.
- New Settings → Identity page: create one identity for all your devices, back up its recovery phrase, see your generated star-chart avatar, and manage what each device may do.
- The identity page shows your devices as a star chart and what Suzent remembers about you, and your recovery phrase is shown only once and never stored.
- Skills in ~/.suzent/skills now stay on that computer instead of moving into the memory vault; put a skill in the vault's skills folder to share it.
- Error tracebacks in the logs no longer include variable values, which could expose tokens such as a Telegram bot token.
- The memory organizer now works with the memory vault's history: it uses git to check what you changed before rewriting a page, records each change it makes as its own entry, can put back a page it made worse, no longer waits for approval on each edit to your vault, gets up to 30 minutes per run, and undoes its unfinished edits when a run is cut short.
- Memory › Vault lets you read your memory vault inside Suzent: browse and search pages, follow links between them, see which pages link to a page, and view or restore earlier versions.
- Suzent keeps a local history of your memory vault: each tidy-up and each chat that changed your memory is one entry, and edits made outside Suzent are recorded separately.
- Moving from a Git install to the desktop app on Windows no longer shows a false warning about the Start menu shortcut, which already points at the new app.
- Adding a nearby computer takes one step on each side: pick it by its number on your computer, then agree on the new one, each with Touch ID or Windows Hello.
- Keep plugin listing and the all-projects board from blocking the server event loop.
- Choose where your notebook lives in Settings › Memory System: move it to a OneDrive, iCloud or Dropbox folder, merge in a notebook from another computer, or use an Obsidian vault; the card shows which sync app keeps it in step and which computers share it, and setup on a new computer can join your existing notebook.
- Discover and install MCP servers from GitHub and Official MCP Registries and AgentSkills from curated repos and skills.sh, with disk caching, circuit-breaker failover, and safe preview.
- Phones you pair with a preset become one of your devices in your identity, and an already paired phone asks to join the first time you open the updated app.
- Drag queued messages above the chat input into a new order, or move them with the arrow keys.
- Quote selected text from a conversation into your next message, and reference files by dragging them from the Files panel into the chat or choosing Reference in chat from their right-click menu.
- Quotes now wait as a card above the message box and show as a quote block once sent, and file references show as a named chip with a file or folder icon.
- Quoting a reply that contains math keeps each formula intact and shows it typeset in the quote, instead of a jumble of symbols.
- Installing skills and MCP servers from Browse is safer: downloads stop at their size limit, an existing skill is not replaced by one from another source, and removing a skill only touches ones Browse installed.
- A computer that left your identity and was removed from it can now be added again.
- Long recalled memories, background command output and Mailbox events no longer get cut off without notice when they are handed to the agent.
- A task interrupted by quitting, an update or a crash now continues the next time Suzent starts, and the agent can restart Suzent to load changes to its own code and keep working in the same turn (with your approval).
- Chat shows pending approvals one at a time in the order they arrive, without a scrolling approval list.
- The background service no longer restarts every few minutes on computers with a large notebook: its memory limit now follows how much it normally uses, and it never restarts in the middle of a running task.
- Stopping a chat now also stops its background shell commands, so a command that finishes afterwards no longer wakes the agent again.
- In the Microsoft Store version, Settings → About now says the Store keeps Suzent up to date and links to its Store page, instead of an update check that always said up to date and an automatic-update switch that only showed an error.
- While you use another computer, choosing a folder browses that computer's folders, Settings says which computer you are changing and marks what stays on this one, and actions that would open a window on the other computer's screen are hidden.
- While you use another computer, the Settings sidebar shows which computer you are setting up and hides Appearance, Notifications and Background service, which belong to the computer in front of you.
- Your name now sits at the bottom of the sidebar: open it to switch the whole app to another of your computers (with Full control), or to open Settings; the web app shows its address there too.
- Replace bare thinking status text on the desktop composer model trigger with progressive monochrome lightbulb icons (M3 sparkle for xhigh) and prevent narrow-width toolbar overflow behind the send button.
- The Tools panel now lists the tools inside each MCP server and connected service, and picks up new tools after the backend restarts without a reload.
- Stop bare GFM autolinks before trailing CJK punctuation or directly attached CJK prose so links like URLs followed by Chinese parentheses stay clickable and clean.
- Skills, connections and plugins now live together on one Plugins page, with Browse to find and install new ones.
- Share the memory vault and its history between your computers through a private GitHub repository or your own Git server: Suzent syncs on its own, the memory organizer merges pages both computers changed, and keys are held back before upload.
- Settings now travel inside the memory vault and your computers pass API keys to each other directly, end-to-end encrypted; the old GitHub sync under Data & Sync is retired.
- Your own skills now live in the memory vault and sync with it to your other computers; a skill can say which systems or programs it needs, and computers that lack them show why it is greyed out.
- Windows can now save large sign-in tokens for connected services such as Google Calendar.

## [v0.29.2] - 2026-12-01

<!-- highlights -->
### Highlights

- **Cross-device memory inside your synced notebook.** Durable memory now lives entirely inside your notebook folder — with the memory map and profile under `Suzent/` and each computer's daily logs in its own hidden folder — so you can share it across machines via OneDrive, iCloud, Dropbox, or Syncthing. Suzent automatically merges sync conflict copies, and GitHub sync now carries the notebook as well.
- **Cloudflare R2 mirror for faster downloads and updates in China.** Electron desktop installers, blockmaps, and updater feeds are now mirrored to `dl.suzent.com` with built-in China download and auto-update fallback.
- **Smoother desktop migration with first-launch confirmation.** Added the `suzent migrate-to-desktop` command, a dismissible first-launch notice in the Electron app showing the old Git checkout path and any follow-up warnings, and fixes for Windows directory locks, Windows/Linux service handoffs, and Linux AppImage CLI/systemd preservation.
- **Everyday desktop polish.** Right-click image previews or thumbnails to copy, save, or open full size; the preview close button now sits clear of the Windows title bar; the macOS icon matches Apple's Dock/Finder grid; running conversations keep their sidebar order while streaming; and background shell tasks show live elapsed time and return you to where you opened them.

**中文版：**

- **持久记忆全量迁入可云同步 Notebook。** 记忆索引与个人画像统一存放在 Notebook 的 `Suzent/` 目录下，各设备每日日志独立写入各自隐藏目录，可直接放在 OneDrive、iCloud、Dropbox 或 Syncthing 中跨电脑同步；Suzent 会自动合并同步冲突副本，GitHub 同步也已纳入 Notebook。
- **Cloudflare R2 国内镜像与自动更新回退。** Electron 桌面安装包、blockmap 与自动更新源新增镜像至 Cloudflare R2（`dl.suzent.com`），内置国内网络下载与自动更新回退。
- **更稳妥的桌面迁移体验与首启提示。** 新增 `suzent migrate-to-desktop` 命令；从 Git 源码安装迁移后，Electron 桌面端首次启动会展示可关闭的迁移提示（附原目录路径与后续提醒）；同步修复 Windows 目录占用锁、Windows/Linux 后台服务交接以及 Linux AppImage CLI 与 systemd 服务保留等实坑。
- **多项日常体验修复。** 图片预览与缩略图支持右键复制/保存原图或全尺寸打开，预览关闭按钮移至 Windows 标题栏下方防误触；macOS 图标尺寸对齐系统 Dock/Finder 网格；运行中对话在流式输出时保持侧边栏位置稳定；后台任务新增实时耗时显示，关闭详情时回到原入口视图。
<!-- /highlights -->

### Release notes
- Show live elapsed time for background tasks and their final duration when finished.
- Closing shell task details restores the sidebar overview or the full task list according to where the task was opened.
- Show a dismissible first-launch notice in the Electron desktop app after migrating from a Git source install, with the old folder path and any follow-up warnings.
- Right-click a preview or thumbnail to copy or save the original image, or open a thumbnail at full size.
- The image preview close button now sits below the Windows title bar to prevent accidental window closures.
- Fix Windows directory lock and service handoff during desktop migration, preserve Linux AppImage CLI and systemd service, write the shared desktop migration marker, and add `suzent migrate-to-desktop`.
- The Suzent icon in the macOS Dock and Finder is now the same size as other apps' icons.
- Your memory now lives entirely in the notebook folder: the memory map and profile under Suzent/, and each computer's daily logs in its own hidden folder, so the notebook can sit in a OneDrive, iCloud, Dropbox or Syncthing folder and be shared by your computers; Suzent merges the sync app's conflict copies, and GitHub sync now carries the notebook.
- Mirror Electron desktop installers, blockmaps, and updater feeds to Cloudflare R2 (dl.suzent.com) with built-in China download and auto-update fallback.
- Running conversations keep their sidebar positions while responses stream.

## [v0.29.1] - 2026-12-01

<!-- highlights -->
### Highlights

- **Safer migration for existing Git-checkout installs.** Installer migration now uses a fail-closed staged rollout schema (`installer-migration.json`), falls back cleanly to normal Git updates if downloading or verifying the installer fails, and removes old shortcuts, CLI shims, and background services only after the new installer succeeds — restarting the previous service (and restoring `SUZENT.app.bak` on macOS) if installation fails.
- **Unblocked desktop release builds.** Legacy Tauri build steps now run with `--no-bundle` where only raw executables are shipped, eliminating NSIS hash-mismatch stalls during Windows releases, and desktop icons and version sources are decoupled from `src-tauri/`.
- **Intel Mac builds retired.** Desktop releases and npm mirror packages now target three platforms — Windows x64, macOS Apple Silicon (`arm64`), and Linux x64 — as upstream dependencies no longer publish `macosx_x86_64` wheels. Website download links and getting-started docs now point to the Electron installers.

**中文版：**

- **老用户迁移更安全。** Git 检出安装迁移至标准安装包改用 fail-closed 灰度配置（`installer-migration.json`）；安装包下载或校验失败时自动回退至常规 Git 更新，不再阻断自动更新；旧快捷方式、CLI 入口与后台服务改在**新版本安装成功后**才清理，安装失败会保留旧入口并重启原后台服务（macOS 同步恢复 `SUZENT.app.bak`）。
- **发版流水线不再因 Tauri NSIS 卡死。** 仅需裸二进制的旧 Tauri 构建步骤改为 `--no-bundle`，避免 Windows 发版因 NSIS 哈希校验失败而卡死，同时将桌面图标与版本号主源从 `src-tauri/` 解耦。
- **Intel Mac 平台下线。** 由于上游依赖不再提供 `macosx_x86_64` 预编译包，桌面发版与 npm 国内镜像包正式收敛为 Windows x64、macOS Apple Silicon（`arm64`）、Linux x64 三个平台；官网下载入口与入门文档已切换为 Electron 安装包。
<!-- /highlights -->

### Release notes
- Add staged rollout gating, download-failure fallback to Git updates, and post-install cleanup ordering to Git-checkout installer migrations.

## [v0.29.0] - 2026-12-01

<!-- highlights -->
### Highlights

- **Read and edit your files without leaving Suzent.** The unified file viewer now opens real editor tabs: syntax highlighting, line numbers, folding and search, jump from a chat tool link straight to the line it touched, and save with `Ctrl/Cmd+S` — with an ETag conflict check and a side-by-side diff when the file changed underneath you. Markdown, Mermaid and HTML preview while you type, and UTF-8/UTF-16 files (including BOMs) save back without damage.
- **Your editor's agent sessions come home.** Suzent finds past Claude Code and Codex sessions on this machine without waking them up, replays the full transcript into a chat, and lets you branch across engines — switch to another ACP agent or a native model and the history is handed off, with nobody touching the original CLI session. A `Ctrl+K` search now covers chats, artifacts, external CLIs, memory, projects and schedules.
- **A real browser inside the app.** The Browser panel gained tabs, an address bar and back/forward/reload, and the agent follows whichever tab you are looking at — it can open and close tabs too. Settings → Browser controls whether it keeps sign-ins and can clear its data, and Chromium is no longer downloaded when Chrome or Edge is already installed.
- **Better numbers on long work.** Settings → Usage now opens with period-over-period deltas, prompt-cache hit rate and estimated savings, and local-timezone trend and activity charts that switch between spend, tokens and calls. Breakdowns cover models, projects, top chats, roles and providers, auxiliary calls (auto-titles, compaction, memory, routing) are logged separately, and running chats no longer pile up empty side threads.
<!-- /highlights -->

### Release notes
- Polish ACP session composer layout and brand badges, filter Codex attached side-threads, prevent duplicate session adoptions, and preserve conversation timestamps.
- Support cross-engine conversation branching, history handoff snapshots, and standard ACP session config options.
- Opening an external agent session no longer stalls other chats, and you now see a clear notice when it is already open in another chat or fails to load.
- Discover and adopt past external ACP agent sessions (Claude Code, Codex, etc.) with full transcript replay via session/load.
- Background tasks and sub-agents that finish at about the same time now wake the agent once with all their results, and each result says how long the task ran.
- Make Canvas and A2UI surfaces borderless across inline chat, sidebar, and fullscreen views, differentiate the Canvas icon, and unify borderless header activity dots
- The built-in browser has tabs and an address bar, the agent follows the tab you pick and can open and close tabs, and you can choose whether it keeps sign-ins or clear its data in Settings → Browser.
- Blend default light HTML surface backgrounds into the host canvas while preserving inner cards, dark themes, and explicit data-keep-bg opt-ins
- Keep white content wrappers opaque when html or body retains an intentional dark, colored, or gradient background
- Use native Windows title bar controls via Electron Window Controls Overlay and align the header across startup, setup, and main screens.
- Read and edit code in the unified single-bar file viewer, compare changes, and preview Markdown, Mermaid, and HTML while typing.
- Expand built-in external ACP agents with official registry catalog and SVG icons, unify Claude Code under the official adapter, add zero-wakeup on-disk state/auth inspection and seamless npm adapter installation, and streamline the External Agents settings tab.
- Forking a conversation from a message now opens the new branch right away, with no confirmation dialog.
- Hide empty task and background task sections in the chat sidebar overview.
- Clicking an Inbox notification opens its thread directly, notifications gain Mark unread and one-shot hand-offs to Regent or a project, and expanded webhooks render structured summary cards with source links and a raw payload toggle.
- Moving a Git install to the standard app now also removes the old desktop shortcut when the desktop folder has a non-English name, such as OneDrive\桌面.
- After moving a Git install to the standard app, the app now opens only once the background service is ready, so it no longer starts a second backend beside it.
- Inbox events on the phone read like the desktop's: status badges, branch and author, commits, the message text and an Open on GitHub link, with the raw payload behind a toggle.
- Long conversations stay light on phones: tool activity opens in a sheet that starts at the latest step, long tool output loads only when you open it, and the phone re-downloads a conversation only when it changes, so live replies keep streaming.
- Phones show tool steps as commands, diffs, matches and links instead of raw JSON, name who sent a relayed prompt and which external agent a chat runs on, and mark branched conversations like the desktop does.
- Opening Suzent from an editor over ACP, starting `suzent agent chat`, or a phone voice call that sends nothing no longer leaves an empty chat.
- Each chat now keeps its own unsent draft, images attached while steering reach the agent, and queued messages no longer misfire after switching chats and coming back.
- Remove the duplicate Voice settings button from the Model Roles page.
- Parallel edits to the same file no longer fail as stale or overwrite each other.
- Restore 2px neo-brutalist borders on framed icon actions, copy/refresh controls, and standalone buttons across settings tabs while keeping chrome icons borderless.
- Ensure unused voice-call chats are still removed when a voice WebSocket disconnects or cancels mid-teardown.
- Sidebar projects stay in alphabetical order with live status marks on collapsed project headers, live auto-title and prompt updates, and accurate background unread counts.
- The sidebar puts New chat and Search on one row, with Search as an icon button.
- Keep the left sidebar resize highlight below the header.
- Keep expanded subagent sessions grouped beneath their parent chat in the sidebar with single-line inline toggles and tree-elbow connectors.
- Fixed a sidebar update loop when opening a chat with unread messages.
- Open sub-agents directly in a side conversation and inspect shell task status and output in a clearer terminal view.
- Task panels now use more consistent status styling and make long background task descriptions easier to read.
- The tray icon's status dot now uses the app's colours: yellow when a chat needs your answer, blue while one is running, grey while one waits for a reply.
- Calm redundant drop shadows and nested borders across desktop settings, toolbars, selects, and panels while preserving neo-brutalist shell and primary-action accents.
- Settings > Usage now includes a compact summary bar with period-over-period deltas, prompt cache hit rate and estimated savings, local-timezone trend and activity charts with Spend/Tokens/Calls switching (including stacked token bars for $0 local or proxy models and 90-day / true all-time spans), five-way breakdowns across models, projects, top chats, roles, and providers, auxiliary LLM cost logging (auto-title, compaction, memory, embeddings, routing, and sub-agent role attribution), and a single-line cumulative chat spend readout in the context stats sidebar.
- Settings > Usage removes the redundant activity heatmap in favor of a streamlined fixed-height trend bar chart, simplifies breakdown sort controls, and fixes SQLite integer interval binning in CostTracker.
- Prefer the active chat model in visual analysis via pydantic-ai and inherit canonical capabilities for unregistered third-party relay models.
- A voice call that never sends anything to Suzent no longer leaves an empty chat in the chat list.
- The web UI now uses the desktop app's layout: one sidebar whose chat list switches to the settings list, with the connected host shown under the sidebar and troubleshooting pages that still open when the host is down.
- Fix the web console failing to open voice, wake-word and browser preview sockets when the page address has a #/ route.

## [v0.28.2] - 2026-11-27

### Release notes
- The installed app opens in your saved theme and fonts straight away instead of flashing the defaults first.
- The suzent command in the installed app can again check, stop and remove a background service moved over from a Git install.

## [v0.28.1] - 2026-11-27

### Release notes
- Fixed a crash on Windows when the updater moves a Git install to the standard installer.

## [v0.28.0] - 2026-11-26

### Release notes
- Fix editor connections over ACP on Windows systems using a non-UTF-8 language setting, which failed at sign-in or garbled non-English prompts.
- The agent now browses inside the Suzent app: the Browser panel shows the live page, which you can use yourself, and Chromium is only downloaded when no Chrome or Edge is installed.
- The browser tool can do several steps in one call, and can ask to run its own code on a page, with a choice per site in Settings → Browser.
- The Windows installer writes each file once instead of twice and ships fewer files, and the first start after installing no longer pauses.
- Quitting from the tray now closes Suzent and its background processes right away, and clicking a notification opens the chat or Mailbox it is about.
- The new desktop app updates itself, and the updater can move Git-based installs onto it once that is switched on.
- Builds standard Windows, macOS and Linux installers for the new desktop app with everything it needs inside; the current app works as before.
- Windows has a new Suzent setup that lets you pick where to install and shows its progress, and the macOS disk image has a new look.
- Lays the groundwork for the Electron desktop app; the current app works as before.
- Source checkouts now run the Electron desktop app: `suzent start --dev` hot-reloads the frontend and developer setup no longer needs Rust.
- The Microsoft Store version now runs the same Electron app as the installers, with the suzent command and start at login kept.

## [v0.27.3] - 2026-11-20

### Release notes
- The context an ACP client sent along with a relayed prompt now folds away right under the sender's name, above the message.
- Chats started from another app over ACP now show who wrote each message and fold the app's background context away under it.
- The first-run setup is now three simple screens: pick a recommended service, paste your key, and start chatting, with plain explanations when a key, balance or network is the problem.
- When the auto-approval reviewer model can't be reached, Suzent now tries the chat's own model before falling back to asking you.
- Models on OpenAI-compatible providers such as DeepSeek get 15 seconds to connect instead of 5, so a slow proxy or network no longer fails the request with "Request timed out."
- When a model request times out, drops its connection or hits a busy provider, the reply now retries by itself up to three times without redoing finished tool work, and a final failure explains the cause in your language.
- Updating on Windows no longer fails with "Access denied" when an older updater is still open or being scanned by antivirus.

## [v0.27.2] - 2026-11-18

<!-- highlights -->
### Highlights

- **A broken MCP server no longer breaks your chats.** Until now, one server that could not start made the next reply fail with "Failed to initialize server session", every time. Its tools are now skipped for that turn while everything else works, first-launch installs run in the background, and the MCP settings page says which servers are still preparing or failing.
- **The Inbox opens instantly.** It used to stall for seconds while a reply was streaming. Chat history, model lists and the sidebar no longer compete with a running reply for the same database lock.
- **Long chats and big histories stop getting in the way.** Deleting, pinning or archiving a conversation no longer freezes the app for seconds, replies no longer rewrite the whole chat row on every moment of output, and a reply cut off by a crash comes back marked as interrupted instead of vanishing.
- **Less work when nothing is happening.** The desktop polls far less while idle, and switching chats no longer re-queries every model provider.

**这篇中文版：**

- **一个坏掉的 MCP 服务器不再拖垮聊天。** 以前只要有一个服务器起不来，之后每次回复都会报 "Failed to initialize server session"。现在那一轮只是跳过它的工具，其他功能照常；首次启动的安装转到后台，MCP 设置页会标明哪些服务器仍在准备或已失败。
- **Inbox 秒开。** 以前在回复流式输出时打开要卡好几秒。聊天历史、模型列表和侧边栏现在不再与正在进行的回复抢同一把数据库锁。
- **长对话和大历史不再碍事。** 删除、置顶或归档会话不再让应用卡顿数秒；回复不再每输出一点就重写整行聊天记录；被崩溃截断的回复会以「已中断」状态回来，而不是消失。
- **没事干的时候少干活。** 桌面端空闲时轮询大幅减少，切换会话也不再重新查询所有模型供应商。

**A performance and reliability patch.** No new capabilities; existing things get faster and stop failing. The mobile side ships this same work as mobile-v0.10.1.
<!-- /highlights -->

### Release notes
- Reduce model-picker overhead by caching the model catalog and omitting it from routine mobile conversation polling.
- Deleting, pinning and archiving a chat no longer take seconds or freeze other chats while they run, even with a large chat history.
- Open conversations more smoothly by avoiding unused agent-state reads and moving history processing off the UI thread.
- The Inbox opens instantly and no longer freezes the app while a chat is replying.
- The desktop app polls the backend less while idle: the sidebar no longer re-renders when nothing changed, scheduled and heartbeat chats reload only when they have new activity, Git and background task checks slow down when there is nothing running, and status checks pause while the window is hidden.
- Streaming replies no longer rewrite the whole chat in the database every moment, so other parts of the app stay responsive during long answers, and a reply cut off by a crash is restored as interrupted.
- An MCP server that can't connect no longer fails every chat: its tools are skipped for that turn, first-launch installs run in the background, and the MCP settings page shows which servers are still preparing or failing.
- Switching chats no longer re-queries every model provider; model lists refresh at most every 15 minutes or when you press refresh.
- Keep desktop and mobile actions consistent through a shared API while preserving device permissions and compatibility with older clients.
- Long chats save faster at the end of each reply, because their messages are stored only in the chat log instead of being rewritten into the database every turn.

## [v0.27.1] - 2026-11-17

<!-- highlights -->
### Highlights

- **The model picker finds your models.** Every model your configured providers offer now appears in the chat composer without going to Settings to tick boxes first, grouped by provider with inline search, a refresh button, and a starred list that pins the ones you actually use to the top.
- **Regent's messages no longer queue behind long turns.** A message Regent sent to another conversation used to wait for that session's whole running turn: on our own machine the average wait reached 55 minutes on 15 November and 103 minutes on 16 November, and one message to an idle chat waited 5.4 hours. Each chat now has its own delivery slot, up to eight at once, while messages to the same chat stay in order.
- **The phone bot matches the desktop.** iOS and Android now play the same SuzentBot animation and tool-icon choreography as the desktop app, drawn off the UI thread and paused when hidden, settled, or when reduced motion is on.
- **Smaller fixes worth having.** Chat links stay clickable next to citation markers, folders mounted in one chat no longer leak into others, and the Mailbox unread dot is no longer clipped.

**这篇中文版：**

- **模型选择器会自己找到你的模型。** 已配置供应商提供的模型现在直接出现在聊天输入框里，不用先去设置里一个个勾选；按供应商分组、支持行内搜索和一键刷新，加星的常用模型固定置顶。
- **Regent 的消息不再排在长任务后面。** 以前 Regent 发给另一个会话的消息，要等那个会话把当前整轮跑完才送达——在我们自己的机器上，平均等待时间 11 月 15 日是 55 分钟、11 月 16 日涨到 103 分钟，其中一条发给空闲会话的消息等了 5.4 小时。现在每个会话各自占用一条投递通道、最多 8 条并行送达，同一会话内的消息仍保持先后顺序。
- **手机端的机器人跟桌面端一致了。** iOS 与 Android 现在播放与桌面相同的 SuzentBot 动画和工具图标编排，绘制在 UI 线程之外，并在隐藏、静止或开启减弱动效时暂停。
- **一些小但实在的修复。** 聊天里的链接在引用标记旁边仍可点击，某个会话挂载的文件夹不再串到其他会话，Mailbox 的未读圆点也不再被裁掉。

**This is a patch on top of v0.27.0.** The Mobile side ships separately as mobile-v0.10.1.
<!-- /highlights -->

### Release notes
- Messages from Regent and other agents reach their sessions promptly instead of waiting behind another session's long-running turn.
- Keep chat links clickable when followed by inline citation markers and prevent unlabelled tool results from triggering hallucinated citations.
- Folders mounted in one chat no longer carry over to other chats or projects.
- The unread dot in the mailbox list is no longer partly cut off.
- Place the mobile robot and animate tool icons the way desktop does, and draw them off the UI thread on iOS and Android, pausing when hidden or settled.
- Collapse mobile model groups, share favorites with desktop, and refresh provider model lists from your phone.
- Automatically discover models from configured providers in the chat model selector with collapsible provider groups, quick search, one-click refresh, and starred favorites.
- The phone apps play the same Suzent bot animation as desktop, and the desktop mark rests when it is idle or reduced motion is on.
- Projects in the sidebar show folder icons, and hovering a project offers a shortcut to start a new chat in it.

## [v0.27.0] - 2026-11-16

### Release notes
- Redesign the 3D cube loading animations in ChatWindow (3D Klotski sliding puzzle), SkillsView (full-track tumbling conveyor), and SettingsModal (collision-free 3D card shuffle) with 6-face accent shading and reduced-motion support.
- Align the model wait notice with chat replies and style Continue waiting as an inline action.
- The safety reviewer now explains approval requests in your language, and when you refuse a flagged action the agent is told why instead of retrying it.
- Speed up opening Artifacts and in-chat deliverable files by avoiding full chat transcript loads and redundant skill scans during path resolution.
- Canvas pages use Suzent's scrollbar and fit on screen in chat, exiting fullscreen returns a canvas to its chat message, and the sidebar overview no longer shows a scrollbar.
- Keep tool approval continuations in one activity rail and automatically approve or deny tools for ACP-initiated turns.
- Messages from other chats, scheduled tasks and goal mode now show as one quiet line in the chat; repeats with no reply merge, and a reply notes what it answers.
- Tidy the chat composer: attachments, working folders, slash commands and mentions now live under one + menu, with mounted folders shown as a small chip beside it.
- Make conversation rewind context-only and add a multi-repository Git status indicator to the status bar.
- Optional decision models (OpenAI or Gemini Decisions) in Model Roles route new kinds of Mailbox events in a fraction of a second, falling back to the Decision model when unsure.
- Each event in a grouped Mailbox thread can be expanded to show its original content, failure reason, Replay and Delete.
- Email plugin: sign in with your browser (OAuth2) to connect Outlook, Hotmail, Microsoft 365, and Google Workspace school or work mailboxes.
- Mailbox, Artifacts and project lists in the sidebar open faster, and the app no longer slows down the longer scheduled tasks run.
- Move the multi-repository Git status indicator into the right sidebar's Environment section.
- A one-shot `suzent run` now works in the folder it was given instead of the project scratch folder, and `--tools` gives the agent exactly the tools listed.
- Remove the static runtime identity header from historical assistant messages and prevent closed file/image previews from re-opening when switching chats.
- A chat kept under a collapsed project can expand its subagents again.
- File reads in chat show plain text with the file's real line numbers, edits show only the changed lines, long chats with many edits open faster, and clicking a file name in a read or edit step opens it in the file preview.
- Email can feed the Mailbox: switch on Watch inbox for a mailbox and new mail arrives there, sorted by the same rules as webhooks. Plugins can now run watchers and send events to the Mailbox.
- Newly added MCP servers and newly connected services now start off; switch them on in Settings or a chat's Tools tab.
- Mobile Inbox now uses the desktop's filters, shows each event's source and delivery status, and opens threads on their own page.
- Fix mobile inline code wrapping and show previews for uploaded images.
- Read your inbox on iOS and Android with shared unread status across your authorized devices.
- Opening a project or Regent no longer flashes an empty "New chat" screen before the list or history loads.
- Restarting Suzent no longer forces long chats to rebuild the model's prompt cache on the next message.
- Writing a new file in chat now shows it as light plain text with line numbers, and read and write previews no longer show a second scrollbar beside the line numbers.
- Projects in the sidebar open instantly the first time, because their chat lists load in the background.
- Collapsing a project and opening it again no longer flashes the empty "New chat" button.
- In Regent, a chat it handed work to opens in a side panel next to the conversation, with a button to open it full size.
- In Regent, the dispatch and re-route steps now show the target chat's title, and clicking it opens that chat.
- Regent can look through the Mailbox, read any event and send one on to a project or to you.
- Show Regent’s cross-conversation work queue instead of a per-chat plan in the mobile status panel.
- In Regent, chats opened from the chat list, the waiting queue or the task board now open in the side panel too, instead of leaving Regent.
- In Regent, the chat side panel and right sidebar now share the right slot instead of opening together, side-by-side composers stay the same height when empty, and opening right panes no longer collapses Regent's left sidebar.
- Drop the black frame around Regent's open sidebar card, show each waiting chat's reason or summary in Regent's sidebar queue instead of a generic 'Your turn' label, and refine the custom scrollbar gutter.
- Files the agent sends you now appear together under its reply, as artifact cards on desktop and a clearer file row on the phone.
- Unify inbox threads across desktop and mobile with backend-owned grouping for all event sources.
- Renaming a chat, task or project now edits the name in place in the sidebar (Enter or click away saves, Esc cancels), and archived chats are tucked behind the sidebar's more menu.
- Replace the static runtime header and streaming robot box with the 120Hz SuzentBotMark physics character engine and semantic 24x24 SVG tool-icon choreography.
- Refine SuzentBotMark stage pools, 96-point gear and mitosis spline morphs, 2-part fountain pen writing act, and 36px bot display with scaled-up morph particles.
- New Mailbox: one place for webhooks, scheduled runs, peer devices and agent messages, with a router that learns where each kind of event should go.
- Drop shadows now use three consistent sizes for controls, menus and dialogs, with one shadow colour per theme.
- Unify file preview header controls by using a trailing close button, removing the filename box frame when docked, and restoring the previous sidebar state when closing an externally opened file.

## [v0.26.0] - 2026-11-13

### Release notes
- Add interface font, reply font, chat text size, chat width, and motion controls to Appearance settings.
- Images, audio and video opened from Artifacts now open reliably, audio files play in the file preview, and going back from a file opened from Artifacts returns to Artifacts.
- A new Artifacts panel in the side panel collects the images, videos, speech and files the agent made in a chat, with previews.
- The Artifacts page filters projects with a compact chip row instead of a sidebar, so the file grid uses the full width, and adds a list view.
- Long conversations you return to after the provider's prompt cache has expired now resume from a prepared summary instead of resending the full history, and an hour-long Anthropic cache can be enabled with anthropic_prompt_cache_ttl.
- Context compaction now writes its summary from the prompt cache with the chat's own model, and prepares it in the background after a turn, so long chats compact faster and cheaper.
- Keep your reading position on macOS when a reply finishes while you are scrolled up, instead of jumping to the previous message.
- Conversations on 1M-token models are now compacted at 500k tokens, with the summary prepared from 350k, so more of the long context is used before anything is folded.
- The compaction animation now shows only on the chat card, and not at all for a compaction that finishes instantly.
- Compaction now shows as a quiet divider in the chat that says why it happened and can show the summary, and the Context panel shows the last compaction and whether the next summary is ready.
- Long conversations on large-window models are now compacted at 200k tokens instead of 80% of the window, the next summary is prepared during long runs as well as after each reply, and a prepared summary survives a restart.
- Make Smart mode the default permission mode for new chats, remove its confirmation dialog, and add concise inline descriptions to the mode selector.
- Show image thumbnails beside individual tool rows when the activity rail is expanded.
- The file preview in the side panel has buttons to show the file in Finder or File Explorer and to copy where it is saved on your computer.
- Respect provider wait settings before the first model response and allow extending slow response waits.
- Let zoomed images fill the preview window with navigation controls floating above the image.
- A new Artifacts page in the sidebar collects everything the agent made across all chats, grouped by project, with links back to the chat that made each file.
- Add `suzent run`, which runs one task from the command line without a chat session and can report token usage as JSON.
- Reduce image zoom stutter by batching gesture updates per animation frame and removing competing transitions.
- Preview images in an overlay, refresh media cards, and preserve native image context menus.
- On the phone, typing while the agent works now offers Redirect (interrupt and continue with your message) and Queue (send when the reply ends), matching desktop.
- Images, videos and speech the agent makes now show under its reply on the phone, with videos and audio playing inline.
- On the phone, conversations and collapsed projects show when something is running or has replies you have not seen, like on desktop; opening a conversation marks it read on both.
- Code blocks nested inside other code blocks, and empty code blocks, now render correctly in chat instead of breaking apart or showing [object Object].
- The first message of a new chat now appears as soon as you send it, instead of after the chat is created.
- Show deduplicated image thumbnails beside activity summaries and support zooming and panning image previews.
- Simplify image preview navigation and hide duplicate thumbnails while tool details are expanded.
- Direct messages from any chat app can now go to Regent as one shared conversation: replies come back to the app you wrote from, Regent's updates arrive as separate messages with its reactions, and /sess choices survive restarts.
- Refine the desktop header and right sidebar overview with a 1px divider, unified sidebar toggle glyph, and inline cache/task indicators.
- Add `suzent run --keep-background-processes` so a server the agent starts keeps running after a one-shot run ends.
- Canvas panels can be saved as a web page in the project's artifacts folder, so a chart or table outlives the chat.
- The agent can now hand you finished files with Send File: they arrive in the chat app you wrote from (Telegram, Slack, Discord, Feishu), under the reply on the computer, and on your phone, where you can download and share them.
- Queue concurrent database writes to prevent chats from losing saved progress during slow saves and report slow write owners.
- On macOS, the first-run setup window now uses the native window buttons and no longer hides its title behind them.
- Open sidebar images in the shared zoomable overlay with navigation between images in the loaded folder.
- Simplify sidebar project styling and show running status only on chat rows.
- Turning a chat app off or changing its settings now stops the running bot right away, instead of it still answering until Suzent restarts.
- Remove the heavy offset shadow from running tool and sub-agent headers so expanding them looks clean.
- Voice settings now save as you change them, the voice shortcut is recorded by pressing it, wake phrases are added one at a time, the microphone button shows whether the wake word is listening, and turning on the wake word on Windows installs it instead of failing.
- Start voice mode hands-free: an optional wake word ("你好 Suzent" / "Hey Suzent") spotted on your computer, and an optional desktop-wide voice shortcut.
- The wake word no longer adds a dot to the mic button: the message box hints at your phrase, and a line below it says when the wake word can't listen.
- The wake word now runs entirely inside the Wake word plugin, so removing the plugin stops it listening and removes its endpoints.
- Videos (MP4, MOV, WebM) in the workspace file panel now play in place instead of opening as text, and video and audio players in the installed app are no longer blocked by its content security policy.

## [v0.25.0] - 2026-11-09

### Release notes
- Tool approvals are clearer: one pending badge instead of two, the waiting call scrolls into view, the approval card names the tool and shows its reason at full size tinted by risk, and the call you just approved or denied stays visible afterwards.
- Citations inside bold or italic text, and citations written as plain [t0_src_1] labels, now render as source chips, and those paragraphs keep their formatting.
- Optional code mode lets the agent batch read-only look-ups in one Python snippet, with each call shown live in the chat.
- Improve permission approval card readability, action hierarchy, and keyboard focus visibility.
- On macOS, the yellow window button now minimizes Suzent; the window uses the native red, yellow and green buttons.
- Package a universal macOS installer disk image for both Apple Silicon and Intel Macs.
- With reduced motion turned on, the thinking animation now shows finished robots stepping along the line instead of a frozen frame.
- With reduced motion turned on, the startup bar, compaction bar, running-tool dot and typing dots now fade gently instead of freezing, so you can still tell work is in progress.
- Improve tool permission details and separate shell approval requirements from risk for read-only chained commands.
- File, web, memory, session, task and mail tools now return their results as structured data alongside the text, and that data no longer counts toward the context estimate.

## [v0.24.1] - 2026-11-09

### Release notes
- Show the voice button in the composer's primary action slot when the input is empty and switch to the send button when text is entered, removing the separate toolbar voice button.
- Keep the model selection menu aligned with its trigger and inside the window.

## [v0.24.0] - 2026-11-09

<!-- highlights -->
### Highlights

- **Your agent can read your mail.** The new Email plugin connects QQ Mail, NetEase 163/126, Gmail, iCloud, Aliyun, Tencent Exmail or any IMAP/SMTP server. It searches, reads without marking anything as seen, and writes drafts. Sending is off until you switch it on for that mailbox, is approved one message at a time, and your password never reaches the model.
- **It can drive your desktop.** The optional Desktop plugin lets the agent operate native apps through agent-desktop—installed from npm or npmmirror only after you agree, pinned by version and checksum. Every desktop action goes through the same approval policy as everything else.
- **The phone can finally answer back.** Tables, cards, buttons and forms the agent shows now render in the iOS and Android chat, so you can answer a question or fill in a form from your phone instead of walking back to the computer. A new panel shows a conversation's plan and how much context it is using, and the app has its own appearance, text size, haptics and language settings.
- **Pairing asks first.** Scanning the pairing QR code now asks you to approve the phone on the computer before it gets access, and the code disappears the moment it is scanned. Paired phones can be renamed so they are easy to tell apart.
- **Long jobs keep going.** Sub-agent and memory-consolidation runs now compact their context when it fills up instead of failing, so a long task no longer dies near the end.
- **It stays out of the way.** Closing the window keeps Suzent in the Windows notification area or the macOS menu bar, the tray shows which chats are waiting on you, and closing asks whether to minimize or quit.

**Reach the keyboard.** Right-click a project to start a chat in it, upload into a folder, or run a scheduled task now.
<!-- /highlights -->

### Release notes
- About now shows update status plus install identity: versions, commit, build source, distribution, runtime, and installation ID.
- Desktop control now installs agent-desktop 1.2.0, which can open the macOS Dock and menu bar extras, and `suzent plugin install` works when Suzent isn't running.
- Long-press menus open beside the finger and stay inside the screen, including in the Android app.
- The chat no longer jumps while a reply streams or when it finishes, keeps your reading position, and no longer shows a blank area on macOS after you send a message.
- Long sub-agent and memory-consolidation runs now compact their context instead of failing when it fills up.
- Context menus can start a chat in a project, upload into a folder, save a sandbox file from the browser, and pause or run scheduled tasks and heartbeats.
- Use a deeper yellow in dark mode, and give inline code the same black border on phones as on desktop.
- Desktop thinking animation now uses the mobile robot assembly sequence and respects reduced motion preferences.
- The desktop message box can grow to half the window while you edit a long message.
- Optional Desktop plugin that lets the agent operate native apps through agent-desktop, downloaded from npm or npmmirror only after you agree.
- Desktop control results no longer repeat a sandbox notice or show unknown retry details on every call.
- Closing the window keeps Suzent in the Windows notification area or the macOS menu bar until you quit.
- The tray shows which chats are waiting on you or running, and closing the window asks whether to minimize to the tray or quit, with a setting to remember the choice.
- The memory dream can now tell Regent about things worth your attention, such as lessons that could become a skill or a pattern of recurring failures.
- New Email plugin: connect QQ Mail, NetEase, Gmail, iCloud and other mailboxes so the agent can search, read and draft mail, and send each message only after you approve it.
- The agent can search only past lessons, and lessons in the notebook's Experience pages now show up in memory search.
- See a conversation's plan and context usage from the phone, and choose appearance, text size, haptics and language in the mobile app's settings.
- Pairing a phone now asks you to allow it on the computer after it scans the QR code, and the QR code disappears as soon as it is scanned.
- Tables, cards, buttons and forms the agent shows now appear in the mobile chat, and you can answer them from your phone.
- Rename paired phones under Mobile access so each one is easy to recognize, even iPhones that only report "iPhone".
- Fix "Message too long" errors on iPhone when opening long chats or images, especially through the relay.
- Prompts from an ACP client such as Zed, and messages from chat apps such as Telegram, now appear in the desktop chat as soon as their turn starts, labelled with who sent them and from where.
- Refine chat bubbles and inline code styling, with a clearer copy icon and compact message actions.
- Simplify settings headers and appearance controls, with direct notification choices and sound previews.
- /skill <name> now gives the agent the skill's full instructions with your message, so it no longer has to load the skill itself.
- Type /skill to list your skills, or /skill <name> to have the agent use one, with skill names suggested as you type.
- Show a peeking Suzent indicator above the chat composer when scrolled up during streaming so clicking it jumps back to the bottom.
- Only show the streaming peek scroll-to-bottom indicator once the latest user prompt and active streaming reply have scrolled completely out of view.
- Fixed settings and device files failing to load on Windows systems with a non-UTF-8 locale, such as Chinese (gbk).

## [v0.23.0] - 2026-11-06

### Release notes
- GitHub sync: Pull no longer overwrites local changes you haven't pushed yet, a sync that failed to push is retried automatically, and a newly set up computer pulls your brain before auto-sync can push over it.
- Add webhook tasks: give a task a private URL and any service that calls it, such as GitHub or your own scripts, runs the task with the request as its input.
- Fix plugin sign-in failing with "Client must not use multiple authentication methods" for services such as Cloudflare.
- Share the desktop voice cube animation with iOS and Android and replace inactive composer buttons with voice, hang-up, and progress actions.
- Start realtime voice conversations from the empty iOS and Android chat composer, with live captions and a hang-up control.
- The Microsoft Store version's taskbar and Start menu icon no longer shows a coloured border.
- The plugins page shows each service's logo, and its buttons have icons and no longer wrap onto two lines.
- Connect Notion, Linear, GitHub, Cloudflare and Stripe from Settings → Plugins. Sign-ins stay in your keychain, and changes the agent makes there ask for approval.
- Connect Suzent to a relay you deploy yourself (Settings → Devices → Relay): webhooks can reach it from the internet without a tunnel, and pairing QR codes carry an end-to-end encrypted relay route for the phone apps.
- Settings has a new Services page for Notion, Linear, GitHub, Cloudflare, Stripe and your own MCP servers, and the Plugins page now lists only plugins that add tools and commands.
- The chat's tools sidebar lists services connected through plugins, such as Notion, and lets you turn one off for a chat.
- Voice conversations started from the new-chat screen now go into the project you picked instead of the default project.

## [v0.22.0] - 2026-11-05

<!-- highlights -->
### Highlights

- **Suzent is on the Microsoft Store.** Install it from https://apps.microsoft.com/detail/9MZQ1HHXHVZT and let the Store keep it up to date. The Store build runs its own bundled Python, needs no setup step, and uses Windows' own start-at-login switch.
- **Your settings live with your data.** Chat apps, permissions, custom providers, skills and default config are now always saved in your Suzent data folder rather than the app folder, so they survive reinstalls and work in read-only installs. Existing settings move over automatically on first launch.
- **Several chats at once, without the mix-ups.** Replies no longer leak into another chat while two are streaming, the send button no longer ignores the first click, and switching to a streaming chat shows it streaming straight away.
- **Smoother streaming.** Long replies no longer re-parse the whole message on every frame, and opening a chat or the chat list no longer stalls the ones that are still streaming.
<!-- /highlights -->

### Release notes
- Fixed replies from one chat leaking into another while two chats stream, the send button sometimes ignoring the first click, and a delay before a streaming chat shows as streaming after switching to it.
- Add an MSIX packaged mode for the Microsoft Store build: the desktop app runs its bundled Python runtime, leaves updates to the Store, and uses the Windows StartupTask for start at login.
- Streaming replies no longer re-parse the whole message every frame, and loading chats or the chat list no longer stalls other chats that are streaming.
- Settings you change (chat apps, permissions, custom providers, skills and default config) are now always saved in your Suzent data folder instead of the app folder, so they work in read-only installs such as the Microsoft Store; existing settings are migrated automatically.

## [v0.21.0] - 2026-11-02

<!-- highlights -->
### Highlights

- **One phone, several computers.** Pair the mobile app with your laptop and a home server, and switch between them from Settings. The pairing QR code is much less dense and easier to scan, forgetting a computer on the phone also revokes the phone's access there, and pairing again replaces the old entry instead of adding another. Pair with mobile 0.6.0 to get these.
- **A much lighter install.** Web pages are fetched with pydantic-ai's built-in web fetch instead of crawl4ai, documents are converted with small direct converters instead of MarkItDown, and webcam support is now an optional Camera plugin, so the Python environment is more than 500 MB smaller. Installs and updates download packages only for the plugins you have on. If you use camera.snap, turn on the Camera plugin under Settings → Plugins or run `suzent plugin install camera`.
- **read_file is more precise.** Converted documents come back with line numbers and honour offset and limit like text files, and any other text file, such as .rs or .go, is read as text.
- **Fixes you may have hit.** Sessions started by Regent no longer have their tools refused in Smart mode, the Plugins page no longer fails with "Failed to fetch" after an interrupted upgrade, spoken MP3 replies from OpenAI TTS play correctly again, and installs outside a source checkout show model providers during onboarding.
<!-- /highlights -->

### Release notes
- Messages that wake an ACP agent chat, such as another agent's request, now show in the chat as soon as the turn starts, and voice-call context reaches ACP agents.
- Move webcam support (camera.snap) into an optional Camera plugin backed by headless OpenCV, so the default install no longer ships OpenCV. Nodes only advertise camera.snap when it is installed; run `suzent plugin install camera` to enable it.
- read_file shows EPUB authors and language, and fences raw notebook cells so their text is not rendered as markdown.
- read_file converts documents with small direct converters instead of MarkItDown (about 200 MB lighter). Converted documents now come back with line numbers and honour offset/limit like text files, and any other text file (for example .rs or .go) is read as text.
- Pair the mobile app with several computers and switch between them from Settings, with a new Chats, Tasks and Settings bar on phones.
- The phone pairing QR code is much less dense and easier to scan, forgetting a connection on the phone revokes it on the computer, and pairing the same phone again replaces its old entry instead of adding another.
- Phones can now pair over Tailscale when the desktop has many network adapters, instead of failing with a trusted-connection error.
- The Plugins settings page no longer fails with "Failed to fetch" when an upgrade left a half-removed package folder in the Python environment.
- Installs and desktop updates now sync only the packages of the plugins you have on, as suzent upgrade does: a fresh install no longer downloads every chat app's SDK, a chat app you removed stays removed, and an update no longer uninstalls the Camera plugin's OpenCV.
- Model providers and capability data load in installed and packaged builds too: they were looked up relative to the source checkout, so a non-repo install showed no providers during onboarding.
- Sessions started by Regent no longer have their tools refused as unrequested: the Smart mode reviewer now treats Regent's brief as the session's task.
- Restore pydub so spoken replies in compressed formats (MP3 from OpenAI TTS) decode correctly instead of playing as noise, and add a test that fails when any imported module is not a declared dependency.
- Fetch web pages with pydantic-ai's lightweight, SSRF-guarded web fetch instead of crawl4ai, and install only the document converters read_file uses, shrinking the Python environment by about 360 MB.

## [v0.20.0] - 2026-11-01

### Release notes
- Pairing a phone now offers Full control, Chat only, or Read only instead of six separate permissions, and new phones get Full control by default.
- The desktop app now shows a restart button once an update is downloaded, and restarts into it on its own after 30 minutes away with no chat or task running.
- Fix chats failing on Windows with a LocalWorkspaceBackend error; repository instruction files are skipped there for now.

## [v0.19.0] - 2026-10-31

<!-- highlights -->
### Highlights

- **Plugins.** Chat apps, tools, slash commands and skills can now come as plugins, managed under Settings → Plugins or with `suzent plugin`. Telegram, Slack, Discord and Feishu/Lark are each their own plugin, so you only download packages for the apps you use. The apps you already use stay on, and installing or removing a plugin takes effect without a restart.
- **Regent runs your day from the sidebar.** While Regent's chat is open, the left sidebar becomes its queue of waiting and running chats, with a way back from any chat you open there. Regent reacts to your messages and replies in separate, conversational bubbles. Resolving or reopening a chat updates at once, and the board stays fast even with long chats.
- **Adding a model is easier.** Settings → Providers shows only the providers you have set up, and the rest live in a searchable catalog. Chinese coding and token plans are built in, including Kimi Code, Bailian, Volcengine Ark, Tencent Cloud, Baidu Qianfan and more, each with a picker for the plan and the China or Global endpoint. A custom provider now needs only a name, its protocol, a Base URL and an API key. Realtime voice can use every realtime model your providers offer, including Qwen-Omni from DashScope.
- **Projects that span folders.** A project can now hold several folders, with the first as the default working directory for its chats. Right-click a project to open its settings. Archive chats you are done with to hide them without deleting them.
- **A right sidebar that shows the whole picture.** It is now an expandable overview of context usage, the chat's environment and heartbeat, Regent's task board, and a Memory section that shows what the last reply used and what this chat saved.
- **Steadier day to day.** GitHub sync merges changes from two devices on its own when they touched different files, and stops for review on a real conflict instead of dropping your local change. Long chats no longer stall the rest of the app while they save. A slow first start keeps waiting instead of restarting, and reinstalling on Windows works again. MCP tools now go through the same permission checks as built-in tools, and memories are saved in the language you chat in.
- **Regent on your phone.** Pair with mobile 0.5.0 to get Regent, the desktop's activity view and faster conversation search on iOS and Android.
<!-- /highlights -->

### Release notes
- Name sub-agent, web, task, memory and skill calls in activity summaries instead of counting them as other tools, and give more tool calls readable headlines.
- Settings > Providers now lists only the providers you have set up. The rest are in an Add a provider catalog grouped into model vendors, China vendors and coding plans, relays and local runtimes, with search. Adding a custom provider now asks for a name, OpenAI or Anthropic protocol, Base URL and API key, keeps its Base URL and key editable afterwards, rejects IDs and key names that clash with built-in providers, and saves it in ~/.suzent/config with your other settings instead of the install folder.
- Switch between multiple canvas pages with a dropdown instead of a horizontally scrolling tab strip.
- Archive chats from the sidebar menu to hide them without deleting them; archived chats sit in a collapsible Archived section, stay searchable, and can be unarchived.
- Add Chinese coding and token plans to Settings > Providers: Kimi Code, Bailian Plan, Tencent Cloud, Volcengine Ark, StepFun, Baidu Qianfan and Huawei Cloud MaaS, plus OpenCode Go, ClinePass and Ollama Cloud, each with a picker for the plan or China/Global endpoint, which Kimi, Qwen, MiniMax, Zhipu GLM / Z.ai and Xiaomi MiMo now have too. Moonshot keys from platform.moonshot.cn now work for chat, DeepSeek vision models now receive the image in Visual Analysis, and provider logos are bundled so they show in the desktop app.
- Reduce compaction summary overhead and show when a later retry resolved a historical compaction failure, with timestamps on notices.
- Replace flat loading placeholders in ChatWindow, SettingsModal, and SkillsView with 3D cube loading animations.
- Marking chats resolved, the Regent board and the chat list stay responsive while an agent saves a long conversation.
- GitHub sync no longer gets stuck when both devices changed different files: auto-sync merges them. A real conflict on the same file now stops for review instead of silently dropping the local change.
- Polish GreetingCube with 3D orbit rings, natural eye blink/gaze, directional monochrome shading, and smooth rAF pointer tracking.
- Keep hover tooltips to one short line instead of showing whole commands, prompts, results and errors, and shorten the longest hover hints.
- On Windows, reinstalling no longer fails at the clone step because an earlier install saved its folder as a \\?\ path.
- The installer repairs a release install that stopped halfway, instead of treating it as a development checkout that needs cargo.
- Stop arrow keys from typing box characters into text fields on macOS.
- MCP tools now go through permission checks: tools a server marks read-only run directly, and others ask first, are reviewed in Smart mode, or are refused in read-only modes.
- Show only the latest facts a chat saved in the sidebar Memory section, with a count of the rest.
- Tidy the sidebar Memory section: one quiet line when a reply used no memories, and saved facts wrap to two lines.
- The overview gets its own Memory section showing what the last turn used, what this chat saved, and how organizing is going.
- Memories are now saved in the language you chat in instead of always in English, and the organizer keeps each notebook page in one language.
- Page native conversation lists, search authorized titles on the server, load projects on demand, and refresh loaded summaries without repeatedly downloading the entire index.
- Make mobile conversations a full-screen home page with search, new-chat actions, and back navigation.
- Bring Regent to native mobile with scoped access, independent new conversations, expandable activity and tool details, a lighter home screen and richer offline examples.
- Polish mobile sidebar and activity presentation, speed up pairing with parallel address discovery and clearer progress, fix Android dark-mode tables, and improve desktop pairing QR readability.
- Pin LiteLLM to the verified 1.81.13 release so installs can never resolve to a compromised or untested version.
- Add plugins, managed from Settings > Plugins or `suzent plugin`. Each chat app (Telegram, Slack, Discord, Feishu/Lark) is now its own plugin, so only the apps you use download packages; setting one up under Social Channels installs it, and apps you already use stay on. Plugins can also add tools, slash commands and skills, and installing or removing one takes effect without a restart.
- Give projects several folders, the first being the working directory, with folders the project already used offered for adding; open project settings by right-clicking a project.
- Add project settings with a default working directory that every chat in the project uses unless it has its own.
- Upgrade pydantic-ai to 2.64 and pydantic-ai-harness to 0.64, ready for hosted integrations such as Notion.
- Realtime voice can now use Qwen3.5-Omni realtime models from your DashScope provider.
- Realtime voice now lists every realtime-capable model from your configured OpenAI, Gemini, and xAI providers instead of a fixed shortlist.
- Resolving or reopening a chat from Regent's board, its queue or a chat header shows at once, and the board loads faster with long chats.
- Refine Regent chat bubbles, compact the activity header, and recover delimiter-free citations when their sources are known.
- Let Regent react to your messages and send separate chat bubbles with a more conversational interface.
- Keep the sidebar in Regent when opening memory or skills from its shortcuts, so only the main page changes.
- Chats opened from Regent's queue in the left sidebar now show the way back to Regent in their header.
- Turn the sidebar into Regent's queue while its chat is open, with a back button and Esc to leave, waiting and running chats with a right-click menu, folded projects, and the board starting closed.
- Soften Regent message bubbles and align the copy action beneath replies.
- Allow retrying agent-dispatched and attachment-only tasks while preserving their original task context.
- Redesign the right sidebar as an expandable overview with context usage, the chat's environment and heartbeat, and Regent's task board, and shrink the composer's folder button to an icon inside existing chats.
- Style scheduled-task and heartbeat rows in the sidebar like chat rows, and keep chat titles aligned when a chat-app icon is shown.
- Keep the open chat visible in the sidebar when its project is collapsed.
- Keep waiting while a slow first start is still in progress, retry startup without restarting the app, and show guidance instead of a retry button for errors a retry cannot fix.
- Sub-agents can no longer start sub-agents of their own when they are given no tools.
- The voice call animation keeps showing Suzent speaking until its reply has finished playing, instead of stopping early with fast realtime models such as Qwen-Omni.

## [v0.18.0] - 2026-10-26

<!-- highlights -->
### Highlights

- **Suzent now updates itself.** New releases download in the background while you work and install in a few seconds the next time the app closes or starts. To turn it off, uncheck Update automatically under Settings → About, or run `suzent auto-update off`.
- **Meet Regent.** Suzent Regent sits at the top of the sidebar and watches every project. It starts project sessions and follows up on them, wakes itself to remind you or check on work, and keeps a board of chats by where they stand for you: waiting on you, running, idle or resolved. Updates that need nothing from you no longer interrupt you.
- **Bring your other agents.** Hand a task to a coding agent such as Claude Code or Codex, set up under Settings → ACP Agents. An editor that speaks ACP, such as Zed, can also use Suzent as its agent.
- **Talk to it.** Realtime voice mode, with a 3-D voxel stage, passes longer work to the main agent in the background. Approvals you give by voice resume that work, and your message shows what Suzent understood rather than the raw transcript. Visual analysis now accepts video too.
- **Memory that keeps what you actually said.** Only facts you stated yourself are remembered, with the words they came from. A new Memory page groups them by topic and links each back to its conversation, MEMORY.md becomes a short map of notebook pages, and `suzent memory lint` checks the files.
- **Sovereign over your history.** Every chat is a plain JSONL file in `~/.suzent/chats/`, written before the database, so a crash or a lost `chats.db` no longer takes your history with it. Back it up by copying one folder; `suzent chats verify` and `suzent chats rebuild-index` repair it.
- **Install it anywhere.** In mainland China, installs and updates pick domestic mirrors automatically, including npm packages on npmmirror for the release files. Headless servers can run `suzent web` without Node, since each release ships a prebuilt web UI.

**Update once more by hand.** Install 0.18.0 with the Update button or `suzent update`. From then on, new versions install themselves.
<!-- /highlights -->

### Release notes
- Add ACP sign-in from settings, preserve sessions across authentication failures, and improve streaming responsiveness and overflow handling.
- Expose configured ACP agents through agent_list and clarify how to start and continue external agent tasks.
- Add terminal pairing for ACP editors with local approval, private credentials, grant-owned sessions, and revocation.
- Add cancellable ACP sign-in with native terminals and automatic verification, and reorganize settings into readable opaque cards.
- Distinguish user requests from agent delegation briefs in automatic approval context, and retain the current request during long tool runs.
- Keep suggested provider models current with reviewed catalog updates.
- Fix Canvas rendering across models: render_ui now tells every provider that a component is a JSON object, so Claude and Gemini models stop sending malformed component trees, and rejected calls report which fields to fix.
- Fix chat activity durations across tool resumptions, exclude time waiting for answers, recover historical timings, group structured tool continuations, and keep pending approval controls visible after refresh.
- Keep every conversation as a plain-text JSONL file in `~/.suzent/chats/`, written before the database, so conversations survive a crash or a lost `chats.db` and can be backed up by copying one folder. Adds `suzent chats verify` and `suzent chats rebuild-index`.
- Reference chats from a compact categorized @ menu and let agents read their messages on demand with pagination.
- A ✓ next to a project chat's title marks it resolved, and Regent's board now lists project chats by where they stand for you (waiting on you, running, idle, resolved) instead of by task.
- Project conversations now track whether they are waiting on you, running, idle or resolved: after each reply the Decision model notes whether the conversation needs you and writes a one-line summary of where it stands.
- Installs and updates from mainland China now pick mainland mirrors automatically from the network, with a mirror switch in the installer, and the provider settings list China-reachable providers first with links to get API keys.
- Preserve chat history and tool activity across compaction, fail safely when summaries fail, and keep conversation forks aligned with the selected turn.
- Update dependencies: aiohttp 3.14.4, mcp 1.30.0, opentelemetry-api 1.45.1, Pillow 13.0.0 (security fixes), vite 8.3.4, rustls 0.23.45 in the installer, and dev tooling.
- Add the Ember accent color scheme (#FFA64D in light mode, #FF6600 in dark mode) in Appearance settings and restore the Warm dark-mode accent to yellow (#FFE666).
- SUZENT now sits at the top of the sidebar: it watches every project, starts and follows up with project sessions, wakes itself up to remind you or check on work, and shows what is waiting on you.
- A session SUZENT starts, or one another agent writes to, now shows the request it was given while it works, not only after the turn ends.
- The app header no longer crowds on narrow windows: it keeps a gap between a long chat title and the status marks, drops the old Chat / Memory / Skills tabs (the sidebar and the console rail already navigate there), and on the narrowest widths keeps just Regent's mark and the title.
- Show what woke a background turn, such as a message from a paired device, while the turn is still running.
- Reorganize the memory page into Memory, Organize and Raw records tabs with topics, plain-language organizing and links back to the source conversation, and extract memories straight from the chat log instead of separate transcript copies.
- Memory keeps only facts you said yourself, with the words they came from; MEMORY.md becomes a short map of notebook pages, one memory_update tool remembers and retracts, and suzent memory lint / cleanup check and draft fixes for your memory files.
- Support native video input in visual analysis and preserve existing visual tool settings.
- Stop desktop notifications from firing when you stop or steer a reply, and announce the steered reply when it finishes.
- On a mainland China network, download release files from npm packages on npmmirror before GitHub, so installs and updates no longer wait on GitHub.
- Add standalone two-step model setup with optional connection checks and explicit role recommendations.
- Keep inline canvas surfaces visible when chat activity collapses and persist streamed inline and side-panel surfaces so they survive refreshes.
- Installs without Node, such as headless Linux servers, can now open Suzent in the browser with suzent web: each release ships a prebuilt web UI that setup, the installer and updates download from the same mirrors as the other release files.
- Prevent the entire app viewport from scrolling or bouncing when content does not overflow.
- Show fetched model capabilities and explain provider catalog fallbacks.
- Quiet or failed heartbeat check-ins no longer leave their prompt in the chat, and a wake-up that lands while the chat is busy retries a minute later.
- Add realtime voice mode with a Liquid-Geo 3-D voxel stage, echo gate, and background delegation to the main agent.
- Stop Regent from receiving a session's final answer twice when the session already reported it to Regent.
- Keep Regent's replies short and let it note updates that need nothing from you without a notification.
- The ✓ that marks a chat resolved now shows only on chats opened from Regent's board, so project chats opened directly keep their usual header.
- Tool calls that are approved automatically no longer add an empty user message to the conversation, for the model or in the saved history.
- Show shell output while commands run and let the agent continue when a command outlives the initial wait.
- Opening a chat from the task board or a link now opens its project in the sidebar and highlights its row; chats opened from Regent's board get a back-to-Regent tag in the header.
- Keep sidebar previews on the latest readable message instead of showing raw tool output.
- List sidebar projects by most recent chat activity instead of creation order, and move a project to the top as soon as you chat in it.
- Clear Regent's unread count while it is open, and show only read state in the sidebar instead of waiting-on-you counts.
- Update Suzent silently: new releases download in the background and install in seconds when the app next closes or starts, with a setting and `suzent auto-update` to turn it off.
- The agent can follow up with a sub-agent it already started instead of spawning a new one; the sub-agent keeps its work, and its reply comes back like its first result.
- Sub-agents now use the parent chat's model by default, and sub-agents that share the parent's conversation reuse its prompt cache, so they start faster and cost less.
- A sub-agent whose model stalls now resumes instead of failing, and one the agent was waiting on moves to the background so the agent can carry on. Claude also streams large file writes as it writes them, so they no longer time out.
- Let the standalone updater prefetch a release (desktop binary, source tag, Python packages and web UI) in the background, so applying it later takes seconds.
- Resume voice-delegated turns after tool approval and route approval clicks to the active chat.
- Fix realtime voice: show the front desk's clear reading as the user message instead of raw ASR, start a delegated request after a greeting the front desk answered itself, and seed the permission mode so voice chats use the auto tool classifier.

## [v0.17.0] - 2026-10-18

<!-- highlights -->
### Highlights

- **Tool calls come alive.** Every tool now has its own icon and running animation: a scan beam for search, a blinking terminal for commands, data dots for reading and writing files. Thinking redacts as it streams, and the robot reacts to whatever it is working on.
- **A calmer view of what the agent is doing.** Tool calls, thinking and sub-agent work collapse into compact activity rails that summarize finished commands and file changes. Conversation tasks show as an ordered checklist, and task progress shows waiting reasons, results and links back to each conversation.
- **Keep the conversation moving.** Press ⌘/Ctrl+Enter while the agent is working to queue your next message, or send it right away to redirect the turn. After each answer, a grey suggestion of your likely next message appears in the chat box; press Tab to accept it. It stays with the chat across restarts and devices.
- **Longer runs that cost less and stall less.** Prompt caching is on for Anthropic models, and the prompt stays stable across turns so providers reuse more of it. Sub-agents that inherit the conversation run on your current model, slow models show a waiting notice early, and shell commands that would wait for input now fail right away instead of hanging.
- **A better macOS experience.** The macOS installer now comes as a notarized disk image you open with a double-click, without Terminal. Clicking a notification brings Suzent to the front, notification sounds play reliably, and typing with a Chinese, Japanese or Korean input method no longer sends a message when you press Enter to pick a candidate.

**New sounds for finished tasks.** Choose one under Settings → Notifications → Sound. Resonance is worth a listen.
<!-- /highlights -->

### Release notes
- Simplify chat activity disclosure, keep running tool icons visible, and summarize completed commands and file changes in compact, scrollable activity rails.
- Show thinking and delegated agent activity in collapsed rails, and simplify agent details with compact task previews and clearer actions.
- Render inline and display LaTeX formulas in chat, including dollar and backslash delimiters.
- Press ⌘/Ctrl+Enter while the agent is working to queue a message for when the turn ends; queued messages can be cancelled or sent right away as a redirect.
- Show conversation tasks as an ordered checklist and open task results through their conversations.
- Deny a tool for a chat from the tools picker, so neither the agent nor its sub-agents can use it or find it by searching.
- Clicking a Suzent system notification now brings the app window back to the front.
- Typing with a Chinese, Japanese or Korean input method no longer sends, submits or closes things when Enter or Escape is pressed to pick or dismiss a candidate.
- Show rendered UI inline in the chat by default, with buttons to pop a surface out to the side panel or fullscreen, and collapse older copies once a surface is updated.
- The grey next-message suggestion is now saved with the chat, so it stays after you reopen the chat or restart the app, and shows on your other devices too, as long as the last answer hasn't changed.
- Suggest your likely next message as grey text in the chat box after each answer; press Tab or the right arrow to accept it. Pick its model or turn it off on the Input Suggestion row in Model Roles.
- Download the macOS installer as a notarized disk image that opens with a double-click, without using Terminal.
- Show early model waiting notices, allow more time explicitly, and avoid interrupting Gemini reasoning after two minutes. Keep file snapshots out of model requests.
- Make notification sounds play reliably after the desktop window loses focus by resuming interrupted audio before playback.
- Keep streamed assistant replies in saved conversation history when the final model response is missing at stream completion.
- Enable prompt caching for Anthropic models and keep ChatGPT and OpenAI requests of one chat on the same cache, cutting repeated input cost in long agent runs.
- Keep the prompt prefix stable across turns so providers reuse more of their cache: core-memory edits arrive as a reminder instead of rewriting the system prompt, and old tool results are trimmed in steps rather than every turn.
- Refresh the Resonance sound for finished tasks.
- Shell commands that would wait for input, such as `curl -s URL` in Windows PowerShell, now fail right away with a clear error instead of hanging until the 120-second timeout.
- Sub-agents that inherit the conversation now run on your current model, so the shared history is not processed again. A running sub-agent's timer, prompt and reminders now show correctly, and an empty sub-agent no longer sticks on "Connecting".
- Unify task progress into a responsive list with waiting reasons, results, and reliable conversation and project navigation.

## [v0.16.0] - 2026-10-14

<!-- highlights -->
### Highlights

- **A fuller mobile companion.** Pair desktop 0.16.0 with mobile 0.3.0 to send photos, videos and files from your phone, browse nested sub-agent conversations, and view scheduled tasks. Phone pairing is simpler, and device permissions can be changed from the desktop without pairing again.
- **A project library that keeps your work together.** Project notes and deliverables live alongside a `context.md` index. Generated images, videos and speech are saved under `artifacts/`, while temporary work uses a size-capped `scratch/` folder.
- **More resilient agent runs.** An individual tool error no longer ends the whole turn. Failed calls are clearly marked, approved calls resume reliably, and repeating scheduled tasks stay enabled after a failed run.
- **Less interruption, better continuity.** Replies finish without waiting for title generation. Memory extraction runs in the background, groups related exchanges, avoids re-saving recalled memories, and resolves relative dates.
- **A smoother desktop workflow.** Move or delete multiple chats from the sidebar, keep chat content accessible as panels resize, and receive native notifications for replies and background work.

**For mobile users:** update the desktop to 0.16.0 to use the full mobile 0.3.0 feature set. Android 0.3.0 is released and the iOS build has been uploaded to App Store Connect for TestFlight; this does not mean the iOS app is publicly available on the App Store.
<!-- /highlights -->

### Release notes
- Deliver cross-session and cross-device agent inbox messages through the existing system-reminder format.
- Stop approved tool calls from being dropped and re-run under automatic review when a chat saved while the approval was pending.
- Generated images, videos and speech now save to the project library's artifacts/ folder and are listed in context.md automatically.
- Finish replies independently of title generation and show memory extraction as background work.
- Improve file-change cards and compact message footers in narrow chat panels, and keep final message content visible as it grows.
- Selecting several chats no longer shows checkboxes or a bottom bar: selected chats are highlighted and the right-click menu moves or deletes them together.
- Select several chats in the sidebar and move or delete them together, using Command/Ctrl-click, Shift-click, select all and Delete as each OS's file manager does, or a long press on touch screens.
- Fix parallel tool calls from ChatGPT Subscription models arriving with empty arguments and failing validation.
- Update DOMPurify to 3.4.16 for safer rendering of message content.
- Update fsspec to 2026.6.0.
- Update multidict to 6.9.1.
- Update PyJWT to 2.15.0.
- Update rustls to 0.23.45 for the desktop app's TLS connections.
- Update urllib3 to 2.8.0.
- Show a system notification when a reply, scheduled task, goal update, or heartbeat alert finishes while the Suzent window is in the background.
- Fix LiteLLM Proxy's test connection reporting no models once the Base URL and Master Key were saved.
- Extract memories from several exchanges at once, after a few turns or once a chat goes quiet, so a plan revised mid-conversation is saved once.
- Memory extraction no longer re-stores recalled memories or earlier turns' tool calls, and writes relative dates as absolute dates.
- Attach photos, videos, and files to messages from the iOS and Android apps, including taking a photo or video with the camera.
- Use the Android system device name during pairing and refresh stored names when re-pairing with an existing credential.
- Simplify phone pairing and let desktop operators edit all paired-phone permissions without pairing again.
- Show nested sub-agent conversations and a separate scheduled-tasks section in both mobile sidebars, backed by scoped navigation metadata and scheduled-task reads.
- Keep the status bar dedicated to persistent service and context information, route reply, background task, and operation error notifications through native desktop notifications even while focused, and stop notifying for copy, compaction, and sub-agent activity.
- Treat each project's folder as a project library: the agent keeps notes, deliverables and a file index in context.md there, and works in a size-capped scratch/ folder for throwaway files.
- Keep an approved tool card and the steps before it in place while the turn resumes, instead of splitting the turn and showing a bare "Ran" card.
- Keep repeating scheduled tasks switched on after failed runs, stop ChatGPT Subscription rejecting histories with LiteLLM reasoning, and stop failed task runs from leaving system-trigger bubbles in the chat.
- Keep sidebar resizing live after snapping, settle to the threshold-selected layout on release, and preserve access to chat content after width changes.
- Turn on Suzent's built-in skills by default, and keep skills found in your home folder (such as ~/.claude or ~/.codex) off until you enable them.
- A tool that throws an error now fails just that call and lets the agent continue, instead of ending the whole turn.
- Show failed tool calls as failed instead of with a checkmark, including calls rejected for bad arguments, MCP errors, timeouts and commands that exit non-zero.
- Render WebFetch tool results as full Markdown, including tables, for native and ACP tool names.
- A server started with SUZENT_PORT now uses that port even when device-mesh network access is on, and on Windows a second server on a port already in use fails with a clear error instead of silently sharing it.

## [v0.15.2] - 2026-10-01

### Release notes
- Add native conversation context menus, responsive pressed states, and explicit device-scoped conversation management permissions.
- Add native message footers with metadata, copy, sources, and scoped replay and branching actions; correct mobile conversation model selection.
- Retry ambiguous mobile sends safely on iOS and Android by deduplicating stable client message IDs on the backend.
- Keep MCP server headers when editing, stop saved rules from approving blocked commands in Smart mode, keep a helper's worktree when it leaves changes, let questions wait for an answer, fall back from SearXNG when it returns a web page, respect the goal turn limit, and translate remaining English labels.

## [v0.15.1] - 2026-09-29

### Release notes
- Update existing development workspaces directly from the installer, with branch-preserving fast-forward, confirmed local-change backups, desktop rebuilds, and recoverable rollback.
- Separate daily and development launch modes, preserve custom installation paths, and simplify installer completion, recovery, and diagnostics.
- Preserve the selected Windows installation directory and prevent the desktop from silently connecting to a backend from another installation.
- Prevent the Windows updater from terminating its own PowerShell helper or unrelated processes, and preserve actionable stop errors.

## [v0.15.0] - 2026-09-27

<!-- highlights -->
This desktop release provides the local HTTPS pairing support needed by the
signed Android 0.1.1 release. Update the desktop app before pairing over a local
network, then generate a fresh QR code in desktop settings. The QR code carries
the certificate trust information scoped to this desktop connection; no system
certificate installation or Tailscale setup is required.

Desktop and mobile versions remain independent. Older backends using an
already trusted HTTPS endpoint can continue to use the existing pairing
protocol, but plain HTTP LAN pairing is not supported by release mobile apps.
<!-- /highlights -->

### 🐛 Fixed
- Make the service log readable in the console (#246)
- Reuse verified desktop binaries across retries (#247)
- Keep the working-dir folder picker inside the viewport
- Keep the project picker menu inside the viewport (#243)

### Release notes
- Preserve tool names when resuming after human approval and restoring chat drafts.
- Stop an answered ask_question surface from reappearing with its options once the turn finishes.
- Notify agents when background Shell commands finish and unify Shell commands and sub-agents in the background task sidebar.
- Give built-in tools their own grey fill and a padlock in the tool picker, so a locked row no longer looks like a faded selected one.
- Keep a core set of tools always equipped, and show in the picker which tools are built-in and which stay discoverable when unchecked.
- Pin individual chats above Projects in a compact sidebar section, and rename the default project to Home while preserving custom names.
- Add image editing with a dedicated model role and improve image generation size, quality, and batch output handling.
- Browse uploaded, generated, edited, and Markdown images from the current conversation in one image viewer using navigation buttons and arrow keys.
- Open in-chat scheduled tasks in their original conversation, including before their first run.
- Restore local desktop pairing for release mobile apps with QR-scoped HTTPS trust and reliable credential rollback.
- Add inherited task model roles, shared decision defaults, Dream model settings, and a compact editor with separate primary and backup model selection.
- Preserve pending tool approvals when saving chat settings so allowing a request does not repeatedly prompt again.
- Improve provider settings with searchable collapsible providers, credential drafts, inline connection feedback, model search, and working manual model addition.
- Give every tool and every tool argument a description the model can see, and declare closed-value arguments as fixed choices, so tools in the search pool are discoverable and their valid values no longer have to be inferred from prose.
- Return a clean 'not found' refusal instead of crashing when update_task is given an unknown task id, or manage_goal is paused, resumed or given a subgoal with no active goal.
- Give every refresh control the same spinning-arrow icon button, and drop the redundant ones on views that already poll.
- Improve standalone updater process waits, release commit tracking and Git recovery handling, and simplify the update window with copyable diagnostics.
- Generate videos with persistent job tracking, play media in chat, and customize system or API speech.

## [v0.14.0] - 2026-09-18

<!-- highlights -->
Suzent now reaches beyond the desktop window. The web UI is back, with a
grouped console for managing your agent, and native Android and iOS clients
introduce QR pairing, conversations, tool approvals, and live activity views.
Mobile is an early preview: Android test APKs are available from CI, while iOS
currently requires a developer build. Signed mobile releases and store
distribution are still to come; mobile versions are independent of this
desktop and backend release.

Conversations are more resilient. Streams recover after a reload using saved
snapshots and event cursors, short replies no longer disappear when a turn
finishes, and saving a finished turn no longer blocks the server's event loop.
Failed draft saves are retried, ACP turns follow the same persistence contract,
and citations and image tool results render more consistently.

Running and maintaining Suzent takes fewer manual steps. The backend and web
frontend can run detached, with `suzent logs` for inspection and `suzent restart`
for restarts. Both shells share the service log view, launcher shortcuts can be
set up and repaired across installation paths, and the installer can set up Git.
Windows background processes no longer open console windows, and recently
closed connections no longer make a free port appear occupied.

Browser tasks can see which tab you are viewing, extension packages are released
automatically, and setup links to the Edge listing. GitHub sync also recovers
from stale remote names, while memory background-work status handles storage
failures without blocking the server or changing retry state just by polling.
<!-- /highlights -->

### 🚀 Added
- Stop a turn through the stream instead of around it (#238)
- Add native clients with pairing, tool approvals and activity rails
- One grouped console nav, and the same log card in both shells (#234)
- Run the backend and frontend detached, with `suzent logs` (#232)
- Restore web UI support alongside the desktop app (#230)
- Release the extension automatically and offer the Edge listing (#220)
- Add top-level `suzent restart` command (#219)
- Refine landing page downloads and terminal setup
- Add installer landing-page entry and automatic Git setup (#218)
- Share launcher shortcut setup and repair across install paths (#213)
- Report which tab the user is viewing (#209)

### ⚡ Changed
- Fix desktop backend recovery after CLI stop (#240)
- Recover streams after reload with snapshots and cursors (#227)
- Keep final persistence off the event loop and retry failed drafts (#225)
- Refine landing installer animation and open-source section
- Migrate documentation website to Fumadocs (#216)
- Remove the language param from the shell tools (#212)

### 🐛 Fixed
- Update frontend js-yaml security patch (#241)
- Make an ACP turn claim the persistence contract (#237)
- Stop dropping a finished turn when its reply is short (#235)
- Launch background processes with no console window on Windows (#233)
- Ignore draining sockets when checking if a port is free (#231)
- Self-heal a profile naming a remote the repo does not have (#228)
- Point the upgrade guide's route contract at its new URL
- Keep dream status polling from mutating retry state (#226)
- Handle dream status storage failures without blocking server (#224)
- Validate website builds in clean CI checkouts (#217)
- Adjust overflow handling in SubAgentCallBlock and activity rail styles
- Render ACP citations as portable references (#215)
- Improve overflow handling for chat components and animations
- Exclude machine-specific host paths from reusable chat config
- Display images in analysis and generation tool results (#211)

## [v0.13.0] - 2026-09-07

<!-- highlights -->
The browser is the story of this release. Suzent can now drive the Chrome or
Edge you already use, through a native extension, so a task that needs your
logged-in sessions no longer starts from an empty profile. Desktop browser
settings persist, snapshots are reliable, and overridden preferences survive a
restart.

Because that feature reaches into a personal browser, most of the work went
into making it trustworthy rather than merely functional. The personal preview
is opt-in and its streaming is bounded; preview sockets are restricted to
trusted local origins, isolated per origin, and bound to the provider you
actually opted into. Pairing is authenticated before credentials are replaced,
private browser endpoints require explicit origins, and originless status
requests are rejected. Stale bridges, timed-out sessions, stalled extension
actions, and mid-task mode changes all recover instead of hanging, and an
incomplete extension download is refused rather than installed.

Elsewhere, the file sidebar gained a context menu for acting on files directly,
WeChat now receives standalone images and defers media download until it is
authorized, and the Dependabot security backlog across Python, Rust and npm is
cleared, with GitHub Actions SHA-pinned and enrolled in Dependabot.
<!-- /highlights -->

### 🚀 Added
- Update browser extension installation instructions and add store link
- Add file context menu for file actions in the sidebar
- Enhance browser control features and UI responsiveness

### ⚡ Changed
- Fix receiving standalone WeChat images (#201)
- Use existing Chrome and Edge sessions through the native browser extension (#197)
- Improve browser reliability and add persistent desktop browser settings (#196)

### 🐛 Fixed
- Update link to MEMORY.md in configuration documentation
- Clear the Dependabot security backlog across Python, Rust and npm (#194)

## [v0.12.1] - 2026-09-05

### 🐛 Fixed
- Stop auto-compaction re-firing after every compaction (#190)
- Add fullscreen functionality to ContextFileCard and localize 'enlarge' text
- Measure the worked timer over the whole turn (#188)

## [v0.12.0] - 2026-09-04

<!-- highlights -->
Suzent feels much more like a team you can steer in this release. Thinking
effort is now an explicit control from the desktop UI through to the model, and
sub-agents have grown into a real roster: you can see what each child is doing,
redirect it wherever it appears, understand what a stop interrupted, and trust
that status and results will survive a reload. Parent permissions now follow
delegated work, while vLLM and SGLang make local and self-hosted models
first-class choices.

Long conversations are calmer, faster, and easier to navigate. Settled turns no
longer re-render for every streamed token, collapsed tool calls no longer build
editors they are not showing, and macOS chat rendering is dramatically lighter.
The activity rail and minimap now describe the message actually on screen, reach
both ends of the conversation, and keep the reader's place when older history is
loaded. Streaming recovery also keeps working turns alive instead of mistaking a
slow first event, a busy reconnect, or a stop for lost work.

Context management now follows the model that is really running. The displayed
window, cache-hit share, and automatic compaction threshold use that model's
actual limits, so small models are protected and million-token models are no
longer compacted prematurely. Oversized tool output keeps its useful tail in a
bounded, expiring spill file instead of silently throwing it away, and reminder
providers run in parallel with timeouts, deduplication, and caps so one slow
source cannot hold up a turn.

There is a deep trust-and-correctness pass underneath all of that. Prompt and
system-reminder boundaries are authenticated and sanitized across ordinary
chat, ACP, restored history, structured tool results, compaction, images, and
steering; prompt traces describe structure without recording prompt contents.
Skills now respect per-chat enablement and cannot forge their own catalog
markers, source precedence is explicit, and memory resolves against the current
request rather than a stale agent snapshot.

Finally, the rough edges around real installations received a broad reliability
sweep: goals charge the right generation and the turns that actually ran; file
tools honor the chat's working directory and granted paths in both host and
sandbox modes; image analysis uses the same endpoint and credentials as the
selected model; and self-hosted servers no longer spend the whole response
budget on hidden reasoning. The result is a release that is not just more
capable, but much harder to confuse, stall, or knock off course.
<!-- /highlights -->

### 🚀 Added
- Implement prepend scroll anchoring with snapshot capture and restore
- Keep the truncated tail on disk instead of discarding it (#185)
- Time out, parallelise, dedupe and cap reminder providers (#179)
- State which source wins, and make sections declare their kind (#176)
- Dedupe the catalog by revision, not by rendered lines
- Add thinking effort feature with UI slider and backend support
- Make the live feed say what the child is actually doing
- Redirect from wherever a sub-agent is shown
- Surface what stop killed, and whether a redirect landed
- Show blocking children working, and redirect them in place
- Show cache hit rate as a share of input
- Name the agent in the transcript instead of marking it done
- Give the agent tool an icon of its own
- Make the sidebar read as a roster of agents
- Add vLLM and SGLang support
- Redact the thinking label on the sweep's off-beat
- Activity, sidebar and minimap refinements

### ⚡ Changed
- Size auto-compaction and the context panel by the model in use (#187)
- Give the dream agent paths its own filesystem uses (#184)
- Scope two rules that overfired (#182)
- Move notebook procedure into the notebook skill
- Give each rule exactly one owning layer
- Remove the private audit doc from the repository
- Revert the eager trigger prewrite; document the residual instead
- Stop building a code editor for every collapsed tool block
- One disclosure chevron, pointing the same way everywhere
- Cut chat scroll cost on macOS
- Stop re-rendering settled turn content on every token
- Keep draft writes off the token loop and out of the index

### 🐛 Fixed
- Route image analysis through the shared model resolution (#186)
- Show each mode only the paths it can actually open (#183)
- Stop self-hosted servers thinking through the whole token budget (#181)
- Read enablement from the per-chat manager, not the singleton
- Identify goals by generation, not by their text
- Rebuild the agent when skill enablement changes
- Pin the goal by identity, not by row id
- Keep the capture-policy exception in the no-skill fallback
- Charge steering, and only the goal that was already running
- Give the no-skill fallback the answering path too
- Charge before continuation is scheduled, and count file-only turns
- Forward the goal flag through every entry point; charge retries
- Read notebook availability from the run, and key the cache on it
- Charge autonomous goal steps, not replayed retries
- Only point at the notebook skill when it can be loaded
- Charge goal budget on completed turns, not on prompt assembly
- Annotate the sanitizer's RunContext so it is actually invoked
- Only trust catalog markers this process wrote
- Order blocks by position and keep the separator out of band
- Read reminder structure from the module that owns the format
- Find the marker by fragment position, not by scanning history
- Recognise the marker by position instead of altering catalog data
- Stop catalog content from imitating the catalog marker
- Sanitize trigger content before making it durable
- Anchor revision matching on our own header; annotate the tests
- Identify this run's draft by run id, not by role
- Fingerprint the rendered lines and honour only the latest marker
- Order the trigger before its answer and refresh derived state
- Commit the trigger row inside the snapshot transaction
- Write the trigger row before the run, not only after it
- Match trigger provenance by turn identity, not by label
- Carry trigger provenance onto the restored row
- Stamp trigger provenance at creation, not by parsing later
- Require a runtime mark before promoting a trigger row
- Sanitize TextContent items; make the guard parse, not grep
- Drop the content-derived digest from the prompt trace
- Match restored trigger rows by label, not by index
- Drop the full-prompt escape hatch entirely
- Route every user prompt through one sanitizing constructor
- Restore cron trigger rows from the stored log after a restart
- Trace prompt structure instead of dumping its contents
- Sanitize model output in history, not just compressor summaries
- Sanitize at the wrap point and after compaction
- Guard set members against the same collision as mapping keys
- Sanitize the assembled ACP prompt; keep every mapping entry
- Take provenance from the call path, not the token in the text
- Escape forged delimiters at ingress instead of deleting them
- Sanitize ACP input before deriving its transcript
- Verify the serialized form, not just the walked structure
- Check the wire form, and keep the token out of the logs
- Redact unfixable objects; keep NamedTuple returns working
- Make the payload walker fail closed on unknown shapes
- Stop re-authenticating recovered triggers; walk dataclasses
- Rewrap recovered triggers so they rebuild as trigger rows
- Carry display triggers across the stale-reminder drop
- Drop stale tokenized XML reminders instead of escaping them
- Authenticate reminder blocks properly; cover image turns
- Render the project's context path, not the chat's cwd
- Sanitize user prompts restored from history
- Remove the core-memory snapshot rather than fall back to it
- Bound the core-memory cache with an LRU
- Close steer, mapping-key and deep-nesting bypasses
- Key the core-memory cache on resolver paths, never cache failures
- Sanitize structured tool results and all tag spellings
- Resolve core memory per request instead of per agent build
- Make system-reminder boundaries unforgeable
- Never let the prefill probe shorten a wait
- Stop killing long-context turns on a 45s first-event timeout
- Update aria-label for accessibility and adjust sheen colors
- Simplify summary label logic for manual mode
- Stop the permission badge from jumping on expand
- Stop a rejected spawn from rendering as done
- Bound the tool row, rebalance the card, explain a queued redirect
- Keep sent redirects, and stop clipping long rows
- Handle replayed tool args and start-less reasoning
- Stop discarding a stopped turn's work
- Let a blocking card find its child, and land the stop notice
- Write the stopped-agent notice where it survives
- Keep the stop notice through the post-stop reload
- Scope tool windows per call, keep injections safe
- Stop timing out agents that are working
- Implement activity chunking and normalization logic
- Report the context window live and honestly
- Propagate the parent's permission grants to sub-agents
- Make the host path boundary advisory instead of a veto
- Measure the reader's place across the turn, not the row
- Stop the edge fade swallowing the first and last ticks
- Reach the first and last ticks, and wheel the whole rail
- Light the last tick when the reader reaches the end
- Place the reader by the message on screen, not by scrollTop
- Resolve granted paths consistently in sandbox mode too
- Make the 409 recovery authoritative, foreground-safe and localized
- Honour the chat's working directory in every file tool
- Reattach to the live stream when a send is rejected as busy
- Stop hover-tinted rows re-rasterising their text
- Point the collapsed chevron right
- Render the result as markdown, give the panel an identity
- Let the Agents tab open from transcript history
- Settle the active list on stored state, keep timeouts pollable
- Recover task ids from persisted results, share one status poll
- Keep the rail mounted while an approval is pending
- Run the sweep at 0.72s
- Let the redact blanket the word instead of passing over it
- Give the redact and the sweep a beat each
- Make the thinking bar and the gap one movement
- Let the thinking bar travel instead of blanketing the word
- Let one element carry the thinking state
- Localize the reasoning rail labels
- Make the forced flush wait for a write already in flight
- Don't charge the wait between chunks to the reveal clock

## [v0.11.0] - 2026-08-27

<!-- highlights -->
Your editor can now drive the agent that lives on your machine. `suzent acp`
serves the local geist over ACP to Zed, enoxian, or anything else that speaks
the protocol - and it is a translator, not a second agent. Every turn goes
through your own running backend, so an ACP session is a real chat: it appears
in the desktop UI, shares the same memory, skills, model config and permission
rules, and one process stays the owner of the database. The client's working
directory is bound to the session, so edits land on your real files and the
editor's change tracking sees them. Approvals stay a gate you hold - a
suspended call becomes a permission request built from the backend's own
decision contract, so "always allow" persists exactly the rule its label
promised.

The other half of the release is Suzent knowing where it stands. It now
discovers a repository's own context files and skills and shows you the
effective set it is actually using - what is in play is something you can
read, not something you infer.

Startup stopped asking permission to be slow. The CLI went from ~660ms to
~155ms: the update check no longer blocks on the network (up to 2s of it, and
all of it on a captive portal) but warms its cache in the background, the tool
catalog is discovered only when something needs it, and asking config for a
port no longer drags in pydantic, the database stack and the whole agent
runtime. An import guard now fails the build if that creeps back. `suzent
--version` exists and names the commit, as does the About tab - so a dev build
says so plainly.
<!-- /highlights -->

### 🚀 Added
- Show effective repository context
- Discover repository context and skills
- Show commit and dev build in the About tab
- Identify the commit in `suzent --version`
- Add `suzent --version`
- Serve Suzent as an ACP agent (#126)

### ⚡ Changed
- Share fixed icon buttons (#138)
- Import a port without importing pydantic
- Stop blocking startup on the update check
- Keep the HTTP route layer out of process-state imports
- Resolve package re-exports on demand
- Discover the tool catalog lazily
- Seo: make llms-full.txt actually full, and fix its links
- Seo: build the sovereignty content cluster
- Seo: bind "sovereign AI agent" to the Suzent entity

### 🐛 Fixed
- Update enoxian registration instructions for suzent agent
- Address repository context review feedback (#139)
- Compact repository context sidebar (#137)
- Handle the renamed REASONING_* events
- Address review on the startup-perf changes
- Keep `--version` to the one line it advertises
- Stop a version-file clash breaking the release refresh
- Read the real AG-UI field names for tool call events (#127)
- Stop refresh-release failing on the push that merges a release

## [v0.10.0] - 2026-08-25

<!-- highlights -->
Memory is most of this release. Claims now carry a confirmation count and an
expiry, duplicate facts retire instead of piling up, and a page is dated from
when it was written rather than from the last time the indexer ran - so what
Suzent remembers about you ages the way it should. The memory tab was rebuilt
around actually reading it.

Releasing changed shape too: a release PR now stays open against main and
derives its own version from commit history, so shipping is a merge rather than
a decision about numbers.

Also worth knowing: file diffs no longer hang at "Loading viewer", streaming
replies render correctly again, and selecting text in a chat survives the next
token arriving.
<!-- /highlights -->

### 🚀 Added
- Keep hand-written release highlights across changelog refreshes
- Keep a release PR open instead of triggering one
- Derive the version bump from commit history
- Render memory content as markdown
- Make the archival list readable by kind, not by source
- Rank a claim the user verified above every other signal
- Legacy-row retirement script, export before delete
- Recognise a restatement on the write path, and queue stale claims
- Dry-run harness for the dream, and read the status the vault writes
- Rank claims on the lifecycle the dream records
- Give personal claims a confirmation count and an expiry
- Retire duplicate log facts instead of ignoring them
- Show the extractor what memory already holds
- Clarify role fallbacks and compact forms

### ⚡ Changed
- Diff daily logs into the index instead of re-embedding them
- Make the memory tab worth reading
- Clarify final response delivery and SocialMessageTool usage
- Compact the skills library into a filterable list
- Unify button interactions
- Extract the settings navigation into its own component

### 🐛 Fixed
- Repair how a streaming turn renders
- Self-host Monaco so file diffs stop hanging at "Loading viewer"
- Squeeze the chat before evicting a sidebar
- Stop a chat's own tasks from popping the sidebar open on switch
- Date a page from its birth time, not the dream's last rewrite
- Date indexed rows from their source, not from the index run
- Close five ways a fact could still be lost
- Resolve the vault the app actually uses, not the configured default
- Queue personal pages that never got an expiry
- Stop MEMORY.md from clobbering its own writers
- Key indexer state portably instead of by absolute path
- Persist the dream's retry counter across restarts
- Stop message re-renders from wiping text selection
- Order and filter archival memories server-side
- Refresh the model lists after saving provider models

## [v0.9.1] - 2026-08-22

### 🚀 Added
- Add InformationPopover component and integrate it into StatusBar, ChatMinimap, and CitationBadge
- Make tool labels agree on tense
- Describe tool calls by what they actually did
- Update README and add SECURITY.md for improved documentation and vulnerability reporting
- Link vendor install docs instead of guessing a command
- Sign ACP turns with the agent that produced them
- Give each ACP agent its own session count
- Rebuild the built-in agent registry

### ⚡ Changed
- Refine project sidebar styling and selection states
- Render subagent results as system reminders
- Coalesce unanswered cron wake messages
- Improve sidebar session states
- Improve chat titles and status bar
- Fix citation transport across agents and social channels

### 🐛 Fixed
- Update background service messages for clarity
- Let a finished answer outrank a dropped stream
- Report why a run stopped, in one shared vocabulary
- Scope allowlist authorization per platform, brand icons
- Use the sandbox project dir instead of the backend launch dir
- Correct the install and login commands on built-in agents
- Parse Windows npx paths cross-platform
- Keep service settings responsive
- Stop the SearXNG healthcheck from querying DuckDuckGo
- Put a chat back on its runtime when the handshake fails
- Keep chats on the retired codex-acp id working
- Keep the CLI bridge from deadlocking or losing the reply
- Don't block the composer while an ACP agent boots
- Keep uninstalled ACP agents out of the engine picker
- Stop duplicating the user's message and title ACP chats
- Fall back to a fresh session when session/load fails
- Launch npx agents on Windows and explain agent exits
- Clear a previous attempt's failure banner on a new update
- Force-update release tags and surface real update errors
- Enhance release guide with detailed versioning and asset handling instructions
- Restructure ACP agents tab layout

## [v0.9.0] - 2026-08-21

### 🚀 Added
- Three-state theme toggle — light, dark, auto
- Mesh tab, device invoke/trigger, settings reorg
- Browser node page and non-Suzent node example
- Implement A2A protocol server and client
- Add ACP agent runtime and desktop sessions

### ⚡ Changed
- Revert "chore: bump version to 0.9.0"
- Fold the ACP runtime choice into the model picker
- Simplify ACP and MCP settings UI
- Fix ChatGPT subscription tool search

### 🐛 Fixed
- Polish ACP agents settings tab
- Steer routing, file context, and logger for ACP chats
- Report agent errors, recover stale sessions, fix runtime labelling
- Clean up landing page nav — fewer words, tighter layout
- Eliminate console window flash on Windows service startup
- Show the real agent name when launching ACP from settings
- Replace native selects with BrutalSelect in invoke panel and transcript
- Restore send, stop, and permission controls to the chat input
- Correct protocol handshake, lifecycle leaks, and relay permissions
- Keep ACP follow-up turns on external runtime

## [v0.8.1] - 2026-08-18

### 🐛 Fixed
- Hide Windows service autostart terminal (#109)

## [v0.8.0] - 2026-08-18

### 🚀 Added
- Add an opt-in, current-user Background Service for Windows, macOS, and Linux
- Add a dedicated Service settings tab with live health, memory, restart, and log controls
- Persist automation notifications while the desktop app is closed
- Add service diagnostics, readiness probes, process identity checks, and resource watchdogs

### ⚡ Changed
- Let the desktop app attach to an existing Service instead of launching a duplicate backend
- Make desktop shutdown, updates, rollbacks, and uninstall service-aware and graceful
- Bound streaming queues, pending approvals, background process metadata, and captured command output
- Defer memory subsystem initialization until first use to reduce idle Service memory usage

### 🐛 Fixed
- Prevent stale runtime locks and recycled process IDs from being treated as a healthy Service
- Clean up browser sessions, host processes, schedulers, channels, and memory on controlled shutdown

## [v0.7.13] - 2026-08-17

### 🐛 Fixed
- Make device mesh reliably reachable

## [v0.7.12] - 2026-08-16

### 🚀 Added
- Introduce OKF-inspired profile and update schema references

### ⚡ Changed
- Refactor social messaging guidelines and add platform-specific references
- Improve social sessions and WeChat feedback
- Add durable cross-device agent messaging (#102)
- Add durable cross-session agent tools (#101)

### 🐛 Fixed
- Update vulnerable frontend and website dependencies

## [v0.7.11] - 2026-08-09

### 🚀 Added
- Support secure peer file attachments (#99)
- Improve LAN/Tailscale discovery and stable mesh binding (#99)
- Enhance backend commit retrieval without subprocess calls

## [v0.7.10] - 2026-08-05

### 🐛 Fixed
- Polish installer window interactions (#97)

## [v0.7.9] - 2026-08-03

### 🐛 Fixed
- Stabilize updater progress and headless fallback (#95)

## [v0.7.8] - 2026-08-03

### 🚀 Added
- Add transactional standalone updates (#91)
- Add guided installer and updater experience with recoverable progress and per-step timing (#93)

### 🐛 Fixed
- Retry backend identity after refresh (#90)

## [v0.7.7] - 2026-08-03

### 🐛 Fixed
- Always detach Windows self-updates (#88)

## [v0.7.6] - 2026-08-03

### 🐛 Fixed
- Recover backend state after WebView refresh (#87)
- Tolerate slow desktop backend startup (#85)

## [v0.7.5] - 2026-08-03

### 🐛 Fixed
- Make Windows startup and updates resilient (#83)

## [v0.7.4] - 2026-08-02

### 🚀 Added
- Add fileChipTone prop to ClickableContent for customizable styling

### 🐛 Fixed
- Prevent desktop startup from hanging (#81)
- Correct localized concept links

## [v0.7.3] - 2026-08-01

### 🐛 Fixed
- Pin fresh installs and stable updates to matching backend/UI releases, make update rollback recoverable, reject incompatible production builds, and keep `start --dev`/`serve` tolerant of normal development commit changes.

### ⚡ Changed
- Add activity tracking features and localization for token activity display
- Add build_cron_reminder function and corresponding tests for cron-triggered prompts
- Organize selectable tools into capabilities (#79)
- Update button behavior in ChatList to initiate new chat when organization is 'list'
- Add user-facing notice for attachment processing errors and improve timeout guidance in BashTool
- Add file preview functionality and update translations
- Update doc
- Refactor permission decision display to use details element for improved UX
- Improve shell timeout diagnostics (#73)
- Accelerate grep search with ripgrep (#76)
- Add safe conversation forking (#75)
- Refactor chat minimap dimensions and marker widths for improved layout
- Add conflict-safe file undo (#74)
- Stabilize LanceDB store test cleanup
- Stabilize task registry rejection tests
- Improve provider bootstrap model defaults (#72)

## [v0.7.2] - 2026-07-28

### 🚀 Added
- **Desktop Version and Updates**: Added an About page with frontend and backend versions, corrected logo rendering, and made update checks non-blocking.
- **Permission Modes**: Added a simplified Full Access mode and clearer explanations of tool permission decisions.
- **Desktop UX**: Refined the new-chat page, loading screen, model selection, folder context picker, and related localized text.
- **Automation Configuration**: Added English and Chinese labels for automation and organization settings.

### ⚡ Changed
- **Pydantic AI v2.18**: Migrated agents, native tool search, streaming events, usage reporting, OpenAI models, ChatGPT subscription proxying, and message-history repair to the v2 APIs.
- **Model Capabilities**: Automated provider capability updates while keeping synchronization worktrees isolated from local development changes.
- **GitHub Sync**: Simplified synchronization around portable files.
- **Product Narrative**: Refined the sovereign-agent positioning across the website.
- **Release Process**: Added automated Release PR preparation, stale-PR refresh, pre-tag freshness checks, version consistency checks, draft builds, and publish-after-success behavior.

### 🐛 Fixed
- **Command Permissions**: Matched normalized command prefixes consistently.
- **Local Services**: Improved loopback URL recognition when opening local services.
- **Scheduled Jobs**: Improved active cron-job error handling and API responses.
- **Release Notes**: Prevented prior-release changes from being repeated when a version tag and the main release commit have diverged.

## [v0.7.1] - 2026-07-22

### 🚀 Added
- **Secure Peer Mesh**: Added node auth, LAN discovery, durable device tokens, control grants, peer/device management, and agent-to-agent triggering.
- **WeChat Channel**: Added WeChat social messaging support.
- **Peer Camera Downloads**: Peer `camera.snap` invokes now return downloadable file references and stream through the controller proxy instead of exposing remote-local paths.
- **ChatGPT Subscription Provider**: Added ChatGPT subscription fetching support.
- **File Mentions**: Improved host-path and virtual-path handling for file mentions.
- **Permission Controls**: Added command-prefix permission support and persisted default permission modes.
- **Encrypted Sync UX**: Expanded the sync vault with per-key opt-in, provenance, inventory, grouped provider keys, and clearer pull/push/sync states.

### ⚡ Changed
- **Model Providers**: Refreshed model provider capability lists.
- **Setup Flow**: Added China setup mirrors and refined Cargo install prompts.
- **Runtime**: Reused already-running Suzent servers from the CLI and improved shell/streaming cleanup behavior.
- **Memory & Context**: Added real-time compression token updates and improved compact/decomposition behavior.

### 🐛 Fixed
- **Social Permissions**: Fixed approval persistence and permission handling for social interactions.
- **UI Startup**: Fixed opening the UI when a proxy is enabled.
- **Files**: Fixed file clicking, file viewer refresh issues, and file button rendering.
- **Sync**: Fixed secret injection, profile self-healing, stale config writes during tests, machine-local sync exclusions, and recovery-word confirmation.
- **Nodes**: Fixed node-host secret loading and reduced peer outbound status polling cost.
- **Server**: Bounded subagent and background-turn registries, and added a stop command.
- **Scheduler**: Improved active cron job error handling.
- **Compact**: Fixed manual compact permission handling and token lookup logic.

## [v0.7.0] - 2026-06-29

### 🚀 Added
- **Session Search**: New `session_search` tool backed by FTS5 full-text chat search across sessions.
- **Goal Mode**: Persistent, self-continuing objectives that let an agent resume work toward a long-running goal.
- **Permission Engine**: Unified permission handling with a backend-owned approval engine, fixing silent unwanted tool rejections.
- **MCP & Skill CLI**: Added MCP and skill CLI command groups, plus `skill-creator` and `skill-installer` skills.
- **MCP Server Management**: Added connection testing for MCP servers and support for editing MCP tools.
- **Dreaming Agent**: Surfaced the dreaming/memory agent in the main Memory tab with status UX, a lint phase, and run summaries; it no longer redoes work on restart.
- **Minimap**: Added a chat minimap with configurable interval.
- **Inline Citations**: Added inline citation badges and an improved citation panel, with broader file-link support.
- **Model Signatures**: Added a model signature visual to each assistant message.
- **Source Persistence**: Implemented backend source persistence and lossless backend message restoration.
- **`suzent start --dev`**: Added a development start mode with development-mode detection.
- **Skill Inspection**: Skills view now lets you inspect each skill's main body.

### ⚡ Changed
- **Simplified Frontend**: Removed the standalone config tab and improved overall layout, chatbox consistency, and status bar logic.
- **Faster Memory Stats**: Sped up memory statistics computation.
- **Faster Grep**: Significantly reduced search time for the grep tool.
- **Deprecated Models**: Automatically remove deprecated models and refreshed provider model configs.
- **System Reminders**: Reworked system-reminder usage and visuals.
- **Refactors**: DRY'd the brutal button and refactored settings UI; numerous UI polish passes (retry logic, web search/input blocks, file views, activity rail).

### 🐛 Fixed
- **Streaming**: Fixed a streaming repeat issue and an unexpected tool timeout that could terminate the whole process.
- **Permissions**: Removed permission redundancy and fixed silent unwanted tool rejections in frontend approval.
- **Subagents**: Fixed incorrect subagent status display.
- **File Upload**: Resolved a file-upload name collision and chat input visual issues.
- **Persistence**: Kept the sidebar message summary consistent across rollbacks; fixed file-tab auto-resetting and notebook path resets.
- **Cron**: Stopped the last error of a cron job from persisting.
- **Host Mode**: Fixed path leakage in host mode.
- **Memory**: Fixed memory search.
- **Updates**: Fixed update button logic and update-failure handling; patched an update-script race condition.
- **Dream Runner**: Fixed an encoding issue in the dream runner.

## [v0.6.6] - 2026-06-08

### 🐛 Fixed
- **Standalone Installer UX**: Reworked the custom installer with a fixed-size setup window, native folder browsing, responsive stage execution, in-app detailed logs, and launch/exit completion actions.
- **Windows Shortcuts**: Create shortcuts using Windows known folders so Desktop and Start Menu links work with redirected locations such as OneDrive Desktop.
- **Installer Release Asset**: Updated the standalone installer package version so release assets report `v0.6.6`.

## [v0.6.5] - 2026-06-07

### 🚀 Added
- **Standalone Desktop Installer**: Added a dedicated Tauri installer app that provides a custom setup UI while reusing the existing staged install engine.
- **Installer Release Assets**: Release builds now publish `suzent-installer-*` assets alongside the main desktop binaries, so users can install Suzent through the dedicated bootstrap app.

### 🐛 Fixed
- **Installer Packaging Model**: Removed the main app's bundled-helper assumption and now directs uninstalled users to the standalone Suzent Installer.
- **i18n Provider Placement**: Moved `I18nProvider` above the app tree so loading, bootstrap, and error states can safely use localized components.

## [v0.6.4] - 2026-06-07

### 🚀 Added
- **Desktop Installer Bootstrap**: Added a first-run desktop setup flow backed by a headless Rust installer helper for cloning Suzent, syncing dependencies, installing Playwright, and creating shortcuts.
- **Installer Packaging**: Bundled the installer helper as a Tauri resource and added a bootstrap completion marker so partial virtualenvs do not skip setup.
- **Add cost dashboard (Usage tab) to Settings**
- **Update compact order to pre-chat**
- **Mid-run checkpoint after each completed tool batch**
- **Sync desktop streaming with backend persistence across refreshes**
- **Integrate BrutalSegmentedTabs for improved tab navigation in MemoryView**
- **Replace PlanningTool with project-scoped Goal & Task management (#44)**
- **Enhance chat activity timeline with new components and styles**

### 🐛 Fixed
- **Windows Installer Launch**: Embedded an `asInvoker` manifest so Windows can launch the installer helper from the main app without UAC elevation errors.
- **Custom Install Updates**: Desktop update checks and restart scripts now use the saved install workspace instead of the app bundle/default directory.
- **Toolcall bug**
- **Address cr issues**
- **Update chat refresh recovery**
- **Update provider logos and improve label display in ProvidersTab**

## [v0.6.3] - 2026-05-26

### 🚀 Added
- **Background Turn Locking**: Improved wakeup handling across chat streams to prevent concurrent turn conflicts.
- **AgentTool**: Renamed SpawnSubagentTool to AgentTool for consistency across the codebase.
- **New Models**: Added Gemini, OpenRouter, Xiaomi MiMo, and multi-model subagent council support.
- **Codex Login Bridge**: Session bridge for Codex login flow (#23).
- **Chat File Mentions**: Files can now be mentioned and linked directly in chat (#22).
- **Interactive Logo**: New animated Suzent logo component replaces static SVG in Sidebar and AppInner.
- **FileDiffViewer**: New component for visualizing file edits inline in tool call blocks, with Monaco editor themes and preview configuration.
- **Tool Renderers**: `BashCommandRenderer`, `BashOutputRenderer`, and `WebSearchRenderer` for richer tool output display.
- **ToolSearchTool**: Agent-activated deferred toolset for dynamic tool discovery.
- **Homepage Revamp**: New layout, textures, theme toggle, locale switch, and interactive logo.

### ⚡ Changed
- **Startup Performance**: Lazy-import `litellm`, `lancedb`, `crawl4ai`, and `ChatProcessor` — cold-start import time reduced from ~4.3s to ~1.1s.
- **AG-UI Message Structure**: Enhanced rendering with AG-UI parts for stable historical replay and real-time streaming display.
- **Context Usage Tracking**: Tracked in the chat model, surfaced via API and status bar, persisted in the database.
- **Display Text Truncation**: Long text in chat components and DB queries is now truncated for performance.
- **Skills Sync**: Deferred `sync_managed_skills_dirs()` to first use instead of config import time.

### 🐛 Fixed
- **Tool Approval Policy**: `stripDenyApprovalPolicies` now correctly filters `always_deny` entries from approval state.
- **Chat Renaming**: Added rename functionality with UI support and localization.
- **Social Channel Tool Approval**: Fixed surface parameter threading through `CommandContext`.
- **Compact Command**: Fixed `TypeError` by using `dispatch` instead of direct call (#27).
- **IME Composition**: Enter keypress now correctly ignored while IME composition is active (#28).
- **Cursor Position**: Fixed cursor position regression in `ChatInputPanel`.
- **Search File Mentions**: Fixed virtual path handling in `search_file_mentions`.
- **A2UI Validation**: New surface ID aliases and validation, with tests.

## [v0.6.2] - 2026-05-05

### 🚀 Added
- **Model Roles**: New "Model Roles" tab in Settings lets you assign specific models to each role — Primary, Cheap, Vision, Embedding, Image Generation, and TTS — with a searchable dropdown populated from your enabled providers.
- **`/model` Slash Command**: View or change the active model directly from social channels (Telegram, etc.) or the CLI. `/model` shows the current model, `/model ls` lists all enabled models, `/model <id>` switches immediately. Telegram shows an interactive button keyboard for quick selection.
- **Chat Unread State**: Chat list now tracks read/unread status — chats with new messages are visually marked until you open them.
- **ZhipuAI Provider**: Added ZhipuAI as a supported capability provider with model definitions.
- **New OpenAI Models**: Updated OpenAI capabilities configuration with the latest available models.
- **User Home Data Directory**: SUZENT now stores user data in `~/.suzent` by default, with `SUZENT_DATA_DIR` available for custom locations.
- **Data Import, Export, and Sync**: Added snapshot export/import APIs, CLI commands, and a Settings > Data tab. Snapshot sync supports pushing timestamped archives to a shared folder and pulling the latest snapshot back.
- **User Skills Directory**: User-installed skills can live under `~/.suzent/skills`, layered above bundled repository skills.

### ⚡ Changed
- **Providers Settings UX**: Improved layout and interaction for API key and provider configuration in Settings.
- **AG-UI Message Structure**: Enhanced message rendering with AG-UI parts for improved real-time streaming display and stable historical replay. Tool call blocks now show formatted arguments and improved markdown styling.
- **Streaming Indicator**: Blinking indicator in assistant messages now correctly reflects active streaming state.
- **Context Usage Tracking**: Context usage is now tracked in the chat model and surfaced via API responses and the status bar. Persisted in the database for accurate per-chat display.
- **Display Text Truncation**: Long display text in chat components and database queries is now truncated for improved performance and readability.
- **Social Dependencies**: `suzent upgrade` and setup scripts now sync the `zstandard` compression dependency required by social channel features.
- **Desktop Runtime Paths**: Desktop runtime files such as `server.port` and backend logs now live under `~/.suzent/runtime`, so source checkouts stay clean.
- **Configuration Layers**: User config and permission overrides can be stored under `~/.suzent/config`, while repository config remains the default/template layer.
- **Social Channel Dependencies**: Setup scripts and `suzent upgrade` now sync the `social` extra by default so Telegram, Slack, Discord, and Feishu integrations are available for normal user installs.

### 🐛 Fixed
- **Plan Tab Auto-close**: Right sidebar now automatically closes the Plan tab when an invalid or missing plan is detected, preventing a stuck empty panel.
- **Desktop Binary Compatibility**: Avoid launching stale local UI binaries when backend/Tauri startup files have changed in the source checkout.
- **Windows Data Export**: Export now skips inaccessible symlink-like files instead of failing with Windows `WinError 1920`.
- **Secret Export Safety**: Default portable exports scrub encrypted API-key rows from `chats.db` and continue excluding `.secret_key`; local pre-import backups preserve secrets inside excluded backup storage.
- **Import Error Handling**: Invalid or missing import archives now return structured 400/404 responses instead of uncaught 500 errors.

## [v0.6.1]

### 🚀 Added
- **Chat Unread State**: Chat list now tracks read/unread status — chats with new messages are visually marked until you open them.
- **Dashscope Provider**: Added Dashscope provider configuration.
- **Custom Volume Metadata Cache**: Volume metadata is now cached on settings save for faster context injection.

### ⚡ Changed
- **Provider Registry**: Enhanced provider registry management and model retrieval logic.
- **Model Cost Estimation**: Added cost estimation to `ModelCapabilities` and updated model selection UX.
- **Desktop Startup Flow**: Improved prebuilt desktop startup sequence and backend health checks.

### 🐛 Fixed
- **Tool Approval in Social Channels**: Fixed permission rule logic for tool approvals sent via Telegram and other social channels. Bash command approvals now show the command preview and offer "Always Allow `<command>...`" as a session-level rule. Non-bash tool approvals correctly surface the tool description.
- **Social "Remember" Approval**: The "remember" decision for approved tools is now correctly forwarded through the approval pipeline so the session-level rule actually takes effect.
- **Chat Message Count**: Fixed incorrect message count in the chat list.
- **Redundant Unread Badges**: Cleaned up duplicate unread indicators in the chat list.
- **Auto-title Crash**: Fixed a crash when the auto-title generator returned no result.
- **Desktop Backend Startup Reliability**: Fixed reliability issues with desktop backend startup.
- **Agent Startup Hangs**: Prevented agent startup hangs caused by prompt probing.

## [v0.6.2] - 2026-05-05

### 🚀 Added
- **User Home Data Directory**: SUZENT now stores user data in `~/.suzent` by default, with `SUZENT_DATA_DIR` available for custom locations.
- **Data Import, Export, and Sync**: Added snapshot export/import APIs, CLI commands, and a Settings > Data tab. Snapshot sync supports pushing timestamped archives to a shared folder and pulling the latest snapshot back.
- **User Skills Directory**: User-installed skills can live under `~/.suzent/skills`, layered above bundled repository skills.

### ⚡ Changed
- **Desktop Runtime Paths**: Desktop runtime files such as `server.port` and backend logs now live under `~/.suzent/runtime`, so source checkouts stay clean.
- **Configuration Layers**: User config and permission overrides can be stored under `~/.suzent/config`, while repository config remains the default/template layer.
- **Social Channel Dependencies**: Setup scripts and `suzent upgrade` now sync the `social` extra by default so Telegram, Slack, Discord, and Feishu integrations are available for normal user installs.

### 🐛 Fixed
- **Desktop Binary Compatibility**: Avoid launching stale local UI binaries when backend/Tauri startup files have changed in the source checkout.
- **Windows Data Export**: Export now skips inaccessible symlink-like files instead of failing with Windows `WinError 1920`.
- **Secret Export Safety**: Default portable exports scrub encrypted API-key rows from `chats.db` and continue excluding `.secret_key`; local pre-import backups preserve secrets inside excluded backup storage.
- **Import Error Handling**: Invalid or missing import archives now return structured 400/404 responses instead of uncaught 500 errors.

## [v0.6.0] - 2026-04-23

### ⚡ Changed
- **Distribution**: Remove Tauri installer packaging entirely. SUZENT is now distributed as a source checkout — users install via a one-line setup script (`setup.sh` / `setup.ps1`) that clones the repo, installs uv + Node, syncs dependencies, and writes a `suzent` CLI shim. No compiled binaries, no `.msi`/`.dmg`/`.AppImage`, no bundled Python environment.
- **Setup Scripts**: Rewrite `setup.sh` and `setup.ps1` with full install + update flows: OS detection, auto-install of uv (and Node via nvm/winget), git stash-before-pull on update, `SUZENT_DIR` / `SUZENT_BRANCH` env overrides, and `SUZENT_SKIP_PLAYWRIGHT=1` escape hatch.
- **CLI**: Add `suzent ui` command to launch only the Tauri frontend (assumes backend already running, accepts `--port`). `suzent start` now starts backend + frontend together and cleanly stops the backend when the frontend exits. `suzent serve` remains the headless backend-only mode.
- **Configuration**: Centralize default port/host as `DEFAULT_PORT` / `DEFAULT_HOST` constants in `suzent.config`, driven by `SUZENT_PORT` / `SUZENT_HOST` env vars. Removes all hardcoded `25314` occurrences across CLI, client, server, and node host.
- **CI**: Replace 90-minute 4-platform Tauri build matrix with a lightweight CI that runs lint + tests on every push and creates a GitHub Release (with install instructions) on version tags.
- **Tauri Dev Mode**: `npm run dev` / `suzent ui` no longer launches the Python backend — connect to a separately-running `suzent serve` instance. Port is auto-discovered from `data/server.port` written at startup.

### 🐛 Fixed
- **Starlette 1.0 Compatibility**: Replace deprecated `on_startup`/`on_shutdown` kwargs with the standard `lifespan` async context manager.
- **Telegram Duplicate Polling**: Add `_running` guard in `TelegramChannel.connect()` and `drop_pending_updates=True` on `start_polling()` to prevent `Conflict: terminated by other getUpdates request` on server restart.
- **Startup Re-entrance**: Guard `startup()` social-brain initialization against double-invocation.

## [v0.5.0] - 2026-04-22

### ⚡ Changed
- **Desktop Build**: Switch to prebuilt Python environment — all dependencies are now installed at build time instead of first launch. The app starts instantly with no network access or venv creation on the user's machine.

### 🚀 Added
- **Retry**: Re-run the last user message from scratch. Click the retry icon next to the copy button on any assistant response, or send `/retry` in any social channel. Before each turn the agent state, display messages, sandbox `/persistence` directory, and all custom-volume host directories are snapshotted; on retry everything is restored and the original message is replayed. `/shared` is intentionally excluded from rollback because it is shared across all chats.
- **Two-Phase Chat Persistence**: State is now saved in two stages — a quick snapshot immediately after streaming ends (so fast-follow turns always have full history), followed by a background job that handles transcript writing, memory extraction, context compression, and final persistence. Each step is tracked individually, and failed jobs are automatically retried up to 3 times.
- **Sub-agent Runtime**: Add `spawn_subagent` tool with support for `run_in_background` (async vs blocking execution) and optional `cwd` override for per-task working directory control.
- **Sub-agent Backend APIs**: Add sub-agent management endpoints:
  - `GET /subagents/active`
  - `GET /subagents/stream`
  - `GET /subagents`
  - `GET /subagents/{task_id}`
  - `POST /subagents/{task_id}/stop`
- **Background Event Bus**: Add `GET /events/stream` SSE multiplexer that streams all background events (heartbeat, scheduler, social, sub-agents) over one persistent connection.
- **Sub-agent Frontend UI**: Add dedicated sub-agent components and hooks (`SubAgentCallBlock`, `SubAgentList`, `SubAgentView`, `useEventBus`, `useSubAgentStatus`) for real-time task status, detail view, and stop actions.
- **Social Session Slash Commands**: Add `/sess` command group (`ls`, `switch`, `new`, `info`) for managing active social sessions.
- **Web Search Rich Output Renderer**: Add `WebSearchRenderer` for structured web-search result cards in tool output.
- **Web Activity Sidebar**: Add web activity views and hooks (`WebActivitiesView`, `WebPageReaderView`, `WebSearchSidebarView`, `useWebHistory`) to surface browsing/search context in the right sidebar.
- **Context Usage Tracking**: Add context usage store and status bar display to show prompt/context consumption in real time.
- **Tool Icon System**: Add dynamic tool icon utilities/components (`toolIcon`, `toolGroupIcon`) with contract/smoke tests for UI rendering behavior.
- **Shell Tool Package**: Add `tools/shell` package with shared host process registry for background process lifecycle management.
- **Prompt Architecture Tests**: Add dedicated tests for prompt architecture and tool cleanup contracts.

### ⚡ Changed
- **Parent Wakeup Flow**: Background sub-agent completion can now trigger an automatic parent wakeup turn, so the parent agent can continue without waiting for new user input.
- **Streaming Infrastructure**: Refactor stream registry to support active stream queue lookup and event-bus fan-out from background stream queues.
- **Assistant Tool Output UX**: `spawn_subagent` tool calls now render as dedicated interactive blocks instead of generic tool pills, with stronger status propagation in chat and sidebar.
- **Web Search Tool Contract**: `websearch` now returns structured `ToolResult` payloads (JSON envelope with normalized result items) instead of mixed plain-text-only responses.
- **Bash Tool Execution Context**: `BashTool` now supports dependency-provided `cwd` overrides for sub-agent scoped execution.
- **Tool Return Contract Cleanup**: Refactor tools toward structured `ToolResult` responses and improve tool metadata consistency across prompt/runtime pipelines.
- **Prompt Resolution and Guidance**: Refine instruction handling, dynamic context registration, and tool/session guidance; improve shell-type detection and output efficiency hints in prompts.
- **Filesystem Tool Reliability**: Improve `edit_file`, `glob`, `grep`, `path_resolver`, `read_file`, and `write_file` behaviors, including better no-match hints, large-file scan caps, path normalization, and stale-write handling.
- **Shell Tool Organization**: Move shell execution tools into `tools/shell` and route process execution through a centralized host process registry.
- **Chat and Sidebar UX**: Update chat/right-sidebar/canvas/sub-agent UI state handling and styles for clearer tool-call and sub-agent rendering.
- **Bash Tool Permission**: Optimize bash tool permission level.
- **Tool Approval Enhancement**: Expanded tool approval system with global "remember" scope, per-tool permission policies for `BashTool`, and utility to collect unprocessed tool call IDs. `bash_execute` is skipped for remember semantics to avoid double-approval.

### 🐛 Fixed
- **File-Level Retry Snapshots**: Replace full directory `copytree` with per-file backups for retry checkpoints. `edit_file` and `write_file` now back up each file before the first write per turn (`{sha256(path)[:16]}@v1` under `sandbox/file-history/{chat_id}/`); a snapshot is finalised after each turn and stored in the DB checkpoint. On `/retry` only the actually-modified files are restored (or deleted if newly created), instead of re-copying entire session and volume directories. Turns with no file edits produce zero disk I/O.
- **npm Install on Start**: `suzent start` now re-runs `npm install` in `frontend/` and `src-tauri/` when `package.json` is newer than `node_modules/`, fixing "failed to resolve import" errors for users who run `suzent upgrade` and then `suzent start` after a release that adds new npm dependencies.
- **Web Search Rendering Compatibility**: Frontend parsing now handles both new `ToolResult` envelopes and legacy markdown output for search results.
- **Parent Wakeup Persistence Race**: Add synchronization around wakeup post-processing to reduce message persistence races in parent chat updates.
- **Edit File Replace Robustness**: Improve string replacement matching in `EditFileTool` (line-number prefix handling, whitespace/quote normalization) to reduce false mismatches.
- **Concurrent File Edit Conflicts**: Refine stale write detection and error messaging for concurrent edits to improve retry behavior and diagnostics.
- **Sidebar Toggle Stability**: Fix right sidebar toggle behavior regression in chat UI.

## [v0.4.1]

### 🚀 Added
- **Slash Command System**: Introduce slash command system registered to desktop app and telegram.
- **Canvas (A2UI)**: Agents can render interactive UI surfaces in the sidebar canvas panel or inline in chat using the `render_ui` tool.
  - Component types: `card`, `stack`, `columns`, `text`, `badge`, `button`, `table`, `form`, `list`, `progress`, `divider`.
  - Canvas tab auto-opens when a surface is rendered; supports multiple named surfaces with a tab strip.
  - Button clicks and form submits are sent back to the agent as structured messages, enabling interactive workflows.
  - Surfaces persist across the session; re-rendering with the same `surface_id` upserts in place.
  - Fullscreen mode, drag-to-resize sidebar, and markdown rendering in text/list/table cells.
  - New `canvas` skill (`skill_execute("canvas")`) provides the agent with full component reference and examples.
- **`ask_question` tool**: Dedicated tool for collecting user input that blocks the agent until the user responds, then returns answers as structured data.
  - Single question with options renders as an inline button list; multiple questions or multi-select render as a paged form (one question per page).
  - Paged form includes Back / Skip / Next navigation; Next is only enabled once the current field has a value.
  - `allow_free_text` adds a "Type something else…" option inline as the last list item.
  - **Form field types**: `select` and `multiselect` fields render as inline option lists instead of dropdowns — no portal positioning issues inside inline surfaces.
  - **Paged form mode**: Forms support `paged: true` to show one question at a time with progress indicator.
  - **Notification Rework**: Move heartbeat badge to the notification bar. Add notification pins.
  - **Auto title**: Auto generation of chat title.
  - **Desktop Single Instance**: Block multiple desktop instances running at the same time.
  - **LLM Wiki**: Update notebook skill based on the ideas from Karpathy's [LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f)

### ⚡ Changed
- **Context Compact System**: Optimize the context compressor. It can be triggered manually or when the estimated tokens beyond a threshold.
- **Sandbox Docker**: Use Docker as the default sandbox.
- **Chat list**: Improve the design of chat list.

### 🐛 Fixed
- **Host Prompt Path Leakage**: Fixed host-mode instruction leakage of sandbox virtual paths (`/mnt/*`, `/shared/*`) across memory and skill contexts.
  - Memory context rendering is now mode-aware and uses host environment paths outside sandbox mode.
  - Skills XML locations now render host-resolvable paths in host mode.
  - SkillTool now adapts loaded skill content to host-safe path variables when sandbox is disabled.


## [v0.4.0]

### 🚀 Added
- **Tool Approval (HITL)**: Sensitive tools now pause and ask for user confirmation before running.
  - Desktop app shows an inline approval dialog during streaming.
  - CLI prints a boxed prompt with `suzent agent approve <id>` / `deny <id>` commands.
  - Social channels receive an alert message; reply `/y` or `/n` to respond.
  - Automated contexts (cron, heartbeat) auto-approve by default.
  - Session-level "remember" option to skip repeated prompts for the same tool.
- **Image Generation**: New tool for generating images via the configured provider.
- **Social Slash Commands**: `/help`, `/y`, `/n` command framework for social channels.
- **Agent Steering**: user can send additional text while the agent is actively streaming to redirect its behavior. 
- **Dark Mode**: Add dark mode to the desktop app.
- **Provider Abstraction**: Add provider abstraction layer for easy provider management.

### ⚡ Changed
- **Pydantic AI Migration**: Agent runtime moved from Smolagents to pydantic-ai, bringing native async streaming, structured tool definitions, and deferred-tool support for HITL.
- **Stream Parser**: Unified SSE parser (`StreamParser`) shared across CLI, social, and internal consumers — replaces per-module parsing logic.
- **Approval Manager**: Centralized `approval_manager` module replaces per-stream approval state, enabling cross-interface resolution (e.g. approve from CLI while streaming in desktop).
- **Heartbeat**: Heartbeat can be enabled per session.

### 🐛 Fixed
- **Image Input**: Fixed image input error.
- **Memory loss when stopped by user**: Fixed memory loss caused by stop.

## [v0.3.0]

### 🚀 Added
- **Automation**: Two independent automation systems for proactive agent execution.
  - **Cron Jobs**: Schedule prompts to run on a cron expression in isolated sessions (`cron-{id}`).
    - Full CRUD via Settings > Automation UI, CLI (`suzent cron`), and REST API.
    - Delivery modes: `announce` (status bar notification) or `none` (silent).
    - Per-job model override; falls back to user preference.
    - Exponential backoff retry with auto-deactivation after 5 consecutive failures.
    - Run history stored in `cron_runs` table — viewable per-job in UI and via `suzent cron history`.
    - Inline edit form in the job list card.
  - **Heartbeat**: Periodic ambient monitoring in a persistent `heartbeat-main` chat.
    - Reads `/shared/HEARTBEAT.md` checklist on each tick (configurable and default 30-minute interval).
    - `HEARTBEAT_OK` sentinel suppresses notifications when nothing needs attention.
    - Checklist editable directly in Settings > Automation or by the agent via file tools.
    - Enable/disable toggle and "Run Now" button in UI; `suzent heartbeat` CLI subcommand group.
- **CLI**: New subcommand groups for automation.
  - `suzent cron list|add|edit|remove|toggle|trigger|history|status`
  - `suzent heartbeat status|enable|disable|run`
- **Skills**: New `automation` skill documenting both systems for agent-driven scheduling.
- **Database**: `cron_jobs` table for job configuration; `cron_runs` table for execution history.
- **Docs**: [Automation guide](docs/03-features/automation.md) covering cron expressions, heartbeat format, CLI reference, API reference, architecture, and troubleshooting.
- **i18n**: Support zh-CN in desktop app

### ⚡ Changed
- **Memory**: Cron and heartbeat now run with memory fully enabled — agent can read and write long-term memory during scheduled tasks.
- **Subprocess**: `BashTool` now uses `errors="replace"` when decoding subprocess output, preventing crashes on non-UTF-8 output (e.g. GBK on Chinese Windows).
- **Frontend**: Update the streaming and intermediate step output visuals.

### 🐛 Fixed
- **Database**: Added migration to drop legacy `is_heartbeat` column from `cron_jobs` table.


## [v0.2.8]

### 🐛 Fixed
- **Desktop App**: Fix MacOS window hanging whilst waiting for backend startup
- **Desktop App**: Fix Environment Path for desktop app
- **CLI**: Fixed recursive execution hang by nullifying stdin for backend subprocesses.
- **CLI**: Fixed connectivity issues by correctly handling dynamic port allocation in nested environments.
- **CLI**: Fixed `AuthenticationError` in CLI tools (like `speak`) by loading API keys from the database into the CLI environment.
- **Backend Setup**: Added lock check during backend environment setup to prevent `uv venv` from corrupting the virtual environment if the CLI attempts an upgrade while the GUI server is running.
- **CLI/Backend**: Fixed an issue where new configuration keys (like `TTS_MODEL` for Gemini support) were not being deployed to existing users. The backend now consistently deploys example fallback configurations so they can be seamlessly queried by tools like `suzent agent speak`.
- **Installer/Startup**: Fixed an issue where the application would hang in the "Initializing" state when auto-launched by the NSIS installer or from the Start Menu on a fresh install. The application now properly sanitizes its working directory and standard I/O streams for setup subprocesses.

## [v0.2.7]

### 🚀 Added
- **Social Messaging Tool**:
  - Now suzent could proactively send messages to any configured social platform.
- **Voice**:
  - Add voice support for suzent.
- **Node System**: OpenClaw-inspired node architecture for controlling companion devices (phones, desktops, headless servers) remotely.
  - `NodeBase` ABC and `NodeManager` for device registry, lookup, and command dispatch.
  - `WebSocketNode` with JSON-RPC-style invoke/result protocol and heartbeat support.
  - WebSocket endpoint (`/ws/node`) for node connections with Pydantic-validated handshake.
  - REST endpoints for listing (`/nodes`), describing (`/nodes/{id}`), and invoking commands (`/nodes/{id}/invoke`).
  - Pydantic models for all protocol messages and API schemas (`nodes/models.py`).
  - `nodes_enabled` and `node_auth_mode` configuration fields.
- **CLI Overhaul**: New subcommand groups alongside existing commands.
  - `suzent nodes list|status|describe|invoke` — manage connected nodes.
  - `suzent agent chat|status` — interact with the agent from the terminal.
  - `suzent config show|get|set` — view and modify configuration.
- **Skills**: New `nodes` skill teaching the agent to use `suzent nodes` commands via `BashTool`.


## [v0.2.6]

### 🚀 Added
- **Memory**:
  - Markdown memory layer — human-readable source of truth in `/shared/memory/` with daily logs (`YYYY-MM-DD.md`) and curated `MEMORY.md`.
  - Dual-write architecture — every extracted fact persisted to both markdown and LanceDB.
  - `MarkdownIndexer` for rebuilding LanceDB from markdown source of truth.
  - `TranscriptIndexer` for chunking and embedding JSONL transcripts into LanceDB (opt-in via `transcript_indexing_enabled`).
  - Transcript-linked facts with `source_session_id`, `source_transcript_line`, `source_timestamp` fields.
- **Session**:
  - JSONL per-session transcripts at `.suzent/transcripts/{session_id}.jsonl`.
  - Session lifecycle management with daily reset, idle timeout, and max turns policies.
  - `StateMirror` writes inspectable JSON snapshots to `.suzent/state/{session_id}.json`.
- **Agent State**: JSON v2 serialization format replacing opaque pickle, with backward-compatible deserialization.
- **Context**: Pre-compaction memory flush — extracts facts from steps before context compression discards them.
- **API**: New endpoints: `/session/{id}/transcript`, `/session/{id}/state`, `/memory/daily`, `/memory/daily/{date}`, `/memory/file`, `/memory/reindex`.
- **Frontend**:
  - Memory view sub-navigation with Overview, Daily Logs, MEMORY.md, and Transcripts tabs.
  - DailyLogsPanel, MemoryFilePanel, and TranscriptPanel components.
  - Extended memoryApi with 6 new API client functions and TypeScript types.

### ⚡ Changed
- **Memory**: 
  - Fact extraction prompts rewritten for concise one-sentence-per-fact output.
  - Retrieved memories formatted as single-line entries.
- **Context**: `ContextCompressor` now accepts `chat_id`/`user_id` for pre-compaction flush.
- **Database**: `ChatModel` extended with `last_active_at` and `turn_count` fields (nullable migration).
- **Frontend**: improve thinking animation.

## [v0.2.5]
### ⚡ Changed
- **Desktop Build**: Replace PyInstaller/Nuitka compilation with bundled Python + uv architecture
  - Bundle standalone Python 3.12 distribution and uv package manager
  - First-run venv creation via uv (~10-30s on first launch)
  - All native dependencies (Playwright, lancedb, crawl4ai) now work natively
  - Build time reduced from minutes/hours to ~30 seconds
- **Playwright**: Auto-install Chromium browser on first launch (no manual setup needed)
- **File Viewer**: Fix CSP to allow serving images and iframes from backend

### 🐛 Fixed
- **Desktop**: Fix window hanging whilst waiting for backend startup
- **File Viewer**: Fix JSON parse error when backend returns non-JSON responses


## [v0.2.4] - 2026-02-08
### ⚡ Changed
- **Port**: use dynamic port for backend in release mode
- **Desktop App**: use pyinstaller for faster build

### 🐛 Fixed
- **Social Messaging**: fix social messaging setting's view crashes

## [v0.2.3] - 2026-02-03

### 🚀 Added
- **MCP**: Support headers for streamable-http MCP servers.
- **Context**: Add auto context compression.

### ⚡ Changed
- **MCP**: 
    - Move MCP server management from Config View to Settings View.
    - support headers for streamable-http MCP servers.
- **Refactor**: Refactor the settings view.
- **Browser**: Allow taking control of the internal browser.

### 🐛 Fixed
- **MCP**: Fix the frontend/backend inconsistency for MCP server.

## [v0.2.2] - 2026-02-02
### 🚀 Added
- **Browser**: Add browser tool and include a browser tab in the right sidebar.
- **Social Messaging Configuration**: Add social messaging configuration to the frontend.

### ⚡ Changed
- **UI**: Move the plan view to the bottom of the right sidebar.

### 🐛 Fixed
- **UX**: hide the progress bar when the right sidebar is expanded.
- **UI**: fix memory search cancel button displacement issue.

## [v0.2.1] - 2026-02-02

### ⚡ Changed
- **Frontend**: Move social message history to a separate tab.
- **Agent Manager**: Refactored to use a more robust agent management system.

## [v0.2.0] - 2026-02-01

### 🚀 Added
- **Social Messaging**: Full integration with major social platforms (Telegram, Slack, Discord, Feishu/Lark).
    - **Smart Routing**: The agent respects context—replying inside Threads, Channels, or Groups automatically.
    - **Multi-Modal**: Send text and files/images to the agent.
    - **Access Control**: Configure allowed users via `social.json`.
- **Tools**: Bash tool support in host mode.
- **UI**: Added "Open in File Explorer" option in file view.

### ⚡ Changed
- **Configuration**: Unified credentials management in `config/social.json`.
- **Core**: Enhanced driver stability for connection handling (Socket Mode for Slack, Polling for others).
- **Context**: Automatically injects the selected context folder into the system prompt.

### 🐛 Fixed
- **Routing**: Resolved "Reply in DM" routing bug.
- **Documentation**: Corrected privacy mode documentation for Telegram.
- **Code Quality**: Linting and formatting improvements.
- **Workflow**: Fixed upgrade workflow issues.
- **Rendering**: Resolved markdown code block rendering glitches.
- **Compatibility**: Fixed "path not found" errors on macOS.
- **Performance**: Optimized path resolver logic for sandbox/host mode.

## [v0.1.3]

### ⚡ Changed
- **Optimization**: Excluded heavy unused modules to prevent C compiler heap exhaustion during build.

### 🚀 Added
- **Releases**: Released standalone executable.

## [v0.1.2]

### 🚀 Added
- **Desktop App**: Initial desktop app release.
- **Configuration**:
    - Added API Models/Keys configuration UI.
    - Added Memory configuration UI.
- **UX**: Added context selector in chat box.
- **Files**: Unified file upload support for UI and Backend.
- **Distribution**: Added distribution packages and one-click scripts for Windows, Mac, and Linux.

### ⚠️ Deprecated
- **Modes**: Browser mode is now deprecated.
