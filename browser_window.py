"""An opt-in live browser panel. Tk owns approval. One worker owns the browser."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
import queue
import re
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

from browser_agent import Agent, ReviewChanged, SCOPE_SECONDS, split_goal
from browser_live import Edge, origin
from browser_share import Shared
from site_search import SITES
from web_plan import AssistantError, validate_url


@dataclass(frozen=True)
class BrowserRequest:
    goal: str=""
    url: str=""
    shared: bool=False


def browser_request(text):
    if re.match(r"(?i)^open browser(?:$| (?:and|then) )",text):
        return None  # Preserve the existing offline practice workflow.
    selected=re.fullmatch(r"(?i)(?:use |on |in )(?:the |my )?(?:selected|current|existing|shared) (?:browser )?tab(?:,? (?:and |to )?(.+))?",text)
    if selected:
        return BrowserRequest(selected[1] or "","",True)
    match=re.fullmatch(r"(?i)(?:(?:use|in|open) (?:the )?)?(?:live )?browser(?:[:,]? (.+))?",text)
    if not match:
        return None
    body=match[1] or ""
    address=re.fullmatch(r"(?i)(?:(?:on|open|visit|go to) (?:the )?)?(https://\S+|"+
        "|".join(re.escape(k) for k in sorted(SITES,key=len,reverse=True))+r"|[a-z0-9.-]+\.[a-z]{2,}(?:/[\w./~-]*)?)[,.]?(?: (?:and then |and |then )?(.+))?",body)
    if address:
        raw=address[1].rstrip(",")
        url=SITES.get(raw.lower(),raw)
        if not url.startswith("https://"):
            url="https://"+url
        if "/" not in url[8:]:
            url+="/"
        return BrowserRequest(address[2] or "",validate_url(url))
    return BrowserRequest(body)


class Window:
    def __init__(self,root,request):
        self.root=root
        root.title("Stark   /   Live browser")
        root.attributes("-topmost",True)
        root.resizable(True,True)
        root.configure(bg="#15191e")
        self.agent=self.pool=self.proposal=None
        self.warmup=None
        self.events=queue.Queue()
        self.busy=False
        self.preview_task=None
        self.shared=tk.BooleanVar(value=request.shared)
        self.url=tk.StringVar(value=request.url)
        self.goal=tk.StringVar(value=request.goal)
        self.status=tk.StringVar(value="Start a private Edge session or explicitly share one public tab.")
        self.page=tk.StringVar(value="No page connected")
        self.preview=tk.StringVar(value="Review each action before it runs.")
        self.code=tk.StringVar()
        p=tk.Frame(root,bg="#15191e",padx=16,pady=13)
        p.pack(fill="both",expand=True)
        p.columnconfigure(0,weight=1)
        p.rowconfigure(8,weight=1)
        def row(n):
            frame=tk.Frame(p,bg=p["bg"])
            frame.grid(row=n,column=0,sticky="ew",pady=3)
            return frame
        def label(parent,**kw):
            return tk.Label(parent,font=("Segoe UI",10),bg=p["bg"],fg="#c7d1db",
                            justify="left",anchor="w",wraplength=580,**kw)
        def button(parent,text,cmd,bg="#30373e",fg="#f2f5fa"):
            return tk.Button(parent,text=text,command=cmd,font=("Segoe UI Semibold",10),relief="flat",
                             padx=10,pady=5,bg=bg,fg=fg,bd=0,cursor="hand2")
        def field(parent,var):
            entry=tk.Entry(parent,textvariable=var,bg="#252b32",fg="white",insertbackground="white",
                           font=("Segoe UI",11),bd=0,relief="flat",width=53,disabledbackground="#252b32",
                           disabledforeground="#aab5c0")
            entry.pack(side="left",fill="x",expand=True,ipady=6)
            return entry
        top=row(0)
        tk.Label(top,text="Stark   /   Browser",bg=p["bg"],fg="white",font=("Segoe UI Semibold",14)).pack(side="left")
        button(top,"Stop   Esc",self.stop,"#9c2639").pack(side="right")
        button(top,"New task",self.reset_task).pack(side="right",padx=6)
        mode=row(1)
        self.modes=[]
        for title,value in (("Isolated Edge",False),("Share existing tab",True)):
            radio=tk.Radiobutton(mode,text=title,variable=self.shared,value=value,command=self.mode,
                fg="#e8eef2",bg=p["bg"],font=("Segoe UI",10),selectcolor="#30373e",
                activebackground="#30373e",activeforeground="white")
            radio.pack(side="left")
            self.modes.append(radio)
        self.source=row(2)
        self.address=field(self.source,self.url)
        self.pairing=ttk.Entry(self.source,textvariable=self.code,state="readonly",width=46)
        self.show_path=button(self.source,"Extension folder",self.folder)
        self.hint=label(row(3))
        self.hint.pack(fill="x")
        task=row(4)
        self.entry=field(task,self.goal)
        self.start_btn=button(task,"Connect",self.start)
        self.start_btn.pack(side="right",padx=(6,0))
        self.entry.bind("<Return>",lambda _:self.revise() if self.agent else self.start())
        self.goal.trace_add("write",self.edited)
        self.entry.focus_set()
        label(row(5),textvariable=self.page).pack(fill="x")
        nav=row(6)
        self.tabs=ttk.Combobox(nav,state="disabled",width=46)
        self.tabs.pack(side="left",expand=True,fill="x")
        self.tabs.bind("<<ComboboxSelected>>",self.tab_goal)
        self.refresh=button(nav,"Observe again",self.replan)
        self.refresh.pack(side="right",padx=(6,0))
        label(row(7),text="Observed controls and verified results").pack(fill="x")
        log=row(8)
        log.grid_configure(sticky="nsew")
        self.log=tk.Text(log,height=6,width=68,wrap="word",font=("Segoe UI",10),bg="#20262c",fg="#dbe6ef",
                         padx=10,pady=7,relief="flat",state="disabled")
        bar=ttk.Scrollbar(log,command=self.log.yview)
        bar.pack(side="right",fill="y")
        self.log.configure(yscrollcommand=bar.set)
        self.log.pack(fill="both",expand=True)
        label(row(9),textvariable=self.status).pack(fill="x")
        preview=label(row(10),textvariable=self.preview)
        preview.configure(fg="#8ee8cc",font=("Segoe UI Semibold",10))
        preview.pack(fill="x")
        buttons=row(11)
        self.approve=button(buttons,"Approve step",self.execute,"#8ee8cc","#0e211c")
        self.approve.pack(side="left")
        self.batch=button(buttons,"Approve browsing…",self.browse)
        self.batch.pack(side="left",padx=(6,0))
        self.change=button(buttons,"Review edited task",self.revise)
        self.change.pack(side="left",padx=6)
        self.mode()
        self.buttons()
        root.bind("<Escape>",lambda _:self.stop())
        root.protocol("WM_DELETE_WINDOW",self.close)
        self.timer=root.after(60,self.poll)

    def mode(self):
        if self.shared.get():
            if self.warmup:
                self.warmup.stop()
            self.address.pack_forget()
            self.show_path.pack(side="right",padx=(6,0))
            self.pairing.pack(side="left",fill="x",expand=True,ipady=4)
            self.hint.configure(text="Load the extension folder once with Load unpacked in Edge or Chrome. "
                "Connect, copy the code and click Stark on the tab you choose.")
        else:
            self.show_path.pack_forget()
            self.pairing.pack_forget()
            self.address.pack(side="left",fill="x",expand=True,ipady=6)
            self.hint.configure(text='Enter a public HTTPS page above. Try docs.python.org/3/ with “Open Tutorial in a new tab then scroll down”.')

    def folder(self):
        import os
        path=Path(__file__).resolve().parent/"stark_tab"
        try:
            if path.is_dir() and path.resolve()==path:
                os.startfile(str(path),"explore")
                return
        except OSError:
            pass
        self.status.set("Extension folder unavailable. Check the stark_tab folder beside the launcher.")

    def buttons(self):
        connected=self.agent is not None
        ready=connected and not self.busy
        self.start_btn.configure(state="disabled" if connected else "normal")
        self.address.configure(state="disabled" if connected else "normal")
        for m in self.modes:
            m.configure(state="disabled" if connected else "normal")
        self.change.configure(state="normal" if ready else "disabled")
        self.refresh.configure(state="normal" if ready and self.goal.get()==self.preview_task else "disabled")
        self.entry.configure(state="disabled" if self.busy else "normal")
        self.tabs.configure(state="readonly" if ready and not self.shared.get() else "disabled")
        can_run=(ready and self.proposal and self.proposal.kind!="manual"
                 and self.goal.get()==self.preview_task)
        self.approve.configure(state="normal" if can_run else "disabled")
        self.batch.configure(state="normal" if can_run and self.agent.routine(self.proposal) else "disabled")

    def edited(self,*_):
        if self.agent:
            self.proposal=None
            self.preview.set("Review the edited task. Previous approval discarded.")
            self.buttons()

    def tab_goal(self,event):
        if not self.busy and not self.shared.get() and self.tabs.current()>=0:
            self.goal.set("Switch to tab "+str(self.tabs.current()+1))
            self.revise()

    def start(self):
        if self.agent or self.busy:
            return
        if not self.goal.get().strip():
            self.goal.set("Observe this page")
        goal=self.goal.get()
        shared=self.shared.get()
        try:
            split_goal(goal)
            if shared:
                prompt=("Only share a trusted public HTTPS page. No tab list is requested. "
                        "The extension shares the selected page URL, title, control labels, links and requested matches "
                        "with this local window. Signed-in websites may act as you. Use a public tab only.")
            else:
                url=self.url.get().strip()
                url=url if "://" in url else "https://"+url
                if "/" not in url[8:]:
                    url+="/"
                validate_url(url)
                prompt=("Start fresh Edge at "+url+"? Same-host scripts and GET requests can run. "
                        "Free-form planning can send one clause and observed control labels to local Ollama.")
            token=threading.Event()
            self.connect_token=token
            if not messagebox.askyesno("Connect browser?",prompt+"\n\n"+goal+
                    "\n\nReview a single step or approve routine browsing for this task. Sites can react immediately to clicks or text. Stop ends control, "
                    "but cannot undo a completed action.",parent=self.root,default="no") or token.is_set():
                return
            transport=Shared(token) if shared else Edge(url,token)
            self.agent=Agent(transport,goal)
            if shared:
                self.code.set(transport.code)
                self.pairing.focus_set()
                self.pairing.selection_range(0,"end")
            self.pool=ThreadPoolExecutor(max_workers=1)
            self.work("start")
        except (AssistantError,OSError) as error:
            self.status.set(str(error) if isinstance(error,AssistantError) else "Could not start the local connection.")

    def work(self,method):
        if self.busy or not self.agent:
            return
        agent,step,goal=self.agent,self.proposal,self.goal.get()
        self.busy=True
        self.proposal=None
        self.preview_task=goal
        self.preview.set("Preparing a fresh observation…")
        self.status.set("Copy the one-time code above into Stark on the chosen tab within 90s."
                        if method=="start" and self.shared.get() else "Checking the live page. Stop is available.")
        self.buttons()
        def run():
            started=time.monotonic()
            error=""
            pending=None
            try:
                if method=="start":
                    pending=agent.start()
                elif method=="revise":
                    pending=agent.revise(goal)
                elif method=="batch":
                    def progress(position,label):
                        self.events.put((agent,position,label))
                    pending=agent.run_routine(step,progress)
                else:
                    if method=="execute":
                        agent.execute(step)
                    pending=agent.plan()
            except ReviewChanged:
                pending=agent.ticket[0]
            except AssistantError as exc:
                error=str(exc)
            except Exception:
                error="Browser unavailable or page timed out. Inspect before continuing."
            tabs=()
            try:
                if agent.last:
                    tabs=agent.transport.tabs()
            except Exception:
                error="Tab changed. Stop and reconnect."
            self.events.put((agent,pending,error,tabs,time.monotonic()-started))
        self.pool.submit(run)

    def poll(self):
        while not self.events.empty():
            event=self.events.get_nowait()
            if len(event)==3:
                agent,position,label=event
                if agent is self.agent:
                    self.status.set(f"Approved browsing  ·  step {position} of {len(agent.clauses)}  ·  Stop available")
                    self.preview.set(label)
                continue
            agent,step,error,tabs,elapsed=event
            if agent is not self.agent:
                continue
            self.busy=False
            self.proposal=step if not error else None
            self.code.set("")
            data=agent.last
            if data:
                self.page.set(data["title"]+"  ·  "+data["url"])
                self.tabs.configure(values=[f"{i}  {url}" for i,url in tabs])
                if tabs:
                    self.tabs.current(agent.transport.index-1)
                history=[f"✓ {s:.2f}s  {line}" for line,s in reversed(agent.results)]
                items=[f'{e["kind"]}  ·  {e["label"]}'+("  [manual]" if e["danger"] else "")
                       for e in data["items"]]
                self.log.configure(state="normal")
                self.log.delete("1.0","end")
                self.log.insert("1.0","\n".join(history+items))
                self.log.configure(state="disabled")
            self.status.set(f"{len(agent.results)} verified  ·  {elapsed:.2f}s  ·  "+
                            ("Paused. Edit the task or stop." if error else
                             "Review this step." if step else "Steps verified. Check the result or enter another task."))
            if error:
                self.preview.set(error)
                if not data:
                    self.stop()
                    self.status.set("Connection ended. Check the page and reconnect.")
                    self.preview.set(error)
            elif step:
                self.preview.set(("Local suggestion · " if step.inferred else "")+step.label+
                                 ("\n"+step.dest if step.dest else ""))
            else:
                self.preview.set(agent.results[-1][0] if agent.results else "No pending action.")
            self.buttons()
        if self.agent and time.monotonic()>=self.agent.deadline:
            self.stop()
        self.timer=self.root.after(60,self.poll)

    def execute(self):
        agent,step=self.agent,self.proposal
        if (not agent or not step or self.busy or step.kind=="manual" or self.preview_task!=self.goal.get()):
            return
        if step.kind=="search" and not messagebox.askyesno("Send this public search?",
                "This submits the exact query to the site.\n"+step.dest,parent=self.root,default="no"):
            return
        if self.agent is agent and self.proposal is step:
            self.work("execute")

    def browse(self):
        agent,step=self.agent,self.proposal
        if (not agent or not step or self.busy or self.preview_task!=self.goal.get()
                or not agent.routine(step)):
            return
        scope=("Only read, find text and scroll on this shared tab." if agent.transport.shared else
               "Read, find text, scroll, follow exact named document links and open or switch "
               "this task’s private tabs. Sites can see requests and run scripts.")
        remaining="\n".join(f"{i}. {clause}" for i,clause in enumerate(agent.clauses,1)
                            if i>agent.position)
        if messagebox.askyesno("Approve browsing for this task?",
                origin(agent.transport.start_url)+"\n\n"+scope+"\n\n"+remaining+
                f"\n\nFor up to {SCOPE_SECONDS} seconds. Approval ends on an edit, error, Stop, "
                "completion or any step needing review. Queries, typing, buttons and suggestions "
                "require separate approval.",parent=self.root,default="no"):
            if self.agent is agent and self.proposal is step and self.preview_task==self.goal.get():
                self.work("batch")

    def replan(self):
        if self.goal.get()==self.preview_task:
            self.work("plan")

    def revise(self):
        self.work("revise")

    def stop(self):
        if self.warmup:
            self.warmup.stop()
        if hasattr(self,"connect_token"):
            self.connect_token.set()
        if self.agent:
            self.agent.stop.set()
            self.pool.submit(self.agent.close)
            self.pool.shutdown(wait=False)
        self.agent=self.pool=self.proposal=None
        self.busy=False
        self.code.set("")
        self.tabs.set("")
        self.tabs.configure(values=())
        self.page.set("No page connected")
        self.log.configure(state="normal")
        self.log.delete("1.0","end")
        self.log.configure(state="disabled")
        self.preview.set("Check any operation already in progress.")
        self.status.set("Stopped. Private Edge closes. A shared tab stays open.")
        self.buttons()

    def reset_task(self):
        self.stop()
        self.new_task()

    def close(self):
        self.stop()
        self.root.after_cancel(self.timer)
        self.root.destroy()
