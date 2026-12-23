---
slug: intelligent-ui
title: "When the Best Answer Isn't a Paragraph"
description: "Suzent can now draw charts, sortable tables, timelines and small working tools inside a reply, as it writes. How Intelligent UI streams from half-finished JSON, what your clicks do, and how agent-written HTML is kept offline."
authors: [suzent]
tags: [architecture, ui, canvas, streaming]
date: 2026-12-23T12:00:00
---

Ask an agent how your running went this autumn and you will probably get three
paragraphs with twelve numbers in them. The numbers may all be right, but you
still have to picture the trend yourself.

Suzent can now answer that question with the trend drawn in. The reply opens
with a sentence, shows the figures and a chart, points at the weeks worth
worrying about, and carries on in prose. We call this **Intelligent UI**: the
agent picks the form of the answer along with the words.

<IntelligentUIStreamDemo />

Pick another example above and watch it get built. Everything in this post that
looks clickable is.

<!-- truncate -->

## How we got here

It took about a year and a half. Suzent started as a chat page that could only
answer in text. Each step since then moved a decision about the interface from
us to the agent: first what goes in a panel, then what the panel looks like,
and now where in the answer it belongs.

Here is the same question at every step along the way.

<IntelligentUIHistoryDemo />

The biggest turn was in October. Until then the Canvas opened beside the chat,
so the agent talked in one place and showed things in another. Moving panels
into the reply made it obvious what was still missing: they had to arrive as
quickly as the words around them.

## It is part of the reply

Suzent has had a [canvas](https://suzent.com/docs/features/tools/interaction)
for a while. To use it, the agent calls a tool, the tool checks the panel, and
the panel appears. That works well for a dashboard. For one small chart in the
middle of an explanation it is slow, because the agent has to stop writing,
make the call, wait for the result and pick up its thread again.

Now the agent can write the interface straight into its answer, as a fenced
block of JSON between two paragraphs:

````markdown
Portland is slightly warmer on Sunday.

```a2ui
{
  "type": "columns",
  "children": [
    {"type": "metric", "label": "Seattle", "value": "53°F"},
    {"type": "metric", "label": "Portland", "value": "56°F", "delta": "+3°F", "trend": "up"}
  ]
}
```
````

The desktop app draws the block where it stands. There is no tool call, and
the explanation stays next to the thing it explains.

## Drawing from half a sentence of JSON

Replies arrive a few characters at a time, and JSON is invalid until its last
bracket. Waiting for that bracket would leave a blank space exactly where the
answer should be.

So on every update Suzent repairs what it has. It closes the open strings and
brackets, drops a trailing key that has no value yet, and draws every
component that is already usable. Figures appear one after another, and a chart
gains bars as its numbers come in. The demo at the top works the same way: hit
**Replay** and compare the raw JSON in the black panel with what is already on
screen.

Here are three moments from Suzent's own desktop components:

<img src="/img/intelligent-ui-streaming.png" width="1300" alt="The same block at three moments. First two figures, the second still without its trend line. Then all three figures and a chart with half its bars. Finally the full chart and the warning below it. The raw JSON received so far is shown above each stage." />

Two cases need different handling. A half-written HTML page would reload with
every update, so it gets a quiet placeholder until it is complete. If the
finished block turns out not to be a valid interface, you see it as an ordinary
code block and nothing the agent wrote is lost.

## Twenty building blocks

The agent doesn't design most of these interfaces from scratch. It assembles
them from twenty components:

| For | Components |
| --- | --- |
| Showing data | figures with trend lines, charts (bar, line, area, donut), tables, progress bars |
| Explaining | text, callouts, timelines, fact sheets with copy buttons, lists, badges, images |
| Arranging | cards, columns, stacks, tabs, collapsible sections, dividers |
| Asking | buttons, forms |
| Everything else | a self-contained HTML page |

The agent says "a bar chart with these values", and the app decides what a bar
chart looks like. Because of that, a chart matches the rest of Suzent, follows
dark mode, and can be drawn with native controls on a phone.

Describing those blocks to models took some care. Components can contain other
components, and some model providers reject a tool whose description refers to
itself. When we left the description open instead, models guessed: Claude models
sent the whole interface as one long string, and Gemini models sent `[0, 1]`
where the child components belonged. The canvas tool now gives every provider
the same flat description. If a call is still wrong, the error names the exact
field to fix.

## Some clicks are free, others are messages

Sorting a table shouldn't need a language model. These things happen entirely
in the app, at once and without using a token:

- sorting and filtering a table
- switching tabs and opening sections
- hiding a series in a chart, or reading a value by hovering over it
- copying a value from a fact sheet

Buttons and forms are for the clicks that need the agent. They go back into the
conversation as a message with the details attached, so "Take the 08:30"
reaches the agent as that choice, for that train. You don't have to type out
which row you meant.

Try both kinds and watch the two counters:

<IntelligentUIClicksDemo />

## When the blocks run out

Some answers want something nobody built a component for, like a savings
calculator with three sliders or a small physics simulation. For those the
agent writes a complete HTML page, and Suzent runs it inside the chat. Move the
sliders, launch something into orbit, then let the last page try to misbehave:

<IntelligentUISandboxDemo />

Code a model has just written, possibly after reading a stranger's web page,
should not be trusted with much. So the page runs in a sealed frame:

- **It can't see the app.** It has no access to Suzent's page, cookies or
  storage.
- **It can't load or fetch anything.** A strict content policy blocks requests,
  remote scripts and remote images. Everything the page uses has to be inside
  it.
- **It has one way to talk back.** It can send a named action to the chat, the
  same way a button does.

The frame also receives Suzent's colours and fonts. When you switch to dark
mode the page is told about it and isn't reloaded, so your sliders stay where
you put them.

## Keeping it around

An interface starts in the reply, but it doesn't have to stay there. You can
move it to the **Canvas** tab in the side panel and keep it in view while you
talk. What you typed or selected moves with it.

For something that changes while the agent works, such as a progress board, the
agent can put it in the side panel from the start and update it in place. You
keep chatting, and the panel keeps moving.

<IntelligentUIBoardDemo />

From the Canvas you can also save it as a web page in your project's
`artifacts/canvas/` folder.

## Most answers are still text

A yes or no doesn't need a card around it. The agent's instructions say to use
an interface only when it makes the answer clearly easier to use, and to make
the first view useful even if you never click anything.

There are limits today:

- **Blocks written into a reply are drawn on the desktop.** The phone apps draw
  interfaces the agent sends through the canvas tool, but not yet the ones
  streamed inside its text.
- **Chat apps get words.** Telegram, Slack and the others can't show these
  interfaces, so the agent is told to answer in text there.
- **A saved page is a snapshot.** Buttons and forms are left out, and charts
  are saved as tables of their values.
- **A clean chart can still be wrong.** The agent chose the numbers, so check
  them as you would in a paragraph.
  [Citations](/blog/invisible-citations) help with that.

## Try it

Intelligent UI is in Suzent desktop 0.34.2. The new components reach the phone
apps with mobile 0.16.2, the next mobile update. There is nothing to set up. Ask for something that has a shape:

- "Compare these three laptops, and let me sort by price."
- "Show my spending by month from this spreadsheet."
- "Make me a calculator for paying off this loan early."

If you want a picture and get a paragraph, say so. "Show me" is usually enough.

---

[Canvas docs](https://suzent.com/docs/features/tools/interaction) ·
[How it works](https://suzent.com/docs/developing/architecture/canvas) ·
[Source](https://github.com/cyzus/suzent) (Apache-2.0)
