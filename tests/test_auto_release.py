"""When a release PR may merge itself."""

import importlib.util
import sys
from pathlib import Path
from typing import Any

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/auto_release.py"
spec = importlib.util.spec_from_file_location("suzent_auto_release", SCRIPT)
assert spec is not None and spec.loader is not None
auto_release = importlib.util.module_from_spec(spec)
sys.path.insert(0, str(SCRIPT.parent))
try:
    spec.loader.exec_module(auto_release)
finally:
    sys.path.pop(0)


def pr(**changes: Any) -> dict[str, Any]:
    return {
        "title": "chore: release v0.34.2",
        "draft": False,
        "labels": [],
        **changes,
    }


def run(name: str, conclusion: str | None = "success") -> dict[str, Any]:
    status = "completed" if conclusion else "in_progress"
    return {"name": name, "status": status, "conclusion": conclusion}


def test_next_patch_is_released() -> None:
    assert auto_release.skip_reason(pr(), "desktop", "0.34.1") is None


@pytest.mark.parametrize(
    "changes",
    [
        {"draft": True},
        {"labels": [{"name": "hold-release"}]},
        {"title": "chore: release v0.35.0"},
        {"title": "chore: release v1.0.0"},
        {"title": "chore: release mobile-v0.34.2"},
    ],
)
def test_other_releases_wait_for_a_person(changes: dict[str, Any]) -> None:
    assert auto_release.skip_reason(pr(**changes), "desktop", "0.34.1")


def test_checks_must_all_finish_and_include_the_required_ones() -> None:
    required = {"Release plan", "Backend"}
    done = [run("Release plan"), run("Backend"), run("Publish", "skipped")]
    assert auto_release.checks_passed(done, required)
    assert not auto_release.checks_passed([], required)
    assert not auto_release.checks_passed([run("Release plan")], required)
    assert not auto_release.checks_passed([*done, run("macOS", None)], required)


@pytest.mark.parametrize("conclusion", ["failure", "cancelled", "timed_out"])
def test_failed_check_stops_the_release(conclusion: str) -> None:
    with pytest.raises(auto_release.ReleaseError, match="Backend"):
        auto_release.checks_passed([run("Backend", conclusion)], {"Backend"})


class FakeGitHub:
    """Answers the calls release() makes and records the merge."""

    def __init__(self, behind_by: int = 0, tagged: bool = True) -> None:
        self.pr = pr(number=9, head={"sha": "abc"})
        self.behind_by = behind_by
        self.tagged = tagged
        self.merged: list[tuple[str, ...]] = []

    def __call__(self, path: str, *args: str) -> Any:
        if path.endswith("/merge"):
            self.merged.append(args)
            return {"merged": True}
        if path.startswith("pulls?"):
            return [self.pr]
        if path.startswith("pulls/"):
            return self.pr
        if path.startswith("compare/"):
            return {"behind_by": self.behind_by}
        if path.startswith("commits/"):
            runs = [run(n) for n in auto_release.REQUIRED_CHECKS["desktop"]]
            return {"total_count": len(runs), "check_runs": runs}
        assert path.startswith("git/matching-refs/")
        return [{"ref": "refs/tags/v0.34.2"}] if self.tagged else []


def test_ready_pr_is_squash_merged_at_the_checked_commit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    github = FakeGitHub()
    monkeypatch.setattr(auto_release, "api", github)
    auto_release.release("desktop", "0.34.1")
    assert github.merged == [
        ("--method=PUT", "--raw-field=merge_method=squash", "--raw-field=sha=abc")
    ]


def test_stale_pr_is_left_for_the_next_run(monkeypatch: pytest.MonkeyPatch) -> None:
    github = FakeGitHub(behind_by=1)
    monkeypatch.setattr(auto_release, "api", github)
    auto_release.release("desktop", "0.34.1")
    assert not github.merged


def test_missing_tag_after_merge_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(auto_release, "api", FakeGitHub(tagged=False))
    monkeypatch.setattr(auto_release, "TAG_TIMEOUT", 0)
    with pytest.raises(auto_release.ReleaseError, match="never created"):
        auto_release.release("desktop", "0.34.1")


def test_refreshed_pr_waits_for_the_checks_of_its_new_commit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class RefreshedGitHub(FakeGitHub):
        def __call__(self, path: str, *args: str) -> Any:
            if path.startswith("commits/abc/"):
                self.pr = pr(number=9, head={"sha": "def"})
                return {"total_count": 1, "check_runs": [run("Backend", "cancelled")]}
            return super().__call__(path, *args)

    github = RefreshedGitHub()
    monkeypatch.setattr(auto_release, "api", github)
    monkeypatch.setattr(auto_release, "POLL_SECONDS", 0)
    auto_release.release("desktop", "0.34.1")
    assert github.merged[0][-1] == "--raw-field=sha=def"


def test_failed_check_on_the_current_commit_is_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FailingGitHub(FakeGitHub):
        def __call__(self, path: str, *args: str) -> Any:
            if path.startswith("commits/"):
                return {"total_count": 1, "check_runs": [run("Backend", "failure")]}
            return super().__call__(path, *args)

    monkeypatch.setattr(auto_release, "api", FailingGitHub())
    with pytest.raises(auto_release.ReleaseError, match="Backend"):
        auto_release.release("desktop", "0.34.1")
