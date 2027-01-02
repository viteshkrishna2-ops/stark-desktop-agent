"""Inline, bounded voice approvals. Only an exact local voice preset may be remembered."""
import ctypes as c
from ctypes import wintypes as w
import queue
import threading
import time
import tkinter as tk
from tkinter import ttk

import desktop_control as dc
import voice_consent
import microphone
from browser_share import Shared
from conversation import Session
from session_voice import HELPER
from stark_ui import COLORS, px, set_button_enabled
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
        self.request=None
        self.preferences(voice_consent.load() or Scope())
        self.consent=tk.Frame(app.buttons,bg=COLORS["bg"])
        self.decline=button(self.consent,"Cancel",app.stop)
        self.decline.pack(side="left")
        self.once=button(self.consent,"Allow once",self.approve,COLORS["accent_soft"],COLORS["accent"])
        self.once.pack(side="left",padx=5)
        self.save=button(self.consent,"Remember & start",lambda:self.approve(remember=True),
                         COLORS["mint"],COLORS["accent_ink"])
        scale=getattr(app,"ui_scale",1.0)
        self.scale=scale
        self.button=button(bar,"Scope & permissions…",self.toggle,COLORS["accent_soft"],COLORS["accent"])
        try:
            self.button._stark_hover="#1E4652"
            self.button._stark_ring="#2B6778"
            self.button.configure(highlightbackground="#2B6778")
        except Exception:
            pass
        self.button.pack(side="left",padx=(0,px(scale,6)))
        mic_host=getattr(app,"mic_host",bar)
        self.mic_pill=tk.Frame(
            mic_host,
            bg=COLORS["inset"],
            highlightthickness=1,
            highlightbackground=COLORS["border_hi"],
            padx=px(scale,9),
            pady=px(scale,4),
        )
        self.mic_pill.pack(side="right",padx=(0,px(scale,8)))
        self.mic=tk.Label(
            self.mic_pill,
            text="Mic off",
            font=("Segoe UI Semibold",8),
            fg=COLORS["text_dim"],
            bg=COLORS["inset"],
        )
        self.mic.pack()
        drawer_parent=getattr(app,"drawer_host",app.panel)
        self.box=box=tk.Frame(
            drawer_parent,
            bg=COLORS["surface"],
            padx=px(scale,12),
            pady=px(scale,10),
            highlightthickness=1,
            highlightbackground=COLORS["border_hi"],
        )
        self.names=tk.StringVar()
        self.site=tk.StringVar()
        self.mode=tk.StringVar(value="No browser")
        self.wake=tk.BooleanVar(value=False)
        self.interrupt=tk.BooleanVar(value=False)
        self.calibration=(None,False)
        self.calibrated_device=None
        self.chat=tk.BooleanVar(value=False)
        self.code=tk.StringVar()

        hdr=tk.Frame(box,bg=COLORS["surface"])
        hdr.pack(fill="x",pady=(0,px(scale,8)))
        tk.Label(
            hdr,
            text="VOICE SESSION SCOPE",
            font=("Segoe UI Semibold",8),
            bg=COLORS["surface"],
            fg=COLORS["accent"],
        ).pack(side="left")
        tk.Label(
            hdr,
            text="MIC OFF UNTIL APPROVED",
            font=("Segoe UI",8),
            bg=COLORS["surface"],
            fg=COLORS["text_muted"],
        ).pack(side="right")

        def label(text):
            tk.Label(
                box,
                text=text,
                anchor="w",
                bg=COLORS["surface"],
                fg=COLORS["text_dim"],
                font=("Segoe UI",9),
            ).pack(fill="x")

        label("Optional open window titles, separated by |")
        ttk.Entry(box,textvariable=self.names,style="Stark.TEntry").pack(
            fill="x",pady=(px(scale,3),px(scale,8))
        )
        line=tk.Frame(box,bg=COLORS["surface"])
        line.pack(fill="x")
        menu=ttk.Combobox(
            line,
            textvariable=self.mode,
            width=16,
            state="readonly",
            style="Stark.TCombobox",
            values=("No browser","Isolated Edge","Shared tab"),
        )
        menu.pack(side="left")
        self.url=ttk.Entry(line,textvariable=self.site,state="disabled",style="Stark.TEntry")
        self.url.pack(side="left",fill="x",expand=True,padx=(px(scale,6),0))
        self.hint=tk.Label(
            box,
            anchor="w",
            bg=COLORS["surface"],
            fg=COLORS["text_muted"],
            wraplength=px(scale,480),
            justify="left",
            font=("Segoe UI",8),
        )
        self.hint.pack(fill="x",pady=(px(scale,5),px(scale,6)))
        box.bind(
            "<Configure>",
            lambda e: self.hint.configure(wraplength=max(px(scale,240),e.width-px(scale,28))),
        )
        self.mode.trace_add("write",lambda *_:self.choose_mode())
        for text,var in (("Wait for “Hey Stark” offline",self.wake),
                         ("Listen for interruptions during replies",self.interrupt),
                         ("General questions with local Ollama",self.chat)):
            cb=tk.Checkbutton(
                box,
                text=text,
                variable=var,
                anchor="w",
                bg=COLORS["surface"],
                fg=COLORS["text"],
                activebackground=COLORS["surface"],
                activeforeground="#ffffff",
                selectcolor=COLORS["inset"],
                font=("Segoe UI",9),
                relief="flat",
                bd=0,
                takefocus=1,
                highlightthickness=2,
                highlightbackground=COLORS["surface"],
                highlightcolor=COLORS["focus"],
                cursor="hand2",
                pady=px(scale,2),
            )
            cb.bind("<FocusIn>",lambda _e,w=cb:w.configure(highlightbackground=COLORS["focus"]))
            cb.bind("<FocusOut>",lambda _e,w=cb:w.configure(highlightbackground=COLORS["surface"]))
            cb.pack(fill="x")
        self.code_box=ttk.Entry(box,textvariable=self.code,state="readonly",style="Stark.TEntry")
        self.controls=footer=tk.Frame(box,bg=COLORS["surface"])
        self.check_button=button(footer,"Mic check",self.check,COLORS["accent_soft"],COLORS["accent"])
        self.check_button.pack(side="left")
        footer.pack(fill="x",pady=(px(scale,8),0))
        self.arm_button=button(footer,"Review and start",self.review,COLORS["mint"],COLORS["accent_ink"])
        try:
            self.arm_button._stark_hover=COLORS["mint_hover"]
        except Exception:
            pass
        self.arm_button.pack(side="right")
        self.choose_mode()

    def choose_mode(self):
        mode=self.mode.get()
        self.url.configure(state="normal" if mode=="Isolated Edge" else "disabled")
        self.hint.configure(text={"No browser":"Leave the titles blank for answers only.",
            "Isolated Edge":"Enter one public HTTPS page. Private tabs run in the background.",
            "Shared tab":"Pair one trusted public tab. The extension shares its URL locally. Mic off until approval."}[mode])
        if not self.peer:
            self.arm_button.configure(text="Pair selected tab" if mode=="Shared tab" else "Review and start")

    def lock(self,locked):
        enabled=not locked
        for b in (self.app.voice,self.app.voice_run,self.app.plan_button,
                  self.app.talk_button,self.app.browser_button):
            set_button_enabled(b,enabled)
        self.app.entry.configure(state="normal" if enabled else "disabled")
        self.app.quick_bar.entry.configure(state="normal" if enabled else "disabled")
        if hasattr(self.app,"sync_visual_state"):
            self.app.sync_visual_state()

    def quick_start(self):
        self.toggle(quick=True)

    def preferences(self,scope):
        self.app.wake_pref.set(scope.wake)
        self.app.interrupt_pref.set(scope.interrupt)
        self.app.chat_pref.set(scope.chat)

    def forget(self):
        self.app.stop()
        self.preferences(Scope())
        try:
            voice_consent.forget()
            self.app.status.set("Voice consent cleared. Mic off. The next session needs approval.")
        except OSError:
            self.app.status.set("Could not clear the saved preference. Check local app data access.")

    def toggle(self,*,quick=False):
        a=self.app
        if self.active:
            a.stop()
            return
        if a.talk_end or a.finish or (getattr(a,"worker",None) and a.worker.is_alive()):
            a.status.set("Finish the current task first.")
            return
        if a.quick_mode:
            a.set_quick_mode(False)
        a.stop(keep_warm=True)
        self.active=True
        self.key=threading.Event()
        self.names.set("")
        self.mode.set("No browser")
        self.site.set("")
        self.chat.set(a.chat_pref.get())
        self.wake.set(a.wake_pref.get())
        self.interrupt.set(a.interrupt_pref.get())
        self.check_button.configure(state="normal")
        self.arm_button.configure(state="normal")
        self.lock(True)
        self.button.configure(text="End session")
        a.set_settings(False)
        if quick:
            self.review(quick=True)
            if self.active and not self.session and not self.request:
                self.end()
            return
        self.box.pack(fill="x",pady=(px(self.scale,8),0))
        a._fit_height()
        a.status.set("Choose the scope. Mic off until you approve. Stop ends the session and clears its memory.")

    def pair(self):
        key=self.key
        if key.is_set():
            return
        self.peer=peer=Shared(key)
        self.code.set(peer.code)
        self.code_box.pack(fill="x",before=self.controls,pady=4)
        self.check_button.configure(state="disabled")
        self.app._fit_height()
        self.arm_button.configure(state="disabled")
        self.app.status.set("Copy the pairing code into the extension on the chosen tab. Return here to approve.")
        def connect():
            try:
                peer.start()
                self.events.put((key,"paired",peer.start_url))
            except Exception:
                self.events.put((key,"failed","Pairing expired or unavailable. Mic off."))
        threading.Thread(target=connect,daemon=True).start()

    def check(self):
        key=self.key
        if not self.active or self.peer or self.session or self.request or key.is_set():
            return
        a=self.app
        if not configured_model() or not HELPER.is_file():
            a.status.set("Mic check needs local Whisper and build-speech.cmd.")
            return
        self.offer(Scope(),
                "Input: "+(microphone.default_input() or (None,"Windows default"))[1]+". "
                "Stay quiet for two seconds. Follow the prompts to say Hey Stark and then "
                "What is seven into six? No tasks run. No audio or transcripts saved. "
                "Only the noise threshold and wake setting last until exit. Ctrl+Shift+K stops the test.",
                checking=True)

    def offer(self,scope,body,*,checking=False):
        self.request=(scope,checking,time.monotonic()+90)
        a=self.app
        self.box.pack_forget()
        self.once.configure(text="Start mic check" if checking else "Allow once")
        self.save.pack_forget()
        if checking:
            title="Check the microphone locally?"
        elif voice_consent.local_only(scope):
            title="Allow local voice answers? No apps or tabs."
            self.save.pack(side="right")
            body+="\n\nRemember saves only these voice options on this PC. Each use still needs a mic press. Clear in Settings."
        else:
            title="Review access for this session only. Scroll for details."
        a.status.set(title+" Mic off.")
        a.show_report(body)
        self.consent.pack(fill="x",pady=(6,0))
        self.decline.focus_set()
        a._fit_height()

    def approve(self,*,remember=False):
        if not self.request or not self.active or self.key.is_set() or self.session:
            return
        scope,checking,until=self.request
        if remember and (checking or not voice_consent.local_only(scope)):
            return
        try:
            if (time.monotonic()>=until or
                    any(dc.resolve(w.title)!=w for w in scope.windows)):
                raise AssistantError("Voice review expired or a window changed. Review again.")
            self.start(scope,checking=checking,remember=remember)
        except (AssistantError,OSError) as exc:
            self.end()
            self.app.status.set(str(exc) if isinstance(exc,AssistantError) else
                                "Could not save voice settings. Mic off. Try Allow once.")

    def review(self,*,quick=False):
        a=self.app
        key=self.key
        if not self.active or self.session or self.request or key.is_set():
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
            scope=Scope(windows,site,shared,self.wake.get(),self.chat.get(),self.interrupt.get())
            if quick and voice_consent.local_only(scope) and voice_consent.load()==scope:
                self.start(scope)
                return
            info=["Use this mic for up to 5 minutes or 20 turns. Answers and progress play aloud. "
                  "Nearby voices can give commands. No audio or chat history saved. "
                  "Ctrl+Shift+K stops control. Manual input ends active turns. Changes remain."]
            if scope.wake:
                info.append("Listen offline for Hey Stark. Say it separately. Silence re-arms wake listening.")
            if scope.interrupt:
                info.append("Keep the microphone on during replies and progress for Stop or Stark stop "
                            "(end session) and Hey Stark or Stark listen (cut speech). Use headphones. "
                            "Wait for Listening before giving the next command.")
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
            self.offer(scope,"\n\n".join(info))
        except (AssistantError,OSError) as exc:
            a.status.set(str(exc) if isinstance(exc,AssistantError) else "Local speech or pairing unavailable.")

    def start(self,scope,*,checking=False,remember=False):
        a=self.app
        user=c.windll.user32
        user.GetAncestor.restype=w.HWND
        owner=user.GetAncestor(w.HWND(a.root.winfo_id()),2)
        if not a.root.winfo_viewable() or not owner or dc.foreground()!=owner:
            raise AssistantError("Bring Stark to the foreground and review again.")
        if remember:
            voice_consent.remember(scope)
            self.preferences(scope)
        self.request=None
        self.consent.pack_forget()
        a.report_box.pack_forget()
        a.report_preview.configure(state="normal")
        a.report_preview.delete("1.0","end")
        a.report_preview.configure(state="disabled")
        a.mic_button.focus_set()
        key=self.key
        def post(kind,value):
            self.events.put((key,kind,value))
        self.session=Session(scope,owner,key,post,paired=self.peer)
        if self.calibrated_device!=self.session.device:
            self.calibration=(None,False)
        if not checking:
            self.session.audio.floor,self.session.audio.alternate=self.calibration
        self.box.pack_forget()
        self.code.set("")
        self.code_box.pack_forget()
        self.last_heard=""
        self.details=[]
        a.root.attributes("-topmost",True)
        a.status.set("Voice session starting. Stop or Ctrl+Shift+K ends it.")
        a._fit_height()
        a.worker=threading.Thread(target=self.session.mic_check if checking else self.session.run,daemon=False)
        a.worker.start()

    def show_mic(self,mode):
        if getattr(self,"mic_mode",None)==mode:
            return
        self.mic_mode=mode
        styles={
            "wake":("● Hey Stark · mic on",COLORS["amber"],COLORS["amber_soft"],"#6E572E"),
            "listen":("● Listening · mic on",COLORS["coral"],COLORS["coral_soft"],"#8A5033"),
            "decode":("Mic off · decoding",COLORS["blue"],COLORS["blue_soft"],"#335B8C"),
            "off":("Mic off",COLORS["text_dim"],COLORS["inset"],COLORS["border_hi"]),
        }
        styles["interrupt"]=("● Interrupt · mic on",COLORS["amber"],COLORS["amber_soft"],"#6E572E")
        name,fg,bg,border=styles.get(mode,("● Mic check · mic on",COLORS["coral"],COLORS["coral_soft"],"#8A5033"))
        self.mic.configure(text=name,fg=fg,bg=bg)
        self.mic_pill.configure(bg=bg,highlightbackground=border)
        if hasattr(self.app,"sync_visual_state"):
            self.app.sync_visual_state()

    def end(self):
        if self.key:
            self.key.set()
        if self.peer and not self.session:
            threading.Thread(target=self.peer.close,daemon=True).start()
        self.active=self.paired=False
        self.request=None
        self.consent.pack_forget()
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
        self.button.configure(text="Scope & permissions…")
        self.lock(False)
        self.app._fit_height(shrink_width=True)

    def poll(self):
        a=self.app
        if self.request and time.monotonic()>=self.request[2]:
            self.end()
            a.status.set("Voice review expired. Mic off.")
        if self.session:
            try:
                self.session.monitor()
            except Exception:
                self.session.halt("Input monitoring unavailable.")
            # Browser disposal can outlast the speech worker. Don't leave a
            # live microphone badge on screen while a cancelled tab closes.
            if self.key.is_set():
                self.show_mic("off")
                a.status.set(self.session.reason)
        while not self.events.empty():
            key,kind,data=self.events.get_nowait()
            if key is not self.key:
                continue
            if kind=="launch_review":
                # Only open the regular manual review. Never use automatic voice launch.
                from chrome_launch import parse_launch
                if data not in ("open calculator","open notepad","open character map") and not parse_launch(data):
                    continue
                self.end()
                a.goal.set(data)
                token=a.cancel=threading.Event()
                def review_when_idle(goal=data):
                    if a.closed or token.is_set() or a.cancel is not token or self.active or a.goal.get()!=goal:
                        return
                    if a.worker.is_alive():
                        a.root.after(60,review_when_idle)
                    else:
                        a.begin()
                review_when_idle()
                continue
            if kind in ("done","failed"):
                self.end()
                a.status.set(data)
                continue
            if key.is_set():
                if kind=="checked":
                    reason=self.session.reason
                    self.end()
                    a.status.set(reason)
                continue
            if kind=="checked":
                floor,alternate,message,passed=data
                if passed:
                    self.calibration=(floor,alternate)
                    self.calibrated_device=self.session.device
                self.end()
                a.status.set(message)
            elif kind=="paired":
                self.code.set("")
                self.code_box.pack_forget()
                self.paired=True
                self.arm_button.configure(text="Review and start",state="normal")
                a.status.set("Paired. Check the selected tab before starting.")
            elif kind=="mic":
                mode,ack=data
                self.show_mic(mode)
                if mode not in ("off","decode"):
                    if not a.root.winfo_viewable():
                        a.stop()
                        return
                    a.status.set({"wake":"Say “Hey Stark” by itself.",
                        "listen":"Listening locally. Say Stop to end.",
                        "interrupt":"Say “Stark, listen” to interrupt or “Stark, stop” to end.",
                        "quiet":"Mic check · Stay quiet for two seconds.",
                        "phrase":"Mic check · Say “Hey Stark” once. Wait for the next prompt.",
                        "test":"Mic check · Say “What is seven into six?” No action will run."}[mode])
                    a.root.update_idletasks()
                elif mode=="decode":
                    a.status.set("Recognizing locally. Mic off.")
                elif a.status.get().startswith(("Say “Stark, listen”","Mic check ·")):
                    a.status.set("Mic off. Waiting for the next step.")
                ack.set()
            elif kind=="heard":
                self.last_heard=data
                self.details=[]
                a.show_report("You   "+data)
            elif kind=="detail":
                self.details.append(data)
            elif kind=="answer":
                a.show_report(("You   "+self.last_heard+"\n\n" if self.last_heard else "")+"Stark   "+data)
                a.status.set("Speaking locally.")
            elif kind=="progress":
                a.status.set(data)
