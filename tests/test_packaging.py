import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mystic.autostart import daemon_command
from mystic.daemon import Daemon


ROOT = Path(__file__).resolve().parents[1]


class PackagingTests(unittest.TestCase):
    def test_frozen_autostart_targets_daemon_executable_without_python_args(self):
        with patch.object(sys, "executable", r"D:\MysticLight\mysticd.exe"), patch.object(sys, "frozen", True, create=True):
            self.assertEqual(daemon_command(), r'"D:\MysticLight\mysticd.exe"')

    def test_source_autostart_keeps_python_module_command(self):
        with patch.object(sys, "executable", r"D:\Python\python.exe"), patch.object(sys, "frozen", False, create=True), patch("pathlib.Path.exists", return_value=False):
            self.assertEqual(daemon_command(), r'"D:\Python\python.exe" -m mystic daemon')

    def test_frozen_tray_launches_sibling_ui_executable(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            daemon_dir = root / "mysticd"
            ui_dir = root / "mystic-ui"
            daemon_dir.mkdir()
            ui_dir.mkdir()
            daemon_exe = daemon_dir / "mysticd.exe"
            ui_exe = ui_dir / "mystic-ui.exe"
            daemon_exe.touch()
            ui_exe.touch()
            with patch.object(sys, "executable", str(daemon_exe)), patch.object(sys, "frozen", True, create=True), patch("mystic.daemon.subprocess.Popen") as popen:
                result = Daemon.__new__(Daemon).open_settings()
            self.assertEqual(result["started"], True)
            popen.assert_called_once_with([str(ui_exe)], close_fds=True)

    def test_packaging_specs_build_the_two_phase_e_targets_and_bundle_presets(self):
        daemon_spec = (ROOT / "packaging" / "mysticd.spec").read_text(encoding="utf-8")
        ui_spec = (ROOT / "packaging" / "mystic-ui.spec").read_text(encoding="utf-8")
        self.assertIn('name="mysticd"', daemon_spec)
        self.assertIn('name="mystic-ui"', ui_spec)
        self.assertIn('"presets.json"', daemon_spec)
        self.assertIn('"presets.json"', ui_spec)
        self.assertTrue((ROOT / "packaging" / "build.ps1").exists())


if __name__ == "__main__":
    unittest.main()
