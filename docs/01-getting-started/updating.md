---
sidebar_position: 4
title: Updating
description: How to update Suzent, repair shortcuts, and what to check when upgrading an existing install across versions.
---

# Updating Suzent

:::note Installed from the Microsoft Store?
The Microsoft Store updates the Store build automatically, like any other Store app. In the Store build, the in-app updater and `suzent update`, `suzent upgrade`, and `suzent repair` are turned off. Your data in `~/.suzent` is kept across updates.
:::

How Suzent updates depends on how you installed it:

- **Desktop app (desktop installer or default terminal install):** updates itself automatically through the app's built-in updater. `suzent update` is not used.
- **Source checkout or an older installer:** updated from the command line with `suzent update`.

Your data stays in `~/.suzent` across all installation types and updates.

## Desktop app (built-in self-updater)

The standalone desktop packages—Windows (`Suzent-Setup-*.exe`), macOS Apple Silicon (`.dmg`), and Linux (`.AppImage` / `.deb`)—bundle the desktop shell and runtime together and update as a single unit through the app's built-in updater:

1. Shortly after launch and every 6 hours, the app checks GitHub Releases for a newer version—and automatically falls back to `https://dl.suzent.com/desktop` when GitHub Releases is unreachable.
2. When an update is available, it downloads in the background while you keep working.
3. The update installs automatically the next time you quit the app—or click the update icon in the title bar / **Settings → About** to restart into the new version right away.

To turn automatic updates off, uncheck **Update automatically** in **Settings → About**, or set `SUZENT_AUTO_UPDATE=0` in your environment. To override the fallback mirror URL—or disable fallback completely by setting it to `off`—set `SUZENT_UPDATE_MIRROR` or write the value to `~/.suzent/desktop/update-mirror`.

- **Why `suzent update` is disabled here:** because the desktop app ships a self-contained runtime, `suzent update`, `suzent upgrade`, and `suzent repair` refuse to run on bundled installs and direct you to **Settings → About** or the latest installer on the [downloads page](/downloads).
- **Portable or headless Linux installs:** if you installed the portable copy on a Linux server without a desktop UI via `setup.sh`, re-run the terminal install command to update it.

## Source installs and older installers (`suzent update`)

If you installed Suzent **from source** (`setup.sh --source`, `SUZENT_INSTALL=source`, or on a platform without a desktop package such as an Intel Mac or ARM Linux), or if you installed with the older Suzent installer (before the current desktop app), update from the terminal:

```bash
suzent update
```

- **Source checkouts:** `suzent update` updates the checkout and its environment (use `suzent update --dev` to follow `origin/main`).
- **Older installer:** `suzent update` updates Suzent and its desktop app together and rolls back automatically on failure. If an update was interrupted by a crash or power loss, run `suzent repair`. You can control its background auto-updates with `suzent auto-update off` (`on` / `status`) or `SUZENT_AUTO_UPDATE=0`.
- **Switching to the new desktop app:** if you are on a source install or the older installer on a supported platform, run `suzent migrate-to-desktop`. It stops running Suzent processes, installs the Electron desktop app, and migrates your background service and shortcuts while keeping all chats, memory, and settings in `~/.suzent`. (You can also download the package directly from the [downloads page](/downloads).)

For what changed in each release, see the
[changelog](https://github.com/cyzus/suzent/blob/main/CHANGELOG.md).

## Fix the app shortcut (source installs and the older installer)

For source checkouts and the older installer, `suzent shortcuts` creates or repairs menu and desktop entries:

```bash
suzent shortcuts                    # repair
suzent shortcuts --desktop          # also add a desktop shortcut
suzent shortcuts --no-menu          # remove the menu entry
suzent shortcuts --remove           # remove all shortcuts Suzent created
```

Your choices are remembered for future updates. Desktop installer packages manage their own Start menu, Applications, and `.deb` menu entries directly.

## Upgrading from an older version

A fresh install needs none of this. If you are upgrading an existing install,
find the version you are coming from and read the notes for every release
after it.

### Before v0.10.0: memory upgrade

Version 0.10.0 changed how memory is stored and tidied. Most of it happens
automatically, but a few things are worth knowing.

**The first run is slower and uses more embedding calls.** Suzent rebuilds its
memory search index once, re-reading every daily log and notebook page. If you
pay per embedding call, expect a one-time cost proportional to the size of
your memory.

**Check before deleting an old notebook folder.** If you moved your notebook to
your own folder (an Obsidian vault, for example), the default notebook folder
under `~/.suzent/notebook` may still contain real pages written during a run
that couldn't find your vault. It can look like an empty leftover. Compare it
with your real vault before deleting anything.

**Very old memories may only exist in the search index.** If you used Suzent
before memory was saved as Markdown, some memories exist nowhere else. Don't
delete them. With Suzent closed, run this from your Suzent folder to see how
many there are, and to copy them into your daily logs:

```bash
python scripts/retire_legacy_rows.py            # report only
python scripts/retire_legacy_rows.py --export   # save them to the daily logs
```

**Your existing `MEMORY.md` won't be overwritten.** `MEMORY.md` is now a short
map of links to notebook pages (see
[MEMORY.md is a map](../03-features/memory/README.md#memorymd-is-a-map)), and
Suzent no longer rewrites it. To convert an older file, run
`suzent memory cleanup`: it writes a suggested map and the other fixes next to
your memory for you to review, and changes nothing until you apply them.

**Expect a large diff in your notebook after the first few dreams.** Suzent adds
review dates and confirmation counts to existing pages. If your notebook is in
Git or a sync folder, that churn is expected. Local memory vault version history
lives outside the vault in `~/.suzent/notebook.git`, so cloud-synced folders
(such as OneDrive, iCloud, or Dropbox) are not corrupted by Git metadata.

**Search results may be ordered differently.** Facts you've confirmed often or
written yourself now rank higher, and outdated ones lower. Nothing is removed.

**Repeated facts no longer appear in daily logs.** A fact that only repeats
something already recorded is counted instead of written again. The counts are
kept in `.state/devices/<this computer>/confirmations.jsonl` in your notebook.
