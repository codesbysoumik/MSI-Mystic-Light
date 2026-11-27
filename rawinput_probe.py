"""rawinput_probe.py - shows WHICH keyboard each key press comes from (Windows Raw Input).

Run:  python rawinput_probe.py
Press a few keys on the laptop keyboard, then a few on the external keyboard.
Each line prints the device path (contains VID_xxxx&PID_xxxx), the key and its scan code.
Ctrl+C to quit. Nothing is stored or logged to disk, and keys are not blocked.

UNTESTED on real hardware when written: if it errors, paste the traceback.
"""
import ctypes
import ctypes.wintypes as wt
import re
import time

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

WM_INPUT = 0x00FF
RIDEV_INPUTSINK = 0x00000100
RID_INPUT = 0x10000003
RIDI_DEVICENAME = 0x20000007
RIM_TYPEKEYBOARD = 1
RI_KEY_BREAK = 0x01
RI_KEY_E0 = 0x02
HWND_MESSAGE = wt.HWND(-3)
PM_REMOVE = 1

LRESULT = ctypes.c_ssize_t


class RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [("usUsagePage", wt.USHORT), ("usUsage", wt.USHORT),
                ("dwFlags", wt.DWORD), ("hwndTarget", wt.HWND)]


class RAWINPUTHEADER(ctypes.Structure):
    _fields_ = [("dwType", wt.DWORD), ("dwSize", wt.DWORD),
                ("hDevice", wt.HANDLE), ("wParam", wt.WPARAM)]


class RAWKEYBOARD(ctypes.Structure):
    _fields_ = [("MakeCode", wt.USHORT), ("Flags", wt.USHORT), ("Reserved", wt.USHORT),
                ("VKey", wt.USHORT), ("Message", wt.UINT), ("ExtraInformation", wt.ULONG)]


class RAWINPUT_KB(ctypes.Structure):          # header + keyboard member of the RAWINPUT union
    _fields_ = [("header", RAWINPUTHEADER), ("keyboard", RAWKEYBOARD)]


WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", wt.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", wt.HINSTANCE), ("hIcon", wt.HANDLE),
                ("hCursor", wt.HANDLE), ("hbrBackground", wt.HANDLE),
                ("lpszMenuName", wt.LPCWSTR), ("lpszClassName", wt.LPCWSTR)]


user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
user32.RegisterClassW.restype = wt.ATOM
user32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
user32.CreateWindowExW.restype = wt.HWND
user32.RegisterRawInputDevices.argtypes = [ctypes.POINTER(RAWINPUTDEVICE), wt.UINT, wt.UINT]
user32.RegisterRawInputDevices.restype = wt.BOOL
user32.GetRawInputData.argtypes = [wt.HANDLE, wt.UINT, ctypes.c_void_p, ctypes.POINTER(wt.UINT), wt.UINT]
user32.GetRawInputData.restype = wt.UINT
user32.GetRawInputDeviceInfoW.argtypes = [wt.HANDLE, wt.UINT, ctypes.c_void_p, ctypes.POINTER(wt.UINT)]
user32.GetRawInputDeviceInfoW.restype = wt.UINT
user32.PeekMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT, wt.UINT]
user32.PeekMessageW.restype = wt.BOOL
user32.DispatchMessageW.argtypes = [ctypes.POINTER(wt.MSG)]
kernel32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
kernel32.GetModuleHandleW.restype = wt.HMODULE

_names = {}


def device_name(handle):
    key = handle or 0
    if key in _names:
        return _names[key]
    size = wt.UINT(0)
    user32.GetRawInputDeviceInfoW(handle, RIDI_DEVICENAME, None, ctypes.byref(size))
    buf = ctypes.create_unicode_buffer(size.value + 1)
    user32.GetRawInputDeviceInfoW(handle, RIDI_DEVICENAME, buf, ctypes.byref(size))
    _names[key] = buf.value
    return buf.value


def short(name):
    m = re.search(r"VID_([0-9A-F]{4})&PID_([0-9A-F]{4})", name, re.I)
    return f"VID_{m.group(1)}&PID_{m.group(2)}" if m else name[:60]


def handle_wm_input(lparam):
    size = wt.UINT(0)
    user32.GetRawInputData(wt.HANDLE(lparam), RID_INPUT, None, ctypes.byref(size),
                           ctypes.sizeof(RAWINPUTHEADER))
    buf = ctypes.create_string_buffer(size.value)
    got = user32.GetRawInputData(wt.HANDLE(lparam), RID_INPUT, buf, ctypes.byref(size),
                                 ctypes.sizeof(RAWINPUTHEADER))
    if got == 0xFFFFFFFF or got == 0:
        return
    raw = RAWINPUT_KB.from_buffer_copy(buf.raw[:ctypes.sizeof(RAWINPUT_KB)])
    if raw.header.dwType != RIM_TYPEKEYBOARD:
        return
    kb = raw.keyboard
    if kb.Flags & RI_KEY_BREAK:               # key release, ignore
        return
    ext = "E0" if kb.Flags & RI_KEY_E0 else "  "
    print(f"{short(device_name(raw.header.hDevice)):22} vkey=0x{kb.VKey:02X} scan=0x{kb.MakeCode:02X} {ext}")


def wnd_proc(hwnd, msg, wparam, lparam):
    if msg == WM_INPUT:
        try:
            handle_wm_input(lparam)
        except Exception as exc:               # keep the loop alive
            print("error:", exc)
        return 0
    return user32.DefWindowProcW(hwnd, msg, wparam, lparam)


def main():
    proc = WNDPROC(wnd_proc)                   # keep a reference so it is not garbage collected
    hinst = kernel32.GetModuleHandleW(None)
    wc = WNDCLASSW()
    wc.lpfnWndProc = proc
    wc.hInstance = hinst
    wc.lpszClassName = "MysticRawProbe"
    if not user32.RegisterClassW(ctypes.byref(wc)):
        raise ctypes.WinError()
    hwnd = user32.CreateWindowExW(0, "MysticRawProbe", "probe", 0, 0, 0, 0, 0,
                                  HWND_MESSAGE, None, hinst, None)
    if not hwnd:
        raise ctypes.WinError()
    rid = RAWINPUTDEVICE(0x01, 0x06, RIDEV_INPUTSINK, hwnd)   # generic desktop / keyboard
    if not user32.RegisterRawInputDevices(ctypes.byref(rid), 1, ctypes.sizeof(RAWINPUTDEVICE)):
        raise ctypes.WinError()
    print("Listening. Press keys on each keyboard. Ctrl+C to quit.\n")
    msg = wt.MSG()
    try:
        while True:
            while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_REMOVE):
                user32.DispatchMessageW(ctypes.byref(msg))
            time.sleep(0.005)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
