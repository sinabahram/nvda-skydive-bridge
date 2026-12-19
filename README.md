# NVDA Skydive Bridge

Hear Skydive's replies through NVDA, in your own voice and speech settings.

Skydive sends each reply as a single text action into a small bridge window.
The bridge checks the reply and hands it to the copy of NVDA running on the
same PC. There are no hotkeys, no on-screen keyboard and no separate submit
step, so a reply is spoken as soon as Skydive finishes sending it.

**Status:** preview, Windows x64 only. So far tested on one PC.

## Download

Get **NVDA-Skydive-Bridge.zip** from the
[latest release](https://github.com/sinabahram/nvda-skydive-bridge/releases/latest).
It includes everything the bridge needs, including a private copy of Python.
Nothing is installed.

You need:

- Windows 10 or 11, 64-bit
- [NVDA](https://www.nvaccess.org/), running
- Skydive

## Quick start

1. Choose **Extract All** on the ZIP and open the extracted folder.
2. Start NVDA and run **Check setup.cmd**. It confirms the bridge can reach
   NVDA, without speaking.
3. Run **Practice without speech.cmd** and have Skydive send a test reply,
   as described in **Start here.txt**. Expect **CHECKED 1**, then close the
   window.
4. Run **Start NVDA Skydive Bridge.cmd** and give Skydive the text in
   [Skydive instructions.txt](packaging/Skydive%20instructions.txt).

The ZIP also includes a [quick start](packaging/Start%20here.txt) and an
offline [user guide](packaging/User%20guide.html).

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
input injection, clipboard access, installer or autostart. Each reply sits in
a hidden edit control, which is wiped along with its undo history as soon as
the reply is sent or discarded. Skydive, the Windows clipboard and NVDA's
speech history are outside the bridge's control.

## Development

You need standard 64-bit CPython 3.12 on Windows. No other packages are
required.

~~~powershell
python -B launch.py check       # confirm NVDA answers, without speaking
pythonw -B launch.py practice   # bridge window that checks replies silently
pythonw -B launch.py live       # bridge window that speaks replies

python -B -m unittest -q        # offline tests
python -B build_package.py      # build the release ZIP
~~~

The tests use hidden windows only. They never take focus, send input or
speak. The package test builds the ZIP, extracts it to a temporary folder
and runs each launcher with the bundled runtime.

`build_package.py` writes **NVDA Skydive Bridge.zip** one folder above the
project, or to a path you give it. It never overwrites an existing file. The
ZIP contains:

- the two scripts
- the files in `controller` and `packaging`
- a trimmed private copy of the local Python 3.12 runtime

The builder checks the controller DLL's SHA-256. If you change the
controller, update that hash and `packaging/Notices.txt` together.

| Path | Purpose |
| --- | --- |
| `bridge.py` | Bridge window, reply parsing, focus checks and the NVDA call |
| `launch.py` | Entry point for the live, practice and check launchers |
| `build_package.py` | Builds the release ZIP |
| `packaging/` | Documents that ship in the ZIP |
| `controller/` | NVDA Controller Client 2026.3.2, x64, unmodified |
| `test_bridge.py`, `test_package.py` | Offline tests |

## License

The bridge itself is released under the [MIT License](LICENSE).

`controller/` holds the unmodified NVDA Controller Client from NV Access,
licensed under the GNU LGPL 2.1 (see [controller/license.txt](controller/license.txt)).
The release ZIP also bundles parts of CPython under the PSF License.
[Notices.txt](packaging/Notices.txt) lists both.

This is an independent project. It is not affiliated with or endorsed by NV
Access or OpenAI.
