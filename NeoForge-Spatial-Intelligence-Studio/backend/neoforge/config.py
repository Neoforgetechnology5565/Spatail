"""Application paths and bootstrap configuration (all data stays local)."""
from __future__ import annotations

import json
import os
from pathlib import Path

APP_NAME = "NeoForge Spatial Intelligence Studio"
APP_VENDOR = "NeoForge Technology"
APP_VERSION = "1.0.0"


def _boot_file() -> Path:
    home = Path(os.environ.get("NEOFORGE_HOME", Path.home() / ".neoforge"))
    return home / "config.json"


def read_bootstrap() -> dict:
    try:
        return json.loads(_boot_file().read_text())
    except Exception:
        return {}


def write_bootstrap(data: dict) -> None:
    f = _boot_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data, indent=2))


class Paths:
    """Resolves the on-disk layout. Created once at start-up."""

    def __init__(self) -> None:
        env = os.environ.get("NEOFORGE_DATA_DIR")
        boot = read_bootstrap().get("storage_dir")
        self.root = Path(env or boot or (Path.home() / "NeoForge_Data")).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.db = self.root / "neoforge.db"
        self.projects = self.root / "projects"
        self.models = self.root / "models"
        self.projects.mkdir(exist_ok=True)
        self.models.mkdir(exist_ok=True)

    def project_dir(self, pid: str) -> Path:
        p = self.projects / pid
        for sub in ("datasets", "intermediate", "results", "exports"):
            (p / sub).mkdir(parents=True, exist_ok=True)
        return p

    def job_dir(self, pid: str, jid: str) -> Path:
        d = self.project_dir(pid) / "results" / jid
        d.mkdir(parents=True, exist_ok=True)
        return d


paths = Paths()
