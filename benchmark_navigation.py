"""Offline state machine benchmark. No native desktop calls."""
import csv
from pathlib import Path
from statistics import median
from threading import Event
from time import perf_counter_ns
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "tests"))
from test_workflow import Fake
from workflow import Workflow
from local_assistant import AssistantError

CASES = [
    ("single", "Start the Calculator app", "", 22, 1, None),
    ("two apps", "Launch Calculator then open Notepad", "", 10, 2, None),
    ("multiline", 'Open Notepad and write "Items\n\nMilk" then open Calculator',
     "Items\n\nMilk", 22, 6, None),
    ("switch", 'Open Notepad then switch to "Calculator"', "", 22, 2, None),
    ("late read", 'Open Notepad then type "review 4"', "review 4", 10, 2, "after"),
    ("retry", 'Open Notepad and type "blue"', "blue", 10, 3, "before"),
]


def trial(task, text, active, count, fault):
    desk, stop = Fake(), Event()
    desk.fault = fault
    start = perf_counter_ns()
    flow = Workflow(task)
    flow.prepare(desk, stop)
    first = perf_counter_ns() - start
    while flow.current and len(desk.actions) <= count:
        assert flow.review
        try:
            flow.approve(desk, stop, False)
        except AssistantError:
            if not desk.fault:
                raise
            desk.fault = None
            flow.prepare(desk, stop)
    total = perf_counter_ns() - start
    assert not flow.current and desk.doc.text == text and desk.active == active
    assert len(desk.actions) == count
    return first/1000, total/1000


if __name__ == "__main__":
    with open("benchmarks/navigation.csv", "w", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["scenario", "passed", "median_first_review_us", "median_simulated_total_us"])
        for name, *args in CASES:
            times = [trial(*args) for _ in range(100)]
            row = [name, len(times), *[round(median(col), 2) for col in zip(*times)]]
            print(row)
            writer.writerow(row)
