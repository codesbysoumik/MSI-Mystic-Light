import ctypes
import unittest
from unittest.mock import Mock

import pystray
import ctypes.wintypes as wt

from mystic.power import LPARAM, LRESULT, WPARAM, WNDPROC, configure_user32, make_window_proc
from mystic.tray import Tray


class TrayRuntimeFixTests(unittest.TestCase):
    def test_menu_callbacks_bind_each_preset_and_supported_actions(self):
        applied = []
        opened = []
        cycled = []
        quit_called = []
        tray = Tray(
            presets={"first": {}, "second": {}},
            on_apply=applied.append,
            on_open_settings=lambda: opened.append(True),
            on_cycle=lambda: cycled.append(True),
            on_quit=lambda: quit_called.append(True),
        )
        tray._pystray = pystray
        menu = tray._menu()
        items = [item for item in menu.items if item is not pystray.Menu.SEPARATOR]
        self.assertEqual([item.text for item in items], ["first", "second", "Open settings", "Cycle", "Quit"])
        for item in items:
            item(None)
        self.assertEqual(applied, ["first", "second"])
        self.assertEqual(opened, [True])
        self.assertEqual(cycled, [True])
        self.assertEqual(quit_called, [True])


class PowerRuntimeFixTests(unittest.TestCase):
    def test_window_callback_uses_pointer_sized_types(self):
        self.assertEqual(ctypes.sizeof(WPARAM), ctypes.sizeof(ctypes.c_void_p))
        self.assertEqual(ctypes.sizeof(LPARAM), ctypes.sizeof(ctypes.c_void_p))
        self.assertEqual(ctypes.sizeof(LRESULT), ctypes.sizeof(ctypes.c_void_p))
        self.assertEqual(WNDPROC._argtypes_[2], WPARAM)
        self.assertEqual(WNDPROC._argtypes_[3], LPARAM)

    def test_def_window_proc_signature_and_large_lparam(self):
        user32 = Mock()
        user32.DefWindowProcW.return_value = 123
        configure_user32(user32)
        self.assertEqual(user32.DefWindowProcW.argtypes, [wt.HWND, wt.UINT, WPARAM, LPARAM])
        self.assertIs(user32.DefWindowProcW.restype, LRESULT)
        events = []
        proc = make_window_proc(user32, events.append)
        result = proc(0x12345678, 0x9999, 0xABCDEF0123456789, 0x7FFFFFFFFFFFFFFF)
        self.assertEqual(result, 123)
        user32.DefWindowProcW.assert_called_once()
        self.assertEqual(events, [])

    def test_resume_and_unlock_callbacks_are_preserved(self):
        user32 = Mock()
        callbacks = []
        proc = make_window_proc(user32, callbacks.append)
        self.assertEqual(proc(0, 0x0218, 0x0012, 0), 1)
        self.assertEqual(proc(0, 0x02B1, 0x0008, 0), 0)
        self.assertEqual(callbacks, ["resume", "unlock"])


if __name__ == "__main__":
    unittest.main()
