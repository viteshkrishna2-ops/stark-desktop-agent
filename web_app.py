"""Stark Web. Tk owns consent and cancellation. One worker owns each browser."""
from concurrent.futures import ThreadPoolExecutor
import queue
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from benchmark_web import PAGES, ROOT
from runtime import start_server
from note_transfer import TransferGrant
from web_session import Session, ScrollGrant, LookupGrant, ReadGoalGrant
from web_plan import AssistantError, LIMIT, requested_phrase


class Window:
    def __init__(self, root):
        self.root = root
        self.events = queue.Queue()
        self.session = self.pool = self.proposal = None
        self.busy = False
        root.title("Stark | Web planner")
        root.attributes("-topmost", True)
        body = ttk.Frame(root, padding=16)
        body.pack(fill="both", expand=True)
        self.online = tk.BooleanVar(value=False)
        self.dry = tk.BooleanVar(value=True)
        ttk.Label(body, text="Web task", font=("Segoe UI",16,"bold")).pack(anchor="w")
        ttk.Label(body,text="Private Edge session. Static HTML only. No logins, forms or downloads.").pack(anchor="w")
        self.goal = tk.Text(body,height=2,width=62,wrap="word")
        self.goal.pack(fill="x", pady=6)
        self.goal.insert("1.0",'Expand Southbound then open garden and type "fern" in the plant filter')
        ttk.Label(body,text="Approved pages, one exact HTTPS address per line. First page opens first.").pack(anchor="w")
        self.urls = tk.Text(body,height=4,width=62,wrap="none")
        self.urls.pack(fill="x",pady=6)
        self.urls.insert("1.0",ROOT+"rail\n"+ROOT+"garden")
        row = ttk.Frame(body)
        row.pack(fill="x")
        self.live = ttk.Checkbutton(row,text="Allow online pages",variable=self.online)
        self.live.pack(side="left")
        self.sim = ttk.Checkbutton(row,text="Plan only",variable=self.dry)
        self.sim.pack(side="left",padx=10)
        self.server = ttk.Button(row,text="Start local Ollama",command=self.start_model)
        self.server.pack(side="right")
        self.status = tk.StringVar(value="Offline examples selected. Start Ollama if it is not running.")
        ttk.Label(body,textvariable=self.status,wraplength=490).pack(anchor="w",pady=10)
        self.preview = tk.StringVar(value="No pending step.")
        ttk.Label(body,textvariable=self.preview,wraplength=490,font=("Segoe UI",11,"bold")).pack(anchor="w")
        controls = ttk.Frame(body)
        controls.pack(fill="x",pady=12)
        self.begin = ttk.Button(controls,text="Review pages",command=self.start)
        self.begin.pack(side="left")
        self.lookup = ttk.Button(controls,text="Run lookup",command=lambda:self.start(True))
        self.lookup.pack(side="left",padx=3)
        self.read_goal = ttk.Button(controls,text="Run reading goal",command=lambda:self.start("read"))
        self.read_goal.pack(side="left",padx=3)
        self.epoch = 0
        self.approve = ttk.Button(controls,text="Approve step",command=self.execute,state="disabled")
        self.approve.pack(side="left",padx=4)
        self.transfer = ttk.Button(controls,text="Run transfer",command=self.transfer_note)
        self.scroll = ttk.Button(controls,text="Review 3 scrolls",command=self.multi,state="disabled")
        self.scroll.pack(side="left")
        ttk.Button(controls,text="Stop",command=self.stop).pack(side="right")
        ttk.Label(body,text="Stop closes the private session. Completed actions cannot be undone.").pack(anchor="w")
        root.protocol("WM_DELETE_WINDOW",self.close)
        root.bind("<Escape>",lambda _:self.stop())
        root.after(100,self.poll)

    def start_model(self):
        try:
            start_server()
            self.status.set("Ollama startup requested. Wait for it to load, then review pages.")
        except Exception as exc:
            self.status.set(str(exc))

    def start(self,batch=False):
        if self.busy:
            return
        if batch and (self.dry.get() or self.session):
            self.status.set("Turn off Plan only before Run lookup. Stop an existing session first.")
            return
        if self.session:
            self.work("plan")
            return
        try:
            urls = tuple(line.strip() for line in self.urls.get("1.0","end").splitlines() if line.strip())
            online = self.online.get()
            task = self.goal.get("1.0","end").strip()
            if getattr(self,"reviewed_request",(task,urls)) != (task,urls):
                raise AssistantError("Goal or pages changed. Review the new request in the launcher.")
            session = Session(task,urls,threading.Event(),
                              fixtures=None if online else PAGES,online=online)
            grant = ReadGoalGrant(session) if batch=="read" else LookupGrant(session) if batch else None
            epoch = self.epoch
        except Exception as error:
            self.status.set(str(error))
            return
        summary = ("Online: allow one GET per selected HTML page. Sites see your request. "
                   "Only approve trusted public reading pages. No scripts or forms." if online
                   else "Local fixtures only. No website requests.")
        prompt = ("Open the first page and look for the quoted phrase locally? No model call."
                  if requested_phrase(session.goal) else
                  "Open the first page and send its visible text and labels to local Ollama?")
        if batch=="read":
            prompt = ("Run this goal with one review. Up to eight read-only actions, four pages and 90 seconds. "
                      "May follow ordinary links on the exact reviewed hosts, read, expand or scroll. "
                      "No scripts, forms, typing, sign-ins, submissions, downloads or external hosts.\n"+task)
        elif batch:
            prompt = ("Find the quoted phrase on the listed pages in order, stopping at the first match. "
                      "One read per page, 90 seconds, no clicks or typing. No model inference.\n"+task)
        if session.note:
            prompt += "\nReview the matching line before approving a transfer to a fresh Notepad document."
        if not messagebox.askyesno("Open private Edge?",summary+"\n\n"+"\n".join(urls)+
                "\n\n"+prompt,
                default="no",parent=self.root):
            return
        if epoch!=self.epoch or (batch and self.dry.get()):
            return
        self.lookup.configure(state="disabled")
        self.read_goal.configure(state="disabled")
        self.session = session
        self.pool = ThreadPoolExecutor(max_workers=1)
        for widget in (self.goal,self.urls,self.live,self.sim):
            widget.configure(state="disabled")
        self.begin.configure(text="Replan")
        self.work("read_goal" if batch=="read" else "lookup" if batch else "start",grant)

    def work(self, operation, grant=None):
        if self.busy or not self.session:
            return
        session,step = self.session,self.proposal
        self.proposal = None
        self.busy = True
        self.transfer.pack_forget()
        for button in (self.approve,self.scroll,self.begin):
            button.configure(state="disabled")
        self.status.set("Checking the page and planning locally…")
        self.preview.set("Stop cancels remaining steps.")
        def run():
            try:
                if operation in ("lookup","transfer","read_goal"):
                    proposal = grant.run(lambda msg:self.events.put((session,None,("progress",msg))))
                    self.events.put((session,proposal,""))
                    return
                if operation=="start":
                    session.start()
                elif operation=="execute":
                    session.execute(step)
                elif operation=="scroll":
                    grant.run()
                proposal = session.plan()
                self.events.put((session, proposal, ""))
            except Exception as error:
                self.events.put((session,None,str(error)[:300]))
        self.pool.submit(run)

    def poll(self):
        try:
            while True:
                session,step,error = self.events.get_nowait()
                if session is not self.session:
                    continue
                if isinstance(error,tuple):
                    self.status.set(error[1])
                    continue
                self.busy = False
                self.proposal = step
                self.begin.configure(state="normal")
                if error:
                    self.status.set("Paused. Inspect before replanning. Stop to reset.")
                    self.preview.set(error)
                    continue
                label = step.label
                self.status.set(f"{len(session.history)} verified, {session.attempts}/{LIMIT} attempted. "
                                + ("Plan only. Stop to change mode." if self.dry.get() else "Review each step."))
                self.preview.set((session.review[0].url+"\n" if session.review else "")+label)
                if session.review and not self.dry.get():
                    def enable(s=session,p=step):
                        if self.session is s and self.proposal is p and not self.busy:
                            self.approve.configure(state="normal")
                            if p.kind=="note_launch":
                                self.transfer.pack(side="left",padx=4)
                            if p.kind in ("up","down"):
                                self.scroll.configure(state="normal")
                    self.root.after(700,enable)
        except queue.Empty:
            pass
        self.root.after(100,self.poll)

    def execute(self):
        if self.session and self.proposal and not self.dry.get() and not self.busy and self.session.review:
            session, step = self.session, self.proposal
            if step.kind in ("note_launch","note_type"):
                if not messagebox.askyesno("Confirm local Notepad action",
                        self.preview.get()+"\n\nCheck the source and exact text. Reject private or suspicious content.",
                        default="no",parent=self.root):
                    self.stop()
                    return
                if self.session is not session or self.proposal is not step or self.dry.get():
                    return
            self.work("execute")

    def transfer_note(self):
        session,step = self.session,self.proposal
        if self.busy or self.dry.get() or not session or not step:
            return
        try:
            grant = TransferGrant(session,step)
        except AssistantError as error:
            self.status.set(str(error))
            return
        if not messagebox.askyesno("Approve this exact transfer?",grant.summary(),
                                   default="no",parent=self.root):
            self.stop()
            return
        if self.session is session and self.proposal is step and not self.dry.get():
            self.work("transfer",grant)

    def multi(self):
        if self.dry.get() or self.busy or not self.session or not self.session.review:
            return
        session = self.session
        grant = ScrollGrant(session)
        if messagebox.askyesno("Approve bounded scrolling?",f"{grant.expected.url}\n"
            f"Scroll {grant.step.kind} by 500 pixels up to {grant.left} times in this tab only. "
            "Expires in 30 seconds. No clicks, typing or navigation.",parent=self.root,default="no"):
            if self.session is session and not self.dry.get():
                self.work("scroll",grant)

    def stop(self):
        self.transfer.pack_forget()
        self.epoch += 1
        self.lookup.configure(state="normal")
        self.read_goal.configure(state="normal")
        if self.session:
            self.session.stop.set()
            self.pool.submit(self.session.close)
            self.pool.shutdown(wait=False)
        self.session = self.pool = self.proposal = None
        self.busy = False
        self.online.set(False)
        self.dry.set(True)
        for widget in (self.goal,self.urls,self.live,self.sim):
            widget.configure(state="normal")
        self.approve.configure(state="disabled")
        self.scroll.configure(state="disabled")
        self.begin.configure(state="normal",text="Review pages")
        self.status.set("Stopped. Online access disabled.")
        self.preview.set("No pending step.")

    def close(self):
        self.stop()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    Window(root)
    root.mainloop()
