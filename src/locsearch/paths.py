from __future__ import annotations

import os
import sys
from pathlib import Path


def _frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def bundle_root() -> Path:
    if _frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def project_root() -> Path:
    """Writable home. Frozen: %LOCALAPPDATA%\\LOCPowerSearch. Dev: repo root."""
    if _frozen():
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        p = Path(base) / "LOCPowerSearch"
        p.mkdir(parents=True, exist_ok=True)
        return p
    return Path(__file__).resolve().parents[2]


def log_path() -> Path:
    p = project_root() / "launch.log"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


ROOT = project_root()
BUNDLE = bundle_root()
PUBLIC = BUNDLE / "public"
DATA = ROOT / "data"
CONFIG_PATH = DATA / "config.json"
LOG_PATH = log_path()
DB_PATH = DATA / "loc.sqlite"          # cached answers, the search history, kept items
THUMBS = DATA / "thumbs"               # every picture the app has shown, kept on disk

# The owner's Congress.gov key (api.data.gov), built into the EXE from local\congress_api_key.txt.
# That folder is in .gitignore: the key never goes into git or a release.
KEY_FILE = BUNDLE / "local" / "congress_api_key.txt"
