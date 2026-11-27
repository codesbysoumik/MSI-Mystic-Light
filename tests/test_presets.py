import json
import tempfile
import unittest
from pathlib import Path

from mystic.presets import PresetError, PresetStore, validate_preset


ROOT = Path(__file__).resolve().parents[1]


class PresetTests(unittest.TestCase):
    def test_reference_presets_validate(self):
        data = json.loads((ROOT / "presets.json").read_text(encoding="utf-8"))
        for name, preset in data.items():
            validate_preset(preset, name=name)

    def test_invalid_user_preset_is_skipped_and_builtins_remain(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "presets.json"
            path.write_text(json.dumps({"bad": {"type": "zones", "colors": []}}), encoding="utf-8")
            store = PresetStore(path, builtin_path=ROOT / "presets.json")
            presets = store.load()
            self.assertNotIn("bad", presets)
            self.assertIn("rainbow wave", presets)
            self.assertTrue(store.errors)

    def test_missing_builtins_are_added_without_overwriting_custom(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "presets.json"
            custom = {"my preset": {"type": "zones", "colors": [[1, 2, 3]] * 24}}
            path.write_text(json.dumps(custom), encoding="utf-8")
            store = PresetStore(path, builtin_path=ROOT / "presets.json")
            presets = store.load()
            self.assertEqual(presets["my preset"]["colors"][0], [1, 2, 3])
            self.assertIn("bounce", presets)

    def test_builtin_cannot_be_deleted(self):
        store = PresetStore(ROOT / "presets.json", builtin_path=ROOT / "presets.json")
        store.load()
        with self.assertRaises(PermissionError):
            store.delete("bounce")

    def test_reactive_legacy_shape_normalizes(self):
        preset = validate_preset({"type": "software", "effect": "reactive", "style": "heat", "colors": [[1, 2, 3]]})
        self.assertEqual(preset["type"], "reactive")
        self.assertEqual(preset["style"], "heat")

    def test_legacy_builtin_floor_is_migrated_only_when_unchanged(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "presets.json"
            data = {
                "sweep": {"type": "software", "effect": "sweep", "speed": 0.3, "floor": 8},
                "ripple": {"type": "software", "effect": "ripple", "speed": 0.3, "floor": 6},
                "custom sweep": {"type": "software", "effect": "sweep", "speed": 0.3, "floor": 8},
            }
            path.write_text(json.dumps(data), encoding="utf-8")
            store = PresetStore(path, builtin_path=ROOT / "presets.json")
            presets = store.load()
            self.assertEqual(presets["sweep"]["floor"], 0)
            self.assertEqual(presets["ripple"]["floor"], 0)
            self.assertEqual(presets["custom sweep"]["floor"], 8)


if __name__ == "__main__":
    unittest.main()
