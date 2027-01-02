"""One reviewed sequence over explicitly named, already open native windows."""
import ctypes as c
from ctypes import wintypes as w
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
from queue import Queue, Empty
import re
import subprocess
import desktop_goals
from threading import Thread
from time import monotonic

from browser_agent import MANUAL, PRIVATE
from command_language import request
from web_plan import AssistantError, INJECTION, SENSITIVE

HELP='Try “In Character Map, check Advanced view then verify Search for”. Use exact open window titles.'
# Browser tasks retain their own tab-sharing permissions. No command, credential,
# remote desktop or system-management surfaces through this adapter.
BLOCKED=re.compile(r"(?i)^(?:msedge.*|chrome|firefox|brave|opera|vivaldi|iexplore|arc|browser|"
                   r"cmd|powershell.*|pwsh|conhost|windowsterminal|mintty|terminal|regedit|taskmgr|"
                   r"explorer|systemsettings|applicationframehost|mmc|consent|credentialui.*|"
                   r"mstsc|teamviewer.*|anydesk|keepass.*|1password|bitwarden|outlook|teams|"
                   r"ms-teams|discord|slack|whatsapp|code|devenv|wscript|cscript|mshta)\.exe$")
RESTRICTED=re.compile(r"(?i)\b(?:not|never|don't|unless|except|instead|without|ignore|if|skip|avoid|"
                        r"account|password|passphrase|unlock|admin|security|privacy|permission|"
                        r"permissions|checkout|subscribe|payment|submit|publish|settings|execute|"
                        r"command|script|terminal|install|run|launch|sync|upload|overwrite|replace|"
                        r"drop|erase|trash|save|close|mail|chat|browser|website|current tab|shared tab|"
                        r"allow|consent|enroll|approve|grant|disconnect|connect|start|stop|reset|"
                        r"restart|reboot|shutdown|forward|print|export|import|trust|autopay|autostart)\b")
TITLE=r'(?:"([^"\r\n]{1,100})"|([A-Za-z0-9][A-Za-z0-9 &()._-]{0,79}?))'
VERBS=r"check|uncheck|turn on|turn off|select|choose|expand|collapse|focus|click|press|verify|confirm|look for"
WINDOW=re.compile(rf"(?i)^in (?:the window )?{TITLE}(?:, +| +(?=(?:{VERBS}|enter|type|put) ))(.+)$")
LABEL=r"[a-zA-Z0-9][a-zA-Z0-9 &()_.:'-]{0,60}"
STEP=re.compile(rf'(?i)({VERBS}) (?:the )?(?:tab |checkbox |button |item |field )?"?({LABEL})"?')
ON_TAB=re.compile(rf'(?i)(.+) on (?:the )?({LABEL}) tab')
UNDER=re.compile(rf'(?i)(?:select|choose) ({LABEL}?) under ({LABEL})')
FILL=re.compile(rf'(?i)(?:enter|type|put) "([A-Za-z0-9][a-zA-Z0-9 ,.-]{{0,58}})" (?:in|into) (?:the )?(?:blank )?(?:field )?"?({LABEL})"?')
NAVIGATION={"next","previous","back","next page","previous page","show details","hide details","details"}
HELPER=Path(__file__).resolve().parent/"build"/"ControlUI.exe"


@dataclass(frozen=True)
class Target:
    hwnd: int
    pid: int
    birth: int
    image: str
    title: str


@dataclass(frozen=True)
class Step:
    target: int
    verb: str
    label: str
    value: str=""
    tab: str=""
    branch: str=""


@dataclass(frozen=True)
class Task:
    goal: str
    windows: tuple
    steps: tuple

    def review(self):
        lines=["Control only these open windows for up to 90 seconds."]
        for i,target in enumerate(self.windows,1):
            lines.append(f"{i}. {target.title} ({target.image}, PID {target.pid})")
        for i,step in enumerate(self.steps,1):
            if isinstance(step,desktop_goals.Objective):
                tab=f' On the “{step.tab}” tab.' if step.tab else ""
                lines.append(f"{i}. Window {step.target+1}   {step.describe()}"+tab)
                continue
            detail=f' with “{step.value}”' if step.value else ""
            context=(f'Open the “{step.tab}” tab if needed. ' if step.tab else
                     f'Expand “{step.branch}” if needed. Select only within it. ' if step.branch else "")
            lines.append(f"{i}. Window {step.target+1}   {context}{step.verb.capitalize()} “{step.label}”"+detail)
        if isinstance(self.steps[0],desktop_goals.Objective):
            lines.append("Choose matching controls locally from Windows accessibility labels. "
                         "May open related branches or tabs. Up to ten verified steps. "
                         "Only grant access to trusted, non-sensitive apps.")
        else:
            lines.append("Use Windows accessibility first. For missing verification text, "
                         "read the approved window image with local OCR in memory.")
            first=self.steps[0]
            terminal=(len(self.steps)==1 or (len(self.steps)==2 and
                      self.steps[1].verb=="verify" and self.steps[1].target==first.target))
            if terminal and first.verb in ("check","uncheck") and not first.tab:
                lines.append("For an unnamed display checkbox, require exact native help and matching local OCR inside its bounds.")
        lines.append("Move the mouse, press a key or change focus to take over. "
                     "Stop cancels remaining actions. Changes already made remain.")
        return "\n".join(lines)


def sensitive(text):
    return any(rx.search(text) for rx in (PRIVATE,SENSITIVE,INJECTION,MANUAL,RESTRICTED))


def parse(goal):
    text=request(goal).rstrip(" .!?")
    direct=WINDOW.match(text)
    if (len(text)<=550 and goal.isprintable() and
            not (direct and re.match(rf"(?i)^(?:{VERBS}|enter|type|put) ",direct[3]))):
        objective=desktop_goals.parse(text,TITLE,sensitive)
        if objective:
            return objective
    if not re.match(r"(?i)^(?:desktop control[, ]+)?in ",text):
        return None
    text=re.sub(r"(?i)^desktop control[, ]+","",text)
    if not goal.isprintable() or len(text)>550 or text.count('"')%2:
        raise AssistantError(HELP)
    if not WINDOW.match(text):
        return None
    names=[]
    steps=[]
    for clause in re.split(r"(?i)[,.]? (?:and then|then) ",text):
        if clause.count('"')%2:
            raise AssistantError(HELP)
        location=WINDOW.fullmatch(clause.strip(" ,"))
        if location:
            title=(location[1] or location[2]).strip()
            if not title or sensitive(title):
                raise AssistantError("Choose a non-sensitive local window.")
            if title not in names:
                names.append(title)
            current=names.index(title)
            clause=location[3]
        if not names or len(names)>3 or len(steps)>=10:
            raise AssistantError("Use one to three open windows and up to ten actions.")
        tab=branch=""
        on_tab=ON_TAB.fullmatch(clause)
        under=UNDER.fullmatch(clause)
        if on_tab:
            clause,tab=on_tab.groups()
        elif under:
            clause,branch="select "+under[1],under[2]
        fill=FILL.fullmatch(clause)
        action=STEP.fullmatch(clause)
        if fill:
            verb,label,value="type" if clause.lower().startswith("type ") else "fill",fill[2],fill[1]
        elif action:
            raw=action[1].lower()
            verb={"turn on":"check","turn off":"uncheck","choose":"select",
                  "press":"click","look for":"verify","confirm":"verify"}.get(raw,raw)
            label,value=action[2],""
        else:
            raise AssistantError(HELP)
        label=label.strip()
        if (any(sensitive(s) for s in (label,value,tab,branch)) or
                any(re.search(r"(?i)\b(?:then|and|or|under)\b",s) for s in (label,tab,branch))):
            raise AssistantError("Use one exact, non-sensitive control label per action.")
        if tab and verb not in ("check","uncheck","fill","type","focus","select"):
            raise AssistantError("Use a tab qualifier only for a field, selection or checkbox.")
        if verb=="click" and label.casefold() not in NAVIGATION:
            raise AssistantError("Only a named navigation button followed by a visible verification is eligible.")
        steps.append(Step(current,verb,label,value,tab,branch))
    for i,step in enumerate(steps):
        if step.verb=="click" and (i+1==len(steps) or steps[i+1].target!=step.target or steps[i+1].verb!="verify"):
            raise AssistantError("After a navigation click, specify new text to verify in the same window.")
    return tuple(names),tuple(steps)


def resolve(title):
    """Bind exact title, handle, process and Windows creation time without reading controls."""
    user=c.WinDLL("user32")
    kernel=c.WinDLL("kernel32")
    kernel.OpenProcess.restype=w.HANDLE
    windows=[]
    @c.WINFUNCTYPE(w.BOOL,w.HWND,w.LPARAM)
    def visit(hwnd,_):
        h=w.HWND(hwnd)
        if user.IsWindowVisible(h) and user.GetWindowTextLengthW(h)==len(title):
            buf=c.create_unicode_buffer(128)
            if user.GetWindowTextW(h,buf,128) and buf.value.casefold()==title.casefold():
                windows.append((hwnd,buf.value))
        return True
    user.EnumWindows(visit,0)
    if len(windows)!=1:
        raise AssistantError("Open exactly one visible window titled “"+title+"” before planning.")
    handle,actual=windows[0]
    h=w.HWND(handle)
    pid=w.DWORD()
    cls=c.create_unicode_buffer(128)
    user.GetLastActivePopup.restype=w.HWND
    if (not user.GetWindowThreadProcessId(h,c.byref(pid)) or pid.value==os.getpid()
            or not user.IsWindowEnabled(h) or user.IsIconic(h) or user.GetLastActivePopup(h)!=handle
            or not user.GetClassNameW(h,cls,len(cls))
            or cls.value.startswith(("Chrome_WidgetWin","MozillaWindow","ConsoleWindow","CASCADIA","ApplicationFrame"))):
        raise AssistantError("Choose an unobstructed, restored native app. Use Browser for shared tabs.")
    process=kernel.OpenProcess(0x1000,False,pid.value)
    if not process:
        raise AssistantError("Process identity unavailable.")
    try:
        path=c.create_unicode_buffer(32768)
        size=w.DWORD(len(path))
        times=[c.c_ulonglong() for _ in range(4)]
        if (not kernel.QueryFullProcessImageNameW(w.HANDLE(process),0,path,c.byref(size))
                or not kernel.GetProcessTimes(w.HANDLE(process),*(c.byref(t) for t in times))):
            raise AssistantError("Process identity unavailable.")
        image=Path(path.value).name
        if BLOCKED.fullmatch(image) or not image.lower().endswith(".exe"):
            raise AssistantError("Use a standard, non-sensitive native desktop app for this task.")
        return Target(handle,pid.value,times[0].value,image,actual)
    finally:
        kernel.CloseHandle(w.HANDLE(process))


def plan(goal):
    parsed=parse(goal)
    if not parsed:
        return None
    names,steps=parsed
    windows=tuple(resolve(n) for n in names)
    if len({t.hwnd for t in windows})!=len(windows):
        raise AssistantError("Use one consistent title for each window.")
    if not HELPER.is_file():
        raise AssistantError("Windows accessibility helper missing. Build it with build-control.cmd.")
    return Task(goal,windows,steps)


def foreground():
    user=c.windll.user32
    user.GetForegroundWindow.restype=w.HWND
    return user.GetForegroundWindow()


def last_input():
    info=(w.DWORD*2)(8,0)
    if not c.windll.user32.GetLastInputInfo(c.byref(info)):
        raise AssistantError("User takeover monitoring unavailable.")
    return info[1]


def run(task,owner,stamp,stop,progress):
    if stop.is_set() or plan(task.goal)!=task or foreground()!=owner:
        raise AssistantError("Window changed. Review again.")
    if last_input()!=stamp:
        raise AssistantError("User took over before control started.")
    packet=json.dumps(dict(asdict(task),owner=owner,stamp=stamp),ensure_ascii=True).encode("ascii")+b"\n"
    end=monotonic()+90
    count=len(task.steps)
    lines=[]
    route=[]
    with subprocess.Popen([str(HELPER)],cwd=HELPER.parent,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW) as proc:
        reports=Queue()
        def collect():
            try:
                for data in iter(proc.stdout.readline,b""):
                    reports.put(data.decode("ascii",errors="replace").strip())
            finally:
                reports.put(None)
        reader=Thread(target=collect,daemon=True)
        reader.start()
        try:
            # Delegate the launcher's foreground permission solely to this child.
            # Windows withdraws it on input. Never force activation or retry a denial.
            while True:
                if stop.is_set() or last_input()!=stamp or foreground()!=owner:
                    raise AssistantError("Stopped on user input or focus change. No action requested.")
                if monotonic()>=end-82:
                    raise AssistantError("Accessibility helper did not start.")
                try:
                    if reports.get(timeout=.02)!="ready":
                        raise AssistantError("Accessibility helper unavailable.")
                    break
                except Empty:
                    continue
            user=c.WinDLL("user32",use_last_error=True)
            if (any(w.hwnd!=owner for w in task.windows)
                    and not user.AllowSetForegroundWindow(w.DWORD(proc.pid))):
                raise AssistantError(f"Windows declined the handoff ({c.get_last_error()}). No action requested.")
            if stop.is_set() or foreground()!=owner or last_input()!=stamp:
                raise AssistantError("Stopped before control started.")
            proc.stdin.write(packet)
            proc.stdin.close()
            step_end=monotonic()+12
            while True:
                if stop.is_set() or last_input()!=stamp:
                    raise AssistantError("Stopped on cancellation or user input. Inspect any action in progress.")
                if monotonic()>=min(end,step_end):
                    raise AssistantError("Timed out. Check the last action before retrying.")
                try:
                    line=reports.get(timeout=.02)
                except Empty:
                    continue
                if line is None:
                    proc.wait(timeout=2)
                    break
                if line.startswith("via ") and len(route)<10 and re.fullmatch(r"via [A-Za-z0-9 ()_.-]{1,72}",line):
                    route.append(line[4:])
                    progress(f"Verified {route[-1]}. Input or Ctrl+Shift+K stops control.")
                    step_end=monotonic()+12
                    continue
                lines.append(line)
                if line in ("changed","already","visible","ocr"):
                    step_end=monotonic()+12
                    progress(f"{len(lines)}/{count} verified. Input or Ctrl+Shift+K stops control.")
        finally:
            if proc.poll() is None:
                proc.kill()
            # Drain the killed helper's pipe before Popen closes it under readline.
            reader.join(timeout=.5)
    if stop.is_set():
        raise AssistantError("Stopped. Check the last action.")
    if proc.returncode or len(lines)!=count or any(s not in ("changed","already","visible","ocr") for s in lines):
        reason=lines[-1] if lines and lines[-1].startswith("Paused") else "Paused. Windows could not verify the action."
        done=sum(s in ("changed","already","visible","ocr") for s in lines)
        via=" Verified "+", ".join(route)+"." if route else ""
        raise AssistantError(f"{done}/{count} verified. "+reason+via+" Check the app before retrying.")
    scope="1 window" if len(task.windows)==1 else f"{len(task.windows)} windows"
    if route:
        noun="goal" if count==1 else "goals"
        return f"{count}/{count} {noun} verified in {scope}. "+" / ".join(route)+"."
    return f"{count}/{count} verified in {scope}. "+", ".join(lines)+"."
