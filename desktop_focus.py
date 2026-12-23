"""Windows foreground-window helpers used to keep input away from the assistant UI."""

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes


class FocusError(RuntimeError):
    pass


def windows_user32():
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsWindow.restype = wintypes.BOOL
    user32.GetShellWindow.restype = wintypes.HWND
    user32.GetDesktopWindow.restype = wintypes.HWND
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    return user32


def foreground_window_info(user32) -> tuple[int | None, str]:
    handle = user32.GetForegroundWindow()
    if not handle:
        return None, ""
    length = user32.GetWindowTextLengthW(handle)
    title = ctypes.create_unicode_buffer(max(1, length + 1))
    user32.GetWindowTextW(handle, title, len(title))
    return int(handle), title.value


def validate_target_window(user32, target_hwnd: int | None, assistant_hwnd: int) -> None:
    if not target_hwnd or target_hwnd == assistant_hwnd or not user32.IsWindow(target_hwnd):
        raise FocusError("No valid target window was captured; no desktop input was sent.")
    if target_hwnd in {user32.GetShellWindow(), user32.GetDesktopWindow()}:
        raise FocusError("The captured target is the Windows shell; no desktop input was sent.")


def focus_target_window(
    user32,
    target_hwnd: int | None,
    assistant_hwnd: int,
    settle_seconds: float = 0.15,
) -> None:
    validate_target_window(user32, target_hwnd, assistant_hwnd)
    if user32.GetForegroundWindow() != target_hwnd:
        user32.SetForegroundWindow(target_hwnd)
        time.sleep(settle_seconds)
    if user32.GetForegroundWindow() != target_hwnd:
        raise FocusError("Could not focus the captured target window; no desktop input was sent.")
