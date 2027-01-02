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
        self.errors = {}
        self.thread = threading.Thread(target=self.listen,daemon=True)
        self.thread.start()

    def listen(self):
        user = ctypes.WinDLL("user32",use_last_error=True)
        user.PeekMessageW.argtypes = [ctypes.POINTER(w.MSG),w.HWND,w.UINT,w.UINT,w.UINT]
        user.RegisterHotKey.argtypes = [w.HWND,ctypes.c_int,w.UINT,w.UINT]
        user.UnregisterHotKey.argtypes = [w.HWND,ctypes.c_int]
        registered = {}
        try:
            for ident,(action,key) in KEYS.items():
                # Ctrl + Shift + MOD_NOREPEAT. No override when a shortcut is taken.
                if user.RegisterHotKey(None,ident,0x4006,ord(key)):
                    registered[ident] = action
                else:
                    self.errors[action] = ctypes.get_last_error()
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
        if hasattr(launcher,"root") and not launcher.root.winfo_viewable():
            dispatch(launcher,"summon")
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
        if hasattr(root,"winfo_id") and isinstance(root.winfo_id(),int):
            user = ctypes.windll.user32
            user.GetAncestor.restype = w.HWND
            hwnd = user.GetAncestor(w.HWND(root.winfo_id()),2)
            if hwnd:
                user.SetForegroundWindow(w.HWND(hwnd))
        # Avoid force-focus or simulated keys. Explicitly focus only our own task field.
        if ui is launcher:
            if callable(getattr(launcher,"on_summon",None)):
                launcher.on_summon()
            else:
                launcher.entry.focus_set()


def attach(launcher,keys):
    def poll():
        while not keys.events.empty():
            action,value = keys.events.get_nowait()
            if action=="ready":
                labels = []
                for name,key in KEYS.values():
                    chord = "Ctrl+Shift+"+key
                    if name in value:
                        labels.append(chord+" "+name)
                    else:
                        code = keys.errors.get(name)
                        reason = "already in use" if code==1409 else f"Windows error {code}"
                        labels.append(chord+" "+reason)
                hint = "Quick Bar × hides. Closing the HUD quits and releases keys." if len(value)==2 else "Use Alt+Tab and Stop. Close duplicate copies and reopen."
                launcher.shortcuts.set("    ".join(labels)+"\\n"+hint)
                ready = getattr(launcher,"on_hotkeys_ready",None)
                if callable(ready):
                    ready(value)
            else:
                dispatch(launcher,action)
        launcher.root.after(60,poll)
    poll()
