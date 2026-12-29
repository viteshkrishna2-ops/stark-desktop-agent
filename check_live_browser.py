"""Opt-in Windows integration checks. --public also sends a public docs search for dataclasses."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event,Timer
from time import monotonic
import sys
import tkinter as tk
from unittest.mock import patch

from browser_agent import Agent,AssistantError
from browser_live import Edge
from browser_window import Window
from check_unified import wait
from model_warmup import Warmup
from unified import Launcher

HOME="https://lab.invalid/"
GUIDE=HOME+"guide/"
FIXTURES={
    HOME:"""<title>Test lab</title><a href="/guide/">Guide</a>
    <button type="button" id="show">Show filter</button>
    <button type="button" id="refresh">Refresh preview</button><output id="preview"></output>
    <form method="get" action="/search"><label>Quick search<input type="search" name="q"></label>
    <button type="submit">Submit</button></form><p id="area"></p>
    <script>
    show.onclick=()=>setTimeout(()=>area.innerHTML='<input aria-label="Filter">',900);
    refresh.onclick=()=>setTimeout(()=>preview.textContent="Updated preview",280);
    </script>""",
    GUIDE:"""<title>Guide</title><h1>Tools reference</h1><div style="height:2400px"></div>""",
    HOME+"search?q=pages":"<p>Found three pages.</p>"
}
FIXTURES[HOME+"late/"]="""<title>Late</title><p>Preparing a link</p>
    <script>
      setTimeout(()=>document.body.insertAdjacentHTML('beforeend',
        '<a href="/guide/" onclick="event.preventDefault()">Guide</a>'),650);
    </script>"""
DOCS="https://docs.python.org/3/"
DEMO="https://www.selenium.dev/selenium/web/dynamic.html"


def warmup_ui():
    root=tk.Tk()
    root.withdraw()
    with TemporaryDirectory() as tmp:
        path=Path(tmp)/"stark-test.txt"
        setting=Warmup(path)
        app=Launcher(root,warmup=setting)
        entered=Event()
        def loading(stop,notify):
            entered.set()
            stop.wait(3)
            return "loaded"
        try:
            with patch("model_warmup.prepare",side_effect=loading):
                assert "Off" in app.warm_button.cget("text")
                app.warm_button.invoke()
                wait(root,entered.is_set,3)
                assert "On" in app.warm_button.cget("text") and Warmup(path).on
                app.stop()
                setting.thread.join(1)
                assert setting.status=="stopped" and not setting.thread.is_alive()
                app.warm_button.invoke()
                assert not Warmup(path).on and "Off" in app.warm_button.cget("text")
                print("Warm-up switch, saved preference and Stop passed with simulated loading",flush=True)
        finally:
            root.after_cancel(app.timer)
            app.close()


def ui(public=False):
    root=tk.Tk()
    root.withdraw()
    launcher=Launcher(root)
    task=('Browser on Python docs, open Tutorial in a new tab then scroll down then '
          'find "Whetting Your Appetite" then switch to tab 1 then search for "dataclasses" '
          'then find "Data Classes"' if public else
          'Browser on '+HOME+' click Show filter then enter "Stark test" into Filter')
    launcher.goal.set(task)
    launcher.begin()
    panel=launcher.ui
    assert isinstance(panel,Window)
    def ready():
        wait(root,lambda:not panel.busy,50)
        assert panel.agent,panel.preview.get()
    def execute():
        assert panel.proposal,panel.preview.get()
        print("Review",panel.proposal.label,flush=True)
        panel.approve.invoke()
        ready()
    def transport(url,stop):
        return Edge(url,stop,headless=True,fixtures=None if public else FIXTURES)
    begin=monotonic()
    try:
        with patch("browser_window.Edge",side_effect=transport),patch("tkinter.messagebox.askyesno",return_value=False) as consent:
            panel.start_btn.invoke()
            assert not panel.agent
            consent.return_value=True
            panel.start_btn.invoke()
            ready()
            agent=panel.agent
            print("Open to first review",round(monotonic()-begin,3),"s",flush=True)
            if public:
                assert panel.batch.cget("state")=="normal"
                consent.return_value=False
                panel.batch.invoke()
                assert not agent.attempts and not panel.busy
                consent.return_value=True
                panel.batch.invoke()
                ready()
                assert agent.position==4 and agent.transport.index==1,panel.preview.get()
                assert "Whetting Your Appetite" in agent.results[2][0]
                assert panel.batch.cget("state")=="disabled"
                print("Four routine steps approved together. Paused before sending a search.",flush=True)
                for kind in ("search","find"):
                    assert panel.proposal and panel.proposal.kind==kind,panel.preview.get()
                    if kind=="search":
                        consent.return_value=False
                        count=agent.attempts
                        execute()
                        assert agent.attempts==count and panel.proposal.kind=="search"
                        consent.return_value=True
                    previous=len(agent.results)
                    execute()
                    assert len(agent.results)==previous+1,panel.preview.get()
                    print(agent.results[-1][1],"s",flush=True)
                assert not panel.proposal and "data classes" in agent.results[-1][0].casefold(),panel.preview.get()
                print("Public private-tab workflow",round(monotonic()-begin,3),"s",flush=True)
            else:
                panel.goal.set("Click unavailable")
                panel.approve.invoke()
                panel.batch.invoke()
                assert not agent.attempts
                panel.change.invoke()
                ready()
                assert not panel.proposal and "No matching" in panel.preview.get(),panel.preview.get()
                panel.goal.set('Click Show filter then enter "Stark test" into Filter')
                panel.change.invoke()
                ready()
                execute()
                execute()
                assert len(agent.results)==2 and "Exact field" in agent.results[-1][0]
                panel.goal.set('Click Refresh preview then find "Updated preview"')
                panel.change.invoke()
                ready()
                execute()
                execute()
                assert len(agent.results)==4 and "Updated preview" in agent.results[-1][0]
                panel.goal.set("Click Submit")
                panel.change.invoke()
                ready()
                assert panel.proposal.kind=="manual" and panel.approve.cget("state")=="disabled"
                panel.goal.set("Open Guide in a new tab")
                panel.change.invoke()
                ready()
                execute()
                assert panel.tabs.current()==1
                panel.tabs.current(0)
                panel.tab_goal(None)
                ready()
                execute()
                assert panel.tabs.current()==0
                print("Edit invalidation, missing-target recovery, dynamic fill, manual submit and tab picker passed",flush=True)
                panel.goal.set("find waiting for a delayed status then open Guide")
                panel.change.invoke()
                ready()
                panel.batch.invoke()
                wait(root,lambda:agent.uncertain,4)
                cancel=monotonic()
                panel.stop()
                wait(root,lambda:agent.transport.invalid,5)
                assert not panel.agent and agent.stop.is_set() and not agent.ticket
                assert agent.position==0 and len(agent.results)==6
                print("Stop during approved wait through browser close",round(monotonic()-cancel,3),"s",flush=True)
            panel.stop()
            assert agent.stop.is_set() and not panel.agent
    finally:
        panel.close()


def lifecycle():
    stop=Event()
    t=Edge(HOME,stop,headless=True,fixtures=FIXTURES)
    agent=Agent(t,"click Show filter")
    try:
        stale=agent.start()
        t.active.evaluate("show.replaceWith(show.cloneNode(true))")
        try:
            agent.execute(stale)
        except AssistantError as e:
            assert "changed" in str(e),e
        else:
            raise AssertionError("A replacement control was accepted.")
        assert not agent.attempts
        t.active.evaluate("""()=>{document.getElementById("show").onclick=()=>{
            window.count=(window.count||0)+1;
            setTimeout(()=>area.innerHTML='<input aria-label="Filter">',1200)
        }}""")
        assert t.active.evaluate("window.count || 0")==0
        step=agent.revise('click Show filter then type "Stop test" into Filter')
        start=monotonic()
        original=t.call
        timer=Timer(.16,stop.set)
        def observe_click(req):
            result=original(req)
            if req["op"]=="click" and result.get("sent"):
                timer.start()
            return result
        t.call=observe_click
        try:
            agent.execute(step)
        except AssistantError:
            assert stop.is_set() and not agent.results and not agent.ticket
        else:
            raise AssertionError("Expected cancellation")
        finally:
            timer.cancel()
        print("Click through cancellation",round(monotonic()-start,3),"s",flush=True)
        t.active.wait_for_timeout(1350)
        assert t.active.evaluate("window.count")==1
        assert t.active.locator('[aria-label=Filter]').input_value()==""
    finally:
        agent.close()


def delayed_link():
    t=Edge(HOME+"late/",Event(),headless=True,fixtures=FIXTURES)
    a=Agent(t,"Observe then open Guide then find Tools reference")
    try:
        assert a.run_routine(a.start()) is None
        assert len(a.results)==3 and a.attempts==3 and t.active.url==GUIDE
        assert "Tools reference" in a.results[-1][0]
        print("Delayed document link discovered and verified without executing its click handler",flush=True)
    finally:
        a.close()


def replacement():
    """Exercise a real DOM re-render, then a changed destination at the same label."""
    other=HOME+"reference/"
    t=Edge(HOME,Event(),headless=True,fixtures={**FIXTURES,other:"<h1>New reference</h1>"})
    a=Agent(t,"Open Guide in another tab then check that the page contains Tools reference")
    try:
        step=a.start()
        t.active.evaluate("const link=document.querySelector('a'); link.replaceWith(link.cloneNode(true))")
        assert a.run_routine(step) is None and a.recoveries==1
        assert t.index==2 and len(t.tabs())==2 and "Tools reference" in a.results[-1][0]
        assert a.run_routine(a.revise("return to my first tab")) is None
        step=a.revise("open Guide")
        t.active.evaluate("document.querySelector('a').href='/reference/'")
        try:
            a.run_routine(step)
        except AssistantError:
            assert a.ticket
            pending=a.ticket[0]
            assert pending.inferred and not a.routine(pending) and pending.dest==other
        else:
            raise AssertionError("Changed destination was not paused")
        assert t.active.url==HOME and a.attempts==3 and a.recoveries==2
        a.execute(pending)
        assert t.active.url==other and a.attempts==4
        print("Identical re-render recovered once. Changed URL held for individual review.",flush=True)
    finally:
        a.close()


def library_task():
    goal=('I would like to explore the library, once there, open Text Processing Services in another tab, '
          'then check that the page mentions "Common string operations", after that scroll down a bit '
          'and return to my first tab then verify the page contains "The Python Standard Library"')
    def no_model(*args):
        raise AssertionError("The conversational library task should resolve locally.")
    a=Agent(Edge(DOCS,Event(),headless=True),goal,planner=no_model)
    start=monotonic()
    try:
        first=a.start()
        assert first.inferred and not a.routine(first) and first.dest==DOCS+"library/index.html"
        a.execute(first)
        step=a.plan()
        assert step.kind=="new" and step.dest==DOCS+"library/text.html"
        assert a.run_routine(step) is None and a.position==6
        assert "common string operations" in a.results[2][0].lower()
        assert a.results[3][0].startswith("Scroll position")
        assert a.transport.index==1 and a.transport.active.url==first.dest
        assert "the python standard library" in a.results[-1][0].lower()
        print("Live library, text processing, matching excerpt, scroll, tab return and title verified",
              round(monotonic()-start,3),"s",flush=True)
    finally:
        a.close()


def dynamic():
    a=Agent(Edge(DEMO,Event(),headless=True),'click Reveal a new input then type "Stark demo" into revealed')
    try:
        start=monotonic()
        step=a.start()
        assert step.kind=="click"
        a.execute(step)
        step=a.plan()
        assert step.kind=="fill"
        a.execute(step)
        assert a.plan() is None
        assert a.transport.active.locator("#revealed").input_value()=="Stark demo"
        print("Live delayed reveal and fill",round(monotonic()-start,3),"s",flush=True)
    finally:
        a.close()


if __name__=="__main__":
    warmup_ui()
    ui()
    lifecycle()
    delayed_link()
    replacement()
    if sys.argv[1:]==["--public"]:
        dynamic()
        ui(public=True)
        library_task()
