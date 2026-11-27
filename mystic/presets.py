"""Preset schema validation, built-in merging, migration, and atomic persistence."""

from __future__ import annotations

import json
import os
import tempfile
from copy import deepcopy
from pathlib import Path
from typing import Any

from .protocol import MODE, ZONE_COUNT

SOFTWARE_EFFECTS = {"sweep", "ripple", "aurora", "pulse"}
REACTIVE_STYLES = {"glow", "shockwave", "bigbang", "heat"}


class PresetError(ValueError):
    pass


def _rgb(value: Any, where: str) -> list[int]:
    if not isinstance(value, (list, tuple)) or len(value) != 3 or any(not isinstance(v, int) or not 0 <= v <= 255 for v in value):
        raise PresetError(f"{where} must be an RGB list of three integers from 0 to 255")
    return list(value)


def _colors(value: Any, where: str, *, allow_rainbow: bool = True, max_count: int = 13) -> Any:
    if allow_rainbow and value == "rainbow":
        return value
    if not isinstance(value, list) or not value or len(value) > max_count:
        raise PresetError(f"{where} must contain 1 to {max_count} RGB colors or 'rainbow'")
    return [_rgb(color, f"{where}[{index}]") for index, color in enumerate(value)]


def _number(data: dict, name: str, *, minimum: float | None = None, maximum: float | None = None) -> None:
    if name not in data:
        return
    value = data[name]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PresetError(f"{name} must be a number")
    if minimum is not None and value < minimum or maximum is not None and value > maximum:
        raise PresetError(f"{name} is outside the allowed range")


def validate_preset(preset: Any, *, name: str = "preset") -> dict:
    if not isinstance(preset, dict):
        raise PresetError(f"{name} must be an object")
    kind = preset.get("type")
    if kind not in {"hardware", "software", "zones", "reactive"}:
        raise PresetError(f"{name}.type must be hardware, software, zones, or reactive")
    result = deepcopy(preset)
    if kind == "hardware":
        mode = preset.get("mode")
        if mode not in MODE:
            raise PresetError(f"{name}.mode must be one of: {', '.join(MODE)}")
        if mode == "bounce":
            result["colors"] = _colors(preset.get("colors", [[0, 0, 0], [0, 0, 0]]), f"{name}.colors", allow_rainbow=False)
        else:
            result["colors"] = _colors(preset.get("colors", "rainbow"), f"{name}.colors")
        _number(result, "speed", minimum=0, maximum=65535)
        _number(result, "b7", minimum=0, maximum=255)
        direction = result.get("direction", 1 if mode != "bounce" else 0)
        if direction not in (0, 1):
            raise PresetError(f"{name}.direction must be 0 or 1")
        result["direction"] = direction
        return result
    if kind == "zones":
        colors = preset.get("colors")
        if not isinstance(colors, list) or len(colors) != ZONE_COUNT:
            raise PresetError(f"{name}.colors must contain exactly {ZONE_COUNT} RGB colors")
        result["colors"] = [_rgb(color, f"{name}.colors[{index}]") for index, color in enumerate(colors)]
        return result
    if kind == "reactive":
        style = preset.get("style", "glow")
        if style not in REACTIVE_STYLES:
            raise PresetError(f"{name}.style must be one of: {', '.join(sorted(REACTIVE_STYLES))}")
        result["style"] = style
        result["colors"] = _colors(preset.get("colors", "rainbow"), f"{name}.colors")
        return _validate_reactive(result, name)
    effect = preset.get("effect")
    if effect == "reactive":
        result["type"] = "reactive"
        result["style"] = preset.get("style", "glow")
        result["colors"] = _colors(preset.get("colors", "rainbow"), f"{name}.colors")
        return _validate_reactive(result, name)
    if effect not in SOFTWARE_EFFECTS:
        raise PresetError(f"{name}.effect must be one of: {', '.join(sorted(SOFTWARE_EFFECTS))}")
    if "colors" in preset:
        result["colors"] = _colors(preset["colors"], f"{name}.colors")
    _number(result, "speed", minimum=0)
    _number(result, "fps", minimum=0.1, maximum=30)
    _number(result, "floor", minimum=0, maximum=255)
    return result


def _validate_reactive(result: dict, name: str) -> dict:
    for key in ("base",):
        if key in result:
            result[key] = _rgb(result[key], f"{name}.{key}")
    for key in ("radius", "decay", "speed", "width", "life", "spread", "flash"):
        _number(result, key, minimum=0)
    _number(result, "fps", minimum=0.1, maximum=30)
    _number(result, "floor", minimum=0, maximum=255)
    return result


class PresetStore:
    def __init__(self, path: Path, *, builtin_path: Path | None = None):
        self.path = Path(path)
        self.builtin_path = Path(builtin_path) if builtin_path else Path(__file__).resolve().parent.parent / "presets.json"
        self.errors: list[str] = []
        self.presets: dict[str, dict] = {}
        self.builtins: dict[str, dict] = self._load_builtins()

    def _load_builtins(self) -> dict[str, dict]:
        if not self.builtin_path.exists():
            return {}
        data = json.loads(self.builtin_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise PresetError("built-in preset file must be an object")
        result = {}
        for name, preset in data.items():
            result[name] = validate_preset(preset, name=f"built-in {name}")
        return result

    def load(self) -> dict[str, dict]:
        self.errors = []
        source: dict[str, Any] = {}
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if not isinstance(loaded, dict):
                    raise PresetError("preset file must contain an object")
                source = loaded
            except (OSError, json.JSONDecodeError, PresetError) as exc:
                self.errors.append(f"preset file: {exc}")
        merged: dict[str, dict] = {}
        for name, preset in source.items():
            try:
                merged[name] = validate_preset(self._migrate_legacy(name, preset), name=name)
            except PresetError as exc:
                self.errors.append(str(exc))
        for name, preset in self.builtins.items():
            if name not in merged:
                merged[name] = deepcopy(preset)
        self.presets = merged
        return deepcopy(merged)

    def _migrate_legacy(self, name: str, preset: Any) -> Any:
        """Migrate only the known old built-in floor values.

        A user value is preserved unless it exactly matches the current built-in
        apart from the legacy floor, so custom presets are never silently changed.
        """
        if name not in self.builtins or not isinstance(preset, dict):
            return preset
        current = self.builtins[name]
        if preset.get("type") != "software" or preset.get("effect") not in {"sweep", "ripple"}:
            return preset
        legacy_floor = preset.get("floor")
        if legacy_floor not in {6, 8}:
            return preset
        candidate = deepcopy(preset)
        candidate["floor"] = 0
        expected = deepcopy(current)
        expected["type"] = "software"
        expected["effect"] = preset.get("effect")
        # The old source may omit defaults that are present in the current file.
        for key, value in expected.items():
            if key not in candidate and key not in {"floor"}:
                candidate[key] = value
        if all(candidate.get(key) == value for key, value in expected.items() if key != "floor"):
            return candidate
        return preset

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=self.path.name + ".", suffix=".tmp", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(self.presets, handle, indent=2)
                handle.write("\n")
            Path(temp_name).replace(self.path)
        finally:
            if Path(temp_name).exists():
                Path(temp_name).unlink()

    def set(self, name: str, preset: dict) -> None:
        self.presets[name] = validate_preset(preset, name=name)

    def delete(self, name: str) -> None:
        if name in self.builtins:
            raise PermissionError("built-in presets cannot be deleted")
        self.presets.pop(name, None)
