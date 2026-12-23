"""Dry-only Notepad simulation. Never imports the desktop driver or captures the screen."""
import argparse
import csv
from pathlib import Path
from statistics import median
from threading import Thread, Event
from time import perf_counter

import psutil
from PIL import Image, ImageDraw

from local_assistant import propose_actions, describe_action, run_approved_actions
from screen import prepare
from dictation import TASK_LIMIT, dictation_step
from editor import Editor


class Meter:
    def __init__(self):
        self.stop = Event()
        self.ready = Event()
        self.samples = {}
        self.peak = 0
        self.worker = Thread(target=self.sample, daemon=True)

    def sample(self):
        own_pid = psutil.Process().pid
        # Resolve names before starting the clock. Keep monitoring the warm service
        # and current runner without repeatedly walking the Windows process table.
        monitored = [p for p in psutil.process_iter(["name"]) if p.pid == own_pid
                     or p.info["name"] in ("ollama.exe", "llama-server.exe")]
        while True:
            last = self.stop.is_set()
            ram = 0
            for p in monitored:
                try:
                    t = p.cpu_times()
                    cpu = t.user + t.system
                    self.samples[p.pid] = (self.samples.get(p.pid, (cpu,))[0], cpu)
                    ram += p.memory_info().rss
                except psutil.Error:
                    pass
            self.peak = max(self.peak, ram / 2**20)
            self.ready.set()
            if last:
                break
            self.stop.wait(.25)

    def finish(self):
        self.stop.set()
        self.worker.join()
        return round(sum(end-start for start,end in self.samples.values()), 2), round(self.peak)


def render(text, selected):
    im = Image.new("RGB", (1920,1080), "#24354a")
    d = ImageDraw.Draw(im)
    d.rectangle((200,100,1400,900),fill="white")
    d.text((220,120),"Untitled - Notepad",fill="black",font_size=28)
    if selected:
        d.rectangle((220,190,300,216),fill="lightblue")
    d.multiline_text((220,190),text,fill="black",font_size=24)
    x = 220 + d.textlength(text.split("\n")[-1],font_size=24)
    y = 190 + 27*text.count("\n")
    d.line((x,y,x,y+20),fill="black")
    return im


def simulate(text, selected, action):
    if action == {"type":"hotkey","keys":["ctrl","a"]}:
        return text, True
    if action == {"type":"key","key":"enter"}:
        return ("" if selected else text) + "\n", False
    if action["type"] == "text":
        return ("" if selected else text) + action["text"], False
    raise ValueError("unsupported simulator action")


def trial(task, expected, vision_only=False):
    text = task.get("initial", "draft" if task["task_id"] == "T3" else "")
    selected = False
    elapsed, history = [], []
    meter = Meter()
    meter.worker.start()
    meter.ready.wait(timeout=3)
    start = perf_counter()
    reason = "limit"
    try:
        for _ in range(TASK_LIMIT):
            image = render(text, selected)
            before = perf_counter()
            frame, png = prepare(image, (1,(200,100,1400,900)))
            actions = None if vision_only else dictation_step(
                task["task"], history, Editor(1, text, 0 if selected else len(text), len(text)))
            if actions is None:
                from runtime import check_model
                check_model("http://localhost:11434","qwen2.5vl:3b")
                actions = propose_actions("http://localhost:11434","qwen2.5vl:3b",task["task"],
                                      png,*frame.model_size,timeout=240,history=tuple(history))
            elapsed.append(round(perf_counter()-before,3))
            if not actions:
                reason = "no action"
                break
            action = frame.project(actions[0])
            run_approved_actions([action], *frame.display, approve=lambda _: True, execute=None,
                                 stop_event=Event(), dry_run=True)
            history.append(describe_action(action))
            text, selected = simulate(text, selected, action)
            if text == expected:
                reason = "exact"
                break
            if not expected.startswith(text) and not selected:
                reason = "mismatch"
                break
    except Exception as e:
        reason = str(e)
    wall = round(perf_counter()-start,3)
    cpu, peak = meter.finish()
    return [task["task_id"],reason,len(history),wall,median(elapsed) if elapsed else "",
            cpu,peak,repr(history),repr(elapsed),round(sum(elapsed),3)]


if __name__ == "__main__":
    with Path("benchmarks/tasks.csv").open() as tasks:
        cases = list(csv.DictReader(tasks))
    targets = ["Local assistant benchmark one.", "alpha\nbeta", "final", "1\n2\n3\n4\n5",
               "local-only approved"]
    parser = argparse.ArgumentParser()
    parser.add_argument("--vision-only", action="store_true", help="Disable dictation shortcuts")
    parser.add_argument("--extended", action="store_true")
    args = parser.parse_args()
    if args.extended:
        for name, initial, task, target in [
            ("E1", "", "Insert: ETA 12:30, gate #4!", "ETA 12:30, gate #4!"),
            ("E2", "", "Write numbers 98 to 105 on separate lines.", "98\n99\n100\n101\n102\n103\n104\n105"),
            ("E3", "", "Write: heading\n\nbody", "heading\n\nbody"),
            ("E4", "blue-green", "Replace blue-green with amber.", "amber"),
            ("E5", "", "Type one and append two and append three.", "one two three"),
            ("E6", "", "Write north on a new line write south.", "north\nsouth"),
            ("E7", "red red", "Replace red with blue.", "blue red"),
        ]:
            cases.append(dict(task_id=name, initial=initial, task=task))
            targets.append(target)
    mode = "vision" if args.vision_only else "dry"
    if args.extended:
        mode += "-extended"
    with open(f"benchmarks/results-{mode}.csv","w",newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["trial","task","result","steps","wall_s","median_proposal_s","cpu_s",
                         "peak_rss_mib","actions","latencies_s","planning_s"])
        for repeat in range(3):
            for task, target in zip(cases,targets):
                row = trial(task,target,args.vision_only)
                writer.writerow([repeat+1,*row])
                out.flush()
                print(row,flush=True)
