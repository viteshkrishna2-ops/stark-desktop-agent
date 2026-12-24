"""Local-only benchmark of the same planner used by the floating launcher."""
import time
from threading import Event
from benchmark_web import local_model
from unified import plan
from workflow import parse

cases = [
    ('Have Calculator ready before opening Notepad', ['calculator','notepad']),
    ('Bring up Notepad after Calculator', ['calculator','notepad']),
    ('Put "Check the garden" into a fresh Notepad window', ['notepad','Check the garden']),
    ('Start with Notepad containing "Green", then bring up Calculator', ['notepad','Green','calculator']),
    ('Could you bring up Calculator for me?', ['calculator']),
    ('I need Notepad first and Calculator second', ['notepad','calculator']),
]

if __name__ == "__main__":
    with local_model() as port:
        for goal,expected in cases:
            t = time.perf_counter()
            try:
                actual = [s.value for s in parse(plan(goal,Event(),port).task)]
            except Exception as exc:
                actual = str(exc)
            print(goal,actual,actual==expected,round(time.perf_counter()-t,3),flush=True)
