"""Opt-in fresh Edge runs. Only anonymous GETs on docs.python.org, no personal tabs."""
import argparse
import http.client
import json
from threading import Event
from time import perf_counter

from browser_agent import Agent, local_choice
from browser_live import Edge
from web_plan import MODEL

DOCS="https://docs.python.org/3/"
GOAL='Take me to the reference for the standard library'
FALLBACK='Help me explore the library'


def residency():
    """Report residency without loading, warming or evicting any user model."""
    conn=http.client.HTTPConnection("127.0.0.1",11434,timeout=2)
    try:
        conn.request("GET","/api/ps")
        response=conn.getresponse()
        if response.status==200:
            loaded=json.loads(response.read(1024*1024))["models"]
            return "loaded" if any(m["name"]==MODEL for m in loaded) else "unloaded"
    except (http.client.HTTPException,OSError,ValueError,KeyError):
        pass
    finally:
        conn.close()
    return "unknown"


def run(goal):
    times={"goal":goal,"before":residency(),"model_s":0}
    def timed_choice(*args):
        t=perf_counter()
        try:
            stats={}
            choice=local_choice(*args,timings=stats)
            for field,value in stats.items():
                if field.endswith("_duration"):
                    times[field.replace("_duration","_s")]=round(value/1e9,4)
                else:
                    times[field]=value
            return choice
        finally:
            times["model_s"]=round(perf_counter()-t,4)
    agent=Agent(Edge(DOCS,Event(),headless=True),
                goal+' then find "The Python Standard Library"',planner=timed_choice)
    try:
        start=perf_counter()
        agent.transport.start()
        t=perf_counter()
        step=agent.plan()
        times["plan_s"]=round(perf_counter()-t,4)
        times["proposal_s"]=round(perf_counter()-start,4)
        if step.kind!="navigate" or step.dest!=DOCS+"library/index.html":
            raise RuntimeError("Expected the observed Library reference link. Nothing clicked.")
        agent.execute(step)
        step=agent.plan()
        if step.kind!="find":
            raise RuntimeError("Expected a find step.")
        result=agent.execute(step)
        if "the python standard library" not in result.lower() or agent.plan() is not None:
            raise RuntimeError("Missing page evidence.")
        times["verified_s"]=round(perf_counter()-start,4)
        times["after"]=residency()
        print(json.dumps(times),flush=True)
    finally:
        agent.close()


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fallback",action="store_true",help="Also test a goal requiring local Ollama.")
    args=parser.parse_args()
    for task in ([GOAL,FALLBACK] if args.fallback else [GOAL]):
        for _ in range(2):
            run(task)
