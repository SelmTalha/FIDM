"""Locations of FIDM's data files (configuration, database, logs).

All file locations are resolved here so that no other module hard-codes a
path. Tests and portable installs can redirect everything by setting the
``FIDM_DATA_DIR`` environment variable or by building ``AppPaths`` directly.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "FIDM"
ENV_DATA_DIR = "FIDM_DATA_DIR"


def default_download_dir() -> Path:
    """The folder new downloads go to unless the user picks another one."""
    return Path.home() / "Downloads" / APP_NAME


@dataclass(frozen=True)
class AppPaths:
    root: Path

    @classmethod
    def from_environment(cls) -> "AppPaths":
        override = os.environ.get(ENV_DATA_DIR)
        if override:
            root = Path(override).expanduser()
        else:
            appdata = os.environ.get("APPDATA")
            root = Path(appdata) / APP_NAME if appdata else Path.home() / ".fidm"
        return cls(root.resolve())

    @property
    def config_file(self) -> Path:
        return self.root / "config.json"

    @property
    def database_file(self) -> Path:
        return self.root / "fidm.db"

    @property
    def log_dir(self) -> Path:
        return self.root / "logs"

    def ensure(self) -> "AppPaths":
        """Create the data folders if they do not exist yet."""
        self.root.mkdir(parents=True, exist_ok=True)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        return self
