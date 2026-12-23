#!/usr/bin/env python3
"""Prepare independent product releases from the changes merged into main."""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import re
import subprocess
from pathlib import Path
from typing import Any

if __package__:
    from . import bump_version as desktop
    from .generate_mobile_version import version_outputs
else:
    import bump_version as desktop
    from generate_mobile_version import version_outputs

SCHEMA = 2
PRODUCTS = ("desktop", "mobile", "browser")
TAG_PREFIXES = {"desktop": "v", "mobile": "mobile-v", "browser": "browser-v"}
DESKTOP_SOURCE = desktop.CANONICAL_VERSION_FILE
BROWSER_SOURCE = "extensions/browser/manifest.json"
MOBILE_SOURCE = "packages/mobile-contract/version.json"
MOBILE_FILES = (
    MOBILE_SOURCE,
    "apps/ios/Config/Version.xcconfig",
    "apps/android/version.properties",
)
# Shipped with the next release, but never announced and never a reason to release.
HIDDEN_TYPES = {"build", "chore", "ci", "docs", "refactor", "test"}
TITLE = re.compile(r"(?P<type>[a-z]+)(?:\([^)]*\))?!?:\s*(?P<text>.+)", re.IGNORECASE)
PR_NUMBER = re.compile(r"\s*\(#\d+\)$")
REVERT = re.compile(r'Revert "(?P<title>.+)"')
TEST_FILE = re.compile(
    r"(?:^|/)(?:tests?|Tests|__tests__|androidTest)/|\.(?:test|spec)\.[jt]sx?$"
)
VERSION = re.compile(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)")


def git(root: Path, *args: str, strip: bool = True) -> str:
    # Git emits UTF-8; without an explicit encoding, Windows decodes it with the
    # locale code page (GBK on Chinese systems) and fails on non-ASCII text.
    result = subprocess.run(
        ["git", *args],
        cwd=root,
        check=True,
        capture_output=True,
        encoding="utf-8",
    ).stdout
    return result.strip() if strip else result


def read(root: Path, path: str, source: str | None = None) -> str:
    if source is None:
        return (root / path).read_text(encoding="utf-8")
    return git(root, "show", f"{source}:{path}", strip=False)


def exists(root: Path, path: str, source: str | None = None) -> bool:
    if source is None:
        return (root / path).exists()
    return (
        subprocess.run(
            ["git", "cat-file", "-e", f"{source}:{path}"],
            cwd=root,
            capture_output=True,
            check=False,
        ).returncode
        == 0
    )


def load(root: Path, path: str, source: str | None = None) -> Any:
    return json.loads(read(root, path, source))


def write(root: Path, path: str, data: Any) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def version_tuple(value: str) -> tuple[int, ...]:
    if not isinstance(value, str) or not VERSION.fullmatch(value):
        raise ValueError(f"Invalid version: {value!r}")
    return tuple(map(int, value.split(".")))


def state_path(product: str) -> str:
    return f".releases/state/{product}.json"


def product_version(root: Path, product: str, source: str | None = None) -> str:
    path = {
        "desktop": DESKTOP_SOURCE,
        "mobile": MOBILE_SOURCE,
        "browser": BROWSER_SOURCE,
    }[product]
    value = load(root, path, source)["version"]
    version_tuple(value)
    return value


def owned_files(product: str) -> list[str]:
    if product == "desktop":
        versions = [v.path for v in desktop.VERSION_FILES]
    elif product == "mobile":
        versions = list(MOBILE_FILES)
    else:
        versions = [BROWSER_SOURCE]
    return versions + [changelog_path(product), state_path(product)]


def changelog_path(product: str) -> str:
    return {
        "desktop": "CHANGELOG.md",
        "mobile": "packages/mobile-contract/CHANGELOG.md",
        "browser": ".releases/changelogs/browser.md",
    }[product]


def merged_titles(root: Path, since: str, source: str) -> list[tuple[str, set[str]]]:
    """Title and affected products of each change merged after ``since``, oldest first."""
    log = git(
        root,
        "-c",
        "core.quotepath=off",
        "log",
        "--first-parent",
        "--reverse",
        "--diff-merges=first-parent",
        "--name-only",
        "--format=%x1e%s%x1f%b%x1f",
        f"{since}..{source}",
    )
    changes = []
    for record in log.split("\x1e")[1:]:
        subject, body, names = record.split("\x1f")
        paths = names.split("\n")
        # Only release PRs move a ledger; their version bumps are not changes.
        if any(path.startswith(".releases/state/") for path in paths):
            continue
        # A merge commit names the branch and keeps the PR title in its body.
        if subject.startswith("Merge pull request ") and body.strip():
            subject = body.strip().splitlines()[0]
        title = PR_NUMBER.sub("", subject.strip())
        changes.append((title, affected_products(paths)))
    return changes


def announced(title: str) -> str | None:
    """The line users read for a merged change, or None for internal work."""
    match = TITLE.fullmatch(title)
    if match:
        if match["type"].lower() in HIDDEN_TYPES:
            return None
        title = match["text"]
    return title[0].upper() + title[1:]


def pending_notes(root: Path, product: str, since: str, source: str) -> list[str]:
    titles: list[str] = []
    for title, products in merged_titles(root, since, source):
        if product not in products:
            continue
        reverted = REVERT.fullmatch(title)
        # The revert commit quotes the full subject, including the PR number.
        original = PR_NUMBER.sub("", reverted["title"]) if reverted else None
        if original in titles:
            titles.remove(original)
        elif title not in titles:
            titles.append(title)
    return [note for title in titles if (note := announced(title))]


def load_override(root: Path, product: str) -> dict[str, str] | None:
    path = f".releases/overrides/{product}.json"
    if not exists(root, path):
        return None
    value = load(root, path)
    if not isinstance(value, dict) or set(value) != {"baseline", "version", "reason"}:
        raise ValueError(f"Invalid override: {path}")
    if (
        version_tuple(value["version"]) <= version_tuple(value["baseline"])
        or not isinstance(value["reason"], str)
        or not value["reason"].strip()
    ):
        raise ValueError(f"Invalid override: {path}")
    return value


def plan(root: Path, product: str, source: str) -> dict[str, Any]:
    source = git(root, "rev-parse", "--verify", f"{source}^{{commit}}")
    baseline = product_version(root, product, source)
    state = load(root, state_path(product), source)
    if state["version"] != baseline:
        raise ValueError(f"{product}: release ledger does not match version files")
    notes = pending_notes(root, product, state["source"], source)
    version = desktop.bump_semver(baseline, "patch") if notes else baseline
    override = load_override(root, product)
    if override:
        if override["baseline"] == baseline:
            version = override["version"]
        elif version_tuple(override["version"]) > version_tuple(baseline):
            raise ValueError("Override baseline is stale; review it before refreshing")
    return {
        "product": product,
        "baseline": baseline,
        "version": version,
        "releasable": version != baseline,
        "notes": notes,
        "state": {"version": version, "source": source},
    }


def render_notes(root: Path, data: dict[str, Any], source: str) -> str:
    product, version = data["product"], data["version"]
    path = changelog_path(product)
    existing = (
        read(root, path, source)
        if exists(root, path, source)
        else f"# {product.title()} changelog\n"
    )
    prefix = TAG_PREFIXES[product]
    lines = data["notes"] or ["Release maintenance"]
    date = git(root, "show", "-s", "--format=%cs", source)
    draft = f"## [{prefix}{version}] - {date}\n\n### Release notes\n"
    draft += "".join(f"- {line}\n" for line in lines)
    if exists(root, path):
        current = read(root, path)
        match = re.search(
            rf"(?ms)^## \[{prefix}{re.escape(product_version(root, product))}\].*?(?=^## \[|\Z)",
            current,
        )
        if match and product_version(root, product) != data["baseline"]:
            highlights = desktop._extract_highlights(match.group())
            if highlights:
                draft = desktop._inject_highlights(draft, highlights)
    first = re.search(r"(?m)^## \[", existing)
    position = first.start() if first else len(existing.rstrip())
    return (
        existing[:position].rstrip()
        + "\n\n"
        + draft.rstrip()
        + "\n\n"
        + existing[position:].lstrip()
    ).rstrip() + "\n"


def release_notes(root: Path, product: str) -> str:
    version = product_version(root, product)
    tag = TAG_PREFIXES[product] + version
    match = re.search(
        rf"(?ms)^## \[{re.escape(tag)}\][^\n]*\n.*?(?=^## \[|\Z)",
        read(root, changelog_path(product)),
    )
    if not match:
        raise ValueError(f"Missing changelog entry for {tag}")
    return match.group().strip() + "\n"


def apply(root: Path, product: str, source: str) -> dict[str, Any]:
    data = plan(root, product, source)
    if not data["releasable"]:
        return data
    notes = render_notes(root, data, source)
    if product == "desktop":
        with contextlib.redirect_stdout(io.StringIO()):
            for target in desktop.VERSION_FILES:
                desktop.write_version(root / target.path, target, data["version"])
    elif product == "mobile":
        mobile = load(root, MOBILE_SOURCE, source)
        mobile["version"] = data["version"]
        mobile["build"] += 1
        write(root, MOBILE_SOURCE, mobile)
        for path, content in version_outputs(root).items():
            path.write_text(content, encoding="utf-8")
    else:
        manifest = load(root, BROWSER_SOURCE, source)
        manifest["version"] = data["version"]
        write(root, BROWSER_SOURCE, manifest)
    changelog = root / changelog_path(product)
    changelog.parent.mkdir(parents=True, exist_ok=True)
    changelog.write_text(notes, encoding="utf-8")
    write(root, state_path(product), data["state"])
    return data


def affected_products(paths: list[str]) -> set[str]:
    affected = set()
    for path in paths:
        if TEST_FILE.search(path):
            continue
        if (
            path.startswith("extensions/browser/")
            or path == "scripts/build_browser_extension.py"
        ):
            affected.add("browser")
        elif path.startswith(
            (
                "apps/ios/",
                "apps/android/",
                "packages/SuzentCore/",
                "packages/mobile-contract/",
            )
        ):
            affected.add("mobile")
        elif path.startswith(
            (
                "src/",
                "frontend/",
                "packages/suzent-bot-core/",
                "src-tauri/",
                "apps/suzent-installer/",
                "apps/desktop/",
                "apps/desktop-setup/",
                "config/",
                "plugins/",
                "skills/",
            )
        ) or path in {"pyproject.toml", "uv.lock"}:
            affected.add("desktop")
        if path.startswith("packages/presentation/") or path in {
            "scripts/generate_presentation.py",
            "scripts/mobile_logo.py",
            "scripts/generate_app_icons.py",
            "scripts/generate_mobile_version.py",
        }:
            affected.update(("desktop", "mobile"))
    return affected


def check(
    root: Path,
    base: str | None = None,
    release_product: str | None = None,
) -> None:
    if load(root, ".releases/config.json") != {"schema": SCHEMA}:
        raise ValueError("Unsupported release policy")
    for product in PRODUCTS:
        load_override(root, product)
    if not base:
        return
    base = git(root, "rev-parse", "--verify", f"{base}^{{commit}}")
    paths = git(root, "diff", "--name-only", base, "--").splitlines()
    if release_product:
        data = plan(root, release_product, base)
        if (
            not data["releasable"]
            or product_version(root, release_product) != data["version"]
        ):
            raise ValueError("Release version differs from the reviewed plan")
        if load(root, state_path(release_product)) != data["state"]:
            raise ValueError("Release ledger differs from the reviewed plan")
        if read(root, changelog_path(release_product)) != render_notes(
            root, data, base
        ):
            raise ValueError(
                "Release notes differ from the plan; use a highlights block for editorial text"
            )
        if release_product == "desktop":
            if any(
                desktop.read_version(root / v.path, v) != data["version"]
                for v in desktop.VERSION_FILES
            ):
                raise ValueError("Desktop version files are not synchronized")
        elif release_product == "mobile":
            mobile = load(root, MOBILE_SOURCE, base)
            mobile["version"] = data["version"]
            mobile["build"] += 1
            if load(root, MOBILE_SOURCE) != mobile or any(
                path.read_text(encoding="utf-8") != content
                for path, content in version_outputs(root).items()
            ):
                raise ValueError("Mobile version/build files are not synchronized")
        else:
            manifest = load(root, BROWSER_SOURCE, base)
            manifest["version"] = data["version"]
            if load(root, BROWSER_SOURCE) != manifest:
                raise ValueError(
                    "Browser release must only update the manifest version"
                )
        allowed = set(owned_files(release_product)) | {
            f".releases/overrides/{release_product}.json"
        }
        if release_product == "desktop":
            allowed.add(".release-assets-mode")
        if set(paths) - allowed:
            raise ValueError(
                f"Unexpected changes in release PR: {sorted(set(paths) - allowed)}"
            )
        return
    adopting = load(root, ".releases/config.json", base) != {"schema": SCHEMA}
    if not adopting and any(p.startswith(".releases/state/") for p in paths):
        raise ValueError("Only release PRs may change the release ledger")
    for product in PRODUCTS:
        if product_version(root, product) != product_version(root, product, base):
            raise ValueError(
                "Change product versions through a release PR, not a feature PR"
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command", choices=("check", "plan", "apply", "files", "override", "notes")
    )
    parser.add_argument("--product", choices=PRODUCTS, default="desktop")
    parser.add_argument("--source", default="HEAD")
    parser.add_argument("--base")
    parser.add_argument("--release-product", choices=PRODUCTS)
    parser.add_argument("--version")
    parser.add_argument("--reason")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    try:
        if args.command == "check":
            check(root, args.base, args.release_product)
        elif args.command == "notes":
            print(release_notes(root, args.product), end="")
        elif args.command == "files":
            print("\n".join(owned_files(args.product)))
        elif args.command == "override":
            baseline = product_version(root, args.product, args.source)
            value = (
                desktop.bump_semver(baseline, args.version)
                if args.version in {"patch", "minor", "major"}
                else args.version
            )
            if version_tuple(value) <= version_tuple(baseline) or not args.reason:
                raise ValueError("Override requires a newer version and a reason")
            write(
                root,
                f".releases/overrides/{args.product}.json",
                {"baseline": baseline, "version": value, "reason": args.reason},
            )
        else:
            print(
                json.dumps(
                    (apply if args.command == "apply" else plan)(
                        root, args.product, args.source
                    ),
                    ensure_ascii=False,
                )
            )
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"Release plan error: {error}") from error


if __name__ == "__main__":
    main()
