"""Single-instance guard using a named Windows mutex."""

from __future__ import annotations

import ctypes
import os
import tempfile
from pathlib import Path

ERROR_ALREADY_EXISTS = 183


class SingleInstance:
    def __init__(self, name: str = "Local\\MysticLightDaemon"):
        self.name = name
        self._handle = None
        self._lock_path: Path | None = None
        self._lock_fd: int | None = None

    def acquire(self) -> bool:
        if os.name == "nt":
            kernel32 = ctypes.windll.kernel32
            kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
            kernel32.CreateMutexW.restype = ctypes.c_void_p
            kernel32.GetLastError.restype = ctypes.c_ulong
            self._handle = kernel32.CreateMutexW(None, True, self.name)
            if not self._handle:
                raise ctypes.WinError()
            if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
                self.release()
                return False
            return True
        # Development/test fallback for non-Windows hosts.
        safe_name = self.name.replace("\\", "_").replace("/", "_")
        self._lock_path = Path(tempfile.gettempdir()) / f"{safe_name}.lock"
        try:
            self._lock_fd = os.open(self._lock_path, os.O_CREAT | os.O_EXCL | os.O_RDWR)
            return True
        except FileExistsError:
            return False

    def release(self) -> None:
        if self._handle is not None:
            ctypes.windll.kernel32.ReleaseMutex(self._handle)
            ctypes.windll.kernel32.CloseHandle(self._handle)
            self._handle = None
        if self._lock_fd is not None:
            os.close(self._lock_fd)
            self._lock_fd = None
            if self._lock_path is not None:
                try:
                    self._lock_path.unlink()
                except FileNotFoundError:
                    pass

    def __enter__(self):
        if not self.acquire():
            raise RuntimeError("another Mystic Light daemon is already running")
        return self

    def __exit__(self, exc_type, exc, tb):
        self.release()
