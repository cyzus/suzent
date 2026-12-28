---
name: suzent-canvas
description: Render tables, forms, cards, buttons, dashboards, or custom interactive visuals in Suzent's desktop canvas or inline chat UI. Use when structured interactive presentation materially improves a desktop conversation; do not use for social or headless delivery.
---

# Canvas

Use `render_ui` only when the current environment can display A2UI surfaces. Prefer a
normal text response for simple answers, one-off confirmations, social channels, and
headless automation.

## Two ways to render UI

1. **Inline ```` ```a2ui ```` block (preferred for one-shot prose-interleaved visuals)**:
   Embed a fenced ```` ```a2ui ```` JSON block directly inside your normal reply whenever you
   want a chart, KPI strip, comparison card, timeline, image gallery, or interactive HTML
   simulator interleaved with prose. Zero tool-call round-trips, streams progressively as
   tokens arrive, and stays out of the tool activity rail.
2. **`render_ui` tool (for persistent or repeatedly updated surfaces)**:
   Use `render_ui(target="canvas")` for a side-panel dashboard or live progress view kept
   in view and updated in place across turns via `surface_id`, or when you need strict
   server-side validation feedback on a complex multi-step form.

## Workflow (when calling `render_ui`)

1. Choose a stable `surface_id` that describes the content.
2. Leave `target` as `inline` (the default); the user can pop a surface out to the side
   panel or fullscreen. Use `target="canvas"` only for a surface kept in view and
   updated while the conversation continues, such as live progress or a dashboard.
3. Build the smallest component tree that communicates the result, laid out for a
   narrow column (roughly 360-700px): stack rather than spread wide.
4. Reuse the same `surface_id` to update an existing surface.
5. Set an `action` on every button and form; use `context` for stable identifiers.

Use typed components for semantic displays and local client-side exploration (KPI
`metric` tiles with sparklines, native `chart` visualizations, `callout` insights,
`timeline` milestones, copyable `kv` specs, sortable/searchable tables, `tabs`,
`collapsible` sections, forms, buttons, progress) and `html` only when you need custom
interactive physics, sliders, calculators, or bespoke graphics.
Read `references/components.md` before building a non-trivial tree, custom HTML
visualization, or multi-step form; it has copyable JSON for each.

## Constraints

- `component` is one JSON **object**, never a string: `{"type": "card", "children": [...]}`.
  Every node, including each entry of `children`, is an object with a `type`. Children
  are objects, never indexes or ids such as `[0, 1]`.
- Put every field inside `component`; do not spread `type` or `children` beside `surface_id`.
- Use `content` for text and `label` for buttons or badges; never invent a `text` field.
- If a call is rejected, fix the exact fields named in the error and call again. Do not
  switch a simple form or table to `html` just to get past a validation error.
- Keep action names stable and specific because they return to the conversation as
  `[canvas: <action>]` events.
- Design for **good defaults**: the initial rendered state must already communicate the
  answer cleanly even if the user never clicks a tab, expands a section, or filters a table.
- Prefer local client-side interactivity (`table` with `sortable`/`searchable`, `tabs`,
  `collapsible`) over round-tripping to the agent for view switching or filtering.
- Show pictures when the subject is something people look at: places, products, designs,
  people, generated images. Start a `card` with an `image` and it becomes the card's cover;
  put two or three such cards in `columns` to compare options side by side. Use only
  pictures you found, generated, or were given: a file path from this conversation or a
  URL you have seen work. Never guess an image URL.
- Mix forms instead of repeating one: a cover, a short line of text, then a chart or
  `kv`, reads better than a wall of `metric` tiles.
- Do not render a choice UI merely because options exist. Use it when clicking is
  meaningfully easier or less error-prone than replying in text.
- Treat HTML as untrusted, offline presentation code. A strict CSP blocks all external
  network requests (no remote CDNs, `fetch`, or remote images); keep scripts, styles, and
  SVGs inline, style with the injected `--suzent-*` CSS variables so light and dark mode
  adapt automatically, do not include secrets, and use `postMessage` only for minimal JSON
  action payloads.
- If `render_ui` reports that canvas is unavailable, continue with an equivalent text
  response rather than retrying the same call.
