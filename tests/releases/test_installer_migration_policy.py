import json
from pathlib import Path

import pytest

POLICY = Path(__file__).resolve().parents[2] / ".releases" / "installer-migration.json"
PLATFORMS = {
    "windows-x86_64",
    "windows-aarch64",
    "macos-aarch64",
    "macos-x86_64",
    "linux-x86_64",
    "linux-aarch64",
}


@pytest.mark.skipif(not POLICY.exists(), reason="no migration policy in the repo")
def test_migration_policy_matches_the_updater_schema() -> None:
    policy = json.loads(POLICY.read_text())

    assert policy["schema"] == 1
    assert set(policy) <= {"schema", "min_version", "exclude_china_mirror", "platforms"}
    assert isinstance(policy.get("exclude_china_mirror", True), bool)
    assert policy["platforms"], "an empty platform list migrates nobody"
    for platform, rollout in policy["platforms"].items():
        assert platform in PLATFORMS
        assert set(rollout) == {"rollout_percent"}
        assert isinstance(rollout["rollout_percent"], int)
        assert 0 <= rollout["rollout_percent"] <= 100
