"""Tkinter desktop UI. Optional desktop and transcription libraries load only on demand."""

from __future__ import annotations

import ctypes
import sys
from screen import prepare, window_info, check_pointer
from voice import transcribe, windows_speech
from runtime import check_model, start_server
from model_profile import MODEL
import status_rows
from navigation import Desktop
from workflow import Workflow, parse
from scope import Grant, check_steps, SECONDS
from dictation import dictation_step, TASK_LIMIT
from editor import observe, verify_result, capture_editor
import re
import os
import queue
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

from desktop_focus import (
    focus_target_window,
    foreground_window_info,
    validate_target_window,
    windows_user32,
)
from local_assistant import (
    ActionPlan,
    AssistantError,
    describe_action,
    execute_desktop_action,
    propose_actions,
    run_approved_actions,
)


PRACTICE_TASK = ('Open browser then type "Shopping list" then click Preview then scroll down '
                 'then open Guide tab then type "Milk" then switch to Notes tab then scroll up')
MODEL_TIMEOUT_DEFAULT_SECONDS = 120
MODEL_TIMEOUT_MAX_SECONDS = 900
RECORDING_SECONDS = 15


class DesktopAssistant:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.practice = "--practice" in sys.argv
        self.disposable = "--disposable" in sys.argv
        self.root.title("Stark - Workflow Test" if self.disposable else "Stark")
        self.root.minsize(520, 495)
        self.root.attributes("-topmost", True)
        self.locked = "--simulate-only" in sys.argv or "--self-test" in sys.argv
        self.voice_finish = threading.Event()
        self.messages: queue.Queue = queue.Queue()
        self.stop_event = threading.Event()
        self.voice_cancel = threading.Event()
        self.voice_cancel.set()
        self.busy = False
        self.execution_active = False
        self.request_id = 0
        self.editor = self.last_edit = None
        self.workflow = self.grant = None
        self.plan = ActionPlan()
        self.screen_size = (0, 0)
        self.target_hwnd: int | None = None
        self.target_title = ""
        self._build_ui()
        if self.practice:
            self.root.title("Stark - Browser Preview")
            self.task.insert("1.0", PRACTICE_TASK)
            self.capture_button.configure(text="Review next step")
            self.voice_button.configure(state="disabled")
            self.status.set("Private Edge practice. Dry run is on. Review browser launch first.")
        self.assistant_hwnd = int(root.winfo_id())
        self.root.after(100, self._poll_messages)
        if not self.practice:
            self.diagnostics()

    def _build_ui(self):
        bg, card, fg, muted, mint = "#10171f", "#1b2835", "#edf5fa", "#adc1ce", "#63e3be"
        self.root.configure(bg=bg)
        self.root.option_add("*Font", "{Segoe UI} 10")
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(".", background=bg, foreground=fg, font=("Segoe UI", 10))
        style.configure("TButton", background=card, borderwidth=0, padding=(12,8))
        style.map("TButton", background=[("active","#314758")],
                  foreground=[("disabled","#71828e")])
        for name, shade in [("Go",mint),("Stop","#ff958c")]:
            style.configure(name+".TButton", background=shade, foreground=bg,
                            font=("Segoe UI",10,"bold"))
            style.map(name+".TButton", background=[("disabled",card),("active","#e1f4ef")])
        style.configure("TCheckbutton", indicatorbackground=card)
        style.map("TCheckbutton", background=[("active",bg)],
                  indicatorbackground=[("selected",mint)], foreground=[("disabled",muted)])
        style.configure("TEntry", fieldbackground=card, foreground=fg, insertcolor=fg)
        style.configure("Horizontal.TProgressbar", background=mint, troughcolor=card,
                        borderwidth=0, thickness=5)
        body = ttk.Frame(self.root, padding=(20,15))
        body.pack(fill="both", expand=True)
        header = ttk.Frame(body)
        header.pack(fill="x")
        ttk.Label(header, text="Stark", font=("Segoe UI",20,"bold")).pack(side="left")
        ttk.Label(header, text="  /  LOCAL", foreground=mint,
                  font=("Segoe UI",9,"bold")).pack(side="left")
        self.stop_button = ttk.Button(header, text="Stop   Esc", command=self.stop,
                                     style="Stop.TButton")
        self.stop_button.pack(side="right")
        self.pin = tk.BooleanVar(value=True)
        ttk.Checkbutton(header, text="Float", variable=self.pin,
                        command=lambda: self.root.attributes("-topmost",self.pin.get())
                        ).pack(side="right",padx=12)
        self.root.bind("<Escape>", lambda _: self.stop())
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        options = dict(bg=card,fg=fg,insertbackground=mint,relief="flat",
                       wrap="word",padx=12,pady=10,width=54,selectbackground="#34516b")
        ttk.Label(body,text="Private Edge practice | Notes and Guide" if self.practice else "Try Open Notepad and type hello then open Calculator",foreground=muted).pack(anchor="w",pady=(12,5))
        ttk.Label(body, text="Approve the browser first. Then review one step or the remaining task." if self.practice else "Local Notepad readback. Optional task review for private practice tabs.",
                  foreground=muted).pack(anchor="w")
        self.task = tk.Text(body,height=3,**options)
        self.task.pack(fill="x")
        row = ttk.Frame(body)
        row.pack(fill="x",pady=(8,4))
        self.capture_button = ttk.Button(row,text="Capture & propose",style="Go.TButton",
                                         command=self.start_proposal)
        self.capture_button.pack(side="left")
        self.voice_button = ttk.Button(row,text="Speak",command=self.toggle_recording)
        self.voice_button.pack(side="left",padx=6)
        settings = ttk.Frame(body)

        def toggle():
            if settings.winfo_manager():
                settings.pack_forget()
            else:
                settings.pack(fill="x",after=row,pady=4)

        if not self.practice:
            ttk.Button(row,text="Settings",command=toggle).pack(side="right")
        else:
            self.voice_button.pack_forget()
        settings.columnconfigure(1,weight=1)
        for i,(key,label,value) in enumerate([
            ("endpoint","Loopback URL","http://localhost:11434"),
            ("model","Vision model",MODEL),
            ("timeout","Timeout (s)",str(MODEL_TIMEOUT_DEFAULT_SECONDS))]):
            ttk.Label(settings,text=label).grid(row=i,column=0,sticky="w",padx=4)
            entry = ttk.Entry(settings)
            entry.insert(0,value)
            entry.grid(row=i,column=1,sticky="ew",pady=2)
            setattr(self,key,entry)
        ttk.Button(settings,text="Check setup",command=self.diagnostics).grid(row=3,column=0,pady=4)
        ttk.Button(settings,text="Start local Ollama",command=self.start_local).grid(row=3,column=1,sticky="w")
        safety = ttk.Frame(body)
        safety.pack(fill="x",pady=8)
        self.dry_run = tk.BooleanVar(value=True)
        self.crop = tk.BooleanVar(value=True)
        self.mode = ttk.Checkbutton(safety, text="Dry run only" if self.locked else "Dry run",
                                    variable=self.dry_run,command=self.change_mode)
        self.mode.pack(side="left")
        self.scope = ttk.Checkbutton(safety,text="Crop to active window",variable=self.crop)
        if not self.practice:
            self.scope.pack(side="left",padx=10)
        self.progress_text = tk.StringVar(value=f"0 / {TASK_LIMIT} steps")
        ttk.Label(safety,textvariable=self.progress_text,foreground=muted).pack(side="right")
        self.progress = ttk.Progressbar(body,maximum=TASK_LIMIT)
        self.progress.pack(fill="x")
        self.status = tk.StringVar(value="Dry run - Review proposals without sending input.")
        self.proposal = tk.StringVar(value="No pending action")
        ttk.Label(body,textvariable=self.status,wraplength=465,foreground=muted
                  ).pack(anchor="w",pady=(10,4))
        ttk.Label(body,textvariable=self.proposal,wraplength=465,font=("Segoe UI",11,"bold")
                  ).pack(anchor="w")
        controls = ttk.Frame(body)
        controls.pack(fill="x",pady=(8,12))
        self.approve_button = ttk.Button(controls,text="Simulate step",command=self.approve_action,
                                         state="disabled")
        self.approve_button.pack(side="left")
        self.reject_button = ttk.Button(controls,text="Reject",command=self.reject_action,state="disabled")
        self.reject_button.pack(side="left",padx=6)
        self.scope_button = ttk.Button(controls, text="Review practice task", command=self._review_scope)
        ttk.Button(controls,text="New task",command=self.reset_task).pack(side="right")
        self.log = tk.Text(body,height=4,state="disabled",**options)
        self.log.pack(fill="both",expand=True)
        self._set_busy(False)

    def start_local(self):
        try:
            start_server()
            self.root.after(2200,self.diagnostics)
        except Exception as exc:
            self._append_log(str(exc))

    def diagnostics(self):
        url, model = self.endpoint.get().strip(), self.model.get().strip()
        def worker():
            try:
                import pyautogui
                from PIL import ImageGrab
                self.messages.put(("note","Desktop driver ready | Capture requires a task."))
            except Exception as exc:
                self.messages.put(("note",f"Capture unavailable: {exc}"))
            try:
                check_model(url,model)
                self.messages.put(("note",f"Ollama ready | {model}"))
            except OSError:
                self.messages.put(("note","Ollama offline | Settings > Start local Ollama"))
            except Exception as exc:
                self.messages.put(("note",str(exc)))
            try:
                if os.environ.get("LOCAL_ASSISTANT_WHISPER_MODEL"):
                    from voice import whisper_model
                    whisper_model(os.environ["LOCAL_ASSISTANT_WHISPER_MODEL"])
                    name = "Whisper"
                else:
                    name = windows_speech(threading.Event(),threading.Event(),0,"check")
                self.messages.put(("note",f"Offline speech | {name}"))
            except Exception as exc:
                self.messages.put(("note",f"Voice unavailable: {exc}"))
        threading.Thread(target=worker,daemon=True).start()

    def change_mode(self):
        if self.locked or (not self.dry_run.get() and not messagebox.askyesno(
                "Enable live mode?", "Allow reviewed actions in private offline Edge practice tabs?"
                if getattr(self, "practice", False) else "Each approved step can change the active app. Enable live mode?")):
            self.dry_run.set(True)
        self.approve_button.configure(text="Simulate step" if self.dry_run.get() else "Approve this action")
        self.status.set("Dry run - No input" if self.dry_run.get() else "Live - Each approval sends input")

    def reset_task(self):
        if hasattr(self, 'new_task'):
            return self.new_task()
        if self.execution_active:
            return
        self.stop()
        self.editor = self.last_edit = None
        self.workflow = self.grant = None
        self.plan = ActionPlan()
        self.task.delete("1.0","end")
        self.log.configure(state="normal")
        self.log.delete("1.0","end")
        self.log.configure(state="disabled")
        self._set_busy(False)
        if getattr(self, "practice", False):
            self.task.insert("1.0", PRACTICE_TASK)

    def close(self):
        self.stop()
        self.root.destroy()

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        unavailable = busy or self.execution_active
        state = "disabled" if unavailable else "normal"
        for item in (self.task,self.capture_button,self.scope,self.endpoint,self.model,self.timeout):
            item.configure(state=state)
        self.mode.configure(state="disabled" if self.locked else state)
        self.voice_button.configure(state="disabled" if getattr(self, "practice", False)
                                    else state if self.voice_cancel.is_set() else "normal")
        if self.workflow is None:
            self.progress.configure(maximum=TASK_LIMIT)
        self.progress["value"] = self.plan.action_count
        self.progress_text.set(f"{self.plan.action_count} / {TASK_LIMIT} steps")

    def _restore_window(self) -> None:
        if self.root.state() == "withdrawn":
            self.root.deiconify()
            self.root.lift()

    def start_proposal(self) -> None:
        task = self.task.get("1.0", "end").strip()
        if not task:
            messagebox.showwarning("Task required", "Enter a task before capturing the screen.")
            return
        try:
            timeout_seconds = int(self.timeout.get())
        except ValueError:
            messagebox.showwarning("Invalid timeout", "Timeout must be a whole number of seconds.")
            return
        if not 1 <= timeout_seconds <= MODEL_TIMEOUT_MAX_SECONDS:
            messagebox.showwarning(
                "Invalid timeout",
                f"Choose a timeout from 1 to {MODEL_TIMEOUT_MAX_SECONDS} seconds.",
            )
            return
        if self.busy or self.execution_active:
            return
        self.simulating = self.locked or self.dry_run.get()
        self.use_crop = self.crop.get()
        if task != self.plan.task:
            if self.workflow:
                self.workflow.close_browser()
            self.workflow = self.grant = None
            self.last_edit = None
        self.plan.set_task(task)
        if self.plan.action_count >= TASK_LIMIT:
            messagebox.showwarning(
                "Action limit reached",
                "This task reached its action limit. Edit the task to start a new run.",
            )
            return
        self.stop_event = threading.Event()
        run_stop_event = self.stop_event
        self.request_id += 1
        request_id = self.request_id
        started_at = time.monotonic()
        self.plan.clear()
        self.approve_button.configure(state="disabled")
        self.reject_button.configure(state="disabled")
        try:
            if getattr(self, "reviewed_task", task) != task:
                raise AssistantError("Task changed. Reopen the launcher to review the new goal.")
            steps = parse(task)
            if hasattr(self, "reviewed_task") and not steps:
                raise AssistantError("This launcher cannot capture the screen.")
            if getattr(self, "practice", False):
                from scope import BROWSER_KINDS
                if not steps or any(step.kind not in BROWSER_KINDS for step in steps):
                    raise AssistantError("Browser preview accepts only offline practice-page tasks.")
            if steps:
                if self.workflow is None:
                    self.workflow = Workflow(task)
                self._workflow_step(False)
                return
        except AssistantError as error:
            self.proposal.set("No action proposed.")
            self.status.set(str(error))
            return
        self.proposal.set("Assistant hidden while capturing the target screen...")
        self.status.set("Capturing the foreground app; press Stop when the window returns.")
        self._set_busy(True)
        self.assistant_hwnd = int(self.root.winfo_id())
        self.root.withdraw()
        self.root.after(
            200,
            lambda: self._capture_screen(
                request_id,
                task,
                timeout_seconds,
                self.assistant_hwnd,
                started_at,
                run_stop_event,
            ),
        )

    def _capture_screen(
        self,
        request_id: int,
        task: str,
        timeout_seconds: int,
        assistant_hwnd: int,
        started_at: float,
        stop_event: threading.Event,
    ) -> None:
        def worker() -> None:
            try:
                if stop_event.is_set():
                    return
                import pyautogui

                target_hwnd = None
                target_title = ""
                if os.name == "nt":
                    user32 = windows_user32()
                    target_hwnd, target_title = foreground_window_info(user32)
                    validate_target_window(user32, target_hwnd, assistant_hwnd)
                editor = None
                if os.name == "nt" and re.match(
                        r"(?:in (?:a |an )?(?:blank )?notepad(?: document)?,\s*)?(?:type|write|insert|replace)\b",
                        task, re.I):
                    editor = observe(user32, target_hwnd)
                if re.match(r"append\b", task, re.I):
                    named = re.fullmatch(r'append "[^"]+" to "([^"]+)"', task, re.I)
                    if named and target_title.lstrip("*") != named[1] + " - Notepad":
                        raise AssistantError("Wrong Notepad tab. Focus the named document and retry.")
                    if os.name != "nt":
                        raise AssistantError("Append requires Windows Notepad.")
                    editor = observe(user32, target_hwnd)
                    if editor is None:
                        raise AssistantError("Focus the target Notepad document.")
                screenshot = (capture_editor(user32, target_hwnd, editor, pyautogui.size())
                              if editor is not None else pyautogui.screenshot())
                width, height = screenshot.size
                identity = (0, (0,0,width,height))
                if os.name == "nt":
                    if user32.GetForegroundWindow() != target_hwnd:
                        raise AssistantError("Focus changed. Capture again.")
                    identity = window_info(user32, target_hwnd, screenshot.size)
                frame, image_png = prepare(screenshot, identity, self.use_crop)
                if not stop_event.is_set():
                    self.messages.put(
                        (
                            "captured",
                            (
                                request_id,
                                task,
                                timeout_seconds,
                                image_png,
                                frame,
                                width,
                                height,
                                target_hwnd,
                                target_title,
                                started_at, editor,
                            ),
                        )
                    )
            except Exception as exc:
                self.messages.put(("error", (request_id, f"Screen capture failed: {exc}")))

        threading.Thread(target=worker, daemon=True).start()

    def _request_proposal(
        self,
        request_id: int,
        task: str,
        timeout_seconds: int,
        image_png: bytes,
        frame,
        width: int,
        height: int,
        started_at: float,
        stop_event: threading.Event,
    ) -> None:
        endpoint = self.endpoint.get().strip()
        model = self.model.get().strip()
        editor = self.editor
        simulating = self.simulating
        history = tuple(self.plan.history)

        def worker() -> None:
            try:
                actions = dictation_step(task, history, editor)
                if actions is not None and editor is None and not simulating:
                    raise AssistantError("Live dictation requires a supported Notepad editor.")
                if actions is None:
                    check_model(endpoint,model)
                    if stop_event.is_set():
                        return
                    actions = propose_actions(
                        endpoint, model, task, image_png, *frame.model_size,
                        timeout=timeout_seconds, history=history, stop_event=stop_event,
                    )
                    if status_rows.REQUEST.fullmatch(task.strip()):
                        self.messages.put(("status_preview", (request_id, actions[0]["text"])))
                        return
                actions = [frame.project(a) for a in actions]
                if not stop_event.is_set():
                    elapsed = time.monotonic() - started_at
                    self.messages.put(
                        ("proposal", (request_id, actions, width, height, elapsed))
                    )
            except Exception as exc:
                self.messages.put(
                    ("error", (request_id, f"Proposal failed: {exc}"))
                )

        threading.Thread(target=worker, daemon=True).start()

    def _show_next_action(self) -> None:
        if self.stop_event.is_set():
            return
        action = self.plan.next_action
        if action is None:
            self.proposal.set("No action proposed. The task is retained.")
            self.status.set("Capture a fresh screen to request the next proposal.")
            self._set_busy(False)
            return
        target = f" in {self.target_title[:100]}" if self.target_title else ""
        self.proposal.set(f"Next action: {describe_action(action)}")
        self.status.set(
            f"Review action for {self.plan.action_count + 1}/{TASK_LIMIT}{target} "
            f"(proposal {self.proposal_latency:.2f}s)."
        )
        self.approve_button.configure(state="normal")
        self.reject_button.configure(state="normal")

    def _review_scope(self):
        flow = self.workflow
        if (not flow or not flow.review or self.execution_active or not self.review_ready
                or self.locked or self.simulating or self.dry_run.get() or self.stop_event.is_set()):
            return
        try:
            snapshot = (flow.steps, flow.index, flow.review, flow.browser)
            check_steps(flow.steps[flow.index:])
            labels = "\n".join(f"{i}. {s.label()}" for i, s in enumerate(flow.steps[flow.index:], 1))
            summary = ("Only this private Edge session. Offline Notes and Guide only.\n"
                       f"{len(flow.steps)-flow.index} steps, {SECONDS} seconds, one run. Stop cancels.\n"
                       "No other pages, desktop input, submissions or saving.\n\n" + labels)
            if not messagebox.askyesno("Approve this practice task?", summary,
                                       parent=self.root, default="no"):
                return
            if (flow is not self.workflow or self.stop_event.is_set() or self.dry_run.get()
                    or self.locked or self.simulating
                    or snapshot != (flow.steps, flow.index, flow.review, flow.browser)):
                return
            self.grant = Grant.issue(flow, self.stop_event)
            self._workflow_step(True)
        except AssistantError as error:
            self.status.set(str(error))

    def _workflow_step(self, approving):
        flow = self.workflow
        if self.execution_active or (approving and not flow.review):
            return
        request, stop = self.request_id, self.stop_event
        self.step_started = time.perf_counter()
        dry = self.locked or self.simulating or self.dry_run.get()
        grant = getattr(self, "grant", None)
        if hasattr(self, "scope_button"):
            self.scope_button.pack_forget()
        self.review_ready = False
        self.execution_active = True
        self._set_busy(True)
        self.approve_button.configure(state="disabled")
        self.reject_button.configure(state="disabled")
        self.status.set("Checking the current step...")
        self.progress["value"] = flow.index
        self.progress_text.set(f"{flow.index} / {len(flow.steps)} verified")
        self.proposal.set("Stop cancels remaining steps.")
        # On a retry only, hide Stark so the selected editor can regain focus.
        if not approving and flow.current and flow.current.kind in ("text", "line"):
            self.root.withdraw()

        def worker():
            error = ""
            try:
                desktop = Desktop()
                desktop.disposable = getattr(self, "disposable", False)
                if approving and grant and not dry:
                    if grant.owner is not flow:
                        raise AssistantError("Task already changed.")
                    while grant.authorized():
                        grant.run_one()
                        self.messages.put(("practice_progress", (request, flow.index, len(flow.steps))))
                        if flow.current is None or stop.wait(0.35):
                            break
                    if flow.current is not None:
                        raise AssistantError("Task approval ended. Review the current page.")
                elif approving:
                    flow.approve(desktop, stop, dry)
                elif not stop.wait(0.2):
                    flow.prepare(desktop, stop)
            except Exception as exc:
                error = str(exc)
            self.messages.put(("workflow", (request, flow, approving, dry, error)))
        threading.Thread(target=worker, daemon=True).start()

    def _workflow_result(self, payload):
        request, flow, approving, dry, error = payload
        self.grant = None
        self.execution_active = False
        if request != self.request_id or self.stop_event.is_set():
            self._set_busy(False)
            return
        self._restore_window()
        self._set_busy(False)
        if getattr(self, "disposable", False) and sys.stdout:
            print("Review result", flow.index, "of", len(flow.steps),
                  "approved", approving, "dry", dry, "error", error,
                  "seconds", round(time.perf_counter()-self.step_started,3), flush=True)
            if approving and not dry and not error and flow.window:
                try:
                    probe = Desktop()
                    target = flow.window
                    if not probe.same_window(target) or probe.foreground() != target.handle:
                        raise AssistantError("Foreground verification failed.")
                    if target.title == "notepad" and target.document:
                        document = probe.read(target)
                        print("Fresh disposable check: blank", document.text == "",
                              "exact Stark test", document.text == "Stark test",
                              "caret", document.start, document.end, flush=True)
                    elif target.title == "calculator":
                        print("Fresh Calculator foreground confirmed", target.pid, target.hosted_pid, flush=True)
                except Exception as exc:
                    print("Additional check unavailable", str(exc), flush=True)
        total = len(flow.steps)
        self.progress.configure(maximum=total)
        self.progress["value"] = flow.index
        self.progress_text.set(f"{flow.index} / {total} verified")
        if error:
            self.status.set(error)
            self.proposal.set("Launch uncertain. Inspect the app and choose New task." if flow.launched
                              else "Paused. Inspect the target, then Capture & propose to recheck.")
        elif dry and approving:
            self.proposal.set("Simulation only. No action executed.")
            self.status.set("To run live, uncheck Dry run, confirm, then review the next step.")
        elif flow.current is None:
            self.proposal.set("All steps verified.")
            self.status.set("Choose New task to run again.")
        elif flow.review:
            self._set_busy(True)
            self.progress_text.set(f"{flow.index} / {total} verified")
            self.progress["value"] = flow.index
            if dry:
                self.status.set(f"Preview {flow.index+1} of {total}. To run live, press Stop, then uncheck Dry run."
                                if not self.locked else "Simulation only. Live actions are disabled.")
            else:
                self.status.set(f"Review step {flow.index+1} of {total}. No automatic input.")
            details = flow.current.label()
            if flow.current.kind == "launch":
                details += f" ({flow.review[1][0]})"
                if getattr(self, "disposable", False) and flow.current.value == "notepad":
                    details += " with a new empty test file"
            elif flow.current.kind in ("text", "line"):
                details += f" in window {flow.window.handle}, PID {flow.window.pid}"
            self.proposal.set(details)
            # A double click must not accept the following proposal.
            def ready():
                if (self.workflow is flow and request == self.request_id and flow.review
                        and not self.stop_event.is_set() and not self.execution_active):
                    self.review_ready = True
                    if (not dry and flow.index == 1 and flow.steps[0].kind == "browser"
                            and hasattr(self, "scope_button")):
                        try:
                            check_steps(flow.steps[1:])
                            self.scope_button.pack(side="left")
                        except AssistantError:
                            pass
                    self.approve_button.configure(state="normal")
            self.root.after(700, ready)
            self.reject_button.configure(state="normal")
        if approving or error:
            self._append_log(error or self.proposal.get())

    def approve_action(self) -> None:
        if getattr(self, "workflow", None) is not None:
            if getattr(self, "review_ready", False):
                self._workflow_step(True)
            return
        action = self.plan.next_action
        if self.execution_active or action is None or self.stop_event.is_set():
            return
        self.approve_button.configure(state="disabled")
        self.reject_button.configure(state="disabled")
        dry_run = self.locked or self.simulating or self.dry_run.get()
        request_id = self.request_id
        run_stop_event = self.stop_event
        action_limit = TASK_LIMIT - self.plan.action_count
        editor = getattr(self, "editor", None)
        expected = None
        if editor is not None and not dry_run:
            try:
                expected = editor.after(action)
            except AssistantError as error:
                self.stop()
                self.status.set(str(error))
                return
        frame = self.frame
        self.execution_active = True
        self._set_busy(self.busy)
        if not dry_run:
            self.status.set("Verifying the target before input...")
            self.root.withdraw()

        def worker() -> None:
            started_at = time.monotonic()
            try:
                if not dry_run:
                    time.sleep(0.15)

                def execute(validated: dict) -> None:
                    import pyautogui

                    pyautogui.FAILSAFE = True
                    if os.name == "nt":
                        focus_target_window(
                            windows_user32(), self.target_hwnd, self.assistant_hwnd
                        )
                    if tuple(pyautogui.size()) != self.screen_size:
                        raise AssistantError("Screen dimensions changed since capture.")
                    if os.name == "nt":
                        api = windows_user32()
                        fresh = (capture_editor(api, self.target_hwnd, editor, self.screen_size)
                                 if editor is not None else pyautogui.screenshot())
                        frame.verify(fresh, window_info(api, self.target_hwnd, fresh.size))
                        check_pointer(api, self.target_hwnd, validated)
                        if api.GetForegroundWindow() != self.target_hwnd:
                            raise AssistantError("Focus changed. Capture again.")
                        if editor is not None and observe(api, self.target_hwnd) != editor:
                            raise AssistantError("Document changed. Capture again.")
                    if run_stop_event.is_set():
                        raise AssistantError("Stopped before input.")
                    def focused():
                        if os.name != "nt":
                            return True
                        if api.GetForegroundWindow() != self.target_hwnd:
                            return False
                        if editor is None:
                            return True
                        current = observe(api, self.target_hwnd)
                        return current is not None and current.handle == editor.handle

                    execute_desktop_action(validated, pyautogui, run_stop_event, check_focus=focused)
                    if expected is not None:
                        verify_result(lambda: observe(api, self.target_hwnd), expected, run_stop_event)

                completed = run_approved_actions(
                    [action],
                    *self.screen_size,
                    approve=lambda _validated: True,
                    execute=execute,
                    stop_event=run_stop_event,
                    dry_run=dry_run,
                    action_limit=action_limit,
                )
                elapsed = time.monotonic() - started_at
                self.messages.put(
                    ("action_done", (request_id, action, completed, dry_run, elapsed, expected))
                )
            except Exception as exc:
                self.messages.put(("action_error", (request_id, str(exc))))

        threading.Thread(target=worker, daemon=True).start()

    def reject_action(self) -> None:
        self.stop()
        self.status.set("Action rejected. Remaining actions discarded.")

    def stop(self) -> None:
        self.stop_event.set()
        if getattr(self, "grant", None):
            self.grant.revoked = True
        if getattr(self, "workflow", None):
            self.workflow.close_browser()
        if hasattr(self, "scope_button"):
            self.scope_button.pack_forget()
        self.workflow = self.grant = None
        self.frame = self.editor = None
        self.request_id += 1
        self.plan.clear()
        self._restore_window()
        self.approve_button.configure(state="disabled")
        self.reject_button.configure(state="disabled")
        self.proposal.set("No pending action.")
        if not self.voice_cancel.is_set():
            self.voice_cancel.set()
            self.voice_button.configure(text="Speak")
        self._set_busy(False)
        self.status.set("Stopped. No further actions will be approved.")

    def toggle_recording(self):
        if not self.voice_cancel.is_set():
            self.voice_finish.set()
            self.voice_button.configure(state="disabled")
            self.status.set("Transcribing on this device...")
            return
        if self.busy or self.execution_active:
            return
        self.stop_event = threading.Event()
        self.voice_cancel = threading.Event()
        self.voice_finish = threading.Event()
        self._set_busy(True)
        self.voice_button.configure(text="Finish")
        self.status.set("Listening locally for up to 15s - Finish to transcribe, Stop to discard")
        threading.Thread(target=self._record_and_transcribe,
                         args=(self.voice_finish,self.voice_cancel),daemon=True).start()

    def _record_and_transcribe(self, finish, cancel):
        try:
            transcript = transcribe(finish,cancel,RECORDING_SECONDS)
            if not transcript:
                raise RuntimeError("No speech recognized.")
            self.messages.put(("transcript", (transcript, cancel)))
        except Exception as exc:
            self.messages.put(("voice_error", (f"Local speech unavailable: {exc}",cancel)))

    def _append_log(self, text: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _poll_messages(self) -> None:
        if os.name == "nt" and (self.execution_active or self.busy):
            if ctypes.windll.user32.GetAsyncKeyState(0x1B) & 0x8000 and not self.stop_event.is_set():
                self.stop()
        try:
            while True:
                kind, payload = self.messages.get_nowait()
                if (
                    kind in {"captured", "error", "action_done", "action_error"}
                    and payload[0] == self.request_id
                ):
                    self._restore_window()
                if kind == "practice_progress":
                    request, count, total = payload
                    if request == self.request_id:
                        self.progress["value"] = count
                        self.progress_text.set(f"{count} / {total} verified")
                        self.status.set("Private practice task running. Stop cancels.")
                    continue
                if kind == "workflow":
                    self._workflow_result(payload)
                    continue
                if kind == "note":
                    self._append_log(payload)
                if kind == "captured":
                    (
                        request_id,
                        task,
                        timeout_seconds,
                        image_png,
                        frame,
                        width,
                        height,
                        target_hwnd,
                        target_title,
                        started_at, *observed,
                    ) = payload
                    if request_id != self.request_id or self.stop_event.is_set():
                        continue
                    self.editor = observed[0] if observed else None
                    if self.last_edit is not None and self.editor != self.last_edit:
                        self._set_busy(False)
                        self.proposal.set("Document or selection changed. Inspect and start a new task.")
                        self.status.set("Progress paused.")
                        continue
                    self.frame = frame
                    self.target_hwnd = target_hwnd
                    self.target_title = target_title
                    self.status.set("Screen captured. Planning locally...")
                    self._request_proposal(
                        request_id,
                        task,
                        timeout_seconds,
                        image_png,
                        frame,
                        width,
                        height,
                        started_at,
                        self.stop_event,
                    )
                if kind == "status_preview":
                    request_id, text = payload
                    if request_id != self.request_id or self.stop_event.is_set():
                        continue
                    self._set_busy(False)
                    self.proposal.set("Suggested text from captured image: " + text)
                    self.status.set("Read-only preview. Verify the original. No input requested.")
                    continue
                if kind == "proposal":
                    request_id, actions, width, height, elapsed = payload
                    if request_id != self.request_id or self.stop_event.is_set():
                        continue
                    self.screen_size = (width, height)
                    self.plan.set_proposal(actions)
                    self.proposal_latency = elapsed
                    self._append_log(
                        f"Local planner - {len(actions)} proposal(s) in {elapsed:.2f}s."
                    )
                    self._show_next_action()
                elif kind == "error":
                    request_id, error = payload
                    if request_id != self.request_id:
                        continue
                    self._set_busy(False)
                    self.proposal.set("No pending action.")
                    self.status.set(error)
                elif kind == "action_done":
                    request_id, action, completed, dry_run, elapsed, expected = payload
                    self.execution_active = False
                    if request_id != self.request_id:
                        self._set_busy(self.busy)
                        continue
                    if completed:
                        self.plan.complete_action(simulated=dry_run)
                        self.editor = None
                        self.frame = None
                        prefix = "Dry run: " if dry_run else "Approved: "
                        self._append_log(
                            f"{prefix}{action['type']} ({elapsed:.2f}s)"
                        )
                        if expected is not None:
                            self.last_edit = expected
                        self.proposal.set("Simulation only. No input sent." if dry_run else
                                          "Notepad edit verified." if expected is not None else
                                          "Input sent. Check the result before continuing.")
                        if self.plan.action_count >= TASK_LIMIT:
                            self.status.set(
                                "Task action limit reached. Edit the task to start a new run."
                            )
                        else:
                            self.status.set(
                                "Task retained. Capture a fresh screen to propose the next step."
                            )
                        self._set_busy(False)
                    else:
                        self._show_next_action()
                elif kind == "action_error":
                    request_id, error = payload
                    self.execution_active = False
                    self._set_busy(self.busy)
                    if request_id == self.request_id:
                        self.stop()
                        self.status.set(f"Stopped. Check for partial input. {error}")
                elif kind in ("transcript","voice_error"):
                    text, cancel = payload
                    if cancel is not self.voice_cancel or cancel.is_set():
                        continue
                    cancel.set()
                    self._set_busy(False)
                    self.voice_button.configure(text="Speak")
                    if kind == "transcript":
                        self.task.insert("end", (" " if self.task.get("1.0","end").strip() else "") + text)
                        self.status.set("Review the local transcript before capture.")
                    else:
                        self.status.set(text)
        except queue.Empty:
            pass
        self.root.after(100, self._poll_messages)


def main() -> None:
    if os.name == "nt":
        ctypes.windll.user32.SetProcessDPIAware()
    root = tk.Tk()
    ui = DesktopAssistant(root)
    if len(sys.argv) >= 3 and sys.argv[1] == "--task":
        ui.task.insert("1.0", sys.argv[2])
    if "--self-test" in sys.argv:
        root.update()
        if not ui.locked or not ui.dry_run.get() or not root.winfo_viewable():
            raise RuntimeError("Startup check failed")
        ui.stop_button.invoke()
        if not ui.stop_event.is_set():
            raise RuntimeError("Stop check failed")
        print("Stark GUI opened, simulation locked, Stop passed.", flush=True)
        root.after(1200, ui.close)
    root.mainloop()


if __name__ == "__main__":
    main()
