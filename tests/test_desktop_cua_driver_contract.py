"""Contract checks against the real ``cua_driver`` on the host OS.

Mocked drivers accept any arguments, so they cannot catch a ``launch_app`` payload
that the host's driver rejects. These tests call the real driver without starting
anything: they list apps and try to launch an app that does not exist.
"""

from __future__ import annotations

import json

import pytest

from suzent.desktop.driver import (
    CuaDesktopDriver,
    _explicit_launch_spec,
    _host_platform,
    launch_app_payload,
)

pytestmark = pytest.mark.integration

cua_driver = pytest.importorskip("cua_driver")


@pytest.fixture
async def driver():
    try:
        raw = cua_driver.CuaDriver.create(embedded=True)
    except Exception as exc:
        pytest.skip(f"cua_driver cannot start here: {type(exc).__name__}")
    drv = CuaDesktopDriver(raw_driver=raw)
    try:
        yield drv
    finally:
        await drv.close()


async def test_list_apps_yields_launchable_entries(driver: CuaDesktopDriver) -> None:
    apps = await driver.installed_apps()
    if not apps:
        pytest.skip("list_apps found no apps (no desktop session)")
    assert any(app.launch_path or app.bundle_id for app in apps)


async def test_launch_app_accepts_suzent_payload_shape(
    driver: CuaDesktopDriver,
) -> None:
    missing = (
        r"C:\suzent-contract-missing\nope.exe"
        if _host_platform() == "windows"
        else "/suzent-contract-missing/Nope.app"
    )
    payload = launch_app_payload(_explicit_launch_spec(missing))
    res = await driver._call_tool_json("launch_app", payload)
    assert not res["ok"], "a missing app must not launch"
    refusal = (res["data"] or {}).get("refusal") or {}
    assert refusal.get("code") != "invalid_arguments", json.dumps(res["data"])
