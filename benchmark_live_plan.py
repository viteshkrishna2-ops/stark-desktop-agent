"""Opt-in fresh Edge runs. Only anonymous GETs on docs.python.org, no personal tabs."""
import argparse
import http.client
import json
from threading import Event, Thread
from time import perf_counter, sleep

import psutil

from browser_agent import Agent, local_choice
from browser_live import Edge
from model_warmup import prepare
from web_plan import MODEL

DOCS="https://docs.python.org/3/"
GOAL='Take me to the reference for the standard library'
TOPIC='Help me explore the library'
FALLBACK='Which page documents the library bundled with this language?'


def usage():
    """Aggregate local Ollama working sets and CPU counters. Never log process arguments."""
    rss=0
    cpu={}
    for proc in psutil.process_iter(["name"]):
        if not (proc.info["name"] or "").lower().startswith(("ollama","llama-server")):
            continue
        try:
            with proc.oneshot():
                rss+=proc.memory_info().rss
                times=proc.cpu_times()
                cpu[(proc.pid,proc.create_time())]=times.user+times.system
        except psutil.Error:
            continue
    return rss,cpu,psutil.virtual_memory().available


def measure(label,fn):
    samples=[usage()]
    start=perf_counter()
    end=Event()
    def sample():
        while not end.wait(.4):
            samples.append(usage())
    worker=Thread(target=sample,daemon=True)
    worker.start()
    try:
        return fn()
    finally:
        end.set()
        worker.join()
        samples.append(usage())
        duration=perf_counter()-start
        latest={}
        for _,cpu,_ in samples:
            latest.update(cpu)
        seconds=sum(max(0,v-samples[0][1].get(k,0)) for k,v in latest.items())
        mib=1024**2
        print(json.dumps(dict(phase=label,seconds=round(duration,3),ollama_cpu_s=round(seconds,3),
            machine_cpu_pct=round(seconds*100/duration/psutil.cpu_count(),2),
            ollama_start_mib=samples[0][0]//mib,ollama_peak_mib=max(x[0] for x in samples)//mib,
            ollama_end_mib=samples[-1][0]//mib,available_start_mib=samples[0][2]//mib,
            available_min_mib=min(x[2] for x in samples)//mib)),flush=True)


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
        if (goal==FALLBACK)!=(times["model_s"]>0):
            raise RuntimeError("Unexpected planning path. Check the current live labels.")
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
    parser.add_argument("--warmup",action="store_true",help="Try one resource-checked preload before testing.")
    parser.add_argument("--measure",action="store_true",help="Measure local Ollama processes and free memory.")
    args=parser.parse_args()
    sample=measure if args.measure else lambda label,fn:fn()
    if args.measure:
        sample("idle",lambda:sleep(3))
    if args.warmup:
        print("Initial residency",residency(),flush=True)
        print("Warm-up",sample("preload",lambda:prepare(Event(),print)),flush=True)
    for task in ([GOAL,TOPIC,FALLBACK] if args.fallback else [GOAL,TOPIC]):
        for _ in range(2):
            sample(task,lambda:run(task))
