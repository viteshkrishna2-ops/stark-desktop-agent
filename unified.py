"""One task field. Planning never grants execution authority."""
from dataclasses import dataclass, replace
from itertools import permutations
from pathlib import Path
import time
import queue
import re
import threading
import tkinter as tk
from tkinter import ttk

import document_read as documents
import research
import desktop_control
from discovery import Search
from command_language import direct_launch, request, spoken_draft
from note_draft import Draft, Excerpt, parse_draft, run as run_draft
from new_note import Note, ReadNote, parse_note, from_result, save
from workflow import parse
from site_search import Request as SiteRequest, parse_site, search as site_search
from agenda_adapter import compound, propose
from desktop_agenda import Review as AgendaReview
from calculator_controls import arithmetic
from window_tasks import scope as window_scope, WindowReview
from note_transfer import lookup_request
from web_plan import AssistantError, Choice, View, choose, SENSITIVE, INJECTION, validate_url
from runtime import start_server
from model_warmup import Warmup
from task_run import eligible, spoken, run_task
from dialogue import Dialogue, ASK_RESULT


@dataclass(frozen=True)
class Plan:
    task: str
    urls: tuple = ()
    windows: tuple = ()
    calculation: tuple = ()

    def summary(self):
        if self.calculation:
            return "Open blank Calculator and calculate " + " ".join(self.calculation) + ". Verify the final result."
        if self.windows:
            return "Allowed window actions (order reviewed per step)\n"+" / ".join(m.label for m in self.windows)
        if self.urls:
            return "Private browser review\n" + "\n".join(self.urls) + "\n" + self.task
        return "\n".join(f"{i}. {s.label()}" for i, s in enumerate(parse(self.task), 1))


def plan(goal, stop, port=11434, planner=choose):
    goal = goal.strip()
    if stop.is_set() or not goal or len(goal)>600 or not goal.isprintable():
        raise AssistantError("Enter one short task on a single line.")
    if SENSITIVE.search(goal) or INJECTION.search(goal):
        raise AssistantError("Sensitive or consequential task. Use manual review outside this launcher.")
    literals = re.findall(r'"([^"]*)"', goal)
    plain = re.sub(r'"[^"]*"', ' ', goal)
    if '"' in plain or re.search(r"\b(?:never|do not|don't|avoid|except|without|instead|unless|if|skip|not)\b", plain, re.I):
        raise AssistantError("Use a positive, unconditional task with balanced quotes.")
    urls = tuple(dict.fromkeys(validate_url(u) for u in re.findall(r'(?<!\S)https://\S+',plain)))
    if urls:
        if len(urls)<=4 and lookup_request(goal):
            return Plan(goal,urls)
        if len(urls)>4 or re.search(r'\b(?:calculator|notepad|desktop)\b',plain,re.I):
            raise AssistantError("Review desktop and website tasks separately. Limit four pages.")
        return Plan(goal, urls)
    if '://' in plain:
        raise AssistantError("Use exact space-separated HTTPS addresses ending in a path or slash.")
    calc = arithmetic(goal)
    if calc:
        return Plan(goal,calculation=calc)
    if (not literals and re.search(r"\bcalculator\b",goal,re.I)
                            and re.search(r"\d|\b(?:add|subtract|multiply|divide|compute|calculate|plus|minus|times)\b",goal,re.I)):
        raise AssistantError("Verified Calculator arithmetic needs a native control adapter. No app opened.")
    if not literals:
        windows = window_scope(goal)
        if windows:
            return Plan(goal,windows=windows)
    try:
        steps = parse(goal)
        if any(s.kind in ("text","fill") and s.value not in literals for s in steps):
            raise AssistantError("Quote the exact note text.")
        if steps:
            return Plan(goal)
    except AssistantError:
        pass
    if not literals and re.search(r"\b(?:type|write|enter|put|containing|insert)\b",plain,re.I):
        raise AssistantError("Quote the exact note text.")
    apps = re.findall(r'\b(?:notepad|calculator)\b',plain.lower())
    if (not apps or len(set(apps))!=len(apps) or len(literals)>1
            or (literals and ('notepad' not in apps or not literals[0]))
            or re.search(r'\b(?:switch|close|remove|replace|clear|run|browser|edge|chrome|terminal|powershell|cmd|file|folder|paste|append)\b',plain,re.I)):
        raise AssistantError('Name Notepad or Calculator and quote any new note. For web tasks include an HTTPS URL.')
    commands = ["Open "+a+(' and type "' + literals[0] + '"' if a=='notepad' and literals else '')
                for a in apps]
    choices = tuple(Choice("workflow", " then ".join(order)) for order in permutations(commands))
    for c in choices:
        parse(c.label)
    view = View("desktop",0,(),"",0,0,"Only choose an exact complete match. Otherwise choose unsupported.",())
    result = planner(goal,view,choices+(Choice("blocked","Unsupported or incomplete"),),(),stop,port)
    if stop.is_set() or result not in choices:
        raise AssistantError("No confirmed match. Try specifying the actions in order.")
    return Plan(result.label)


def review(root, proposal):
    from browser_window import BrowserRequest, Window as LiveBrowser
    if isinstance(proposal,BrowserRequest):
        return LiveBrowser(root,proposal)
    if proposal.windows:
        return WindowReview(root,proposal.task)
    if proposal.urls:
        from web_app import Window
        ui = Window(root)
        ui.reviewed_request = (proposal.task,proposal.urls)
        for field, value in ((ui.goal,proposal.task),(ui.urls,"\n".join(proposal.urls))):
            field.delete("1.0","end")
            field.insert("1.0",value)
        ui.status.set("Check addresses. Enable online pages only for public sites. Plan only still loads the first page.")
    else:
        from app import DesktopAssistant
        ui = DesktopAssistant(root)
        ui.reviewed_task = proposal.task
        ui.status.set("Preview only. For live actions, uncheck Dry run before reviewing the first step.")
        ui.task.insert("1.0",proposal.task)
        ui.capture_button.configure(text="Review next step")
    return ui


class Launcher:
    def __init__(self, root,*,warmup=None):
        self.root = root
        self.closed = False
        self.warmup=warmup if warmup is not None else Warmup()
        self.events = queue.Queue()
        self.cancel = threading.Event()
        self.pending = None
        self.dialogue = Dialogue()
        self.last_note = None
        self.evidence = None
        self.report = None
        self.note_deadline = 0
        root.title("Stark   /   Local assistant")
        root.attributes("-topmost", True)
        root.configure(bg="#15191e")
        root.resizable(True,False)
        self.panel = p = tk.Frame(root,bg="#15191e",padx=16,pady=13)
        p.pack(fill="both",expand=True)
        top = tk.Frame(p,bg=p["bg"])
        top.pack(fill="x")
        tk.Label(top,text="Stark",font=("Segoe UI Semibold",14),bg=p["bg"],fg="#ffffff").pack(side="left")
        tk.Label(top,text="   LOCAL",font=("Segoe UI",9,"bold"),bg=p["bg"],fg="#78e5bf").pack(side="left")

        def button(parent,label,command,bg="#30373e",fg="#f2f5fa"):
            return tk.Button(parent,text=label,command=command,bg=bg,fg=fg,relief="flat",
                             activebackground="#d2dbdf",activeforeground="#10161b",bd=0,
                             cursor="hand2",padx=12,pady=6,font=("Segoe UI Semibold",10))
        button(top,"Stop   Esc",self.stop,"#9c2639","#ffffff").pack(side="right")
        button(top,"Start Ollama",self.server,p["bg"],"#bbc6cd").pack(side="right",padx=6)
        self.browser_button=button(top,"Browser",self.browser)
        self.browser_button.pack(side="right")
        row = tk.Frame(p,bg="#252b32",padx=6,pady=6)
        row.pack(fill="x",pady=(11,8))
        self.goal = tk.StringVar()
        self.goal.trace_add("write",lambda *_: self.reset_task())
        self.entry = entry = tk.Entry(row,width=32,textvariable=self.goal,font=("Segoe UI",12),bg=row["bg"],
                         fg="#ffffff",insertbackground="white",bd=0,relief="flat")
        entry.pack(side="left",fill="x",expand=True,padx=8)
        entry.bind("<Return>",lambda _:self.begin())
        entry.focus_set()
        self.voice = button(row,"Dictate",self.listen)

        self.voice_run = button(row,"Speak and run",lambda:self.listen(True),"#8ee8cc","#0e211c")
        self.voice_run.pack(side="left",padx=(0,5))
        self.voice.pack(side="left",padx=(0,5))
        self.plan_button = button(row,"Plan",self.begin)
        self.plan_button.pack(side="left")
        self.talk_button = button(top,"Talk 60s",self.talk,"#8ee8cc","#0e211c")
        self.talk_button.pack(side="left",padx=10)
        self.talk_end = 0
        self.turns = 0
        self.talk_callback = None
        root.bind("<Unmap>",lambda event:self.stop() if event.widget is root and
                  (self.talk_end or getattr(getattr(self,"session_panel",None),"active",False)) else None)
        self.status = tk.StringVar(value="Speak and run, type a task and press Enter, or press Ctrl+O to review a local file.")
        tk.Label(p,textvariable=self.status,wraplength=500,justify="left",bg=p["bg"],fg="#bfcad4",
                 font=("Segoe UI",10)).pack(anchor="w")
        self.restart = False
        self.shortcuts = tk.StringVar(value="Esc stops the current task")
        tk.Label(p,textvariable=self.shortcuts,bg=p["bg"],fg="#8d9ca9",
                 font=("Segoe UI",9)).pack(anchor="w",pady=(5,0))
        settings=tk.Frame(p,bg=p["bg"])
        settings.pack(fill="x",pady=(5,0))
        self.warm_button=button(settings,"",self.toggle_warmup)
        self.warm_button.pack(side="left")
        self.warm_note=tk.StringVar()
        tk.Label(settings,textvariable=self.warm_note,font=("Segoe UI",9),bg=p["bg"],
                 fg="#bbc6cd",anchor="w").pack(side="left",padx=8)
        self.warm_status=None
        self.show_warmup()
        self.report_box=tk.Frame(p,bg=p["bg"])
        self.report_preview=tk.Text(self.report_box,wrap="word",height=9,width=60,bg="#20262c",fg="#dbe6ef",
                                    font=("Segoe UI",10),relief="flat",state="disabled",padx=8,pady=6)
        scroll=ttk.Scrollbar(self.report_box,command=self.report_preview.yview)
        self.report_preview.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right",fill="y")
        self.report_preview.pack(side="left",fill="x",expand=True)
        self.buttons = tk.Frame(p,bg=p["bg"])
        self.buttons.pack(fill="x")
        self.next = ttk.Button(self.buttons,text="Continue to review",state="disabled",command=self.accept)
        self.run_button = button(self.buttons,"Run reviewed task",self.start_run,"#8ee8cc","#0e211c")
        self.voice_until = {}
        self.finish = None
        from voice_panel import Panel
        self.session_panel=Panel(self,settings,button)
        root.bind("<Escape>",lambda _:self.stop())
        root.bind("<Control-o>",self.pick_file)
        root.protocol("WM_DELETE_WINDOW",self.close)
        self.timer = root.after(60,self.poll)

    def close(self):
        if self.closed:
            return
        self.closed=True
        self.root.after_cancel(self.timer)
        self.stop()
        self.root.destroy()

    def end_talk(self):
        if self.talk_callback is not None:
            self.root.after_cancel(self.talk_callback)
            self.talk_callback = None
        self.talk_end = 0
        for b in (self.voice,self.voice_run,self.plan_button):
            b.configure(state="normal")
        self.talk_button.configure(text="Talk 60s")
        self.entry.configure(state="normal")

    def talk(self):
        from tkinter import messagebox
        from voice import configured_model
        if self.talk_end:
            self.stop()
            return
        if getattr(self,"worker",None) and self.worker.is_alive():
            return
        self.stop()
        if not configured_model():
            self.status.set("Talk requires local Whisper. Use Speak and run for one command.")
            return
        if not messagebox.askyesno("Start local conversation?",
                "Listen locally for up to five turns in 60 seconds, up to 12 seconds each. "
                "After a verified result the microphone reopens automatically. Nearby speech may trigger "
                "a blank Notepad, Calculator or Character Map launch, or integer arithmetic. "
                "Other tasks require review. No automatic website requests or typing.\n\n"
                "Say Stop while listening. During countdown or execution use Stop or Ctrl+Shift+K.",
                default="no",parent=self.root):
            return
        self.reset_task()
        self.talk_end = time.monotonic()+60
        self.turns = 0
        self.talk_button.configure(text="End talk")
        for b in (self.voice,self.voice_run,self.plan_button):
            b.configure(state="disabled")
        self.next_turn()

    def next_turn(self):
        from voice import transcribe
        self.talk_callback = None
        left = int(self.talk_end-time.monotonic())
        if left<2 or self.turns>=5 or not self.root.winfo_viewable():
            self.end_talk()
            self.status.set("Conversation ended. Microphone off.")
            return
        if getattr(self,"worker",None) and self.worker.is_alive():
            self.talk_callback = self.root.after(80,self.next_turn)
            return
        self.cancel.set()
        self.cancel = token = threading.Event()
        self.turns += 1
        seconds = min(12,left)
        self.entry.configure(state="disabled")
        self.status.set(f"Listening locally {self.turns}/5 (up to {seconds}s). Say Stop to end.")
        def record():
            def decoding():
                self.events.put((token,{"message":"Microphone off. Transcribing locally..."}))
            try:
                text = transcribe(threading.Event(),token,seconds,on_decode=decoding)
            except Exception:
                text = ""
            self.events.put((token,{"heard":text}))
        self.worker = threading.Thread(target=record,daemon=True)
        self.worker.start()

    def again(self):
        if self.talk_end and self.turns<5 and time.monotonic()+3<self.talk_end:
            self.status.set(self.status.get()+"\nListening again in 1.5s. Stop ends talk.")
            self.talk_callback = self.root.after(1500,self.next_turn)
        else:
            self.end_talk()
            self.status.set(self.status.get()+"\nConversation ended. Microphone off.")

    def heard(self,text):
        if not text or not text.strip():
            self.stop()
            self.status.set("No clear speech. Conversation ended. Microphone off.")
            return
        if re.fullmatch(r"(?i)(?:stark[, ]+)?(?:please )?(?:stop|cancel)(?: listening)?[.!?]?",text.strip()):
            self.stop()
            return
        if self.report and ASK_RESULT.fullmatch(text.strip()):
            text="What did you find?"
        self.goal.set(text)
        self.entry.configure(state="disabled")
        try:
            resolved = self.dialogue.resolve(text)
        except AssistantError as exc:
            self.stop()
            self.status.set(str(exc)+" Conversation ended.")
            return
        if ASK_RESULT.fullmatch(text.strip()):
            self.status.set(resolved)
            self.again()
            return
        try:
            proposal = spoken(resolved,Plan)
        except AssistantError:
            self.end_talk()
            self.queue_spoken(text)
            return
        if not proposal:
            self.stop()
            return
        if not proposal.calculation and proposal.task not in ("open notepad","open calculator","open character map"):
            self.end_talk()
            self.status.set("Conversation ended. Review this multi-step task separately.")
            return
        self.queue_spoken(text)

    def show_warmup(self):
        state=(self.warmup.on,self.warmup.status)
        if state!=self.warm_status:
            self.warm_status=state
            self.warm_button.configure(text="Ollama warm-up  ·  "+("On" if state[0] else "Off"),
                                       fg="#8ee8cc" if state[0] else "#f2f5fa")
            self.warm_note.set(state[1] or "Load on demand")

    def toggle_warmup(self):
        self.warmup.configure(not self.warmup.on)
        self.show_warmup()

    def stop(self,*,keep_warm=False):
        if self.session_panel.active:
            self.session_panel.end()
        self.session_panel.show_mic("off")
        if self.report:
            self.report=replace(self.report,until=0)
        if not keep_warm:
            self.warmup.stop()
        self.end_talk()
        self.voice_until = {}
        self.drop_pages()
        self.reset_task()
        self.status.set("Stopped. Check any action already in progress.")

    def drop_pages(self):
        if self.evidence and self.evidence.pages:
            self.evidence=replace(self.evidence,pages=(),expires=0)

    def reset_task(self):
        self.cancel.set()
        self.report_box.pack_forget()
        self.entry.configure(state="normal")
        self.pending = None
        self.next.configure(state="disabled")
        self.next.pack_forget()
        self.run_button.pack_forget()
        self.run_button.configure(text="Run reviewed task")
        self.finish = None
        self.voice.configure(text="Dictate")
        self.voice_run.configure(text="Speak and run")
        self.status.set("Press Enter to plan. Nothing runs until you approve.")

    def server(self):
        self.stop()
        try:
            start_server()
            self.warmup.start(delay=2)
            self.status.set("Requested local Ollama. Wait for startup before planning.")
        except Exception as exc:
            self.status.set(str(exc))

    def browser(self):
        from browser_window import BrowserRequest, browser_request
        if self.talk_end or self.finish or (getattr(self,"worker",None) and self.worker.is_alive()):
            self.status.set("Finish or stop the current task before opening the browser.")
            return
        try:
            self.open(browser_request(request(self.goal.get())) or BrowserRequest(self.goal.get()))
        except AssistantError as exc:
            self.status.set(str(exc))

    def pick_file(self,event=None,choice=None):
        from tkinter import filedialog
        if self.session_panel.active or self.talk_end or self.finish or (getattr(self,"worker",None) and self.worker.is_alive()):
            self.status.set("Finish or stop the current task before choosing a file.")
            return "break"
        self.reset_task()
        self.report=None
        self.cancel=token=threading.Event()
        self.status.set("Choose one local file. Review the path before reading.")
        try:
            path=filedialog.askopenfilename(parent=self.root,title="Choose one local document",
                filetypes=[("Documents","*.txt *.md *.docx *.pdf"),("Text","*.txt *.md"),
                           ("Word","*.docx"),("PDF","*.pdf")])
        except tk.TclError:
            path=""
        if token.is_set() or self.cancel is not token:
            return "break"
        if not path:
            self.status.set("Selection cancelled. No document read.")
            return "break"
        if choice is None:
            self.goal.set("Read this file")
            self.dialogue.set_goal(self.goal.get())
            self.evidence=None
            choice=documents.Pick()
            self.cancel=token=threading.Event()
        self.status.set("Checking file identity locally...")
        def check():
            try:
                result=choice.bind(Path(path),token)
            except AssistantError as exc:
                result=str(exc)
            except Exception:
                result="Cannot verify the selected file. Choose a regular local file."
            self.events.put((token,result))
        self.worker=threading.Thread(target=check,daemon=True)
        self.worker.start()
        return "break"

    def begin(self):
        if self.talk_end:
            return
        if getattr(self,"worker",None) and self.worker.is_alive():
            self.status.set("Waiting for the local planner to finish.")
            return
        self.reset_task()
        self.cancel = token = threading.Event()
        raw = self.goal.get()
        try:
            follow=research.followup(raw,self.report)
            goal=raw if follow else self.dialogue.resolve(raw)
            if not follow and ASK_RESULT.fullmatch(raw.strip()):
                self.status.set(goal)
                return
            study=follow or desktop_control.plan(goal) or research.parse(goal)
        except AssistantError as exc:
            self.status.set(str(exc))
            return
        if not follow:
            self.report=None
        if study:
            self.evidence=None
            self.dialogue.set_goal(goal)
            if isinstance(study,desktop_control.Task):
                self.pending=study
                self.note_deadline=time.monotonic()+90
                self.status.set("Check the exact windows and actions before granting control.")
                self.show_report(study.review())
                self.run_button.configure(text="Control reviewed windows")
                self.run_button.pack(side="left",pady=(8,0))
                return
            self.review_research(study)
            if (isinstance(follow,research.Followup) and follow.mode!="open" and
                    not follow.heard and time.monotonic()<follow.saved.until):
                self.start_run()
            return
        last_note = self.last_note
        from browser_window import browser_request
        try:
            browser=browser_request(request(goal))
        except AssistantError as exc:
            self.status.set(str(exc))
            return
        if browser:
            self.open(browser)
            return
        previous = self.dialogue.result
        evidence = self.evidence if self.evidence and previous==self.evidence.body else None
        self.evidence = evidence
        self.dialogue.set_goal(goal)
        self.status.set("Planning locally...")
        def work():
            try:
                result = documents.parse_source(goal,token,evidence.source if evidence else None,last_note)
                if not result:
                    task = direct_launch(goal) or request(goal)
                    if evidence:
                        # Keep only the source and result needed for a later recheck.
                        draft_source=replace(evidence,pages=(),expires=0)
                    else:
                        draft_source=None
                    result = (parse_draft(goal,last_note,draft_source) or parse_note(task,previous)
                              or parse_site(goal) or (propose(goal,token) if compound(goal) else plan(task,token)))
                    if evidence and isinstance(result,Note) and result.body==evidence.body:
                        result=documents.copy_of(result,draft_source)
            except Exception as exc:
                result = str(exc)
            self.events.put((token,result))
        self.worker = threading.Thread(target=work,daemon=True)
        self.worker.start()

    def poll(self):
        self.session_panel.poll()
        self.show_warmup()
        if self.evidence and self.evidence.pages and time.monotonic()>=self.evidence.expires:
            self.drop_pages()
        if self.talk_end and (time.monotonic()>=self.talk_end or not self.root.winfo_viewable()):
            self.stop()
        while not self.events.empty():
            token,result = self.events.get_nowait()
            if token is self.cancel and token.is_set() and isinstance(result,dict) and result.get("file"):
                self.status.set("Stopped. "+result["message"])
            if token is self.cancel and not token.is_set():
                if isinstance(result,dict):
                    if "heard" in result:
                        self.heard(result["heard"])
                        continue
                    self.status.set(result["message"])
                    if result.get("final"):
                        if "saved_note" in result:
                            self.last_note = result["saved_note"]
                        if "report" in result:
                            self.report=result["report"]
                            self.last_note=None
                        if result.get("report_text"):
                            self.show_report(result["report_text"])
                        self.dialogue.finished(result["message"])
                        if "evidence" in result:
                            self.evidence=result["evidence"]
                            self.dialogue.result=self.evidence.body
                        self.entry.configure(state="normal")
                        if self.talk_end:
                            if self.dialogue.result:
                                self.entry.configure(state="disabled")
                                self.again()
                            else:
                                self.end_talk()
                                self.status.set(result["message"]+" Conversation ended.")
                        else:
                            self.entry.focus_set()
                    continue
                self.finish = None
                self.voice.configure(text="Dictate")
                self.voice_run.configure(text="Speak and run")
                if isinstance(result,tuple):
                    if result[0]:
                        self.goal.set(result[0])
                        if len(result)>1 and result[1]:
                            self.queue_spoken(result[0])
                        else:
                            self.status.set("Check the transcript before planning.")
                    else:
                        self.status.set("No speech recognized.")
                elif isinstance(result,(research.Request,research.Draft)):
                    self.review_research(result)
                elif isinstance(result,documents.Pick):
                    self.request_selection(result,token)
                elif isinstance(result,(documents.Source,Draft,Excerpt,Note,ReadNote,SiteRequest)):
                    if not isinstance(result,documents.Source):
                        self.drop_pages()
                    self.entry.configure(state="normal")
                    self.note_deadline = time.monotonic()+90
                    if isinstance(result,Note):
                        self.run_button.configure(text="Create reviewed file")
                    self.pending = result
                    self.status.set(result.review())
                    self.run_button.pack(side="left",pady=(8,0))
                elif isinstance(result,AgendaReview):
                    self.pending = result
                    self.status.set("Review inferred steps. New disposable note only. No saving or sending.\n"
                                    + "\n".join(f"{i}. {c.label}" for i,c in enumerate(result.preview.steps,1)))
                    self.run_button.pack(side="left",pady=(8,0))
                elif isinstance(result,Plan):
                    self.pending = result
                    if not result.calculation:
                        self.next.pack(side="right",pady=(8,0))
                    description = result.summary()
                    if eligible(result):
                        self.run_button.pack(side="left",pady=(8,0))
                        description += ("\nRun once within 90s. Use a blank Calculator only." if result.calculation else "\nRun once within 90s. New blank Notepad only. No saving or sending.")
                    self.status.set(description)
                    self.next.configure(state="normal")
                else:
                    self.status.set(result)
        if not self.session_panel.active:
            self.session_panel.show_mic("listen" if self.status.get().startswith("Listening locally") else "off")
        self.timer = self.root.after(35 if self.session_panel.active else 60,self.poll)

    def request_selection(self,choice,token):
        if self.cancel is not token or token.is_set():
            return
        if self.worker.is_alive():
            self.root.after(30,self.request_selection,choice,token)
        else:
            self.pick_file(choice=choice)

    def queue_spoken(self,text):
        if self.report and ASK_RESULT.fullmatch(text.strip()):
            text="What did you find?"
        try:
            resolved = self.dialogue.resolve(text)
            if ASK_RESULT.fullmatch(text.strip()):
                self.status.set(resolved)
                return
        except AssistantError as exc:
            self.status.set(str(exc))
            return
        try:
            proposal = spoken(resolved,Plan)
        except AssistantError:
            # Spoken text outside automatic scope becomes a reviewed plan,
            # never an automatic grant. Resolve follow-ups before planning.
            resolved=spoken_draft(resolved) or resolved
            self.goal.set(resolved)
            self.cancel = token = threading.Event()
            def review_when_ready():
                if self.cancel is not token or token.is_set() or self.goal.get()!=resolved:
                    return
                if getattr(self,"worker",None) and self.worker.is_alive():
                    self.root.after(60,review_when_ready)
                else:
                    self.begin()
            self.root.after(60,review_when_ready)
            return
        if not proposal:
            self.stop()
            return
        self.dialogue.set_goal(resolved)
        self.cancel = token = threading.Event()
        self.pending = proposal
        delay = 2 if len(proposal.summary().splitlines())==1 else 4
        self.status.set(f"Starting in {delay}s. Stop to cancel.\n"+proposal.summary())
        def launch():
            if self.talk_end and (time.monotonic()>=self.talk_end or not self.root.winfo_viewable()):
                self.stop()
                return
            if self.cancel is token and not token.is_set() and self.pending is proposal:
                self.start_run()
        self.root.after(delay*1000,launch)

    def show_report(self,body):
        self.report_preview.configure(state="normal")
        self.report_preview.delete("1.0","end")
        self.report_preview.insert("1.0",body)
        self.report_preview.configure(state="disabled")
        self.report_preview.yview_moveto(0)
        self.report_box.pack(fill="x",pady=(6,0),before=self.buttons)

    def review_research(self,job):
        self.pending=job
        self.note_deadline=time.monotonic()+90
        self.entry.configure(state="normal")
        self.status.set(job.review())
        label="Approve public research"
        if isinstance(job,Search):
            label="Approve public search"
        elif isinstance(job,research.Request) and job.others:
            self.status.set("Check each public site, topic and output path before approving.")
            self.show_report(job.review())
        elif isinstance(job,research.Draft):
            self.show_report(job.note.body)
            label="Recheck, save and open" if job.job.show else "Recheck and save"
        elif isinstance(job,research.Followup):
            label="Open verified report" if job.mode=="open" else "Recheck saved report"
            if job.heard:
                label="Use reviewed topic"
        self.run_button.configure(text=label)
        self.run_button.pack(side="left",pady=(8,0))

    def run_research(self,job):
        token=self.cancel
        scope=job.job if isinstance(job,research.Draft) else job
        if (token.is_set() or self.goal.get().strip()!=self.dialogue.goal.strip()
                or (isinstance(scope,research.Request) and scope.original and scope.original is not self.report)
                or (isinstance(job,research.Followup) and job.saved is not self.report)):
            self.stop()
            return
        self.pending=None
        self.run_button.pack_forget()
        self.report_box.pack_forget()
        self.entry.configure(state="disabled")
        self.dialogue.started()
        def progress(text):
            self.events.put((token,{"message":text}))
        def work():
            event={"final":True}
            saving=isinstance(job,research.Draft)
            try:
                if isinstance(job,Search):
                    self.events.put((token,research.discover(job,token,progress)))
                    return
                if isinstance(job,research.Request):
                    draft=research.research(job,token,progress)
                    self.events.put((token,draft))
                    return
                if saving:
                    saved=research.create(job,token,progress)
                    event.update(report=saved,file=True)
                    message="Saved and verified "+str(job.note.path)
                    if job.job.show:
                        research.open_saved(research.Followup(saved,"open",launcher=job.launcher),token,progress)
                        message+="\nNotepad title and text verified."
                elif job.mode=="open":
                    research.open_saved(job,token,progress)
                    message="Notepad title and text verified for "+job.saved.draft.note.name
                else:
                    event["report_text"]=research.answer(job,token)
                    message="From the rechecked report "+job.saved.draft.note.name
            except Exception as exc:
                reason=str(exc) if isinstance(exc,AssistantError) else "Could not verify the target. Inspect before retrying."
                if "report" in event:
                    message="Saved and verified "+str(job.note.path)+"\nNotepad unconfirmed. "+reason
                else:
                    message=reason
                    if saving:
                        event["file"]=True
            event["message"]=message
            self.events.put((token,event))
        self.worker=threading.Thread(target=work,daemon=not isinstance(job,research.Draft))
        self.worker.start()

    def control_windows(self,task):
        import ctypes as c
        from ctypes import wintypes as w
        if self.cancel.is_set() or self.goal.get().strip()!=task.goal.strip():
            self.stop()
            return
        try:
            user=c.windll.user32
            user.GetAncestor.restype=w.HWND
            owner=user.GetAncestor(w.HWND(self.root.winfo_id()),2)
            if not owner or desktop_control.foreground()!=owner:
                raise AssistantError("Bring Stark to the foreground and review again.")
            stamp=desktop_control.last_input()
        except AssistantError as exc:
            self.status.set(str(exc))
            return
        self.reset_task()
        self.cancel=token=threading.Event()
        self.dialogue.started()
        self.entry.configure(state="disabled")
        self.root.attributes("-topmost",False)
        self.status.set("Watching the approved windows. Input or Ctrl+Shift+K stops control.")
        def progress(text):
            self.events.put((token,{"message":text}))
        def execute():
            try:
                result=desktop_control.run(task,owner,stamp,token,progress)
            except Exception as exc:
                result=str(exc) if isinstance(exc,AssistantError) else "Paused. Inspect the last action before retrying."
            self.events.put((token,{"message":result,"final":True}))
        self.worker=threading.Thread(target=execute,daemon=False)
        self.worker.start()

    def start_run(self):
        proposal = self.pending
        if isinstance(proposal,desktop_control.Task):
            if time.monotonic()>=self.note_deadline:
                self.reset_task()
                self.status.set("Window review expired. Plan again.")
                return
            self.control_windows(proposal)
            return
        is_research=isinstance(proposal,(Search,research.Request,research.Draft,research.Followup))
        if (is_research or isinstance(proposal,(documents.Source,Draft,Excerpt,Note,ReadNote))) and time.monotonic()>=self.note_deadline:
            self.reset_task()
            self.status.set("Note review expired. Plan again.")
            return
        if is_research:
            self.run_research(proposal)
            return
        if isinstance(proposal,documents.Source):
            if self.cancel.is_set():
                return
            token=self.cancel
            previous=self.evidence
            self.evidence=None
            self.pending=None
            self.run_button.pack_forget()
            self.entry.configure(state="disabled")
            self.dialogue.started()
            def extract():
                def report(msg):
                    self.events.put((token,{"message":msg}))
                try:
                    evidence=documents.read(proposal,token,report,previous=previous)
                    if proposal.output:
                        from new_note import prepare
                        evidence=replace(evidence,pages=(),expires=0)
                        result=documents.copy_of(prepare(proposal.output,evidence.body),evidence)
                    else:
                        result={"message":evidence.body,"evidence":evidence,"final":True}
                except AssistantError as exc:
                    result={"message":str(exc),"final":True}
                except Exception:
                    result={"message":"File unavailable or changed. Nothing saved.","final":True}
                self.events.put((token,result))
            self.worker=threading.Thread(target=extract,daemon=True)
            self.worker.start()
            return
        if isinstance(proposal,(Draft,Excerpt)):
            if self.cancel.is_set() or (isinstance(proposal,Draft) and proposal.source is not self.last_note):
                self.stop()
                return
            token=self.cancel
            self.pending=None
            self.run_button.pack_forget()
            self.entry.configure(state="disabled")
            self.dialogue.started()
            def draft_work():
                def update(msg):
                    self.events.put((token,{"message":msg}))
                try:
                    text=run_draft(proposal,token,update)
                    if text!=proposal.body:
                        raise AssistantError("Readback changed.")
                    msg="Verified Notepad draft:\n"+text
                except AssistantError as exc:
                    msg=str(exc)+" Inspect any partial draft. Original unchanged."
                except Exception:
                    msg="Draft unconfirmed. Check Notepad before retrying. Original unchanged."
                event={"message":msg,"final":True}
                if isinstance(proposal,Excerpt) and msg.startswith("Verified Notepad draft:"):
                    event["evidence"]=proposal.evidence
                self.events.put((token,event))
            self.worker=threading.Thread(target=draft_work,daemon=True)
            self.worker.start()
            return
        if isinstance(proposal,Note):
            if self.cancel.is_set():
                return
            token = self.cancel
            self.pending = None
            self.run_button.pack_forget()
            self.run_button.configure(text="Run reviewed task")
            self.entry.configure(state="disabled")
            self.dialogue.started()
            self.status.set("Creating and verifying "+str(proposal.path))
            def write_note():
                try:
                    msg = documents.save_copy(proposal,token) if isinstance(proposal,documents.Copy) else save(proposal,token)
                except AssistantError as exc:
                    msg = str(exc)
                except Exception:
                    msg = "Save uncertain. Inspect "+str(proposal.path)
                event={"message":msg,"final":True,"file":True}
                if msg=="Saved and verified "+str(proposal.path):
                    event["saved_note"]=Note(proposal.name,proposal.body,proposal.path)
                self.events.put((token,event))
            self.worker = threading.Thread(target=write_note,daemon=False)
            self.worker.start()
            return
        if isinstance(proposal,(SiteRequest,ReadNote)):
            combined = isinstance(proposal,ReadNote)
            expected = parse_note(request(self.dialogue.goal)) if combined else parse_site(self.dialogue.goal)
            if self.cancel.is_set() or expected!=proposal:
                self.stop()
                return
            token = self.cancel
            self.pending = None
            self.run_button.pack_forget()
            self.entry.configure(state="disabled")
            self.dialogue.started()
            def read_site():
                def update(msg):
                    self.events.put((token,{"message":msg}))
                try:
                    msg = site_search(proposal.site if combined else proposal,token,update)
                    if combined and msg.startswith("Page match from https://"):
                        self.events.put((token,from_result(proposal.name,msg)))
                        return
                except AssistantError as exc:
                    msg = "Paused. "+str(exc)
                except Exception:
                    msg = "Page unavailable or timed out. Check the exact HTTPS address."
                self.events.put((token,{"message":msg,"final":True}))
            self.worker = threading.Thread(target=read_site,daemon=True)
            self.worker.start()
            return
        if isinstance(proposal,AgendaReview):
            if self.cancel.is_set() or self.goal.get()!=proposal.preview.goal:
                self.stop()
                return
            token = self.cancel
            self.pending = None
            self.run_button.pack_forget()
            self.entry.configure(state="disabled")
            self.dialogue.started()
            def execute_review():
                def report(i,n,label):
                    self.events.put((token,{"message":f"{i}/{n} verified. Next: {label}"}))
                outcome = proposal.run(proposal.preview,True,report)
                count = len(outcome.verified)
                message = (f"{count}/{outcome.total} verified. No further actions."
                           if count==outcome.total else f"{count}/{outcome.total} verified. {outcome.status}")
                self.events.put((token,{"message":message,"final":True}))
            self.worker = threading.Thread(target=execute_review,daemon=True)
            self.worker.start()
            return
        if not proposal or self.cancel.is_set() or not eligible(proposal):
            return
        self.reset_task()
        self.cancel = token = threading.Event()
        self.dialogue.started()
        self.entry.configure(state="disabled")
        self.status.set("Validating approved targets. Stop cancels remaining steps.")
        def progress(message):
            if getattr(self,"test_log",False) and "verified " in message and "Next:" not in message:
                print(message,flush=True)
            self.events.put((token,{"message":message}))
        def execute():
            try:
                message = run_task(proposal,token,progress)
            except Exception as exc:
                message = "Paused. Inspect before retrying. "+str(exc)
            if getattr(self,"test_log",False):
                print("Disposable task:",message,flush=True)
            self.events.put((token,{"message":message,"final":True}))
        self.worker = threading.Thread(target=execute,daemon=True)
        self.worker.start()

    def listen(self,automatic=False):
        from tkinter import messagebox
        from voice import transcribe
        if self.finish:
            self.finish.set()
            self.status.set("Transcribing locally...")
            return
        if getattr(self,"worker",None) and self.worker.is_alive():
            self.status.set("Wait for the current operation to finish.")
            return
        self.reset_task()
        prompt = ("Use the microphone locally for up to 15 seconds. Allow one spoken task for 90 seconds: "
                  "open Calculator, Character Map or blank Notepad and manage only their windows "
                  "(focus, minimize, maximize or restore), or a supported integer Calculator expression. No typing or sites. "
                  "Say 'Open Calculator'. Simple launches start after 2 seconds. Stop cancels."
                  if automatic else "Replace this task with up to 15 seconds of local dictation?")
        if time.monotonic() >= self.voice_until.get(automatic,0):
            prompt = ("For five minutes, each press of this button allows one local recording "
                      "up to 15 seconds. Stop revokes permission. No automatic restart.\n\n" + prompt)
            if not messagebox.askyesno("Voice Run" if automatic else "Use microphone?",prompt,
                                       default="no",parent=self.root):
                return
            self.voice_until[automatic] = time.monotonic() + 300
        self.reset_task()
        self.cancel = token = threading.Event()
        self.finish = finish = threading.Event()
        (self.voice_run if automatic else self.voice).configure(text="Finish")
        self.status.set("Listening locally (15s max). Pause to finish. Stop discards.")
        def record():
            try:
                def decoding():
                    self.events.put((token,{"message":"Microphone off. Transcribing locally..."}))
                result = (transcribe(finish,token,15,on_decode=decoding),automatic)
            except Exception as exc:
                result = "Speech unavailable: " + str(exc)
            self.events.put((token,result))
        self.worker = threading.Thread(target=record,daemon=True)
        self.worker.start()

    def accept(self):
        if self.pending and not self.cancel.is_set():
            self.open(self.pending)

    def open(self, proposal):
        from browser_window import BrowserRequest
        self.dialogue.started()
        isolated=isinstance(proposal,BrowserRequest) and not proposal.shared
        self.stop(keep_warm=isolated)
        self.root.after_cancel(self.timer)
        self.root.unbind("<Escape>")
        self.root.unbind("<Control-o>")
        self.panel.destroy()
        self.root.resizable(True,True)
        self.ui = review(self.root,proposal)
        if isolated:
            self.ui.warmup=self.warmup
        self.ui.new_task = self.new_task
        if not hasattr(self.ui,"reset_task"):
            bar = ttk.Frame(self.root)
            bar.pack(fill="x",padx=12,pady=(0,8))
            ttk.Label(bar,textvariable=self.shortcuts).pack(side="left")
            ttk.Button(bar,text="New task",command=self.new_task).pack(side="right")

    def new_task(self):
        ui = self.ui
        if getattr(ui,"execution_active",False) or getattr(ui,"busy",False):
            ui.status.set("Stop the current operation before changing tasks.")
            return
        self.restart = True
        ui.close()


if __name__ == "__main__":
    import ctypes
    ctypes.windll.user32.SetProcessDPIAware()
    import sys
    if sys.argv[1:] == ["--check-keys"]:
        from check_native_keys import check
        check(Launcher)
        sys.exit(0)
    if sys.argv[1:] == ["--check"]:
        from check_unified import check
        check(Launcher)
        sys.exit(0)
    from overlay_keys import Hotkeys, attach
    prefill = sys.argv[1:] == ["--disposable"]
    dialogue = Dialogue()
    warmup=Warmup()
    warmup.start(delay=1)
    while True:
        window = tk.Tk()
        launcher = Launcher(window,warmup=warmup)
        window.deiconify()
        window.state("normal")
        launcher.dialogue = dialogue
        keys = Hotkeys()
        attach(launcher,keys)
        if prefill:
            launcher.test_log = True
            launcher.goal.set('Open Notepad and type "Stark test" then open Calculator')
            launcher.begin()
            print("Disposable plan requested. Waiting for review.", flush=True)
            prefill = False
        try:
            window.mainloop()
        finally:
            keys.close()
        if not launcher.restart:
            break
