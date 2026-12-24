"""Read only a focused, short ASCII Notepad buffer for explicit editor tasks."""
import ctypes as c
from ctypes import wintypes as w
from dataclasses import dataclass
import time

from local_assistant import AssistantError


@dataclass(frozen=True)
class Editor:
    handle: int
    text: str
    start: int
    end: int

    def after(self, action):
        if action == {"type": "hotkey", "keys": ["ctrl", "a"]}:
            return Editor(self.handle, self.text, 0, len(self.text))
        if action == {"type": "key", "key": "enter"}:
            insertion = "\n"
        elif action["type"] == "text":
            insertion = action["text"]
        else:
            raise AssistantError("Unsupported editor operation.")
        pos = self.start + len(insertion)
        text = self.text[:self.start] + insertion + self.text[self.end:]
        if len(text) > 4096:
            raise AssistantError("Result exceeds the 4096 character verification limit.")
        return Editor(self.handle, text, pos, pos)


class GuiInfo(c.Structure):
    _fields_ = [("size", w.DWORD), ("flags", w.DWORD)] + [
        (name, w.HWND) for name in ("active", "focus", "capture", "menu", "move", "caret")
    ] + [("rect", w.RECT)]


class UnsettledSelection(AssistantError):
    """The caret may have advanced between WM_GETTEXT and EM_GETSEL."""


def observe(api, target):
    def classname(handle):
        name = c.create_unicode_buffer(128)
        api.GetClassNameW(w.HWND(handle), name, len(name))
        return name.value.lower()

    if classname(target) != "notepad":
        return None
    info = GuiInfo()
    info.size = c.sizeof(info)
    if (not api.GetGUIThreadInfo(0, c.byref(info)) or info.active != target
            or not info.focus or classname(info.focus) not in ("edit", "richeditd2dpt", "richedit50w")
            or not api.IsChild(w.HWND(target), w.HWND(info.focus))):
        raise AssistantError("Focus the Notepad document, close dialogs and capture again.")

    def message(code, count=0, buffer=None):
        result = c.c_size_t()
        if not api.SendMessageTimeoutW(w.HWND(info.focus), code, count, buffer,
                                       2, 250, c.byref(result)):
            raise AssistantError("Notepad did not respond. Inspect it and capture again.")
        return result.value

    if message(14) > 8192:  # WM_GETTEXTLENGTH
        raise AssistantError("Use a short test document.")
    buf = c.create_unicode_buffer(8194)
    copied = message(13, len(buf), buf)  # WM_GETTEXT
    raw = buf.value
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    selection = message(0xB0)  # EM_GETSEL, packed offsets for short buffers
    start, end = selection & 65535, (selection >> 16) & 65535
    if classname(info.focus) == "edit":
        start, end = (len(raw[:i].replace("\r\n", "\n")) for i in (start, end))
    if (copied != len(raw) or copied >= 8193 or not text.isascii() or len(text) > 4096
            or api.GetForegroundWindow() != target):
        raise AssistantError("Cannot verify this document. Use short ASCII text in Notepad.")
    if not 0 <= start <= end <= len(text):
        raise UnsettledSelection("Text and caret are out of sync. Check the document.")
    return Editor(info.focus, text, start, end)


def verify_result(read, expected, stop):
    deadline = time.monotonic() + 0.8
    while not stop.is_set():
        try:
            if read() == expected:
                return
        except UnsettledSelection:
            pass  # Retry only observation, never input.
        if time.monotonic() >= deadline:
            break
        stop.wait(0.04)
    raise AssistantError("Edit unconfirmed. Inspect possible partial changes before retrying.")


def capture_editor(api, target, editor, display):
    """Place only the current editor in an otherwise empty display coordinate frame."""
    from PIL import Image, ImageGrab
    if observe(api, target) != editor:
        raise AssistantError("Editor changed before capture.")
    rect = w.RECT()
    if not api.GetWindowRect(w.HWND(editor.handle), c.byref(rect)):
        raise AssistantError("Cannot locate editor.")
    view = ImageGrab.grab(window=editor.handle)
    if observe(api, target) != editor:
        raise AssistantError("Editor changed during capture.")
    image = Image.new("RGB", display)
    image.paste(view, (rect.left, rect.top))
    return image


@dataclass(frozen=True)
class PendingEdit:
    before: Editor
    after: Editor
    action: dict
    window: int
    pid: int

    def reconcile(self, observed, window, pid):
        if (window, pid) != (self.window, self.pid):
            raise AssistantError("Return to the original window and capture again.")
        if observed == self.after:
            return "confirmed"
        if observed == self.before:
            return "unchanged"
        raise AssistantError("Possible partial edit. Inspect the document and restore the expected state or start a new task.")
