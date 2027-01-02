---
sidebar_position: 1
title: Memory
description: How Suzent remembers you across conversations, where that memory lives, and how to change it.
---

# Memory

**Sovereign continuity.** Memory is where a sovereign AI agent keeps its self.
Suzent's memory is Markdown on your own disk, not rows in a vendor's database,
so you can read it, edit it, track it in Git, and carry it to another machine.
That is why switching models does not reset the agent that knows your work. See
[what makes an agent sovereign](https://suzent.com/sovereign).

Suzent remembers facts you've shared, your preferences, and context from past
conversations. Memory is on by default and needs no setup.

## How it works

**During a conversation.** Every few exchanges, or once a chat has been quiet for
about ten minutes, Suzent reads what was said since it last looked and picks out
anything worth keeping, such as a preference, a project detail, or a fact about
you. It adds those to that day's log. It saves facts, not whole conversations.
Reading several exchanges at once means that if you change your mind partway
through, only where you ended up is saved.

A fact about you is only kept when you said it yourself; something the agent
said or guessed is not. Each saved fact carries the words it came from, so you
can see why it was kept. Facts the agent read in a file or on a web page are kept
too, with where they were read. Scheduled tasks are left out of facts about you,
and so is anything that only matters today.
Facts are saved in the language you write in, so if you chat in Chinese, your
memory is in Chinese too.

**Overnight.** A background pass, the **organizer**, reads the new logs and
folds them into tidy pages: one page per topic, duplicates merged,
contradictions resolved. Saving stays fast during the day, and the tidying
happens later. The **Organize** tab on the Memory page shows how far it has got
and what it did last time, and has an **Organize now** button.

The organizer is also where lessons come from. It goes back to the conversations
in which something went wrong (a command failed, or you told the agent it got
something wrong), scheduled tasks included, and reads them, handing some to
helpers that read at the same time when there are many. When it finds what fixed the problem, even hours later or in
another chat, it saves what to do next time and where that applies, such as a
repository or a tool. A failure that was never fixed, or that will not happen
again, like an expired login, is not a lesson. When a lesson already in your
notebook comes up again, it is counted rather than saved twice; once a lesson
about a repository has come up three times, the organizer asks whether to add it
to that repository's agent instructions. If you turn the organizer off, a simpler
check during the day saves lessons instead, from a few messages at a time.

The organizer can only read what Suzent already looked at for memory in the last
90 days: chats you deleted, and anything said while memory was off, stay out of
reach. Each change it makes is recorded in the notebook's history with the
conversation it came from. If a day's log cannot be tidied after several tries,
it stays searchable and is tried again later on its own.

### See what it learned

When the organizer has learned something in the last week, the **Organize** tab on
the Memory page opens with a **Learned last night** (or **Learned lately**) card.
The count of new lessons on the **Memory** tab takes you there. Each line is one
lesson, with a link to the conversation it came from. Open a line to see what
was tried. If a lesson is wrong, choose **Withdraw** there: it leaves your
notebook, and Suzent won't learn it again.
[Skill drafts](../skills.md#drafts-from-your-lessons) wait in a list below,
where you can read them, turn them on or delete them.

### Memories behind a reply

The latest reply in a chat shows which memories Suzent was given for it, next to
its sources, such as **4 Memories** or **4 Memories · drew on a lesson learned on
December 25**. Open it to see them all, one line each, then open a line for its
full text and what you can do with it:

- **A fact** can be corrected with the pencil or deleted with the bin, and links
  to the conversation it came from. A deleted fact is not saved again.
- **A note** opens its page in the vault, where you can edit it.
- **A lesson** shows what was tried and where, and can be withdrawn.

**Drawn on** marks a memory when the reply runs a command it names or closely
follows its wording. That is a sign, not proof: a memory that helped in a less
direct way is listed without the mark.

There are two kinds of memory:

| | What it holds | Where |
|---|---|---|
| **Conversation memory** | Facts about you, gathered automatically | Daily logs in a folder of your notebook for each computer |
| **Notebook** | Knowledge pages, your profile and the memory map | `/mnt/notebook/` |

The notebook is an Obsidian-compatible vault. See [Notebook](./llm-wiki.md).

## Where your memory lives

```text
/mnt/notebook/           # Your notebook folder
  index.md               # Catalogue of every page, for you to browse
  2_Wiki/, 3_Personal/…  # Pages the agent files your memory into
  sovereign-brain/       # What the agent carries into every conversation
    MEMORY.md            # The map of your memory the agent always sees
    persona.md, user.md  # Editable profile notes
    config/              # Your settings, shared by your computers
    skills/              # Your own skills
  .state/devices/
    DESKTOP-1234/        # One hidden folder per computer, named after it
      logs/
        2026-08-24.md    # One log per day of newly noticed facts
```

These files are the real memory. Open them in any text editor. The search
index is rebuilt from them, so a line you delete here is gone.

Everything lives in the notebook folder, so that folder is all you need to back
up or carry to another computer. Each computer writes its daily logs to its own
folder under `.state/devices/` and files only those into the notebook pages,
usually within a day. The folder starts with a dot, so Obsidian hides it.

### Keeping memory in a synced folder

The notebook folder can live in a folder that OneDrive, iCloud Drive, Dropbox,
Syncthing or Nutstore keeps in step across your computers. Each computer files its
own conversations into the shared notebook, and keeps its daily logs in its own
folder, so the computers never write over each other's logs. The periodic review of the whole
notebook runs on whichever computer gets to it first, because each one reads in
the notebook when the last review ran.

When two computers change the same file before it syncs, the sync app keeps both
copies (for example `user (conflicted copy).md`). Suzent merges these on its next
tidy-up and removes the extra copy. For OneDrive, set the folder to **Always keep
on this device**: Suzent skips files that are only stored online.

Use one way of syncing a notebook at a time. If the folder is already synced by
one of these apps, do not also sync it with a Git repository (see below).

**Choosing the folder.** Open **Settings → Memory System** and use **Change
location…** under **Memory vault**. The card shows which sync app keeps the folder in
step, whether there are conflict copies or online-only files, and which computers
share the notebook and when each last tidied up. What happens next depends on the
folder you pick:

- **An empty folder.** Your notebook moves there.
- **A notebook another computer made.** Choose **Merge in** to keep memory from
  both, or **Use only that vault**. Merging never overwrites anything: a page
  that differs is kept next to the original as a copy and merged at the next
  tidy-up.
- **An Obsidian vault or any other folder.** The whole folder becomes your
  notebook. Your notes there are read in too, and this computer's memory is
  copied in.

If the old notebook was Suzent's default folder, it is kept as a backup in
Suzent's data folder (`notebook-backups/`). A folder you chose yourself stays where
it is, because other computers may still use it.

On a new computer, the last screen of setup asks whether you used Suzent on
another computer. Choose your notebook folder there and the new computer starts
with the memory you already have.

### Syncing with a Git repository

Instead of a synced folder, your computers can share the vault through a
private Git repository. Each computer keeps the vault in a local folder, and
they share one history: you see every computer's changes in the vault's
history, with the computer that made them.

Open **Settings → Memory System** and, under **Sync with a Git repository**,
choose **Use a private GitHub repository** (Suzent signs you in to GitHub and
creates a private `suzent-vault` repository) or **Use another Git address** for
your own server, such as a NAS or a Gitea or GitLab instance, using this
computer's SSH key. Do the same on your other computers: each one merges its
memory into the shared vault. A page that both had with different text is kept
as two copies and merged at the next tidy-up; nothing is overwritten.

Suzent then syncs on its own: when it starts, about half a minute after memory
changes, and every ten minutes to pick up your other computers' changes. It
waits while a tidy-up runs. When two computers changed different parts of a
page, the changes are combined. When they changed the same lines, the memory
organizer merges the page, reading what each computer changed and why; if it
cannot, both versions are kept and merged at the next tidy-up. Sync never stops
because of a conflict.

Your own [skills](../skills.md) and settings live in the vault too, so they
travel the same way. Each computer keeps its own choice of which skills are
switched on. API keys never go into the vault; your computers pass them to each
other directly. See [Sync between computers](../github-sync.md).

A few things to know:

- **Only one way of syncing.** A vault in OneDrive, iCloud Drive or another
  synced folder cannot also use a Git repository; move it to a local folder
  first. A folder that already has its own Git repository (for example from the
  Obsidian Git plugin) cannot be used either.
- **Keys are held back.** Before uploading, Suzent looks for API keys and other
  secrets in the changes. If it finds one, nothing is uploaded and the settings
  card shows where. The history is never rewritten, so deleting the key from the
  page does not keep it from being uploaded: change the key with its provider,
  then choose **Upload anyway**.
- **Large files stay local.** Files over 20 MB, such as videos, are not added to
  the history, so they do not reach your other computers this way.
- **GitHub can read a GitHub repository.** A private repository is hidden from
  other people, but not from GitHub. If that matters to you, use your own server.
- **Stop syncing** keeps the vault and its history on this computer; it just
  stops sharing them.

### History

Suzent keeps a history of your memory vault on each computer, so you can see
what changed and when. The organizer records each change it makes as its own
entry, saying what changed and why, and ends each tidy-up with an entry that
sums it up. Each chat turn that changed your memory is one entry, naming the
chat. Edits you make yourself, in Obsidian or any other app, and files synced
from your other computers get their own entries, marked as made outside Suzent.

The organizer reads this history too, using git when your computer has it.
Before it rewrites a page you edited, it checks what you changed and keeps your
edit. If it makes a page worse, it can put the page back the way it was. Entries
are only ever added, never removed: if a run rewrites the history, Suzent joins
the old entries back in. If a tidy-up is cut short (it may run for up to 30
minutes), the changes it had already recorded stay and its unfinished edits are
undone; it picks the same logs up again next time.

The history lives in Suzent's data folder, not in the vault, so your sync app
never touches it.

### Browsing the vault

Open **Memory → Vault** to read your vault inside Suzent. The left side lists
its folders and notes, and the search box finds pages by name or text. Other
files, such as scripts or attachments, are hidden until you click **Show other
files** at the bottom of the list. Links between pages work like in Obsidian.
The buttons at the top right of a page open the pages that link to it, its
history, and the page in Obsidian. The history shows who changed the page (a
chat, a tidy-up, or you), on which computer, and what changed. **Restore this
version** puts a page back the way it was; the version it replaces stays in the
history. Pages are read here and edited in Obsidian or any editor.

### MEMORY.md is a map

`MEMORY.md` is loaded into every conversation. It is a short list of links,
one per notebook page, each with a few words on what the page holds:

```markdown
- [[3_Personal/Preferences]] - how you like answers, tools, and formatting
- [[2_Wiki/Experience/Release checks]] - what went wrong in past releases
```

The facts themselves live on those pages, so the map stays small (30 lines by
default). If the file is missing, Suzent drafts one from your page titles;
after that it is yours, and the organizer keeps its links current.

`user.md` is for what the agent needs in every conversation, such as your name,
your language and how to address you. Schedules and the state of a project do
not belong there, and other facts about you go on a `3_Personal/` page.

## Managing what's remembered

The **Memory** view in the app lets you browse, search, and delete what has
been saved across four tabs:

- **Memory**: your editable core blocks (`persona.md`, `user.md`, and
  `MEMORY.md`) alongside color-coded memory cards with search, filters, and
  links back to the conversation or source file each memory came from.
- **Vault**: a read-only browser for your notebook pages, `[[wikilinks]]`,
  backlinks, and per-page version history (see [Browsing the vault](#browsing-the-vault)).
- **Organize**: shows how far the organizer has caught up, what changed in the
  last tidy-up, and an **Organize now** button.
- **Logs**: the daily logs of facts the agent took from your conversations,
  one per day. Pick a day on the calendar, or step through them with the
  arrows.

To see what memory did in the chat you are in, open the overview in the right
sidebar and expand **Memory**. It lists the latest facts saved from this chat
(corrections are marked **Updated**). What the last reply was given is listed
[under the reply](#memories-behind-a-reply).

- **To forget something,** delete it in the panel. It disappears from search
  for good, even after a rebuild. The original daily log keeps the line as
  history.
- **To correct something,** edit it under the reply that used it, or just say the
  corrected version in a conversation.
  The organizer replaces the old fact, and keeps the old value under a
  **History** heading if it was true once.
- **When something is wrong,** say so ("that's not right, I never lived in
  Basel"). Suzent hides it from search straight away and will not save it
  again.
- **When the organizer is unsure,** for example two facts disagree, it writes a
  question instead of guessing. The agent may ask you a few of these when they
  come up naturally, and your answer settles them.

## How memory is tidied

Roughly once a day, the organizer reads logs it hasn't processed and, for each
fact, does one of four things:

- **Confirm**: the page already says this, so it raises the page's
  `confirmed` count. Facts you repeat often rank higher in search.
- **Sharpen**: the page says something vaguer, so it improves the wording.
- **Supersede**: the page is now wrong, so it corrects it.
- **Add**: the fact is new, so it writes it down.

Each page says what kind it is: facts about you, lessons from past work, or
general knowledge. The organizer files each kind where your notebook's `schema.md`
says, or beside existing pages of the same kind, or in the closest folder you
already have. In a new notebook that means `3_Personal/` for facts about you,
`2_Wiki/Experience/` for lessons, and `2_Wiki/` for knowledge. Your folders
don't have to match: the organizer never edits `schema.md` and never adds numbered
top-level folders. To steer it, say where each kind goes in `schema.md`.
The organizer never touches today's log, and an interrupted run is retried rather than
skipped. Everything it changed, and the facts it chose not to file, are in the
vault's [history](#history).

**Facts expire, gently.** Each fact about you gets a review date based on its
kind: never for identity, a year for preferences, six months for technical
setup, three months for goals, three weeks for passing context. After that
date, the organizer re-checks it against recent conversations. Expiry never deletes
anything; it only lowers how strongly an unconfirmed fact shows up in search.

When nothing new needs consolidating, the organizer audits the notebook instead,
looking for contradictions, broken links, orphaned pages, and stale knowledge.

**It tells Regent what deserves attention.** When a run turns up something worth
knowing now, the organizer sends [Regent](../../02-using/regent.md) one short
message: a [skill draft](../skills.md#drafts-from-your-lessons) it wrote, the same
failure coming back, a project that has gone quiet, or something notable it saw.
It can't message anyone else, and most runs send nothing. Regent decides whether
to tell you, and if you agree, it can start a session to act on it.

## Settings

Choose where your memory vault lives in **Settings → Memory System**. Its models are set in
**Settings → Model Roles**: the organizer uses the **Memory organizer** role, picking out facts
uses **Memory Extraction**, and memory search uses **Embedding** (see
[Model roles](../../04-models/model-roles.md)).

**Vector search** in **Settings → Memory System** is off by default. Off, memory works as
usual: facts are remembered, the notebook is kept tidy, and search matches words. Turn it on
to also search by meaning with the **Embedding** model. That costs an embedding call each
time your memory changes.

How often the organizer runs, where the notebook lives, and other tuning are in
[Advanced memory settings](./configuration.md).

Claude Code, Codex and other agents on your computer can search this memory too, and
save to it if you allow it. See [Use Suzent from other agents](../other-agents.md).

## Checking and tidying your memory files

Two commands help when memory has grown untidy:

```bash
suzent memory lint
```

```bash
suzent memory cleanup
```

`lint` lists what does not follow the rules above: a `MEMORY.md` that holds
facts instead of links, an overlong `user.md`, oversized pages. `cleanup` writes
suggested fixed versions next to your memory for you to read; it never changes
your files. See [Command line](../../07-reference/cli.md#memory).
