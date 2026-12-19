"""Start NVDA Skydive Bridge. No installation or system changes.

    launch.py live       window that speaks each reply through NVDA
    launch.py practice   same window, checks replies without speaking
    launch.py check      confirm NVDA answers, then exit without speaking
"""
import ctypes as c
import sys

import bridge


NAME = "NVDA Skydive Bridge"
MODES = ("live", "practice", "check")


class StartupError(Exception):
    pass


def check_nvda():
    if c.sizeof(c.c_void_p) != 8:
        raise StartupError("Use the Windows x64 package.")
    if not bridge.DLL.is_file():
        raise StartupError("The controller DLL is missing. Extract the complete ZIP to a new folder.")
    try:
        result = bridge.Controller().running()
    except (OSError, AttributeError) as error:
        raise StartupError("Cannot load the x64 controller DLL. Extract the complete ZIP again.") from error
    if result:
        raise StartupError(f"NVDA did not answer (code {result}). Start NVDA, then try again.")


def run(mode):
    if mode not in MODES:
        raise StartupError("Choose one of the launchers in the extracted folder.")
    if mode != "practice":
        check_nvda()
    if mode == "check":
        print("Windows x64 runtime loaded. The local controller DLL responded.")
        print("NVDA is running. No message was sent. Skydive and audio were not tested.")
        return 0
    find = bridge.bind(bridge.user, "FindWindowW", bridge.PTR, bridge.WSTR, bridge.WSTR)
    if find(bridge.Bridge.class_name, None):
        raise StartupError("The bridge is already open. Close it before switching modes or restarting.")
    bridge.run(live=mode == "live")
    return 0


def main():
    mode = sys.argv[1] if len(sys.argv) == 2 else None
    try:
        return run(mode)
    except StartupError as error:
        reason = str(error)
    except Exception:
        reason = "The bridge stopped. Run Check setup and verify that the entire ZIP was extracted."
    if sys.stderr is None:
        c.windll.user32.MessageBoxW(None, reason, NAME, 0)
    else:
        print(reason, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
