"""Development bridge only. Never discovers a target or changes focus."""
from pathlib import Path
import re
import subprocess
import time
from calculator_controls import ALLOWED, State
from local_assistant import AssistantError


def diagnostic(raw):
    """Allow only fixed helper stages; never echo raw window/UI content."""
    stages = {
        "arguments": "Invalid native helper arguments.",
        "foreground": "Calculator is not focused, enabled and unobstructed.",
        "owner": "Calculator window owner changed.",
        "process": "Calculator executable identity could not be verified.",
        "automation-root": "Windows accessibility root unavailable.",
        "modal": "Nested Calculator window detected. Dialog status unknown.",
        "window-query": "Calculator accessibility window query failed. Dialog status unknown.",
        "window-properties": "Window identity metadata unavailable.",
        "window-pattern": "Window pattern query failed.",
        "mode": "Calculator is not in recognized Standard mode.",
        "display-format": "Calculator display format is not supported.",
        "expression-format": "Calculator expression format is not supported.",
        "changed-identity": "Calculator identity changed during observation.",
        "runtime-id": "Calculator accessibility identity unavailable.",
        "stale-control": "Calculator state changed before input.",
        "before-invoke": "Calculator focus changed before input.",
        "invoke": "Calculator button invocation was not confirmed.",
    }
    if raw.startswith("STARK_CALC:"):
        stage=raw[len("STARK_CALC:"):].strip()
        if stage in stages:
            return stages[stage]
        if stage.startswith("control-") and stage[8:] in ALLOWED | {"Header","CalculatorResults","CalculatorExpression"}:
            return "Calculator accessibility control missing or ambiguous: "+stage[8:]+"."
        if stage.startswith("button-") and stage[7:] in ALLOWED:
            return "Calculator button unavailable: "+stage[7:]+"."
    return "Calculator state unverified. Inspect before retrying."


class NativeCalculator:
    # CalcUI.Read checks the whole state stamp inside the same process as Invoke.
    checks_stamp_on_invoke = True

    def __init__(self,target,stop):
        if target.title!="calculator" or min(target.pid,target.handle)<=0:
            raise AssistantError("Expected a pinned Calculator window.")
        self.target,self.stop = target,stop
        self.last=None

    def call(self,*args):
        target = self.target
        path = Path(__file__).resolve().parent/"build"/"CalcUI.exe"
        if self.stop.is_set() or not path.is_file():
            raise AssistantError("Stopped or missing local Calculator helper.")
        cmd = [str(path),str(target.handle),str(target.pid),str(target.hosted_pid or target.pid),*args]
        with subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW) as proc:
            deadline = time.monotonic()+3
            while proc.poll() is None:
                if self.stop.wait(.02) or time.monotonic()>=deadline:
                    proc.kill()
                    raise AssistantError("Calculator request interrupted. Do not replay.")
            if self.stop.is_set():
                raise AssistantError("Calculator request stopped. Inspect before retrying.")
            if proc.returncode:
                raise AssistantError(diagnostic(proc.stderr.read(256).decode("ascii",errors="replace")))
            return proc.stdout.read(512).decode("ascii").strip()

    def observe(self,target):
        self.last=None
        if target!=self.target:
            raise AssistantError("Wrong Calculator target.")
        raw = self.call()
        if not re.fullmatch(r"[0-9.-]{3,200}\|-?\d{1,6}\|[0-9+*=-]{0,8}\|(start|entry|operator|result)",raw):
            raise AssistantError("Unrecognized Calculator observation.")
        generation,display,expression,phase = raw.split("|")
        self.last=State(target,generation,tuple(sorted(ALLOWED)),display,expression,phase,True,True,False)
        return self.last

    def invoke(self,expected,control,stop):
        last,self.last=self.last,None
        if (stop is not self.stop or stop.is_set() or control not in ALLOWED
                or last is None or last!=expected):
            raise AssistantError("Stale or unauthorized Calculator control.")
        stamp = "|".join((expected.generation,expected.display,expected.expression,expected.phase))
        if self.call(control,stamp)!="sent":
            raise AssistantError("Calculator invocation uncertain.")
