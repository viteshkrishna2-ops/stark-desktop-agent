"""Explicit Windows hotkeys. No keyboard hooks, screenshots or foreground polling."""
import ctypes
from ctypes import wintypes as w
import queue
import threading

KEYS = {101:("summon","J"),102:("stop","K")}


class Hotkeys:
    def __init__(self):
        self.closed = threading.Event()
        self.events = queue.Queue()
        self.thread = threading.Thread(target=self.listen,daemon=True)
        self.thread.start()

    def listen(self):
        user = ctypes.WinDLL("user32",use_last_error=True)
        user.PeekMessageW.argtypes = [ctypes.POINTER(w.MSG),w.HWND,w.UINT,w.UINT,w.UINT]
        registered = {}
        try:
            for ident,(action,key) in KEYS.items():
                # Ctrl + Shift + MOD_NOREPEAT. No override when a shortcut is taken.
                if user.RegisterHotKey(None,ident,0x4006,ord(key)):
                    registered[ident] = action
            self.events.put(("ready",tuple(registered.values())))
            msg = w.MSG()
            while not self.closed.wait(.04):
                while user.PeekMessageW(ctypes.byref(msg),None,0x0312,0x0312,1):
                    if msg.wParam in registered:
                        self.events.put((registered[msg.wParam],None))
        finally:
            for ident in registered:
                user.UnregisterHotKey(None,ident)

    def close(self):
        self.closed.set()
        self.thread.join(.5)


def dispatch(launcher,action):
    ui = getattr(launcher,"ui",launcher)
    if action=="stop":
        # Each surface owns its own stop token. No global input or focus changes.
        if callable(getattr(ui,"stop",None)):
            ui.stop()
        else:
            ui.cancel()
    elif action=="summon":
        root = launcher.root
        if root.state() in ("iconic","withdrawn"):
            root.deiconify()
        root.attributes("-topmost",True)
        if hasattr(ui,"pin"):
            ui.pin.set(True)
        root.lift()
        # Avoid force-focus or simulated keys. Explicitly focus only our own task field.
        if ui is launcher:
            launcher.entry.focus_set()


def attach(launcher,keys):
    def poll():
        while not keys.events.empty():
            action,value = keys.events.get_nowait()
            if action=="ready":
                launcher.shortcuts.set("    ".join(
                    (f"Ctrl+Shift+{key}  {name}" if name in value else f"{name} shortcut unavailable")
                    for name,key in KEYS.values()))
            else:
                dispatch(launcher,action)
        launcher.root.after(60,poll)
    poll()
