"""Opt-in Windows check for the merged Quick Bar, HUD and local consent.

Use an idle desktop. Only our test window takes focus. Microphone, speaker and
preference paths are replaced before any interaction.
"""
import ctypes as c
from pathlib import Path
import tempfile
from time import monotonic
import tkinter as tk
from unittest.mock import patch

from check_native_keys import activate, hwnd
from check_unified import wait
import desktop_control as dc
from overlay_keys import dispatch
from session_voice import Audio
from unified import Launcher
from voice_tasks import Scope
import voice_consent


def listen(self,seconds):
    self.indicator("listen")
    self.stop.wait(5)
    return "stop"


def check():
    c.windll.user32.SetProcessDPIAware()
    with tempfile.TemporaryDirectory() as tmp, \
            patch("voice_consent.location",return_value=Path(tmp)/"consent.json"), \
            patch("tkinter.messagebox.askyesno",side_effect=AssertionError("Unexpected dialog")), \
            patch.object(Audio,"listen",listen),patch.object(Audio,"speak",return_value=None), \
            patch("session_voice.speech",side_effect=AssertionError("Unexpected audio access")):
        for restored in (False,True):
            root=tk.Tk()
            root.withdraw()
            errors=[]
            root.report_callback_exception=lambda *args:errors.append(args[1])
            app=Launcher(root)
            panel=app.session_panel

            def click_mic():
                assert app.quick_mode and dc.foreground()==hwnd(root)
                app.quick_bar.mic_btn.event_generate("<ButtonPress-1>",x=6,y=6)
                app.quick_bar.mic_btn.event_generate("<ButtonRelease-1>",x=6,y=6)
                root.update()
                assert not app.quick_mode and dc.foreground()==hwnd(root),app.status.get()

            def quick():
                dispatch(app,"summon")
                wait(root,lambda:app.quick_mode and root.focus_get()==app.quick_bar.entry,3)
                assert dc.foreground()==hwnd(root)

            def listening():
                wait(root,lambda:panel.mic_mode=="listen" or not panel.active,3)
                assert panel.session and panel.session.scope==Scope() and not panel.request,app.status.get()
                assert panel.mic.winfo_viewable() and "mic on" in panel.mic.cget("text")
                assert app.stop_button.winfo_viewable()

            try:
                app.set_quick_mode(True)
                root.deiconify()
                root.update()
                activate(root)
                quick()
                assert not panel.active and panel.mic.cget("text")=="Mic off"
                assert not getattr(app,"worker",None)
                if not restored:
                    start=monotonic()
                    app.quick_bar.entry.insert(0,"Open Calculator")
                    app.quick_bar.entry.event_generate("<Return>")
                    root.update()
                    root.event_generate("<KeyRelease-Return>")
                    wait(root,lambda:app.pending and app.run_button.winfo_viewable(),4)
                    assert not app.quick_mode and not panel.active and app.pending.task.lower()=="open calculator"
                    assert "Notepad" not in app.status.get() and dc.foreground()==hwnd(root)
                    print("Typed Quick Bar to review ms",round((monotonic()-start)*1000))
                    app.stop()
                    app.goal.set("")
                    quick()
                    click_mic()
                    assert panel.request and not panel.session and panel.decline.winfo_viewable()
                    assert panel.mic.cget("text")=="Mic off" and panel.save.winfo_viewable()
                    panel.decline.invoke()
                    assert not panel.active and voice_consent.load() is None
                    quick()
                start=monotonic()
                click_mic()
                if not restored:
                    assert panel.request and not panel.session
                    panel.save.invoke()
                listening()
                print("Simulated mic ready ms",round((monotonic()-start)*1000),"restored",restored)
                assert voice_consent.load()==Scope()
                start=monotonic()
                if restored:
                    root.withdraw()
                else:
                    dispatch(app,"stop")
                wait(root,lambda:not panel.active and not app.worker.is_alive(),2)
                assert panel.mic.cget("text")=="Mic off"
                print("Hide" if restored else "Stop","ms",round((monotonic()-start)*1000))
                if restored:
                    quick()
                    app.interrupt_pref.set(True)
                    click_mic()
                    assert panel.request and not panel.session and panel.mic.cget("text")=="Mic off"
                    panel.decline.invoke()
                    app.set_settings(True)
                    app.forget_button.invoke()
                    assert voice_consent.load() is None
                    app.set_settings(False)
                    quick()
                    click_mic()
                    assert panel.request and not panel.session
                    panel.request=(*panel.request[:2],0)
                    panel.poll()
                    assert not panel.active and "expired" in app.status.get()
                assert not errors,errors
            finally:
                app.close()
    print("Inline consent, revocation, expiry, focus handoff and cancellation verified.")


if __name__=="__main__":
    check()
