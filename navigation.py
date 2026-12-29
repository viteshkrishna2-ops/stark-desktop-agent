"""Exact, user-specified window switching without model or screenshot."""
import ctypes as c
from ctypes import wintypes as w
from dataclasses import dataclass
import os
import re
import time

from app_registry import APPS, launcher
from desktop_focus import windows_user32
from local_assistant import AssistantError


@dataclass(frozen=True)
class Target:
    title: str
    handle: int
    pid: int
    window_class: str
    document: str = ""
    hosted_pid: int = 0


def switch_title(task):
    if not re.match(r"switch\b", task, re.I):
        return None
    match = re.fullmatch(r'switch to "([^"]{1,180})"', task, re.I)
    if not match or not match[1].strip() or not match[1].isprintable():
        raise AssistantError('Use Switch to "exact window title".')
    return match[1]


class Windows:
    def __init__(self):
        self.api = windows_user32()

    def find(self, title):
        api = self.api
        api.FindWindowExW.argtypes = [w.HWND, w.HWND, w.LPCWSTR, w.LPCWSTR]
        api.FindWindowExW.restype = w.HWND
        matches = []
        last = None
        for _ in range(32):
            last = api.FindWindowExW(None, last, None, title)
            if not last:
                break
            hwnd = w.HWND(last)
            if not api.IsWindowVisible(hwnd) or last in (api.GetShellWindow(), api.GetDesktopWindow()):
                continue
            pid = w.DWORD()
            name = c.create_unicode_buffer(256)
            caption = c.create_unicode_buffer(512)
            if not (api.GetWindowThreadProcessId(hwnd, c.byref(pid))
                    and api.GetClassNameW(hwnd, name, len(name))
                    and api.GetWindowTextW(hwnd, caption, len(caption))):
                raise AssistantError("Window changed. Search again.")
            if caption.value != title or pid.value == os.getpid():
                continue
            if api.IsIconic(hwnd) or not api.IsWindowEnabled(hwnd):
                raise AssistantError("Restore the window and close any modal dialog first.")
            matches.append(Target(title, last, pid.value, name.value))
        else:
            raise AssistantError("Too many candidates. Use a unique title.")
        if len(matches) != 1:
            raise AssistantError("Need one visible window with that exact title. Check spelling or duplicates.")
        return matches[0]

    def focus(self, handle):
        return self.api.SetForegroundWindow(handle)

    def foreground(self):
        return self.api.GetForegroundWindow()


def switch(desktop, target, stop, dry_run, timeout=0.75):
    if stop.is_set() or desktop.find(target.title) != target or stop.is_set():
        raise AssistantError("Stopped or window changed since review. Search again.")
    if dry_run:
        return "Simulation only. Focus unchanged."
    if desktop.foreground() != target.handle and (stop.is_set() or not desktop.focus(target.handle)):
        raise AssistantError("Focus refused or cancelled. Select the window manually and retry.")
    deadline = time.monotonic() + timeout
    while not stop.is_set():
        if desktop.foreground() == target.handle:
            if (desktop.find(target.title) == target and desktop.foreground() == target.handle
                    and not stop.is_set()):
                return "Foreground window verified."
            break
        if time.monotonic() >= deadline:
            break
        stop.wait(0.04)
    raise AssistantError("Focus unconfirmed. Check the window before trying again.")


class Desktop(Windows):
    """Windows adapter for approved local workflows only."""

    def resolve(self, app):
        from pathlib import Path
        spec = APPS.get(app)
        if not spec or (spec.strategy=="child" and not getattr(self,"window_only",False)):
            raise AssistantError("Unsupported application.")
        folder = c.create_unicode_buffer(32768)
        if not 0 < c.windll.kernel32.GetSystemDirectoryW(folder, len(folder)) < len(folder):
            raise AssistantError("Windows system directory unavailable.")
        try:
            path = launcher(spec, Path(folder.value))
        except (OSError, RuntimeError) as exc:
            raise AssistantError("Registered application unavailable or ambiguous.") from exc
        if not path.is_file() or path.resolve() != path:
            raise AssistantError("System launcher unavailable.")
        stat = path.stat()
        return path, stat.st_ino, stat.st_size, stat.st_mtime_ns

    def launch(self, app, proof, stop):
        import subprocess
        if proof != self.resolve(app) or stop.is_set():
            raise AssistantError("Launch cancelled or changed.")
        argv = [str(proof[0])]
        if APPS[app].strategy=="document" and getattr(self, "disposable", False):
            import tempfile
            from pathlib import Path
            folder = Path(__file__).resolve().parent / "build"
            folder.mkdir(exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=folder, prefix="Stark-blank-", suffix=".txt",
                                              delete=False) as blank:
                self.document = Path(blank.name).name
                argv.append(blank.name)
        if stop.is_set():
            raise AssistantError("Launch cancelled.")
        if APPS[app].strategy=="calculator":
            self.before_calculator = self.foreground()
        process = subprocess.Popen(argv, shell=False, cwd=proof[0].parent)
        if APPS[app].strategy=="child":
            self.__dict__.setdefault("_children", {})[app] = (process, proof)

    def owns(self, app, target):
        child = getattr(self, "_children", {}).get(app)
        return bool(child and child[0].pid==target.pid and child[0].poll() is None
                    and child[1]==self.resolve(app))

    def matches_document(self, target):
        if not target.document:
            return True
        title = c.create_unicode_buffer(512)
        self.api.GetWindowTextW(w.HWND(target.handle), title, len(title))
        return title.value.lstrip("*") == target.document + " - Notepad"

    def _calculator_child(self, frame):
        matches = []

        @c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        def visit(child, _):
            try:
                name = c.create_unicode_buffer(128)
                self.api.GetClassNameW(w.HWND(child), name, len(name))
                if name.value == "Windows.UI.Core.CoreWindow":
                    verified = self.identify(child)
                    if verified and verified.title == "calculator":
                        matches.append(verified.pid)
            except Exception:
                matches.clear()
                return False
            return True

        self.api.EnumChildWindows(w.HWND(frame), visit, 0)
        return matches[0] if len(matches) == 1 else None

    def identify(self, handle):
        from pathlib import Path
        api = self.api
        hwnd = w.HWND(handle)
        pid = w.DWORD()
        name = c.create_unicode_buffer(256)
        if not (handle and api.IsWindowVisible(hwnd) and api.IsWindowEnabled(hwnd)
                and api.GetWindowThreadProcessId(hwnd, c.byref(pid))
                and api.GetClassNameW(hwnd, name, len(name))):
            return None
        kernel = c.WinDLL("kernel32")
        kernel.OpenProcess.restype = w.HANDLE
        process = kernel.OpenProcess(0x1000, False, pid.value)
        if not process:
            return None
        try:
            size = w.DWORD(32768)
            buf = c.create_unicode_buffer(size.value)
            if not kernel.QueryFullProcessImageNameW(w.HANDLE(process), 0, buf, c.byref(size)):
                return None
            image = Path(buf.value)
        finally:
            kernel.CloseHandle(w.HANDLE(process))
        for app, (child, proof) in getattr(self, "_children", {}).items():
            if pid.value != child.pid:
                continue
            spec = APPS[app]
            target = Target(app, handle, pid.value, name.value)
            api.GetWindow.restype = w.HWND
            api.GetLastActivePopup.restype = w.HWND
            if (spec.strategy=="child" and image==proof[0] and name.value==spec.window_class
                    and not api.GetWindow(hwnd,4) and api.GetLastActivePopup(hwnd)==handle
                    and self.owns(app,target)):
                return target
            return None
        if (name.value == "ApplicationFrameWindow"
                and image == self.resolve("calculator")[0].with_name("ApplicationFrameHost.exe")):
            child_pid = self._calculator_child(handle)
            if child_pid:
                return Target("calculator", handle, pid.value, name.value, hosted_pid=child_pid)
            return None
        for app, spec in APPS.items():
            if spec.strategy=="child":
                continue
            package, executable = spec.package, spec.image
            if image.name.lower() != executable.lower():
                continue
            packaged = (len(image.parts) >= 5 and
                        image.parts[1:3] == ("Program Files", "WindowsApps") and
                        image.parts[3].startswith(package) and image.parts[3].endswith("__8wekyb3d8bbwe")
                        and image.drive.lower() == self.resolve(app)[0].drive.lower())
            if packaged or image == self.resolve(app)[0]:
                return Target(app, handle, pid.value, name.value)
        return None

    def find(self, title):
        target = super().find(title)
        verified = self.identify(target.handle)
        if not verified or verified.pid != target.pid or verified.window_class != target.window_class:
            raise AssistantError("Only verified Notepad and Calculator windows are supported.")
        from dataclasses import replace
        return replace(target, hosted_pid=verified.hosted_pid)

    def wait_for(self, app, stop):
        deadline = time.monotonic() + 6
        while not stop.is_set() and time.monotonic() < deadline:
            current = self.foreground()
            if APPS[app].strategy=="calculator" and current==getattr(self,"before_calculator",None):
                stop.wait(.05)
                continue
            target = self.identify(current)
            if target and target.title == app and target.handle == self.foreground():
                if APPS[app].strategy=="document" and getattr(self, "disposable", False):
                    from dataclasses import replace
                    target = replace(target, document=self.document)
                    if not self.matches_document(target):
                        stop.wait(0.1)
                        continue
                return target
            stop.wait(0.1)
        raise AssistantError("Foreground app unconfirmed. Check the launch. No automatic retry.")

    def same_window(self, target):
        from dataclasses import replace
        return (self.identify(target.handle) == replace(target, document="")
                and self.matches_document(target))

    def refocus(self, target, stop):
        if not self.same_window(target) or stop.is_set():
            raise AssistantError("Original target no longer available.")
        if self.foreground() != target.handle:
            if not self.focus(target.handle) or stop.wait(0.15):
                raise AssistantError("Focus blocked or cancelled. Return to Notepad.")

    def read(self, target):
        from editor import observe
        if (target.title != "notepad" or self.foreground() != target.handle
                or not self.same_window(target)):
            raise AssistantError("Return to the original Notepad and retry.")
        observed = observe(self.api, target.handle)
        if observed is None:
            raise AssistantError("Cannot verify the editor.")
        return observed

    def send(self, target, proof, action, stop):
        import pyautogui
        from local_assistant import validate_action, execute_desktop_action
        from editor import verify_result
        expected = proof
        def focused():
            return (not stop.is_set() and self.read(target) == expected
                    and not any(self.api.GetAsyncKeyState(k) & 32768 for k in (16,17,18,27,91,92)))
        checked = validate_action(action, 1, 1)
        if checked["type"] != "text" and checked != {"type":"key","key":"enter"}:
            raise AssistantError("Unexpected workflow input.")
        if self.read(target) != proof or not focused():
            raise AssistantError("Focus, document or modifier keys changed.")
        pyautogui.FAILSAFE = True
        if checked["type"] == "key":
            execute_desktop_action(checked, pyautogui, stop, check_focus=focused)
            return
        # Windows processes queued keystrokes asynchronously. Never send a suffix
        # until the exact text, selection and control of the prefix are verified.
        for offset in range(0,len(checked["text"]),8):
            chunk = {"type":"text","text":checked["text"][offset:offset+8]}
            after = expected.after(chunk)
            execute_desktop_action(chunk,pyautogui,stop,check_focus=focused)
            verify_result(lambda: self.read(target),after,stop)
            expected = after
