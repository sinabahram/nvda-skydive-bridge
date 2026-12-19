"""Start NVDA Skydive Bridge. No installation or system changes.

    NVDA-Skydive-Bridge.exe            bridge window that speaks each reply
    NVDA-Skydive-Bridge.exe practice   same window, checks replies without speaking
    NVDA-Skydive-Bridge.exe check      confirm NVDA answers, then exit; sends no message

From source, run launch.py with the same arguments.
"""
import ctypes as c
import sys

import bridge


NAME = "NVDA Skydive Bridge"
VERSION = "0.2.0"
MODES = ("live", "practice", "check")
MB_ICONERROR, MB_ICONINFORMATION = 0x10, 0x40


class StartupError(Exception):
    pass


def tell(text, error=False):
    """Print to the console, or show a message box when there is none (the .exe, pythonw)."""
    stream = sys.stderr if error else sys.stdout
    if stream is None:
        c.windll.user32.MessageBoxW(None, text, NAME, MB_ICONERROR if error else MB_ICONINFORMATION)
    else:
        print(text, file=stream)


def check_nvda():
    if c.sizeof(c.c_void_p) != 8:
        raise StartupError("This bridge needs 64-bit Windows.")
    if not bridge.DLL.is_file():
        raise StartupError("The NVDA controller DLL is missing. Download the bridge again.")
    try:
        result = bridge.Controller().running()
    except (OSError, AttributeError) as error:
        raise StartupError("Cannot load the NVDA controller DLL. Download the bridge again.") from error
    if result:
        raise StartupError(f"NVDA did not answer (code {result}). Start NVDA, then try again.")


def run(mode):
    if mode not in MODES:
        raise StartupError("Unknown option. Run with no option, or with practice or check.")
    if mode != "practice":
        check_nvda()
    if mode == "check":
        tell("NVDA is running and the bridge can reach it. No message was sent.")
        return 0
    find = bridge.bind(bridge.user, "FindWindowW", bridge.PTR, bridge.WSTR, bridge.WSTR)
    if find(bridge.Bridge.class_name, None):
        raise StartupError("The bridge is already open. Close it before switching modes or restarting.")
    bridge.run(live=mode == "live")
    return 0


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    mode = args[0].lower() if len(args) == 1 else None if args else "live"
    try:
        return run(mode)
    except StartupError as error:
        reason = str(error)
    except Exception:
        reason = "The bridge stopped unexpectedly. Run it with the check option to test the NVDA connection."
    tell(reason, error=True)
    return 1


if __name__ == "__main__":
    sys.exit(main())
