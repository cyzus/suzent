#!/usr/bin/env python3
"""Merge a product's release PR when it is a patch that passed every check."""

from __future__ import annotations

import argparse
import json
import subprocess
import time
from collections.abc import Callable
from typing import Any

if __package__:
    from .bump_version import bump_semver
    from .release_plan import TAG_PREFIXES
else:
    from bump_version import bump_semver
    from release_plan import TAG_PREFIXES

BRANCHES = {"desktop": "release/next", "mobile": "release/mobile"}
# The checks that must have run; every other check on the commit must pass too.
REQUIRED_CHECKS = {
    "desktop": {"Release plan", "Backend", "Frontend"},
    "mobile": {"Release plan", "android", "ios"},
}
PASSED = {"success", "skipped", "neutral"}
HOLD_LABEL = "hold-release"
POLL_SECONDS = 60
CHECKS_TIMEOUT = 45 * 60
TAG_TIMEOUT = 20 * 60


class ReleaseError(Exception):
    pass


def api(path: str, *args: str) -> Any:
    output = subprocess.run(
        ["gh", "api", f"repos/{{owner}}/{{repo}}/{path}", *args],
        check=True,
        capture_output=True,
        encoding="utf-8",
    ).stdout
    return json.loads(output)


def skip_reason(pr: dict[str, Any], product: str, released: str) -> str | None:
    """Why this PR should wait for a person, or None to release it."""
    if pr["draft"]:
        return "the release PR is a draft"
    if any(label["name"] == HOLD_LABEL for label in pr["labels"]):
        return f"the release PR has the {HOLD_LABEL} label"
    patch = f"chore: release {TAG_PREFIXES[product]}{bump_semver(released, 'patch')}"
    if pr["title"] != patch:
        return f"{pr['title']!r} is not the next patch after {released}"
    return None


def checks_passed(runs: list[dict[str, Any]], required: set[str]) -> bool:
    """True when every check passed, False while some have yet to finish."""
    failed = {
        run["name"]
        for run in runs
        if run["status"] == "completed" and run["conclusion"] not in PASSED
    }
    if failed:
        raise ReleaseError(f"Checks failed: {', '.join(sorted(failed))}")
    succeeded = {run["name"] for run in runs if run["conclusion"] == "success"}
    return required <= succeeded and all(run["status"] == "completed" for run in runs)


def wait_until(ready: Callable[[], bool], timeout: int, failure: str) -> None:
    deadline = time.monotonic() + timeout
    while not ready():
        if time.monotonic() >= deadline:
            raise ReleaseError(failure)
        time.sleep(POLL_SECONDS)


def check_runs(sha: str) -> list[dict[str, Any]]:
    data = api(f"commits/{sha}/check-runs?per_page=100")
    if data["total_count"] > len(data["check_runs"]):
        raise ReleaseError("Too many checks to read in one page")
    return data["check_runs"]


def tag_exists(tag: str) -> bool:
    return any(
        ref["ref"] == f"refs/tags/{tag}" for ref in api(f"git/matching-refs/tags/{tag}")
    )


def release(product: str, released: str) -> None:
    prs = api(f"pulls?state=open&base=main&head={{owner}}:{BRANCHES[product]}")
    if not prs:
        print(f"No {product} release pending")
        return
    pr = prs[0]
    if reason := skip_reason(pr, product, released):
        print(f"::notice::Not releasing {product}: {reason}")
        return
    number = pr["number"]

    def ready() -> bool:
        nonlocal pr
        pr = api(f"pulls/{number}")
        try:
            return checks_passed(
                check_runs(pr["head"]["sha"]), REQUIRED_CHECKS[product]
            )
        except ReleaseError:
            # A refresh cancels the checks of the commit it replaces. That is no
            # failure: wait for the checks of the new one.
            if api(f"pulls/{number}")["head"]["sha"] == pr["head"]["sha"]:
                raise
            return False

    wait_until(ready, CHECKS_TIMEOUT, f"Checks on #{number} did not finish")
    # Checks can take a while: honour a hold added meanwhile, and leave a PR
    # that main has overtaken for the next run, after its refresh.
    sha = pr["head"]["sha"]
    if reason := skip_reason(pr, product, released):
        print(f"::notice::Not releasing {product}: {reason}")
        return
    if api(f"compare/main...{sha}")["behind_by"]:
        print(f"::notice::Not releasing {product}: main moved while checks ran")
        return
    api(
        f"pulls/{number}/merge",
        "--method=PUT",
        "--raw-field=merge_method=squash",
        f"--raw-field=sha={sha}",
    )
    tag = pr["title"].removeprefix("chore: release ")
    print(f"Merged #{number}; waiting for {tag}")
    wait_until(
        lambda: tag_exists(tag),
        TAG_TIMEOUT,
        f"#{number} was merged but {tag} was never created",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", choices=tuple(BRANCHES), required=True)
    product = parser.parse_args().product
    # The scheduled checkout is main, whose ledger names the released version.
    with open(f".releases/state/{product}.json", encoding="utf-8") as file:
        released = json.load(file)["version"]
    try:
        release(product, released)
    except subprocess.CalledProcessError as error:
        raise SystemExit(f"::error::{error}\n{error.stderr}") from error
    except ReleaseError as error:
        raise SystemExit(f"::error::{error}") from error


if __name__ == "__main__":
    main()
