import json
import unittest
from pathlib import Path

from mystic.protocol import effect_packet, make_stops, select


ROOT = Path(__file__).resolve().parents[1]


class ProtocolGoldenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.golden = json.loads((ROOT / "golden_packets.json").read_text(encoding="utf-8"))

    def test_effect_packets_match_captures(self):
        for item in self.golden["effect_packets"]:
            params = item["params"]
            packet = effect_packet(
                params["mode"],
                params["speed"],
                make_stops(params["colors"], params["mode"]),
                params["b7"],
                params["direction"],
            )
            self.assertEqual(packet.hex(), item["expected_hex"], item["name"])

    def test_select_packets_match_captures(self):
        for item in self.golden["select_packets"]:
            if item["mask"] is None:
                from mystic.protocol import ALL

                packet = ALL
            else:
                packet = select(item["mask"])
            self.assertEqual(packet.hex(), item["expected_hex"], item["name"])

    def test_reports_are_64_bytes(self):
        self.assertTrue(all(len(bytes.fromhex(item["expected_hex"])) == 64 for item in self.golden["effect_packets"]))

    def test_explicit_save_packet_matches_golden(self):
        from mystic.protocol import save_packet

        self.assertEqual(save_packet().hex(), self.golden["save_command_never_send_automatically"]["expected_hex"])


if __name__ == "__main__":
    unittest.main()
