"""Opt-in integration test. Generated clips replace the microphone and speaker."""
import argparse
import ctypes as c
from ctypes import wintypes as w
import os
from pathlib import Path
import subprocess
import threading
import time
import tkinter as tk
from unittest.mock import patch

from check_voice_turns import fixtures, Input
from check_native_keys import activate, hwnd
from check_unified import wait
from conversation import Session
import desktop_control as dc
from session_voice import speech
from unified import Launcher
from web_plan import AssistantError


def check(live=False,voice="Microsoft David Desktop",interrupt=False,conversation=False):
    assert not conversation or not (live or interrupt)
    words=(["Show me the sound device in System Information.",
            "What about the disk drives?",
            "Open Tutorial in a new tab.",
            "Go back to the previous tab." if interrupt else "Switch to the first tab.",
            "Find tutorial in the browser.",
            "What was the result?", "Stop."] if live else
           ["What is six times seven?","Double that.","What was the result?","What came before that?","Stop."])
    if conversation:
        words=["Hi Stark.","How are you?","What is seven into six?","Double that.","Open Calculator.","Stop."]
    if interrupt:
        words.pop()  # Stop during the last answer instead.
    wake,cut,stop,question,*files=fixtures(voice,["Hey Stark.","Stark listen.","Stark stop.",
                                                  "What is seven into six?",*words])
    def silent(mode,token,*,line="",**kw):
        if mode in ("wake","wake-alt"):
            return speech(mode.replace("wake","wake-pcm"),token,pcm=wake)
        if mode in ("say","duplex","duplex-alt"):
            if mode.startswith("duplex") and (line.startswith("Tab 2.") or line=="That's 84.") and not cuts:
                signal=speech(mode.replace("duplex","duplex-test"),token,pcm=b"\0"*6400+cut)
                assert signal=="listen",signal
                cuts.append(signal)
            elif mode.startswith("duplex") and not files:
                signal=speech(mode.replace("duplex","duplex-test"),token,pcm=b"\0"*6400+stop)
                assert signal=="stop",signal
                cuts.append(signal)
            else:
                size=speech("render",token,line=line)
                assert token.is_set() or int(size)>44
                signal=""
            log("voice",line)
            return signal
        assert mode in ("quick","wake-pcm","wake-pcm-alt")
        return speech(mode,token,**kw)
    cuts=[]
    if conversation:
        import numpy as np
        quiet=np.frombuffer(files[1],"<i2").astype(float)
        files[1]=b"\0"*16000+(quiet*(300/max(abs(quiet)))).astype("<i2").tobytes()
    with patch("session_voice.speech",side_effect=silent), \
            patch("voice_consent.location",return_value=None), \
            patch("tkinter.messagebox.askyesno",side_effect=AssertionError("Unexpected modal consent")):
        device=c.windll.user32
        device.SetProcessDPIAware()
        root=tk.Tk()
        root.withdraw()
        app=Launcher(root)
        panel=app.session_panel
        started=time.monotonic()
        trace=[]
        proc=target=None
        def log(kind,value):
            trace.append((kind,value))
            print(round(time.monotonic()-started,3),kind,value,flush=True)
        class Recorder(Session):
            def __init__(self,scope,owner,stop,post,**kw):
                def observe(kind,value):
                    if kind=="mic":
                        log("mic",value[0])
                    elif kind in ("heard","answer","done","detail"):
                        log(kind,value)
                    post(kind,value)
                super().__init__(scope,owner,stop,observe,**kw)
        def microphone(**kw):
            if not files:
                raise RuntimeError("No remaining fixture audio.")
            return Input(files.pop(0),realtime=interrupt)
        try:
            if live:
                import psutil
                if any((p.info["name"] or "").casefold()=="msinfo32.exe" for p in psutil.process_iter(["name"])):
                    raise RuntimeError("System Information is already open. Leaving it untouched.")
                proc=subprocess.Popen([str(Path(os.environ["SystemRoot"])/"System32"/"msinfo32.exe")])
                def ready():
                    nonlocal target
                    try:
                        candidate=dc.resolve("System Information")
                    except AssistantError:
                        return False
                    assert candidate.pid==proc.pid
                    target=candidate
                    return True
                wait(root,ready,20)
            app.set_quick_mode(True)
            root.deiconify()
            root.update()
            activate(root)
            wait(root,lambda:dc.foreground()==hwnd(root),3)
            if conversation:
                with patch("sounddevice.InputStream",side_effect=microphone), \
                        patch("voice_panel.Session",Recorder):
                    app.primary_mic_action()
                    root.update()
                    assert panel.request and not panel.session and panel.mic.cget("text")=="Mic off"
                    panel.once.invoke()
                    session=panel.session
                    assert session and not session.scope.chat and not session.scope.interrupt
                    wait(root,lambda:not panel.active,120)
                    answers=[v for k,v in trace if k=="answer"]
                    assert len(answers)==6 and answers[1].startswith("Hi!") and "well" in answers[2],answers
                    assert answers[3:5]==["That's 42.","That's 84."] and "review launch" in answers[5]
                    assert not files and not app.pending and not session.memory.results
                    assert "Stopped" in app.status.get() and panel.mic.cget("text")=="Mic off"
                    assert all(("voice",v) in trace for v in answers)
                    print("Quick Bar conversation, quiet speech, launch review boundary and Stop passed")
                    return
            app.set_settings(True)
            if interrupt:
                panel.button.invoke()
                root.update()
                activate(root)
                wait(root,lambda:dc.foreground()==hwnd(root),3)
                samples=[Input(b""),Input(b"\0"*16000+wake),Input(question)]
                with patch("sounddevice.InputStream",side_effect=samples) as mic:
                    panel.check_button.invoke()
                    assert panel.request and panel.session is None and not panel.save.winfo_manager()
                    mic.assert_not_called()
                    panel.once.invoke()
                    assert panel.session,app.status.get()
                    wait(root,lambda:not panel.active and not app.worker.is_alive(),25)
                    assert panel.calibration[0] and panel.mic.cget("text")=="Mic off",app.status.get()
                    print("Mic check",app.status.get(),flush=True)
                app.set_settings(True)
            panel.button.invoke()
            panel.wake.set(True)
            panel.interrupt.set(interrupt)
            if live:
                panel.names.set(target.title)
                panel.mode.set("Isolated Edge")
                panel.site.set("https://docs.python.org/3/")
            root.update()
            activate(root)
            wait(root,lambda:dc.foreground()==hwnd(root),3)
            time.sleep(.25)
            with patch("sounddevice.InputStream",side_effect=microphone), \
                    patch("voice_panel.Session",Recorder):
                panel.arm_button.invoke()
                root.update()
                assert panel.request and panel.session is None and not trace,app.status.get()
                assert panel.once.winfo_viewable() and panel.mic.cget("text")=="Mic off"
                if live:
                    assert not panel.save.winfo_manager()
                    panel.approve(remember=True)
                    assert not panel.session
                panel.once.invoke()
                session=panel.session
                assert session and panel.active,app.status.get()
                wait(root,lambda:not panel.active,180)
                wait(root,lambda:not app.worker.is_alive(),10)
                assert "Stopped" in app.status.get(),app.status.get()
                assert not session.memory.results and not files
                if interrupt:
                    assert cuts==["listen","stop"] and ("mic","interrupt") in trace
                assert panel.mic.cget("text")=="Mic off"
                answers=[v for k,v in trace if k=="answer"]
                assert answers[0]=="Yes?" and all(("voice",v) in trace for v in answers)
                if live:
                    assert "Sound Device" in answers[1] and "Disks" in answers[2]
                    assert "Tab 2" in answers[3] and "Tab 1" in answers[4]
                    assert "tutorial" in answers[5].lower() and answers[5].startswith("The page says")
                    assert answers[5]==answers[6]
                else:
                    assert answers[1:]==["That's 42.","That's 84.","That's 84.","That's 42."]
                print("Voice session and cancellation verified",flush=True)
        finally:
            app.close()
            if target and proc.poll() is None:
                try:
                    if dc.resolve(target.title)==target:
                        device.PostMessageW(w.HWND(target.hwnd),16,0,0)
                except AssistantError:
                    pass


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--conversation",action="store_true",help="Quick Bar with synthetic conversation and no launch permission.")
    parser.add_argument("--live",action="store_true",help="Open a new Windows utility and isolated public Python docs.")
    parser.add_argument("--interrupt",action="store_true",help="Check Mic check, real-time turns and reply cancellation.")
    parser.add_argument("--voice",default="Microsoft David Desktop",help="Installed Windows synthesis voice for generated input.")
    args=parser.parse_args()
    check(args.live,args.voice,args.interrupt,args.conversation)
