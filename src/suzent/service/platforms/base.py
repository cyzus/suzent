"""Common interface for user-level operating-system services."""

from __future__ import annotations

import sys
from abc import ABC, abstractmethod
from pathlib import Path

from suzent.config import SERVICE_LOG_PATH

SERVICE_DESCRIPTION = "Suzent Background Service"


class PlatformServiceManager(ABC):
    """Manage the current user's Suzent service definition."""

    @property
    def python_executable(self) -> Path:
        # Not resolved: a venv's python is a symlink to the base interpreter,
        # and starting that one directly loses the venv and its packages.
        return Path(sys.executable).absolute()

    @property
    def log_path(self) -> Path:
        return SERVICE_LOG_PATH

    @property
    def runtime_arguments(self) -> list[str]:
        return [str(self.python_executable), "-m", "suzent.service.runtime"]

    @abstractmethod
    def is_installed(self) -> bool: ...

    def is_autostart_enabled(self) -> bool:
        return self.is_installed()

    def assert_definition_owned(self) -> None:
        """Reject foreign service definitions when the platform shares one entry."""

    @abstractmethod
    def install(self) -> None: ...

    @abstractmethod
    def uninstall(self) -> None: ...

    @abstractmethod
    def start(self) -> None: ...

    @abstractmethod
    def stop(self) -> None: ...

    def restart(self) -> None:
        self.stop()
        self.start()
