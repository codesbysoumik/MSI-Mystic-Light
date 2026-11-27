import contextlib
import io
import os
import tempfile
import unittest
from unittest.mock import patch

from mystic.cli import DEMO_INTERVAL, DEMO_KEYS, REACTIVE_APPLY_MESSAGE, demo_positions, main, run_demo
from mystic.device import FakeDevice
from mystic.presets import validate_preset


class CliTests(unittest.TestCase):
    def test_demo_uses_requested_key_cycle_and_interval(self):
        self.assertEqual(DEMO_KEYS, ("esc", "q", "p", "a", "space", "enter"))
        self.assertEqual(DEMO_INTERVAL, 0.8)
        self.assertEqual([name for name, _ in demo_positions()], list(DEMO_KEYS))

    def test_demo_rejects_nonreactive_preset(self):
        messages = []
        result = run_demo({"type": "hardware", "mode": "static", "colors": [[255, 0, 0]]}, output=messages.append)
        self.assertEqual(result, 2)
        self.assertEqual(messages, ["demo requires a reactive preset"])

    def test_demo_injects_six_hits_offline(self):
        preset = validate_preset({"type": "reactive", "style": "glow", "colors": [[255, 0, 0]], "fps": 30})
        messages = []
        device = FakeDevice()
        result = run_demo(
            preset,
            device_factory=lambda: device,
            sleep_fn=lambda seconds: None,
            output=messages.append,
            max_hits=6,
        )
        self.assertEqual(result, 0)
        self.assertEqual(messages[1:], [f"synthetic key hit: {name}" for name in DEMO_KEYS])

    def test_apply_reactive_prints_missing_key_source_message(self):
        with tempfile.TemporaryDirectory() as directory:
            stdout = io.StringIO()
            with patch.dict(os.environ, {"MYSTIC_DATA_DIR": directory}, clear=False):
                with patch("mystic.cli.MysticDevice") as device_class, patch("mystic.cli.Engine") as engine_class:
                    engine_class.return_value.running = False
                    with contextlib.redirect_stdout(stdout):
                        result = main(["apply", "reactive pink"])
            self.assertEqual(result, 0)
            self.assertIn(REACTIVE_APPLY_MESSAGE, stdout.getvalue())
            device_class.return_value.open.assert_called_once()
            engine_class.return_value.apply.assert_called_once()


if __name__ == "__main__":
    unittest.main()
