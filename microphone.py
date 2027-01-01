"""Local input only. Resolve the Windows default on each open, never enumerate alternatives."""
from contextlib import contextmanager, ExitStack
import ctypes as c
import os
import time


class AudioIssue(RuntimeError):
    def __init__(self,message,*,retry=False):
        super().__init__(message)
        self.retry=retry


CHANGED="Default microphone changed. Check Settings → System → Sound → Input and start a fresh session."
MISSING="No default microphone. Connect one and select it in Windows Sound → Input, then retry."
PERMISSION="Microphone access blocked. Enable Microphone access and desktop apps in Windows Privacy & security → Microphone."
DROPPED="Microphone frames dropped. Pause other audio apps and repeat the whole request."


class Caps(c.Structure):
    _fields_=[("manufacturer",c.c_ushort),("product",c.c_ushort),("version",c.c_uint32),
              ("name",c.c_wchar*32),("formats",c.c_uint32),("channels",c.c_ushort),
              ("reserved",c.c_ushort)]


def default_input():
    """WinMM mapper identity. PortAudio's device list can be stale after hotplug."""
    if os.name!="nt":
        return None
    winmm=c.windll.winmm
    device,flags=c.c_uint32(),c.c_uint32()
    # DRVM_MAPPER_PREFERRED_GET on WAVE_MAPPER. No capture handle is opened.
    if winmm.waveInMessage(c.c_void_p(-1),0x2015,c.byref(device),c.byref(flags)):
        return None
    caps=Caps()
    if winmm.waveInGetDevCapsW(c.c_size_t(device.value),c.byref(caps),c.sizeof(caps)):
        return None
    return device.value,caps.name


def blocked():
    if os.name!="nt":
        return False
    import winreg
    key=r"SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"
    for root,path in ((winreg.HKEY_LOCAL_MACHINE,key),(winreg.HKEY_CURRENT_USER,key),
                      (winreg.HKEY_CURRENT_USER,key+r"\NonPackaged")):
        try:
            with winreg.OpenKey(root,path) as setting:
                if winreg.QueryValueEx(setting,"Value")[0]=="Deny":
                    return True
        except OSError:
            pass
    return False


def explain(exc,stage="recognition"):
    """Keep the exception category and PortAudio code, never expose text from a caller."""
    if isinstance(exc,AudioIssue):
        return exc
    if isinstance(exc,ImportError):
        name=getattr(exc,"name",None)
        package=name if name in ("sounddevice","numpy","av","ctranslate2","faster_whisper","onnxruntime") else "audio dependency"
        return AudioIssue("Missing or broken "+package+". Repair the launcher's local voice environment.")
    if isinstance(exc,PermissionError) or getattr(exc,"winerror",None)==5:
        return AudioIssue(PERMISSION if stage=="input" else "Whisper model inaccessible. Check local model folder permissions.")
    if stage=="input":
        if blocked():
            return AudioIssue(PERMISSION)
        code=next((x for x in exc.args if type(x) is int and x<0),None)
        reason={-9998:"The default mic needs mono input support. Choose another Windows input.",
                -9997:"No compatible mic rate. Select 44.1 or 48 kHz in Windows Sound settings.",
                -9996:MISSING,-9985:"Mic busy or unavailable. Close other audio apps and reselect the default input.",
                -9981:DROPPED}.get(code)
        if not reason:
            reason="Mic input failed. Check the default device, desktop mic access and exclusive audio use."
        return AudioIssue(reason+" ("+type(exc).__name__+(f" {code}" if code else "")+")")
    if isinstance(exc,MemoryError) or "out of memory" in str(exc).lower():
        return AudioIssue("Whisper ran out of memory. Close memory-heavy apps and restart Stark.")
    return AudioIssue("Whisper "+stage+" failed ("+type(exc).__name__+"). Check the local model and voice dependencies.")


class Blocks:
    """Return 50 ms of 16 kHz mono float audio, dropping the turn on any discontinuity."""
    def __init__(self,stream,rate,cancel,device):
        self.stream,self.rate,self.cancel,self.device=stream,rate,cancel,device
        self.frames=rate//20
        self.next_check=0
        if rate!=16000:
            import av
            import numpy as np
            self.converter=av.AudioResampler(format="flt",layout="mono",rate=16000)
            self.rest=np.empty(0,np.float32)

    def _read(self):
        deadline=time.monotonic()+2
        while True:
            if self.cancel.is_set():
                raise AudioIssue("Stopped.")
            if time.monotonic()>=self.next_check:
                self.next_check=time.monotonic()+.25
                if self.device is not None and default_input()!=self.device:
                    raise AudioIssue(CHANGED)
            available=getattr(self.stream,"read_available",None)
            if not isinstance(available,int) or available>=self.frames:
                break
            if not self.stream.active or time.monotonic()>=deadline:
                raise AudioIssue("Mic stopped returning samples. Reconnect it or select a working default input.")
            self.cancel.wait(.01)
        data,dropped=self.stream.read(self.frames)
        if dropped:
            raise AudioIssue(DROPPED,retry=True)
        return data

    def read(self,n):
        try:
            if self.rate==16000:
                return self._read(),False
            import av
            import numpy as np
            while self.rest.size<n:
                frame=av.AudioFrame.from_ndarray(self._read().T.copy(),format="flt",layout="mono")
                frame.sample_rate=self.rate
                for converted in self.converter.resample(frame):
                    self.rest=np.concatenate((self.rest,converted.to_ndarray().ravel()))
            result,self.rest=self.rest[:n],self.rest[n:]
            return result[:,None],False
        except AudioIssue:
            raise
        except Exception as error:
            raise explain(error,"input") from error


@contextmanager
def input_stream(cancel,*,expected=None):
    """Never change physical inputs as a retry. Try alternate rates on the same default."""
    import sounddevice as sd
    if cancel.is_set():
        raise AudioIssue("Stopped.")
    if blocked():
        raise AudioIssue(PERMISSION)
    device=default_input()
    if expected is not None and expected!=device:
        raise AudioIssue(CHANGED)
    params=dict(channels=1,dtype="float32")
    # Microsoft's mapper tracks the Windows preference at open time. Don't
    # pin a stale PortAudio array index or guess a different physical mic.
    if os.name=="nt":
        try:
            info=sd.query_devices(0,"input")
            if info["name"]=="Microsoft Sound Mapper - Input":
                params["device"]=0
        except (ValueError,sd.PortAudioError):
            pass
    with ExitStack() as stack:
        for rate in (16000,48000,44100):
            try:
                if cancel.is_set():
                    raise AudioIssue("Stopped.")
                stream=stack.enter_context(sd.InputStream(samplerate=rate,blocksize=rate//20,**params))
                break
            except sd.PortAudioError as error:
                if -9997 not in error.args or rate==44100:
                    raise explain(error,"input") from error
            except AudioIssue:
                raise
            except Exception as error:
                raise explain(error,"input") from error
        yield Blocks(stream,rate,cancel,device)
