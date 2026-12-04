---
name: ingest-skill
description: Compile unprocessed raw sources into the notebook knowledge base, ensuring dynamic knowledge is separated from static project files.
---

# Ingest Skill

A deliberate synthesis operation. Read everything first. Think before writing.
Synthesize — do not transcribe.

---

## Step 1 — Read schema.md

Read `schema.md` from the notebook root completely before doing anything else. Accept
`SCHEMA.md` only when that is the actual filename.

Notebook root by execution mode:
- Sandbox Mode: `/mnt/notebook`
- Host Mode: `${MOUNT_NOTEBOOK}` (if mounted)

Memory root (this computer's daily logs) is `.state/devices/<this computer>/logs`
inside the notebook root. The memory section of your system prompt gives its full
path. Never read another computer's folder under `.state/devices/`: that computer
files its own logs.

The schema defines:
- The vault's folder structure (e.g., Projects vs. Wiki/Concepts).
- Where new synthesized pages should be placed.
- What page types and index categories to use.
- Any additional conventions specific to this vault.

Everything you do in subsequent steps must follow the schema.
If the schema enables the OKF-inspired profile, read `okf.md` before writing pages.

---

## Step 2 — Identify unprocessed sources

**Daily logs:** Suzent's tidy-up consolidates them on its own and tracks how far it got.
Process them here only when the user asks, and only the dates they name.

**Inbox files:** unprocessed = all files in `inbox/` under the notebook root. Step 9 moves
each one out once it is processed.

If nothing is unprocessed, report and stop.

---

## Step 3 — Explore the existing vault

Run GlobTool across the notebook to understand what already exists.
Read `index.md` to know what synthesized pages are already cataloged.

You cannot make good decisions about what to create or update without this picture.
A page created in ignorance of the vault will be a duplicate or an orphan.

---

## Step 4 — Read all unprocessed sources in full

Read every source completely before writing anything.

For daily logs, read for substance: what is the user working on, what decisions were made,
what problems were encountered, what topics appear repeatedly?

For inbox files: read the full document and note the main topics, key arguments, and named entities.

---

## Step 5 — Decide what to create or update

**CRITICAL: Separate Knowledge from Projects (Dynamic vs. Static)**
If a general concept is found within a specific project or document, **do not lock it inside the project folder**. Extract it into a global Wiki/Concepts page and link to it using the schema's link style.

**Personal facts about the user** (preferences, profile, working style, decisions about the user) go to `3_Personal/`, not `2_Wiki/`.

For each significant topic, ask:

**Does it already exist in the vault?**
If a folder or file already covers this topic, do not create a parallel page.
Update the existing file, add a new file inside the existing folder, or simply link to it.

**Is a new synthesized page warranted?**
Only create one if:
- It is a cross-cutting synthesis spanning multiple existing areas.
- It is a concept or comparison with no natural home in the vault.
- It is a summary of an ingested external document (Literature).
- The topic is significant and likely to recur.

**Where does it go?** Follow schema.md.

---

## Step 6 — Write or update pages

Use exactly the frontmatter required by the vault's `schema.md`. Do not add a second,
hard-coded template when the schema defines different fields.

**When processing Literature/Papers:**
Do not just write a generic summary. Extract specific dimensions:
- **Key Claims:** Falsifiable/core arguments.
- **Methodology/Innovations:** What is novel?
- **Contradictions:** How does this conflict with or support existing vault knowledge?

**Updating an existing page:**
- Read it fully first. Do not duplicate what is already there.
- Preserve schema-required sections and frontmatter fields.
- Rewrite an overview only if understanding has materially changed.
- Update sources, dates, and related links only in the form required by the schema.

**Creating a new page:**
- Follow the schema's page structure exactly.
- Write substantive synthesis rather than a stub or source transcription.
- Add related links when the schema requires them.

After writing all pages, check cross-references: if page A links to page B,
should page B link back? Add reciprocal links only when the schema and local style
support them.

---

## Step 7 — Update index.md

Add entries only for new synthesized pages you created.
Do not add existing vault pages that were merely updated.
Use the categories defined in schema.md. Update page count and date.
Write meaningful one-line summaries — not just the page title.

---

## Step 8 — Report what changed

Tell the user which pages you created and updated, and from which sources. Do not write a
log file: Suzent records the change in the vault's history.

---

## Step 9 — Archive inbox files

Move processed text/markdown files to the processed inbox folder.
**For Immutable Assets (PDFs, PPTXs, Images):** Move these to the dedicated `Assets/` folder. They are Ground Truth and must never be modified. Use relative paths or Obsidian attachment syntax to reference them in your markdown.
