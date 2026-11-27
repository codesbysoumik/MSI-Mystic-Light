"""24-zone layout and key-to-position helpers."""

from __future__ import annotations

import json
import math
from pathlib import Path

ZONE_COUNT = 24
TOP = [0.04, 0.11, 0.21, 0.33, 0.45, 0.565, 0.69, 0.80, 0.877, 0.927, 0.975]
BOT = [0.04, 0.10, 0.16, 0.22, 0.29, 0.39, 0.51, 0.63, 0.735, 0.82, 0.877, 0.924, 0.975]
X = TOP + BOT
Y = [0.0] * 11 + [1.0] * 13
ZONE_Y = [0.2] * 11 + [0.8] * 13

ROWS = [
    (0, ["esc", "f1", "f2", "f3", "f4", "f5", "f6", "f7", "f8", "f9", "f10", "f11", "f12", "print screen", "insert", "delete"]),
    (1, ["`", "1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "-", "=", "backspace"]),
    (2, ["tab", "q", "w", "e", "r", "t", "y", "u", "i", "o", "p", "[", "]", "\\"]),
    (3, ["caps lock", "a", "s", "d", "f", "g", "h", "j", "k", "l", ";", "'", "enter"]),
    (4, ["shift", "z", "x", "c", "v", "b", "n", "m", ",", ".", "/", "right shift"]),
    (5, ["ctrl", "windows", "alt", "space", "right alt", "fn", "right ctrl"]),
]
POS_FIX = {
    "space": (0.40, 1.0),
    "left": (0.77, 1.0),
    "down": (0.80, 1.0),
    "right": (0.83, 1.0),
    "up": (0.80, 0.88),
    "right shift": (0.72, 0.8),
}
NUMPAD = {
    "num lock": (.975, .1), "/": (.927, .1), "*": (.877, .1), "-": (.927, .3),
    "7": (.877, .3), "8": (.927, .3), "9": (.975, .3), "+": (.877, .2),
    "4": (.877, .5), "5": (.927, .5), "6": (.975, .5), "1": (.877, .7),
    "2": (.927, .7), "3": (.975, .7), "0": (.90, .9), ".": (.975, .9), "enter": (.975, .8),
}
NAME_FIX = {
    "left windows": "windows", "right windows": "windows", "alt gr": "right alt",
    "left shift": "shift", "left ctrl": "ctrl", "left alt": "alt", "caps": "caps lock",
}


def load_keymap(path: Path | None) -> dict[str, int]:
    if path is None or not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("keymap must be a JSON object")
    result: dict[str, int] = {}
    for key, zone in data.items():
        if not isinstance(key, str) or not isinstance(zone, int) or not 0 <= zone < ZONE_COUNT:
            raise ValueError(f"invalid keymap entry: {key!r}: {zone!r}")
        result[key.lower()] = zone
    return result


def key_pos(name: str, *, keypad: bool = False, overrides: dict[str, int] | None = None) -> tuple[float, float] | None:
    normalized = NAME_FIX.get(name.lower(), name.lower())
    overrides = overrides or {}
    if normalized in overrides:
        zone = overrides[normalized]
        return X[zone], ZONE_Y[zone]
    if keypad and normalized in NUMPAD:
        return NUMPAD[normalized]
    if normalized in POS_FIX:
        return POS_FIX[normalized]
    for row, keys in ROWS:
        if normalized in keys:
            return (keys.index(normalized) + 0.5) / len(keys) * 0.82, row / 5
    return None


def key_zone(name: str, *, keypad: bool = False, overrides: dict[str, int] | None = None) -> int | None:
    pos = key_pos(name, keypad=keypad, overrides=overrides)
    if pos is None:
        return None
    return min(range(ZONE_COUNT), key=lambda zone: math.hypot(X[zone] - pos[0], ZONE_Y[zone] - pos[1]))
