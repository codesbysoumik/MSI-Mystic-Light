import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mystic.cli import main
from mystic.presets import PresetError
from mystic.ui.model import (
    builtin_names,
    delete_user_preset,
    duplicate_user_preset,
    factory_presets,
    load_editor_keymap,
    load_editor_presets,
    reset_all_builtin_presets,
    reset_builtin_preset,
    save_keymap,
    save_user_preset,
)


ROOT = Path(__file__).resolve().parents[1]


class UiModelTests(unittest.TestCase):
    def test_reset_one_builtin_restores_every_factory_field_and_other_presets(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "presets.json"
            factory = factory_presets(path)
            original = factory["shockwave"]
            modified = dict(original)
            modified.update({
                "colors": [[1, 2, 3]],
                "base": [4, 5, 6],
                "style": "glow",
                "speed": 9.5,
                "width": 2.5,
                "life": 4.0,
                "fps": 12,
                "floor": 7,
            })
            save_user_preset(path, "shockwave", modified)
            save_user_preset(path, "static pink", {"type": "hardware", "mode": "static", "colors": [[4, 5, 6]], "speed": 9})
            save_user_preset(path, "my custom", {"type": "zones", "colors": [[9, 8, 7]] * 24})
            reset_builtin_preset(path, "shockwave")
            reloaded, errors = load_editor_presets(path)
            self.assertEqual(errors, [])
            self.assertEqual(reloaded["shockwave"], original)
            self.assertEqual(reloaded["static pink"]["colors"], [[4, 5, 6]])
            self.assertEqual(reloaded["my custom"]["colors"], [[9, 8, 7]] * 24)

    def test_reset_all_builtins_restores_factory_values_and_keeps_custom_presets(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "presets.json"
            factory = factory_presets(path)
            save_user_preset(path, "static pink", {"type": "hardware", "mode": "wave", "colors": [[1, 1, 1]], "direction": 0})
            save_user_preset(path, "sweep", {"type": "software", "effect": "sweep", "speed": 9.0, "floor": 20})
            save_user_preset(path, "my custom", {"type": "zones", "colors": [[6, 7, 8]] * 24})
            reset_all_builtin_presets(path)
            reloaded, errors = load_editor_presets(path)
            self.assertEqual(errors, [])
            for name, preset in factory.items():
                self.assertEqual(reloaded[name], preset)
            self.assertEqual(reloaded["my custom"]["colors"], [[6, 7, 8]] * 24)

    def test_factory_defaults_are_isolated_across_repeated_edits_and_resets(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "presets.json"
            expected = factory_presets(path)
            for _ in range(3):
                save_user_preset(path, "breathing red-green", {"type": "hardware", "mode": "static", "colors": [[10, 20, 30]], "speed": 99, "direction": 0})
                reset_builtin_preset(path, "breathing red-green")
                self.assertEqual(load_editor_presets(path)[0]["breathing red-green"], expected["breathing red-green"])
            self.assertEqual(factory_presets(path), expected)

    def test_custom_preset_edit_duplicate_and_builtin_delete_guard(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "presets.json"
            preset = {"type": "zones", "colors": [[1, 2, 3]] * 24}
            save_user_preset(path, "custom", preset)
            presets, errors = load_editor_presets(path)
            self.assertEqual(errors, [])
            self.assertEqual(presets["custom"]["colors"][0], [1, 2, 3])
            duplicate_user_preset(path, "custom", "custom copy", presets)
            self.assertIn("custom copy", load_editor_presets(path)[0])
            with self.assertRaises(PermissionError):
                delete_user_preset(path, "rainbow wave", builtins=builtin_names(path))
            delete_user_preset(path, "custom", builtins=builtin_names(path))
            self.assertNotIn("custom", load_editor_presets(path)[0])

    def test_invalid_editor_preset_is_rejected_without_writing(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "presets.json"
            with self.assertRaises(PresetError):
                save_user_preset(path, "bad", {"type": "zones", "colors": []})
            self.assertFalse(path.exists())

    def test_keymap_save_is_atomic_and_validated(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "keymap.json"
            save_keymap(path, {"a": 12, "space": 16})
            self.assertEqual(load_editor_keymap(path), {"a": 12, "space": 16})
            with self.assertRaises(ValueError):
                save_keymap(path, {"bad": 24})
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"a": 12, "space": 16})

    def test_ui_command_delegates_without_importing_qt_at_cli_import_time(self):
        with patch("mystic.ui.run_ui", return_value=0) as run_ui:
            self.assertEqual(main(["ui"]), 0)
            run_ui.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
