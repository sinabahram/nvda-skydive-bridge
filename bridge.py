"""NVDA Skydive Bridge: speak Skydive's replies through the local copy of NVDA.

Skydive clicks Start chat, which gives this window keyboard focus, then sends
each reply as one text action framed as NUMBER|reply|. The closing delimiter
submits the reply. Nothing else does: no timer, Enter key or partial frame.
The reply goes to NVDA through the NVDA Controller Client and the window is
immediately ready for the next number.

No global hotkeys, keyboard hooks, input injection, clipboard access, message
logs or network. Only the top-level window ever takes focus. Its private,
hidden EDIT control handles native Unicode insertion and paste.
"""
import ctypes as c
from ctypes import wintypes as w
import math
from pathlib import Path
import signal
from time import monotonic


# Always load the bridge's own x64 client, independent of the working directory.
DLL = Path(__file__).resolve().parent / "controller" / "nvdaControllerClient.dll"
LIMIT, SECONDS = 160, 30  # UTF-16 units and seconds allowed per reply
MAX_FRAME = LIMIT + 16  # room for the reply number and both delimiters
SEPARATORS = tuple(map(ord, "|~^"))
# NVDA falls back to speaking "pane" for an unnamed pane. A WORD JOINER
# gives this one pane a nonempty name without adding a printable label.
QUIET_NAME = "\u2060"

WM_CLOSE, WM_ACTIVATE, WM_ACTIVATEAPP, WM_COMMAND = 0x10, 6, 0x1C, 0x111
WM_KILLFOCUS, WM_CHAR, WM_PASTE, WM_TIMER = 8, 0x102, 0x302, 0x113
WM_KEYDOWN, WM_GETTEXT, WM_GETTEXTLENGTH = 0x100, 0x0D, 0x0E
EN_CHANGE, EN_ERRSPACE, EN_MAXTEXT = 0x300, 0x500, 0x501
EM_LIMITTEXT, EM_EMPTYUNDOBUFFER, EM_SETREADONLY = 0xC5, 0xCD, 0xCF
WM_SETFONT, CTRL_V, VK_ESCAPE = 0x30, 0x16, 0x1B


def bind(library, name, result, *args):
    fn = getattr(library, name)
    fn.restype, fn.argtypes = result, args
    return fn


user = c.WinDLL("user32", use_last_error=True)
PTR, UINT, INT, WSTR = c.c_void_p, w.UINT, w.INT, w.LPCWSTR
PROC = c.WINFUNCTYPE(w.LPARAM, PTR, UINT, w.WPARAM, w.LPARAM)


class GuiInfo(c.Structure):
    _fields_ = [("size", UINT), ("flags", UINT), ("active", PTR), ("focus", PTR),
                ("other", PTR * 4), ("caret", w.RECT)]


class WindowClass(c.Structure):
    _fields_ = [("style", UINT), ("procedure", PROC), ("class_extra", INT),
                ("window_extra", INT), ("instance", PTR), ("icon", PTR),
                ("cursor", PTR), ("background", PTR), ("menu", WSTR), ("name", WSTR)]


get_message = bind(user, "GetMessageW", INT, w.LPMSG, PTR, UINT, UINT)
set_timer = bind(user, "SetTimer", w.WPARAM, PTR, w.WPARAM, UINT, PTR)
kill_timer = bind(user, "KillTimer", INT, PTR, w.WPARAM)
gui_info = bind(user, "GetGUIThreadInfo", INT, UINT, c.POINTER(GuiInfo))
foreground_window = bind(user, "GetForegroundWindow", PTR)
get_focus = bind(user, "GetFocus", PTR)
set_focus = bind(user, "SetFocus", PTR, PTR)
open_desktop = bind(user, "OpenInputDesktop", PTR, UINT, INT, UINT)
object_info = bind(user, "GetUserObjectInformationW", INT, PTR, INT, PTR, UINT, PTR)
close_desktop = bind(user, "CloseDesktop", INT, PTR)
register_class = bind(user, "RegisterClassW", w.WORD, c.POINTER(WindowClass))
unregister_class = bind(user, "UnregisterClassW", INT, WSTR, PTR)
create = bind(user, "CreateWindowExW", PTR, UINT, WSTR, WSTR, UINT, INT, INT, INT, INT, PTR, PTR, PTR, PTR)
destroy = bind(user, "DestroyWindow", INT, PTR)
default_proc = bind(user, "DefWindowProcW", w.LPARAM, PTR, UINT, w.WPARAM, w.LPARAM)
visible = bind(user, "IsWindowVisible", INT, PTR)
is_minimized = bind(user, "IsIconic", INT, PTR)
show = bind(user, "ShowWindow", INT, PTR, INT)
enable = bind(user, "EnableWindow", INT, PTR, INT)
set_text = bind(user, "SetWindowTextW", INT, PTR, WSTR)
send = bind(user, "SendMessageW", w.LPARAM, PTR, UINT, w.WPARAM, w.LPARAM)
cursor = bind(user, "LoadCursorW", PTR, PTR, PTR)
module = bind(c.windll.kernel32, "GetModuleHandleW", PTR, WSTR)
font = bind(c.windll.gdi32, "CreateFontW", PTR, *([INT] * 13), WSTR)
delete = bind(c.windll.gdi32, "DeleteObject", INT, PTR)


def target():
    """The foreground window and its focused control, when Windows reports both."""
    info = GuiInfo(c.sizeof(GuiInfo))
    if (gui_info(0, c.byref(info)) and info.active and info.focus
            and foreground_window() == info.active):
        return info.active, info.focus


def on_desktop():
    """True only on the normal interactive desktop, not UAC or the lock screen."""
    desktop = open_desktop(0, False, 1)  # DESKTOP_READOBJECTS
    if not desktop:
        return False
    try:
        name = c.create_unicode_buffer(64)
        return bool(object_info(desktop, 2, name, c.sizeof(name), None)
                    and name.value.lower() == "default")
    finally:
        close_desktop(desktop)


def payload_start(units, size, ticket):
    """Return a completed body's offset, or None for a still-incomplete frame.

    Form: 1|message|. Use another delimiter if the message contains a bar.
    A partial prefix, silence, a timeout or a newline can never trigger speech.
    """
    prefix = str(ticket)
    for i in range(min(len(prefix), size)):
        if units[i] != ord(prefix[i]):
            raise ValueError("Wrong reply number")
    if size <= len(prefix):
        return None
    marker = units[len(prefix)]
    if marker not in SEPARATORS:
        raise ValueError("Missing delimiter")
    start = len(prefix) + 1
    complete = size > start and units[size - 1] == marker
    end = size - int(complete)
    if end - start > LIMIT:
        raise ValueError("Message too long")
    high = nonblank = False
    for i in range(start, end):
        unit = units[i]
        if unit == marker:
            raise ValueError("Extra delimiter")
        if (unit < 32 or 127 <= unit <= 159 or unit in (0x2028, 0x2029)
                or high != (0xDC00 <= unit <= 0xDFFF)):
            raise ValueError("Invalid Unicode or multiline text")
        high = 0xD800 <= unit <= 0xDBFF
        nonblank |= not chr(unit).isspace()
    if not complete:
        return None
    if high or not nonblank:
        raise ValueError("Incomplete or empty reply")
    return start


class Controller:
    """The local NVDA Controller Client. Only these two calls are used."""
    def __init__(self):
        lib = c.WinDLL(str(DLL))
        self.running = bind(lib, "nvdaController_testIfRunning", UINT)
        self.speak = bind(lib, "nvdaController_speakText", UINT, WSTR)


class Bridge:
    """Single focus target with an explicitly armed, bounded input buffer."""
    # Kept from earlier versions, so the launcher also finds an older copy still open.
    class_name = "SkydiveDirectReply"
    hwnd = edit = start = face = timer = None
    active = dirty = requested = clearing = stopping = False
    fault = first_change = None
    deadline = ready_at = last_change = 0.0
    ticket = 0
    detail = ""
    displayed = None

    def __init__(self, speaker=None):
        # Practice mode has no speaker: no NVDA library is loaded or called.
        self.speaker = speaker
        self.mode = "LIVE" if speaker else "CHECK ONLY"
        self.proc = PROC(self.window_proc)
        self.instance = module(None)
        # IDC_ARROW cursor and the COLOR_BTNFACE background.
        wc = WindowClass(0, self.proc, 0, 0, self.instance, None,
                         cursor(None, 32512), 16, None, self.class_name)
        if not register_class(c.byref(wc)):
            raise OSError("Cannot register window")
        try:
            # WS_CLIPCHILDREN | WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX. No
            # WS_VISIBLE, topmost flag, activation call or global input listener.
            self.hwnd = create(0, self.class_name, QUIET_NAME,
                               0x02CA0000, 64, 64, 660, 255, None, None,
                               self.instance, None)
            self.face = font(-20, 0, 0, 0, 500, 0, 0, 0, 1, 0, 0, 0, 0, "Segoe UI")
            if not self.hwnd or not self.face:
                raise OSError("Cannot create window")
            # WS_CHILD, not visible, multiline, read-only until armed. Never show
            # or focus it. Multiline keeps line breaks so they can be rejected.
            # EN_MAXTEXT prevents accepting a truncated paste.
            self.edit = create(0, "EDIT", "", 0x400018C4, 0, 0, 0, 0,
                               self.hwnd, None, self.instance, None)
            if not self.edit:
                raise OSError("Cannot create input buffer")
            send(self.edit, EM_LIMITTEXT, MAX_FRAME, 0)
            # Static text: SS_CENTERIMAGE | SS_NOPREFIX, plus WS_BORDER and
            # SS_CENTER for the boxed indicator and Start chat.
            self.status = self.child("STATIC", "", 0x280, 16, 10, 610, 34)
            self.indicator = self.child("STATIC", "", 0x800281, 16, 50, 610, 62)
            # SS_NOTIFY gives us a click without moving focus to a button.
            self.start = self.child("STATIC", "Start chat", 0x800381, 16, 124, 135, 40)
            self.child("STATIC", "NVDA Skydive Bridge\r\n"
                       "Esc or switching windows pauses.", 0x80, 164, 116, 464, 56)
            self.info = self.child("STATIC", "", 0x280, 16, 172, 610, 34)
            self.report("PAUSED", "Keep this window focused during each reply.")
        except BaseException:
            self.close()
            raise

    def child(self, name, text, style, x, y, w, h):
        hwnd = create(0, name, text, 0x50000000 | style, x, y, w, h,  # WS_CHILD | WS_VISIBLE
                      self.hwnd, None, self.instance, None)
        if not hwnd:
            raise OSError("Cannot create child control")
        send(hwnd, WM_SETFONT, self.face, 1)
        return hwnd

    def window_proc(self, hwnd, msg, wp, lp):
        # Latch changes here. Only process text after native dispatch has
        # returned, including after a paste and its EN_MAXTEXT notification.
        if msg == WM_CLOSE:
            self.stopping = True
            return 0
        if (msg == WM_KILLFOCUS or (msg == WM_ACTIVATE and not (wp & 0xFFFF))
                or (msg == WM_ACTIVATEAPP and not wp)):
            self.requested = False
            if self.active:
                self.fault = "Focus changed"
        if msg in (WM_CHAR, WM_PASTE):
            if not self.active or self.fault or self.stopping:
                return 0
            if monotonic() >= self.deadline or not self.focused():
                self.fault = "Focus changed or timeout"
                return 0
            if msg == WM_PASTE or wp == CTRL_V:  # Ctrl+V arrives as a character.
                send(self.edit, WM_PASTE, 0, 0)
            elif wp >= 32:  # printable
                send(self.edit, WM_CHAR, wp, lp)
            else:
                self.fault = "Unexpected control character"
            return 0
        if msg == WM_COMMAND:
            code = wp >> 16
            if lp == self.start and code == 0 and not self.active:
                self.requested = True
            if lp == self.edit and self.active:
                if code in (EN_MAXTEXT, EN_ERRSPACE):
                    self.fault = "Input exceeded the field limit"
                elif code == EN_CHANGE and not self.clearing:
                    self.last_change = monotonic()
                    if self.first_change is None:
                        self.first_change = self.last_change
                    self.dirty = True
            return 0
        return default_proc(hwnd, msg, wp, lp)

    def report(self, state, detail):
        indicator = ("Input off    /    Click Start chat" if not self.active else
                     "FOCUSED    /    One text action" if self.first_change is None else
                     "Partial reply    /    No submission")
        display = (f"{state}    /    {self.mode}", detail, indicator)
        if display != self.displayed:
            update_indicator = not self.displayed or self.displayed[2] != indicator
            if (not set_text(self.status, display[0]) or not set_text(self.info, detail)
                    or (update_indicator and not set_text(self.indicator, indicator))):
                raise OSError("Cannot display state")
            self.displayed = display

    def foreground(self):
        return (visible(self.hwnd) and not is_minimized(self.hwnd)
                and foreground_window() == self.hwnd and on_desktop())

    def focused(self):
        return (self.foreground() and not visible(self.edit) and get_focus() == self.hwnd
                and target() == (self.hwnd, self.hwnd))

    def wipe(self):
        self.clearing = True
        try:
            if not set_text(self.edit, ""):
                raise OSError("Clear failed")
            send(self.edit, EM_EMPTYUNDOBUFFER, 0, 0)
            self.dirty = False
        finally:
            self.clearing = False

    def pause(self, reason):
        self.active = self.requested = False
        self.fault = None
        send(self.edit, EM_SETREADONLY, 1, 0)
        self.wipe()
        enable(self.start, True)
        self.report("PAUSED", reason)

    def begin(self):
        self.requested = False
        if not self.foreground():
            return self.pause("Window is not foreground")
        if self.speaker and self.speaker.running():
            return self.pause("NVDA unavailable")
        self.wipe()
        # This is the only SetFocus, and only after Start inside our own
        # already-foreground top-level window. Never reactivate on a timer.
        if not self.foreground():
            return self.pause("Focus changed")
        set_focus(self.hwnd)
        if not self.focused():
            return self.pause("Window is not focused")
        enable(self.start, False)
        self.first_change = None
        self.active = True
        self.next_reply("Waiting for one complete, single-line reply.")

    def next_reply(self, detail):
        if self.fault or not self.focused():
            return self.pause("Focus changed")
        self.ticket += 1
        self.ready_at = monotonic()
        self.deadline = self.ready_at + SECONDS
        self.first_change = None
        self.detail = detail
        if not send(self.edit, EM_SETREADONLY, 0, 0):
            return self.pause("Input unavailable")
        self.refresh()

    def refresh(self):
        seconds = math.ceil(self.deadline - monotonic())
        if seconds <= 0:
            self.pause("Timed out. Reply discarded.")
        elif self.first_change is None:
            self.report(f"READY    {self.ticket}|message|    {seconds}s", self.detail)
        else:
            self.report(f"INCOMPLETE    {self.ticket}    {seconds}s",
                        "No submission. Finish the frame or pause.")

    def service(self):
        if self.stopping:
            return
        if self.requested:
            self.begin()
        if not self.active:
            return
        if self.fault or not self.focused():
            return self.pause(self.fault or "Focus changed")
        if monotonic() >= self.deadline:
            return self.pause("Timed out. Reply discarded.")
        if not self.dirty:
            self.refresh()
            return
        self.dirty = False
        units = (w.WORD * (MAX_FRAME + 1))()
        try:
            size = send(self.edit, WM_GETTEXTLENGTH, 0, 0)
            if size > MAX_FRAME:
                return self.pause("Too long")
            if send(self.edit, WM_GETTEXT, len(units), c.addressof(units)) != size:
                return self.pause("Input changed")
            try:
                offset = payload_start(units, size, self.ticket)
            except ValueError as error:
                return self.pause(str(error))
            if offset is None:
                self.refresh()
                return
            units[size - 1] = 0
            send(self.edit, EM_SETREADONLY, 1, 0)
            self.wipe()
            if self.fault or self.stopping or not self.focused() or monotonic() >= self.deadline:
                return self.pause("Focus changed or timeout")
            speaker_text = c.cast(c.byref(units, 2 * offset), WSTR)
            accepted = monotonic()
            if self.speaker:
                rc = self.speaker.speak(speaker_text)
                if rc:
                    return self.pause(f"NVDA error {rc}. No retry.")
            end = monotonic()
        finally:
            c.memset(units, 0, c.sizeof(units))
        result = "SENT" if self.speaker else "CHECKED"
        timing = (f"wait {self.first_change - self.ready_at:.2f}s   "
                  f"entry {self.last_change - self.first_change:.2f}s   "
                  f"local {1000 * (accepted - self.last_change):.2f}ms")
        if self.speaker:
            timing += f"   call {1000 * (end - accepted):.1f}ms"
        self.next_reply(f"{result} {self.ticket}    {timing}")

    def run(self):
        self.timer = set_timer(None, 0, 100, None)
        if not self.timer:
            raise OSError("No timer")
        show(self.hwnd, 4)  # SW_SHOWNOACTIVATE
        msg = w.MSG()
        while not self.stopping:
            rc = get_message(c.byref(msg), None, 0, 0)
            if rc < 0:
                raise OSError("Message loop failed")
            if not rc or self.stopping:
                break
            if msg.hWnd == self.hwnd and msg.message == WM_KEYDOWN and msg.wParam == VK_ESCAPE:
                self.pause("Cancelled")
                continue
            if msg.message != WM_TIMER or msg.wParam != self.timer:
                user.TranslateMessage(c.byref(msg))
                user.DispatchMessageW(c.byref(msg))
            self.service()

    def close(self):
        self.active = False
        if self.timer:
            kill_timer(None, self.timer)
        try:
            if self.edit:
                self.wipe()
        finally:
            if self.hwnd:
                destroy(self.hwnd)
            if self.face:
                delete(self.face)
            unregister_class(self.class_name, self.instance)


def run(live=False):
    """Show the bridge window until it is closed. Live mode speaks through NVDA."""
    app = Bridge(Controller() if live else None)
    try:
        def stop(*_):
            app.stopping = True
        signal.signal(signal.SIGINT, stop)
        app.run()
    finally:
        app.close()
