import tempfile
import unittest
import ctypes
from pathlib import Path
from unittest.mock import patch

from mystic.cli import run_probe
from mystic.daemon import Daemon, ReactiveUnavailable
from mystic.device import FakeDevice
from mystic.keys_raw import (
    BUILTIN_DEVICE_ID,
    LPARAM,
    WPARAM,
    RawInputListener,
    device_id,
    key_name_from_raw,
    source_matches,
)


BUILTIN_PATH = r"\\?\ACPI#MSI0007#4&96ed24&0#{884b96c3-56ef-11d1-bc8c-00a0c91}"
BUILTIN_CHANGED_PATH = r"\\?\ACPI#MSI0007#different-instance#{884b96c3-56ef-11d1-bc8c-00a0c91}"
EXTERNAL_PATH = r"\\?\HID#{00001812-0000-1000-8000-00805f9b34fb}_Dev_VID&010c4"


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
        return [BUILTIN_DEVICE_ID]


class FailingRawInput(FakeRawInput):
    def start(self):
        self.error = "Raw Input registration failed"
        return False


class PhaseCTests(unittest.TestCase):
    def test_device_id_uses_only_stable_first_two_segments(self):
        self.assertEqual(device_id(BUILTIN_PATH), BUILTIN_DEVICE_ID)
        self.assertEqual(device_id(EXTERNAL_PATH), EXTERNAL_PATH)

    def test_source_filter_matches_spec_fixtures(self):
        self.assertTrue(source_matches(BUILTIN_PATH, "builtin"))
        self.assertTrue(source_matches(BUILTIN_CHANGED_PATH, "builtin"))
        self.assertFalse(source_matches(EXTERNAL_PATH, "builtin"))
        self.assertTrue(source_matches(BUILTIN_PATH, "all"))
        self.assertTrue(source_matches(EXTERNAL_PATH, "all"))
        self.assertTrue(source_matches(EXTERNAL_PATH, [device_id(EXTERNAL_PATH).upper()]))
        self.assertFalse(source_matches(BUILTIN_PATH, [device_id(EXTERNAL_PATH)]))
        other_acpi_path = r"\\?\ACPI#OTHER#different-instance#{884b96c3-56ef-11d1-bc8c-00a0c91}"
        self.assertFalse(source_matches(other_acpi_path, "builtin", seen_device_ids={BUILTIN_DEVICE_ID}))

    def test_key_table_maps_main_and_extended_keys(self):
        self.assertEqual(key_name_from_raw(0x01, False, 0x1B), ("esc", False))
        self.assertEqual(key_name_from_raw(0x0F, False, 0x09), ("tab", False))
        self.assertEqual(key_name_from_raw(0x1E, False, 0x41), ("a", False))
        self.assertEqual(key_name_from_raw(0x39, False, 0x20), ("space", False))
        self.assertEqual(key_name_from_raw(0x1C, False, 0x0D), ("enter", False))
        self.assertEqual(key_name_from_raw(0x1C, True, 0x0D), ("enter", True))
        self.assertEqual(key_name_from_raw(0x48, True, 0x26), ("up", False))
        self.assertEqual(key_name_from_raw(0x47, False, 0x67), ("7", True))

    def test_listener_filters_key_up_and_queues_only_position(self):
        listener = RawInputListener(source="builtin", keymap={})
        self.assertTrue(listener.process_raw_key(BUILTIN_PATH, 0x22, False, 0x47))
        self.assertFalse(listener.process_raw_key(EXTERNAL_PATH, 0x22, False, 0x47))
        self.assertFalse(listener.process_raw_key(BUILTIN_PATH, 0x22, False, 0x47, key_up=True))
        self.assertEqual(listener.queue.qsize(), 1)
        position = listener.queue.get_nowait()
        self.assertEqual(len(position), 2)
        self.assertTrue(all(isinstance(value, float) for value in position))
        self.assertEqual(set(listener.recent_devices()), {device_id(BUILTIN_PATH), device_id(EXTERNAL_PATH)})

    def test_pointer_sized_raw_input_types_are_declared(self):
        self.assertEqual(WPARAM._type_, ctypes.c_size_t._type_)
        self.assertEqual(LPARAM._type_, ctypes.c_ssize_t._type_)

    def test_probe_command_stops_cleanly_and_does_not_print_key_identity(self):
        outputs = []
        listeners = []

        class ProbeListener(FakeRawInput):
            pass

        def factory(**kwargs):
            listener = ProbeListener(**kwargs)
            listeners.append(listener)
            return listener

        with patch("mystic.cli.time.sleep", side_effect=KeyboardInterrupt):
            result = run_probe(listener_factory=factory, output=outputs.append)
        self.assertEqual(result, 130)
        self.assertFalse(listeners[0].started)
        self.assertIn("Listening for Raw Input positions", outputs[0])
        self.assertTrue(all("scan" not in message.lower() and "vkey" not in message.lower() for message in outputs))

    def test_daemon_starts_listener_and_exposes_recent_devices(self):
        with tempfile.TemporaryDirectory() as directory:
            daemon = Daemon(
                root=Path(directory),
                device_factory=lambda **kwargs: FakeDevice(),
                raw_input_factory=FakeRawInput,
                autostart_setter=lambda enabled: None,
            )
            daemon.start()
            try:
                self.assertTrue(daemon.reactive_enabled)
                self.assertEqual(daemon.state()["raw_input"], "enabled")
                self.assertEqual(daemon.list_keyboards()["devices"], [BUILTIN_DEVICE_ID])
            finally:
                daemon.stop()

    def test_daemon_disables_reactive_presets_when_registration_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            daemon = Daemon(
                root=Path(directory),
                device_factory=lambda **kwargs: FakeDevice(),
                raw_input_factory=FailingRawInput,
                autostart_setter=lambda enabled: None,
            )
            daemon.start()
            daemon._startup_thread.join(timeout=2)
            try:
                self.assertFalse(daemon.reactive_enabled)
                self.assertIn("Raw Input registration failed", daemon.state()["raw_input"])
                with self.assertRaisesRegex(ReactiveUnavailable, "reactive presets disabled"):
                    daemon.apply_preset("reactive pink")
            finally:
                daemon.stop()


if __name__ == "__main__":
    unittest.main()
