# Mobile changelog

## [mobile-v0.16.4] - 2027-01-02

### Release notes
- Edit suggested replies below the conversation and see Regent’s next steps on your phone
- Read Regent’s daily brief and edit suggested next steps before sending
- Send suggested replies with one click or tap and edit them on right-click or long press
- Keep nested sub-agent and forked chats under their parent in the chat list
- Keep phone connections recovering on foreground and network changes
- Auto-play TTS speech clips in the phone app
- Align daily brief and resolved status mark colors across desktop and mobile
- Render resolved status marks as neutral borderless checkmarks
- Dictate chat messages offline on iOS and Android, with optional TinyASR on desktop
- Stabilize DashScope Qwen-Omni realtime sessions and error recovery
- Keep chat events compact and open sources with a tap
- Restore chat steps and pending approvals faster when switching conversations

## [mobile-v0.16.3] - 2026-12-26

### Release notes
- Share your location once when the agent asks
- Web page loading bar now runs along the bottom of the tool row
- Question cards no longer look unanswered or mix up answers

## [mobile-v0.16.2] - 2026-12-23

### Release notes
- Unread count on home rows, cleaner Android pin icon
- Intelligent UI primitives, strict HTML CSP/themes, and inline a2ui streaming
- Prevent narrow-column kv overflow and metric clipping on long CJK values
- Switch computers from the chat list
- Files tab loading animation and desktop-matching filters
- Soften the outline around a running tool
- Keep viewer controls still and drag images away
- Keep a paused reply in one piece while it streams, and remove large empty gaps in chats
- See clear video previews and play videos in the app
- Play videos right away while the rest loads
- Read PDFs inside the phone app
- Connect directly on the same Wi-Fi after your computer's address changes

## [mobile-v0.16.1] - 2026-12-22

### Release notes
- The approval card's Show all link now sits flush with the details instead of floating in a tall gap.
- Allowing a tool from your phone responds faster on long chats, and the button you tapped shows a spinner while it is sent.
- The mobile home lists each chat once, shows chats stopped on a question or approval as cards with a button to answer, uses one status dot style throughout, and no longer previews Regent's internal all-clear token.

## [mobile-v0.16.0] - 2026-12-20

<!-- highlights -->
### Highlights

- **A refreshed look with smoother streaming.** Rounded chats, composers, and buttons, a calmer chat list with last-message previews and progress rings, smoother live reply streaming, single-tap step lists, unified monochrome count badges, and a reorganized Me page with a profile header and grouped Connection/App settings.
- **Live-streamed Regent and desktop-parity chat trees.** Regent `send_message` bubbles stream live across iOS and Android with borderless prose, attachment support, dispatch links, one-tap return, project filtering, and swipe-to-resolve/cancel wake-ups. Chat lists match desktop sub-agent and fork trees with connectors, depth badges, and recursive status rollup.
- **Faster Files and Inbox loading.** Cached O(1) artifact lookups, ETag/304 conditional requests, server-side image thumbnails, slimmed mailbox pages with on-demand raw payloads, composite indexes, and lighter background polling make browsing files and notifications noticeably snappier.
- **Sharper motion and smoother device recovery.** Thinking animation upgrades to a crisp 3-slab snap, switching back to a running chat shows live progress instead of replaying the opener, back-to-back Regent reminders fold into one expandable line, and removed phones can rejoin your identity with a new key.

**中文版：**

- **全新手机端视觉与更顺滑的流式体验。** 圆角对话、输入框与按钮，更清爽的末条消息预览与进度环，更流畅的流式输出与一键展开步骤列表，双端统一的紧凑计数角标，以及带头像头部和 Connection / App 分组的全新 Me 页面。
- **Regent 实时流式推送与桌面级子会话树。** Regent 的 `send_message` 在 iOS 与 Android 上实时流式吐字，支持无边框排版、附件发送、派单直达、一键返回、项目筛选与滑动解决/取消唤醒；对话列表补齐与桌面一致的子代理与 Fork 树形连接线、深度角标和递归状态汇总。
- **Files 与收件箱加载提速。** 引入 O(1) 产物缓存查询、ETag/304 条件拉取、服务端按需图片缩略图、收件箱列表瘦身（按需拉取原始正文）与更轻量的后台轮询，浏览文件与通知更轻快。
- **动效打磨与设备重连优化。** 思考动效升级为更利落的 3-slab snap，切回运行中对话直显实时进度不再重播开场动画，连续 Regent 提醒折叠为单行可展开，被移除的手机也可用新密钥平滑重新加入设备群。
<!-- /highlights -->

### Release notes
- Upgrade the thinking assembly-line animation to a faster 3-slab snap sequence with spring physics, dark-mode contrast, and uniform scaling.
- Unify Suzent desktop UI into a calm Neo-Brutalist style across tokens, primitives, chat, sidebars, browser, memory, and settings; prevent ask_question forms from entering the Canvas sidebar; fix duplicate sub-agent user rows with image attachments.
- The demo inbox keeps its today, yesterday and earlier sections when opened just after midnight.
- Opening or switching back to a chat that is still running shows its progress instead of replaying the opening animation.
- A long reason on a tool approval card now scrolls with the details, so the command preview is no longer squeezed to a clipped line.
- Speed up mobile Files and Inbox loading with cached O(1) artifact lookup, ETag/304, server-side image thumbnails, slimmed mailbox pages with on-demand raw payloads, inlined chat statuses, composite SQLite indexes, and lighter background polling.
- On Android, the card shown while Suzent is thinking drops its square black shadow for a thin rounded outline, matching iOS.
- Align mobile iOS and Android chat lists with desktop ChatList sub-agent and fork hierarchy presentation: tree guide/elbow connectors, fork branch icons, boxed L4+ depth badges, semantic nested vs sub-agent fold chips, recursive collapsed subtree and project status rollup, and live fork title / ACP summary metadata.
- While a reply streams on the phone, its saved draft no longer shows as a second, empty reply with its sources above the live activity.
- The phone's Me page has a clearer layout: your avatar and name head the page, and the computer, preferences and about rows sit in tidy Connection and App groups.
- Regent's requests that arrive while a chat is busy now show in the same gray bubble as your other messages instead of yellow.
- When Regent passes on your request, the chat shows your own words with Regent's note under them, as on desktop, instead of the raw hand-off labels.
- A Regent request that starts a busy chat's turn no longer shows twice in the conversation.
- Stream Regent send_message bubbles live across desktop, iOS, and Android, fix desktop/mobile Regent thinking indicators and reconnect sync, align mobile Regent chat UI to desktop borderless prose with attachment support, dispatch links, and one-tap return navigation, and streamline the mobile Regent sheet with project filtering, swipe-to-resolve, and conditional swipe-to-cancel wake-ups.
- Phone apps stream replies more smoothly, open a single step list in one tap, and gather back-to-back Regent reminders into one line whose full text opens in a sheet.
- Refresh the phone apps' look: rounded chats, composer and buttons, a calmer chat list with last-message previews and progress rings, smoother navigation, and agent cards and questions that match the desktop.
- A phone that was removed from your devices can join again: it asks with a new key, and the computer says why an approval failed instead of pointing at the connection.
- Unread and waiting counts on desktop and phone now share one badge style: a small dark tile that turns light in dark mode.

## [mobile-v0.15.2] - 2026-12-16

### Release notes
- A phone in your device list can connect directly to your other computers from My devices, without scanning their QR codes.

## [mobile-v0.15.1] - 2026-12-14

### Release notes
- Fix the Android app showing "Could not access secure credentials" on every launch after pairing, which also kept the reconnect button and archived inbox threads from loading.

## [mobile-v0.15.0] - 2026-12-13

<!-- highlights -->
### Highlights

- **A phone app built for triage.** The chat list opens like Regent's board on your computer, with chats waiting on you and running first and swipe to resolve or reopen. The inbox has Unread, All and Needs you views, day sections, previews and swipe to mark read or archive with undo.
- **New Files tab and animated tab bar.** The bottom bar is icon-only with a sliding highlight and small animated icons, and a new Files tab lists the images and documents the agent made, with previews, sharing and a link back to each conversation.
- **Approvals that don't stall.** Approving a tool from your phone no longer stalls the chat or shows the same prompt twice, and new chats start on your desktop's default model.
- **Forks and sub-agents nest under their chat.** Forked conversations and sub-agents sit under the chat they came from, up to three levels deep, with status rolled up to the parent; tap a device in your identity's star chart to see its status and permissions.

**中文版：**

- **为快速处理而设计的手机端。** 对话列表像电脑上的 Regent 看板一样排列，等你处理的和正在运行的排在前面，左右滑动即可标记解决或重新打开。收件箱新增"未读""全部""需要你"视图、按天分组、消息预览，滑动可标为已读或归档并支持撤销。
- **新的 Files 标签和动画底栏。** 底栏改为纯图标，带滑动高亮和小动画；新增 Files 标签，列出 Agent 生成的图片和文档，可预览、分享并跳回所在对话。
- **审批不再卡住。** 在手机上批准工具调用不会再卡住对话或重复弹出，新对话也会使用电脑上的默认模型。
- **分叉对话和子代理归到原对话下面。** 分叉出的对话和子代理嵌套在来源对话下，最多三层，状态汇总到上层；在身份星图里点一台设备即可查看它的状态和权限。
<!-- /highlights -->

### Release notes
- Move streaming tool activity animations into a space-aware in-flow slot across desktop, iOS, and Android, middle-truncate long filenames, and use basenames in mobile tool labels so narrow panes never overlap text or step counts.
- Nest forked conversations and sub-agents under their originating root chat in a real multi-level tree capped at 3 visual levels across desktop, Android, and iOS, with semantic fold defaults, recursive status rollup, and fork-safe cascade deletion.
- Fix mobile tool approval stalling and duplicate approval prompts by resolving and clearing pending approvals before chat_send returns 202, hiding native tool approvals while a chat is streaming, forwarding chat config on mobile approval resume, caching permission-state history decodes, offloading history restore off the event loop, and guarding mobile approval polling with an epoch and decided-ID filter.
- The phone's chat list now opens like Regent's board on the computer: chats waiting on you, running and resolved come first, and you can swipe to resolve or reopen them; Regent's conversation no longer shows the recent delegated conversations list.
- The phone's Files tab now lists the images and documents the agent made, with previews, sharing and a link back to each file's conversation.
- The phone app's bottom bar is now an icon-only bar with a sliding highlight and small animated icons, and adds a Files tab.
- The phone inbox is easier to read and triage: Unread, All and Needs you views, day sections, message previews, swipe to mark read or archive with undo, and a clearer detail page with an Open conversation button.
- Move concrete desktop, preference, demo, and about settings off the top-level Me tab into dedicated subpages on iOS and Android.
- On phones, tap a device in the identity star chart to pause it and see a readable card with its status and permissions, in sync with the device list; the offline demo now shows a sample identity's star chart.
- Redrawn tab bar icons on the phone app: two chat bubbles that answer each other, a letter that settles into the inbox tray, fanned files, and a ringed planet whose moon circles it, each with a light press feedback.

## [mobile-v0.14.0] - 2026-12-10

### Release notes
- Reopening the app no longer flashes a "could not refresh" error: it retries a dropped connection and shows a quiet "Reconnecting…" next to the computer name, while revoked access is still reported clearly.
- Speed up mobile conversation loading with local caching, message windowing, ETag revalidation, gzip compression, and parallel sync.
- Phone alerts can now also tell you when a reply is ready or something new reaches your inbox; choose which in the Suzent app's settings.
- The Suzent phone app can now show alerts itself when a chat waits for your approval or answer: turn on Alerts in the app's settings, no other push app needed.
- Running tools now act out what they are doing (a command types out and prints output, files get highlighted or written, searches crawl, speech ripples) instead of a dotted texture, and these animations use far less CPU.
- Soften inline code, markdown table, and code block colors across desktop, Android, and iOS chats.

## [mobile-v0.13.0] - 2026-12-07

<!-- highlights -->
### Highlights

- **Unified Identity page and living star chart.** The Settings tab becomes **Me**, opening with your generated avatar, name, and device permissions. Tap into one unified Identity page featuring the desktop's living star chart (light and dark), all your computers (paired and unpaired), your phones, and desktops that only share selected conversations.
- **Post-quantum relay sessions and signing keys.** Relay connections between your phone and desktop now upgrade to hybrid ML-KEM-768 post-quantum encryption alongside classical keys (Android and iOS 26+, with fallback for older devices), and phones generate and announce an ML-DSA signing key to join v2 post-quantum identities as full members.

**中文版：**

- **手机端统一身份中心与动态星图。** 原「设置」标签升级为「我」，入口直接展示专属星图头像、身份名称与本机权限；点击进入统一身份页即可查看桌面同款动态星图（适配深浅色），并在一处集中管理名下已配对/未配对电脑、手机与仅共享部分会话的桌面。
- **后量子中继加密与签名密钥。** 手机经由中继连接桌面升级为 ML-KEM-768 混合后量子加密（支持 Android 及 iOS 26+，兼容旧设备）；手机同步生成并向电脑广播 ML-DSA 后量子签名密钥，可作为完整成员加入 v2 后量子身份。
<!-- /highlights -->

### Release notes
- Your identity now shows in the phone app: Settings opens with your avatar and name, and one identity page holds the desktop's living star chart in light and dark, your computers to switch between, your phones, and desktops that only share some conversations; the desktop tells the phone its device key so the phone can tell your computers apart.
- Phones make a post-quantum signing key and share it with your computers, so they can join a post-quantum identity as full members.
- Phone connections through your relay and adding a computer to your identity now use post-quantum encryption (ML-KEM-768) alongside the classical keys; on iPhone this needs iOS 26 or later.

## [mobile-v0.12.0] - 2026-12-04

### Release notes
- Phones you pair with a preset become one of your devices in your identity, and an already paired phone asks to join the first time you open the updated app.

## [mobile-v0.11.0] - 2026-12-01

### Release notes
- On Android, confirming a regenerate, branch, delete or forget uses the app's own dialog style instead of the stock system dialog.
- Pending tool approvals on the phone show the tool, its command or arguments in readable form, and full-width Reject and Allow buttons instead of raw JSON.
- Canvases in chat sit on a soft card without a border, with small tables shown as rows and one full-width main button.
- Conversations read more like chatting: your messages are plain yellow bubbles, replies use calmer headings and tables, and Regent's chat shows its replies and the things it sends you as messenger-style bubbles and cards.
- When you send a message from the desktop to a conversation open on your phone, the phone now shows that message right away instead of only after the reply finishes.
- Inbox events on the phone read like the desktop's: status badges, branch and author, commits, the message text and an Open on GitHub link, with the raw payload behind a toggle.
- Long conversations stay light on phones: tool activity opens in a sheet that starts at the latest step, long tool output loads only when you open it, and the phone re-downloads a conversation only when it changes, so live replies keep streaming.
- Long-press menus are lighter and fit each message: a row of icons above the message, a Select text action instead of fighting the system selection, a project sheet for moving chats, and no extra pin mark on pinned chats.
- The button that queues a message until the current reply ends now shows an add-to-list icon instead of a clock.
- On Android, Select text on a reply shows the reply as it reads, not its Markdown source.
- Phones show tool steps as commands, diffs, matches and links instead of raw JSON, name who sent a relayed prompt and which external agent a chat runs on, and mark branched conversations like the desktop does.
- Regent on the home screen now wears its crown and acts out what it is doing, with smooth changes between states; working chats show a small conveyor belt, and the desktop switcher uses simple text cards.

## [mobile-v0.10.3] - 2026-11-28

### Release notes
- Mobile conversations open faster and reconnect to work resumed on the desktop after approval.
- A voice call started from a new conversation no longer leaves an empty chat when nothing is handed to Suzent.

## [mobile-v0.10.2] - 2026-11-18

### Release notes
- Robot animations follow the screen up to 120 FPS with automatic load-based fallback, and Android videos use the full screen.
- Mobile chat groups images and videos into swipeable galleries without filenames and marks files delivered beneath replies.
- Mobile video and audio open in a dedicated player on tap, and robot animations target 60 FPS.
- Mobile videos show cached thumbnail previews with a play indicator before opening the player.

## [mobile-v0.10.1] - 2026-11-18

### Release notes
- Android source and model panels use a consistent layout with readable content and bounded scrolling.
- Reduce model-picker overhead by caching the model catalog and omitting it from routine mobile conversation polling.
- Open conversations more smoothly by avoiding unused agent-state reads and moving history processing off the UI thread.
- Place the mobile robot and animate tool icons the way desktop does, and draw them off the UI thread on iOS and Android, pausing when hidden or settled.
- Chat replies separate robot status, actions, and model details, with gentler transitions for the assembly animation.
- Inbox uses compact unread badges, clearer text filters, and a more readable message layout.
- Collapse mobile model groups, share favorites with desktop, and refresh provider model lists from your phone.
- Find mobile chat models with search and provider groups, and see the conversation default model before choosing.
- Mobile chat, lists, and the composer use a shared native visual system, and vertical scrolling no longer opens horizontal swipes.
- Tap the robot in mobile chats to play the same rotating animations as on desktop.
- Settings uses consistent warm surfaces, subtle dividers, and yellow switches.
- Keep desktop and mobile actions consistent through a shared API while preserving device permissions and compatibility with older clients.
- The phone apps play the same Suzent bot animation as desktop, and the desktop mark rests when it is idle or reduced motion is on.

## [mobile-v0.10.0] - 2026-11-16

### Release notes
- Show the specific GitHub label added or removed in inbox events.
- Clarify event status wording and remove button-like styling from event labels.
- Make the mobile inbox more compact and load older events without replacing the list.
- Inbox events show the linked conversation title and project before you open it.
- Group related GitHub inbox events into expandable PR and issue threads.
- Find scheduled tasks inside Inbox, with simpler navigation and a clearer, unclipped message list.
- Mobile Inbox now uses the desktop's filters, shows each event's source and delivery status, and opens threads on their own page.
- Polish Inbox with consistent selection colors, clearer conversation cards, and quieter event details.
- Fix mobile inline code wrapping and show previews for uploaded images.
- Make inbox events easier to scan with compact cards, clear titles, repository context and readable action labels.
- Read your inbox on iOS and Android with shared unread status across your authorized devices.
- Unify the conversation and inbox section controls with consistent sizing, styling, and selection behavior.
- Messages from other chats, scheduled tasks and goal mode now show as one quiet line in mobile chats; repeats with no reply merge, and a reply notes what it answers.
- Display uploaded images outside user text bubbles and match desktop message colors in light and dark mode.
- Unify Regent conversation bubbles and make its status panel available on mobile.
- Show Regent’s cross-conversation work queue instead of a per-chat plan in the mobile status panel.
- Files the agent sends you now appear together under its reply, as artifact cards on desktop and a clearer file row on the phone.
- Unify inbox threads across desktop and mobile with backend-owned grouping for all event sources.

## [mobile-v0.9.0] - 2026-11-13

### Release notes
- Fix inline code in Android tables missing its yellow background in dark mode.
- Keep Android image save and share menus near the long-press position, including in the full-screen viewer.
- On the phone, tap an image the agent made to view it full screen and zoom, and touch and hold to save it to your photos or share it.
- On the phone, typing while the agent works now offers Redirect (interrupt and continue with your message) and Queue (send when the reply ends), matching desktop.
- Images, videos and speech the agent makes now show under its reply on the phone, with videos and audio playing inline.
- On the phone, conversations and collapsed projects show when something is running or has replies you have not seen, like on desktop; opening a conversation marks it read on both.
- The agent can now hand you finished files with Send File: they arrive in the chat app you wrote from (Telegram, Slack, Discord, Feishu), under the reply on the computer, and on your phone, where you can download and share them.

## [mobile-v0.8.2] - 2026-11-10

### Release notes
- Android: inline code shows as a readable yellow chip in dark mode again, instead of a dark box with faint text or a whole line painted yellow.
- Allow connection status text to wrap and grow with the font size instead of clipping it.

## [mobile-v0.8.1] - 2026-11-09

### Release notes
- Citations inside bold or italic text, and citations written as plain [t0_src_1] labels, now render as source chips, and those paragraphs keep their formatting.
- Mobile sessions connected through a relay now look for a direct route in the background and switch when idle without reloading the chat.
- Mobile reconnects race available addresses and relay, with smoother connection progress.
- With reduced motion turned on, the thinking animation now shows finished robots stepping along the line instead of a frozen frame.
- Improve tool permission details and separate shell approval requirements from risk for read-only chained commands.

## [mobile-v0.8.0] - 2026-11-09

### Release notes
- Keep a collapsed activity rail closed while a reply is streaming, and stop streaming blue and a single failure from recoloring the whole rail.
- Long-press menus open beside the finger and stay inside the screen, including in the Android app.
- Reduce Android conversation entry flicker by preserving open messages, avoiding temporary empty greetings, and positioning history before layout.
- Smooth Android composer transitions and keep the voice or send button anchored while the input expands and collapses.
- Refine Android long-press menus with lighter styling, touch-aware placement, and smooth opening and closing animations.
- Reduce flashing during Android history loading with a delayed loading indicator and a subtle message fade-in.
- Use a deeper yellow in dark mode, and give inline code the same black border on phones as on desktop.
- Keep iOS composer actions anchored during expansion and collapse, and reduce conversation loading flashes with preserved messages and delayed loading feedback.
- See a conversation's plan and context usage from the phone, and choose appearance, text size, haptics and language in the mobile app's settings.
- Tables, cards, buttons and forms the agent shows now appear in the mobile chat, and you can answer them from your phone.
- iOS and Android now use a thicker layered gray assembly scan matching desktop.
- While pairing, the phone no longer shows a code to check; it waits for you to click Allow on your computer.
- Show live connection stages and a dual-node magnetic stream indicator while reconnecting to a desktop.
- Regent's chat on the phone no longer repeats the logo and name already shown in the header.

## [mobile-v0.7.2] - 2026-11-07

### Release notes
- Fix "Message too long" errors on iPhone when opening long chats or images, especially through the relay.

## [mobile-v0.7.1] - 2026-11-06

### Release notes
- Fix the iOS build so the relay connection ships in the App Store release.

## [mobile-v0.7.0] - 2026-11-06

### Release notes
- Android: when your computer isn't reachable directly, the app connects through your own Suzent relay, end-to-end encrypted.
- iPhone: reach your desktop through your own Suzent relay when no direct address answers, end-to-end encrypted.
- Keep voice and send buttons vivid blue with white icons in both light and dark mode.
- The mobile home screen switches between recent conversations and projects instead of stacking both, moves search and New conversation to header icons, uses monochrome tab icons, adds haptics and a clear unpin look to chat swipes, shows the connected desktop with a computer icon, shows a reply's model as quiet text instead of a box, opens Regent's reply actions with a long press on its bubbles, and lets the iPad sidebar be hidden with scheduled tasks as its own list.
- Share the desktop voice cube animation with iOS and Android and replace inactive composer buttons with voice, hang-up, and progress actions.
- Fix the voice cube animation appearing blank on Android devices.
- Start realtime voice conversations from the empty iOS and Android chat composer, with live captions and a hang-up control.
- Keep one call control during voice conversations and avoid stale Android connections when starting actions.

## [mobile-v0.6.2] - 2026-11-05

<!-- highlights -->
### Highlights

- **Switch computers when one is offline.** If your default desktop can't be reached, the reconnect screen now lists your other paired computers. Tap one to switch, even mid-attempt, or pair a new one from the same screen.
<!-- /highlights -->

### Release notes
- When the default desktop can't be reached, the reconnect screen now lists your other paired desktops so you can switch with one tap, even mid-attempt, or pair a new one.

## [mobile-v0.6.1] - 2026-11-03

### Release notes
- Optimize Android release size and improve edge-to-edge and large-screen compatibility.

## [mobile-v0.6.0] - 2026-11-02

### Release notes
- Pair the mobile app with several computers and switch between them from Settings, with a new Chats, Tasks and Settings bar on phones.
- The phone pairing QR code is much less dense and easier to scan, forgetting a connection on the phone revokes it on the computer, and pairing the same phone again replaces its old entry instead of adding another.
- On phones, searching chats opens its own page with the keyboard ready, and going back from a result returns to the results; on Android, loading chats no longer fails with "Backend request failed" after the app has been idle for a moment.

## [mobile-v0.5.4] - 2026-11-01

### Release notes
- Android pairing scans the QR code with the built-in scanner, so it works the same with or without Google Play services and sends nothing to Google.
- Tool approval buttons now sit side by side and the whole approval card stays above the composer on Android, and new conversations show the default project's translated name.

## [mobile-v0.5.3] - 2026-10-31

### Release notes
- The offline demo reads like real use: one clear demo banner instead of disclaimers in every reply.

## [mobile-v0.5.2] - 2026-10-31

### Release notes
- The Android chat list shows its settings button again; the wordmark had pushed it out of view.
- On iPad the conversation keeps a readable width, and starting the offline demo no longer flashes the pairing screen.
- Settings and the connection screen now link to the mobile privacy policy.

## [mobile-v0.5.1] - 2026-10-31

### Release notes
- The iOS app now ships a privacy manifest, declares its encryption use, and no longer reuses a pairing left behind by a previous installation.

## [mobile-v0.5.0] - 2026-10-31

<!-- highlights -->
### Highlights

- **Regent in your pocket.** Regent comes to iOS and Android with its own access scope and new conversations of its own. It rests as the plain Suzent head and puts on its circlet when pressed, just like on the desktop. Pair with desktop 0.19.0 for the full experience.
- **Feels like a native app.** Native navigation, menus, swipe actions, sheets, sharing and haptics on both platforms. Conversations open on a full-screen home page with search, and approvals stay pinned above the composer.
- **The desktop's personality, on mobile.** The robot badge reacts to what the agent is doing, tools show their desktop icons and animations, and the activity rail sums up pages visited, tasks delegated and skills used.
- **Faster with long histories.** Conversation lists load page by page, search runs on the desktop over the chats you are allowed to see, and projects load on demand.
- **Easier pairing.** The pairing screen is simpler, the scan button sits within thumb reach, and you can paste an invitation from a sheet.
<!-- /highlights -->

### Release notes
- Bring the desktop chat animations to mobile: the robot badge with its personalities and reactions (startled by failures, skeptical while approval waits, a face per tool, dozing when idle), the desktop tool icons and their running animations, and the activity rail's summary categories such as pages visited, tasks delegated and skills used.
- Page native conversation lists, search authorized titles on the server, load projects on demand, and refresh loaded summaries without repeatedly downloading the entire index.
- Make mobile conversations a full-screen home page with search, new-chat actions, and back navigation.
- Use native navigation, menus, swipe actions, settings, sheets, sharing and haptics on iOS and Android, unify the mobile visual rules, pin approvals above the composer, and make activity disclosures expand and collapse smoothly.
- Simplify the mobile pairing screen before scanning: a centered welcome, the scan button within thumb reach, a one-line hint for where to find the QR code on desktop, and pasting an invitation in a sheet.
- Keep the project order on the mobile home screen steady when projects are expanded, and stop iOS from shuffling chat rows that appear in both Recent and an expanded project.
- Bring Regent to native mobile with scoped access, independent new conversations, expandable activity and tool details, a lighter home screen and richer offline examples.
- Match the desktop Regent row on mobile: it rests as the plain Suzent head and puts on its circlet with the desktop coronation while pressed.

## [mobile-v0.4.1] - 2026-10-26

### Release notes
- Fix iOS release archiving by applying the distribution provisioning profile only to the app, leaving the offline demo resource bundle unprovisioned.

## [mobile-v0.4.0] - 2026-10-26

### Release notes
- Keep the original Android table appearance while preparing Markwon row measurements before display to avoid repeated collapsed-height frames during streaming.
- Reduce iOS chat scrolling work by keeping scroll measurements out of SwiftUI rendering updates and avoiding repeated message-history scans.
- Refine the iOS sidebar with a compact search field, tighter project spacing, and lighter section headings and Settings styling.
- Restart approval monitoring after retrying or reopening the same conversation so new tool approvals remain actionable.
- Align the mobile composer with the desktop layout using a compact single-line input that reveals the attachment and model toolbar when editing, a matching attachment panel that moves the transcript and composer together when opened with the plus button, square send and stop controls, and desktop-style activity summaries, file counts, current-rail state, and timeline nodes.
- Align the empty-chat greeting cube on Android and iOS with the desktop: a true 3-D cube with a rotating sigil, soft shadow, and reactive logo eyes.
- Add a bilingual offline demo on iOS and Android with scripted streaming, tool approvals, local attachments, persistent sample conversations, and reset/exit controls without a backend or model API key.
- Align the iOS and Android sidebar with the desktop: shared border, shadow and spacing tokens, single-expand projects sorted by recent activity, scheduled tasks ordered like the automation list with heartbeat filtering and failure-handled suppression, full-height drawer rule, flat rows and an inline sub-agent control.
- Polish mobile sidebar and activity presentation, speed up pairing with parallel address discovery and clearer progress, fix Android dark-mode tables, and improve desktop pairing QR readability.
- Stabilize mobile streamed replies with background event batching, coalesced Markdown rendering, cached history presentation, and direct bottom following; remove fragment opacity fades and inline cursors that caused flashing and repeated reflow.

## [mobile-v0.3.0] - 2026-10-14

### Release notes
- Declare supported iOS screen orientations so App Store Connect accepts iPad-capable builds.
- Reduce iOS message footer copy, edit, retry, and branch icons to a consistent 13-point size while preserving their existing touch areas.
- Attach photos, videos, and files to messages from the iOS and Android apps, including taking a photo or video with the camera.
- Use charcoal surfaces, softer gray outlines, and near-black hard shadows in Android and iOS dark mode, with theme-aware code blocks and brighter links.
- Show the current conversation title in the mobile header, retain the Suzent wordmark for new conversations, and remove the duplicate title above messages.
- Use the Android system device name during pairing and refresh stored names when re-pairing with an existing credential.
- Use the canonical black-and-white Suzent logo with curious glances and blinking during mobile reconnection. Simplify the screen to one status line and move pairing actions into connection help, respecting reduced motion and app background state.
- Show nested sub-agent conversations and a separate scheduled-tasks section in both mobile sidebars, backed by scoped navigation metadata and scheduled-task reads.
- Render sub-agent and scheduled system reminders as compact disclosure rows on iOS and Android, hiding inbox delivery metadata and collapsing long bodies like desktop.

## [mobile-v0.2.0] - 2026-10-01

### Release notes
- Add native conversation context menus, responsive pressed states, and explicit device-scoped conversation management permissions.
- Add native message footers with metadata, copy, sources, and scoped replay and branching actions; correct mobile conversation model selection.
- Remember mobile model choices for new conversations and preserve pending choices when switching chats.
- Render PUA and ASCII citation markers and open their sources through native confirmation prompts on iOS and Android.
- Keep completed mobile assistant replies separate when later autonomous replies arrive.
- Retry ambiguous mobile sends safely on iOS and Android by deduplicating stable client message IDs on the backend.
- Add the rectangular assembly-line thinking badge, lightweight streaming text fades, and smoother bottom following on iOS and Android.
- Show one assistant badge and footer per mobile reply across activity steps and final text on Android and iOS.

## [mobile-v0.1.1] - 2026-09-27

### Release notes
- Bound desktop reconnection time on iOS and Android, allow cancellation, and make re-pairing available when a saved desktop is unreachable.
- Align iOS and Android controls, settings, reconnection, inputs, notices, and bottom-sheet selectors with the Suzent visual language.
- Restore local desktop pairing for release mobile apps with QR-scoped HTTPS trust and reliable credential rollback.
- Add signed Android release artifacts and iOS TestFlight upload automation for reviewed mobile releases.
