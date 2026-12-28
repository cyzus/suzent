---
sidebar_position: 4
---

# Release guide

Suzent prepares independent release plans for three products:

| Product | Includes | Release PR | What merging does |
| --- | --- | --- | --- |
| `desktop` | Python backend, desktop UI, Electron app & installers (`desktop-installers.yml`), Cloudflare R2 mirror (`publish-r2`), Microsoft Store MSIX (`msix.yml`), and legacy Tauri/updater assets | `release/next` | Records the plan, creates `vX.Y.Z`, runs the desktop build/publication workflow (`build-desktop.yml`), mirrors installers to R2 (`https://dl.suzent.com/desktop`), and dispatches `msix.yml` (`publish=true`) for Microsoft Store submission |
| `mobile` | iOS and Android; one shared product version | `release/mobile` | Creates `mobile-vX.Y.Z`, publishes signed Android assets, rolls Android out on Google Play, and submits iOS to App Review, released automatically on approval |
| `browser` | Chrome/Edge extension | `release/browser` | Creates `browser-vX.Y.Z` and publishes the store-ready ZIP; store submission remains manual |

Mobile signing requires the `mobile-release` environment. See
[Mobile release distribution](mobile-releases.md) for credentials, recovery, and
acceptance requirements. Browser store submission remains manual.
Mobile and browser releases use `--latest=false`, so they never replace the
desktop latest release.

## Release notes come from PR titles

A feature PR adds nothing for a release. When it merges, its title becomes a line
in the notes of each product whose files it changed:

| Files | Product |
| --- | --- |
| `src/`, `frontend/`, `packages/suzent-bot-core/`, `src-tauri/`, `apps/desktop*/`, `apps/suzent-installer/`, `config/`, `plugins/`, `skills/`, `pyproject.toml`, `uv.lock` | desktop |
| `apps/ios/`, `apps/android/`, `packages/SuzentCore/`, `packages/mobile-contract/` | mobile |
| `packages/presentation/` and the scripts that generate shared assets | desktop and mobile |
| `extensions/browser/` | browser |

Test files count for none of them. `affected_products` in `scripts/release_plan.py`
is the full list.

The `type(scope):` prefix and the PR number are removed, so
`feat(mobile): switch computers from the chat list (#1205)` reads "Switch computers
from the chat list". Titles starting with `build`, `chore`, `ci`, `docs`, `refactor`
or `test` are internal: they ship with the next release, but are not listed and do
not start one. A change reverted before it ships is dropped along with its revert.

The title is read from the commit on `main`. Squash merging must therefore use the
PR title: set **Settings → General → Pull Requests → Default commit message** to
**Pull request title**. With GitHub's default, a PR holding a single commit is
merged under that commit's title instead.

## Every release is a patch unless you say otherwise

Nothing in a PR raises the version. A maintainer who wants a minor or major release
records an [override](#persistent-version-overrides); prefixes such as `feat` have
no effect on it.

## What happens after merging

On each push to `main`, **Refresh Release PRs** considers each product separately:

1. Read its current version and the main commit its last release was planned from
   (`source` in `.releases/state/<product>.json`).
2. Collect the changes merged since that commit. If none of them is user-visible,
   stop.
3. Merge main into the product's existing release branch or open one if needed.
4. Update only that product's version files, changelog, and ledger, then run CI.

Products are independent: shipping mobile first does not lose the desktop note of
a shared change. The ledger is recorded atomically with the release-plan merge, so
a refresh cannot open a duplicate release while the desktop tagging workflow is
still starting.

The desktop canonical version is `apps/desktop/package.json`, synchronized
across Python, npm, Cargo and installer manifests/locks. The mobile source remains
`packages/mobile-contract/version.json`; release preparation increments its stored
build number once and regenerates iOS/Android version settings. Repeated refreshes
do not keep incrementing it. Native CI retains its separate per-run build-number
allocation for debug test artifacts; store releases use the separate release
build-number range documented in [Mobile release distribution](mobile-releases.md).

## Automatic patch releases

**Auto Release** (`auto-release.yml`) merges the open release PR on a schedule:
desktop every day at 08:07 UTC, mobile every Monday at 10:07 UTC. It merges only
when the version is the next patch, every check on the PR passed, and the PR
contains the latest main. Otherwise it leaves the PR for the next run.

- To pause a product, add the `hold-release` label to its release PR or convert the
  PR to a draft.
- Minor and major releases, and every browser release, wait for a person to merge.
- To release at another time, merge the PR yourself, or run **Auto Release** by hand
  with the product.

Merging one product's release PR moves main, so the others are stale until they are
refreshed and pass CI again (about 20 minutes). Merging two in a row makes the second
one fail its validation without publishing.

When any release workflow fails, **Report Release Failure** opens an issue
assigned to the repository owner, or comments on the one already open.

## Review and release

Review the open product Release PR, its version, changelog, and CI results.
Merge using **Squash and merge** once it contains the latest main. CI verifies
that its versions, ledger and generated notes match the changes on main and
that no unrelated files were added to the release branch.

For desktop, `.release-assets-mode` remains `build` normally. Use `reuse` only
for a backend-only hotfix compatible with the previous desktop binaries. Any
incompatible API change or changed desktop assets requires `build`.

The desktop GitHub Release stays a draft until every required platform build,
asset upload, and checksum succeeds. Verify the published release, version,
notes, all desktop application and installer assets (Windows x64, macOS arm64,
and Linux x64), the `suzent-webui.zip` web UI
bundle (rebuilt from the tag in both asset modes), and `SHA256SUMS`. Do not manually
publish a partially populated draft.

Every desktop release also builds the Electron app's standard installers
(`desktop-installers.yml`, called with the tag): `Suzent-Setup-<version>-win-x64.exe`
(what Windows users download) and the `Suzent-<version>-win-x64.exe` package it
carries (what electron-updater installs),
`-mac-arm64.dmg`/`.zip`, `-linux-x86_64.AppImage` and
`-linux-amd64.deb`, with their blockmaps and the electron-updater feeds
`latest.yml`, `latest-mac.yml` (written per Mac architecture and joined by
`scripts/merge_mac_update_feed.py`) and `latest-linux.yml`. Each installer is
installed and started on its runner before it is attached, and `SHA256SUMS`
covers them.

Git-checkout installs keep updating through Git until a release carries a valid
`installer-migration.json` asset (`schema: 1`; an empty `{}` or malformed file
fails closed and skips migration). Eligible installs are gated by `min_version`,
`exclude_china_mirror`, and a local deterministic bucket (`0..99` persisted in
`~/.suzent/migration-bucket`) compared against each platform's `rollout_percent`
(start at `0`, or override locally with `SUZENT_MIGRATE_INSTALLER=0|1`). If
downloading or verifying the installer fails, the updater logs a warning and
falls back to an ordinary Git update; old launchers, `suzent` shims, and the old
background service are only removed after the new app installs successfully
(`~/.suzent` is shared, so data carries over). Linux unpacks the AppImage into
`~/.local/share/suzent/app`, the folder setup.sh uses, and points the `suzent`
command and the background service there; desktops whose AppArmor only lets
profiled apps use user namespaces (Ubuntu 24.04 and later) keep the Git install,
since an unpacked app has no profile for Chromium's sandbox.

The release workflow attaches `.releases/installer-migration.json` from the
tagged commit to every desktop release, so the policy carries over to each new
release. Change the rollout by editing that file in a PR; delete it to stop
attaching a marker. To change a release that is already out, upload the file by
hand (needs release write access):

```bash
cat <<'EOF' > installer-migration.json
{
  "schema": 1,
  "min_version": "0.18.0",
  "exclude_china_mirror": true,
  "platforms": {
    "windows-x86_64": {"rollout_percent": 0},
    "macos-aarch64": {"rollout_percent": 0},
    "linux-x86_64": {"rollout_percent": 0}
  }
}
EOF
gh release upload vX.Y.Z installer-migration.json --clobber
```

Removing the asset or setting `rollout_percent` back to `0` stops further moves.
Git-checkout users can also trigger migration explicitly with
`suzent migrate-to-desktop` (`--yes`, `--version <tag>`). Each completed move is
recorded in both `<old_root>/.suzent/migrated-to-installer.json` and the shared
`<data_dir>/desktop/migrated-from-source.json` marker for the desktop app's
first-run notice.

Once the release is published:

- **`publish-r2`** runs `scripts/sync_r2_release.py` to mirror the Electron
  installers, blockmaps, `SHA256SUMS`, and electron-updater feeds (`latest.yml`,
  `latest-mac.yml`, `latest-linux.yml`) to Cloudflare R2 at
  `https://dl.suzent.com/desktop`. It keeps the installers of the two newest
  versions, to stay within R2's 10 GB free tier, and the blockmaps of every
  version, so older installs can still update by downloading only what changed.
  To re-sync an already published release to R2
  by itself, dispatch **Build and Publish Desktop Release** with its tag and
  **`r2_only`** checked.
- **`msix.yml`** is automatically dispatched by `release-on-merge.yml` on the
  new `vX.Y.Z` tag with `publish=true` to build, smoke-test, and submit the
  Microsoft Store MSIX package (see `packaging/msix/README.md`).
- **`publish-npm`** copies the legacy release files into three
  npm packages, `@suzent/desktop-win32-x64`, `desktop-darwin-arm64`
  and `desktop-linux-x64`, each holding that platform's app
  and installer plus the web UI bundle and `SHA256SUMS`. npmmirror copies every
  npm package without review, so on a mainland China network legacy Git-checkout
  installers, setup scripts and `suzent update` download these packages from
  `registry.npmmirror.com` first and fall back to GitHub. The job publishes with
  npm Trusted Publishing, so no npm token is stored, and its failure never affects
  the GitHub release.
  To publish an already published release to npm by itself, run the **Build and
  Publish Desktop Release** workflow by hand with its tag and **npm_only** checked.

Trusted Publishing can only be configured on a package that already exists, so
the packages were created once by hand:

```bash
npm login
python scripts/pack_npm_release.py --bootstrap --publish npm-bootstrap
```

This publishes an empty `0.0.0` of each package, which every client ignores.
Then, on npmjs.com, open each package's **Settings → Trusted Publisher**, choose
GitHub Actions, and enter owner `cyzus`, repository `suzent` and workflow
`build-desktop.yml`, leaving the environment empty.

The three product branches may be reviewed and merged independently. When one
merges, refresh the others against main before merging it.

### Plugin programs on npm

Programs that plugins download (see `binaries` in
[the plugin architecture](../architecture/plugins.md#binaries)) also come from
npm, so the same mirror covers them. When an upstream project publishes no npm
package of its own, Suzent republishes its release unchanged under `@suzent`:

- **himalaya** (the email plugin's CLI, MIT OR Apache-2.0):
  `scripts/pack_himalaya_npm.py` pins the version and the SHA-256 of each
  GitHub release archive, takes only the `himalaya` binary and the license
  files out of it, and writes `@suzent/himalaya-<platform>`. The
  **Publish himalaya npm packages** workflow (`publish-himalaya.yml`) runs
  when that file changes on main, or by hand. It skips versions already on
  npm and writes the SHA-256 of each tarball it publishes to the run summary; that is
  the hash to pin in the plugin's `plugin.yaml`.

To update himalaya, change `VERSION`, `ARCHIVES` and `LICENSES` in the script
from the new release's asset digests, and merge.

Like the desktop packages, each new package name has to be published once by
hand before Trusted Publishing can be set up for it, with workflow
`publish-himalaya.yml` as the trusted publisher:

```bash
npm login
python scripts/pack_himalaya_npm.py --bootstrap --publish npm-bootstrap
```

## Browser extension releases

Extension code PRs do not change `extensions/browser/manifest.json`. Several can
accumulate before one release. The `release/browser` PR updates only the manifest
version, browser changelog, and browser ledger. It follows the same rules as the
other products.

Merging an ordinary extension PR publishes nothing. Merging the
browser release PR validates the plan against its pre-merge main commit, packages
that exact merged source, tags `browser-vX.Y.Z`, and publishes
`suzent-browser-X.Y.Z.zip`. Browser CI rejects already-used release tags. The ZIP
keeps `manifest.json` at its root and excludes the release-planning metadata.

Upload the ZIP to Chrome and Edge manually as before. To retry an interrupted
GitHub publication, run **Release Browser Extension** with the original merged
release commit or its `browser-v` tag as `release_ref`. Do not use a newer main
commit: reruns validate the original plan and refuse to move a tag to different
source. Existing completed assets are not overwritten.

## Persistent version overrides

Do not edit the generated version files directly. On the open product release
branch, record the baseline, desired version, and a reason:

```bash
git fetch origin main
uv run python scripts/release_plan.py override \
  --product desktop --source origin/main --version patch \
  --reason "Reviewed maintenance release"
uv run python scripts/release_plan.py apply --product desktop --source origin/main
```

This writes `.releases/overrides/desktop.json`, for example:

```json
{
  "baseline": "0.14.0",
  "version": "0.14.1",
  "reason": "Reviewed maintenance release"
}
```

Review and commit the override **and** the regenerated product files together.
Subsequent main merges preserve the decision.
Reviewers remain responsible for whether the override is still appropriate for
the accumulated changes. The reason remains in Git history. After the target
version has shipped, the override is spent and does not pin later releases.
Remove an active override to return to the next patch, then apply again.

If there is no open product Release PR, use **Actions → Prepare Release**. Choose
`desktop`, `mobile`, or `browser`, then `auto`, a bump type, or an exact version. An explicit
version requires a reason and is stored as the same persistent override. An
existing open PR is never replaced; edit it instead. Preparation and refresh use
the same concurrency lock.

## Release notes and highlights

Product notes are the titles of the merged PRs. Editorial highlights survive refreshes when
placed immediately below the pending release heading:

```markdown
<!-- highlights -->
This release makes local mobile pairing easier to set up.
<!-- /highlights -->
```

Keep both markers on separate lines. Other generated pending notes are rebuilt;
previously published entries are preserved. Desktop notes live in `CHANGELOG.md`,
mobile notes in `packages/mobile-contract/CHANGELOG.md`, and browser notes in
`.releases/changelogs/browser.md` (outside the packaged extension directory).

## Local validation

```bash
uv run python scripts/release_plan.py check --base origin/main
uv run python scripts/release_plan.py plan --product desktop --source HEAD
uv run python scripts/release_plan.py plan --product mobile --source HEAD
uv run python scripts/release_plan.py plan --product browser --source HEAD
uv run python scripts/bump_version.py --check
uv run python scripts/generate_mobile_version.py --check
```

`plan` reads the history up to the selected source, so it needs a full clone. `apply` is for a
release branch and must use the main baseline, normally `--source origin/main`.
It never publishes, tags, or pushes. `bump_version.py` remains the desktop
synchronization library and validator; its old mutating release CLI is disabled
after policy adoption to prevent bypassing the release ledger.

## Permissions and recovery

`RELEASE_BOT_TOKEN` needs repository Contents, Pull requests, and Workflows write
access. Refreshing falls back to `GITHUB_TOKEN` without it, but Auto Release needs
it: a merge made with the built-in token does not start the release workflows. Explicit workflow
dispatch uses the built-in token with Actions write permission. The workflows explicitly start CI so checks do not
depend on events emitted by the built-in token. Require the **Release plan** check
in branch protection alongside application checks.

A failed refresh stops without discarding reviewed overrides or unrelated
conflicts. Fix the conflict, then rerun **Refresh Release PRs**. A stale release PR
fails validation until refreshed. A failed desktop build leaves a draft; retry
transient failures at the same tag, or fix source through a new patch release.
Never move a published tag or overwrite published assets.
