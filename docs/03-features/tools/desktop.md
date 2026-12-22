---
sidebar_position: 14
title: Desktop apps
description: Let the agent see and operate native apps on your computer, by voice or in a chat. Off until you turn it on.
---

# Desktop apps

The agent can look at a native app the way a person would (buttons, menus,
text fields) and then click or type. It reads each window's list of controls
from the operating system's accessibility interface, together with a
screenshot of the same window. It is not the [browser](./browser.md) tool.

This is off until you turn the Desktop plugin on.

## Turn it on

1. In Suzent, open **Plugins** (**Browse → Plugins**) or **Settings → Plugins**
   and install **Desktop**. From a terminal, `suzent plugin install desktop`
   does the same thing. Installing it downloads the driver it uses
   (cua-driver, pinned to one version). Removing the plugin turns desktop
   control off.
2. On a Mac, grant Suzent **Accessibility** and **Screen Recording** in
   System Settings when it asks.

The Desktop tool then shows up with your other tools. It is not in the set
that new chats enable on their own; tick it, or let the agent pick it up when
a task needs it. You can still deny it for one chat.

## What the agent can do

The agent looks at a window and gets a numbered list of its controls, then
acts on them by number, by name, or by describing them ("the blue Save
button"). When a control isn't in the list, Suzent finds it in the screenshot
with your **Vision** model (see [Model roles](../../04-models/model-roles.md)).
The agent can run up to 12 steps in one go, such as opening an app, clicking
through a menu and typing.

After each step Suzent checks whether the screen changed and tells the agent
when nothing happened, so it doesn't assume a click worked. If the same steps
change nothing twice, a third try is refused and the agent has to try
something else or tell you what's in the way.

Looking (a screenshot, the list of windows, finding a control, or checking
whether something worked) runs on its own. Clicking, typing, opening or
closing an app, and anything else that changes the desktop asks you first,
using the same [permission modes](./human-in-the-loop.md#permission-modes)
as other actions:

| | **Ask** | **Smart** | **Full Access** |
|---|---|---|---|
| Look at the screen, windows, or a control | Runs | Runs | Runs |
| Click, type, open, close, or change a window | Asks | Reviewer | Runs |

In the background, where nobody can answer, a change the reviewer does not
clear is refused.

## Watching it work

Where it can, the agent works on the window in the background: your own
pointer stays where it is and the window you're using stays in front. If an
app only reacts to real input, Suzent moves your pointer for that step and
puts it back afterwards.

In the desktop app, a see-through layer over your screen shows where the
agent points and what it does. Press **Ctrl+Shift+.** (**⌘⇧.** on a Mac), or
click **Stop action** on that layer, to stop it at once; **Hide overlay**
hides the layer.

## With your voice

With the Desktop plugin on, [voice mode](../../02-using/conversations.md#voice-mode)
can look at your screen and operate apps while you talk ("open Spotify and
play the first song"). Click **Let Suzent watch your screen** on the voice bar
to let it see your screen as you go; otherwise it takes a look only when it
needs one.

When you switch to another app during a call, a small 3D Suzent floats over
your screen with **Mute microphone**, **Stop action** while it is doing
something, and **End voice call**. Drag it where you like; double-click it to
put it back in its corner. It goes away when you come back to Suzent.

## Where it runs

Desktop actions always run on the computer where Suzent is running. They are
never sent into the [Docker sandbox](../filesystem.md#using-the-sandbox).
That container has no screen. Turning the sandbox on for shell commands does
not put a wall around the desktop: the agent is driving the apps you can see.

Screenshots and what the agent reads from windows can contain whatever is on
your screen. Treat them as private.

## Limits to know about

- **Your real desktop.** There is no separate desktop session and no undo for
  a click. Close or save work you care about before you let the agent drive
  an app.
- **Mac.** Without Accessibility the agent can't read or use controls, and
  without Screen Recording it can't take screenshots.
- **Linux.** It needs your graphical session with the accessibility bus
  running (`at-spi2-core`).
- **Apps that hide their controls.** Some apps and games don't report their
  controls to the operating system. The agent then works from the screenshot
  alone, which is slower and needs a **Vision** model.

If the tool reports that the desktop driver isn't installed, install the
Desktop plugin again from **Settings → Plugins**.
