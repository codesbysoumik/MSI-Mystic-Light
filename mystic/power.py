"""Windows power-resume and session-unlock notifications."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import threading

WM_POWERBROADCAST = 0x0218
PBT_APMRESUMEAUTOMATIC = 0x0012
PBT_APMRESUMESUSPEND = 0x0007
WM_WTSSESSION_CHANGE = 0x02B1
WTS_SESSION_UNLOCK = 0x0008
NOTIFY_FOR_THIS_SESSION = 0
WM_QUIT = 0x0012
HWND_MESSAGE = wt.HWND(-3)

# LONG_PTR/UINT_PTR are pointer-sized on both 32-bit and 64-bit Windows.
LRESULT = ctypes.c_ssize_t
WPARAM = ctypes.c_size_t
LPARAM = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, WPARAM, LPARAM)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wt.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int), ("hInstance", wt.HINSTANCE), ("hIcon", wt.HANDLE),
        ("hCursor", wt.HANDLE), ("hbrBackground", wt.HANDLE), ("lpszMenuName", wt.LPCWSTR),
        ("lpszClassName", wt.LPCWSTR),
    ]


def configure_user32(user32) -> None:
    """Declare pointer-sized DefWindowProcW arguments and return value."""
    user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, WPARAM, LPARAM]
    user32.DefWindowProcW.restype = LRESULT


def make_window_proc(user32, callback):
    """Create the typed message callback used by the message-only window."""
    configure_user32(user32)

    def wnd_proc(hwnd, message, wparam, lparam):
        if message == WM_POWERBROADCAST and wparam in (PBT_APMRESUMEAUTOMATIC, PBT_APMRESUMESUSPEND):
            callback("resume")
            return 1
        if message == WM_WTSSESSION_CHANGE and wparam == WTS_SESSION_UNLOCK:
            callback("unlock")
            return 0
        return user32.DefWindowProcW(hwnd, message, wparam, lparam)

    return WNDPROC(wnd_proc)


class PowerMonitor:
    def __init__(self, callback):
        self.callback = callback
        self._thread: threading.Thread | None = None
        self._thread_id: int | None = None
        self._ready = threading.Event()
        self._error: BaseException | None = None
        self._hwnd = None
        self._proc = None

    def start(self) -> None:
        if os.name != "nt":
            return
        if self._thread is not None:
            return
        self._ready.clear()
        self._error = None
        self._thread = threading.Thread(target=self._run, name="mystic-power", daemon=True)
        self._thread.start()
        self._ready.wait(2)
        if self._error:
            error, self._error = self._error, None
            self._thread = None
            raise error

    def _run(self) -> None:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        self._thread_id = kernel32.GetCurrentThreadId()

        self._proc = make_window_proc(user32, self.callback)
        class_name = f"MysticPowerMonitor_{self._thread_id}"
        hinst = kernel32.GetModuleHandleW(None)
        wc = WNDCLASSW()
        wc.lpfnWndProc = self._proc
        wc.hInstance = hinst
        wc.lpszClassName = class_name
        if not user32.RegisterClassW(ctypes.byref(wc)):
            self._error = ctypes.WinError()
            self._ready.set()
            return
        self._hwnd = user32.CreateWindowExW(0, class_name, "mystic-power", 0, 0, 0, 0, 0, HWND_MESSAGE, None, hinst, None)
        if not self._hwnd:
            self._error = ctypes.WinError()
            self._ready.set()
            return
        wtsapi = ctypes.windll.wtsapi32
        if not wtsapi.WTSRegisterSessionNotification(self._hwnd, NOTIFY_FOR_THIS_SESSION):
            self._error = ctypes.WinError()
            self._ready.set()
            return
        self._ready.set()
        msg = wt.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            wtsapi.WTSUnRegisterSessionNotification(self._hwnd)
            user32.DestroyWindow(self._hwnd)
            self._hwnd = None
            self._thread_id = None

    def stop(self) -> None:
        if self._thread is None:
            return
        if os.name == "nt" and self._thread_id is not None:
            ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        self._thread.join(timeout=2)
        self._thread = None
        self._thread_id = None
