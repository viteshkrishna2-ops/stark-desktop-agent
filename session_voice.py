"""Local audio only. One microphone owner, no speech while recording."""
from pathlib import Path
import subprocess
from threading import Event, Thread
from time import monotonic

from web_plan import AssistantError

HELPER=Path(__file__).resolve().with_name("StarkSpeech.exe")


def speech(mode,stop,*,line="",sample=None):
    args=[str(HELPER),mode]
    if sample is not None:
        args.append(str(sample))
    if stop.is_set():
        return ""
    limit=monotonic()+(302 if mode=="wake" else 42)
    with subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                          creationflags=subprocess.CREATE_NO_WINDOW,cwd=HELPER.parent) as proc:
        try:
            if line:
                proc.stdin.write((" ".join(line.split())[:400]+"\n").encode("utf8"))
            proc.stdin.close()
            while proc.poll() is None:
                if stop.wait(.02):
                    return ""
                if monotonic()>limit:
                    raise AssistantError("Local speech timed out.")
            if proc.returncode:
                raise AssistantError("Check the local Windows voice and English speech recognition pack.")
            return proc.stdout.read(64).decode("utf8").strip()
        finally:
            if proc.poll() is None:
                proc.kill()


class Audio:
    def __init__(self,stop,indicator):
        self.stop=stop
        self.indicator=indicator
        self.speaking=None
        self.pending_progress=Event()
        self.failed=Event()

    def wake(self):
        self.indicator("wake")
        try:
            return speech("wake",self.stop)=="wake"
        finally:
            self.indicator("off")

    def wait(self):
        if self.speaking:
            self.pending_progress.set()
            while self.speaking.is_alive() and not self.stop.wait(.02):
                pass
            if self.failed.is_set():
                raise AssistantError("Windows speech unavailable.")
            self.speaking=None

    def speak(self,text):
        speech("say",self.stop,line=text)

    def say(self,text,*,background=False):
        self.wait()
        if self.stop.is_set():
            return
        if background:
            self.pending_progress=cancel=Event()
            def run():
                try:
                    # Keep instant results fluent. Only narrate work that is
                    # still running after the short progress delay.
                    if not cancel.wait(.45) and not self.stop.is_set():
                        self.speak(text)
                except Exception:
                    self.failed.set()
            self.speaking=Thread(target=run,daemon=True)
            self.speaking.start()
        else:
            self.speak(text)

    def listen(self,seconds):
        from voice import transcribe
        self.wait()
        if self.stop.wait(.18): # Let the speaker tail decay before reopening.
            return ""
        self.indicator("listen")
        try:
            return transcribe(Event(),self.stop,seconds,on_decode=lambda:self.indicator("decode"))
        finally:
            self.indicator("off")
