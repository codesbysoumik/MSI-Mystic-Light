"""Software frame engine with pacing, grouping through the device, and dedupe."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

from .effects.reactive import ReactiveEffect
from .effects.software import render_software


class Engine:
    def __init__(self, device, *, max_fps: float = 30, reconnect_delay: float = 2.0, status: Callable[[str], None] | None = None):
        self.device = device
        self.max_fps = min(30.0, float(max_fps))
        self.reconnect_delay = reconnect_delay
        self.status = status or (lambda message: None)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._reactive: ReactiveEffect | None = None
        self._reactive_lock = threading.Lock()
        self._pending_hits: list[tuple[float, float, float | None]] = []
        self._current: dict | None = None
        self._last_colors = None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def halt(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
        self._thread = None
        with self._reactive_lock:
            self._reactive = None
            self._pending_hits.clear()

    def apply(self, preset: dict) -> None:
        self.halt()
        self._current = preset
        self._last_colors = None
        with self._reactive_lock:
            self._pending_hits.clear()
            self._reactive = None
        kind = preset["type"]
        if kind == "hardware":
            self.device.apply_hardware(preset)
            return
        if kind == "zones":
            self.device.set_zones([tuple(color) for color in preset["colors"]])
            return
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(preset, self._stop), name="mystic-effect", daemon=True)
        self._thread.start()

    def add_reactive_hit(self, x: float, y: float, *, now: float | None = None) -> None:
        with self._reactive_lock:
            if self._reactive is None:
                self._pending_hits.append((x, y, now))
            else:
                self._reactive.add_hit(x, y, now=now)

    def send_frame(self, colors: list[tuple[int, int, int]]) -> bool:
        """Send a changed software frame; return False when it is a duplicate."""
        if colors == self._last_colors:
            return False
        self.device.set_zones(colors)
        self._last_colors = list(colors)
        return True

    def render_once(self, preset: dict, *, elapsed: float = 0.0, now: float | None = None):
        if preset["type"] == "reactive" or preset.get("effect") == "reactive":
            if self._reactive is None or self._reactive.preset is not preset:
                self._reactive = ReactiveEffect(preset)
            return self._reactive.frame(now=now)
        return render_software(preset, elapsed)

    def _run(self, preset: dict, stop: threading.Event) -> None:
        fps = min(30.0, float(preset.get("fps", 25)))
        interval = 1.0 / fps
        started = time.monotonic()
        with self._reactive_lock:
            self._reactive = ReactiveEffect(preset) if preset["type"] == "reactive" or preset.get("effect") == "reactive" else None
            current_reactive = self._reactive
            pending = self._pending_hits
            self._pending_hits = []
        if current_reactive is not None:
            for x, y, timestamp in pending:
                current_reactive.add_hit(x, y, now=timestamp)
        last = None
        while not stop.is_set():
            began = time.monotonic()
            try:
                with self._reactive_lock:
                    current_reactive = self._reactive
                if current_reactive is not None:
                    colors = current_reactive.frame()
                else:
                    colors = render_software(preset, began - started)
                if colors != last:
                    self.send_frame(colors)
                    last = list(colors)
            except OSError as exc:
                last = None
                self.status(f"device unavailable: {exc}")
                while not stop.is_set():
                    try:
                        self.device.reopen()
                        self.status("device reconnected")
                        break
                    except OSError:
                        stop.wait(self.reconnect_delay)
            stop.wait(max(0.0, interval - (time.monotonic() - began)))
