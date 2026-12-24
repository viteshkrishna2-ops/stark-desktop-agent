"""Development bridge only. Never discovers a target or changes focus."""
from pathlib import Path
import re
import subprocess
import time
from calculator_controls import ALLOWED, State
from local_assistant import AssistantError


class NativeCalculator:
    def __init__(self,target,stop):
        if target.title!="calculator" or min(target.pid,target.handle)<=0:
            raise AssistantError("Expected a pinned Calculator window.")
        self.target,self.stop = target,stop

    def call(self,*args):
        target = self.target
        path = Path(__file__).resolve().parent/"build"/"CalcUI.exe"
        if self.stop.is_set() or not path.is_file():
            raise AssistantError("Stopped or missing local Calculator helper.")
        cmd = [str(path),str(target.handle),str(target.pid),str(target.hosted_pid or target.pid),*args]
        with subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW) as proc:
            deadline = time.monotonic()+3
            while proc.poll() is None:
                if self.stop.wait(.02) or time.monotonic()>=deadline:
                    proc.kill()
                    raise AssistantError("Calculator request interrupted. Do not replay.")
            if proc.returncode or self.stop.is_set():
                raise AssistantError("Calculator state unverified. Inspect before retrying.")
            return proc.stdout.read(512).decode("ascii").strip()

    def observe(self,target):
        if target!=self.target:
            raise AssistantError("Wrong Calculator target.")
        raw = self.call()
        if not re.fullmatch(r"[0-9.-]{3,200}\|-?\d{1,6}\|[0-9+*=-]{0,8}\|(start|entry|operator|result)",raw):
            raise AssistantError("Unrecognized Calculator observation.")
        generation,display,expression,phase = raw.split("|")
        return State(target,generation,tuple(sorted(ALLOWED)),display,expression,phase,True,True,False)

    def invoke(self,expected,control,stop):
        if (stop is not self.stop or stop.is_set() or control not in ALLOWED
                or self.observe(expected.target)!=expected):
            raise AssistantError("Stale or unauthorized Calculator control.")
        stamp = "|".join((expected.generation,expected.display,expected.expression,expected.phase))
        if self.call(control,stamp)!="sent":
            raise AssistantError("Calculator invocation uncertain.")
