"""Windows Raw Input listener with per-device filtering.

The message thread resolves a key to a continuous layout position and queues
only that position. Key names, scan codes, and raw key events are not retained.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import threading
import time
from collections import OrderedDict
from queue import Empty, Queue

from .layout import key_pos

WM_INPUT = 0x00FF
WM_QUIT = 0x0012
RIDEV_INPUTSINK = 0x00000100
RID_INPUT = 0x10000003
RIDI_DEVICENAME = 0x20000007
RIM_TYPEKEYBOARD = 1
RI_KEY_BREAK = 0x01
RI_KEY_E0 = 0x02
HWND_MESSAGE = wt.HWND(-3)
PM_REMOVE = 1

BUILTIN_DEVICE_ID = r"\\?\ACPI#MSI0007"
BUILTIN_FALLBACK_PREFIX = r"\\?\ACPI#"
VALID_SOURCES = {"builtin", "all"}

VK_NUMPAD0 = 0x60
VK_NUMPAD9 = 0x69
VK_MULTIPLY = 0x6A
VK_ADD = 0x6B
VK_SUBTRACT = 0x6D
VK_DECIMAL = 0x6E
VK_DIVIDE = 0x6F
VK_NUMLOCK = 0x90

LRESULT = ctypes.c_ssize_t
WPARAM = ctypes.c_size_t
LPARAM = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, WPARAM, LPARAM)


class RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [
        ("usUsagePage", wt.USHORT),
        ("usUsage", wt.USHORT),
        ("dwFlags", wt.DWORD),
        ("hwndTarget", wt.HWND),
    ]


class RAWINPUTHEADER(ctypes.Structure):
    _fields_ = [
        ("dwType", wt.DWORD),
        ("dwSize", wt.DWORD),
        ("hDevice", wt.HANDLE),
        ("wParam", WPARAM),
    ]


class RAWKEYBOARD(ctypes.Structure):
    _fields_ = [
        ("MakeCode", wt.USHORT),
        ("Flags", wt.USHORT),
        ("Reserved", wt.USHORT),
        ("VKey", wt.USHORT),
        ("Message", wt.UINT),
        ("ExtraInformation", wt.ULONG),
    ]


class RAWINPUT_KEYBOARD(ctypes.Structure):
    _fields_ = [("header", RAWINPUTHEADER), ("keyboard", RAWKEYBOARD)]


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wt.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wt.HINSTANCE),
        ("hIcon", wt.HANDLE),
        ("hCursor", wt.HANDLE),
        ("hbrBackground", wt.HANDLE),
        ("lpszMenuName", wt.LPCWSTR),
        ("lpszClassName", wt.LPCWSTR),
    ]


SCAN_TO_KEY = {
    0x01: "esc", 0x02: "1", 0x03: "2", 0x04: "3", 0x05: "4", 0x06: "5", 0x07: "6", 0x08: "7", 0x09: "8", 0x0A: "9", 0x0B: "0", 0x0C: "-", 0x0D: "=", 0x0E: "backspace", 0x0F: "tab",
    0x10: "q", 0x11: "w", 0x12: "e", 0x13: "r", 0x14: "t", 0x15: "y", 0x16: "u", 0x17: "i", 0x18: "o", 0x19: "p", 0x1A: "[", 0x1B: "]", 0x1C: "enter", 0x1D: "ctrl",
    0x1E: "a", 0x1F: "s", 0x20: "d", 0x21: "f", 0x22: "g", 0x23: "h", 0x24: "j", 0x25: "k", 0x26: "l", 0x27: ";", 0x28: "'", 0x29: "`", 0x2A: "shift", 0x2B: "\\",
    0x2C: "z", 0x2D: "x", 0x2E: "c", 0x2F: "v", 0x30: "b", 0x31: "n", 0x32: "m", 0x33: ",", 0x34: ".", 0x35: "/", 0x36: "right shift", 0x37: "*", 0x38: "alt", 0x39: "space", 0x3A: "caps lock",
    0x3B: "f1", 0x3C: "f2", 0x3D: "f3", 0x3E: "f4", 0x3F: "f5", 0x40: "f6", 0x41: "f7", 0x42: "f8", 0x43: "f9", 0x44: "f10", 0x45: "num lock", 0x46: "scroll lock",
    0x47: "7", 0x48: "8", 0x49: "9", 0x4A: "-", 0x4B: "4", 0x4C: "5", 0x4D: "6", 0x4E: "+", 0x4F: "1", 0x50: "2", 0x51: "3", 0x52: "0", 0x53: ".",
    0x57: "f11", 0x58: "f12",
}

EXTENDED_SCAN_TO_KEY = {
    0x1C: ("enter", True), 0x1D: ("right ctrl", False), 0x35: ("/", True), 0x38: ("right alt", False),
    0x47: ("home", False), 0x48: ("up", False), 0x49: ("page up", False), 0x4B: ("left", False), 0x4D: ("right", False),
    0x4F: ("end", False), 0x50: ("down", False), 0x51: ("page down", False), 0x52: ("insert", False), 0x53: ("delete", False),
}

NUMPAD_VKEY_TO_KEY = {
    **{VK_NUMPAD0 + index: str(index) for index in range(10)},
    VK_MULTIPLY: "*", VK_ADD: "+", VK_SUBTRACT: "-", VK_DECIMAL: ".", VK_DIVIDE: "/",
}


def device_id(path: str) -> str:
    """Return the stable first-two-segment Raw Input device id."""
    parts = path.split("#")
    return "#".join(parts[:2]) if len(parts) >= 2 else path


def source_matches(path: str, source: str | list[str], *, seen_device_ids: set[str] | None = None) -> bool:
    """Apply the spec's builtin/all/device-id filter without matching full paths."""
    normalized_path = path.lower()
    current_id = device_id(path).lower()
    if source == "all":
        return True
    if isinstance(source, list):
        allowed = {str(item).lower() for item in source}
        return current_id in allowed
    if source != "builtin":
        raise ValueError("reactive_source must be builtin, all, or a list of device ids")
    builtin_id = BUILTIN_DEVICE_ID.lower()
    if current_id == builtin_id:
        return True
    seen = {item.lower() for item in (seen_device_ids or set())}
    return builtin_id not in seen and normalized_path.startswith(BUILTIN_FALLBACK_PREFIX.lower())


def key_name_from_raw(make_code: int, e0: bool, vkey: int) -> tuple[str, bool] | None:
    """Map scan code plus E0/VKey information to (layout name, keypad flag)."""
    if VK_NUMPAD0 <= vkey <= VK_NUMPAD9 or vkey in NUMPAD_VKEY_TO_KEY:
        return NUMPAD_VKEY_TO_KEY[vkey], True
    if vkey == VK_NUMLOCK:
        return "num lock", True
    if e0:
        return EXTENDED_SCAN_TO_KEY.get(make_code)
    name = SCAN_TO_KEY.get(make_code)
    if name is None:
        return None
    keypad = make_code in {0x37, 0x45, 0x47, 0x48, 0x49, 0x4A, 0x4B, 0x4C, 0x4D, 0x4E, 0x4F, 0x50, 0x51, 0x52, 0x53}
    return name, keypad


class RawInputListener:
    """Message-window Raw Input listener with a position-only dispatch queue."""

    def __init__(self, *, source: str | list[str] = "builtin", keymap: dict[str, int] | None = None, on_position=None, status=None):
        if source not in VALID_SOURCES and not isinstance(source, list):
            raise ValueError("reactive_source must be builtin, all, or a list of device ids")
        self.source = source
        self.keymap = keymap or {}
        self.on_position = on_position or (lambda x, y: None)
        self.status = status or (lambda message: None)
        self.queue: Queue[tuple[float, float]] = Queue()
        self._devices: OrderedDict[str, float] = OrderedDict()
        self._seen_device_ids: set[str] = set()
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._dispatch_thread: threading.Thread | None = None
        self._thread: threading.Thread | None = None
        self._thread_id: int | None = None
        self._hwnd = None
        self._proc = None
        self._enabled = False
        self.error: str | None = None

    @property
    def enabled(self) -> bool:
        return self._enabled

    def recent_devices(self) -> list[str]:
        return list(self._devices)

    def start(self) -> bool:
        if os.name != "nt":
            self.error = "Raw Input is available only on Windows"
            self.status(f"reactive presets disabled: {self.error}")
            return False
        if self._thread is not None:
            return self._enabled
        self._stop.clear()
        self._ready.clear()
        self.error = None
        self._enabled = False
        self._dispatch_thread = threading.Thread(target=self._dispatch_loop, name="mystic-raw-dispatch", daemon=True)
        self._dispatch_thread.start()
        self._thread = threading.Thread(target=self._run, name="mystic-raw-input", daemon=True)
        self._thread.start()
        self._ready.wait(2)
        if not self._enabled:
            self.stop()
        return self._enabled

    def _configure_user32(self, user32):
        user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, WPARAM, LPARAM]
        user32.DefWindowProcW.restype = LRESULT
        user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
        user32.RegisterClassW.restype = wt.ATOM
        user32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
        user32.CreateWindowExW.restype = wt.HWND
        user32.RegisterRawInputDevices.argtypes = [ctypes.POINTER(RAWINPUTDEVICE), wt.UINT, wt.UINT]
        user32.RegisterRawInputDevices.restype = wt.BOOL
        user32.GetRawInputData.argtypes = [wt.HANDLE, wt.UINT, ctypes.c_void_p, ctypes.POINTER(wt.UINT), wt.UINT]
        user32.GetRawInputData.restype = wt.UINT
        user32.GetRawInputDeviceInfoW.argtypes = [wt.HANDLE, wt.UINT, ctypes.c_void_p, ctypes.POINTER(wt.UINT)]
        user32.GetRawInputDeviceInfoW.restype = wt.UINT
        user32.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]
        user32.GetMessageW.restype = wt.BOOL
        user32.DispatchMessageW.argtypes = [ctypes.POINTER(wt.MSG)]
        user32.DispatchMessageW.restype = LRESULT

    def _run(self) -> None:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        self._configure_user32(user32)
        self._thread_id = kernel32.GetCurrentThreadId()

        def wnd_proc(hwnd, message, wparam, lparam):
            if message == WM_INPUT:
                try:
                    self._handle_wm_input(lparam, user32)
                except Exception as exc:
                    self.status(f"Raw Input event error: {exc}")
                return 0
            return user32.DefWindowProcW(hwnd, message, wparam, lparam)

        self._proc = WNDPROC(wnd_proc)
        hinst = kernel32.GetModuleHandleW(None)
        class_name = f"MysticRawInput_{self._thread_id}"
        wc = WNDCLASSW()
        wc.lpfnWndProc = self._proc
        wc.hInstance = hinst
        wc.lpszClassName = class_name
        if not user32.RegisterClassW(ctypes.byref(wc)):
            self._fail("Raw Input window class registration failed")
            return
        self._hwnd = user32.CreateWindowExW(0, class_name, "mystic-raw-input", 0, 0, 0, 0, 0, HWND_MESSAGE, None, hinst, None)
        if not self._hwnd:
            self._fail("Raw Input message window creation failed")
            return
        rid = RAWINPUTDEVICE(0x01, 0x06, RIDEV_INPUTSINK, self._hwnd)
        if not user32.RegisterRawInputDevices(ctypes.byref(rid), 1, ctypes.sizeof(RAWINPUTDEVICE)):
            self._fail("Raw Input registration failed")
            return
        self._enabled = True
        self._ready.set()
        self.status("Raw Input listener enabled")
        msg = wt.MSG()
        try:
            while not self._stop.is_set() and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            self._enabled = False
            if self._hwnd:
                user32.DestroyWindow(self._hwnd)
                self._hwnd = None
            self._thread_id = None

    def _fail(self, message: str) -> None:
        self.error = message
        self._enabled = False
        self.status(f"reactive presets disabled: {message}")
        self._ready.set()

    def _dispatch_loop(self) -> None:
        while not self._stop.is_set():
            try:
                position = self.queue.get(timeout=0.2)
            except Empty:
                continue
            try:
                self.on_position(*position)
            except Exception as exc:
                self.status(f"Raw Input position dispatch error: {exc}")

    def _device_name(self, handle, user32) -> str:
        size = wt.UINT(0)
        user32.GetRawInputDeviceInfoW(handle, RIDI_DEVICENAME, None, ctypes.byref(size))
        if not size.value:
            return ""
        buffer = ctypes.create_unicode_buffer(size.value + 1)
        user32.GetRawInputDeviceInfoW(handle, RIDI_DEVICENAME, buffer, ctypes.byref(size))
        return buffer.value

    def _handle_wm_input(self, lparam, user32) -> None:
        size = wt.UINT(0)
        handle = wt.HANDLE(lparam)
        user32.GetRawInputData(handle, RID_INPUT, None, ctypes.byref(size), ctypes.sizeof(RAWINPUTHEADER))
        if not size.value:
            return
        buffer = ctypes.create_string_buffer(size.value)
        got = user32.GetRawInputData(handle, RID_INPUT, buffer, ctypes.byref(size), ctypes.sizeof(RAWINPUTHEADER))
        if got == 0xFFFFFFFF or got < ctypes.sizeof(RAWINPUT_KEYBOARD):
            return
        raw = RAWINPUT_KEYBOARD.from_buffer_copy(buffer.raw[:ctypes.sizeof(RAWINPUT_KEYBOARD)])
        if raw.header.dwType != RIM_TYPEKEYBOARD:
            return
        path = self._device_name(raw.header.hDevice, user32)
        if not path:
            return
        self.process_raw_key(path, raw.keyboard.MakeCode, bool(raw.keyboard.Flags & RI_KEY_E0), raw.keyboard.VKey, bool(raw.keyboard.Flags & RI_KEY_BREAK))

    def process_raw_key(self, path: str, make_code: int, e0: bool, vkey: int, key_up: bool = False) -> bool:
        """Process one raw event; only the resulting position enters the queue."""
        identifier = device_id(path)
        first_seen = identifier not in self._seen_device_ids
        self._seen_device_ids.add(identifier)
        self._devices.pop(identifier, None)
        self._devices[identifier] = time.monotonic()
        while len(self._devices) > 32:
            self._devices.popitem(last=False)
        if first_seen:
            self.status(f"Raw Input device detected: {identifier}")
        if key_up or not source_matches(path, self.source, seen_device_ids=self._seen_device_ids):
            return False
        mapped = key_name_from_raw(make_code, e0, vkey)
        if mapped is None:
            return False
        name, keypad = mapped
        position = key_pos(name, keypad=keypad, overrides=self.keymap)
        if position is None:
            return False
        self.queue.put(position)
        return True

    def stop(self) -> None:
        self._stop.set()
        if os.name == "nt" and self._thread_id is not None:
            ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        if self._thread is not None:
            self._thread.join(timeout=2)
        if self._dispatch_thread is not None:
            self._dispatch_thread.join(timeout=2)
        self._thread = None
        self._dispatch_thread = None
        self._thread_id = None
        self._enabled = False
