"""Deterministic reactive effect math; input capture is intentionally separate."""

from __future__ import annotations

import math
import threading
import time

from .software import hsv, lift
from ..layout import X, ZONE_COUNT, ZONE_Y


class ReactiveEffect:
    """Render glow, shockwave, bigbang, and heat from abstract key positions."""

    STYLES = {"glow", "shockwave", "bigbang", "heat"}

    def __init__(self, preset: dict, *, clock=time.monotonic):
        self.preset = preset
        self.style = preset.get("style", "glow")
        if self.style not in self.STYLES:
            raise ValueError(f"unknown reactive style: {self.style}")
        self._clock = clock
        self._hits: list[tuple[float, float, float, tuple[str, object]]] = []
        self._lock = threading.Lock()
        self._sequence = 0

    def add_hit(self, x: float, y: float, *, now: float | None = None) -> None:
        palette = self.preset.get("colors", "rainbow")
        if palette == "rainbow":
            color = ("h", (self._sequence * 0.07) % 1)
            self._sequence += 1
        else:
            color = ("c", tuple(palette[0]))
        timestamp = self._clock() if now is None else float(now)
        with self._lock:
            self._hits.append((float(x), float(y), timestamp, color))

    def add_key_hit(self, position: tuple[float, float], *, now: float | None = None) -> None:
        self.add_hit(position[0], position[1], now=now)

    def frame(self, *, now: float | None = None) -> list[tuple[int, int, int]]:
        preset, style = self.preset, self.style
        base = tuple(preset.get("base", [0, 0, 0]))
        decay = preset.get("decay", 3.0 if style == "heat" else 0.7)
        radius = preset.get("radius", 0.22)
        speed = preset.get("speed", 1.6)
        width = preset.get("width", 0.3)
        life = preset.get("life", 1.1)
        spread = preset.get("spread", 0.8)
        flash = preset.get("flash", 0.3 if style == "bigbang" else 0.0)
        horizon = life + 0.1 if style in ("shockwave", "bigbang") else decay * 5
        current = self._clock() if now is None else float(now)
        with self._lock:
            self._hits = [hit for hit in self._hits if current - hit[2] < horizon]
            hits = list(self._hits)
        output: list[tuple[int, int, int]] = []
        for index in range(ZONE_COUNT):
            color = base
            for hx, hy, timestamp, (kind, value) in hits:
                age = current - timestamp
                distance = math.hypot(X[index] - hx, (ZONE_Y[index] - hy) * 0.6)
                selected = value if kind == "c" else hsv(value + (distance * spread if style in ("shockwave", "bigbang") else 0))
                if style in ("shockwave", "bigbang"):
                    ring = max(0.0, 1 - abs(distance - age * speed) / width) * max(0.0, 1 - age / life)
                    core = max(0.0, 1 - distance / 0.18) * math.exp(-age * 10)
                    parts = [(ring, selected), (min(1.0, core + flash * math.exp(-age * 8)), (255, 255, 255))]
                elif style == "heat":
                    parts = [(0.45 * max(0.0, 1 - distance / radius) * math.exp(-age / decay), selected)]
                else:
                    parts = [(max(0.0, 1 - distance / radius) * math.exp(-age / decay), selected)]
                for amount, part in parts:
                    if amount < 0.004:
                        continue
                    amount = min(1.0, amount)
                    blended = tuple(int(base[channel] + (part[channel] - base[channel]) * amount) for channel in range(3))
                    if style == "heat":
                        color = tuple(min(255, color[channel] + blended[channel] - base[channel]) for channel in range(3))
                    else:
                        color = tuple(max(color[channel], blended[channel]) for channel in range(3))
            output.append(lift(color, preset.get("floor", 0)))
        return output
