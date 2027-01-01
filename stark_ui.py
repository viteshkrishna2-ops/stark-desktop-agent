"""UI-only theme, DPI scaling, and lightweight floating HUD widgets for Stark.

Pure tkinter + optional Windows DWM dark-frame polish. No microphone, network,
keyboard hook, security, or execution side effects.
"""
import ctypes
from ctypes import wintypes as w
import json
import math
import os
from pathlib import Path
import re
import tkinter as tk
from tkinter import ttk


# Deep obsidian / titanium palette inspired by precision optical instruments.
COLORS = {
    "bg": "#0B0F14",          # Floating shell background
    "surface": "#121922",     # Command bar, drawer, result card
    "inset": "#17212C",       # Input wells, chips, secondary controls
    "hover": "#212F3E",       # Control hover surface
    "pressed": "#0E141C",     # Pressed surface
    "border": "#1F2D3B",      # Hairline structural divider
    "border_hi": "#2E4357",   # Subtle raised border
    "text": "#EDF3F8",        # Primary high-contrast ink (>15:1 on bg)
    "text_dim": "#A7B7C7",    # Secondary ink (>7:1 on surface)
    "text_muted": "#8296AB",  # Hints / shortcuts (>5.4:1 on bg)
    "accent": "#4FD1E5",      # Signature cyan-ice focus & active rim
    "accent_soft": "#17343D", # Subtle cyan pill fill
    "accent_ink": "#071318",  # Dark ink on bright cyan/mint buttons
    "mint": "#5CE5BE",        # Primary action & speaking harmonic
    "mint_hover": "#7BF0CE",
    "amber": "#E8B86B",       # Offline wake standby ("Hey Stark")
    "amber_soft": "#2A2215",
    "coral": "#FF9F68",       # Live microphone active
    "coral_soft": "#2E1C14",
    "blue": "#6AA8FF",        # Working / planning / transcribing
    "blue_soft": "#152336",
    "stop": "#B3263E",        # Prominent emergency Stop fill
    "stop_hover": "#CE314C",
    "stop_press": "#8C1A2E",
    "stop_border": "#EA647B",
    "stop_soft": "#291318",
    "focus": "#5FE0F5",       # High-visibility keyboard focus ring
}


# Visual state descriptors (label, primary arc hex, badge bg, badge fg, shell rim hex).
STATES = {
    "idle": {
        "badge": "READY",
        "color": COLORS["accent"],
        "badge_bg": COLORS["inset"],
        "badge_fg": COLORS["text_dim"],
        "rim": COLORS["border_hi"],
        "tick": "#283949",
        "fps_ms": 140,
    },
    "wake": {
        "badge": "STANDBY",
        "color": COLORS["amber"],
        "badge_bg": COLORS["amber_soft"],
        "badge_fg": COLORS["amber"],
        "rim": "#6E572E",
        "tick": "#4D3D23",
        "fps_ms": 48,
    },
    "listen": {
        "badge": "LISTENING",
        "color": COLORS["coral"],
        "badge_bg": COLORS["coral_soft"],
        "badge_fg": COLORS["coral"],
        "rim": "#8A5033",
        "tick": "#5E3724",
        "fps_ms": 34,
    },
    "decode": {
        "badge": "TRANSCRIBING",
        "color": COLORS["blue"],
        "badge_bg": COLORS["blue_soft"],
        "badge_fg": COLORS["blue"],
        "rim": "#335B8C",
        "tick": "#254062",
        "fps_ms": 34,
    },
    "working": {
        "badge": "WORKING",
        "color": COLORS["blue"],
        "badge_bg": COLORS["blue_soft"],
        "badge_fg": COLORS["blue"],
        "rim": "#335B8C",
        "tick": "#254062",
        "fps_ms": 34,
    },
    "speaking": {
        "badge": "SPEAKING",
        "color": COLORS["mint"],
        "badge_bg": COLORS["accent_soft"],
        "badge_fg": COLORS["mint"],
        "rim": "#2B7A68",
        "tick": "#1E5247",
        "fps_ms": 34,
    },
    "stopped": {
        "badge": "STOPPED",
        "color": COLORS["stop_border"],
        "badge_bg": COLORS["stop_soft"],
        "badge_fg": "#F7A6B4",
        "rim": "#6A2633",
        "tick": "#471C25",
        "fps_ms": 180,
    },
}

_FRACTION_RE = re.compile(r"\b(\d+)\s*/\s*(\d+)\b")
_STOP_RE = re.compile(
    r"^(?:Stopped\.|Voice permission expired|Manual takeover|Focus changed|"
    r"Wake listening ended|Repeated audio error|Session paused|Session ended|"
    r"No clear speech|Conversation ended|No speech recognized|Selection cancelled|"
    r"Window review expired|Note review expired|Paused\.)",
    re.I,
)
_WORK_RE = re.compile(
    r"^(?:Planning locally|Checking |Validating approved targets|Creating and verifying|"
    r"Voice session starting|Requesting |Requested local Ollama|Following |"
    r"Waiting for the local planner|Opening |Observing |Rechecking |Searching |"
    r"Reading |Preparing |Watching the approved windows)",
    re.I,
)


def dpi_scale(root):
    """Return UI scale factor relative to 96 DPI (1.0 at 100%, 1.25 at 125%, ...)."""
    try:
        user = ctypes.windll.user32
        hwnd = w.HWND(root.winfo_id())
        if hasattr(user, "GetDpiForWindow") and hwnd:
            dpi = user.GetDpiForWindow(hwnd)
            if dpi and 48 <= dpi <= 480:
                return dpi / 96.0
        if hasattr(user, "GetDpiForSystem"):
            dpi = user.GetDpiForSystem()
            if dpi and 48 <= dpi <= 480:
                return dpi / 96.0
    except Exception:
        pass
    try:
        return max(1.0, float(root.tk.call("tk", "scaling")) / (96.0 / 72.0))
    except Exception:
        return 1.0


def px(scale, value):
    """Scale a logical pixel measurement safely to an integer >= 1 when non-zero."""
    if value == 0:
        return 0
    return max(1, int(round(value * scale)))


def parse_progress(text):
    """Extract a bounded (done, total) ratio from status text, if present."""
    if not text:
        return None
    match = _FRACTION_RE.search(text)
    if not match:
        return None
    done, total = int(match.group(1)), int(match.group(2))
    if total <= 0 or total > 50 or done > total:
        return None
    # Ignore dates/URLs; Stark emits counts like "1/3 verified" or "2/5".
    if "verified" in text.lower() or "listening locally" in text.lower() or total <= 20:
        return done / total
    return None


def derive_state(status_text="", mic_mode="off", session_active=False,
                 talk_active=False, worker_alive=False, finishing=False):
    """Map existing launcher & session text/flags to a clean visual state."""
    text = (status_text or "").strip()
    if mic_mode == "interrupt":
        return "speaking"
    if mic_mode in ("listen","quiet","phrase","test"):
        return "listen"
    if mic_mode == "wake":
        return "wake"
    if mic_mode == "decode":
        return "decode"
    lower = text.lower()
    if lower.startswith("speaking locally"):
        return "speaking"
    if lower.startswith(("listening locally", "say “hey stark”", 'say "hey stark"')):
        return "listen" if lower.startswith("listening") else "wake"
    if "transcribing locally" in lower or finishing:
        return "decode"
    if _STOP_RE.search(text):
        return "stopped"
    if _WORK_RE.search(text) or worker_alive:
        return "working"
    prog = parse_progress(text)
    if prog is not None and prog < 1.0 and "verified" in lower:
        return "working"
    if talk_active:
        return "listen"
    if session_active and "choose the scope" in lower:
        return "idle"
    if session_active and "paired" in lower:
        return "idle"
    return "idle"


def format_shortcuts_line(raw):
    """Render overlay_keys status text cleanly (including its escaped \\n)."""
    if not raw:
        return "Esc stops  ·  Ctrl+O local file  ·  Ctrl+M compact HUD"
    cleaned = raw.replace("\\n", "  ·  ").replace("\n", "  ·  ")
    cleaned = re.sub(r"\s{3,}", "  ·  ", cleaned).strip(" ·")
    return cleaned


def apply_dark_frame(root, color=None, border=None, text_color=None):
    """Apply Windows 10/11 DWM dark title bar, border tint, and rounded corners.

    Safe no-op on older Windows versions or non-Windows environments.
    """
    try:
        user = ctypes.windll.user32
        dwm = ctypes.windll.dwmapi
        user.GetAncestor.restype = w.HWND
        hwnd = user.GetAncestor(w.HWND(root.winfo_id()), 2)
        if not hwnd:
            return
        def colorref(hex_color):
            h = hex_color.lstrip("#")
            r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
            return ctypes.c_uint(r | (g << 8) | (b << 16))
        def set_attr(attr, value):
            dwm.DwmSetWindowAttribute(
                hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)
            )
        set_attr(20, ctypes.c_int(1))  # DWMWA_USE_IMMUTABLE_DARK_MODE
        set_attr(33, ctypes.c_int(2))  # DWMWA_WINDOW_CORNER_PREFERENCE = DWMWCP_ROUND
        if color:
            set_attr(35, colorref(color))       # DWMWA_CAPTION_COLOR
        if border:
            set_attr(34, colorref(border))      # DWMWA_BORDER_COLOR
        if text_color:
            set_attr(36, colorref(text_color))  # DWMWA_TEXT_COLOR
    except Exception:
        pass


def work_area():
    """Return usable desktop work area (left, top, right, bottom) in pixels."""
    try:
        rect = w.RECT()
        ok = ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0)
        if ok:
            return rect.left, rect.top, rect.right, rect.bottom
    except Exception:
        pass
    try:
        user = ctypes.windll.user32
        return 0, 0, user.GetSystemMetrics(0), user.GetSystemMetrics(1)
    except Exception:
        return 0, 0, 1920, 1080


def clamp_window(root, width=None, height=None, margin=12):
    """Keep the floating HUD fully inside the monitor work area at any scaling."""
    try:
        root.update_idletasks()
        left, top, right, bottom = work_area()
        win_w = width if width is not None else max(root.winfo_width(), root.winfo_reqwidth())
        win_h = height if height is not None else max(root.winfo_height(), root.winfo_reqheight())
        max_w = max(320, right - left - margin * 2)
        max_h = max(120, bottom - top - margin * 2)
        win_w = min(win_w, max_w)
        win_h = min(win_h, max_h)
        cur_x, cur_y = root.winfo_x(), root.winfo_y()
        x = min(max(cur_x, left + margin), right - win_w - margin)
        y = min(max(cur_y, top + margin), bottom - win_h - margin)
        if width is not None or height is not None:
            root.geometry(f"{win_w}x{win_h}+{x}+{y}")
        elif x != cur_x or y != cur_y:
            root.geometry(f"+{x}+{y}")
    except Exception:
        pass


def configure_ttk_styles(root):
    """Register Stark-prefixed ttk styles without altering child review windows."""
    style = ttk.Style(root)
    try:
        if "clam" in style.theme_names():
            style.theme_use("clam")
    except Exception:
        pass
    style.configure(
        "Stark.TButton",
        background=COLORS["inset"],
        foreground=COLORS["text"],
        bordercolor=COLORS["border_hi"],
        lightcolor=COLORS["inset"],
        darkcolor=COLORS["inset"],
        focuscolor=COLORS["focus"],
        focusthickness=2,
        padding=(12, 6),
        font=("Segoe UI Semibold", 9),
    )
    style.map(
        "Stark.TButton",
        background=[("active", COLORS["hover"]), ("pressed", COLORS["pressed"]),
                    ("disabled", COLORS["surface"])],
        foreground=[("disabled", COLORS["text_muted"])],
        bordercolor=[("focus", COLORS["focus"]), ("active", COLORS["accent"])],
    )
    style.configure(
        "Stark.TEntry",
        fieldbackground=COLORS["inset"],
        foreground=COLORS["text"],
        insertcolor=COLORS["text"],
        bordercolor=COLORS["border_hi"],
        lightcolor=COLORS["border_hi"],
        darkcolor=COLORS["border_hi"],
        padding=(8, 6),
    )
    style.map(
        "Stark.TEntry",
        bordercolor=[("focus", COLORS["focus"])],
        fieldbackground=[("disabled", COLORS["surface"])],
        foreground=[("disabled", COLORS["text_muted"])],
    )
    style.configure(
        "Stark.TCombobox",
        fieldbackground=COLORS["inset"],
        background=COLORS["inset"],
        foreground=COLORS["text"],
        arrowcolor=COLORS["text_dim"],
        bordercolor=COLORS["border_hi"],
        lightcolor=COLORS["inset"],
        darkcolor=COLORS["inset"],
        padding=(8, 5),
        selectbackground=COLORS["accent_soft"],
        selectforeground=COLORS["text"],
    )
    style.map(
        "Stark.TCombobox",
        bordercolor=[("focus", COLORS["focus"])],
        fieldbackground=[("readonly", COLORS["inset"]), ("disabled", COLORS["surface"])],
        foreground=[("readonly", COLORS["text"]), ("disabled", COLORS["text_muted"])],
        arrowcolor=[("active", COLORS["accent"])],
    )
    style.configure(
        "Stark.Vertical.TScrollbar",
        background=COLORS["inset"],
        troughcolor=COLORS["surface"],
        bordercolor=COLORS["surface"],
        arrowcolor=COLORS["text_muted"],
        lightcolor=COLORS["inset"],
        darkcolor=COLORS["inset"],
        width=9,
    )
    style.map(
        "Stark.Vertical.TScrollbar",
        background=[("active", COLORS["border_hi"]), ("pressed", COLORS["accent"])],
    )
    # Darken combobox dropdown popups globally only for widgets using Stark.TCombobox
    try:
        root.option_add("*TCombobox*Listbox.background", COLORS["surface"])
        root.option_add("*TCombobox*Listbox.foreground", COLORS["text"])
        root.option_add("*TCombobox*Listbox.selectBackground", COLORS["accent_soft"])
        root.option_add("*TCombobox*Listbox.selectForeground", COLORS["text"])
        root.option_add("*TCombobox*Listbox.font", ("Segoe UI", 9))
    except Exception:
        pass
    return style


def make_button(parent, label, command, *, bg=None, fg=None, hover=None,
                border=None, focus_color=None, font=None, padx=10, pady=4,
                scale=1.0, active_bg=None, active_fg=None, cursor="hand2"):
    """Create a crisp flat tk.Button with hover tint and high-contrast focus ring."""
    base_bg = bg or COLORS["inset"]
    base_fg = fg or COLORS["text"]
    hover_bg = hover or (COLORS["hover"] if base_bg in (COLORS["inset"], COLORS["surface"], COLORS["bg"]) else base_bg)
    ring_off = border or base_bg
    ring_on = focus_color or COLORS["focus"]
    btn = tk.Button(
        parent,
        text=label,
        command=command,
        bg=base_bg,
        fg=base_fg,
        activebackground=active_bg or hover_bg,
        activeforeground=active_fg or base_fg,
        disabledforeground=COLORS["text_muted"],
        relief="flat",
        bd=0,
        cursor=cursor,
        padx=px(scale, padx),
        pady=px(scale, pady),
        font=font or ("Segoe UI Semibold", 9),
        takefocus=1,
        highlightthickness=2,
        highlightbackground=ring_off,
        highlightcolor=ring_on,
    )
    btn._stark_bg = base_bg
    btn._stark_fg = base_fg
    btn._stark_hover = hover_bg
    btn._stark_ring = ring_off
    btn._stark_focus = ring_on

    def on_enter(_):
        if str(btn.cget("state")) != "disabled":
            btn.configure(bg=btn._stark_hover)

    def on_leave(_):
        if str(btn.cget("state")) != "disabled":
            btn.configure(bg=btn._stark_bg)

    def on_focus_in(_):
        btn.configure(highlightbackground=btn._stark_focus)

    def on_focus_out(_):
        if str(btn.cget("state")) == "disabled":
            btn.configure(highlightbackground=COLORS["border"])
        else:
            btn.configure(highlightbackground=btn._stark_ring)

    # Focus can move from the submitting entry to this button between a
    # Return press and release. Never invoke on a release alone.
    pressed = False
    def press(_):
        nonlocal pressed
        pressed = str(btn.cget("state")) != "disabled"
        return "break"
    def on_return(event):
        nonlocal pressed
        invoke = pressed and event.type == tk.EventType.KeyRelease
        pressed = False
        if invoke and str(btn.cget("state")) != "disabled":
            btn.invoke()
        if event.type == tk.EventType.KeyRelease:
            return "break"

    btn.bind("<Enter>", on_enter)
    btn.bind("<Leave>", on_leave)
    btn.bind("<FocusIn>", on_focus_in)
    btn.bind("<FocusOut>", on_focus_out)
    btn.bind("<FocusOut>", on_return, add="+")
    btn.bind("<Return>", press)
    btn.bind("<KeyRelease-Return>", on_return)
    return btn


def set_button_enabled(btn, enabled):
    """Enable/disable a button while preserving readable dark-theme contrast."""
    state = "normal" if enabled else "disabled"
    btn.configure(state=state)
    if hasattr(btn, "_stark_bg"):
        if enabled:
            btn.configure(
                bg=btn._stark_bg,
                fg=btn._stark_fg,
                highlightbackground=btn._stark_ring,
                cursor="hand2",
            )
        else:
            btn.configure(
                bg=COLORS["inset"],
                fg=COLORS["text_muted"],
                highlightbackground=COLORS["border"],
                cursor="arrow",
            )


class ArcOrb(tk.Canvas):
    """Subtle, original optical-instrument listening & state indicator.

    Draws concentric arcs, precision radial ticks, a breathing halo, and a
    luminous central core. Uses constant canvas item count (zero churn) and
    automatically cancels its animation timer on destroy.
    """

    def __init__(self, parent, size=44, scale=1.0, bg=COLORS["bg"]):
        self._px_size = max(32, px(scale, size))
        super().__init__(
            parent,
            width=self._px_size,
            height=self._px_size,
            bg=bg,
            bd=0,
            highlightthickness=0,
            takefocus=0,
        )
        self.scale = scale
        self._state = "idle"
        self._phase = 0.0
        self._host = self.winfo_toplevel()
        self._after_id = None
        self._alive = True
        self._build()
        self.bind("<Destroy>", self._on_destroy)
        self._schedule()

    def _build(self):
        s = self._px_size
        self._cx = self._cy = s / 2.0
        self._r_tick_in = s * 0.415
        self._r_tick_out = s * 0.47
        self._r_outer = s * 0.38
        self._r_mid = s * 0.275
        self._r_halo = s * 0.205
        self._r_core = s * 0.125
        w_outer = max(1.6, s * 0.042)
        w_mid = max(1.3, s * 0.032)

        # 12 subtle radial ticks
        self._ticks = []
        for i in range(12):
            ang = math.radians(i * 30 - 90)
            x1 = self._cx + math.cos(ang) * self._r_tick_in
            y1 = self._cy + math.sin(ang) * self._r_tick_in
            x2 = self._cx + math.cos(ang) * self._r_tick_out
            y2 = self._cy + math.sin(ang) * self._r_tick_out
            width = max(1.0, s * (0.026 if i % 3 == 0 else 0.017))
            self._ticks.append(
                self.create_line(x1, y1, x2, y2, fill="#283949", width=width, capstyle="round")
            )

        # Ambient base ring
        c, r = self._cx, self._r_outer
        self._base_ring = self.create_oval(
            c - r, c - r, c + r, c + r, outline="#1C2936", width=1.0
        )

        # Outer precision arc segments
        self._arc_a = self.create_arc(
            c - r, c - r, c + r, c + r,
            start=25, extent=115, style="arc",
            outline=COLORS["accent"], width=w_outer,
        )
        self._arc_b = self.create_arc(
            c - r, c - r, c + r, c + r,
            start=205, extent=115, style="arc",
            outline=COLORS["accent"], width=w_outer,
        )

        # Counter-rotating inner arc
        rm = self._r_mid
        self._inner_arc_a = self.create_arc(
            c - rm, c - rm, c + rm, c + rm,
            start=110, extent=75, style="arc",
            outline="#2A6272", width=w_mid,
        )
        self._inner_arc_b = self.create_arc(
            c - rm, c - rm, c + rm, c + rm,
            start=290, extent=75, style="arc",
            outline="#2A6272", width=w_mid,
        )

        # Resonant halo ring (expands softly in listen/wake/speaking)
        rh = self._r_halo
        self._halo = self.create_oval(
            c - rh, c - rh, c + rh, c + rh,
            outline="#2A6272", width=max(1.0, s * 0.022),
        )

        # Central core lens
        rc = self._r_core
        self._core = self.create_oval(
            c - rc, c - rc, c + rc, c + rc,
            fill=COLORS["accent"], outline="",
        )
        # Tiny subtle lens highlight
        off = rc * 0.28
        rs = max(1.2, rc * 0.32)
        self._spec = self.create_oval(
            c - off - rs, c - off - rs, c - off + rs, c - off + rs,
            fill="#FFFFFF", outline="",
        )

    def set_state(self, state):
        if state not in STATES:
            state = "idle"
        if state != self._state:
            self._state = state
            self._draw_frame()
            self._cancel_timer()
            self._schedule()

    @property
    def state(self):
        return self._state

    def _schedule(self):
        if not self._alive:
            return
        delay = STATES[self._state]["fps_ms"]
        try:
            self._after_id = self._host.after(delay, self._tick)
        except Exception:
            self._after_id = None

    def _tick(self):
        self._after_id = None
        if not self._alive:
            return
        try:
            if not self.winfo_exists():
                return
            if not self.winfo_viewable():
                # Low-cost idle polling while minimized/hidden
                self._after_id = self._host.after(320, self._tick)
                return
        except Exception:
            return

        if self._state == "idle":
            self._phase += 0.09
        elif self._state == "wake":
            self._phase += 0.14
        elif self._state == "listen":
            self._phase += 0.24
        elif self._state in ("decode", "working"):
            self._phase += 0.26
        elif self._state == "speaking":
            self._phase += 0.28
        else:  # stopped
            self._phase += 0.0
        self._draw_frame()
        self._schedule()

    def _blend(self, color_hex, alpha):
        """Blend foreground hex toward shell bg by alpha in [0, 1]."""
        bg = COLORS["bg"]
        fg = color_hex
        a = max(0.0, min(1.0, alpha))
        r = int(int(bg[1:3], 16) * (1 - a) + int(fg[1:3], 16) * a)
        g = int(int(bg[3:5], 16) * (1 - a) + int(fg[3:5], 16) * a)
        b = int(int(bg[5:7], 16) * (1 - a) + int(fg[5:7], 16) * a)
        return f"#{r:02x}{g:02x}{b:02x}"

    def _draw_frame(self):
        spec = STATES[self._state]
        col = spec["color"]
        p = self._phase
        c = self._cx
        breath = (math.sin(p) + 1.0) * 0.5  # 0..1

        if self._state == "idle":
            ang_out = (p * 14) % 360
            ang_in = (-p * 9) % 360
            ext_out, ext_in = 84, 52
            outer_col = self._blend(col, 0.55 + 0.18 * breath)
            inner_col = self._blend(col, 0.28 + 0.12 * breath)
            halo_r = self._r_halo * (0.94 + 0.07 * breath)
            halo_col = self._blend(col, 0.20 + 0.14 * breath)
            core_r = self._r_core * (0.92 + 0.08 * breath)
            core_col = self._blend(col, 0.72 + 0.18 * breath)
        elif self._state == "wake":
            ang_out = (p * 26) % 360
            ang_in = (-p * 16) % 360
            ext_out, ext_in = 104, 62
            outer_col = self._blend(col, 0.70 + 0.26 * breath)
            inner_col = self._blend(col, 0.42 + 0.18 * breath)
            halo_r = self._r_halo * (0.92 + 0.26 * breath)
            halo_col = self._blend(col, 0.28 + 0.38 * breath)
            core_r = self._r_core * (0.95 + 0.14 * breath)
            core_col = col
        elif self._state == "listen":
            ang_out = (p * 42) % 360
            ang_in = (-p * 30) % 360
            ext_out, ext_in = 118, 76
            outer_col = self._blend(col, 0.85 + 0.15 * breath)
            inner_col = self._blend(col, 0.62 + 0.24 * breath)
            halo_r = self._r_halo * (0.92 + 0.40 * breath)
            halo_col = self._blend(col, 0.40 + 0.50 * (1.0 - breath * 0.5))
            core_r = self._r_core * (0.96 + 0.24 * breath)
            core_col = col
        elif self._state in ("decode", "working"):
            ang_out = (p * 62) % 360
            ang_in = (-p * 48) % 360
            ext_out, ext_in = 128, 68
            outer_col = col
            inner_col = self._blend(col, 0.55)
            halo_r = self._r_halo * (1.0 + 0.12 * math.sin(p * 1.4))
            halo_col = self._blend(col, 0.36 + 0.22 * breath)
            core_r = self._r_core * (0.92 + 0.12 * breath)
            core_col = self._blend(col, 0.88)
        elif self._state == "speaking":
            wave = (math.sin(p * 2.1) * 0.5 + 0.5)
            ang_out = (p * 28) % 360
            ang_in = (-p * 22) % 360
            ext_out, ext_in = 132 + 16 * wave, 82 + 14 * (1 - wave)
            outer_col = self._blend(col, 0.82 + 0.18 * wave)
            inner_col = self._blend(col, 0.55 + 0.30 * (1 - wave))
            halo_r = self._r_halo * (0.95 + 0.38 * wave)
            halo_col = self._blend(col, 0.35 + 0.48 * wave)
            core_r = self._r_core * (0.96 + 0.22 * wave)
            core_col = col
        else:  # stopped
            ang_out, ang_in = 25, 110
            ext_out, ext_in = 92, 48
            outer_col = self._blend(col, 0.65)
            inner_col = self._blend(col, 0.30)
            halo_r = self._r_halo * 0.96
            halo_col = self._blend(col, 0.22)
            core_r = self._r_core * 0.88
            core_col = self._blend(col, 0.65)

        try:
            self.itemconfigure(self._arc_a, start=ang_out, extent=ext_out, outline=outer_col)
            self.itemconfigure(self._arc_b, start=(ang_out + 180) % 360, extent=ext_out, outline=outer_col)
            self.itemconfigure(self._inner_arc_a, start=ang_in, extent=ext_in, outline=inner_col)
            self.itemconfigure(self._inner_arc_b, start=(ang_in + 180) % 360, extent=ext_in, outline=inner_col)
            self.coords(self._halo, c - halo_r, c - halo_r, c + halo_r, c + halo_r)
            self.itemconfigure(self._halo, outline=halo_col)
            self.coords(self._core, c - core_r, c - core_r, c + core_r, c + core_r)
            self.itemconfigure(self._core, fill=core_col)
            off = core_r * 0.28
            rs = max(1.1, core_r * 0.30)
            self.coords(self._spec, c - off - rs, c - off - rs, c - off + rs, c - off + rs)
            self.itemconfigure(self._spec, fill=self._blend("#FFFFFF", 0.55 if self._state != "stopped" else 0.25))
            for idx, tick in enumerate(self._ticks):
                if self._state in ("listen", "working", "decode", "speaking"):
                    lit = 0.25 + 0.65 * max(0.0, math.cos(math.radians(idx * 30 - ang_out)))
                    self.itemconfigure(tick, fill=self._blend(col, lit))
                elif self._state == "wake":
                    self.itemconfigure(tick, fill=self._blend(col, 0.24 + 0.22 * breath))
                else:
                    self.itemconfigure(tick, fill=spec["tick"])
        except Exception:
            pass

    def _cancel_timer(self):
        aid = self._after_id
        self._after_id = None
        if aid is not None:
            try:
                if aid in self._host.tk.call("after", "info"):
                    self._host.after_cancel(aid)
            except Exception:
                pass

    def stop(self):
        self._alive = False
        self._cancel_timer()

    def _on_destroy(self, event=None):
        if event is None or event.widget is self:
            self.stop()


class ActivityBar(tk.Canvas):
    """Razor-thin 3px determinate or indeterminate progress indicator."""

    def __init__(self, parent, height=3, scale=1.0, bg=COLORS["border"]):
        self._h = max(2, px(scale, height))
        super().__init__(parent, height=self._h, bg=bg, bd=0, highlightthickness=0, takefocus=0)
        self._state = "idle"
        self._fraction = None
        self._pos = 0.0
        self._bar = self.create_rectangle(0, 0, 0, self._h, fill=COLORS["accent"], width=0)
        self._host = self.winfo_toplevel()
        self._after_id = None
        self._alive = True
        self.bind("<Configure>", lambda _: self._draw())
        self.bind("<Destroy>", self._on_destroy)

    def update_state(self, state, fraction=None):
        if state not in STATES:
            state = "idle"
        changed = (state != self._state) or (fraction != self._fraction)
        self._state = state
        self._fraction = fraction
        if changed:
            self._draw()
            if state in ("working", "decode", "listen", "speaking") and fraction is None:
                if self._after_id is None:
                    self._schedule()
            elif self._after_id is not None:
                self._cancel_timer()

    def _schedule(self):
        if not self._alive:
            return
        try:
            self._after_id = self._host.after(34, self._tick)
        except Exception:
            self._after_id = None

    def _tick(self):
        self._after_id = None
        if not self._alive:
            return
        try:
            if not self.winfo_exists():
                return
            if not self.winfo_viewable():
                self._after_id = self._host.after(280, self._tick)
                return
        except Exception:
            return
        if self._state in ("working", "decode", "listen", "speaking") and self._fraction is None:
            self._pos = (self._pos + 0.026) % 1.32
            self._draw()
            self._schedule()

    def _draw(self):
        try:
            w_px = max(1, self.winfo_width())
            color = STATES[self._state]["color"]
            if self._fraction is not None:
                fill_w = int(round(w_px * max(0.0, min(1.0, self._fraction))))
                self.coords(self._bar, 0, 0, fill_w, self._h)
                self.itemconfigure(self._bar, fill=color)
            elif self._state in ("working", "decode", "listen", "speaking"):
                seg_w = max(24, int(w_px * 0.28))
                x1 = int((self._pos - 0.30) * w_px)
                x2 = x1 + seg_w
                self.coords(self._bar, max(0, x1), 0, min(w_px, x2), self._h)
                self.itemconfigure(self._bar, fill=color)
            elif self._state == "wake":
                self.coords(self._bar, 0, 0, w_px, self._h)
                self.itemconfigure(self._bar, fill="#4D3D23")
            elif self._state == "stopped":
                self.coords(self._bar, 0, 0, w_px, self._h)
                self.itemconfigure(self._bar, fill="#5E2330")
            else:
                self.coords(self._bar, 0, 0, 0, self._h)
        except Exception:
            pass

    def _cancel_timer(self):
        aid = self._after_id
        self._after_id = None
        if aid is not None:
            try:
                if aid in self._host.tk.call("after", "info"):
                    self._host.after_cancel(aid)
            except Exception:
                pass

    def stop(self):
        self._alive = False
        self._cancel_timer()

    def _on_destroy(self, event=None):
        if event is None or event.widget is self:
            self.stop()


class MicIcon(tk.Canvas):
    """Crisp vector microphone glyph that scales cleanly from 100% to 200% DPI."""

    def __init__(self, parent, size=20, scale=1.0, bg=COLORS["bg"], fg=COLORS["accent"]):
        s = max(16, px(scale, size))
        super().__init__(parent, width=s, height=s, bg=bg, bd=0, highlightthickness=0, takefocus=0)
        self._fg = fg
        self._stroke = max(1.4, s * 0.088)
        cx = s / 2.0
        # Tall capsule body
        cw, ch_top, ch_bot = s * 0.165, s * 0.09, s * 0.54
        self._capsule = self.create_oval(
            cx - cw, ch_top, cx + cw, ch_bot,
            fill=fg, outline="",
        )
        # Cradle U-arc with clean breathing gap around capsule
        aw, ay_top, ay_bot = s * 0.31, s * 0.24, s * 0.67
        self._cradle = self.create_arc(
            cx - aw, ay_top, cx + aw, ay_bot,
            start=180, extent=180, style="arc",
            outline=fg, width=self._stroke,
        )
        # Stem & base foot
        self._stem = self.create_line(
            cx, ay_bot, cx, s * 0.87,
            fill=fg, width=self._stroke, capstyle="round",
        )
        self._base = self.create_line(
            cx - s * 0.21, s * 0.87, cx + s * 0.21, s * 0.87,
            fill=fg, width=self._stroke, capstyle="round",
        )

    def set_color(self, fg):
        if fg == self._fg:
            return
        self._fg = fg
        try:
            self.itemconfigure(self._capsule, fill=fg)
            self.itemconfigure(self._cradle, outline=fg)
            self.itemconfigure(self._stem, fill=fg)
            self.itemconfigure(self._base, fill=fg)
        except Exception:
            pass


class GearButton(tk.Canvas):
    """Crisp vector settings gear button with hover tint, focus ring, and invoke()."""

    def __init__(self, parent, command, size=28, scale=1.0, bg=COLORS["bg"], fg=COLORS["text_dim"]):
        self._s = s = max(24, px(scale, size))
        self._bg = bg
        self._fg = fg
        self._active = False
        self._command = command
        super().__init__(
            parent,
            width=s,
            height=s,
            bg=bg,
            bd=0,
            highlightthickness=2,
            highlightbackground=bg,
            highlightcolor=COLORS["focus"],
            takefocus=1,
            cursor="hand2",
        )
        cx = cy = s / 2.0
        r_outer = s * 0.36
        r_body = s * 0.255
        r_hole = s * 0.115
        tooth_w = max(2.2, s * 0.12)
        self._teeth = []
        for i in range(8):
            ang = math.radians(i * 45)
            x1 = cx + math.cos(ang) * (r_body * 0.65)
            y1 = cy + math.sin(ang) * (r_body * 0.65)
            x2 = cx + math.cos(ang) * r_outer
            y2 = cy + math.sin(ang) * r_outer
            self._teeth.append(
                self.create_line(x1, y1, x2, y2, fill=fg, width=tooth_w, capstyle="butt")
            )
        self._ring = self.create_oval(
            cx - r_body, cy - r_body, cx + r_body, cy + r_body,
            fill=fg, outline="",
        )
        self._hole = self.create_oval(
            cx - r_hole, cy - r_hole, cx + r_hole, cy + r_hole,
            fill=bg, outline="",
        )
        self.bind("<Button-1>", lambda _e: self.invoke())
        self.bind("<Return>", lambda _e: (self.invoke(), "break")[1])
        self.bind("<space>", lambda _e: (self.invoke(), "break")[1])
        self.bind("<Enter>", lambda _e: self._set_visual(hover=True))
        self.bind("<Leave>", lambda _e: self._set_visual(hover=False))
        self.bind("<FocusIn>", lambda _e: self.configure(highlightbackground=COLORS["focus"]))
        self.bind("<FocusOut>", lambda _e: self.configure(highlightbackground=self._ring_color()))

    def _ring_color(self):
        return COLORS["border_hi"] if self._active else self._bg

    def _set_visual(self, hover=False):
        bg = COLORS["surface"] if (hover or self._active) else self._bg
        fg = COLORS["accent"] if self._active else (COLORS["text"] if hover else self._fg)
        self.configure(bg=bg)
        self.itemconfigure(self._ring, fill=fg)
        self.itemconfigure(self._hole, fill=bg)
        for t in self._teeth:
            self.itemconfigure(t, fill=fg)

    def set_active(self, active):
        self._active = bool(active)
        self._set_visual(hover=False)
        if self.focus_get() is not self:
            self.configure(highlightbackground=self._ring_color())

    def invoke(self):
        if callable(self._command):
            return self._command()


TRANSPARENT_KEY = "#010203"


def _quickbar_pos_path():
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    if not base:
        return None
    return Path(base) / "Stark" / "quickbar-pos.json"


def load_quickbar_pos(path=None):
    """Load saved (x, y) Quick Bar coordinates, or None if unavailable/invalid."""
    target = Path(path) if path else _quickbar_pos_path()
    if not target:
        return None
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        x, y = int(data["x"]), int(data["y"])
        return x, y
    except Exception:
        return None


def save_quickbar_pos(x, y, path=None):
    """Persist Quick Bar (x, y) position locally; silent no-op on error."""
    target = Path(path) if path else _quickbar_pos_path()
    if not target:
        return False
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps({"x": int(x), "y": int(y)}), encoding="utf-8")
        return True
    except Exception:
        return False


class QuickBar(tk.Frame):
    """Slim, draggable floating rounded-pill Quick Bar ('Control computer' + Mic + Close).

    Adapts to monitor DPI scaling, persists its preferred position locally, and
    displays subtle state-specific mic halo and hairline progress animations
    with zero idle CPU churn and zero extra controls.
    """

    def __init__(self, parent, goal_var, on_submit, on_mic, on_close, scale=1.0,
                 placeholder="Control computer", pos_path=None):
        super().__init__(parent, bg=TRANSPARENT_KEY, bd=0, highlightthickness=0)
        self.scale = scale
        self._goal_var = goal_var
        self._on_submit = on_submit
        self._on_mic = on_mic
        self._on_close = on_close
        self._placeholder_text = placeholder
        self._pos_path = pos_path
        self._drag_origin = None
        self._dragged = False
        self._state = "idle"
        self._fraction = None
        self._phase = 0.0
        self._pos = 0.0
        self._after_id = None
        self._alive = True
        self._host = self.winfo_toplevel()

        self._pill_bg = "#171D24"
        self._pill_border = "#324150"
        self._pill_hi = "#232F3B"

        self.canvas = tk.Canvas(
            self,
            width=px(scale, 360),
            height=px(scale, 42),
            bg=TRANSPARENT_KEY,
            bd=0,
            highlightthickness=0,
            takefocus=0,
            cursor="fleur",
        )
        self.canvas.pack(fill="both", expand=True)

        # Build reusable inner controls once
        self._entry_wrap = tk.Frame(self.canvas, bg=self._pill_bg)
        self.entry = tk.Entry(
            self._entry_wrap,
            textvariable=goal_var,
            font=("Segoe UI", 10),
            bg=self._pill_bg,
            fg=COLORS["text"],
            insertbackground=COLORS["accent"],
            selectbackground=COLORS["accent_soft"],
            selectforeground=COLORS["text"],
            bd=0,
            relief="flat",
            highlightthickness=0,
            cursor="xterm",
        )
        self.entry.pack(fill="x", expand=True, ipady=px(scale, 2))
        self.placeholder = tk.Label(
            self._entry_wrap,
            text=placeholder,
            font=("Segoe UI", 10),
            bg=self._pill_bg,
            fg="#9AA6B4",
            cursor="xterm",
        )
        self.placeholder.bind("<Button-1>", lambda _e: self.entry.focus_set())
        goal_var.trace_add("write", lambda *_: self._sync_placeholder())
        self._sync_placeholder()

        self.entry.bind("<Return>", lambda _e: (self._on_submit(), "break")[1])
        self.entry.bind("<Escape>", lambda _e: (self._on_close(), "break")[1])
        self.entry.bind("<FocusIn>", lambda _e: self._set_rim(COLORS["accent"]))
        self.entry.bind("<FocusOut>", lambda _e: self._set_rim(self._rim_for_state()))

        self.mic_btn = MicIcon(self.canvas, size=17, scale=scale, bg=self._pill_bg, fg=COLORS["mint"])
        self.mic_btn.configure(
            cursor="hand2",
            takefocus=1,
            highlightthickness=2,
            highlightbackground=self._pill_bg,
            highlightcolor=COLORS["focus"],
        )
        self.mic_btn.bind("<ButtonRelease-1>", lambda _e: self._on_mic())
        self.mic_btn.bind("<Return>", lambda _e: (self._on_mic(), "break")[1])
        self.mic_btn.bind("<space>", lambda _e: (self._on_mic(), "break")[1])
        self.mic_btn.bind("<FocusIn>", lambda _e: self.mic_btn.configure(highlightbackground=COLORS["focus"]))
        self.mic_btn.bind("<FocusOut>", lambda _e: self.mic_btn.configure(highlightbackground=self._pill_bg))

        self.close_btn = tk.Canvas(
            self.canvas,
            width=max(20, px(scale, 22)),
            height=max(20, px(scale, 22)),
            bg=self._pill_bg,
            bd=0,
            highlightthickness=2,
            highlightbackground=self._pill_bg,
            highlightcolor=COLORS["focus"],
            takefocus=1,
            cursor="hand2",
        )
        self.close_btn.bind("<Button-1>", lambda _e: self._on_close())
        self.close_btn.bind("<Return>", lambda _e: (self._on_close(), "break")[1])
        self.close_btn.bind("<space>", lambda _e: (self._on_close(), "break")[1])
        self.close_btn.bind("<Enter>", lambda _e: self._style_close(hover=True))
        self.close_btn.bind("<Leave>", lambda _e: self._style_close(hover=False))
        self.close_btn.bind("<FocusIn>", lambda _e: self.close_btn.configure(highlightbackground=COLORS["focus"]))
        self.close_btn.bind("<FocusOut>", lambda _e: self.close_btn.configure(highlightbackground=self._pill_bg))

        for ev in ("<ButtonPress-1>", "<B1-Motion>", "<ButtonRelease-1>"):
            self.canvas.bind(ev, self._on_drag)

        self.bind("<Destroy>", self._on_destroy)
        self._layout(scale)

    def _layout(self, scale):
        """Draw or rebuild crisp DPI-scaled pill geometry."""
        self.scale = scale
        w_px = px(scale, 360)
        h_px = px(scale, 42)
        r = h_px // 2
        self._w_px, self._h_px, self._r = w_px, h_px, r

        self.canvas.configure(width=w_px, height=h_px)
        self.canvas.delete("all")

        rim = self._rim_for_state()
        bg = self._pill_bg
        self._cap_l = self.canvas.create_oval(1, 1, h_px - 1, h_px - 1, fill=bg, outline=rim, width=1)
        self._cap_r = self.canvas.create_oval(w_px - h_px + 1, 1, w_px - 1, h_px - 1, fill=bg, outline=rim, width=1)
        self._mid_rect = self.canvas.create_rectangle(r, 1, w_px - r, h_px - 1, fill=bg, outline="")
        self._top_line = self.canvas.create_line(r, 1, w_px - r, 1, fill=rim, width=1)
        self._bot_line = self.canvas.create_line(r, h_px - 1, w_px - r, h_px - 1, fill=rim, width=1)
        # Subtle inner glass top sheen
        self._hi_line = self.canvas.create_line(r + 2, 2, w_px - r - 2, 2, fill=self._pill_hi, width=1)

        # Hairline bottom progress bar clipped to straight pill span
        self._bar_x1 = r + 2
        self._bar_x2 = w_px - r - 2
        bar_h = max(2, px(scale, 2))
        self._bar_y1 = h_px - bar_h - 1
        self._bar_y2 = h_px - 1
        self._progress_bar = self.canvas.create_rectangle(
            self._bar_x1, self._bar_y1, self._bar_x1, self._bar_y2,
            fill=COLORS["accent"], width=0, state="hidden",
        )

        # Close button sizing & drawing
        cs = max(20, px(scale, 22))
        self.close_btn.configure(width=cs, height=cs)
        self.close_btn.delete("all")
        pad = cs * 0.30
        self._close_disc = self.close_btn.create_oval(2, 2, cs - 2, cs - 2, fill="#242E38", outline="#3D4C5C", width=1)
        self.close_btn.create_line(pad, pad, cs - pad, cs - pad, fill=COLORS["text_dim"], width=max(1.4, cs * 0.085), capstyle="round")
        self.close_btn.create_line(cs - pad, pad, pad, cs - pad, fill=COLORS["text_dim"], width=max(1.4, cs * 0.085), capstyle="round")

        # Subtle mic halo ring (visible only during active states)
        left_pad = px(scale, 18)
        right_pad = px(scale, 14)
        close_x = w_px - right_pad - cs // 2
        mic_x = close_x - cs // 2 - px(scale, 18)
        entry_w = max(px(scale, 120), mic_x - left_pad - px(scale, 16))

        self._mic_cx, self._mic_cy = mic_x, h_px // 2
        self._halo_r = px(scale, 12)
        self._mic_halo = self.canvas.create_oval(
            mic_x - self._halo_r, h_px // 2 - self._halo_r,
            mic_x + self._halo_r, h_px // 2 + self._halo_r,
            outline=bg, width=1.4,
        )

        self.canvas.create_window(left_pad, h_px // 2, window=self._entry_wrap, anchor="w", width=entry_w)
        self.canvas.create_window(mic_x, h_px // 2, window=self.mic_btn, anchor="center")
        self.canvas.create_window(close_x, h_px // 2, window=self.close_btn, anchor="center")
        self._draw_anim()

    def rescale(self, new_scale):
        """Adapt Quick Bar geometry if monitor DPI scaling changed."""
        if abs(new_scale - self.scale) > 0.02:
            self._layout(new_scale)

    def preferred_size(self):
        return self._w_px, self._h_px

    def restore_position(self, top, margin=12):
        """Place the pill at its saved position (clamped to current work area)."""
        left, top_y, right, bottom = work_area()
        w_px, h_px = self._w_px, self._h_px
        saved = load_quickbar_pos(self._pos_path)
        if saved is not None:
            sx, sy = saved
        else:
            sx = left + (right - left - w_px) // 2
            sy = top_y + px(self.scale, 28)
        x = min(max(sx, left + margin), right - w_px - margin)
        y = min(max(sy, top_y + margin), bottom - h_px - margin)
        top.geometry(f"{w_px}x{h_px}+{x}+{y}")
        return x, y

    def _rim_for_state(self):
        if self._state == "idle":
            return self._pill_border
        return STATES.get(self._state, STATES["idle"])["rim"]

    def _set_rim(self, color):
        try:
            for item in (self._cap_l, self._cap_r):
                self.canvas.itemconfigure(item, outline=color)
            for item in (self._top_line, self._bot_line):
                self.canvas.itemconfigure(item, fill=color)
        except Exception:
            pass

    def _style_close(self, hover=False):
        try:
            self.close_btn.itemconfigure(
                self._close_disc,
                fill="#394452" if hover else "#242E38",
                outline="#58687A" if hover else "#3D4C5C",
            )
        except Exception:
            pass

    def set_state(self, state, fraction=None):
        """Update subtle mic halo, color, rim, and hairline progress animation."""
        if state not in STATES:
            state = "idle"
        changed = (state != self._state) or (fraction != self._fraction)
        self._state = state
        self._fraction = fraction
        if not changed:
            return
        self._set_rim(self._rim_for_state())
        self._draw_anim()
        if state in ("wake", "listen", "decode", "working", "speaking"):
            if self._after_id is None:
                self._schedule()
        else:
            self._cancel_timer()

    def _draw_anim(self):
        spec = STATES.get(self._state, STATES["idle"])
        col = COLORS["mint"] if self._state == "idle" else spec["color"]
        self.mic_btn.set_color(col)
        try:
            if self._state == "idle":
                self.canvas.itemconfigure(self._mic_halo, outline=self._pill_bg)
                self.canvas.itemconfigure(self._progress_bar, state="hidden")
                return

            breath = (math.sin(self._phase) + 1.0) * 0.5
            r = self._halo_r + (breath * px(self.scale, 3.0))
            cx, cy = self._mic_cx, self._mic_cy
            self.canvas.coords(self._mic_halo, cx - r, cy - r, cx + r, cy + r)
            self.canvas.itemconfigure(self._mic_halo, outline=col)

            span = max(1, self._bar_x2 - self._bar_x1)
            self.canvas.itemconfigure(self._progress_bar, state="normal", fill=col)
            if self._fraction is not None:
                bx2 = self._bar_x1 + int(round(span * max(0.0, min(1.0, self._fraction))))
                self.canvas.coords(self._progress_bar, self._bar_x1, self._bar_y1, bx2, self._bar_y2)
            elif self._state == "stopped":
                self.canvas.coords(self._progress_bar, self._bar_x1, self._bar_y1, self._bar_x2, self._bar_y2)
            else:
                seg = max(18, int(span * 0.30))
                bx1 = self._bar_x1 + int((self._pos - 0.30) * span)
                bx2 = bx1 + seg
                self.canvas.coords(
                    self._progress_bar,
                    max(self._bar_x1, bx1), self._bar_y1,
                    min(self._bar_x2, bx2), self._bar_y2,
                )
        except Exception:
            pass

    def _schedule(self):
        if not self._alive:
            return
        try:
            self._after_id = self._host.after(36, self._tick)
        except Exception:
            self._after_id = None

    def _tick(self):
        self._after_id = None
        if not self._alive:
            return
        try:
            if not self.winfo_exists():
                return
            if not self.winfo_viewable():
                self._after_id = self._host.after(240, self._tick)
                return
        except Exception:
            return
        if self._state in ("wake", "listen", "decode", "working", "speaking"):
            self._phase += 0.24
            self._pos = (self._pos + 0.028) % 1.32
            self._draw_anim()
            self._schedule()

    def _cancel_timer(self):
        aid = self._after_id
        self._after_id = None
        if aid is not None:
            try:
                if aid in self._host.tk.call("after", "info"):
                    self._host.after_cancel(aid)
            except Exception:
                pass

    def stop(self):
        self._alive = False
        self._cancel_timer()

    def _on_destroy(self, event=None):
        if event is None or event.widget is self:
            self.stop()

    def _sync_placeholder(self):
        if self._goal_var.get():
            self.placeholder.place_forget()
        else:
            self.placeholder.place(relx=0, rely=0.5, anchor="w", x=0)

    def _on_drag(self, event):
        top = self.winfo_toplevel()
        if event.type == tk.EventType.ButtonPress:
            self._drag_origin = (event.x_root - top.winfo_x(), event.y_root - top.winfo_y())
            self._dragged = False
        elif event.type == tk.EventType.Motion and self._drag_origin:
            left, top_y, right, bottom = work_area()
            nx = event.x_root - self._drag_origin[0]
            ny = event.y_root - self._drag_origin[1]
            nx = min(max(nx, left + 8), right - self._w_px - 8)
            ny = min(max(ny, top_y + 8), bottom - self._h_px - 8)
            top.geometry(f"+{nx}+{ny}")
            self._dragged = True
        elif event.type == tk.EventType.ButtonRelease:
            if self._dragged:
                save_quickbar_pos(top.winfo_x(), top.winfo_y(), self._pos_path)
            self._drag_origin = None
            self._dragged = False
