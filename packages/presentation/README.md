# Shared presentation

`tokens.json` is the source for desktop and native colors, border/shadow dimensions,
ignored internal tool names, and legacy compaction summary markers. Desktop imports
it directly in Tailwind and the existing message renderer. Native code and the CSS
accent variable are generated with:

```sh
uv run python scripts/generate_presentation.py
uv run python scripts/generate_presentation.py --check
```

Generated files are checked in, so building either native app does not require
Python. Mobile CI rejects stale output. Do not edit generated files manually.

Compose and SwiftUI retain native views; React components are not executable in
these runtimes. Their presentation adapters prefer structured text, keep tools and
reasoning in expandable activities, deduplicate persisted tool results by call ID,
and apply the shared filtering policy. Both adapters run the same cases from
`packages/mobile-contract/presentation-fixtures.json`.

Markdown uses the desktop's existing renderer, Android Markwon, and SwiftUI
MarkdownUI (pinned 2.4.1). These are separate native rendering engines, not identical
layout implementations. MarkdownUI is in maintenance mode; its stable iOS 15+
compatibility allows retaining our iOS 17 minimum. See the
[MarkdownUI project](https://github.com/gonzalezreal/swift-markdown-ui) and
[Markwon table documentation](https://noties.io/Markwon/docs/v4/ext-tables/).

## Elevation, border, and shadow hierarchy

Desktop (`frontend/`) and native mobile (`apps/ios`, `apps/android`) share a strict
three-tier elevation and border budget sourced from `tokens.json`. Calm neo-brutalist
character is concentrated on sharp `0px` corners, monospace labels, disciplined
monochrome ink notifications, and primary interactive controls — while desktop shell
panes, chat reading surfaces, editorial sections, list rows, and icon actions stay
borderless or `1px` hairline-divided:

| Tier | Shadow (`tokens.json`) | Border rule | Usage |
| --- | --- | --- | --- |
| **L0 · Calm chrome & chat stream (`0px`)** | No shadow | `0px` on icon actions (`BrutalIconButton` / `Icon action`), mobile conversation rows, and desktop user message bubbles (`bg-neutral-100` / `dark:bg-zinc-800`); `1px` hairlines (`line-*` / `border-neutral-200`) for desktop shell pane/header dividers, settings sections (`SettingsCard`), inline chat attachments/images, and A2UI surfaces; uniform `2px` (`borderWidth`) black outlines on discrete desktop settings cards (`SettingsListItem`, `<details>`), colored/brand icon stamps, inputs, switches, selects, and flat buttons (`BrutalButton surface="flat"`). | Headers, shell pane rules, chat bubbles & inline media, settings pages, conversation/project/provider rows, search inputs, and mode toggles. |
| **L1 · Primary CTA & focal surfaces (`2px`)** | `shadowOffset` (`shadow-brutal-sm`) | `2px` (`borderWidth`) | At most one primary call-to-action per surface (`Save`, composer send, approval decision), the composer, mobile user message bubbles, and pressable cards that translate onto their shadow when clicked. |
| **L2 · Floating overlays (`3px` / `4px`, or soft shadow for reading popovers)** | `shadowOffsetOverlay` / `shadowOffsetHeavy` (or soft `shadow-md`/`shadow-lg` on quiet reading popovers like `SelectionQuoteButton`) | `2px–3px` (`borderWidth` / `borderWidthHeavy`) for menus/dialogs; `1px` neutral border for quiet reading popovers | Menus, dropdowns, dialogs, bottom sheets, reading popovers, and detached badges floating above document flow. |

Panel headers stay single-row wherever possible: inline mode toggles sit beside the
title, separated from trailing borderless icon actions by a `1px` vertical rule, with
content gutters and page headings aligned flush to the content edge.

## Mobile component contract

Button color roles are semantic: neutral navigation, disclosure, selection, and
secondary actions use black in light mode and light gray in dark mode. Only primary
actions use blue; destructive actions and the stop button use `danger`
(`danger-dark` in dark mode). Camera-overlay controls remain
white for contrast. Android text actions use `SuzentTextButton`; iOS inherits
neutral tint. Input focus, links, and live status keep the blue accent.

Native dark mode uses a charcoal page background, raised gray surfaces, muted gray
outlines, and near-black hard shadows. Text and shadows have separate color roles;
never reuse the light text color for a shadow. Code blocks follow the active theme,
and links use a lighter blue in dark mode while primary action fills retain blue.

Yellow is the accent: pressed rows, the selected option, the New conversation
action, the demo banner, the approval header and the user's message bubble.
Dark mode uses `yellow-dark` for that same accent, on desktop and both phones, so
large yellow fills are quieter on the charcoal background. Light mode keeps `yellow`.
Inline code is a yellow chip with black text and a 2 px black border on every platform.
Errors never use it: they appear as a transient bottom toast on `error-surface`
(`error-surface-dark`), auto-dismissed after 6 seconds. Desktop surfaces stay square
(`radius`), and so does mobile: `radiusControl`, `radiusCard`, `radiusBubble`,
`radiusSheet` and `radiusBadge` are 0, kept as tokens so each surface can be tuned on its own; `canvas-*` is the
page, `card-*` is a raised surface, and `line-*` is a hairline rule. Hard offset
shadows stay on primary actions, the composer and menus. Meta text uses `typeMeta`
and small labels `typeLabel`; pressed fills use `pressedAlpha` and disabled controls
`disabledAlpha`.

SwiftUI and Compose implement the same primitives in their `PresentationViews`
files. Reuse these for branded surfaces (chat, composer, messages, pickers):

| Component | Contract |
| --- | --- |
| Action | 15 pt/sp semibold, minimum height 44, padding 12/16 horizontal and 8 vertical, 2 px border and bottom-right shadow; pressed face moves onto shadow; disabled opacity 45% |
| Icon action | Square `controlHeight` target, centred glyph inheriting `onSurface`; no border or shadow, quiet 8% pressed fill — the desktop header icons are plain too |
| Row action | Full-width square row, leading icon plus 13 pt/sp medium muted label, 40 minimum height; no border or shadow, quiet 8% pressed fill; used for the sidebar's New conversation entry and project headers |
| Quiet/destructive action | Same target and typography, without border or shadow; destructive text is red |
| Text input | 15 pt/sp, padding 12, minimum height 44, 2 px outline turning blue on focus; invitation accepts 3–6 lines |
| Error toast | Bottom overlay, `error-surface` fill, 2 px outline, 13 pt/sp text, Dismiss target at least 44 high, 6 s auto-dismiss, announced to accessibility |
| User message | Right aligned, intrinsic width up to 320, 40 minimum leading space, 12 padding, yellow fill (`yellow` / `yellow-dark`), `radiusBubble`, 2 px border and hard shadow; no redundant author label |
| Selection trigger | Shared model/project control, 15 semibold, 44 minimum height, 12 horizontal padding, neutral text, optional muted prefix, truncating value, separate chevron |
| Selection panel | System bottom sheet (square, drag to dismiss), black header, white title, yellow selected row, minimum row height 48 |
| Approval card | Pinned above the composer, at most 40% of the viewport and scrollable; arguments collapse to 3 lines |
| Message actions | Icon row on the latest message only; every message offers the same actions from a long-press menu |
| Reconnection | Badge, section heading, primary reconnect, secondary pairing, quiet forget; same busy/cancel hierarchy |

The shared tokens define dimensions, type sizes, and colors; platform implementations
retain native keyboard, focus, and accessibility. Sidebar chrome reads its rules from
the same source: `spaceRow` for the 10 pt vertical rhythm shared by chat rows,
scheduled rows, project headers and section spacing, `borderWidthHeavy` for the rule under the sidebar header and along the
drawer edge, `typeSidebarSection` for the uppercase tracked section headings,
`selection-light`/`selection-dark` for the selected row fill, and `radiusControl` for
the selected row. Sidebar chrome keeps the desktop's type and rules: a 3 px
rule under the header and along the drawer's trailing edge, 10 pt uppercase tracked
section headings, and plain icon/row actions built from the shared primitives rather
than platform controls. Conversation rows and project headers carry no border or
shadow — only hairline rules and a quiet pressed fill — so the chat list stays as flat
as the desktop sidebar. Hard shadows are reserved for menus, dialogs, messages and
primary actions. The three shadow steps map one-to-one onto desktop: `shadowOffset`
for actions and the composer, `shadowOffsetOverlay` for popups, dialogs and the
selectors' panels, `shadowOffsetHeavy` for the assistant badge and the model/project
selection panels. Build both clients
when changing a primitive and inspect light/dark themes, large text, pressed/disabled
states, and long translated labels. Component parity does not imply pixel-identical
font metrics or Markdown layout.

Where the platform already defines the interaction, the clients use the native
control instead of a Suzent primitive: navigation (iOS `NavigationStack`, or
`NavigationSplitView` on wide screens; Android predictive back and a list/detail
layout from 840 dp), conversation context menus and swipe actions, the Settings
screen (iOS `Form`, Android Material list items and switch), system alerts for
destructive confirmations and model details, sheets for rename and edit-and-resend,
pull to refresh, the share sheet and haptic feedback. iOS text follows Dynamic Type.
Android scans pairing codes with Google Code Scanner when Google Play services is
available and falls back to the embedded scanner otherwise.

Both clients support approvals and grouped activity rails. Remaining desktop parity
work includes attachments, A2UI, citations, syntax highlighting, Mermaid, and complete
legacy inline tool-tag parsing. Unsupported structured activities remain visible as
a desktop-view placeholder.
