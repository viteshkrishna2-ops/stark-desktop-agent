import unittest
from unittest.mock import Mock

from desktop_focus import FocusError, focus_target_window


class FocusTests(unittest.TestCase):
    def setUp(self):
        self.user32 = Mock()
        self.user32.IsWindow.return_value = True
        self.user32.GetShellWindow.return_value = 900
        self.user32.GetDesktopWindow.return_value = 901

    def test_keeps_captured_target_foreground(self):
        self.user32.GetForegroundWindow.side_effect = [222, 111]

        focus_target_window(self.user32, 111, assistant_hwnd=333, settle_seconds=0)

        self.user32.SetForegroundWindow.assert_called_once_with(111)

    def test_does_not_send_input_to_assistant_or_shell(self):
        for target in (333, 900, None):
            with self.subTest(target=target), self.assertRaises(FocusError):
                focus_target_window(
                    self.user32, target, assistant_hwnd=333, settle_seconds=0
                )
        self.user32.SetForegroundWindow.assert_not_called()

    def test_fails_closed_when_target_cannot_be_focused(self):
        self.user32.GetForegroundWindow.side_effect = [222, 222]

        with self.assertRaises(FocusError):
            focus_target_window(
                self.user32, 111, assistant_hwnd=333, settle_seconds=0
            )
        self.user32.SetForegroundWindow.assert_called_once_with(111)


if __name__ == "__main__":
    unittest.main()
