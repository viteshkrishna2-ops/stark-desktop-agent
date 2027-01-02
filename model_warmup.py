"""Optional, bounded preparation of the already-installed local browser planner."""
import http.client
import json
import os
from pathlib import Path
import tempfile
import threading
import time

import psutil

from runtime import check_model
from model_profile import chat
from web_plan import AssistantError, ENDPOINT, MODEL

MIB=1024**2
RESERVE=1024*MIB
KEEP_ALIVE="3m"
_gate=threading.Lock()


def preference():
    folder=os.environ.get("LOCALAPPDATA")
    return Path(folder)/"Stark"/"browser-warmup.txt" if folder else None


def enabled(path):
    if path is None:
        return False
    try:
        with path.open("rb") as source:
            return source.read(4)==b"on\n"
    except OSError:
        return False


def save(path,on):
    if path is None:
        raise OSError("No settings directory")
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as out:
        temp=Path(out.name)
        out.write(b"on\n" if on else b"off\n")
    try:
        os.replace(temp,path)
    finally:
        temp.unlink(missing_ok=True)


def local_json(path,stop,body=None):
    """Only the fixed loopback service. No redirection, proxy or model download."""
    conn=http.client.HTTPConnection("127.0.0.1",11434,timeout=45 if body else 3)
    try:
        if stop.is_set():
            raise InterruptedError()
        if body:
            conn.request("POST",path,json.dumps(body),{"Content-Type":"application/json"})
        else:
            conn.request("GET",path)
        response=conn.getresponse()
        raw=response.read(1048577)
        if response.status!=200 or len(raw)>1048576:
            raise AssistantError("Unexpected Ollama response.")
        return json.loads(raw)
    finally:
        conn.close()


def headroom(size,stop):
    if type(size)!=int or size<=0:
        return "unknown model size"
    battery=psutil.sensors_battery()
    if battery is not None and battery.power_plugged is not True:
        return "on battery"
    if psutil.virtual_memory().available<size+RESERVE:
        return "low available memory"
    if stop.is_set() or psutil.cpu_percent(interval=.5)>=50:
        return "busy CPU"
    # Recheck after sampling. Available memory can drop during startup.
    if psutil.virtual_memory().available<size+RESERVE:
        return "low available memory"
    return ""


def prepare(stop,notify):
    """One attempt. Do not displace another model or refresh an existing lease."""
    if not _gate.acquire(blocking=False):
        return "already preparing"
    try:
        if stop.is_set():
            return "stopped"
        size=check_model(ENDPOINT,MODEL)
        resident=local_json("/api/ps",stop)["models"]
        if not isinstance(resident,list):
            return "unknown model state"
        if any(m["name"]==MODEL for m in resident):
            return "already loaded"
        if resident:
            return "another model is active"
        reason=headroom(size,stop)
        if reason:
            return reason
        if local_json("/api/ps",stop)["models"]:
            return "model state changed"
        notify("loading locally")
        start=time.monotonic()
        result=local_json("/api/chat",stop,chat({"model":MODEL,"messages":[],"stream":False,
                                               "keep_alive":KEEP_ALIVE}))
        if (result.get("done") is not True or
                not any(m["name"]==MODEL for m in local_json("/api/ps",stop)["models"])):
            return "load unconfirmed"
        return f"loaded in {time.monotonic()-start:.1f}s"
    except (OSError,AssistantError,KeyError,TypeError,ValueError,AttributeError,
            psutil.Error,http.client.HTTPException):
        return "local service or model unavailable"
    finally:
        _gate.release()


class Warmup:
    """Worker writes only a status string. All Tk access stays on the main thread."""
    def __init__(self,path=None):
        self.path=preference() if path is None else path
        self.on=enabled(self.path)
        self.status="idle" if self.on else ""
        self.cancel=threading.Event()
        self.thread=None

    def configure(self,on):
        self.stop()
        try:
            save(self.path,on)
        except OSError:
            self.status="could not save setting"
            return
        self.on=on
        self.status=""
        if on:
            self.start()

    def start(self,delay=0):
        if not self.on or (self.thread and self.thread.is_alive() and not self.cancel.is_set()):
            return
        self.cancel=token=threading.Event()
        self.status="checking resources"
        def report(message):
            if token is self.cancel and not token.is_set():
                self.status=message
        def work():
            if token.wait(delay):
                return
            state=prepare(token,report)
            report(state)
        self.thread=threading.Thread(target=work,name="Stark local model warm-up",daemon=True)
        self.thread.start()

    def stop(self):
        self.cancel.set()
        if self.on:
            self.status="stopped"
