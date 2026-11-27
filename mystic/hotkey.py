"""Global RegisterHotKey integration; no global keyboard hook is used."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import threading

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012

MODIFIERS = {"alt": MOD_ALT, "ctrl": MOD_CONTROL, "control": MOD_CONTROL, "shift": MOD_SHIFT, "win": MOD_WIN, "windows": MOD_WIN}
SPECIAL_KEYS = {"space": 0x20, "enter": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28}


def parse_hotkey(spec: str) -> tuple[int, int]:
    parts = [part.strip().lower() for part in spec.split("+") if part.strip()]
    if not parts:
        raise ValueError("hotkey cannot be empty")
    modifiers = 0
    key = None
    for part in parts:
        if part in MODIFIERS:
            modifiers |= MODIFIERS[part]
        elif key is None:
            if part in SPECIAL_KEYS:
                key = SPECIAL_KEYS[part]
            elif len(part) == 1:
                key = ord(part.upper())
            elif len(part) in (2, 3) and part[0] == "f" and part[1:].isdigit() and 1 <= int(part[1:]) <= 12:
                key = 0x70 + int(part[1:]) - 1
            else:
                raise ValueError(f"unsupported hotkey key: {part}")
        else:
            raise ValueError("hotkey must contain one non-modifier key")
    if key is None:
        raise ValueError("hotkey must contain a key")
    return modifiers, key


class GlobalHotkey:
    def __init__(self, spec: str, callback):
        self.spec = spec
        self.callback = callback
        self.modifiers, self.vk = parse_hotkey(spec)
        self._thread: threading.Thread | None = None
        self._thread_id: int | None = None
        self._ready = threading.Event()
        self._error: BaseException | None = None

    def start(self) -> None:
        if os.name != "nt":
            raise OSError("RegisterHotKey requires Windows")
        if self._thread is not None:
            return
        self._ready.clear()
        self._error = None
        self._thread = threading.Thread(target=self._run, name="mystic-hotkey", daemon=True)
        self._thread.start()
        self._ready.wait(2)
        if self._error:
            error, self._error = self._error, None
            self._thread = None
            raise error

    def _run(self) -> None:
        user32 = ctypes.windll.user32
        self._thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
        if not user32.RegisterHotKey(None, 1, self.modifiers, self.vk):
            self._error = ctypes.WinError()
            self._ready.set()
            return
        self._ready.set()
        msg = wt.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY and msg.wParam == 1:
                    self.callback()
        finally:
            user32.UnregisterHotKey(None, 1)
            self._thread_id = None

    def stop(self) -> None:
        if self._thread is None:
            return
        if os.name == "nt" and self._thread_id is not None:
            ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        self._thread.join(timeout=2)
        self._thread = None
        self._thread_id = None
