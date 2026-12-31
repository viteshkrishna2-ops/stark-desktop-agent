"""Opt-in integration test. Synthetic WAVs replace the microphone and speaker."""
import argparse
import ctypes as c
from ctypes import wintypes as w
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time
import tkinter as tk
from unittest.mock import patch

from check_voice_browser import synthesize, Stream
from check_native_keys import activate, hwnd
from check_unified import wait
from conversation import Session
import desktop_control as dc
from session_voice import Audio, speech
from unified import Launcher
from web_plan import AssistantError


def check(live=False):
    words=(["Show me the sound device in System Information.",
            "What about the disk drives?",
            "Open Tutorial in a new tab.",
            "Switch to the first tab.",
            "Find tutorial in the browser.",
            "What was the result?", "Stop."] if live else
           ["What is six times seven?","Double that.","What was the result?","What came before that?","Stop."])
    with tempfile.TemporaryDirectory() as directory:
        def clip(name,text):
            path=Path(directory)/(name+".wav")
            synthesize(path,text)
            return path
        wake=clip("wake","Hey Stark.")
        for n,word in enumerate(("Hey Mark.","Hey start.","What is six times seven?")):
            assert not speech("wake-test",threading.Event(),sample=clip("negative"+str(n),word))
        files=[clip(str(i),word) for i,word in enumerate(words)]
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
        def wake_fixture(self):
            self.indicator("wake")
            try:
                return speech("wake-test",self.stop,sample=wake)=="wake"
            finally:
                self.indicator("off")
        def render(self,text):
            size=speech("render",self.stop,line=text)
            if not self.stop.is_set():
                assert int(size)>44
                log("voice",text)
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
            return Stream(files.pop(0))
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
            root.geometry("+75+75")
            root.deiconify()
            panel.toggle()
            panel.wake.set(True)
            if live:
                panel.names.set(target.title)
                panel.mode.set("Isolated Edge")
                panel.site.set("https://docs.python.org/3/")
            root.update()
            activate(root)
            wait(root,lambda:dc.foreground()==hwnd(root),3)
            time.sleep(.25)
            with patch("tkinter.messagebox.askyesno",return_value=False):
                panel.review()
                assert panel.session is None and not trace
            with patch("sounddevice.InputStream",side_effect=microphone), \
                    patch("tkinter.messagebox.askyesno",return_value=True), \
                    patch("voice_panel.Session",Recorder),patch.object(Audio,"wake",wake_fixture), \
                    patch.object(Audio,"speak",render):
                panel.review()
                session=panel.session
                assert session and panel.active,app.status.get()
                wait(root,lambda:not panel.active,180)
                wait(root,lambda:not app.worker.is_alive(),10)
                assert "Stopped" in app.status.get(),app.status.get()
                assert not session.memory.results and not files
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
    parser.add_argument("--live",action="store_true",help="Open a new Windows utility and isolated public Python docs.")
    check(parser.parse_args().live)
