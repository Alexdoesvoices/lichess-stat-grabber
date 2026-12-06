"""Persistent configuration for lichess-stat-grabber.

The only piece of state we persist is the Lichess username so that it is
remembered across launches. It is stored as JSON in the OS-appropriate
per-user configuration directory.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

APP_NAME = "lichess-stat-grabber"


def get_config_dir() -> Path:
    """Return the per-user configuration directory for this app."""
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home())
    elif sys.platform == "darwin":
        base = str(Path.home() / "Library" / "Application Support")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / APP_NAME


def get_config_path() -> Path:
    """Return the full path to the JSON config file."""
    return get_config_dir() / "config.json"


def load_config() -> dict[str, Any]:
    """Load the config dict, returning an empty dict if it is missing/corrupt."""
    path = get_config_path()
    if not path.exists():
        return {}
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (json.JSONDecodeError, OSError):
        return {}
    return data if isinstance(data, dict) else {}


def save_config(config: dict[str, Any]) -> None:
    """Persist the config dict to disk, creating the directory if needed."""
    path = get_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(config, handle, indent=2)


def get_username() -> str | None:
    """Return the remembered username, or None if unset."""
    username = load_config().get("username")
    return username if isinstance(username, str) and username.strip() else None


def set_username(username: str) -> None:
    """Remember the given username for future launches."""
    config = load_config()
    config["username"] = username.strip()
    save_config(config)
