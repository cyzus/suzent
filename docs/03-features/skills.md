---
sidebar_position: 4
title: Skills
description: Teach your agent new know-how with portable SKILL.md packages, install community skills, or write your own.
---

# Skills

**Sovereign mind.** Skills are knowledge you author and own. They are Markdown
files in your own folders, not a feature a platform grants and can take away,
so they keep working when you change models or providers. See
[what makes an agent sovereign](https://suzent.com/sovereign).

A **tool** lets the agent *do* something, like run a command. A **skill**
teaches it *how* to do something well: a workflow, a house style, the steps for
a particular system. The agent sees a one-line description of each enabled
skill and reads the full instructions only when a task calls for them. To pick
a skill yourself, type `/skill <name>` followed by your task; see
[Slash commands](../07-reference/slash-commands.md#skills).

## Built-in skills

| Skill | What it teaches |
|---|---|
| `notebook` | Keep your [notebook](./memory/llm-wiki.md) organized according to its `schema.md`. |
| `suzent-automation` | Create and manage [scheduled tasks and heartbeats](./automation.md). |
| `suzent-canvas` | Show tables, forms, and dashboards in the app. |
| `suzent-devices` | Use your [paired devices](./nodes.md) and other Suzent agents. |
| `social` | Format replies well for Telegram, Slack, Discord, Feishu, and WeChat. |
| `suzent-skill-creator` | Write a new skill, or improve an existing one. |
| `suzent-skill-installer` | Install a skill from a Git repository, ZIP link, or GitHub `owner/repo`. |

## Managing skills

Open **Plugins** in the app's navigation and pick the **Skills** tab to see
every skill Suzent found. Click a skill to read it, and use its switch to turn
it on or off. The same page lists the connections (MCP servers) and plugins you
have installed. **Browse** finds new plugins and connections to install.
It doesn't list skills; see [Adding skills](#adding-skills) for how to get new
ones. After adding or editing skill files, click the refresh button, or choose
**Add → Local skill**.

Built-in skills and skills in the project you are working in start switched on.
Skills Suzent finds in your home folder, such as `~/.claude/skills/` or
`~/.codex/skills/`, usually belong to other agents, so they start switched off
until you turn them on. Your choices apply to every chat on this computer.
Each computer keeps its own on and off choices, even when your skills sync.

## Adding skills

**Ask the agent.** The quickest way is to say "install the skill at
github.com/owner/repo" or "create a skill for how I like release notes
written". The built-in installer and creator skills take it from there.

**Or add a folder yourself.** A skill is a folder containing a `SKILL.md`
file. Put it in your memory vault's `sovereign-brain/skills/` folder to use it
on every computer that shares the vault, or in `~/.suzent/skills/` to keep it
on this computer only (see below):

```text
sovereign-brain/skills/
└── release-notes/
    ├── SKILL.md          # Required
    ├── scripts/          # Optional helper scripts
    ├── references/       # Optional longer documents
    └── assets/           # Optional templates, images, data
```

`SKILL.md` starts with a short header, followed by plain Markdown instructions:

```markdown
---
name: release-notes
description: Write release notes in our house style. Use when drafting or editing release notes.
---

# Release notes

## Style

- Lead with what changed for users, not how.
- Group changes under Added, Changed, and Fixed.

## Checklist

- Link each item to its pull request.
```

The `description` decides when the agent reaches for the skill, so say both
what it does and when to use it. Keep the body short and practical, and move
long material into `references/`.

### Skills that need a certain computer

If a skill only works on some systems, or needs a program installed, say so in
the header with `requires`:

```markdown
---
name: mail
description: Read and send email with himalaya.
requires:
  os: [mac, linux]
  bins: [himalaya]
---
```

`os` takes `mac`, `windows` and `linux`. `bins` lists programs that must be on
the computer's `PATH`. On a computer that doesn't meet them, the skill stays
in the list, greyed out, with the reason, such as "This computer is missing
himalaya", and the agent doesn't see it.

## Drafts from your lessons

When several lessons in your notebook add up to a procedure the agent would
follow again, such as how releases are made in one tool, the memory
[organizer](./memory/README.md) can write a skill from them. It arrives as a
draft that is switched off, and the agent doesn't see it until you turn it on.
New drafts wait at the top of the Memory page's **Organize** tab, where you can read,
turn on or delete each one. They are also marked **Draft from your lessons** in
the **Skills** tab. If you delete one, the organizer won't draft from the same page again. It never
changes a skill you already have.

## Your skills sync with your memory

Your own skills live in your memory vault, in its `sovereign-brain/skills/`
folder, where you can open and edit them like any other file. Wherever the
vault goes, they go: syncing the vault through a Git repository or a synced
folder brings the same skills to every computer. Memory treats each skill
folder (one with a `SKILL.md`) as a skill, not a note: it isn't searched as
memory and the agent doesn't tidy it up.

Skills in `~/.suzent/skills/` stay on this computer only; Suzent never moves
them. If one has the same name as a skill in the vault, the one on this
computer is used here. In the Plugins page these show **This computer** as
their source.

## Where Suzent finds skills

- **Bundled** skills that ship with Suzent.
- **Plugin** skills brought in by enabled [plugins](./plugins.md).
- **User** skills in your memory vault's `sovereign-brain/skills/` folder.
- **This computer** skills in `~/.suzent/skills/`, used on this computer only.
- **Repository** skills in the project you are working in: a `skills/` folder,
  or `.claude/skills/`, `.agents/skills/`, `.codex/skills/`, or `.grok/skills/`.
  Skills written for other agents that use the same `SKILL.md` format work as
  they are.
- **Home** skills in the same folders under your home folder, for example
  `~/.claude/skills/`. These start switched off.
- **Custom** folders listed in the `SKILLS_DIR` environment variable.

Suzent also follows `AGENTS.md` and `CLAUDE.md` files in your working directory
and its parent folders, the same way other coding agents do. The chat sidebar's
**Context** tab shows which instructions are in effect.

## Troubleshooting

**A skill doesn't appear.** Check that the file is named exactly `SKILL.md`,
that the header has both `name` and `description` between `---` lines, then
click the refresh button on the **Plugins** page (or choose **Add → Local
skill**).

**The agent never uses a skill.** Make sure it is enabled, and make the
`description` more specific about when it applies.
