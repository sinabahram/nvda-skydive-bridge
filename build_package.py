"""Build the offline Windows x64 distribution using the local CPython installation."""
import argparse
import hashlib
import io
from pathlib import Path
import struct
import sys
import time
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED


ROOT = Path(__file__).resolve().parent
BUILD_DATE = (*time.localtime()[:3], 0, 0, 0)
NAME = "NVDA Skydive Bridge"
CLIENT = "controller/nvdaControllerClient.dll"
CLIENT_SHA256 = "41160c1a1b2cf753d9fa51075eef9da0ca48415d59b1d0015affe5fcea42285c"
SCRIPTS = ("launch.py", "bridge.py")
DOCS = ("Start here.txt", "Skydive instructions.txt", "User guide.html", "Notices.txt")
LAUNCHERS = {
    "Start NVDA Skydive Bridge.cmd": "live",
    "Practice without speech.cmd": "practice",
    "Check setup.cmd": "check",
}
# Explicit inputs only. In particular never copy site-packages, user startup
# scripts, cached bytecode, project history, development notes or user data.
RUNTIME = ("python.exe", "pythonw.exe", "python312.dll", "vcruntime140.dll",
           "DLLs/_ctypes.pyd", "DLLs/libffi-8.dll", "LICENSE.txt")
# Standard library modules the bridge imports, the startup modules Python
# normally takes from its frozen copies, and the few used to display errors.
# The encodings and re packages are added whole.
MODULES = """
_collections_abc abc codecs collections/__init__ collections/abc contextlib
copyreg ctypes/__init__ ctypes/_endian ctypes/wintypes enum fnmatch functools
genericpath importlib/__init__ importlib/_bootstrap importlib/_bootstrap_external
io ipaddress keyword linecache ntpath operator os pathlib posixpath reprlib
signal stat struct token tokenize types urllib/__init__ urllib/parse warnings
zipimport
""".split()


def put(archive, name, data):
    # Use fixed metadata and relative, portable names.
    member = ZipInfo(name, BUILD_DATE)
    member.create_system = 0
    member.external_attr = 0x20
    archive.writestr(member, data, compress_type=ZIP_DEFLATED, compresslevel=9)


def windows_text(text):
    return text.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8")


def stdlib(lib):
    buffer = io.BytesIO()
    with ZipFile(buffer, "w") as archive:
        paths = [lib / (module + ".py") for module in MODULES]
        for package in ("encodings", "re"):
            paths.extend(sorted((lib / package).glob("*.py")))
        for path in paths:
            put(archive, path.relative_to(lib).as_posix(), path.read_bytes())
    return buffer.getvalue()


def launcher(mode):
    # All paths are quoted and relative to the launcher, including after a move.
    root = "%~dp0"
    gui = mode in ("live", "practice")
    exe = root + ("runtime\\pythonw.exe" if gui else "runtime\\python.exe")
    script = root + "app\\launch.py"
    prefix = 'start "" ' if gui else ""
    lines = ["@echo off", "setlocal DisableDelayedExpansion", "title " + NAME,
             f'if not exist "{exe}" goto missing', f'if not exist "{script}" goto missing',
             f'if not exist "{root}runtime\\python312.zip" goto missing',
             f'if not exist "{root}runtime\\python312._pth" goto missing',
             f'{prefix}"{exe}" -I -B "{script}" {mode}',
             "if errorlevel 1 goto failed"]
    if mode == "check":
        lines.append("pause")
    lines += ["exit /b 0", ":missing", "echo Some files are missing. Extract the whole ZIP first.",
              ":failed", "echo Unable to start. See Start here.txt for help.", "pause", "exit /b 1"]
    return windows_text("\n".join(lines) + "\n")


def build(output):
    if sys.platform != "win32" or sys.version_info[:2] != (3, 12) or struct.calcsize("P") != 8:
        raise RuntimeError("Build with the standard Windows x64 CPython 3.12 installation.")
    home = Path(sys.base_prefix)
    exe = (home / "python.exe").read_bytes()
    if struct.unpack_from("<H", exe, struct.unpack_from("<I", exe, 60)[0] + 4)[0] != 0x8664:
        raise RuntimeError("Expected an AMD64 interpreter.")
    if hashlib.sha256((ROOT / CLIENT).read_bytes()).hexdigest() != CLIENT_SHA256:
        raise RuntimeError("Review the controller DLL and notices before packaging a different build.")
    contents = io.BytesIO()
    with ZipFile(contents, "w") as archive:
        def add(path, data):
            put(archive, NAME + "/" + path, data)

        for name in DOCS:
            text = (ROOT / "packaging" / name).read_text(encoding="utf-8")
            add(name, windows_text(text.replace("{PYTHON_VERSION}", sys.version.split()[0])))
        for name, mode in LAUNCHERS.items():
            add(name, launcher(mode))
        for name in (*SCRIPTS, CLIENT, "controller/license.txt", "controller/readme.md"):
            add("app/" + name, (ROOT / name).read_bytes())
        add("app/LICENSE.txt", windows_text((ROOT / "LICENSE").read_text(encoding="utf-8")))
        for name in RUNTIME:
            add("runtime/" + Path(name).name, (home / name).read_bytes())
        add("runtime/python312.zip", stdlib(home / "Lib"))
        add("runtime/python312._pth", windows_text("python312.zip\n.\n..\\app\n"))
    with ZipFile(contents) as archive:
        if archive.testzip():
            raise RuntimeError("Archive verification failed.")
    with output.open("xb") as file:
        file.write(contents.getbuffer())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, nargs="?", default=ROOT.parent / (NAME + ".zip"))
    args = parser.parse_args()
    build(args.output)
    print(args.output.resolve())
