"""User data paths used by later daemon/UI phases and the Phase A CLI."""

from __future__ import annotations

import os
from pathlib import Path


def data_dir() -> Path:
    override = os.environ.get("MYSTIC_DATA_DIR")
    if override:
        return Path(override)
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "MysticLight"
    return Path.home() / ".mysticlight"


def presets_path() -> Path:
    return data_dir() / "presets.json"


def save_counter_path() -> Path:
    return data_dir() / "save_counter.json"


def settings_path() -> Path:
    return data_dir() / "settings.json"


def keymap_path() -> Path:
    return data_dir() / "keymap.json"


def last_preset_path() -> Path:
    return data_dir() / "last_preset.txt"


def control_token_path() -> Path:
    return data_dir() / "control_token"


def control_endpoint_path() -> Path:
    return data_dir() / "control_endpoint.json"
