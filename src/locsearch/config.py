"""Settings (data/config.json)."""
from __future__ import annotations

import json
import threading

from locsearch import paths

DEFAULTS = {
    "theme": "light",
    "close": "tray",
    "per": 100,              # results asked for in one request (loc.gov allows up to 1,000)
    "block_until": 0,        # loc.gov blocked us until this time (epoch seconds)
    "img_block_until": 0,    # the same for the picture servers
    "congress_block_until": 0,
}

_LOCK = threading.Lock()


def load_config() -> dict:
    try:
        return json.loads(paths.CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_config(cfg: dict) -> None:
    paths.CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    paths.CONFIG_PATH.write_text(json.dumps(cfg, indent=1), encoding="utf-8")


def setting(name: str):
    value = load_config().get(name)
    return DEFAULTS.get(name) if value is None else value


def set_setting(name: str, value) -> None:
    with _LOCK:
        cfg = load_config()
        cfg[name] = value
        save_config(cfg)
