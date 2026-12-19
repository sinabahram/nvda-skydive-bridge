"""Offline distribution checks. Never show a window or speak."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import build_package as pack
import launch


class Startup(unittest.TestCase):
    def test_check_never_speaks(self):
        with patch.object(launch.bridge, "Controller") as client, patch("builtins.print"):
            client.return_value.running.return_value = 0
            self.assertEqual(launch.run("check"), 0)
            client.return_value.speak.assert_not_called()
            client.return_value.running.return_value = 1722
            with self.assertRaisesRegex(launch.StartupError, "Start NVDA"):
                launch.run("live")

    def test_unknown_mode_is_refused(self):
        for mode in (None, "", "LIVE", "speak"):
            with self.assertRaises(launch.StartupError):
                launch.run(mode)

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


# In a temporary extraction only, intercept the message loop before
# ShowWindow. Exercise the real controls and entry points.
HARNESS = '''
import sys
from pathlib import Path
import launch
b = launch.bridge
root = Path(__file__).resolve().parents[1]
assert sys.flags.isolated and sys.dont_write_bytecode
assert all(Path(p).is_relative_to(root) for p in sys.path)
assert b.DLL.is_relative_to(root) and b.DLL.exists()
assert b.Controller().speak  # Resolve the packaged DLL export. Never call it.
mode = sys.argv[1]
checked = []
def window(self):
    assert not b.visible(self.hwnd) and not self.active
    assert not b.visible(self.edit)
    assert self.mode == {"practice": "CHECK ONLY", "live": "LIVE"}[mode]
    checked.append(mode)
b.Bridge.run = window
bind = b.bind
b.bind = lambda lib,name,*a: (lambda *args: 0) if name == "FindWindowW" else bind(lib,name,*a)
launch.check_nvda = lambda: None
assert launch.run(mode) == 0
assert checked == ([] if mode == "check" else [mode])
(root / (mode + ".ok")).touch()
'''


@unittest.skipUnless(sys.version_info[:2] == (3, 12) and sys.platform == "win32",
                     "Package tests use the Windows CPython 3.12 build environment")
class PortableArchive(unittest.TestCase):
    def test_extracted_launchers(self):
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory)
            output = temp / "build.zip"
            pack.build(output)
            path = temp / "Extracted & moved! café"
            with ZipFile(output) as archive:
                self.assertIsNone(archive.testzip())
                for name in archive.namelist():
                    self.assertTrue(name.startswith(pack.NAME + "/"))
                    self.assertNotIn("..", Path(name).parts)
                    self.assertNotIn("__pycache__", name)
                    if name.endswith((".py", ".cmd", ".html", ".txt", ".md")):
                        self.assertNotIn(str(Path.home()).lower(), archive.read(name).decode("utf-8").lower())
                # Ship exactly the documents, launchers and scripts listed. Nothing else.
                prefix = pack.NAME + "/"
                top = {n[len(prefix):] for n in archive.namelist() if "/" not in n[len(prefix):]}
                self.assertEqual(top, {*pack.DOCS, *pack.LAUNCHERS})
                scripts = {n[len(prefix + "app/"):] for n in archive.namelist()
                           if n.startswith(prefix + "app/") and n.endswith(".py")}
                self.assertEqual(scripts, set(pack.SCRIPTS))
                archive.extractall(path)
            root = path / pack.NAME
            for script in pack.SCRIPTS:
                original = (pack.ROOT / script).read_bytes()
                self.assertEqual((root / "app" / script).read_bytes(), original)
            # Use the packaged interpreter and launchers even with broken host
            # Python paths. Only the temporary entry point gets a test wrapper.
            entry = root / "app" / "launch.py"
            entry.rename(entry.with_name("original.py"))
            entry.write_text(HARNESS.replace("import launch", "import original as launch"), encoding="utf-8")
            env = dict(os.environ, PATH=os.environ["SystemRoot"] + r"\System32",
                       PYTHONHOME="invalid", PYTHONPATH="invalid")
            for name, mode in pack.LAUNCHERS.items():
                with self.subTest(mode=mode):
                    command = f'cmd.exe /d /v:off /s /c ""{root / name}""'
                    proc = subprocess.run(command, executable=env["COMSPEC"], cwd=temp, env=env,
                                          creationflags=subprocess.CREATE_NO_WINDOW,
                                          stdin=subprocess.DEVNULL, capture_output=True, timeout=12)
                    self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                    marker = root / (mode + ".ok")
                    deadline = time.monotonic() + 8
                    while not marker.exists() and time.monotonic() < deadline:
                        time.sleep(.05)
                    self.assertTrue(marker.exists(), mode)
            self.assertEqual(list(root.rglob("*.pyc")), [])
