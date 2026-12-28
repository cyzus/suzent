"""Release behavior across real Git snapshots, refreshes, and independent products."""

import importlib.util
import re
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/release_plan.py"
spec = importlib.util.spec_from_file_location("suzent_release_plan", SCRIPT)
assert spec is not None and spec.loader is not None
release = importlib.util.module_from_spec(spec)
sys.path.insert(0, str(SCRIPT.parent))
try:
    spec.loader.exec_module(release)
finally:
    sys.path.pop(0)


def commit(root: Path, subject: str = "chore: test snapshot") -> str:
    release.git(root, "add", ".")
    release.git(root, "commit", "-m", subject)
    return release.git(root, "rev-parse", "HEAD")


PRODUCT_FILES = {
    "desktop": "src/{}.py",
    "mobile": "apps/android/{}.kt",
    "browser": "extensions/browser/{}.js",
}


def change(root: Path, name: str, *products: str) -> None:
    for product in products:
        path = root / PRODUCT_FILES[product].format(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name)


def merge(root: Path, title: str, *products: str) -> str:
    """Squash-merge one PR that touches the given products."""
    change(root, re.sub(r"\W+", "-", title), *products)
    return commit(root, f"{title} (#1)")


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    release.git(tmp_path, "init", "-b", "main")
    release.git(tmp_path, "config", "user.name", "Release Test")
    release.git(tmp_path, "config", "user.email", "release@example.invalid")
    release.write(tmp_path, release.DESKTOP_SOURCE, {"version": "0.14.0"})
    release.write(tmp_path, release.MOBILE_SOURCE, {"version": "0.1.0", "build": 7})
    release.write(
        tmp_path,
        release.BROWSER_SOURCE,
        {"version": "0.1.2", "manifest_version": 3, "name": "Suzent"},
    )
    (tmp_path / "apps/ios/Config").mkdir(parents=True)
    (tmp_path / "apps/android").mkdir(parents=True)
    for path, content in release.version_outputs(tmp_path).items():
        path.write_text(content)
    (tmp_path / "CHANGELOG.md").write_text(
        "# Changelog\n\n## [v0.14.0] - 2026-01-01\n\n- Published history\n"
    )
    monkeypatch.setattr(
        release.desktop,
        "VERSION_FILES",
        (release.desktop.VersionFile(release.DESKTOP_SOURCE, "json"),),
    )
    commit(tmp_path)
    release.git(tmp_path, "tag", "v0.14.0")
    return tmp_path


def adopt(root: Path) -> str:
    source = release.git(root, "rev-parse", "HEAD")
    for product in release.PRODUCTS:
        version = release.product_version(root, product)
        release.write(
            root, release.state_path(product), {"version": version, "source": source}
        )
    release.write(root, ".releases/config.json", {"schema": release.SCHEMA})
    return commit(root, "ci: adopt release plans")


def test_refresh_is_idempotent_and_product_consumption_is_independent(
    repo: Path,
) -> None:
    adopt(repo)
    source = merge(repo, "shared", "desktop", "mobile")
    release.apply(repo, "mobile", source)
    first = {p: (repo / p).read_bytes() for p in release.owned_files("mobile")}
    release.apply(repo, "mobile", source)
    assert first == {p: (repo / p).read_bytes() for p in release.owned_files("mobile")}
    assert release.load(repo, release.MOBILE_SOURCE)["build"] == 8
    shipped = commit(repo)
    assert not release.plan(repo, "mobile", shipped)["releasable"]
    assert release.plan(repo, "desktop", shipped)["version"] == "0.14.1"
    assert "Shared" in (repo / release.changelog_path("mobile")).read_text()


def test_override_survives_new_main_commits_and_expires_after_release(
    repo: Path,
) -> None:
    adopt(repo)
    source = merge(repo, "mobile", "mobile")
    release.write(
        repo,
        ".releases/overrides/mobile.json",
        {
            "baseline": "0.1.0",
            "version": "0.3.0",
            "reason": "Reviewed product milestone",
        },
    )
    release.apply(repo, "mobile", source)
    # Simulate main advancing without importing pending version files.
    release.git(repo, "stash", "push", "-u")
    source = merge(repo, "new-feature", "mobile")
    release.git(repo, "stash", "pop")
    release.apply(repo, "mobile", source)
    assert release.product_version(repo, "mobile") == "0.3.0"
    assert "New-feature" in (repo / release.changelog_path("mobile")).read_text()
    commit(repo)
    assert not release.plan(repo, "mobile", "HEAD")["releasable"]
    source = merge(repo, "followup", "mobile")
    assert release.plan(repo, "mobile", source)["version"] == "0.3.1"


def test_refresh_preserves_highlights_and_published_history(repo: Path) -> None:
    adopt(repo)
    source = merge(repo, "first", "desktop")
    release.apply(repo, "desktop", source)
    path = repo / "CHANGELOG.md"
    path.write_text(
        path.read_text().replace(
            "### Release notes",
            "<!-- highlights -->\nReviewed summary\n<!-- /highlights -->\n\n### Release notes",
        )
    )
    release.apply(repo, "desktop", source)
    assert path.read_text().count("Reviewed summary") == 1
    assert path.read_text().count("Published history") == 1
    assert path.read_text().count("## [v0.14.1]") == 1


def test_release_validation_rejects_tampered_ledger_and_unrelated_changes(
    repo: Path,
) -> None:
    adopt(repo)
    base = merge(repo, "fix", "mobile")
    release.apply(repo, "mobile", base)
    release.git(repo, "add", ".")
    release.check(repo, base, "mobile")
    (repo / "README.md").write_text("unexpected")
    release.git(repo, "add", ".")
    with pytest.raises(ValueError, match="Unexpected"):
        release.check(repo, base, "mobile")
    release.git(repo, "rm", "-f", "README.md")
    data = release.load(repo, ".releases/state/mobile.json")
    data["source"] = "HEAD"
    release.write(repo, ".releases/state/mobile.json", data)
    with pytest.raises(ValueError, match="ledger"):
        release.check(repo, base, "mobile")


def test_normal_pr_cannot_manually_bump_version(repo: Path) -> None:
    base = adopt(repo)
    release.write(repo, release.MOBILE_SOURCE, {"version": "0.2.0", "build": 7})
    with pytest.raises(ValueError, match="release PR"):
        release.check(repo, base)


@pytest.mark.parametrize(
    "value",
    [
        {},
        {"baseline": "0.1.0", "version": "0.1.0", "reason": "same version"},
        {"baseline": "0.1.0", "version": "0.0.1", "reason": "downgrade"},
        {"baseline": "0.1.0", "version": "0.2.0", "reason": ""},
        {"baseline": "0.1.0", "version": "0.2", "reason": "bad version"},
    ],
)
def test_invalid_override_is_rejected(repo: Path, value: dict[str, str]) -> None:
    adopt(repo)
    release.write(repo, ".releases/overrides/mobile.json", value)
    with pytest.raises(ValueError):
        release.check(repo)


def test_mobile_release_rejects_build_number_drift(repo: Path) -> None:
    adopt(repo)
    base = merge(repo, "fix", "mobile")
    release.apply(repo, "mobile", base)
    value = release.load(repo, release.MOBILE_SOURCE)
    value["build"] += 1
    release.write(repo, release.MOBILE_SOURCE, value)
    for path, content in release.version_outputs(repo).items():
        path.write_text(content)
    with pytest.raises(ValueError, match="build"):
        release.check(repo, base, "mobile")


def test_release_cannot_rewrite_published_changelog(repo: Path) -> None:
    adopt(repo)
    base = merge(repo, "fix", "desktop")
    release.apply(repo, "desktop", base)
    path = repo / "CHANGELOG.md"
    path.write_text(path.read_text().replace("Published history", "Rewritten history"))
    with pytest.raises(ValueError, match="notes"):
        release.check(repo, base, "desktop")


def test_browser_only_release_leaves_desktop_and_mobile_unchanged(repo: Path) -> None:
    adopt(repo)
    source = merge(repo, "browser-fix", "browser")
    other_versions = {
        p: release.product_version(repo, p) for p in ("desktop", "mobile")
    }
    assert not release.plan(repo, "desktop", source)["releasable"]
    assert not release.plan(repo, "mobile", source)["releasable"]
    data = release.apply(repo, "browser", source)
    assert data["version"] == "0.1.3"
    assert other_versions == {
        p: release.product_version(repo, p) for p in other_versions
    }
    assert release.load(repo, release.BROWSER_SOURCE) == {
        "version": "0.1.3",
        "manifest_version": 3,
        "name": "Suzent",
    }
    files = {p: (repo / p).read_bytes() for p in release.owned_files("browser")}
    release.apply(repo, "browser", source)
    assert files == {p: (repo / p).read_bytes() for p in release.owned_files("browser")}
    release.git(repo, "add", ".")
    release.check(repo, source, "browser")
    shipped = commit(repo)
    assert not release.plan(repo, "browser", shipped)["releasable"]


def test_browser_and_desktop_consume_shared_change_independently(repo: Path) -> None:
    adopt(repo)
    source = merge(repo, "native-host", "browser", "desktop")
    release.apply(repo, "browser", source)
    shipped = commit(repo)
    assert not release.plan(repo, "browser", shipped)["releasable"]
    assert release.plan(repo, "desktop", shipped)["version"] == "0.14.1"
    release.apply(repo, "desktop", shipped)
    shipped = commit(repo)
    assert not release.plan(repo, "desktop", shipped)["releasable"]
    assert not release.plan(repo, "browser", shipped)["releasable"]
    assert not release.plan(repo, "mobile", shipped)["releasable"]


def test_browser_release_cannot_change_permissions(repo: Path) -> None:
    adopt(repo)
    base = merge(repo, "fix", "browser")
    release.apply(repo, "browser", base)
    manifest = release.load(repo, release.BROWSER_SOURCE)
    manifest["permissions"] = ["debugger"]
    release.write(repo, release.BROWSER_SOURCE, manifest)
    with pytest.raises(ValueError, match="only update the manifest version"):
        release.check(repo, base, "browser")


def test_browser_notes_are_version_scoped_and_outside_package(repo: Path) -> None:
    adopt(repo)
    base = merge(repo, "first-browser-fix", "browser")
    release.apply(repo, "browser", base)
    commit(repo)
    base = merge(repo, "second-browser-fix", "browser")
    release.apply(repo, "browser", base)
    text = release.release_notes(repo, "browser")
    assert "browser-v0.1.4" in text
    assert "Second-browser-fix" in text
    assert "First-browser-fix" not in text
    assert not release.changelog_path("browser").startswith("extensions/browser/")


def test_browser_override_is_independent(repo: Path) -> None:
    adopt(repo)
    base = merge(repo, "browser-feature", "browser")
    release.write(
        repo,
        ".releases/overrides/browser.json",
        {
            "baseline": "0.1.2",
            "version": "0.3.0",
            "reason": "Reviewed browser milestone",
        },
    )
    release.apply(repo, "browser", base)
    assert release.product_version(repo, "browser") == "0.3.0"
    assert release.product_version(repo, "desktop") == "0.14.0"
    assert release.product_version(repo, "mobile") == "0.1.0"
    release.apply(repo, "browser", base)
    assert release.product_version(repo, "browser") == "0.3.0"
    shipped = commit(repo)
    assert not release.plan(repo, "browser", shipped)["releasable"]


def test_browser_plan_packages_new_version_without_release_metadata(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json
    import zipfile

    builder_spec = importlib.util.spec_from_file_location(
        "browser_builder", SCRIPT.with_name("build_browser_extension.py")
    )
    assert builder_spec is not None and builder_spec.loader is not None
    builder = importlib.util.module_from_spec(builder_spec)
    builder_spec.loader.exec_module(builder)
    monkeypatch.setattr(builder, "EXTENSION", repo / "extensions/browser")
    for name in ("worker.js", "pair.js", "popup.html"):
        (builder.EXTENSION / name).write_text("fixture")
    adopt(repo)
    source = merge(repo, "browser-package", "browser")
    release.apply(repo, "browser", source)
    first = builder.build(repo / "first.zip")
    second = builder.build(repo / "second.zip")
    assert first.read_bytes() == second.read_bytes()
    with zipfile.ZipFile(first) as archive:
        assert json.loads(archive.read("manifest.json"))["version"] == "0.1.3"
        assert set(archive.namelist()) == {
            "manifest.json",
            "worker.js",
            "pair.js",
            "popup.html",
            "browser-package.js",
        }


@pytest.mark.parametrize("product", release.PRODUCTS)
@pytest.mark.parametrize("has_internal_change", [False, True])
def test_explicit_maintenance_release_has_publishable_notes(
    repo: Path, product: str, has_internal_change: bool
) -> None:
    adopt(repo)
    source = merge(repo, "initial-release", product)
    release.apply(repo, product, source)
    source = commit(repo)
    if has_internal_change:
        source = merge(repo, "chore: internal-only", product)
    baseline = release.product_version(repo, product)
    release.write(
        repo,
        f".releases/overrides/{product}.json",
        {
            "baseline": baseline,
            "version": release.desktop.bump_semver(baseline, "patch"),
            "reason": "Explicit maintenance release",
        },
    )
    release.apply(repo, product, source)
    release.git(repo, "add", ".")
    release.check(repo, source, product)
    notes = release.release_notes(repo, product)
    assert "Release maintenance" in notes.partition("\n")[2]
    assert "Initial-release" not in notes


def test_first_mobile_changelog_has_single_terminal_newline(repo: Path) -> None:
    adopt(repo)
    source = merge(repo, "first-mobile", "mobile")
    release.apply(repo, "mobile", source)
    notes = (repo / release.changelog_path("mobile")).read_text()
    assert notes.endswith("\n") and not notes.endswith("\n\n")
    release.check(repo, source, "mobile")
    release.git(repo, "add", ".")
    release.git(repo, "diff", "--cached", "--check")


def test_changed_files_decide_the_products(repo: Path) -> None:
    adopt(repo)
    merge(repo, "feat(mobile): phone only", "mobile")
    source = merge(repo, "Shared change", "desktop", "mobile")
    assert release.plan(repo, "desktop", source)["notes"] == ["Shared change"]
    assert release.plan(repo, "mobile", source)["notes"] == [
        "Phone only",
        "Shared change",
    ]
    assert not release.plan(repo, "browser", source)["releasable"]


@pytest.mark.parametrize("title", ["feat: big", "feat!: breaking", "Plain title"])
def test_every_title_is_a_patch(repo: Path, title: str) -> None:
    adopt(repo)
    source = merge(repo, title, "desktop")
    assert release.plan(repo, "desktop", source)["version"] == "0.14.1"


@pytest.mark.parametrize("kind", sorted(release.HIDDEN_TYPES))
def test_internal_changes_neither_release_nor_appear(repo: Path, kind: str) -> None:
    adopt(repo)
    source = merge(repo, f"{kind}(core): internal", "desktop")
    assert not release.plan(repo, "desktop", source)["releasable"]
    source = merge(repo, "fix: visible", "desktop")
    assert release.plan(repo, "desktop", source)["notes"] == ["Visible"]


@pytest.mark.parametrize(
    "path",
    [
        "README.md",
        "tests/test_app.py",
        "frontend/src/lib/time.test.ts",
        "apps/android/app/src/test/ClientTest.kt",
        "packages/SuzentCore/Tests/CoreTests.swift",
    ],
)
def test_docs_and_tests_do_not_release(repo: Path, path: str) -> None:
    adopt(repo)
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("changed")
    source = commit(repo, "fix: visible title")
    for product in release.PRODUCTS:
        assert not release.plan(repo, product, source)["releasable"]


def test_merge_commit_uses_the_pr_title_once(repo: Path) -> None:
    adopt(repo)
    release.git(repo, "switch", "-c", "feature")
    change(repo, "one", "desktop")
    commit(repo, "wip one")
    change(repo, "two", "desktop")
    commit(repo, "wip two")
    release.git(repo, "switch", "main")
    release.git(
        repo,
        "merge",
        "--no-ff",
        "feature",
        "-m",
        "Merge pull request #7 from cyzus/feature",
        "-m",
        "feat(chat): open chats in a window",
    )
    assert release.plan(repo, "desktop", "HEAD")["notes"] == ["Open chats in a window"]


def test_unreleased_revert_cancels_out_and_released_one_is_listed(repo: Path) -> None:
    adopt(repo)
    source = merge(repo, "feat: shipped", "desktop")
    release.apply(repo, "desktop", source)
    commit(repo, "chore: release v0.14.1 (#2)")
    merge(repo, "feat: withdrawn", "desktop")
    change(repo, "undo", "desktop")
    source = commit(repo, 'Revert "feat: withdrawn (#1)" (#3)')
    assert not release.plan(repo, "desktop", source)["releasable"]
    change(repo, "undo-shipped", "desktop")
    source = commit(repo, 'Revert "feat: shipped (#1)" (#4)')
    assert release.plan(repo, "desktop", source)["notes"] == [
        'Revert "feat: shipped (#1)"'
    ]


def test_other_products_release_is_not_a_change(repo: Path) -> None:
    adopt(repo)
    source = merge(repo, "fix: phone", "mobile")
    release.apply(repo, "mobile", source)
    shipped = commit(repo, "chore: release mobile-v0.1.1 (#2)")
    assert not release.plan(repo, "mobile", shipped)["releasable"]
    assert not release.plan(repo, "desktop", shipped)["releasable"]


def test_feature_pr_needs_no_release_file(repo: Path) -> None:
    base = adopt(repo)
    change(repo, "feature", *release.PRODUCTS)
    release.git(repo, "add", ".")
    release.check(repo, base)


def test_feature_pr_cannot_change_the_ledger(repo: Path) -> None:
    base = adopt(repo)
    release.write(
        repo, release.state_path("mobile"), {"version": "0.1.0", "source": base}
    )
    release.git(repo, "add", ".")
    with pytest.raises(ValueError, match="ledger"):
        release.check(repo, base)


def test_shared_bot_package_ships_with_the_desktop() -> None:
    path = "packages/suzent-bot-core/src/index.ts"
    assert release.affected_products([path]) == {"desktop"}
