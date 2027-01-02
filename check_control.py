"""Opt-in interactive check. Use an idle Windows desktop. Approves test plans only."""
import ctypes as c
from ctypes import wintypes as w
import subprocess
import time
import tkinter as tk

import desktop_control as dc
from check_native_keys import activate, hwnd
from check_unified import wait
from unified import Launcher
from web_plan import AssistantError


def check():
    user=c.windll.user32
    user.SetProcessDPIAware()
    root=tk.Tk()
    root.withdraw()
    app=Launcher(root)
    root.geometry("+100+100")
    processes=[]
    targets=[]

    def launch(name,*args):
        proc=subprocess.Popen([str(dc.HELPER.with_name("ControlFixture.exe")),name,*args])
        processes.append(proc)
        def ready():
            try:
                target=dc.resolve("Stark control test "+name)
            except AssistantError:
                return False
            assert target.pid==proc.pid and proc.poll() is None
            targets.append(target)
            return True
        wait(root,ready,7)
        return targets[-1]

    def review(goal,spoken=False,quick=False):
        root.deiconify()
        root.attributes("-topmost",True)
        root.lift()
        root.update()
        if quick:
            app.set_quick_mode(True)
            root.update()
            activate(root)
            wait(root,lambda:dc.foreground()==hwnd(root) and root.focus_get()==app.quick_bar.entry,3)
            app.quick_bar.entry.insert(0,goal)
            app.quick_bar.entry.event_generate("<Return>")
            root.update()
            root.event_generate("<KeyRelease-Return>")
            root.update()
            assert not app.quick_mode and not app.session_panel.active
            assert dc.foreground()==hwnd(root),"Lost foreground expanding Quick Bar"
        elif spoken:
            app.queue_spoken(goal)
            wait(root,lambda:isinstance(app.pending,dc.Task),3)
        else:
            app.goal.set(goal)
            app.begin()
        root.update()
        assert isinstance(app.pending,dc.Task),app.status.get()
        assert all(t in targets for t in app.pending.windows)
        if not quick:
            activate(root)
        wait(root,lambda:dc.foreground()==hwnd(root),2)
        # Let the test activation click drain before simulating the separate approval.
        time.sleep(.25)
        root.update()
        assert dc.foreground()==hwnd(root)
        assert app.run_button.winfo_ismapped()

    def run(goal,expect,interrupt=None,spoken=False,quick=False):
        review(goal,spoken,quick)
        start=time.monotonic()
        app.run_button.invoke()
        seen=[]
        def completed():
            active=dc.foreground()
            owner=next((t.title for t in targets if t.hwnd==active),
                       "Stark" if active==hwnd(root) else "other" if active else "none")
            if not seen or owner!=seen[-1]:
                seen.append(owner)
            return app.entry.cget("state")=="normal" and not app.worker.is_alive()
        if interrupt:
            wait(root,lambda:dc.foreground()==one.hwnd,3)
            time.sleep(.1)
            assert dc.foreground()==one.hwnd and app.worker.is_alive()
            start=time.monotonic()
            interrupt()
        wait(root,completed,15)
        dt=time.monotonic()-start
        result=app.status.get()
        print(round(dt,3),result)
        assert expect in result,(result,seen)
        return result,dt

    def move():
        # A single relative movement, no buttons or keys. Only on the full-screen fixture.
        pos=w.POINT()
        user.WindowFromPoint.restype=w.HWND
        user.GetAncestor.restype=w.HWND
        assert user.GetCursorPos(c.byref(pos))
        assert user.GetAncestor(w.HWND(user.WindowFromPoint(pos)),2)==one.hwnd
        assert not any(user.GetAsyncKeyState(k)&0x8000 for k in (1,2,4,16,17,18))
        user.mouse_event(1,1,0,0,0)

    try:
        one=launch("One","full")
        a="In "+one.title+", "
        result,_=run("Show me the report totals in "+one.title,"tab Reports",quick=True)
        assert "check Include totals" in result and app.dialogue.resolve("What was the result?")==result
        run("Hide report totals in "+one.title,"uncheck Include totals",spoken=True)
        result,_=run("Where can I see the Arctic murres on the Expeditions tab in "+one.title,
                     "expand Arctic / select Murres")
        assert "tab Expeditions" in result
        run(a+"expand Coast then expand Bay","2/2 verified")
        run("Show me puffins in "+one.title,"Several controls")
        run("Show me Coast puffins in "+one.title,"goal verified")
        run("Show me Bay puffins in "+one.title,"goal verified")
        run("Show me puffins in "+one.title,"Several controls")
        run("Show me North Marsh Herons in "+one.title,"expand North / expand Marsh / select Herons")
        run("Show me South Marsh Herons in "+one.title,"expand South / expand Marsh / select Herons")
        run("Show me Marsh Herons in "+one.title,"Several controls")
        run("Show me North Marsh Herons in "+one.title,"goal verified")
        run("Show me the overview in "+one.title,"tab Overview")
        run(a+"verify Coastal route North gate","1/1 verified")
        run(a+"verify Coastal route South gate","Text not confirmed")
        run(a+"verify Coastal route North gate then select Reports","0/2 verified")
        result,_=run(a+'select Reports then check Include totals then verify Totals shown then '
            'type "Sample" into Filter then click Next then verify Details ready then verify Local preview',
            "7/7 verified")
        assert "ocr" in result
        run(a+"check Duplicate","Ambiguous")
        run(a+'type "Different" into Filter',"Only an empty")
        run(a+'type "Sample" into Filter then check Include totals',"already, already")
        run(a+"click Next then verify Details ready","needs a new")
        blocked=a+"verify Absent label then uncheck Include totals"
        run(blocked,"0/2 verified")
        interrupted=a+"show me the absent label then hide report totals"
        _,elapsed=run(interrupted,"Stopped",app.stop)
        assert elapsed<1
        run(interrupted,"input",move)
        two=launch("Two")
        b="in "+two.title+", "
        run('Prepare the filter with "North" on the Reports tab in '+two.title,"fill Filter")
        run('Prepare the filter with "South" on the Reports tab in '+two.title,"Only an empty")
        run(b+"select Overview","changed")
        run(a+"check Include totals then "+b+"check Include totals on the Reports tab then "
            "verify Totals shown then "+a+"uncheck Include totals","already, changed, visible, changed",spoken=True)
        run(b+"check Include totals on the Reports tab","already")
        run(interrupted,"Paused",lambda:user.PostMessageW(w.HWND(one.hwnd),0x8001,0,0))
        assert user.IsIconic(w.HWND(one.hwnd))
        user.ShowWindow(w.HWND(one.hwnd),9)
        wait(root,lambda:not user.IsIconic(w.HWND(one.hwnd)))
        run(a+"uncheck Include totals","already")
        review(a+"check Include totals")
        app.note_deadline=0
        app.run_button.invoke()
        assert app.pending is None and "expired" in app.status.get()
        review(a+"check Include totals")
        user.PostMessageW(w.HWND(one.hwnd),16,0,0)
        wait(root,lambda:processes[0].poll() is not None,3)
        app.run_button.invoke()
        wait(root,lambda:app.entry.cget("state")=="normal",4)
        assert "exactly one" in app.status.get() or "changed" in app.status.get(),app.status.get()
        run(b+"check Include totals","already")
        print("Passed verification, stale window, expiry, Stop, manual takeover and recovery")
        refresh=launch("Refresh")
        run("Show me report totals in "+refresh.title,"goal verified")
        run("Show me report totals in "+refresh.title,"goal verified")
        run("Hide report totals in "+refresh.title,"goal verified")
        drift=launch("Drift")
        run("Show me report totals in "+drift.title,"unconfirmed")
        regions=launch("Regions")
        run("Show me Rivers labels on the Maps tab in "+regions.title,"check Show labels")
        run("In "+regions.title+", verify Rivers visible","1/1 verified")
        run("Show me labels in "+regions.title,"Several controls")
        run("Hide Canvas Layout gridlines on the Studio tab in "+regions.title,"uncheck Show gridlines")
        run("Show me East Birds Cranes on the Archive tab in "+regions.title,"expand Birds / select Cranes")
        changed=launch("RegionsDrift")
        run("Show me Rivers labels on the Maps tab in "+changed.title,"unconfirmed")
        canvas=launch("Canvas")
        prefix="In "+canvas.title+", "
        run(prefix+"check Show labels","1/1 verified")
        run(prefix+"verify Show labels enabled","1/1 verified")
        run(prefix+"check Show labels","already")
        run(prefix+"uncheck Show labels","1/1 verified")
        run(prefix+"verify Show labels disabled","1/1 verified")
        for name,reason in [("CanvasTwin","Several unnamed"),("CanvasConflict","must agree"),
                            ("CanvasBlank","No unique supported match")]:
            target=launch(name)
            run("In "+target.title+", check Show labels",reason)
        for name,reason in [("CanvasSequence","2/2 verified"),("CanvasLegend","2/2 verified"),
                            ("CanvasStale","must agree")]:
            target=launch(name)
            label="Show legend" if name=="CanvasLegend" else "Show labels"
            run("In "+target.title+", check "+label+" then verify "+label+" enabled",reason)
    finally:
        app.close()
        for proc in processes:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=3)


if __name__=="__main__":
    check()
