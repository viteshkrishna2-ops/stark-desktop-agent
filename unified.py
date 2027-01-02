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
import chrome_launch
import voice_tasks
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
import model_profile
from task_run import eligible, spoken, run_task
from dialogue import Dialogue, ASK_RESULT
from stark_ui import (
    ActivityBar,
    ArcOrb,
    COLORS,
    GearButton,
    MicIcon,
    QuickBar,
    STATES,
    TRANSPARENT_KEY,
    apply_dark_frame,
    clamp_window,
    configure_ttk_styles,
    derive_state,
    dpi_scale,
    format_shortcuts_line,
    make_button,
    parse_progress,
    px,
    set_button_enabled,
)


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
    launch=chrome_launch.parse_launch(goal)
    if launch:
        return launch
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
        self.chrome_closed=threading.Event()
        self.typed_memory=voice_tasks.Memory()
        self.warmup=warmup if warmup is not None else Warmup()
        self.events = queue.Queue()
        self.cancel = threading.Event()
        self.pending = None
        self.dialogue = Dialogue()
        self.last_note = None
        self.evidence = None
        self.report = None
        self.note_deadline = 0
        root.title("Stark  ·  Local Assistant")
        root.attributes("-topmost", True)
        root.configure(bg=COLORS["bg"])
        root.resizable(True, False)
        configure_ttk_styles(root)
        self.ui_scale = s = dpi_scale(root)
        self.quick_mode = False
        self.settings_open = False
        self.advanced_open = False
        self.compact = True
        self._last_visual_state = None
        root.minsize(px(s, 390), 0)
        apply_dark_frame(root, color=COLORS["bg"], border=COLORS["border_hi"], text_color=COLORS["text_dim"])

        # Outer bordered floating shell (destroyed cleanly on Launcher.open).
        self.panel = p = tk.Frame(
            root,
            bg=COLORS["bg"],
            padx=px(s, 14),
            pady=px(s, 12),
            highlightthickness=1,
            highlightbackground=COLORS["border_hi"],
        )
        p.pack(fill="both", expand=True)

        def button(parent, label, command, bg=None, fg=None, **kw):
            base_bg = bg or COLORS["inset"]
            base_fg = fg or COLORS["text"]
            hover = kw.pop("hover", None)
            if hover is None:
                if base_bg == COLORS["mint"]:
                    hover = COLORS["mint_hover"]
                elif base_bg == COLORS["stop"]:
                    hover = COLORS["stop_hover"]
                elif base_bg == COLORS["bg"]:
                    hover = COLORS["surface"]
                elif base_bg == COLORS["accent_soft"]:
                    hover = "#1E4652"
                else:
                    hover = COLORS["hover"]
            return make_button(
                parent,
                label,
                command,
                bg=base_bg,
                fg=base_fg,
                hover=hover,
                scale=s,
                **kw,
            )

        # ---- 1. Minimal Header: Identity | Mic pill + Gear + Emergency Stop ----
        top = tk.Frame(p, bg=COLORS["bg"])
        top.pack(fill="x")
        left_id = tk.Frame(top, bg=COLORS["bg"])
        left_id.pack(side="left", anchor="center")
        tk.Label(
            left_id,
            text="STARK",
            font=("Segoe UI Semibold", 11),
            bg=COLORS["bg"],
            fg=COLORS["text"],
        ).pack(side="left")
        tk.Label(
            left_id,
            text="LOCAL",
            font=("Segoe UI Semibold", 7),
            bg=COLORS["accent_soft"],
            fg=COLORS["accent"],
            padx=px(s, 6),
            pady=px(s, 1),
        ).pack(side="left", padx=(px(s, 6), 0))

        # Prominent emergency Stop stays pinned top-right in every mode.
        self.stop_button = button(
            top,
            "Stop  ·  Esc",
            self.stop,
            COLORS["stop"],
            "#ffffff",
            border=COLORS["stop_border"],
            focus_color="#FFFFFF",
            active_bg=COLORS["stop_press"],
            active_fg="#ffffff",
            padx=11,
            pady=4,
            font=("Segoe UI Semibold", 9),
        )
        self.stop_button.pack(side="right", anchor="center")
        self.gear_button = GearButton(
            top,
            self.toggle_settings,
            size=28,
            scale=s,
            bg=COLORS["bg"],
            fg=COLORS["text_dim"],
        )
        self.gear_button.pack(side="right", anchor="center", padx=(0, px(s, 6)))
        self.mic_host = tk.Frame(top, bg=COLORS["bg"])
        self.mic_host.pack(side="right", anchor="center")

        # ---- 2. Precision Activity / Task Progress Bar ----
        self.activity = ActivityBar(p, height=3, scale=s, bg=COLORS["border"])
        self.activity.pack(fill="x", pady=(px(s, 8), px(s, 10)))

        # ---- 3. Central Intuitive Microphone Control ----
        center = tk.Frame(p, bg=COLORS["bg"])
        center.pack(fill="x")
        self.orb = ArcOrb(center, size=76, scale=s, bg=COLORS["bg"])
        self.orb.configure(cursor="hand2")
        self.orb.bind("<Button-1>", lambda _e: self.primary_mic_action())
        self.orb.pack(anchor="center", pady=(px(s, 2), px(s, 8)))

        mic_row = tk.Frame(center, bg=COLORS["bg"])
        mic_row.pack(anchor="center")
        self.mic_icon = MicIcon(mic_row, size=20, scale=s, bg=COLORS["bg"], fg=COLORS["mint"])
        self.mic_icon.pack(side="left", padx=(0, px(s, 6)))
        self.mic_button = button(
            mic_row,
            "Talk to Stark",
            self.primary_mic_action,
            COLORS["mint"],
            COLORS["accent_ink"],
            padx=18,
            pady=6,
            font=("Segoe UI Semibold", 10),
        )
        self.mic_button.pack(side="left")
        self.mic_button.focus_set()

        badge_row = tk.Frame(center, bg=COLORS["bg"])
        badge_row.pack(anchor="center", pady=(px(s, 8), px(s, 2)))
        self.state_badge = tk.Label(
            badge_row,
            text="READY",
            font=("Segoe UI Semibold", 8),
            bg=COLORS["inset"],
            fg=COLORS["text_dim"],
            padx=px(s, 7),
            pady=px(s, 1),
        )
        self.state_badge.pack(side="left")
        self.session_chip = tk.Label(
            badge_row,
            text="",
            font=("Segoe UI", 8),
            bg=COLORS["bg"],
            fg=COLORS["text_muted"],
        )

        # ---- 4. Live Status & Conversational Results ----
        self.status = tk.StringVar(
            value="Press Talk to Stark to start a local voice conversation."
        )
        self.status_label = tk.Label(
            p,
            textvariable=self.status,
            wraplength=px(s, 420),
            justify="center",
            anchor="center",
            bg=COLORS["bg"],
            fg=COLORS["text_dim"],
            font=("Segoe UI", 9),
        )
        self.status_label.pack(fill="x", pady=(px(s, 6), 0))
        p.bind(
            "<Configure>",
            lambda e: self._on_panel_resize(e.width),
        )

        self.report_box = tk.Frame(
            p,
            bg=COLORS["surface"],
            highlightthickness=1,
            highlightbackground=COLORS["border_hi"],
        )
        self._report_accent = tk.Frame(self.report_box, bg=COLORS["accent"], width=max(2, px(s, 3)))
        self._report_accent.pack(side="left", fill="y")
        self.report_preview = tk.Text(
            self.report_box,
            wrap="word",
            height=4,
            width=44,
            bg=COLORS["surface"],
            fg=COLORS["text"],
            insertbackground=COLORS["accent"],
            selectbackground=COLORS["accent_soft"],
            selectforeground=COLORS["text"],
            font=("Segoe UI", 10),
            relief="flat",
            bd=0,
            state="disabled",
            padx=px(s, 10),
            pady=px(s, 8),
            takefocus=1,
            highlightthickness=2,
            highlightbackground=COLORS["surface"],
            highlightcolor=COLORS["focus"],
        )
        scroll = ttk.Scrollbar(
            self.report_box,
            command=self.report_preview.yview,
            style="Stark.Vertical.TScrollbar",
        )
        self.report_preview.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.report_preview.pack(side="left", fill="both", expand=True)

        # ---- 5. Dynamic Review Action Row (shown only when a task awaits review) ----
        self.buttons = tk.Frame(p, bg=COLORS["bg"])
        self.buttons.pack(fill="x")
        self.next = ttk.Button(
            self.buttons,
            text="Continue to review",
            state="disabled",
            command=self.accept,
            style="Stark.TButton",
        )
        self.run_button = button(
            self.buttons,
            "Run reviewed task",
            self.start_run,
            COLORS["mint"],
            COLORS["accent_ink"],
        )

        # Shared state + optional prefs (opt-in off by default!)
        self.voice_until = {}
        self.finish = None
        self.talk_end = 0
        self.turns = 0
        self.talk_callback = None
        self.restart = False
        self.wake_pref = tk.BooleanVar(value=False)
        self.interrupt_pref = tk.BooleanVar(value=False)
        self.chat_pref = tk.BooleanVar(value=False)
        self.shortcuts = tk.StringVar(value="Esc stops the current task")
        self.shortcuts_display = tk.StringVar(value=format_shortcuts_line(self.shortcuts.get()))
        self.shortcuts.trace_add("write", lambda *_: self.shortcuts_display.set(format_shortcuts_line(self.shortcuts.get())))

        # Required scope review drawer mounts here ONLY when needed.
        self.drawer_host = tk.Frame(p, bg=COLORS["bg"])
        self.drawer_host.pack(fill="x")

        # ---- 6. Optional Settings Drawer (behind Gear icon, closed by default) ----
        self._settings_box = adv = tk.Frame(
            p,
            bg=COLORS["surface"],
            padx=px(s, 12),
            pady=px(s, 10),
            highlightthickness=1,
            highlightbackground=COLORS["border_hi"],
        )
        adv_hdr = tk.Frame(adv, bg=COLORS["surface"])
        adv_hdr.pack(fill="x", pady=(0, px(s, 7)))
        tk.Label(
            adv_hdr,
            text="SETTINGS",
            font=("Segoe UI Semibold", 8),
            bg=COLORS["surface"],
            fg=COLORS["accent"],
        ).pack(side="left")
        tk.Label(
            adv_hdr,
            text="Ctrl+O file  ·  Ctrl+, close",
            font=("Segoe UI", 8),
            bg=COLORS["surface"],
            fg=COLORS["text_muted"],
        ).pack(side="right")

        # Opt-in voice preferences
        for label_text, var in (
            ("Wait for “Hey Stark” offline (opt-in)", self.wake_pref),
            ("Listen for interruptions during replies (opt-in)", self.interrupt_pref),
            ("General questions with local Ollama (opt-in)", self.chat_pref),
        ):
            cb = tk.Checkbutton(
                adv,
                text=label_text,
                variable=var,
                command=self.sync_visual_state,
                anchor="w",
                bg=COLORS["surface"],
                fg=COLORS["text"],
                activebackground=COLORS["surface"],
                activeforeground="#ffffff",
                selectcolor=COLORS["inset"],
                font=("Segoe UI", 9),
                relief="flat",
                bd=0,
                takefocus=1,
                highlightthickness=2,
                highlightbackground=COLORS["surface"],
                highlightcolor=COLORS["focus"],
                cursor="hand2",
                pady=px(s, 1),
            )
            cb.bind("<FocusIn>", lambda _e, w=cb: w.configure(highlightbackground=COLORS["focus"]))
            cb.bind("<FocusOut>", lambda _e, w=cb: w.configure(highlightbackground=COLORS["surface"]))
            cb.pack(fill="x")

        # Manual text input row
        self._cmd_frame = row = tk.Frame(
            adv,
            bg=COLORS["inset"],
            padx=px(s, 5),
            pady=px(s, 4),
            highlightthickness=1,
            highlightbackground=COLORS["border_hi"],
        )
        row.pack(fill="x", pady=(px(s, 8), px(s, 7)))
        entry_wrap = tk.Frame(row, bg=COLORS["inset"])
        entry_wrap.pack(side="left", fill="x", expand=True, padx=(px(s, 5), px(s, 5)))
        self.goal = tk.StringVar()
        self.goal.trace_add("write", lambda *_: self._on_goal_change())
        self.entry = entry = tk.Entry(
            entry_wrap,
            width=18,
            textvariable=self.goal,
            font=("Segoe UI", 10),
            bg=COLORS["inset"],
            fg=COLORS["text"],
            disabledbackground=COLORS["surface"],
            disabledforeground=COLORS["text_muted"],
            insertbackground=COLORS["accent"],
            selectbackground=COLORS["accent_soft"],
            selectforeground=COLORS["text"],
            bd=0,
            relief="flat",
            highlightthickness=0,
        )
        entry.pack(fill="x", expand=True, ipady=px(s, 3))
        self._placeholder = tk.Label(
            entry_wrap,
            text="Manual task (press Enter)…",
            font=("Segoe UI", 9),
            bg=COLORS["inset"],
            fg=COLORS["text_muted"],
            cursor="xterm",
        )
        self._placeholder.bind("<Button-1>", lambda _: entry.focus_set())
        self._sync_placeholder()
        entry.bind("<Return>", lambda _: self.begin())
        entry.bind("<FocusIn>", lambda _: row.configure(highlightbackground=COLORS["focus"]))
        entry.bind("<FocusOut>", lambda _: row.configure(highlightbackground=COLORS["border_hi"]))

        self.voice = button(row, "Dictate", self.listen, bg=COLORS["surface"], padx=8, pady=4)
        self.voice.pack(side="left", padx=(0, px(s, 4)))
        self.plan_button = button(row, "Plan", self.begin, bg=COLORS["surface"], padx=8, pady=4)
        self.plan_button.pack(side="left")

        # Scope & secondary tools row
        adv_tools = tk.Frame(adv, bg=COLORS["surface"])
        adv_tools.pack(fill="x")
        from voice_panel import Panel
        self.session_panel = Panel(self, adv_tools, button)
        self.voice_run = button(
            adv_tools, "Speak once", lambda: self.listen(True),
            COLORS["inset"], COLORS["text"], padx=8, pady=4,
            font=("Segoe UI", 8),
        )
        self.voice_run.pack(side="left", padx=(0, px(s, 4)))
        self.talk_button = button(
            adv_tools, "Talk 60s", self.talk, COLORS["inset"], COLORS["text"],
            padx=8, pady=4, font=("Segoe UI", 8),
        )
        self.talk_button.pack(side="left", padx=(0, px(s, 4)))
        self.browser_button = button(
            adv_tools, "Browser", self.browser,
            padx=8, pady=4, font=("Segoe UI", 8),
        )
        self.browser_button.pack(side="left")

        adv_sys = tk.Frame(adv, bg=COLORS["surface"])
        adv_sys.pack(fill="x", pady=(px(s, 6), 0))
        self.warm_button = button(
            adv_sys,
            "",
            self.toggle_warmup,
            COLORS["surface"],
            COLORS["text_dim"],
            border=COLORS["border"],
            hover=COLORS["hover"],
            padx=7,
            pady=3,
            font=("Segoe UI", 8),
        )
        self.warm_button.pack(side="left", padx=(0, px(s, 4)))
        self.ollama_button = button(
            adv_sys,
            "Start Ollama",
            self.server,
            COLORS["surface"],
            COLORS["text_dim"],
            border=COLORS["border"],
            hover=COLORS["hover"],
            active_fg=COLORS["text"],
            padx=7,
            pady=3,
            font=("Segoe UI", 8),
        )
        self.ollama_button.pack(side="left")
        self.model_button = button(
            adv_sys, self.model_label(), self.switch_model,
            COLORS["surface"], COLORS["text_dim"], border=COLORS["border"],
            hover=COLORS["hover"], padx=7, pady=3, font=("Segoe UI", 8),
        )
        self.model_button.pack(side="left", padx=px(s, 4))
        self.warm_note = tk.StringVar()
        tk.Label(
            adv_sys,
            textvariable=self.warm_note,
            font=("Segoe UI", 8),
            bg=COLORS["surface"],
            fg=COLORS["text_muted"],
            anchor="e",
        ).pack(side="right")

        adv_footer = tk.Frame(adv, bg=COLORS["surface"])
        adv_footer.pack(fill="x", pady=(px(s, 6), 0))
        self.forget_button = button(
            adv_footer, "Forget voice consent", self.session_panel.forget,
            COLORS["inset"], COLORS["text_dim"], padx=7, pady=3, font=("Segoe UI",8),
        )
        self.forget_button.pack(side="right")
        self.shortcuts_label = tk.Label(
            adv_footer,
            textvariable=self.shortcuts_display,
            bg=COLORS["surface"],
            fg=COLORS["text_muted"],
            font=("Segoe UI", 8),
            anchor="w",
            justify="left",
            wraplength=px(s, 390),
        )
        self.shortcuts_label.pack(side="left", fill="x", expand=True)
        self.warm_status = None
        self.show_warmup()

        root.bind("<Unmap>", lambda event: self.stop() if event.widget is root and
                  (self.talk_end or getattr(getattr(self, "session_panel", None), "active", False)) else None)
        root.bind("<Escape>", lambda _: self.stop())
        root.bind("<Control-o>", self.pick_file)
        root.bind("<Control-m>", lambda _: self.toggle_settings())
        root.bind("<Control-comma>", lambda _: self.toggle_settings())
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.sync_visual_state()
        self._expand_after = None
        self.summon_ready = False
        self.quick_bar = QuickBar(
            root,
            self.goal,
            self.begin,
            self.primary_mic_action,
            self.dismiss_quick_bar,
            scale=s,
            placeholder="Checking Windows shortcuts…",
        )
        self.timer = root.after(60, self.poll)

    def _cancel_expand_anim(self):
        aid = getattr(self, "_expand_after", None)
        self._expand_after = None
        if aid is not None:
            try:
                if aid in self.root.tk.call("after", "info"):
                    self.root.after_cancel(aid)
            except Exception:
                pass
        try:
            self.root.attributes("-alpha", 1.0)
        except Exception:
            pass

    def _animate_expand(self, step=0):
        self._expand_after = None
        if self.closed or self.quick_mode:
            try:
                self.root.attributes("-alpha", 1.0)
            except Exception:
                pass
            return
        alphas = (0.86, 0.94, 1.0)
        try:
            self.root.attributes("-alpha", alphas[min(step, len(alphas) - 1)])
        except Exception:
            return
        if step + 1 < len(alphas):
            self._expand_after = self.root.after(22, self._animate_expand, step + 1)

    def on_hotkeys_ready(self, registered):
        self.summon_ready = "summon" in registered
        summon = "J summon" if self.summon_ready else "J unavailable"
        stop = "K stop" if "stop" in registered else "K unavailable"
        hint = "× hides" if self.summon_ready else "Ctrl+, details"
        self.quick_bar.placeholder.configure(text=f"Ctrl+Shift   {summon}  ·  {stop}  ·  {hint}")

    def dismiss_quick_bar(self):
        """Close the Quick Bar safely, cancelling any active work."""
        self.stop()
        if self.closed:
            return
        if self.summon_ready:
            self.root.withdraw()
        else:
            # A withdrawn borderless window has no taskbar restore path.
            self.set_settings(True)
            self.status.set("Summon unavailable. Minimize to keep Stark open or close this window to quit.")

    def on_summon(self):
        """Summon via Ctrl+Shift+J: show Quick Bar when idle, or focus active HUD."""
        has_active_work = bool(
            self.pending
            or self.talk_end
            or self.finish
            or getattr(self.session_panel, "active", False)
            or (getattr(self, "worker", None) and self.worker.is_alive())
            or self.report_box.winfo_manager()
            or self.settings_open
        )
        if has_active_work:
            if self.quick_mode:
                self.set_quick_mode(False)
            self.entry.focus_set() if self.settings_open else self.mic_button.focus_set()
        else:
            self.set_quick_mode(True)
            self.quick_bar.entry.focus_set()

    def set_quick_mode(self, enabled):
        enabled = bool(enabled)
        if enabled == self.quick_mode or self.closed or self.session_panel.active:
            return
        self._cancel_expand_anim()
        self.quick_mode = enabled
        if enabled:
            self.panel.pack_forget()
            self.root.overrideredirect(True)
            self.root.configure(bg=TRANSPARENT_KEY)
            try:
                self.root.attributes("-transparentcolor", TRANSPARENT_KEY)
            except Exception:
                pass
            self.root.minsize(0, 0)
            new_scale = dpi_scale(self.root)
            self.quick_bar.rescale(new_scale)
            self.quick_bar.pack(fill="both", expand=True)
            self.quick_bar.restore_position(self.root)
            self.quick_bar.entry.focus_set()
        else:
            self.quick_bar._cancel_timer()
            self.quick_bar.pack_forget()
            try:
                self.root.attributes("-transparentcolor", "")
            except Exception:
                pass
            self.root.overrideredirect(False)
            self.root.configure(bg=COLORS["bg"])
            self.root.minsize(px(self.ui_scale, 390), 0)
            self.panel.pack(fill="both", expand=True)
            apply_dark_frame(self.root, color=COLORS["bg"], border=COLORS["border_hi"], text_color=COLORS["text_dim"])
            self._fit_height()
            self.mic_button.focus_set()
            self._animate_expand(0)

    def primary_mic_action(self):
        """One central microphone control: starts or ends a voice conversation."""
        panel = self.session_panel
        if panel.active or self.talk_end or self.finish or (getattr(self,"worker",None) and self.worker.is_alive()):
            self.stop()
            return
        panel.quick_start()

    def _on_panel_resize(self, width):
        s = self.ui_scale
        wrap = max(px(s, 260), width - px(s, 30))
        self.status_label.configure(wraplength=wrap)
        self.shortcuts_label.configure(wraplength=wrap)

    def _fit_height(self, shrink_width=False):
        if self.closed or self.quick_mode:
            return
        try:
            for host in (self.drawer_host, self.buttons):
                if not any(child.winfo_manager() for child in host.winfo_children()):
                    host.configure(height=1)
            self.root.update_idletasks()
            req_w = self.root.winfo_reqwidth()
            req_h = self.root.winfo_reqheight()
            cur_w = self.root.winfo_width()
            target_w = req_w if (shrink_width or cur_w <= 1) else max(req_w, cur_w)
            clamp_window(self.root, width=target_w, height=req_h)
        except Exception:
            pass

    def _on_goal_change(self):
        self._sync_placeholder()
        self.reset_task()

    def _sync_placeholder(self):
        if not hasattr(self, "_placeholder"):
            return
        if self.goal.get():
            self._placeholder.place_forget()
        else:
            self._placeholder.place(relx=0, rely=0.5, anchor="w", x=px(self.ui_scale, 2))

    def set_settings(self, open_):
        open_ = bool(open_)
        if open_ and self.session_panel.active:
            return
        if open_ and self.quick_mode:
            self.set_quick_mode(False)
        if open_ == self.settings_open:
            return
        self.settings_open = open_
        self.advanced_open = open_
        self.compact = not open_
        s = self.ui_scale
        self.gear_button.set_active(open_)
        if open_:
            self._settings_box.pack(fill="x", pady=(px(s, 8), 0), after=self.drawer_host)
            self._fit_height()
            if str(self.entry.cget("state")) == "normal":
                self.entry.focus_set()
        else:
            focused = self.root.focus_get()
            self._settings_box.pack_forget()
            self._fit_height(shrink_width=True)
            if focused is not None and str(focused).startswith(str(self._settings_box)):
                self.mic_button.focus_set()
        self.sync_visual_state()

    def toggle_settings(self):
        self.set_settings(not self.settings_open)
        return "break"

    def set_advanced(self, open_):
        self.set_settings(open_)

    def toggle_advanced(self):
        return self.toggle_settings()

    def set_compact(self, compact):
        self.set_settings(not compact)

    def toggle_compact(self):
        return self.toggle_settings()

    def _set_mic_button_style(self, label, bg, fg, hover, border=None, icon_color=None):
        if self.mic_button.cget("text") != label:
            self.mic_button.configure(text=label)
        self.mic_button._stark_bg = bg
        self.mic_button._stark_fg = fg
        self.mic_button._stark_hover = hover
        self.mic_button._stark_ring = border or bg
        self.mic_button.configure(bg=bg, fg=fg)
        if self.root.focus_get() is not self.mic_button:
            self.mic_button.configure(highlightbackground=border or bg)
        if icon_color and hasattr(self, "mic_icon"):
            self.mic_icon.set_color(icon_color)

    def sync_visual_state(self):
        if not hasattr(self, "orb") or self.closed:
            return
        panel = getattr(self, "session_panel", None)
        mic_mode = getattr(panel, "mic_mode", "off") if panel else "off"
        session_active = bool(getattr(panel, "active", False))
        talk_active = bool(self.talk_end)
        worker_alive = bool(getattr(self, "worker", None) and self.worker.is_alive())
        status_text = self.status.get()
        state = derive_state(
            status_text=status_text,
            mic_mode=mic_mode,
            session_active=session_active,
            talk_active=talk_active,
            worker_alive=worker_alive,
            finishing=bool(self.finish and self.finish.is_set()),
        )
        fraction = parse_progress(status_text)
        spec = STATES[state]
        if self.quick_mode and (
            state in ("listen", "wake", "decode", "working", "speaking")
            or session_active
            or talk_active
            or worker_alive
            or bool(self.pending)
            or bool(self.report_box.winfo_manager())
        ):
            self.set_quick_mode(False)
        self.orb.set_state(state)
        self.activity.update_state(state, fraction=fraction)
        if hasattr(self, "quick_bar"):
            self.quick_bar.set_state(state, fraction=fraction)
        multiline = "\n" in status_text or len(status_text) > 95
        want_justify = "left" if multiline else "center"
        want_anchor = "w" if multiline else "center"
        if self.status_label.cget("justify") != want_justify:
            self.status_label.configure(justify=want_justify, anchor=want_anchor)

        # Central microphone button label & color match live conversation state.
        if state == "listen":
            self._set_mic_button_style("Listening · End", COLORS["coral_soft"], COLORS["coral"], "#3E261B", "#8A5033", COLORS["coral"])
        elif state == "wake":
            self._set_mic_button_style("End standby", COLORS["amber_soft"], COLORS["amber"], "#3A2F1C", "#6E572E", COLORS["amber"])
        elif state == "decode":
            self._set_mic_button_style("Transcribing…", COLORS["blue_soft"], COLORS["blue"], "#1C2E47", "#335B8C", COLORS["blue"])
        elif state == "speaking":
            self._set_mic_button_style("Speaking · End", COLORS["accent_soft"], COLORS["mint"], "#1C4244", "#2B7A68", COLORS["mint"])
        elif state == "working":
            self._set_mic_button_style("Working · Stop", COLORS["blue_soft"], COLORS["blue"], "#1C2E47", "#335B8C", COLORS["blue"])
        elif session_active:
            self._set_mic_button_style("End session", COLORS["accent_soft"], COLORS["accent"], "#1E4652", "#2B6778", COLORS["accent"])
        else:
            self._set_mic_button_style("Talk to Stark", COLORS["mint"], COLORS["accent_ink"], COLORS["mint_hover"], COLORS["mint"], COLORS["mint"])

        if state != self._last_visual_state:
            self._last_visual_state = state
            self.state_badge.configure(
                text=spec["badge"],
                bg=spec["badge_bg"],
                fg=spec["badge_fg"],
            )
            self.panel.configure(highlightbackground=spec["rim"])
            self._report_accent.configure(bg=spec["color"])
            apply_dark_frame(self.root, border=spec["rim"])

        # Subtle turn / opt-in wake chip
        chip = ""
        if session_active and getattr(panel, "session", None):
            turns = getattr(panel.session, "turns", 0)
            chip = f"  ·  TURN {turns}/20" if turns else "  ·  CONVERSATION"
        elif session_active:
            chip = "  ·  SCOPE REVIEW"
        elif talk_active:
            chip = f"  ·  TALK {self.turns}/5"
        elif self.wake_pref.get():
            chip = "  ·  WAKE ON NEXT SESSION"
        if chip:
            if self.session_chip.cget("text") != chip:
                self.session_chip.configure(text=chip)
            if not self.session_chip.winfo_manager():
                self.session_chip.pack(side="left")
        elif self.session_chip.winfo_manager():
            self.session_chip.pack_forget()
        if not self.quick_mode:
            layout=(status_text,chip,mic_mode,tuple(self.buttons.pack_slaves()))
            if layout!=getattr(self,"_last_layout",None):
                self._last_layout=layout
                self._fit_height()

    def close(self):
        if self.closed:
            return
        self.closed=True
        self.chrome_closed.set()
        self.root.after_cancel(self.timer)
        self.stop()
        self.root.destroy()

    def end_talk(self):
        if self.talk_callback is not None:
            self.root.after_cancel(self.talk_callback)
            self.talk_callback = None
        self.talk_end = 0
        for b in (self.voice,self.voice_run,self.plan_button):
            set_button_enabled(b,True)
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
            self.status.set("Talk requires local Whisper. Use Speak once in Settings for one command.")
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
            set_button_enabled(b,False)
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
            self.warm_button.configure(text="Warm-up · "+("On" if state[0] else "Off"),
                                       fg=COLORS["mint"] if state[0] else COLORS["text_muted"])
            self.warm_note.set(state[1] or "Load on demand")

    def model_label(self):
        model = model_profile.selected()
        prefix = "Model" if model == model_profile.MODEL else "Next start"
        return prefix + " · " + model_profile.NAMES[model]

    def switch_model(self):
        current = model_profile.selected()
        target = model_profile.QWEN if current == model_profile.BONSAI else model_profile.BONSAI
        try:
            model_profile.save(target)
        except OSError:
            self.status.set("Could not save the local model preference.")
            return
        self.model_button.configure(text=self.model_label())
        if target == model_profile.MODEL:
            self.status.set("Keeping " + target + ".")
        else:
            self.status.set("Quit and reopen Stark to use " + target + ". Install it in Ollama first.")

    def toggle_warmup(self):
        self.warmup.configure(not self.warmup.on)
        self.show_warmup()

    def stop(self,*,keep_warm=False):
        self.typed_memory.clear()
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
        self.sync_visual_state()

    def drop_pages(self):
        if self.evidence and self.evidence.pages:
            self.evidence=replace(self.evidence,pages=(),expires=0)

    def reset_task(self):
        self.cancel.set()
        had_overlay = bool(
            self.report_box.winfo_manager()
            or self.run_button.winfo_manager()
            or self.next.winfo_manager()
        )
        self.report_box.pack_forget()
        self.entry.configure(state="normal")
        self.pending = None
        self.next.configure(state="disabled")
        self.next.pack_forget()
        self.run_button.pack_forget()
        self.run_button.configure(text="Run reviewed task")
        self.finish = None
        self.voice.configure(text="Dictate")
        self.voice_run.configure(text="Speak once")
        self.status.set("Press Talk to Stark or open Settings to type a task.")
        if had_overlay:
            self._fit_height()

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
        if self.talk_end or self.session_panel.active:
            return
        if self.quick_mode:
            self.set_quick_mode(False)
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
            landing=chrome_launch.parse_launch(goal) if not follow else None
            if landing:
                self.dialogue.set_goal(goal)
                self.pending=landing
                self.note_deadline=time.monotonic()+90
                self.status.set(landing.review())
                self.run_button.configure(text="Open Chrome")
                self.run_button.pack(side="left",pady=(8,0))
                self._fit_height()
                return
            if not follow and re.match(r"(?i)^(open|launch|start|visit|go to) (?:google )?chrome\b",request(goal)):
                raise AssistantError("Choose one known destination. Try Open Chrome and open Python docs. Nothing opened.")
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
                self._fit_height()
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
        action=None
        if not re.search(r"(?i)\b(?:calculator|calculate|compute)\b|https?://",goal):
            # Reuse the conversational rules without inheriting any app or tab grant.
            try:
                action,=voice_tasks.plan(goal,voice_tasks.Scope(chat=True),self.typed_memory)
            except (AssistantError,ValueError):
                action=None
            if action and action.kind in ("reply","answer","number"):
                answer=action.payload
                if action.kind=="number":
                    self.typed_memory.number=answer
                    answer="That's "+str(answer)+"."
                self.dialogue.set_goal(goal)
                self.dialogue.result=answer
                self.status.set(answer)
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
                              or parse_site(goal) or (action if action and action.kind=="chat" else None)
                              or (propose(goal,token) if compound(goal) else plan(task,token)))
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
                            if self.settings_open:
                                self.entry.focus_set()
                    continue
                self.finish = None
                self.voice.configure(text="Dictate")
                self.voice_run.configure(text="Speak once")
                if isinstance(result,tuple):
                    if result[0]:
                        self.goal.set(result[0])
                        if len(result)>1 and result[1]:
                            self.queue_spoken(result[0])
                        else:
                            self.status.set("Check the transcript before planning.")
                    else:
                        self.status.set("No words recognized. Wait for Listening, then speak. Try Settings → Scope & permissions → Mic check.")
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
                elif isinstance(result,voice_tasks.Action) and result.kind=="chat":
                    self.pending=result
                    self.note_deadline=time.monotonic()+90
                    self.status.set("Ask local Ollama with up to two recent typed exchanges? No app actions. Stop clears this context.")
                    self.show_report(result.payload)
                    self.run_button.configure(text="Ask locally")
                    self.run_button.pack(side="left",pady=(8,0))
                    self._fit_height()
                elif isinstance(result,Plan):
                    self.pending = result
                    if not result.calculation:
                        self.next.pack(side="right",pady=(8,0))
                    description = result.summary()
                    if eligible(result):
                        self.run_button.pack(side="left",pady=(8,0))
                        description += "\nRun once within 90s."
                        if result.calculation:
                            description += " Use a blank Calculator only."
                        elif not result.windows and "notepad" in result.task.lower():
                            description += " New blank Notepad only. No saving or sending."
                    self.status.set(description)
                    self.next.configure(state="normal")
                    self._fit_height()
                else:
                    self.status.set(result)
        if not self.session_panel.active:
            self.session_panel.show_mic("listen" if self.status.get().startswith("Listening locally") else "off")
        self.sync_visual_state()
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
        if self.quick_mode:
            self.set_quick_mode(False)
        lines=sum(max(1,(len(line)+41)//42) for line in (body.splitlines() or [""]))
        self.report_preview.configure(state="normal",height=max(3,min(10,lines)))
        self.report_preview.delete("1.0","end")
        self.report_preview.insert("1.0",body)
        self.report_preview.configure(state="disabled")
        self.report_preview.yview_moveto(0)
        self.report_box.pack(fill="x",pady=(px(self.ui_scale,8),0),before=self.buttons)
        self._fit_height()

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
        self._fit_height()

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
        if isinstance(proposal,voice_tasks.Action) and proposal.kind=="chat":
            token=self.cancel
            if token.is_set() or time.monotonic()>=self.note_deadline:
                self.stop()
                return
            self.pending=None
            self.run_button.pack_forget()
            self.entry.configure(state="disabled")
            self.status.set("Thinking locally…")
            def ask():
                try:
                    answer=voice_tasks.local_answer(proposal.payload,self.typed_memory,token)
                except Exception:
                    answer="Local Ollama couldn't answer. Check the model and try again."
                self.events.put((token,{"message":answer,"final":True,"report_text":answer}))
            self.worker=threading.Thread(target=ask,daemon=True)
            self.worker.start()
            return
        if isinstance(proposal,chrome_launch.Launch):
            token=self.cancel
            if (token.is_set() or time.monotonic()>=self.note_deadline or
                    chrome_launch.parse_launch(self.goal.get())!=proposal):
                self.stop()
                self.status.set("Chrome review expired or changed. Review again.")
                return
            self.pending=None
            self.run_button.pack_forget()
            self.entry.configure(state="disabled")
            self.dialogue.started()
            self.status.set("Starting isolated Chrome. Stop cancels the launch.")
            def open_chrome():
                result=chrome_launch.launch(proposal,token,self.chrome_closed)
                self.events.put((token,{"message":result,"final":True}))
            self.worker=threading.Thread(target=open_chrome,daemon=True)
            self.worker.start()
            return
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
                result = (transcribe(finish,token,15,on_decode=decoding,dictation=not automatic),automatic)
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
        self._cancel_expand_anim()
        if self.quick_mode:
            self.set_quick_mode(False)
            self._cancel_expand_anim()
        self.orb.stop()
        self.activity.stop()
        self.quick_bar.stop()
        self.quick_bar.destroy()
        self.root.unbind("<Escape>")
        self.root.unbind("<Control-o>")
        self.root.unbind("<Control-m>")
        self.root.unbind("<Control-comma>")
        self.root.minsize(0, 0)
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
        launcher.set_quick_mode(True)
        window.deiconify()
        window.state("normal")
        clamp_window(window)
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
            launcher.chrome_closed.set()
            keys.close()
        if not launcher.restart:
            break
