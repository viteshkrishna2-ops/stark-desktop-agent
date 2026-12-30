"""Opt-in Windows integration check. Never send a chord outside our own fixture."""
import ctypes as c
from ctypes import wintypes as w
import threading
import time
import tkinter as tk
from overlay_keys import Hotkeys, attach


def hwnd(widget):
    user = c.windll.user32
    user.GetAncestor.restype = w.HWND
    return user.GetAncestor(w.HWND(widget.winfo_id()),2)


def activate(widget):
    """Opt-in test only. Activate our own fixture if it is unobstructed."""
    user = c.windll.user32
    user.GetForegroundWindow.restype = w.HWND
    if user.GetForegroundWindow()==hwnd(widget):
        return
    old=w.POINT()
    user.WindowFromPoint.restype=w.HWND
    if not user.GetCursorPos(c.byref(old)) or any(user.GetAsyncKeyState(k)&0x8000 for k in (1,2,4,16,17,18)):
        raise RuntimeError("Input busy")
    pos=w.POINT(widget.winfo_rootx()+30,widget.winfo_rooty()+30)
    def owns():
        return user.GetAncestor(w.HWND(user.WindowFromPoint(pos)),2)==hwnd(widget)
    if not owns():
        raise RuntimeError("Fixture obscured")
    try:
        if not user.SetCursorPos(pos.x,pos.y) or not owns():
            raise RuntimeError("No fixture click")
        current=w.POINT()
        if not user.GetCursorPos(c.byref(current)) or (current.x,current.y)!=(pos.x,pos.y):
            raise RuntimeError("Pointer moved")
        user.mouse_event(6,0,0,0,0)
    finally:
        current=w.POINT()
        if user.GetCursorPos(c.byref(current)) and (current.x,current.y)==(pos.x,pos.y):
            user.SetCursorPos(old.x,old.y)


def check(launcher):
    user = c.windll.user32
    user.GetForegroundWindow.restype = w.HWND

    class Keyboard(c.Structure):
        _fields_=[("vk",w.WORD),("scan",w.WORD),("flags",w.DWORD),
                  ("time",w.DWORD),("extra",c.c_size_t)]

    class Payload(c.Union):
        _fields_=[("keyboard",Keyboard),("pad",c.c_byte*(32 if c.sizeof(c.c_void_p)==8 else 24))]

    class Input(c.Structure):
        _fields_=[("kind",w.DWORD),("data",Payload)]

    def chord(widget,key):
        codes=[17,16,ord(key)]
        batch=(Input*6)()
        for i,code in enumerate(codes+codes[::-1]):
            batch[i].kind=1
            batch[i].data.keyboard=Keyboard(code,0,2 if i>=3 else 0,0,0)
        if any(user.GetAsyncKeyState(k)&0x8000 for k in (16,17,18,91,92,74,75)):
            raise RuntimeError("Keys busy. No chord sent.")
        if user.GetForegroundWindow()!=hwnd(widget):
            raise RuntimeError("Fixture lost foreground. No chord sent.")
        assert user.SendInput(6,batch,c.sizeof(Input))==6

    keys=Hotkeys()
    try:
        status=keys.events.get(timeout=3)
        assert status==("ready",("summon","stop")),keys.errors
        duplicate=Hotkeys()
        try:
            assert duplicate.events.get(timeout=3)==("ready",())
            assert set(duplicate.errors.values())=={1409}
        finally:
            duplicate.close()
        keys.events.put(status)
        root=tk.Tk()
        try:
            root.withdraw()
            fixture=tk.Toplevel(root)
            fixture.title("Stark keyboard test")
            fixture.attributes("-topmost",True)
            tk.Label(fixture,text="Stark keyboard check",font=("Segoe UI",18)).pack(expand=True)
            root.update()
            app=launcher(root)
            attach(app,keys)
            def until(test):
                start=time.monotonic()
                while time.monotonic()-start<3:
                    root.update()
                    if test():
                        return round((time.monotonic()-start)*1000)
                    time.sleep(.01)
                raise AssertionError("Native hotkey state not confirmed")
            until(lambda:"Ctrl+Shift+K" in app.shortcuts.get())
            for full in (False,True):
                fixture.attributes("-fullscreen",full)
                if not full:
                    root.deiconify()
                    root.update()
                    fixture.lift()
                    fixture.focus_force()
                    root.update()
                if full:
                    root.withdraw()
                else:
                    root.iconify()
                root.update()
                fixture.deiconify()
                fixture.lift()
                fixture.focus_force()
                root.update()
                print("fixture mapped",fixture.winfo_viewable(),"owned focus",user.GetForegroundWindow()==hwnd(fixture),flush=True)
                user.SetForegroundWindow(w.HWND(hwnd(fixture)))
                activate(fixture)
                until(lambda:user.GetForegroundWindow()==hwnd(fixture))
                fixture.attributes("-topmost",False)
                chord(fixture,"J")
                show=until(lambda:root.winfo_viewable() and user.GetForegroundWindow()==hwnd(root))
                app.cancel=threading.Event()
                app.status.set("Synthetic running task")
                fixture.attributes("-topmost",True)
                fixture.deiconify()
                fixture.lift()
                fixture.focus_force()
                root.update()
                print("fixture mapped",fixture.winfo_viewable(),"owned focus",user.GetForegroundWindow()==hwnd(fixture),flush=True)
                user.SetForegroundWindow(w.HWND(hwnd(fixture)))
                activate(fixture)
                until(lambda:user.GetForegroundWindow()==hwnd(fixture))
                chord(fixture,"K")
                stop=until(lambda:app.cancel.is_set() and "Stopped" in app.status.get())
                print("fullscreen",full,"summon ms",show,"stop ms",stop,flush=True)
        finally:
            root.destroy()
    finally:
        keys.close()
