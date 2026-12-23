"""Bounded local workflows. Only the current, displayed step may execute."""
from dataclasses import dataclass
import re

from editor import PendingEdit, verify_result
from local_assistant import AssistantError, validate_action, describe_action
from navigation import switch_title, switch


@dataclass(frozen=True)
class Step:
    kind: str
    value: str

    def action(self):
        if self.kind == "line":
            return {"type":"key", "key":"enter"}
        if self.kind != "text":
            raise AssistantError("Expected an editor step.")
        return validate_action({"type":"text", "text":self.value}, 1, 1)

    def label(self):
        if self.kind in ("launch", "switch"):
            return f"{self.kind.capitalize()} {self.value!r}"
        return "Notepad: " + describe_action(self.action())


def parse(task):
    task = re.sub(r"^please\s+", "", task.strip(), flags=re.I)
    if not re.match(r"(?:open|start|launch|switch)\b", task, re.I):
        return ()
    if len(task) > 1500:
        raise AssistantError("Shorten the workflow.")
    steps = []
    # Quoted literals protect separators such as 'then open'.
    tokens = re.split(r'("[^"]*")', task)
    if any('"' in part for part in tokens[::2]) or "\0" in task:
        raise AssistantError("Close the quotation marks.")
    for i in range(0, len(tokens), 2):
        tokens[i] = re.sub(r',?\s+(?:and then|then|and)\s+(?=(?:open|start|launch|switch|type|write|press)\b)',
                           "\0", tokens[i], flags=re.I)
    for clause in "".join(tokens).split("\0"):
        title = switch_title(clause)
        launch = re.fullmatch(r"(?:open|start|launch) (?:the )?(notepad|calculator)(?: app)?[.]?", clause, re.I)
        text = re.fullmatch(r'(?:type|write):?\s+(?:"([^"]+)"[.]?|([^"]+))', clause, re.I)
        if title:
            steps.append(Step("switch", title))
        elif launch:
            steps.append(Step("launch", launch[1].lower()))
        elif text and steps and steps[-1] == Step("launch", "notepad"):
            body = text[1] or text[2]
            for i, line in enumerate(body.split("\n")):
                if i:
                    steps.append(Step("line", ""))
                if line:
                    step = Step("text", line)
                    step.action()
                    steps.append(step)
        else:
            raise AssistantError('Try Open Notepad and type "hello" then open Calculator.')
    if len(steps) > 16:
        raise AssistantError("Workflow exceeds 16 steps.")
    return tuple(steps)


class Workflow:
    def __init__(self, task):
        self.steps = parse(task)
        if not self.steps:
            raise AssistantError("No workflow.")
        self.index = 0
        self.window = self.editor = self.pending = self.review = None
        self.launched = False

    @property
    def current(self):
        return self.steps[self.index] if self.index < len(self.steps) else None

    def prepare(self, desktop, stop):
        self.review = None
        step = self.current
        if stop.is_set() or not step:
            return
        if step.kind == "launch":
            if self.launched:
                raise AssistantError("Launch already requested. Check the app and start a new task.")
            proof = desktop.resolve(step.value)
        elif step.kind == "switch":
            proof = desktop.find(step.value)
        else:
            observed = desktop.read(self.window)
            if self.pending:
                if self.pending.reconcile(observed, self.window.handle, self.window.pid) == "confirmed":
                    self.editor = observed
                    self.index += 1
                    self.pending = None
                    return self.prepare(desktop, stop)
                self.pending = None
            if self.editor is None:
                if observed.text or observed.start or observed.end:
                    raise AssistantError("Notepad must be blank. Select a blank document and retry.")
                self.editor = observed
            if self.editor != observed:
                raise AssistantError("Text or caret changed. Restore it and retry.")
            proof = observed
        if not stop.is_set():
            self.review = (step, proof)

    def approve(self, desktop, stop, dry_run):
        review, self.review = self.review, None
        if stop.is_set() or not review or review[0] != self.current:
            raise AssistantError("No current review.")
        step, proof = review
        if dry_run:
            return
        if step.kind == "launch":
            if desktop.resolve(step.value) != proof or stop.is_set():
                raise AssistantError("Launch target changed.")
            self.launched = True
            desktop.launch(step.value, proof, stop)
            self.window = desktop.wait_for(step.value, stop)
            self.launched = False
            self.editor = None
        elif step.kind == "switch":
            switch(desktop, proof, stop, False)
            self.window, self.editor = proof, None
        else:
            action = step.action()
            desktop.refocus(self.window, stop)
            if desktop.read(self.window) != proof or stop.is_set():
                raise AssistantError("Editor changed. Inspect and retry.")
            expected = proof.after(action)
            self.pending = PendingEdit(proof, expected, action, self.window.handle, self.window.pid)
            desktop.send(self.window, proof, action, stop)
            verify_result(lambda: desktop.read(self.window), expected, stop)
            self.editor, self.pending = expected, None
        self.index += 1
        self.prepare(desktop, stop)
