"""Reviewed Notepad drafts from a saved note or a rechecked document result."""
from contextlib import ExitStack
import base64
import ctypes as c
from ctypes import wintypes as w
from dataclasses import dataclass
from pathlib import Path
import re
import subprocess

from app_registry import APPS
from command_language import request
from document_read import Evidence
from editor import verify_result
from navigation import Desktop
from new_note import Note, prepare
from task_run import Limit
from web_plan import AssistantError


@dataclass(frozen=True)
class Draft:
    source: Note
    addition: str

    @property
    def body(self):
        return self.source.body+"\n"+self.addition

    def review(self):
        return ("New unsaved Notepad copy of the last saved version of "+self.source.name+
                ". Original unchanged. Add one line and verify:\n"+self.body)


@dataclass(frozen=True)
class Excerpt:
    evidence: Evidence

    @property
    def body(self):
        return self.evidence.body

    def review(self):
        return ("Recheck "+str(self.evidence.source.path)+
                "\nCopy this result to a fresh, unsaved Notepad document. Original unchanged.\n"+self.body)


def parse_draft(goal,last,evidence=None):
    if re.fullmatch(r"(?i)(?:put|copy|write|open|show) (?:that|it|this|the result|the summary|the excerpt) "
                    r"(?:in|to|into) (?:a new )?note ?pad[.!?]?",request(goal)):
        if not evidence:
            raise AssistantError("Read a document in this session first.")
        job=Excerpt(evidence)
        validate(job)
        return job
    m=re.fullmatch(r'(?i)(?:please )?(?:append|add) (.{1,180}?) (?:to|at the end of) '
                   r'(?:(?:my|the) )?(?:last |last saved |previous )?note in notepad[.!?]?',goal)
    if not m:
        return None
    if not last:
        raise AssistantError("Create a Stark note in this session first.")
    addition=m[1]
    if re.fullmatch(r'"[^"]+"',addition):
        addition=addition[1:-1]
    elif '"' in addition:
        raise AssistantError("Use one complete quoted line.")
    draft=Draft(last,addition)
    validate(draft)
    return draft


def validate(draft):
    if isinstance(draft,Excerpt):
        if not draft.body.isascii() or not draft.body.startswith("Source "):
            raise AssistantError("Notepad requires a short ASCII excerpt. Try saving as a new text file.")
        prepare("excerpt.txt",draft.body)
        return
    if ("append copy" not in APPS["notepad"].reviewed or
            prepare(draft.source.name,draft.source.body)!=draft.source or
            not draft.body.isascii() or not draft.addition.strip() or
            not draft.addition.isprintable() or len(draft.addition)>180):
        raise AssistantError("Use a short, non-sensitive ASCII line and note.")
    prepare(draft.source.name,draft.body)


class EditControl:
    """Cross-check native selection and UIA text before each control action."""
    def __init__(self):
        self.path=Path(__file__).resolve().parent/"build"/"DraftUI.exe"
        if not self.path.is_file() or self.path.resolve()!=self.path:
            raise AssistantError("Draft verifier missing. Run build-draft.cmd before starting Stark.")
        self.identity=self.proof()

    def proof(self):
        s=self.path.stat()
        return s.st_ino,s.st_size,s.st_mtime_ns

    def verify(self,target,editor,timer):
        timer.check()
        if self.identity!=self.proof():
            raise AssistantError("Draft verifier changed.")
        command=[str(self.path),str(target.handle),str(editor.handle),str(target.pid)]
        result=subprocess.run(command,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW,
                              timeout=4,check=False)
        timer.check()
        expected=b"READ "+base64.b64encode(editor.text.encode("utf8"))
        if result.returncode or result.stdout.rstrip(b"\r\n")!=expected:
            raise AssistantError("Editor identity, focus or UI Automation text changed.")

    def insert(self,desktop,target,before,text,timer):
        payload=c.create_unicode_buffer(text.replace("\n","\r\n"))
        result=c.c_size_t()
        if desktop.read(target)!=before or before.start!=before.end or before.end!=len(before.text):
            raise AssistantError("Caret or draft changed.")
        pid=w.DWORD()
        api=desktop.api
        api.GetLastActivePopup.restype=w.HWND
        if (not api.GetWindowThreadProcessId(w.HWND(before.handle),c.byref(pid))
                or pid.value!=target.pid or api.GetLastActivePopup(w.HWND(target.handle))!=target.handle
                or not api.IsChild(w.HWND(target.handle),w.HWND(before.handle))
                or desktop.foreground()!=target.handle):
            raise AssistantError("Editor ownership or focus changed.")
        timer.check()
        if not desktop.api.SendMessageTimeoutW(w.HWND(before.handle),0xC2,1,payload,2,400,c.byref(result)):
            raise AssistantError("Editor response uncertain. No automatic retry.")


def run(draft,stop,progress,desktop=None,control=None):
    validate(draft)
    timer=Limit(stop)
    timer.check()
    with ExitStack() as hold:
        if isinstance(draft,Excerpt):
            draft.evidence.verify(timer,hold)
            parts=((draft.body,"Copying the reviewed excerpt"),)
        else:
            parts=((draft.source.body,"Copying the reviewed note"),("\n"+draft.addition,"Appending the reviewed line"))
        return write_parts(parts,timer,progress,desktop,control)


def write_parts(parts,timer,progress,desktop,control):
    control=control or EditControl()
    desktop=desktop or Desktop()
    desktop.disposable=True
    proof=desktop.resolve("notepad")
    progress("Opening a fresh disposable Notepad document")
    timer.check()
    desktop.launch("notepad",proof,timer)
    target=desktop.wait_for("notepad",timer)
    if (target.title!="notepad" or target.pid<=0 or not target.handle or
            target.document!=desktop.document or
            not re.fullmatch(r"Stark-blank-[A-Za-z0-9_-]+\.txt",target.document)):
        raise AssistantError("Unverified disposable document.")
    def read():
        timer.check()
        if desktop.foreground()!=target.handle or not desktop.same_window(target):
            raise AssistantError("Notepad target changed.")
        return desktop.read(target)
    current=read()
    if current.text or current.start or current.end or not current.handle:
        raise AssistantError("Fresh empty editor required.")
    control.verify(target,current,timer)
    for text,label in parts:
        progress(label)
        expected=current.after({"type":"text","text":text})
        if read()!=current or desktop.resolve("notepad")!=proof:
            raise AssistantError("Editor state changed.")
        timer.check()
        control.insert(desktop,target,current,text,timer)
        verify_result(read,expected,timer)
        control.verify(target,expected,timer)
        if read()!=expected:
            raise AssistantError("Draft changed during verification.")
        current=expected
    timer.check()
    return current.text
