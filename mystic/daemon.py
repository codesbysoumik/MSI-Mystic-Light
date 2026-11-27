"""Always-running Windows daemon orchestration for Phases B and C."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from copy import deepcopy
from pathlib import Path
from typing import Any, Callable

from .autostart import set_start_at_login
from .control import ControlServer
from .device import MysticDevice
from .engine import Engine
from .hotkey import GlobalHotkey, parse_hotkey
from .keys_raw import RawInputListener
from .layout import load_keymap
from .memory import process_rss_bytes
from .paths import (
    control_endpoint_path,
    control_token_path,
    data_dir,
    last_preset_path,
    save_counter_path,
    settings_path,
)
from .power import PowerMonitor
from .presets import PresetStore
from .tray import Tray

DEFAULT_SETTINGS = {
    "autostart": True,
    "hotkey": "ctrl+alt+r",
    "group_masks": True,
    "reactive_source": "builtin",
}


def load_settings(path: Path) -> dict[str, Any]:
    settings = deepcopy(DEFAULT_SETTINGS)
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                settings.update(loaded)
        except (OSError, json.JSONDecodeError):
            pass
    if not isinstance(settings.get("autostart"), bool):
        settings["autostart"] = True
    if not isinstance(settings.get("hotkey"), str):
        settings["hotkey"] = DEFAULT_SETTINGS["hotkey"]
    if not isinstance(settings.get("group_masks"), bool):
        settings["group_masks"] = True
    source = settings.get("reactive_source")
    if source != "all" and source != "builtin" and not isinstance(source, list):
        settings["reactive_source"] = "builtin"
    return settings


def save_settings(path: Path, settings: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


class ReactiveUnavailable(RuntimeError):
    """Raised when a reactive preset cannot run without a Raw Input source."""


def is_reactive(preset: dict) -> bool:
    return preset.get("type") == "reactive" or preset.get("effect") == "reactive"


class Daemon:
    """Wire Phase A core services into the Phase B desktop lifecycle."""

    def __init__(
        self,
        *,
        root: Path | None = None,
        device_factory=MysticDevice,
        tray_factory=Tray,
        hotkey_factory=GlobalHotkey,
        power_factory=PowerMonitor,
        raw_input_factory=RawInputListener,
        control_factory=ControlServer,
        autostart_setter=set_start_at_login,
        sleep_fn=time.sleep,
        clock=time.monotonic,
        status_sink: Callable[[str], None] | None = None,
    ):
        self.root = Path(root) if root is not None else data_dir()
        self.root.mkdir(parents=True, exist_ok=True)
        self.settings_file = self.root / "settings.json"
        self.last_file = self.root / "last_preset.txt"
        self.store = PresetStore(self.root / "presets.json")
        self.presets = self.store.load()
        self.settings = load_settings(self.settings_file)
        self.status_messages: list[str] = []
        self.status_sink = status_sink or (lambda message: None)
        self.sleep_fn = sleep_fn
        self.clock = clock
        self.autostart_setter = autostart_setter
        self.device = device_factory(group_masks=self.settings["group_masks"])
        self.engine = Engine(self.device, status=self._status)
        self.tray_factory = tray_factory
        self.hotkey_factory = hotkey_factory
        self.power_factory = power_factory
        self.raw_input_factory = raw_input_factory
        self.control_factory = control_factory
        self.tray = None
        self.hotkey = None
        self.power = None
        self.control = None
        self.raw_input = None
        self.reactive_enabled = False
        self._stop = threading.Event()
        self._startup_thread: threading.Thread | None = None
        self._reapply_timer: threading.Timer | None = None
        self._lifecycle_lock = threading.RLock()
        self._apply_lock = threading.RLock()
        self._current_name = self._read_last_name()
        self._cycle_index = list(self.presets).index(self._current_name) if self._current_name in self.presets else 0

    def _read_last_name(self) -> str:
        try:
            name = self.last_file.read_text(encoding="utf-8").strip()
        except OSError:
            name = ""
        return name if name in self.presets else next(iter(self.presets), "")

    @property
    def current_name(self) -> str:
        return self._current_name

    @property
    def idle_memory_bytes(self) -> int:
        return process_rss_bytes()

    @property
    def raw_input_status(self) -> str:
        if self.raw_input is None:
            return "disabled: Raw Input listener not started"
        if self.reactive_enabled:
            return "enabled"
        return self.raw_input.error or "disabled: Raw Input registration failed"

    def _start_raw_input(self) -> None:
        if self.raw_input is not None:
            self.raw_input.stop()
        try:
            keymap = load_keymap(self.root / "keymap.json")
        except (OSError, ValueError) as exc:
            self._status(f"reactive presets disabled: invalid keymap: {exc}")
            keymap = {}
        self.raw_input = self.raw_input_factory(
            source=self.settings["reactive_source"],
            keymap=keymap,
            on_position=self.engine.add_reactive_hit,
            status=self._status,
        )
        self.reactive_enabled = bool(self.raw_input.start())
        if not self.reactive_enabled and self.raw_input.error is None:
            self._status("reactive presets disabled: Raw Input registration failed")

    def _status(self, message: str) -> None:
        self.status_messages.append(message)
        self.status_sink(message)
        if message == "device reconnected" and self.tray is not None and getattr(self.tray, "icon", None) is not None:
            notify = getattr(self.tray.icon, "notify", None)
            if notify:
                notify("Mystic Light", "Keyboard reconnected")

    def start(self) -> None:
        with self._lifecycle_lock:
            if not self._stop.is_set() and self.control is not None:
                return
            self._stop.clear()
            try:
                self.autostart_setter(self.settings["autostart"])
            except OSError as exc:
                self._status(f"autostart unavailable: {exc}")
            self.control = self.control_factory(control_token_path_for(self.root), control_endpoint_path_for(self.root), self.dispatch)
            self.control.start()
            try:
                parse_hotkey(self.settings["hotkey"])
                self.hotkey = self.hotkey_factory(self.settings["hotkey"], self.cycle)
                self.hotkey.start()
            except (OSError, ValueError) as exc:
                self.hotkey = None
                self._status(f"hotkey unavailable: {exc}")
            self.power = self.power_factory(self._power_event)
            self.power.start()
            self._start_raw_input()
            self._startup_thread = threading.Thread(target=self._startup_apply, name="mystic-startup", daemon=True)
            self._startup_thread.start()

    def run(self) -> None:
        self.start()
        try:
            self.tray = self.tray_factory(
                presets=self.presets,
                on_apply=self.apply_preset,
                on_open_settings=self.open_settings,
                on_cycle=self.cycle,
                on_quit=self.stop,
            )
            self.tray.start()
        finally:
            self.stop()

    def _startup_apply(self) -> None:
        if not self._current_name:
            self._status("no presets available")
            return
        deadline = self.clock() + 60.0
        first = True
        while not self._stop.is_set() and (first or self.clock() <= deadline):
            first = False
            try:
                self.apply_preset(self._current_name, remember=False)
                return
            except ReactiveUnavailable:
                return
            except OSError as exc:
                self._status(f"keyboard unavailable; retrying for up to 60 seconds: {exc}")
                if self.clock() >= deadline:
                    self._status("keyboard startup retry window expired")
                    return
                self.sleep_fn(3.0)

    def apply_preset(self, name: str, *, remember: bool = True) -> dict:
        with self._apply_lock:
            if name not in self.presets:
                raise KeyError(f"unknown preset: {name}")
            if is_reactive(self.presets[name]) and not self.reactive_enabled:
                message = self.raw_input.error if self.raw_input is not None else "Raw Input is not available"
                raise ReactiveUnavailable(f"reactive presets disabled: {message}")
            self.device.open()
            self.engine.apply(self.presets[name])
            self._current_name = name
            self._cycle_index = list(self.presets).index(name)
            if remember:
                self.last_file.parent.mkdir(parents=True, exist_ok=True)
                self.last_file.write_text(name, encoding="utf-8")
            return {"name": name, "type": self.presets[name]["type"]}

    def cycle(self) -> dict:
        names = list(self.presets)
        if not names:
            raise RuntimeError("no presets available")
        name = names[(self._cycle_index + 1) % len(names)]
        return self.apply_preset(name)

    def _power_event(self, kind: str) -> None:
        self._status(f"power event: {kind}")
        with self._lifecycle_lock:
            if self._reapply_timer is not None:
                self._reapply_timer.cancel()
            self._reapply_timer = threading.Timer(1.0, self._reapply_current)
            self._reapply_timer.daemon = True
            self._reapply_timer.start()

    def _reapply_current(self) -> None:
        with self._lifecycle_lock:
            self._reapply_timer = None
        if self._stop.is_set() or not self._current_name:
            return
        try:
            self.apply_preset(self._current_name, remember=False)
        except ReactiveUnavailable as exc:
            self._status(str(exc))
        except OSError as exc:
            self._status(f"resume reapply failed: {exc}")

    def reload_presets(self) -> dict:
        self.presets = self.store.load()
        if self._current_name not in self.presets:
            self._current_name = next(iter(self.presets), "")
        if self.tray is not None:
            self.tray.update(self.presets)
        return {"presets": list(self.presets), "errors": list(self.store.errors)}

    def set_setting(self, key: str, value: Any) -> dict:
        if key not in {"autostart", "hotkey", "group_masks", "reactive_source"}:
            raise KeyError(f"unsupported setting: {key}")
        if key == "autostart":
            if not isinstance(value, bool):
                raise ValueError("autostart must be boolean")
            self.autostart_setter(value)
        elif key == "hotkey":
            if not isinstance(value, str):
                raise ValueError("hotkey must be a string")
            parse_hotkey(value)
            if self.hotkey is not None:
                self.hotkey.stop()
            self.hotkey = self.hotkey_factory(value, self.cycle)
            self.hotkey.start()
        elif key == "group_masks":
            if not isinstance(value, bool):
                raise ValueError("group_masks must be boolean")
            self.device.group_masks = value
        elif key == "reactive_source":
            if value != "all" and value != "builtin" and not isinstance(value, list):
                raise ValueError("reactive_source must be builtin, all, or a list of device ids")
        self.settings[key] = value
        save_settings(self.settings_file, self.settings)
        if key == "reactive_source" and self.control is not None:
            self._start_raw_input()
        return {key: value}

    def state(self) -> dict:
        return {
            "current_preset": self._current_name,
            "presets": list(self.presets),
            "device_connected": bool(getattr(self.device, "connected", False)),
            "status": list(self.status_messages[-20:]),
            "settings": deepcopy(self.settings),
            "raw_input": self.raw_input_status,
        }

    def list_keyboards(self) -> dict:
        devices = self.raw_input.recent_devices() if self.raw_input is not None else []
        return {"devices": devices, "message": self.raw_input_status}

    def save_to_keyboard(self, name: str, confirm: bool) -> dict:
        if not confirm:
            raise PermissionError("save_to_keyboard requires confirm=true")
        if name not in self.presets or self.presets[name]["type"] != "hardware":
            raise ValueError("only hardware presets can be saved to keyboard")
        self.apply_preset(name)
        self.device.save_to_keyboard(confirm=True, counter_path=self.root / "save_counter.json")
        return {"saved": name}

    def open_settings(self) -> dict:
        # Keep PySide6 in the separate on-demand UI process, never in the daemon.
        if getattr(sys, "frozen", False):
            daemon_executable = Path(sys.executable)
            candidates = (
                daemon_executable.with_name("mystic-ui.exe"),
                daemon_executable.parent.parent / "mystic-ui" / "mystic-ui.exe",
            )
            ui_executable = next((candidate for candidate in candidates if candidate.exists()), None)
            if ui_executable is None:
                return {"started": False, "message": "mystic-ui.exe was not found beside the packaged daemon"}
            command = [str(ui_executable)]
        else:
            command = [sys.executable, "-m", "mystic", "ui"]
        subprocess.Popen(command, close_fds=True)
        return {"started": True, "message": "settings UI launched"}

    def dispatch(self, command: str, args: dict) -> Any:
        if command == "apply":
            return self.apply_preset(args["name"])
        if command == "state":
            return self.state()
        if command == "reload_presets":
            return self.reload_presets()
        if command == "set_setting":
            return self.set_setting(args["key"], args.get("value"))
        if command == "list_keyboards":
            return self.list_keyboards()
        if command == "save_to_keyboard":
            return self.save_to_keyboard(args["name"], args.get("confirm") is True)
        if command == "quit":
            self.stop()
            return {"quitting": True}
        raise KeyError(f"unknown control command: {command}")

    def stop(self) -> None:
        with self._lifecycle_lock:
            if self._stop.is_set():
                return
            self._stop.set()
            if self._reapply_timer is not None:
                self._reapply_timer.cancel()
                self._reapply_timer = None
            if self.hotkey is not None:
                self.hotkey.stop()
                self.hotkey = None
            if self.power is not None:
                self.power.stop()
                self.power = None
            if self.raw_input is not None:
                self.raw_input.stop()
                self.raw_input = None
                self.reactive_enabled = False
            if self.control is not None:
                self.control.stop()
                self.control = None
            if self.tray is not None:
                self.tray.stop()
            self.engine.halt()
            self.device.close()


def control_token_path_for(root: Path) -> Path:
    return root / "control_token"


def control_endpoint_path_for(root: Path) -> Path:
    return root / "control_endpoint.json"


def run_daemon(*, root: Path | None = None, instance_factory=None, daemon_factory=Daemon) -> int:
    from .single_instance import SingleInstance

    guard = (instance_factory or SingleInstance)()
    if not guard.acquire():
        print("Mystic Light daemon is already running")
        return 0
    daemon = daemon_factory(root=root)
    try:
        daemon.run()
        return 0
    except KeyboardInterrupt:
        return 130
    finally:
        daemon.stop()
        guard.release()
