---
sidebar_position: 2
title: Notebook
description: The Obsidian-compatible knowledge vault your agent researches, writes, and tidies.
---

# Notebook

Your agent keeps a second kind of memory: a **notebook**, an Obsidian-compatible
folder of Markdown pages it researches, writes, and tidies itself. Conversation
memory records facts about *you*; the notebook holds knowledge about the *world* —
papers it read, tools it compared, projects it is tracking.

> The pattern comes from Andrej Karpathy's
> [LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f), which is
> why you will occasionally see it called that.

## Where it lives

By default the notebook is a folder in your data directory. To move it or use
an existing Obsidian vault, open **Settings → Memory System → Change
location…** (see [Keeping memory in a synced folder](./README.md#keeping-memory-in-a-synced-folder),
or [Configuration](./configuration.md#where-the-notebook-lives) for manual
config).

Inside Suzent, open **Memory → Vault** to browse pages, follow `[[wikilinks]]`
and backlinks, and inspect or restore per-page version history. Because the
vault is ordinary Markdown on disk, Obsidian, any text editor, and Git all work
on it directly too.

## How it's organised

```text
notebook/
  schema.md          # The rules of your vault — edit this to change how pages are filed
  index.md           # Catalog of pages the agent has written
  sovereign-brain/   # What the agent carries into every conversation (MEMORY.md, user.md, persona.md, config/, skills/)
  0_Inbox/           # Raw material you dropped in, waiting to be processed
  1_Projects/        # Active work: roadmaps, meeting notes, TODOs
  2_Wiki/            # The knowledge layer
    Concepts/        #   evergreen ideas
    Experience/      #   lessons learned from past work
    Literature/      #   one page per paper or article
    Syntheses/       #   comparisons and overviews
    Entities/        #   specific models, datasets, tools, people
  3_Personal/        # Long-term facts about you (written by consolidation)
  4_Assets/          # PDFs and images — never modified
  5_Archives/        # Finished or inactive work
```

**`schema.md` is yours to edit.** The agent reads it before every notebook operation, so
renaming a folder or adding a filing rule there changes what it does next time. It is
seeded once when the vault is created and never overwritten afterwards.

Drop a PDF or a clipping into `0_Inbox/` and the agent will file it on its next pass.

## Notebook vs. conversation memory

| | Conversation memory | Notebook |
|---|---|---|
| **Holds** | Facts about you, extracted from chats | Knowledge pages, written deliberately |
| **Where** | Each computer's daily logs in `.state/devices/`, then filed into pages | your notebook folder |
| **Written by** | Automatic extraction every few exchanges | The agent, using file tools |
| **Found by** | Semantic search | Links, file search, and semantic search |

The two meet in one place: consolidated facts about you end up as pages under
`3_Personal/`. See [How memory is tidied](./README.md#how-memory-is-tidied).

## Tidying

When there is nothing new to consolidate, the agent audits the notebook instead —
contradictions between pages, broken links, orphaned pages, knowledge that has gone
stale. Nothing is deleted; pages are corrected or marked deprecated.

You can also just ask it to research something and write it up; that lands in `2_Wiki/`.
