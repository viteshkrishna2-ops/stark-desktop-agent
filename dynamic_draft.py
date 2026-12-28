"""Offline-only dynamic detail and draft capability. No submit primitive."""
from dataclasses import dataclass
from threading import Lock
from time import monotonic
from typing import Protocol
import re
from web_plan import SENSITIVE, INJECTION, AssistantError


def check(condition):
    if not condition:
        raise AssistantError("Unverified dynamic page. Inspect before retry.")


@dataclass(frozen=True)
class Scope:
    url: str
    item: str
    key: str
    draft: str

    def validate(self):
        check(re.fullmatch(r"https://[a-z0-9-]+\.invalid/[a-z0-9-]*/?",self.url))
        check(re.fullmatch(r"[a-z][a-z0-9-]{0,31}",self.key))
        for text,limit in ((self.item,60),(self.draft,160)):
            check(0<len(text)<=limit and text==text.strip() and
                  re.fullmatch(r"[A-Za-z][A-Za-z0-9 .,'!?-]*",text)
                  and not SENSITIVE.search(text) and not INJECTION.search(text))


@dataclass(frozen=True)
class Control:
    token: int
    role: str
    name: str
    key: str = ""
    value: str = ""


@dataclass(frozen=True)
class View:
    url: str
    document: str
    revision: int
    controls: tuple

    def one(self,role,name,key="",value=""):
        matches = [c for c in self.controls if c.role==role and c.name==name]
        check(len(matches)==1 and matches[0].key==key and matches[0].value==value)
        return matches[0]


class Port(Protocol):
    def observe(self) -> View: ...
    def apply(self, expected: View, target: Control, action: str, value: str): ...
    # Compare expected document, revision and node identity inside the same
    # browser transaction as mutation. Never re-resolve a changed locator.


@dataclass(frozen=True)
class Outcome:
    verified: tuple
    status: str


class DraftReview:
    def __init__(self,scope,port: Port,stop):
        scope.validate()
        self._scope,self._port,self._stop = scope,port,stop
        self._lock = Lock()
        self._used = False
        self._until = monotonic()+30
        self._start = self.read()
        self.home(self._start,"")
        check(len(self._start.controls)==1)

    @property
    def scope(self):
        return self._scope

    def guard(self):
        check(not self._stop.is_set() and monotonic()<self._until)

    def read(self):
        self.guard()
        view = self._port.observe()
        self.guard()
        check(view.url==self.scope.url and view.document and 0<len(view.controls)<=40)
        check(len({c.token for c in view.controls})==len(view.controls))
        return view

    def home(self,v,text):
        return v.one("searchbox","Find items",value=text)

    def detail(self,v,text):
        s = self.scope
        self.home(v,s.item)
        v.one("heading",s.item,s.key)
        check(sum(c.role=="heading" for c in v.controls)==1)
        check(sum(c.role=="textbox" for c in v.controls)==1)
        return v.one("textbox","Local draft",s.key,text)

    def run(self,approved_scope,progress):
        with self._lock:
            check(not self._used)
            self._used = True
        if approved_scope is not self.scope:
            return Outcome((),"declined")
        s = self.scope
        done = []
        v = self._start
        try:
            for action,value in (("search",s.item),("detail",""),("draft",s.draft)):
                progress(action)
                check(self.read()==v)
                if action=="search":
                    node = self.home(v,"")
                elif action=="detail":
                    self.home(v,s.item)
                    node = v.one("button",s.item,s.key)
                else:
                    node = self.detail(v,"")
                self.guard()
                self._port.apply(v,node,action,value)
                end = min(monotonic()+2,self._until)
                while True:
                    after = self.read()
                    check(after.document==v.document and monotonic()<end)
                    if after!=v:
                        break
                    self._stop.wait(.025)
                check(after.revision>v.revision)
                if action=="search":
                    check(self.home(after,s.item).token==node.token)
                    after.one("button",s.item,s.key)
                elif action=="detail":
                    self.detail(after,"")
                else:
                    check(self.detail(after,s.draft).token==node.token)
                check(self.read()==after)
                v = after
                done.append(action)
            self.guard()
            return Outcome(tuple(done),"Offline draft prepared and verified. Unsent.")
        except Exception:
            return Outcome(tuple(done),"Stopped or incomplete. Inspect before retry. No send action.")
