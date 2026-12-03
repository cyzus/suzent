import subprocess
import sys

from suzent.identity import device


def _fresh(monkeypatch, platform: str, hostname: str) -> None:
    device.default_device_name.cache_clear()
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(device.socket, "gethostname", lambda: hostname)


def test_the_hostname_names_the_computer(monkeypatch) -> None:
    _fresh(monkeypatch, "linux", "suzy-desktop.local")
    assert device.default_device_name() == "suzy-desktop"


def test_macos_uses_the_sharing_name(monkeypatch) -> None:
    _fresh(monkeypatch, "darwin", "Suzys-MacBook-Pro.local")
    monkeypatch.setattr(
        device.subprocess,
        "run",
        lambda *a, **k: subprocess.CompletedProcess(a, 0, "Suzy's MacBook Pro\n", ""),
    )
    assert device.default_device_name() == "Suzy's MacBook Pro"


def test_macos_falls_back_to_the_hostname(monkeypatch) -> None:
    _fresh(monkeypatch, "darwin", "Suzys-MacBook-Pro.local")

    def fail(*a, **k):
        raise OSError

    monkeypatch.setattr(device.subprocess, "run", fail)
    assert device.default_device_name() == "Suzys-MacBook-Pro"
    device.default_device_name.cache_clear()
