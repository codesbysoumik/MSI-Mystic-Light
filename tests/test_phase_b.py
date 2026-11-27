import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from mystic.control import ControlClient, ControlServer
from mystic.daemon import Daemon, DEFAULT_SETTINGS, run_daemon
from mystic.device import FakeDevice
from mystic.hotkey import parse_hotkey
from mystic.memory import process_rss_bytes


class FakeHotkey:
    def __init__(self, spec, callback):
        self.spec = spec
        self.callback = callback
        self.started = False

    def start(self):
        self.started = True

    def stop(self):
        self.started = False


class FakePower:
    def __init__(self, callback):
        self.callback = callback
        self.started = False

    def start(self):
        self.started = True

    def stop(self):
        self.started = False


class FakeRawInput:
    def __init__(self, *, source, keymap, on_position, status):
        self.source = source
        self.keymap = keymap
        self.on_position = on_position
        self.status = status
        self.error = None
        self.started = False

    def start(self):
        self.started = True
        return True

    def stop(self):
        self.started = False

    def recent_devices(self):
        return []


class FakeTray:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.icon = None
        self.updated = []
        self.started = False

    def start(self):
        self.started = True

    def update(self, presets):
        self.updated.append(presets)

    def stop(self):
        self.started = False


class PhaseBTests(unittest.TestCase):
    def make_daemon(self, root, device=None, sleep_fn=lambda seconds: None):
        device = device or FakeDevice()
        autostart_calls = []
        daemon = Daemon(
            root=root,
            device_factory=lambda **kwargs: device,
            tray_factory=FakeTray,
            hotkey_factory=FakeHotkey,
            power_factory=FakePower,
            raw_input_factory=FakeRawInput,
            autostart_setter=autostart_calls.append,
            sleep_fn=sleep_fn,
        )
        return daemon, device, autostart_calls

    def test_hotkey_parser_default_and_custom(self):
        self.assertEqual(parse_hotkey("ctrl+alt+r"), (0x0002 | 0x0001, ord("R")))
        self.assertEqual(parse_hotkey("shift+f5"), (0x0004, 0x74))

    def test_control_channel_is_authenticated_and_loopback_only(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            calls = []
            server = ControlServer(root / "token", root / "endpoint.json", lambda command, args: calls.append((command, args)) or {"command": command})
            server.start()
            try:
                client = ControlClient(root / "token", root / "endpoint.json")
                self.assertEqual(client.request("state", {"x": 1}), {"command": "state"})
                with self.assertRaises(RuntimeError):
                    client.request("state", token="wrong-token")
                self.assertFalse(server.allowed_peer("10.0.0.1"))
                self.assertTrue(server.allowed_peer("127.0.0.1"))
                self.assertEqual(calls, [("state", {"x": 1})])
            finally:
                server.stop()

    def test_startup_applies_last_preset_once_and_enables_autostart(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "last_preset.txt").write_text("static pink", encoding="utf-8")
            daemon, device, autostart_calls = self.make_daemon(root)
            daemon.start()
            daemon._startup_thread.join(timeout=2)
            self.assertEqual(daemon.current_name, "static pink")
            self.assertEqual(len(device.packets), 2)
            self.assertEqual(autostart_calls, [True])
            daemon.stop()

    def test_startup_retries_every_three_seconds_after_missing_device(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            device = FakeDevice()
            device.fail_open = True
            waits = []

            def sleep(seconds):
                waits.append(seconds)
                device.fail_open = False

            daemon, device, _ = self.make_daemon(root, device=device, sleep_fn=sleep)
            daemon.start()
            daemon._startup_thread.join(timeout=2)
            self.assertEqual(waits, [3.0])
            self.assertEqual(len(device.packets), 2)
            daemon.stop()

    def test_resume_events_are_debounced_and_reapply_current_preset(self):
        with tempfile.TemporaryDirectory() as directory:
            daemon, device, _ = self.make_daemon(Path(directory))
            daemon._stop.clear()
            timers = []

            class FakeTimer:
                def __init__(self, delay, function):
                    self.delay = delay
                    self.function = function
                    self.cancelled = False
                    timers.append(self)

                def start(self):
                    pass

                def cancel(self):
                    self.cancelled = True

            with patch("mystic.daemon.threading.Timer", FakeTimer):
                with patch.object(daemon, "apply_preset") as apply:
                    daemon._power_event("resume")
                    daemon._power_event("unlock")
                    self.assertTrue(timers[0].cancelled)
                    timers[-1].function()
                    apply.assert_called_once_with(daemon.current_name, remember=False)

    def test_control_commands_cover_phase_b_surface(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            daemon, device, _ = self.make_daemon(root)
            daemon.start()
            try:
                client = ControlClient(root / "control_token", root / "control_endpoint.json")
                state = client.request("state")
                self.assertIn("current_preset", state)
                self.assertIn("settings", state)
                self.assertEqual(client.request("list_keyboards")["devices"], [])
                self.assertEqual(client.request("set_setting", {"key": "group_masks", "value": False}), {"group_masks": False})
                self.assertFalse(daemon.device.group_masks)
                reloaded = client.request("reload_presets")
                self.assertIn("presets", reloaded)
            finally:
                daemon.stop()

    def test_process_memory_measurement_returns_bytes(self):
        self.assertGreater(process_rss_bytes(), 0)

    def test_resume_and_quit_do_not_send_nonvolatile_save_packet(self):
        with tempfile.TemporaryDirectory() as directory:
            daemon, device, _ = self.make_daemon(Path(directory))
            daemon._stop.clear()
            daemon._reapply_current()
            daemon.stop()
            self.assertTrue(all(packet[:2] != b"\x02\xa0" for packet in device.packets))

    def test_second_instance_exits_without_starting_daemon(self):
        class Guard:
            def acquire(self):
                return False

            def release(self):
                raise AssertionError("release must not run for an unacquired guard")

        class NeverRun:
            def __init__(self, **kwargs):
                self.ran = False

            def run(self):
                self.ran = True

            def stop(self):
                pass

        daemon_holder = []

        def factory(**kwargs):
            daemon = NeverRun(**kwargs)
            daemon_holder.append(daemon)
            return daemon

        self.assertEqual(run_daemon(instance_factory=Guard, daemon_factory=factory), 0)
        self.assertEqual(daemon_holder, [])


if __name__ == "__main__":
    unittest.main()
