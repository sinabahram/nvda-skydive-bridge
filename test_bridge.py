"""Bridge window tests on hidden native controls. No desktop input, focus change, clipboard or NVDA."""
import ctypes as c
import unittest
from unittest.mock import Mock, patch

import bridge as b


class HiddenEditor(unittest.TestCase):
    def setUp(self):
        self.speaker = Mock()
        self.speaker.running.return_value = self.speaker.speak.return_value = 0
        self.window = b.Bridge(self.speaker)
        self.addCleanup(self.window.close)
        self.assertFalse(b.visible(self.window.hwnd))
        self.assertFalse(b.visible(self.window.edit))
        self.foreground = self.enterContext(patch.object(self.window, "foreground", return_value=True))
        self.focused = self.enterContext(patch.object(self.window, "focused", return_value=True))
        self.set_focus = self.enterContext(patch.object(b, "set_focus"))

    def begin(self):
        self.window.window_proc(self.window.hwnd, b.WM_COMMAND, 0, self.window.start)
        self.window.service()
        self.assertTrue(self.window.active)
        self.assertTrue(self.window.displayed[0].startswith(f"READY    {self.window.ticket}|"))

    def insert(self, text, *, dispatch=True):
        assert not b.visible(self.window.hwnd) and not b.visible(self.window.edit)
        data = c.create_unicode_buffer(text)
        # EM_REPLACESEL to our own hidden control, generating native EN_CHANGE.
        b.send(self.window.edit, 0xC2, 1, c.addressof(data))
        if dispatch:
            self.window.service()

    def assert_wiped(self):
        self.assertEqual(b.send(self.window.edit, b.WM_GETTEXTLENGTH, 0, 0), 0)
        self.assertFalse(b.send(self.window.edit, 0xC6, 0, 0))  # EM_CANUNDO

    def assert_quiet_title(self, mode):
        caption = c.create_unicode_buffer(64)
        b.send(self.window.hwnd, b.WM_GETTEXT, len(caption), c.addressof(caption))
        self.assertEqual(caption.value, "\u2060")
        # Check the child's own style, independent of the hidden test parent.
        get_style = b.bind(b.user, "GetWindowLongW", b.INT, b.PTR, b.INT)
        self.assertFalse(get_style(self.window.edit, -16) & 0x10000000)  # WS_VISIBLE
        class_name = b.bind(b.user, "GetClassNameW", b.INT, b.PTR, b.PTR, b.INT)
        class_name(self.window.start, c.addressof(caption), len(caption))
        self.assertEqual(caption.value.upper(), "STATIC")
        status = c.create_unicode_buffer(128)
        b.send(self.window.status, b.WM_GETTEXT, len(status), c.addressof(status))
        self.assertTrue(status.value.endswith(mode))

    def test_quiet_window_keeps_visible_mode_and_explicit_speech(self):
        self.assert_quiet_title("LIVE")
        self.begin()
        self.assert_quiet_title("LIVE")
        self.set_focus.assert_called_once_with(self.window.hwnd)
        self.assertIn("FOCUSED", self.window.displayed[2])
        self.speaker.speak.assert_not_called()
        self.insert("1|sample|")
        self.speaker.speak.assert_called_once()
        self.window.pause("Focus changed")
        self.assert_quiet_title("LIVE")
        self.assertNotIn("FOCUSED", self.window.displayed[2])

    def test_window_accepts_unicode_without_editor_focus(self):
        self.begin()
        reply = "Ready café 🙂"
        received = []
        self.speaker.speak.side_effect = lambda p: received.append(p.value) or 0
        frame = c.create_unicode_buffer("1|" + reply + "|")
        for unit in c.cast(frame, c.POINTER(b.w.WORD))[:len(frame) - 1]:
            b.send(self.window.hwnd, b.WM_CHAR, unit, 1)
            self.window.service()
        self.assertEqual(received, [reply])
        self.assert_wiped()
        self.set_focus.assert_called_once_with(self.window.hwnd)
        self.assertIn("SENT 1", self.window.displayed[1])

    def test_paste_and_ctrl_v_route_to_private_buffer_only_when_armed(self):
        native_send = b.send
        pastes = []

        def simulate_paste(hwnd, msg, wp, lp):
            if msg == b.WM_PASTE:
                self.assertEqual(hwnd, self.window.edit)
                pastes.append(hwnd)
                self.insert(f"{len(pastes)}|sample|", dispatch=False)
                return 0
            return native_send(hwnd, msg, wp, lp)

        def send_paste(msg=b.WM_PASTE, wp=0):
            self.window.window_proc(self.window.hwnd, msg, wp, 0)
            self.window.service()

        with patch.object(b, "send", simulate_paste):
            send_paste()
            self.assertEqual(pastes, [])
            self.begin()
            send_paste()
            send_paste(b.WM_CHAR, 22)
            self.assertEqual(self.speaker.speak.call_count, 2)
            self.focused.return_value = False
            send_paste()
            self.assertFalse(self.window.active)
            self.focused.return_value = True
            self.begin()
            self.window.deadline = 0
            send_paste(b.WM_CHAR, 22)
            self.assertFalse(self.window.active)
            self.assertEqual(len(pastes), 2)
            self.assert_wiped()

    def test_focus_must_be_the_window_itself(self):
        window = self.window
        with patch.object(b, "get_focus", return_value=window.hwnd), \
                patch.object(b, "target", return_value=(window.hwnd, window.hwnd)) as target:
            self.assertTrue(b.Bridge.focused(window))
            target.return_value = window.hwnd, window.edit
            self.assertFalse(b.Bridge.focused(window))

    def test_control_character_discards_partial_input(self):
        self.begin()
        self.insert("1|partial")
        b.send(self.window.hwnd, b.WM_CHAR, 13, 1)
        b.send(self.window.hwnd, b.WM_CHAR, ord("|"), 1)
        self.window.service()
        self.assertFalse(self.window.active)
        self.assert_wiped()
        self.speaker.speak.assert_not_called()

    def test_never_activates_from_background_or_starts_by_itself(self):
        self.assertFalse(self.window.active)
        self.foreground.return_value = False
        self.window.requested = True
        self.window.service()
        self.assertFalse(self.window.active)
        self.set_focus.assert_not_called()
        self.speaker.speak.assert_not_called()

    def test_nvda_unavailable_does_not_take_editor_focus(self):
        self.speaker.running.return_value = 1722
        self.window.requested = True
        self.window.service()
        self.set_focus.assert_not_called()
        self.assertFalse(self.window.active)
        self.speaker.speak.assert_not_called()

    def test_desktop_switch_leaves_unrelated_hidden_field_untouched(self):
        other = b.create(0, "EDIT", "untouched", 0x80000000, 0, 0, 140, 60,
                         None, None, None, None)
        self.assertTrue(other)
        self.addCleanup(b.destroy, other)
        self.assertFalse(b.visible(other))
        self.begin()
        self.insert("1|sample|", dispatch=False)
        self.window.window_proc(self.window.hwnd, b.WM_ACTIVATEAPP, 0, 0)
        self.window.service()
        self.speaker.speak.assert_not_called()
        self.assert_wiped()
        buf = c.create_unicode_buffer(32)
        b.send(other, b.WM_GETTEXT, len(buf), c.addressof(buf))
        self.assertEqual(buf.value, "untouched")
        self.assertFalse(b.send(other, 0xB8, 0, 0))  # EM_GETMODIFY

    def test_consecutive_unicode_replies_once_only(self):
        self.begin()
        replies = ["Hello, café 🙂", "pipe | symbol", "x ~ y", "  keep spacing  "]
        def receive(pointer):
            self.assert_wiped()
            self.assertTrue(pointer.value == replies.pop(0))
            return 0
        self.speaker.speak.side_effect = receive
        for index, marker in enumerate("|~^|", 1):
            self.insert(f"{index}{marker}{replies[0]}{marker}")
            self.window.service()
            self.assertIn(f"SENT {index}", self.window.displayed[1])
            self.assertIn(f"{index + 1}|", self.window.displayed[0])
            self.assertTrue(self.window.active)
        self.assertFalse(replies)
        self.assertEqual(self.speaker.speak.call_count, 4)
        self.set_focus.assert_called_once()

    def test_check_mode_has_no_speaker(self):
        self.doCleanups()
        self.window = b.Bridge()
        self.addCleanup(self.window.close)
        self.set_focus = self.enterContext(patch.object(b, "set_focus"))
        self.foreground = self.enterContext(patch.object(self.window, "foreground", return_value=True))
        self.focused = self.enterContext(patch.object(self.window, "focused", return_value=True))
        self.begin()
        self.insert("1|complete|")
        self.assert_quiet_title("CHECK ONLY")
        self.assertIn("CHECKED 1", self.window.displayed[1])
        self.assertIsNone(self.window.speaker)
        self.assert_wiped()

    def test_incremental_delivery_and_double_digit_reply(self):
        self.window.ticket = 10
        self.begin()
        for char in "11|typing":
            self.insert(char)
            self.speaker.speak.assert_not_called()
        self.assertIn("INCOMPLETE", self.window.displayed[0])
        self.insert("|")
        self.speaker.speak.assert_called_once()
        self.assert_wiped()

    def test_bad_frames_fail_closed(self):
        for ticket, body in enumerate(("unmarked", "0|old|", "3||", "4|a|b|",
                                       "5|a\r\nb|", "6|   |", "7|a\tb|",
                                       "8|" + "a" * 161 + "|",
                                       "9|" + "a" * 500 + "|"), 1):
            self.begin()
            self.assertEqual(self.window.ticket, ticket)
            self.insert(body)
            self.assertFalse(self.window.active)
            self.assert_wiped()
            self.speaker.speak.assert_not_called()

    def test_no_replay(self):
        self.begin()
        self.insert("1|test|")
        self.insert("1|test|")
        self.assertFalse(self.window.active)
        self.speaker.speak.assert_called_once()
        self.assert_wiped()

    def test_utf16_boundary(self):
        self.begin()
        self.insert("1|" + "🙂" * 80 + "|")
        self.assertTrue(self.window.active)
        self.insert("2|" + "🙂" * 80 + "x|")
        self.assertFalse(self.window.active)
        self.speaker.speak.assert_called_once()
        self.assert_wiped()

    def test_expiry_and_partial_do_not_submit(self):
        self.begin()
        self.insert("1|incomplete")
        self.window.deadline = 0
        self.insert("|")
        self.assertFalse(self.window.active)
        self.speaker.speak.assert_not_called()
        self.assert_wiped()

    def test_blur_between_change_and_dispatch_stays_cancelled(self):
        self.begin()
        self.insert("1|test|", dispatch=False)
        self.window.window_proc(self.window.hwnd, b.WM_KILLFOCUS, 0, 0)
        self.window.service()
        self.assertFalse(self.window.active)
        self.speaker.speak.assert_not_called()
        self.assert_wiped()

    def test_last_moment_focus_change(self):
        self.begin()
        self.focused.side_effect = [True, False]
        self.insert("1|test|")
        self.assertFalse(self.window.active)
        self.speaker.speak.assert_not_called()
        self.assert_wiped()

    def test_error_stops_without_retry(self):
        self.speaker.speak.return_value = 1722
        self.begin()
        self.insert("1|test|")
        self.window.service()
        self.speaker.speak.assert_called_once()
        self.assertIn("1722", self.window.displayed[1])
        self.assertFalse(self.window.active)
        self.assert_wiped()


if __name__ == "__main__":
    unittest.main()
