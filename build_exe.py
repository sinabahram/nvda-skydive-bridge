"""Build NVDA-Skydive-Bridge.exe, a single-file Windows x64 executable.

    python -m venv .venv
    .venv\\Scripts\\python -m pip install -r requirements-build.txt
    .venv\\Scripts\\python -B build_exe.py             # dist\\NVDA-Skydive-Bridge.exe
    .venv\\Scripts\\python -B build_exe.py --console   # debug copy that prints to a console
"""
import argparse
import hashlib
import os
from pathlib import Path
import struct
import sys
import tempfile

import launch


ROOT = Path(__file__).resolve().parent
NAME = "NVDA-Skydive-Bridge"
CLIENT = ROOT / "controller" / "nvdaControllerClient.dll"
CLIENT_SHA256 = "41160c1a1b2cf753d9fa51075eef9da0ca48415d59b1d0015affe5fcea42285c"
# Stored inside the executable, next to the components they describe.
NOTICES = {
    "LICENSE": "notices",
    "THIRD-PARTY-NOTICES.txt": "notices",
    "controller/license.txt": "notices/nvda-controller",
    "controller/readme.md": "notices/nvda-controller",
}
VERSION_INFO = """VSVersionInfo(
  ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}, mask=0x3f, flags=0x0,
                    OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'Sina Bahram'),
      StringStruct('FileDescription', '{title}'),
      StringStruct('FileVersion', '{version}'),
      StringStruct('InternalName', '{name}'),
      StringStruct('LegalCopyright', 'Copyright (c) 2026 Sina Bahram. MIT License.'),
      StringStruct('OriginalFilename', '{name}.exe'),
      StringStruct('ProductName', '{title}'),
      StringStruct('ProductVersion', '{version}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""


def build(console=False, dist=ROOT / "dist"):
    """Build the executable into dist and return its path."""
    if sys.platform != "win32" or sys.version_info[:2] != (3, 12) or struct.calcsize("P") != 8:
        raise RuntimeError("Build with 64-bit CPython 3.12 on Windows.")
    if hashlib.sha256(CLIENT.read_bytes()).hexdigest() != CLIENT_SHA256:
        raise RuntimeError("Review the controller DLL and notices before building with a different one.")
    import PyInstaller.__main__  # noqa: PLC0415  Only needed when building.

    name = NAME + ("-console" if console else "")
    numbers = tuple(int(part) for part in launch.VERSION.split(".")) + (0,)
    with tempfile.TemporaryDirectory() as temp:
        version_file = Path(temp) / "version.txt"
        version_file.write_text(VERSION_INFO.format(numbers=numbers, version=launch.VERSION,
                                                    title=launch.NAME, name=NAME), encoding="utf-8")
        args = [str(ROOT / "launch.py"), "--name", name, "--onefile",
                "--console" if console else "--windowed",
                "--noupx", "--clean", "--noconfirm", "--log-level", "WARN",
                "--distpath", str(dist), "--workpath", str(Path(temp) / "work"), "--specpath", temp,
                "--version-file", str(version_file),
                "--add-binary", f"{CLIENT}{os.pathsep}controller",
                "--add-data", f"{Path(sys.base_prefix) / 'LICENSE.txt'}{os.pathsep}notices/python"]
        for source, target in NOTICES.items():
            args += ["--add-data", f"{ROOT / source}{os.pathsep}{target}"]
        PyInstaller.__main__.run(args)
    return dist / (name + ".exe")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--console", action="store_true", help="build a debug copy that prints to a console")
    print(build(parser.parse_args().console))
