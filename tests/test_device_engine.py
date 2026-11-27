import tempfile
import unittest
from pathlib import Path

from mystic.device import FakeDevice
from mystic.engine import Engine


class DeviceAndEngineTests(unittest.TestCase):
    def test_grouping_and_ungrouped_zone_frames(self):
        same = [(1, 2, 3)] * 24
        grouped = FakeDevice(group_masks=True)
        grouped.set_zones(same)
        self.assertEqual(len(grouped.packets), 2)

        distinct = [(i, 0, 0) for i in range(24)]
        ungrouped = FakeDevice(group_masks=False)
        ungrouped.set_zones(distinct)
        self.assertEqual(len(ungrouped.packets), 48)

    def test_normal_paths_never_send_save_packet(self):
        device = FakeDevice()
        device.apply_hardware({"type": "hardware", "mode": "static", "colors": [[255, 0, 0]]})
        device.set_zones([(0, 0, 0)] * 24)
        self.assertTrue(all(packet[:2] != b"\x02\xa0" for packet in device.packets))

    def test_explicit_save_is_confirmed_and_rate_limited(self):
        device = FakeDevice()
        with tempfile.TemporaryDirectory() as directory:
            counter = Path(directory) / "save_counter.json"
            device.save_to_keyboard(confirm=True, counter_path=counter, now=1000)
            self.assertEqual(device.packets[-1][:2], b"\x02\xa0")
            with self.assertRaises(RuntimeError):
                device.save_to_keyboard(confirm=True, counter_path=counter, now=1059)
            device.save_to_keyboard(confirm=True, counter_path=counter, now=1060)
            self.assertEqual(len([packet for packet in device.packets if packet[:2] == b"\x02\xa0"]), 2)

    def test_duplicate_frame_is_not_sent(self):
        device = FakeDevice()
        engine = Engine(device)
        colors = [(10, 20, 30)] * 24
        self.assertTrue(engine.send_frame(colors))
        first_count = len(device.packets)
        self.assertFalse(engine.send_frame(colors))
        self.assertEqual(len(device.packets), first_count)
        changed = [(11, 20, 30)] * 24
        self.assertTrue(engine.send_frame(changed))
        self.assertGreater(len(device.packets), first_count)


if __name__ == "__main__":
    unittest.main()
