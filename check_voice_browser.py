"""Opt-in Windows audio-to-page check. Use local synthesis instead of a live mic."""
from pathlib import Path
import subprocess
import tempfile
from time import monotonic
import tkinter as tk
from unittest.mock import patch
import wave

from browser_live import Edge
from browser_window import Window
from check_live_browser import DOCS
from check_unified import wait
from unified import Launcher
from voice import configured_model


def synthesize(path,words):
    script="""
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Speech
$voice=New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    $format=New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000,
        [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
        [System.Speech.AudioFormat.AudioChannel]::Mono)
    $voice.SetOutputToWaveFile($env:STARK_AUDIO_PATH,$format)
    $voice.Speak($env:STARK_TEST_WORDS)
} finally { $voice.Dispose() }
"""
    import os
    subprocess.run(["powershell","-NoProfile","-NonInteractive","-Command",script],
                   env=dict(os.environ,STARK_AUDIO_PATH=str(path),STARK_TEST_WORDS=words),
                   creationflags=subprocess.CREATE_NO_WINDOW,check=True,timeout=25)


class Stream:
    def __init__(self,path):
        self.audio=wave.open(str(path))
        assert (self.audio.getnchannels(),self.audio.getframerate(),self.audio.getsampwidth())==(1,16000,2)

    def __enter__(self):
        return self

    def read(self,n):
        import numpy as np
        raw=self.audio.readframes(n).ljust(2*n,b"\0")
        return np.frombuffer(raw,dtype="<i2").astype(np.float32).reshape(-1,1)/32768,False

    def __exit__(self,*args):
        self.audio.close()


def check(words,expected):
    assert configured_model(),"This check needs the local Whisper model."
    root=tk.Tk()
    root.withdraw()
    launcher=Launcher(root)
    panel=None
    def edge(url,stop):
        assert url==DOCS
        return Edge(url,stop,headless=True)
    try:
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"voice.wav"
            synthesize(path,words)
            with patch("sounddevice.InputStream",side_effect=lambda **kw:Stream(path)), \
                    patch("tkinter.messagebox.askyesno",return_value=True), \
                    patch("browser_window.Edge",side_effect=edge):
                start=monotonic()
                launcher.voice_run.invoke()
                wait(root,lambda:isinstance(getattr(launcher,"ui",None),Window) or
                     (launcher.finish is None and not launcher.worker.is_alive() and
                      launcher.status.get().startswith(("Speech unavailable","No speech"))),40)
                print("Recognized",round(monotonic()-start,3),launcher.goal.get(),flush=True)
                panel=getattr(launcher,"ui",None)
                assert isinstance(panel,Window),launcher.status.get()
                assert panel.url.get()==DOCS and not panel.shared.get() and not panel.agent
                panel.start_btn.invoke()
                wait(root,lambda:not panel.busy)
                agent=panel.agent
                assert agent and panel.proposal,panel.preview.get()
                if expected=="tabs":
                    assert panel.proposal.kind=="new" and panel.proposal.dest==DOCS+"tutorial/index.html"
                    assert panel.batch.cget("state")=="normal"
                    panel.batch.invoke()
                    wait(root,lambda:not panel.busy)
                    assert len(agent.results)==3 and agent.transport.index==1,agent.results
                    assert agent.results[1][0].startswith("Scroll position")
                else:
                    assert panel.proposal.dest==DOCS+"library/index.html" and panel.proposal.inferred
                    assert panel.batch.cget("state")=="disabled"
                    panel.approve.invoke()
                    wait(root,lambda:not panel.busy)
                    assert panel.proposal and panel.proposal.kind=="find",panel.preview.get()
                    panel.approve.invoke()
                    wait(root,lambda:not panel.busy)
                    assert len(agent.results)==2 and "python standard library" in agent.results[-1][0].lower(),agent.results
                assert not panel.proposal and agent.position==len(agent.clauses)
                print("Verified",expected,round(monotonic()-start,3),"s",flush=True)
    finally:
        if isinstance(panel,Window):
            panel.close()
        else:
            root.destroy()


if __name__=="__main__":
    check("Browser on Python documentation, open Tutorial in a new tab, then scroll down, then switch to tab one.","tabs")
    check("Browser on Python documentation, take me to the reference for the standard library, then find the Python standard library.","library")
