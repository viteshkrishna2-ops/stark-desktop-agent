"""Real loopback inference and simulated windows. Never issue desktop input."""
from threading import Event
from time import perf_counter, process_time
import psutil

from benchmark_web import local_model
from tests.test_window_tasks import FakeWindows
from unified import plan
from web_plan import choose
from window_tasks import Run

CASES = [
    ("Open Character Map and Calculator then minimize Calculator then focus Character Map",
     ["launch character map","launch calculator","minimize calculator","focus character map"]),
    ("Launch Calculator after Character Map then minimize Character Map",
     ["launch character map","launch calculator","minimize character map"]),
    ("Open Notepad and Character Map then maximize Notepad",
     ["launch notepad","launch character map","maximize notepad"]),
    ("Please start Character Map then minimize it then restore it",
     ["launch character map","minimize character map","restore character map"]),
    ("Open Calculator before Character Map then focus Calculator",
     ["launch calculator","launch character map","focus calculator"]),
    ("Launch Notepad and Calculator then maximize Calculator then minimize Notepad",
     ["launch notepad","launch calculator","maximize calculator","minimize notepad"]),
]


def benchmark():
    process = psutil.Process()
    passed = 0
    with local_model() as port:
        for goal,expected in CASES:
            calls = []
            def select(*args):
                calls.append(1)
                return choose(*args)
            stop = Event()
            desktop = FakeWindows()
            t,cpu = perf_counter(),process_time()
            try:
                proposal = plan(goal,stop)
                assert proposal.windows
                run = Run(proposal.task,stop,desktop,select,port)
                for _ in run.moves:
                    run.plan()
                    run.approve()
                assert not run.review and run.plan().startswith("All")
            except Exception as exc:
                print("Paused",str(exc))
            ok = desktop.actual==expected
            passed += ok
            print("exact",ok,desktop.actual,"calls",len(calls),"elapsed",round(perf_counter()-t,3),
                  "client cpu s",round(process_time()-cpu,3),
                  "client rss MiB",round(process.memory_info().rss/1048576,1),flush=True)
    print("Exact sequences",passed,"of",len(CASES))


if __name__=="__main__":
    benchmark()
