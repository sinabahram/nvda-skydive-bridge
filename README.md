# NVDA Skydive Bridge

[![Accessibility: built for NVDA screen reader users](https://img.shields.io/badge/accessibility-built%20for%20NVDA%20users-5B2C8F)](https://www.nvaccess.org/)
![Platform: Windows x64](https://img.shields.io/badge/platform-Windows%20x64-0078D6)
[![License: MIT](https://img.shields.io/badge/license-MIT-2E7D32)](LICENSE)
[![Latest release](https://img.shields.io/github/v/release/sinabahram/nvda-skydive-bridge?label=latest%20release)](https://github.com/sinabahram/nvda-skydive-bridge/releases/latest)

Hear Skydive's replies through NVDA, in your own voice and speech settings.

Skydive sends each reply as a single text action into a small bridge window.
The bridge checks the reply and hands it to the copy of NVDA running on the
same PC. There are no hotkeys, no on-screen keyboard and no separate submit
step, so a reply is spoken as soon as Skydive finishes sending it.

**Status:** preview, Windows x64 only. So far tested on one PC.

## Download and run

1. Download [NVDA-Skydive-Bridge.exe](https://github.com/sinabahram/nvda-skydive-bridge/releases/latest/download/NVDA-Skydive-Bridge.exe)
   from the [latest release](https://github.com/sinabahram/nvda-skydive-bridge/releases/latest).
   It is a single file with everything included. Nothing is installed.
2. Start NVDA, then run **NVDA-Skydive-Bridge.exe**. A small window opens,
   paused, labelled "NVDA Skydive Bridge" with a **Start chat** button. Its
   title bar is blank on purpose. It ignores all typing until Skydive
   clicks Start chat.
3. Give Skydive the text in [SKYDIVE-INSTRUCTIONS.txt](SKYDIVE-INSTRUCTIONS.txt)
   once. From then on, Skydive replies through the bridge.

To quit, press Alt+F4 while the bridge window is in front.

The executable is not code-signed yet. The first time you run it, Windows
may say "Windows protected your PC". Choose **More info**, then **Run
anyway**.

You need:

- Windows 10 or 11, 64-bit
- [NVDA](https://www.nvaccess.org/), running
- Skydive

### Options

Run these from a terminal, or add them to a shortcut's target:

| Command | What it does |
| --- | --- |
| `NVDA-Skydive-Bridge.exe` | Opens the bridge. Replies are spoken. |
| `NVDA-Skydive-Bridge.exe practice` | Opens the bridge, but only checks replies (shows **CHECKED**) without speaking. Good for a first try with a blank document behind it. |
| `NVDA-Skydive-Bridge.exe check` | Shows whether the bridge can reach NVDA, then exits. No test message is sent. |

## How a reply works

1. Skydive clicks **Start chat**. The bridge window takes keyboard focus and
   shows **READY**, **FOCUSED**, a reply number and a 30-second timer.
2. Skydive sends one text action: the number, a vertical bar, the reply and
   another vertical bar. For reply number 1, that is `1|Can you hear this?|`.
3. The closing bar submits the reply. The bridge shows **SENT 1**, or
   **CHECKED 1** in practice mode, and is immediately ready for number 2.

Rules:

- If the reply contains a vertical bar, use tildes or carets instead, as in
  `2~A | B~`.
- One line, at most 160 UTF-16 units. Many emoji count as two.
- Each of these discards the reply and pauses the bridge: a wrong number, a
  newline or control character, an extra delimiter, pressing Esc, focus
  leaving the window, or the 30-second timer running out. Click Start chat to
  resume with a new number.
- The bridge never retries. **SENT** means NVDA accepted the text, not that
  anyone heard it.

The bridge needs keyboard focus while Skydive sends, so it can't be used
while you work in another app. If focus changes in the middle of a reply,
the rest of the text goes to whichever window has focus. Don't send
passwords or other sensitive text.

## Privacy

The bridge has no network access, message log, global hotkey, keyboard hook,
input injection, installer or autostart. It never opens the clipboard
itself. If Skydive pastes a reply, the standard Windows edit control reads
it, and only while the bridge is ready and focused. Each reply sits in that
hidden edit control, which is wiped along with its undo history as soon as
the reply is sent or discarded. Skydive, the Windows clipboard and NVDA's
speech history are outside the bridge's control.

## Development

You need standard 64-bit CPython 3.12 on Windows. Running and testing need
no other packages.

~~~powershell
pythonw -B launch.py            # the bridge, speaking replies
pythonw -B launch.py practice   # the bridge, checking replies silently
python -B launch.py check       # confirm NVDA answers; sends no message
python -B -m unittest -q        # offline tests
~~~

The tests use hidden windows only. They never take focus, send input or
speak.

To build the executable, install PyInstaller into a virtual environment:

~~~powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-build.txt
.venv\Scripts\python -B build_exe.py        # dist\NVDA-Skydive-Bridge.exe
.venv\Scripts\python -B -m unittest -q      # also builds and checks a console copy
~~~

`build_exe.py --console` builds a debug copy that prints to a console instead
of showing message boxes. The builder checks the controller DLL's SHA-256. If
you change the controller, update that hash and
[THIRD-PARTY-NOTICES.txt](THIRD-PARTY-NOTICES.txt) together.

| Path | Purpose |
| --- | --- |
| `bridge.py` | Bridge window, reply parsing, focus checks and the NVDA call |
| `launch.py` | Entry point and command-line options |
| `build_exe.py` | Builds the single-file executable with PyInstaller |
| `requirements-build.txt` | The PyInstaller version used for builds |
| `controller/` | NVDA Controller Client 2026.3.2, x64, unmodified |
| `SKYDIVE-INSTRUCTIONS.txt` | What to tell Skydive |
| `test_bridge.py`, `test_launch.py` | Offline tests |

## License

The bridge itself is released under the [MIT License](LICENSE).

The executable also contains the NVDA Controller Client from NV Access
(GNU LGPL 2.1), the Python runtime (PSF License) and the PyInstaller
bootloader (GPL 2.0 with an exception for bundled programs). See
[THIRD-PARTY-NOTICES.txt](THIRD-PARTY-NOTICES.txt). Copies of these licenses
are stored inside the executable.

This is an independent project. It is not affiliated with or endorsed by NV
Access or OpenAI.
