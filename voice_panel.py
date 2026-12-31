"""Opt-in local conversation on the existing launcher. No saved microphone preference."""
import ctypes as c
from ctypes import wintypes as w
import queue
import threading
import tkinter as tk
from tkinter import messagebox, ttk

import desktop_control as dc
from browser_share import Shared
from conversation import Session
from session_voice import HELPER
from voice import configured_model
from voice_tasks import Scope
from web_plan import AssistantError, validate_url


class Panel:
    def __init__(self,app,bar,button):
        self.app=app
        self.active=False
        self.session=None
        self.peer=None
        self.key=None
        self.paired=False
        self.events=queue.Queue()
        self.button=button(bar,"Voice session",self.toggle,"#294847","#a7f2db")
        self.button.pack(side="right",padx=(4,0))
        self.mic=tk.Label(bar,text="Mic off",font=("Segoe UI",9,"bold"),fg="#bfcad4",bg=bar["bg"])
        self.mic.pack(side="right",padx=5)
        self.box=box=tk.Frame(app.panel,bg="#20262c",padx=10,pady=8)
        self.names=tk.StringVar()
        self.site=tk.StringVar()
        self.mode=tk.StringVar(value="No browser")
        self.wake=tk.BooleanVar(value=False)
        self.chat=tk.BooleanVar(value=False)
        self.code=tk.StringVar()
        def label(text):
            tk.Label(box,text=text,anchor="w",bg=box["bg"],fg="#eceff2",
                     font=("Segoe UI",9)).pack(fill="x")
        label("Optional open window titles, separated by |")
        ttk.Entry(box,textvariable=self.names).pack(fill="x",pady=(2,6))
        line=tk.Frame(box,bg=box["bg"])
        line.pack(fill="x")
        menu=ttk.Combobox(line,textvariable=self.mode,width=16,state="readonly",
                          values=("No browser","Isolated Edge","Shared tab"))
        menu.pack(side="left")
        self.url=ttk.Entry(line,textvariable=self.site,state="disabled")
        self.url.pack(side="left",fill="x",expand=True,padx=(5,0))
        self.hint=tk.Label(box,anchor="w",bg=box["bg"],fg="#bfcad4",wraplength=460,justify="left")
        self.hint.pack(fill="x",pady=4)
        self.mode.trace_add("write",lambda *_:self.choose_mode())
        for text,var in (("Wait for “Hey Stark” offline",self.wake),
                         ("General questions with local Ollama",self.chat)):
            tk.Checkbutton(box,text=text,variable=var,anchor="w",bg=box["bg"],fg="#eceff2",
                           activebackground=box["bg"],activeforeground="#ffffff",selectcolor="#15191e").pack(fill="x")
        self.code_box=ttk.Entry(box,textvariable=self.code,state="readonly")
        self.arm_button=button(box,"Review and start",self.review,"#8ee8cc","#0e211c")
        self.arm_button.pack(anchor="e",pady=(6,0))
        self.choose_mode()

    def choose_mode(self):
        mode=self.mode.get()
        self.url.configure(state="normal" if mode=="Isolated Edge" else "disabled")
        self.hint.configure(text={"No browser":"Leave the titles blank for answers only.",
            "Isolated Edge":"Enter one public HTTPS page. Private tabs run in the background.",
            "Shared tab":"Pair one public tab with the Stark extension. Read, find and scroll only."}[mode])
        if not self.peer:
            self.arm_button.configure(text="Pair selected tab" if mode=="Shared tab" else "Review and start")

    def lock(self,locked):
        state="disabled" if locked else "normal"
        for b in (self.app.voice,self.app.voice_run,self.app.plan_button,self.app.entry,
                  self.app.talk_button,self.app.browser_button):
            b.configure(state=state)

    def toggle(self):
        a=self.app
        if self.active:
            a.stop()
            return
        if a.talk_end or a.finish or (getattr(a,"worker",None) and a.worker.is_alive()):
            a.status.set("Finish the current task first.")
            return
        a.stop(keep_warm=True)
        self.active=True
        self.key=threading.Event()
        self.names.set("")
        self.mode.set("No browser")
        self.site.set("")
        self.chat.set(False)
        self.wake.set(False)
        self.arm_button.configure(state="normal")
        self.lock(True)
        self.box.pack(fill="x",pady=(7,0))
        self.button.configure(text="End session")
        a.status.set("Choose the scope. Mic off until you approve. Stop ends the session and clears its memory.")

    def pair(self):
        key=self.key
        if not messagebox.askyesno("Pair one public tab?",
                "Connect only a trusted public HTTPS tab using the Stark extension. "
                "The selected URL is shared locally. The microphone stays off pending review.",
                default="no",parent=self.app.root) or key.is_set():
            return
        self.peer=peer=Shared(key)
        self.code.set(peer.code)
        self.code_box.pack(fill="x",before=self.arm_button,pady=4)
        self.arm_button.configure(state="disabled")
        self.app.status.set("Copy the pairing code into the extension on the chosen tab. Return here to approve.")
        def connect():
            try:
                peer.start()
                self.events.put((key,"paired",peer.start_url))
            except Exception:
                self.events.put((key,"failed","Pairing expired or unavailable. Mic off."))
        threading.Thread(target=connect,daemon=True).start()

    def review(self):
        a=self.app
        key=self.key
        if not self.active or self.session or key.is_set():
            return
        try:
            if not configured_model() or not HELPER.is_file():
                raise AssistantError("Voice sessions need local Whisper and build-speech.cmd.")
            names=[s.strip() for s in self.names.get().split("|") if s.strip()]
            if len(names)>3 or any(dc.sensitive(n) or len(n)>80 or not n.isprintable() for n in names):
                raise AssistantError("Choose up to three non-sensitive native windows.")
            windows=tuple(dc.resolve(n) for n in names)
            if len({t.hwnd for t in windows})!=len(names):
                raise AssistantError("List each window once.")
            if windows and not dc.HELPER.is_file():
                raise AssistantError("Build the accessibility helper first with build-control.cmd.")
            shared=self.mode.get()=="Shared tab"
            site=validate_url(self.site.get().strip()) if self.mode.get()=="Isolated Edge" else ""
            if shared and not self.peer:
                self.pair()
                return
            if bool(self.peer)!=shared or (shared and not self.paired):
                raise AssistantError("End this pairing before changing browser mode.")
            scope=Scope(windows,site,shared,self.wake.get(),self.chat.get())
            info=["Up to 5 minutes and 20 turns. Stark speaks answers and progress aloud. "
                  "Nearby voices can act within this scope. No speaker identification. "
                  "Local microphone input and session memory only. No saved audio or chat history."]
            if scope.wake:
                info.append("Listen offline for Hey Stark. Say it separately. Silence re-arms wake listening.")
            if scope.chat:
                info.append("May start installed Ollama locally. Send general questions and up to two recent "
                            "question-answer pairs to the local model. Its replies may be inaccurate and cannot run actions.")
            if windows:
                info.append("May focus these windows, navigate tabs and trees, show or hide supported display "
                            "options and focus search fields. No typing or submission.")
                info.extend(f"{t.title} ({t.image}, PID {t.pid})" for t in windows)
            if site:
                info.append("Private Edge from "+site+". Same-site scripts and GET requests, exact routine links, "
                            "new private tabs, switching, finding and scrolling. Page text may be read aloud.")
            if shared:
                info.append("Only this shared tab. Read aloud, find and scroll. No other tabs. "
                            "The extension shares the title, control labels, links and matches locally.\n"+self.peer.start_url)
            info.append("Say Stop while listening, or use Ctrl+Shift+K at any time. Manual input during a turn "
                        "ends control. Changes aren't undone. Start?")
            if not messagebox.askyesno("Review local voice session","\n\n".join(info),default="no",parent=a.root):
                return
            if self.key is not key or key.is_set() or not a.root.winfo_viewable():
                return
            self.start(scope)
        except (AssistantError,OSError) as exc:
            a.status.set(str(exc) if isinstance(exc,AssistantError) else "Local speech or pairing unavailable.")

    def start(self,scope):
        a=self.app
        user=c.windll.user32
        user.GetAncestor.restype=w.HWND
        owner=user.GetAncestor(w.HWND(a.root.winfo_id()),2)
        if not owner or dc.foreground()!=owner:
            raise AssistantError("Bring Stark to the foreground and review again.")
        key=self.key
        def post(kind,value):
            self.events.put((key,kind,value))
        self.session=Session(scope,owner,key,post,paired=self.peer)
        self.box.pack_forget()
        self.code.set("")
        self.code_box.pack_forget()
        self.last_heard=""
        self.details=[]
        a.root.attributes("-topmost",True)
        a.status.set("Voice session starting. Stop or Ctrl+Shift+K ends it.")
        a.worker=threading.Thread(target=self.session.run,daemon=False)
        a.worker.start()

    def show_mic(self,mode):
        if getattr(self,"mic_mode",None)==mode:
            return
        self.mic_mode=mode
        name={"wake":"● Hey Stark · mic on","listen":"● Listening · mic on","decode":"Mic off · decoding","off":"Mic off"}[mode]
        self.mic.configure(text=name,fg="#ffba8b" if mode in ("wake","listen") else "#bfcad4")

    def end(self):
        if self.key:
            self.key.set()
        if self.peer and not self.session:
            threading.Thread(target=self.peer.close,daemon=True).start()
        self.active=self.paired=False
        self.key=self.peer=self.session=None
        self.code.set("")
        self.code_box.pack_forget()
        self.box.pack_forget()
        self.last_heard=""
        self.details=[]
        self.app.report_box.pack_forget()
        self.app.report_preview.configure(state="normal")
        self.app.report_preview.delete("1.0","end")
        self.app.report_preview.configure(state="disabled")
        self.show_mic("off")
        self.button.configure(text="Voice session")
        self.lock(False)

    def poll(self):
        a=self.app
        if self.session:
            try:
                self.session.monitor()
            except Exception:
                self.session.halt("Input monitoring unavailable.")
        while not self.events.empty():
            key,kind,data=self.events.get_nowait()
            if key is not self.key:
                continue
            if kind in ("done","failed"):
                self.end()
                a.status.set(data)
                continue
            if key.is_set():
                continue
            if kind=="paired":
                self.code.set("")
                self.code_box.pack_forget()
                self.paired=True
                self.arm_button.configure(text="Review and start",state="normal")
                a.status.set("Paired. Check the selected tab before starting.")
            elif kind=="mic":
                mode,ack=data
                self.show_mic(mode)
                if mode in ("wake","listen"):
                    if not a.root.winfo_viewable():
                        a.stop()
                        return
                    a.status.set("Say “Hey Stark” by itself." if mode=="wake" else "Listening locally. Say Stop to end.")
                    a.root.update_idletasks()
                ack.set()
            elif kind=="heard":
                self.last_heard=data
                self.details=[]
                a.show_report("You   "+data)
            elif kind=="detail":
                self.details.append(data)
            elif kind=="answer":
                a.show_report(("You   "+self.last_heard+"\n\n" if self.last_heard else "")+"Stark   "+data)
                a.status.set("Speaking locally. Microphone off.")
            elif kind=="progress":
                a.status.set(data)
