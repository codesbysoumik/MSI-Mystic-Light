"""HKCU Run registration for the hidden Windows daemon."""

from __future__ import annotations

import os
import sys
from pathlib import Path

RUN_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "MysticLight"


def daemon_command() -> str:
    executable = Path(sys.executable)
    # PyInstaller sets ``sys.frozen`` and the daemon executable itself is the
    # launch target.  Do not append ``-m mystic daemon`` to a frozen binary.
    if getattr(sys, "frozen", False):
        return f'"{executable}"'
    if executable.name.lower() == "python.exe":
        pythonw = executable.with_name("pythonw.exe")
        if pythonw.exists():
            executable = pythonw
    return f'"{executable}" -m mystic daemon'


def set_start_at_login(enabled: bool, *, command: str | None = None) -> None:
    if os.name != "nt":
        raise OSError("Mystic Light autostart requires Windows")
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_PATH, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, command or daemon_command())
        else:
            try:
                winreg.DeleteValue(key, RUN_NAME)
            except FileNotFoundError:
                pass


def is_enabled() -> bool:
    if os.name != "nt":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_PATH, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, RUN_NAME)
            return bool(value)
    except FileNotFoundError:
        return False
