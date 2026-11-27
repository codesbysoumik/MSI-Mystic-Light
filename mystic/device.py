"""HID device boundary and an offline recording device for tests."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

from .protocol import ALL, PID, VID, ZONE_COUNT, effect_packet, make_stops, save_packet, select


class MysticDevice:
    """Small HID wrapper. Normal operations only send SELECT/EFFECT reports."""

    def __init__(self, *, group_masks: bool = True, hid_module: Any = None):
        self.group_masks = group_masks
        self._hid = hid_module
        self._dev = None
        self._lock = threading.RLock()

    @property
    def connected(self) -> bool:
        return self._dev is not None

    def _module(self):
        if self._hid is None:
            import hid  # type: ignore

            self._hid = hid
        return self._hid

    def open(self) -> None:
        with self._lock:
            if self._dev is not None:
                return
            dev = self._module().device()
            dev.open(VID, PID)
            self._dev = dev

    def close(self) -> None:
        with self._lock:
            dev, self._dev = self._dev, None
            if dev is not None:
                dev.close()

    def reopen(self) -> None:
        self.close()
        self.open()

    def send(self, packet: bytes) -> None:
        if len(packet) != 64:
            raise ValueError("HID packets must be exactly 64 bytes")
        with self._lock:
            if self._dev is None:
                self.open()
            self._dev.send_feature_report(packet)

    def apply_hardware(self, preset: dict) -> None:
        from .protocol import hardware_pair

        select_packet, effect = hardware_pair(preset)
        with self._lock:
            self.send(select_packet)
            self.send(effect)

    def set_zones(self, colors: list[tuple[int, int, int]]) -> None:
        if len(colors) != ZONE_COUNT:
            raise ValueError(f"expected {ZONE_COUNT} zone colors")
        if self.group_masks:
            groups: dict[tuple[int, int, int], int] = {}
            for index, color in enumerate(colors):
                groups[color] = groups.get(color, 0) | (1 << index)
            items = [(mask, color) for color, mask in groups.items()]
        else:
            items = [(1 << index, color) for index, color in enumerate(colors)]
        with self._lock:
            for mask, color in items:
                self.send(select(mask))
                self.send(effect_packet("static", 350, make_stops([color], "static"), 8, 1))

    def save_to_keyboard(self, *, confirm: bool, counter_path: Path, now: float | None = None) -> None:
        """Explicitly commit the live layer, at most once per 60 seconds."""
        if confirm is not True:
            raise PermissionError("save_to_keyboard requires explicit confirmation")
        current = time.time() if now is None else float(now)
        with self._lock:
            state: dict[str, Any] = {}
            if counter_path.exists():
                state = json.loads(counter_path.read_text(encoding="utf-8"))
            last = state.get("last_save_at")
            if last is not None and current - float(last) < 60:
                raise RuntimeError("keyboard save is rate limited to one operation per 60 seconds")
            self.send(save_packet())
            state["count"] = int(state.get("count", 0)) + 1
            state["last_save_at"] = current
            counter_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = counter_path.with_suffix(counter_path.suffix + ".tmp")
            temporary.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
            temporary.replace(counter_path)


class FakeDevice:
    """Offline device that records feature reports and can simulate failures."""

    def __init__(self, *, group_masks: bool = True):
        self.group_masks = group_masks
        self.packets: list[bytes] = []
        self.opened = True
        self.fail_next_send = False
        self.fail_open = False
        self.open_count = 0
        self.close_count = 0

    @property
    def connected(self) -> bool:
        return self.opened

    def open(self) -> None:
        self.open_count += 1
        if self.fail_open:
            raise OSError("fake open failure")
        self.opened = True

    def close(self) -> None:
        self.close_count += 1
        self.opened = False

    def reopen(self) -> None:
        self.close()
        self.open()

    def send(self, packet: bytes) -> None:
        if self.fail_next_send:
            self.fail_next_send = False
            raise OSError("fake send failure")
        if not self.opened:
            raise OSError("fake device is closed")
        self.packets.append(bytes(packet))

    def apply_hardware(self, preset: dict) -> None:
        from .protocol import hardware_pair

        for packet in hardware_pair(preset):
            self.send(packet)

    def set_zones(self, colors: list[tuple[int, int, int]]) -> None:
        if len(colors) != ZONE_COUNT:
            raise ValueError(f"expected {ZONE_COUNT} zone colors")
        if self.group_masks:
            groups: dict[tuple[int, int, int], int] = {}
            for index, color in enumerate(colors):
                groups[color] = groups.get(color, 0) | (1 << index)
            items = [(mask, color) for color, mask in groups.items()]
        else:
            items = [(1 << index, color) for index, color in enumerate(colors)]
        for mask, color in items:
            self.send(select(mask))
            self.send(effect_packet("static", 350, make_stops([color], "static"), 8, 1))

    def save_to_keyboard(self, *, confirm: bool, counter_path: Path, now: float | None = None) -> None:
        if confirm is not True:
            raise PermissionError("save_to_keyboard requires explicit confirmation")
        current = time.time() if now is None else float(now)
        state = json.loads(counter_path.read_text(encoding="utf-8")) if counter_path.exists() else {}
        last = state.get("last_save_at")
        if last is not None and current - float(last) < 60:
            raise RuntimeError("keyboard save is rate limited to one operation per 60 seconds")
        self.send(save_packet())
        state["count"] = int(state.get("count", 0)) + 1
        state["last_save_at"] = current
        counter_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = counter_path.with_suffix(counter_path.suffix + ".tmp")
        temporary.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        temporary.replace(counter_path)
