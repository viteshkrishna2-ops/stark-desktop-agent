"""One microphone owner. Only an opt-in stop/listen grammar during speech."""
from concurrent.futures import Future
from pathlib import Path
import subprocess
from threading import Event, Thread
from time import monotonic

from web_plan import AssistantError
from microphone import input_stream

HELPER=Path(__file__).resolve().with_name("StarkSpeech.exe")


def speech(mode,stop,*,line="",sample=None,pcm=None):
    args=[str(HELPER),mode]
    if sample is not None:
        args.append(str(sample))
    if stop.is_set():
        return ""
    limit=monotonic()+(302 if mode in ("wake","wake-alt") else 4 if mode=="quick" else 42)
    with subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                          creationflags=subprocess.CREATE_NO_WINDOW,cwd=HELPER.parent) as proc:
        try:
            if pcm is not None:
                # Pipe finite clips in memory. A blocked writer can't hold Stop.
                def feed():
                    try:
                        with proc.stdin:
                            proc.stdin.write(pcm)
                    except (OSError,ValueError):
                        pass
                Thread(target=feed,daemon=True).start()
            elif line:
                proc.stdin.write((" ".join(line.split())[:400]+"\n").encode("utf8"))
                proc.stdin.close()
            else:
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


QUICK=frozenset(("stop","cancel","go to sleep","repeat that","say that again",
    "what was the result","what was the answer","what came before that","what did you say",
    "double that","double it","triple that","what time is it","what day is it"))


def pcm16(samples):
    import numpy as np
    return (np.clip(samples,-1,1)*32767).astype("<i2").tobytes()


def quick(samples,discard):
    result=Future()
    def run():
        try:
            match=speech("quick",discard,pcm=pcm16(samples))
            result.set_result(match if match in QUICK else "")
        except Exception:
            result.set_result("")  # Full local Whisper remains available.
    Thread(target=run,daemon=True).start()
    return result


def levels(room,phrase):
    """Return the calibrated gate floor and contrast for this launcher only."""
    import numpy as np
    def rms(blocks):
        return np.sqrt(np.mean(blocks**2,axis=1))
    noise=max(.00015,float(np.percentile(rms(room),85)))
    level=float(np.percentile(rms(phrase),95))
    if level<.00001:
        raise AssistantError("Mic returned silence. Unmute it and check Settings → System → Sound → Input.")
    if np.mean(np.abs(phrase)>=.995)>.001:
        raise AssistantError("Mic clipped. Lower the input volume and retry.")
    if not .0015<=level<=1 or noise>.02 or level<5*noise:
        raise AssistantError("Speech too soft or room too noisy. Move closer or use a headset and retry.")
    return noise,round(20*np.log10(level/noise))


class Audio:
    def __init__(self,stop,indicator):
        self.stop=stop
        self.indicator=indicator
        self.speaking=None
        self.pending_progress=Event()
        self.failed=Event()
        self.floor=None
        self.device=None
        self.rate=None
        self.alternate=False
        self.interrupt=False
        self.cut=Event()
        self.halt=lambda reason:self.stop.set()

    def wake(self):
        self.indicator("wake")
        try:
            return speech("wake-alt" if self.alternate else "wake",self.stop)=="wake"
        finally:
            self.indicator("off")

    def capture(self,mode,count):
        import numpy as np
        self.indicator(mode)
        try:
            if self.stop.is_set():
                raise AssistantError("Stopped.")
            with input_stream(self.stop,expected=self.device) as stream:
                self.rate=stream.rate
                blocks=[]
                for _ in range(count):
                    data,_=stream.read(800)
                    if self.stop.is_set():
                        raise AssistantError("Mic check interrupted. Please retry.")
                    blocks.append(data[:,0].copy())
                return np.stack(blocks)
        finally:
            self.indicator("off")

    def calibrate(self):
        room=self.capture("quiet",36)
        phrase=self.capture("phrase",80)
        self.floor,contrast=levels(room,phrase)
        sample=pcm16(phrase)
        wake=speech("wake-pcm",self.stop,pcm=sample)=="wake"
        if not wake and not self.stop.is_set():
            self.alternate=speech("wake-pcm-alt",self.stop,pcm=sample)=="wake"
            wake=self.alternate
        del room,phrase
        return contrast,wake

    def wait(self):
        if self.speaking:
            self.pending_progress.set()
            while self.speaking.is_alive() and not self.stop.wait(.02):
                pass
            if self.failed.is_set():
                raise AssistantError("Windows speech unavailable.")
            self.speaking=None

    def speak(self,text):
        if not self.interrupt or text in ("Yes?","I'm listening."):
            speech("say",self.stop,line=text)
            return
        self.indicator("interrupt")
        try:
            signal=speech("duplex-alt" if self.alternate else "duplex",self.stop,line=text)
            if signal=="stop":
                self.halt("Stopped. Conversation cleared.")
            elif signal=="listen":
                self.cut.set()
        finally:
            self.indicator("off")

    def say(self,text,*,background=False):
        self.wait()
        if self.stop.is_set() or self.cut.is_set():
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

    def listen(self,seconds,*,mode="listen"):
        from voice import transcribe
        self.wait()
        self.cut.clear()
        if self.stop.wait(.14): # Let the speaker tail decay before reopening.
            return ""
        self.indicator(mode)
        try:
            decoding=False
            def decode():
                nonlocal decoding
                decoding=True
                self.indicator("decode")
            text=transcribe(Event(),self.stop,seconds,on_decode=decode,
                              floor=self.floor,quick=quick,expected=self.device)
            if decoding and not text.strip() and not self.stop.is_set():
                from microphone import AudioIssue
                raise AudioIssue("I heard audio but couldn't make out the words. Please repeat after Listening.",retry=True)
            return text
        finally:
            self.indicator("off")
