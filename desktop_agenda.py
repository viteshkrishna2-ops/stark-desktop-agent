"""Opt-in proposals. Only trusted adapters consume reviewed steps."""
from dataclasses import dataclass
from typing import Protocol
from threading import Lock
from types import SimpleNamespace
import http.client
from local_assistant import final_content
from model_profile import chat
from runtime import check_model
import json
import re
from task_run import Limit, eligible
from web_plan import AssistantError, SENSITIVE, INJECTION, MODEL
from calculator_controls import arithmetic


def require(ok):
    if not ok:
        raise AssistantError("Unsupported or changed desktop scope. Review a fresh task.")


@dataclass(frozen=True)
class Action:
    app: str
    verb: str
    argument: str = ""

    @property
    def label(self):
        return f"{self.verb} {self.app}" + (f" [{self.argument}]" if self.argument else "")


class Adapter(Protocol):
    def supports(self, action): ...
    def proof(self, app): ...
    def observe(self): ...
    def perform(self, action, proof, timer) -> str:
        """Verify the postcondition or raise. Return only a safe result label."""
        ...


from app_registry import APPS, WINDOW
REGISTRY = tuple((key,spec.actions) for key,spec in APPS.items())


def menu(goal, registry):
    require(isinstance(goal,str) and 0 < len(goal) <= 320 and goal.isascii()
            and goal.isprintable() and not SENSITIVE.search(goal) and not INJECTION.search(goal))
    require(not re.search(r"(?i)https?|www\.|[/\\:;\x60$<>|&]|\b(?:shell|cmd|powershell|execute|"
                          r"run|post|upload|message|share|erase|remove|private|confidential|medical|"
                          r"password|key|auth|don't|never|not|without)\b",goal))
    literal = re.findall(r'"([^"]+)"',goal)
    require(goal.count('"') == 2*len(literal) and len(literal)<=1)
    body = re.sub(r'"[^"]+"',"",goal.lower())
    expressions = re.findall(r"\b[1-9]\d{0,2}\s*(?:plus|minus|times|into|multiplied by|[+*-])\s*[1-9]\d{0,2}\b",body)
    require(len(expressions)<=1)
    if literal:
        task = 'Open Notepad and type "' + literal[0] + '"'
        require(eligible(SimpleNamespace(task=task, urls=(), windows=())))
    if expressions:
        require(arithmetic("calculate "+expressions[0]))
    cues = {
        "focus": r"focus|return|back|front|switch|foreground",
        "maximize": r"maximi[sz]ed?|expand|whole screen|full screen|largest|bigger",
        "minimize": r"minimi[sz]ed?|hide|taskbar|out of the way",
        "restore": r"restore|normal|previous size|bring back",
    }
    choices = []
    for app, verbs in registry:
        if not re.search(r"\b"+re.escape(app)+r"\b",body):
            continue
        for verb in verbs:
            if verb in cues and not re.search(r"\b(?:"+cues[verb]+r")\b",body):
                continue
            if verb in WINDOW:
                choices.append(Action(app,verb))
            elif verb=="write blank" and app in APPS and verb in APPS[app].actions and literal:
                choices.append(Action(app,verb,literal[0]))
            elif verb=="calculate" and app in APPS and verb in APPS[app].actions and expressions:
                choices.append(Action(app,verb,expressions[0]))
    require(choices and sum(bool(c.argument) for c in choices)==len(literal)+len(expressions))
    return tuple(choices)


def ollama(goal, labels, port=11434):
    # Present dependent actions as indivisible choices to the local model.
    bundles = [[i] for i,label in enumerate(labels)
               if not label.startswith(("write blank ","calculate "))]
    for i,label in enumerate(labels):
        if label.startswith(("write blank ","calculate ")):
            app = label.split(" [",1)[0].split()[-1]
            launch = labels.index("launch "+app)
            next(b for b in bundles if b[0]==launch).append(i)
    options = [" then ".join(labels[i] for i in b) for b in bundles]
    selected = _select(goal,options,port)
    require(type(selected) is list and len(selected)<=8 and
            all(type(i) is int and 0<=i<len(bundles) for i in selected))
    return [index for i in selected for index in bundles[i]]


def _select(goal, labels, port):
    schema = {"type":"array","maxItems":8,"items":{"type":"integer","enum":list(range(len(labels)))}}
    payload = {"model":MODEL,"stream":False,"format":schema,
               "options":{"temperature":0,"num_predict":96},
               "messages":[{"role":"system","content":
                   "Select ordered action indices for this request. Each app requires launch first. "
                   "Each numbered option is a complete operation. Include all requested window changes. "
                   "No repeats. Return [] if unsupported or ambiguous."},
                   {"role":"user","content":json.dumps([goal,dict(enumerate(labels))])}]}
    # Avoid reloading the voice model for a short plan. Keep full context for larger menus.
    if len(payload["messages"][1]["content"]) <= 1200:
        payload["options"]["num_ctx"] = 2048
    check_model(f"http://127.0.0.1:{port}",MODEL)
    conn = http.client.HTTPConnection("127.0.0.1",port,timeout=30)
    try:
        conn.request("POST","/api/chat",json.dumps(chat(payload)),{"Content-Type":"application/json"})
        response = conn.getresponse()
        require(response.status==200)
        raw = response.read(32769)
        require(len(raw)<=32768)
        data = json.loads(raw)
        require(data.get("done") is True and not data["message"].get("tool_calls"))
        return json.loads(final_content(data))
    finally:
        conn.close()


@dataclass(frozen=True)
class Preview:
    goal: str
    steps: tuple


@dataclass(frozen=True)
class Report:
    verified: tuple
    total: int
    status: str


class Review:
    def __init__(self, goal, adapter: Adapter, stop, planner=ollama, registry=REGISTRY):
        self._lock = Lock()
        self._used = False
        self._adapter = adapter
        self._timer = Limit(stop)
        self._timer.check()
        choices = menu(goal,registry)
        require(all(adapter.supports(c) for c in choices))
        self._proofs = {c.app:adapter.proof(c.app) for c in choices if c.verb=="launch"}
        require(self._proofs and all(self._proofs.values()) and not adapter.observe())
        self._timer.check()
        indices = planner(goal,tuple(c.label for c in choices))
        self._timer.check()
        require(type(indices) is list and 1<=len(indices)<=8
                and all(type(i) is int and 0<=i<len(choices) for i in indices)
                and len(set(indices))==len(indices))
        steps = tuple(choices[i] for i in indices)
        launched = set()
        for i,c in enumerate(steps):
            if c.verb=="launch":
                require(c.app not in launched)
                launched.add(c.app)
            else:
                require(c.app in launched)
            if c.argument:
                require(i and steps[i-1]==Action(c.app,"launch"))
        require(launched==set(self._proofs) and all(c in steps for c in choices if c.argument))
        self._preview = Preview(goal,steps)

    @property
    def preview(self):
        return self._preview

    def run(self, reviewed, approved, progress):
        with self._lock:
            require(not self._used)
            self._used = True
        steps = self._preview.steps
        if reviewed is not self._preview or approved is not True:
            return Report((),len(steps),"declined")
        verified = []
        previous = ()
        adapter = self._adapter
        timer = self._timer
        try:
            for action in steps:
                timer.check()
                progress(len(verified),len(steps),action.label)
                timer.check()
                require(adapter.supports(action) and adapter.observe()==previous)
                proof = self._proofs[action.app]
                require(adapter.proof(action.app)==proof)
                timer.check()
                result = adapter.perform(action,proof,timer)
                timer.check()
                previous = adapter.observe()
                require(previous and previous==adapter.observe() and result)
                verified.append(result)
            timer.check()
            return Report(tuple(verified),len(steps),"reviewed steps verified")
        except Exception:
            return Report(tuple(verified),len(steps),"stopped or unverified; inspect before retry")
