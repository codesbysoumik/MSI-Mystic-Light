"""Qt-free persistence helpers for the Phase D settings window."""

from __future__ import annotations

import json
import os
import tempfile
from copy import deepcopy
from pathlib import Path
from typing import Any

from ..layout import ZONE_COUNT, load_keymap
from ..presets import PresetError, PresetStore, validate_preset


def _atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, indent=2)
            handle.write("\n")
        Path(temporary_name).replace(path)
    finally:
        temporary = Path(temporary_name)
        if temporary.exists():
            temporary.unlink()


def read_user_presets(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PresetError(f"could not read presets: {exc}") from exc
    if not isinstance(value, dict):
        raise PresetError("presets file must contain an object")
    return value


def load_editor_presets(path: Path) -> tuple[dict[str, dict], list[str]]:
    store = PresetStore(path)
    return store.load(), list(store.errors)


def builtin_names(path: Path) -> set[str]:
    return set(PresetStore(path).builtins)


def factory_presets(path: Path) -> dict[str, dict]:
    """Return an isolated copy of the canonical factory definitions."""
    return deepcopy(PresetStore(path).builtins)


def reset_builtin_preset(path: Path, name: str) -> dict:
    """Remove one saved built-in override and return its factory definition."""
    factory = factory_presets(path)
    if name not in factory:
        raise KeyError(name)
    raw = read_user_presets(path)
    raw.pop(name, None)
    _atomic_json(path, raw)
    return deepcopy(factory[name])


def reset_all_builtin_presets(path: Path) -> dict[str, dict]:
    """Remove saved overrides for all built-ins while preserving custom presets."""
    factory = factory_presets(path)
    raw = read_user_presets(path)
    for name in factory:
        raw.pop(name, None)
    _atomic_json(path, raw)
    return deepcopy(factory)


def save_user_preset(path: Path, name: str, preset: dict) -> dict:
    if not isinstance(name, str) or not name.strip():
        raise ValueError("preset name cannot be empty")
    validated = validate_preset(preset, name=name)
    raw = read_user_presets(path)
    raw[name] = validated
    _atomic_json(path, raw)
    return deepcopy(validated)


def duplicate_user_preset(path: Path, source_name: str, new_name: str, presets: dict[str, dict]) -> dict:
    if new_name in presets:
        raise ValueError(f"preset already exists: {new_name}")
    if source_name not in presets:
        raise KeyError(source_name)
    return save_user_preset(path, new_name, deepcopy(presets[source_name]))


def delete_user_preset(path: Path, name: str, *, builtins: set[str]) -> None:
    if name in builtins:
        raise PermissionError("built-in presets cannot be deleted")
    raw = read_user_presets(path)
    raw.pop(name, None)
    _atomic_json(path, raw)


def save_keymap(path: Path, mapping: dict[str, int]) -> dict[str, int]:
    normalized: dict[str, int] = {}
    for name, zone in mapping.items():
        if not isinstance(name, str) or not name.strip():
            raise ValueError("keymap key names must be non-empty strings")
        if not isinstance(zone, int) or isinstance(zone, bool) or not 0 <= zone < ZONE_COUNT:
            raise ValueError(f"keymap zone must be between 0 and {ZONE_COUNT - 1}")
        normalized[name.lower()] = zone
    _atomic_json(path, normalized)
    return normalized


def load_editor_keymap(path: Path) -> dict[str, int]:
    return load_keymap(path)
