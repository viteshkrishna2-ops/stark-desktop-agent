"""Window-only workflows. No keyboard input, screenshots, titles or arbitrary launch paths."""
from ctypes import wintypes as w
from dataclasses import dataclass
import re
import time

from navigation import Desktop
from web_plan import AssistantError, Choice, View, choose

from app_registry import APPS, CHILDREN

APP = "(?:"+"|".join(map(re.escape,APPS))+")"
OPS = {"minimize":"minimized","maximize":"maximized","restore":"normal","focus":"foreground"}


@dataclass(frozen=True)
class Move:
    verb: str
    app: str
    stage: int = 0

    @property
    def label(self):
        return self.verb.capitalize()+" "+self.app.title()


def scope(goal):
    text = goal.lower().strip().rstrip(".!?")
    for name,spec in APPS.items():
        for alias in spec.aliases:
            text = re.sub(r"\b"+re.escape(alias)+r"\b",name,text)
    if not re.search(rf"\b({CHILDREN}|minimize|maximize|restore|focus|bring back)\b",text):
        return ()
    if not re.search(r"\b(open|launch|start|bring up)\b",text):
        raise AssistantError("Start with a launch. Only windows verified in this run can be managed.")
    apps = tuple(dict.fromkeys(re.findall(r"\b"+APP+r"\b",text)))
    if not apps:
        raise AssistantError("Name the windows to open.")
    text = text.replace("bring back","focus").replace("bring up","launch").replace("switch to","focus")
    text = re.sub(r"\b(open|start)\b","launch",text)
    text = re.sub(r"\b(the|app|window|please|first|next|finally|afterwards|to)\b"," ",text)
    text = " ".join(text.split())
    if len(apps)==1:
        text = re.sub(r"\bit\b",apps[0],text)
    # Extract complete operations, accepting only connectors between them.
    pattern = re.compile(r"\b(?:(launch|minimize|maximize|restore|focus) )?("+APP+r")\b")
    offset = 0
    moves = []
    previous = None
    stage = 0
    for match in pattern.finditer(text):
        gap = text[offset:match.start()].strip(" ,")
        if gap not in ("","and","then","and then","before","after"):
            raise AssistantError("Use explicit launch, minimize, maximize, restore or focus requests.")
        verb, name = match.groups()
        if not verb and previous!="launch":
            raise AssistantError("Name each window operation explicitly.")
        previous = verb or "launch"
        if gap == "after":
            if len(moves)!=1 or moves[0].verb!="launch" or previous!="launch":
                raise AssistantError("Use 'then' for longer action sequences.")
            moves[0] = Move("launch",moves[0].app,1)
            moves.insert(0,Move("launch",name,0))
            stage = 1
        else:
            if gap in ("then","and then","before"):
                stage += 1
            moves.append(Move(previous,name,stage))
        offset = match.end()
    if (text[offset:].strip() or not 1<=len(moves)<=7 or len({(m.verb,m.app) for m in moves})!=len(moves)
            or any(not any(m.app==app and m.verb=="launch" for m in moves) for app in apps)):
        raise AssistantError("Launch every named app once. Use at most seven distinct window actions.")
    for move in moves:
        if move.verb not in APPS[move.app].actions:
            raise AssistantError("Unsupported app action.")
        if move.verb!="launch" and not any(m.app==move.app and m.verb=="launch" and m.stage<=move.stage for m in moves):
            raise AssistantError("Launch the app before managing its window.")
    return tuple(moves)


class Native(Desktop):
    disposable = True
    window_only = True

    def state(self,target):
        if not self.same_window(target):
            raise AssistantError("Window identity or availability changed.")
        hwnd = w.HWND(target.handle)
        if self.api.IsIconic(hwnd):
            return "minimized"
        return "maximized" if self.api.IsZoomed(hwnd) else "normal"

    def change(self,target,verb,stop):
        if target.title not in APPS or verb not in OPS or verb not in APPS[target.title].actions:
            raise AssistantError("Unsupported app action.")
        self.state(target)
        if stop.is_set():
            raise AssistantError("Stopped.")
        if verb=="focus":
            self.focus(target.handle)
        else:
            # SW_RESTORE can return a previously maximized window to maximized.
            # SW_SHOWNORMAL requests the reviewed normal state explicitly.
            self.api.ShowWindowAsync(w.HWND(target.handle),{"minimize":6,"restore":1,"maximize":3}[verb])
        deadline = time.monotonic()+2
        while not stop.is_set() and time.monotonic()<deadline:
            actual = self.state(target)
            if verb=="focus":
                if actual!="minimized" and self.foreground()==target.handle:
                    return actual
            elif actual==OPS[verb]:
                return actual
            stop.wait(.05)
        raise AssistantError("Window change unconfirmed. Inspect before retrying.")


class Run:
    def __init__(self,goal,stop,desktop=None,planner=choose,port=11434):
        self.goal,self.stop = goal,stop
        self.desktop = desktop or Native()
        self.moves = scope(goal)
        if not self.moves:
            raise AssistantError("No supported window actions.")
        self.targets = {}
        self.done = []
        self.review = None
        self.failed = False
        self.planner,self.port = planner,port
        self.deadline = time.monotonic()+300

    def guard(self):
        if self.stop.is_set() or self.failed or time.monotonic()>=self.deadline:
            raise AssistantError("Run stopped, uncertain or expired. Start a fresh task.")

    def observe(self):
        self.guard()
        return tuple((app,target,self.desktop.state(target)) for app,target in self.targets.items())

    def plan(self):
        self.review = None
        before = self.observe()
        states = {name:state for name,_,state in before}
        candidates = []
        stage = min((m.stage for m in self.moves if m not in self.done),default=None)
        for move in self.moves:
            if move in self.done or move.stage!=stage:
                continue
            state = states.get(move.app)
            if move.verb=="launch":
                if not state:
                    candidates.append(move)
            elif state and ((move.verb=="focus" and state!="minimized")
                            or (move.verb!="focus" and state!=OPS[move.verb])):
                candidates.append(move)
        if len(self.done)==len(self.moves):
            return "All requested steps verified."
        if not candidates:
            raise AssistantError("No valid next action in the observed state. Review the task.")
        if len(candidates)>1:
            choices = tuple(Choice("window",m.label,i) for i,m in enumerate(candidates))
            view = View("desktop",0,(),"",0,0,str(states),())
            selected = self.planner(self.goal,view,choices+(Choice("blocked","Unsupported"),),
                                    tuple(m.label for m in self.done),self.stop,self.port)
            if selected not in choices:
                raise AssistantError("No supported match. Review the requested order.")
            move = candidates[selected.target]
        else:
            move = candidates[0]
        proof = self.desktop.resolve(move.app) if move.verb=="launch" else self.targets[move.app]
        if self.observe()!=before:
            raise AssistantError("Window state changed during planning. Recheck.")
        self.review = (move,before,proof,time.monotonic()+45)
        detail = str(proof[0]) if move.verb=="launch" else f"PID {proof.pid}, {states[move.app]}"
        return f"{move.label} ({detail})"

    def approve(self):
        ticket,self.review = self.review,None
        if not ticket:
            raise AssistantError("Review a fresh step.")
        move,before,proof,expires = ticket
        if self.observe()!=before or time.monotonic()>=expires:
            raise AssistantError("Review changed or expired. Recheck.")
        if move.verb=="launch" and self.desktop.resolve(move.app)!=proof:
            raise AssistantError("Launcher changed. Recheck.")
        self.guard()
        self.failed = True
        if move.verb=="launch":
            self.desktop.launch(move.app,proof,self.stop)
            target = self.desktop.wait_for(move.app,self.stop)
            if (target.title!=move.app or self.desktop.foreground()!=target.handle
                    or self.desktop.state(target)=="minimized"
                    or (APPS[move.app].strategy=="document" and not target.document)):
                raise AssistantError("Launch result uncertain.")
            self.targets[move.app] = target
        else:
            after = self.desktop.change(proof,move.verb,self.stop)
            if ((move.verb=="focus" and self.desktop.foreground()!=proof.handle)
                    or (move.verb!="focus" and after!=OPS[move.verb])
                    or self.desktop.state(proof)!=after):
                raise AssistantError("Window result changed.")
        self.failed = False
        self.guard()
        self.done.append(move)


class WindowReview:
    def __init__(self,root,goal):
        from tkinter import ttk
        import tkinter as tk
        import threading
        import queue
        self.root = root
        self.stop = threading.Event()
        self.run = Run(goal,self.stop)
        self.events = queue.Queue()
        self.busy = False
        root.title("Stark | Window review")
        card = ttk.Frame(root,padding=16)
        card.pack(fill="both",expand=True)
        ttk.Label(card,text=goal,wraplength=480,font=("Segoe UI",12,"bold")).pack(anchor="w")
        ttk.Label(card,text="Allowed actions only. Review the order. Notepad opens a new blank test file.",
                  wraplength=480).pack(anchor="w",pady=6)
        ttk.Label(card,text=" / ".join(m.label for m in self.run.moves),wraplength=480).pack(anchor="w")
        self.status = tk.StringVar(value="Review the scope, then check the next step.")
        ttk.Label(card,textvariable=self.status,wraplength=480).pack(anchor="w",pady=10)
        self.dry = tk.BooleanVar(value=True)
        self.mode = ttk.Checkbutton(card,text="Plan only",variable=self.dry,command=self.reset)
        self.mode.pack(anchor="w")
        row = ttk.Frame(card)
        row.pack(fill="x",pady=8)
        self.check = ttk.Button(row,text="Check next step",command=lambda:self.work(False))
        self.check.pack(side="left")
        self.approve = ttk.Button(row,text="Approve step",command=lambda:self.work(True),state="disabled")
        self.approve.pack(side="left",padx=8)
        tk.Button(row,text="Stop   Esc",bg="#672f34",fg="white",command=self.cancel).pack(side="right")
        root.bind("<Escape>",lambda _:self.cancel())
        root.protocol("WM_DELETE_WINDOW",self.close)
        root.after(80,self.poll)

    def reset(self):
        self.run.review = None
        self.approve.configure(state="disabled")
        self.status.set("Check the next step again.")

    def cancel(self):
        self.stop.set()
        for control in (self.check,self.approve,self.mode):
            control.configure(state="disabled")
        self.status.set("Stopped. Already completed actions remain.")

    def close(self):
        self.cancel()
        self.root.destroy()

    def work(self,approve):
        import threading
        if self.busy or self.stop.is_set() or (approve and (self.dry.get() or not self.run.review)):
            return
        self.busy = True
        for control in (self.check,self.approve,self.mode):
            control.configure(state="disabled")
        self.status.set("Checking window state...")
        def worker():
            try:
                if approve:
                    self.run.approve()
                result = self.run.plan()
            except Exception as exc:
                self.run.review = None
                result = "Paused. "+str(exc)
            self.events.put(result)
        threading.Thread(target=worker,daemon=True).start()

    def poll(self):
        if self.stop.is_set():
            return
        if not self.events.empty():
            result = self.events.get_nowait()
            self.busy = False
            self.status.set(f"{len(self.run.done)} / {len(self.run.moves)} verified. "+result)
            if not self.run.failed:
                self.check.configure(state="normal")
                self.mode.configure(state="normal")
            ticket = self.run.review
            def enable():
                if (not self.stop.is_set() and ticket and self.run.review is ticket and
                        not self.dry.get() and not self.busy):
                    self.approve.configure(state="normal")
            self.root.after(700,enable)
        self.root.after(80,self.poll)
