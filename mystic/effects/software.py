"""Software effect functions ported from the verified single-file reference."""

from __future__ import annotations

import colorsys
import math

from ..layout import X, Y, ZONE_COUNT


def hsv(h: float, s: float = 1.0, v: float = 1.0) -> tuple[int, int, int]:
    return tuple(int(value * 255) for value in colorsys.hsv_to_rgb(h % 1, s, v))


def lerp(a: tuple[int, int, int], b: tuple[int, int, int], k: float) -> tuple[int, int, int]:
    return tuple(int(a[index] + (b[index] - a[index]) * k) for index in range(3))


def fx_sweep(index: int, t: float, preset: dict) -> tuple[int, int, int]:
    return hsv(X[index] - t * preset.get("speed", 0.3))


def fx_ripple(index: int, t: float, preset: dict) -> tuple[int, int, int]:
    distance = math.hypot(X[index] * 4, Y[index] * 1.5)
    return hsv(distance / 6 - t * preset.get("speed", 0.3), 1, 0.5 + 0.5 * math.sin(distance * 2 - t * 4))


def fx_aurora(index: int, t: float, preset: dict) -> tuple[int, int, int]:
    a, b = (tuple(color) for color in preset.get("colors", [[255, 0, 80], [0, 120, 255]]))
    amount = 0.5 + 0.5 * math.sin(2 * math.pi * (X[index] - t * preset.get("speed", 0.2)))
    return lerp(a, b, amount)


def fx_pulse(index: int, t: float, preset: dict) -> tuple[int, int, int]:
    del index
    color = tuple(preset.get("colors", [[255, 0, 80]])[0])
    amount = 0.5 + 0.5 * math.sin(t * preset.get("speed", 2.0))
    return tuple(int(value * amount) for value in color)


EFFECTS = {"sweep": fx_sweep, "ripple": fx_ripple, "aurora": fx_aurora, "pulse": fx_pulse}


def lift(color: tuple[int, int, int], floor: int) -> tuple[int, int, int]:
    """Raise the black level to compensate for the known zone bleed."""
    return tuple(floor + (255 - floor) * value // 255 for value in color)


def render_software(preset: dict, elapsed: float) -> list[tuple[int, int, int]]:
    function = EFFECTS[preset["effect"]]
    floor = preset.get("floor", 0)
    return [lift(function(index, elapsed, preset), floor) for index in range(ZONE_COUNT)]
