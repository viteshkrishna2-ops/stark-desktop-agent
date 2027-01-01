"""Silent, generated Windows speech fixtures. No microphone, speaker or audio files."""
import os
import shutil
import subprocess
import threading
import time
from unittest.mock import patch


def fixtures(name,words):
    """Return one mono 16 kHz PCM16 clip per phrase, using an installed test voice."""
    script=r"""
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Speech
$voice=New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    $voice.SelectVoice($env:STARK_SYNTH_VOICE)
    $format=New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000,
        [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
        [System.Speech.AudioFormat.AudioChannel]::Mono)
    $out=[Console]::OpenStandardOutput()
    foreach ($text in $env:STARK_SYNTH_WORDS.Split('|')) {
        $clip=[IO.MemoryStream]::new()
        $voice.SetOutputToAudioStream($clip,$format)
        $voice.Speak($text)
        $voice.SetOutputToNull()
        $out.Write([BitConverter]::GetBytes([int]$clip.Length),0,4)
        $clip.WriteTo($out)
        $clip.Dispose()
    }
} finally { $voice.Dispose() }
"""
    raw=subprocess.check_output([shutil.which("pwsh") or "powershell","-NoProfile","-NonInteractive","-Command",script],
        env=dict(os.environ,STARK_SYNTH_VOICE=name,STARK_SYNTH_WORDS="|".join(words)),
        creationflags=subprocess.CREATE_NO_WINDOW,timeout=60)
    clips=[]
    for _ in words:
        n=int.from_bytes(raw[:4],"little")
        assert 0<n<=len(raw)-4, "Invalid synthetic speech"
        clips.append(raw[4:4+n])
        raw=raw[4+n:]
    assert not raw
    return clips


class Input:
    def __init__(self,clip,realtime=False):
        self.clip=clip
        self.realtime=realtime

    def __enter__(self):
        self.start=time.monotonic()
        self.samples=0
        return self

    def read(self,n):
        import numpy as np
        data,self.clip=self.clip[:2*n],self.clip[2*n:]
        self.samples+=n
        if self.realtime:
            time.sleep(max(0,self.start+self.samples/16000-time.monotonic()))
        return np.frombuffer(data.ljust(n*2,b"\0"),"<i2").astype(np.float32).reshape(-1,1)/32768,False

    def __exit__(self,*args):
        pass


def check(name):
    from session_voice import Audio, speech
    from voice_tasks import compute
    import numpy as np
    stop=threading.Event()
    device=Audio(stop,lambda _:None)
    negatives=["Hey Mark.","Hey start.","Hey star.","Hey spark.","Hey stock.","Stark.","Good morning."]
    phrases=["Hey Stark.","Stark listen.","Stark stop.","Stop.","What is seven into six?",
             "Double that.","What was the result?","What came before that?"]
    clips=fixtures(name,phrases+negatives)
    with patch("sounddevice.InputStream",side_effect=[Input(b""),Input(b"\0"*16000+clips[0])]):
        contrast,wake=device.calibrate()
    assert wake,(name,"Wake calibration failed")
    suffix="-alt" if device.alternate else ""
    print(name,"calibrated",contrast,"dB","alternate" if suffix else "standard",flush=True)
    assert speech("wake-pcm"+suffix,stop,pcm=clips[0])=="wake"
    for phrase,clip in zip(negatives,clips[len(phrases):]):
        assert not speech("wake-pcm"+suffix,stop,pcm=clip),(name,"False wake",phrase)
    print("Wake passed. Rejected",len(negatives),"near misses.",flush=True)
    for index,expected in enumerate(("listen","listen","stop","stop")):
        t=time.monotonic()
        signal=speech("duplex-test"+suffix,stop,pcm=b"\0"*6400+clips[index])
        print("During speech",phrases[index],signal or "miss",round(time.monotonic()-t,3),flush=True)
        assert signal==expected,(name,phrases[index])
    for word,clip in zip(phrases[4:],clips[4:]):
        source=Input(clip,True)
        with patch("sounddevice.InputStream",return_value=source):
            heard=device.listen(12)
        if word==phrases[4]:
            assert compute(heard.rstrip("?!."),None)==42,heard
        else:
            assert heard.lower().rstrip("?.!")==word.lower().rstrip("?.!"),heard
        assert int(speech("render",stop,line="That's 42."))>44
        last=np.where(abs(np.frombuffer(clip,"<i2"))>110)[0][-1]/16000
        print("End to render",word,round(time.monotonic()-source.start-last,3),flush=True)


if __name__=="__main__":
    import sys
    for name in sys.argv[1:] or ["Microsoft David Desktop"]:
        check(name)
