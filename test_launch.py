"""Launcher tests, plus a check of the built executable when PyInstaller is installed.

Never shows a window or speaks.
"""
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import launch


class Startup(unittest.TestCase):
    def test_check_never_speaks(self):
        with patch.object(launch.bridge, "Controller") as client, patch.object(launch, "tell") as tell:
            client.return_value.running.return_value = 0
            self.assertEqual(launch.run("check"), 0)
            tell.assert_called_once()
            client.return_value.speak.assert_not_called()
            client.return_value.running.return_value = 1722
            with self.assertRaisesRegex(launch.StartupError, "Start NVDA"):
                launch.run("live")

    def test_unknown_mode_is_refused(self):
        for mode in (None, "", "LIVE", "speak"):
            with self.assertRaises(launch.StartupError):
                launch.run(mode)

    def test_no_option_means_live(self):
        with patch.object(launch, "run", return_value=0) as run:
            self.assertEqual(launch.main([]), 0)
            run.assert_called_once_with("live")
            launch.main(["Practice"])
            run.assert_called_with("practice")

    def test_errors_without_a_console_use_a_message_box(self):
        with patch.object(launch.sys, "stderr", None), \
                patch.object(launch.c.windll.user32, "MessageBoxW") as box:
            self.assertEqual(launch.main(["bogus"]), 1)
            box.assert_called_once()
            self.assertIn("Unknown option", box.call_args.args[1])

    def test_practice_does_not_load_nvda_or_open_a_duplicate(self):
        with patch.object(launch.bridge, "Controller") as client, \
                patch.object(launch.bridge, "bind") as find, \
                patch.object(launch.bridge, "run") as start:
            find.return_value.return_value = 1
            with self.assertRaisesRegex(launch.StartupError, "already open"):
                launch.run("practice")
            start.assert_not_called()
            find.return_value.return_value = None
            launch.run("practice")
            start.assert_called_once_with(live=False)
            client.assert_not_called()


@unittest.skipUnless(importlib.util.find_spec("PyInstaller"),
                     "PyInstaller is not installed. See requirements-build.txt.")
class Executable(unittest.TestCase):
    def test_console_build_loads_the_bundled_controller(self):
        import build_exe  # noqa: PLC0415  Needs PyInstaller.

        with tempfile.TemporaryDirectory() as temp:
            exe = build_exe.build(console=True, dist=Path(temp))

            def run(*args):
                return subprocess.run([str(exe), *args], capture_output=True, text=True, timeout=60,
                                      stdin=subprocess.DEVNULL, check=False,
                                      creationflags=subprocess.CREATE_NO_WINDOW)

            bad = run("bogus")
            self.assertEqual(bad.returncode, 1)
            self.assertIn("Unknown option", bad.stderr)
            # Check mode only asks NVDA whether it is running. It never speaks.
            check = run("check")
            output = check.stdout + check.stderr
            self.assertNotIn("missing", output)
            self.assertNotIn("Cannot load", output)
            self.assertTrue("can reach it" in output or "NVDA did not answer" in output, output)


if __name__ == "__main__":
    unittest.main()
