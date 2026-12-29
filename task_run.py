"""One launcher's bounded Run. No external requests, arbitrary executables or existing document input."""
import re
import time

from local_assistant import AssistantError
from navigation import Desktop
from web_plan import SENSITIVE, INJECTION
from window_tasks import Run, scope
from workflow import parse, Workflow
from calculator_controls import Calculation, arithmetic
from native_calculator import NativeCalculator
from pathlib import Path


class Limit:
    def __init__(self,stop):
        self.stop = stop
        self.expires = time.monotonic()+90

    def is_set(self):
        return self.stop.is_set() or time.monotonic() >= self.expires

    def wait(self,seconds):
        return self.stop.wait(min(seconds,max(0,self.expires-time.monotonic()))) or self.is_set()

    def check(self):
        if self.is_set():
            raise AssistantError("Stopped or expired. Earlier actions remain.")


def eligible(proposal):
    if proposal.urls or SENSITIVE.search(proposal.task) or INJECTION.search(proposal.task):
        return False
    if getattr(proposal,"calculation",()):
        return proposal.calculation == arithmetic(proposal.task) and not proposal.windows
    if proposal.windows:
        return proposal.windows==scope(proposal.task)
    steps = parse(proposal.task)
    apps = [step.value for step in steps if step.kind=="launch"]
    if not 1<=len(steps)<=3 or len(set(apps))!=len(apps):
        return False
    for index,step in enumerate(steps):
        if step.kind=="launch" and step.value in ("notepad","calculator"):
            continue
        if (step.kind=="text" and index and steps[index-1].kind=="launch"
                and steps[index-1].value=="notepad" and '"'+step.value+'"' in proposal.task
                and re.fullmatch(r"[a-zA-Z][a-zA-Z0-9 .,!?'-]{0,79}",step.value)
                and not re.search(r"(?i)\b(?:private|medical|confidential|key|code|url|auth)\b",step.value)
                and len(re.findall(r"\d",step.value))<=4):
            continue
        return False
    return True


def spoken(text,plan_type):
    # Called only after explicit one-session spoken execution consent.
    text = " ".join(text.lower().split()).rstrip(".!?")
    if text in ("cancel","stop","stark stop","stark cancel"):
        return None
    calc = arithmetic(text)
    if calc:
        return plan_type(text,calculation=calc)
    direct = re.fullmatch(
        r"(?:(?:please|can you|could you|would you) )?(?:open|launch|start|bring up) "
        r"(?:the )?(calculator|character map|note ?pad)(?: app)?(?:,? please)?",text)
    if direct:
        task = "open "+direct[1].replace("note pad","notepad")
        return plan_type(task,windows=scope(task))
    match = re.fullmatch(r"stark[, ]+run[, ]+([a-z ,]+?)[, ]+confirm",text)
    if not match:
        raise AssistantError("No action taken. Try 'Open Calculator' or edit the transcript and press Plan.")
    task = match[1]
    windows = scope(task)
    from app_registry import APPS
    if any(not APPS[m.app].voice_auto for m in windows):
        raise AssistantError("Review this app before running.")
    if not windows and not re.fullmatch(
            r"(?:open|launch|start) (?:notepad|calculator)(?: then (?:open|launch|start) (?:notepad|calculator))?",task):
        raise AssistantError("Voice Run accepts only launches and window management.")
    proposal = plan_type(task,windows=windows)
    if not eligible(proposal):
        raise AssistantError("Review this task manually.")
    return proposal


def run_task(proposal,stop,progress,desktop=None,planner=None,calculator_adapter=None):
    timer = Limit(stop)
    timer.check()
    if not eligible(proposal):
        raise AssistantError("Outside Run scope. Review each action.")
    if getattr(proposal,"calculation",()):
        helper = Path(__file__).resolve().parent / "build" / "CalcUI.exe"
        if calculator_adapter is None and not helper.is_file():
            raise AssistantError("Native Calculator helper unavailable. Nothing launched.")
        d = desktop or Desktop()
        proof = d.resolve("calculator")
        timer.check()
        if d.resolve("calculator") != proof:
            raise AssistantError("Calculator launch identity changed.")
        # The hosted app, not just ApplicationFrameHost, must be newly born.
        birth = time.time_ns()//100 + 621355968000000000
        d.launch("calculator",proof,timer)
        target = d.wait_for("calculator",timer)
        timer.check()
        if not d.same_window(target) or d.foreground()!=target.handle:
            raise AssistantError("Calculator window unverified.")
        if calculator_adapter is None:
            # Let the new app finish initializing. Never refocus after drift.
            if timer.wait(.8) or d.foreground()!=target.handle or not d.same_window(target):
                raise AssistantError("New Calculator lost focus. No controls invoked.")
        adapter = (calculator_adapter or NativeCalculator)(target,timer)
        job = Calculation(proposal.task,target,adapter,timer)
        if calculator_adapter is None:
            fresh_calculator(job.initial.generation,birth)
        # The exact operator is already determined from the reviewed literal
        # expression; no local model round-trip is needed for this decision.
        result = job.run(True, lambda i,n,b: progress(f"{i}/{n} verified. Next: {b}"),
                         planner=lambda g,v,choices,*_:choices[0])
        timer.check()
        return f"Calculator result verified: {result}"
    if proposal.windows:
        run = Run(proposal.task,timer,desktop,**({"planner":planner} if planner else {}))
        d = run.desktop
        steps = proposal.windows
        proofs = {m.app:d.resolve(m.app) for m in steps if m.verb=="launch"}
        last = ()
        for i in range(len(steps)):
            timer.check()
            if run.moves!=steps or run.observe()!=last:
                raise AssistantError("Window scope changed. Review again.")
            label = run.plan()
            if not run.review or run.review[1]!=last:
                raise AssistantError("Unexpected window plan.")
            move = run.review[0]
            if move not in steps or move in run.done or d.resolve(move.app)!=proofs[move.app]:
                raise AssistantError("App or action changed.")
            progress(f"{i}/{len(steps)} verified. Next: {label}")
            if timer.wait(.35):
                timer.check()
            run.approve()
            last = run.observe()
            if len(run.done)!=i+1:
                raise AssistantError("Window progress unconfirmed.")
    else:
        d = desktop or Desktop()
        d.disposable = True
        flow = Workflow(proposal.task)
        steps = flow.steps
        proofs = {m.value:d.resolve(m.value) for m in steps if m.kind=="launch"}
        flow.prepare(d,timer)
        for i,step in enumerate(steps):
            timer.check()
            if flow.index!=i or flow.current!=step or not flow.review:
                raise AssistantError("Plan changed.")
            if step.kind=="launch" and flow.review[1]!=proofs[step.value]:
                raise AssistantError("Launch identity changed.")
            if step.kind=="text" and (not flow.window.document or flow.window.document!=d.document
                    or not re.fullmatch(r"Stark-blank-[A-Za-z0-9_-]+\.txt",d.document)
                    or flow.editor.text or flow.editor.start or flow.editor.end):
                raise AssistantError("New blank document required.")
            progress(f"{i}/{len(steps)} verified. Next: {step.label()}")
            if timer.wait(.35):
                timer.check()
            start = time.monotonic()
            flow.approve(d,timer,False)
            timer.check()
            if (not d.same_window(flow.window) or d.foreground()!=flow.window.handle):
                raise AssistantError("Target no longer foreground. Inspect the last action.")
            if step.kind=="text" and d.read(flow.window)!=flow.editor:
                raise AssistantError("Final text or caret changed.")
            progress(f"{i+1}/{len(steps)} verified {step.kind} in {time.monotonic()-start:.3f}s")
            if flow.index!=i+1:
                raise AssistantError("Progress unconfirmed.")
    timer.check()
    return f"{len(steps)}/{len(steps)} verified. No further actions."

def fresh_calculator(generation,birth):
    # CalcUI emits UTC DateTime ticks for both owner and hosted process.
    match = re.fullmatch(r"[0-9]+-([0-9]+)-[0-9.-]+",generation)
    if not match or int(match[1]) < birth:
        raise AssistantError("Calculator process was reused. No controls invoked.")
