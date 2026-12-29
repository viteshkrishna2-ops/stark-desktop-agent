"""Run via Start-Stark-Unified.cmd --check. No personal desktop or online access."""
from time import monotonic, sleep
from unittest.mock import patch
from benchmark_web import local_model, ROOT, PAGES
from web_session import Session


def wait(root, condition, timeout=60):
    deadline = monotonic()+timeout
    while not condition():
        if monotonic()>deadline:
            raise AssertionError("Interface timed out")
        root.update()
        sleep(.02)


def check(launcher):
    import tkinter as tk
    check_talk(launcher)
    check_notes(launcher)
    check_draft(launcher)
    check_selection(launcher)
    check_documents(launcher)
    check_documents(launcher,word=True)
    check_documents(launcher,pdf=True)
    check_rendered(launcher)
    check_site(launcher)
    check_agenda(launcher)
    check_single_review(launcher)
    check_windows(launcher)
    check_transfer(launcher)
    root = tk.Tk()
    root.withdraw()
    app = launcher(root)
    with patch("tkinter.messagebox.askyesno",side_effect=[False,True]), patch("voice.transcribe",return_value="Open Calculator") as speech:
        app.voice.invoke()
        speech.assert_not_called()
        app.voice.invoke()
        wait(root,lambda: app.goal.get()=="Open Calculator")
        assert app.pending is None
        speech.assert_called_once()
    app.goal.set("Open Calculator")
    app.begin()
    app.stop()
    app.worker.join(3)
    root.after(150, lambda: app.goal.set('Open Notepad and type "Test" then open Calculator'))
    wait(root,lambda: "Test" in app.goal.get())
    assert app.pending is None and app.next.instate(["disabled"])
    app.begin()
    wait(root,lambda: app.pending)
    app.next.invoke()
    ui = app.ui
    ui._restore_window = lambda: None
    assert ui.dry_run.get()
    with patch("app.Desktop") as desktop:
        desktop.return_value.resolve.return_value = ("test-notepad",)
        ui.task.insert("end"," changed")
        ui.capture_button.invoke()
        assert "Task changed" in ui.status.get()
        ui.task.delete("end-9c","end-1c")
        ui.capture_button.invoke()
        wait(root,lambda: ui.approve_button.instate(["!disabled"]),5)
        assert len(ui.workflow.steps)==3
        ui.approve_button.invoke()
        wait(root,lambda: not ui.execution_active,5)
        assert "Simulation" in ui.proposal.get()
        desktop.return_value.launch.assert_not_called()
        ui._restore_window = lambda: None
        ui.stop_button.invoke()
        assert ui.stop_event.is_set()
    for callback in root.tk.call("after","info"):
        root.after_cancel(callback)
    root.destroy()
    print("Desktop: cancelled stale plan, reviewed three steps, simulated first launch, Stop passed",flush=True)
    with local_model() as port:
        class Offline(Session):
            def __init__(self,*args,**kwargs):
                assert not kwargs["online"] and kwargs["fixtures"] is PAGES
                super().__init__(*args,headless=True,port=port,**kwargs)
        root = tk.Tk()
        root.withdraw()
        app = launcher(root)
        app.goal.set('Expand Southbound then open garden and type "fern" in the plant filter '
                     +ROOT+'rail '+ROOT+'garden')
        app.begin()
        wait(root,lambda: app.pending)
        app.next.invoke()
        ui = app.ui
        try:
            with patch("web_app.Session",Offline), patch("web_app.messagebox.askyesno",side_effect=[False,True]):
                assert not ui.online.get() and ui.dry.get()
                ui.begin.invoke()
                assert ui.session is None
                ui.dry.set(False)
                t = monotonic()
                ui.begin.invoke()
                for kind in ("expand","navigate","fill"):
                    wait(root,lambda: not ui.busy)
                    assert ui.proposal and ui.proposal.kind==kind, ui.preview.get()
                    wait(root,lambda: ui.approve.instate(["!disabled"]),3)
                    ui.approve.invoke()
                wait(root,lambda: not ui.busy)
                session = ui.session
                state = ui.pool.submit(session.observe).result(8)
                assert state.url==ROOT+"garden" and state.items[0][3]=="fern"
                assert session.history[0]=="Expand Southbound"
                assert not session.review and "Final field verified" in ui.preview.get()
                print("Browser:",session.history,round(monotonic()-t,3),"s",ui.preview.get(),flush=True)
                ui.stop()
                assert session.stop.is_set() and ui.session is None
                # Changed tasks must go back through the launcher.
                ui.goal.delete("1.0","end")
                ui.goal.insert("1.0",'Find "Southbound"')
                ui.begin.invoke()
                assert not ui.session and "changed" in ui.status.get()
        finally:
            ui.close()

def check_transfer(launcher):
    import tkinter as tk
    from editor import Editor
    from navigation import Target

    class Offline(Session):
        def __init__(self,*args,**kwargs):
            assert kwargs["fixtures"] is PAGES and not kwargs["online"]
            super().__init__(*args,headless=True,**kwargs)

    class Sandbox:
        document = "Stark-blank-fixture.txt"
        target = Target("notepad",22,33,"Notepad",document)
        editor = Editor(44,"",0,0)
        actions = []

        def resolve(self,app):
            assert app=="notepad"
            return ("fixture",)

        def launch(self,app,proof,stop):
            assert self.disposable and self.resolve(app)==proof and not stop.is_set()
            self.actions.append(app)

        def wait_for(self,app,stop):
            return self.target

        def refocus(self,target,stop):
            assert target == self.target and not stop.is_set()

        def read(self,target):
            assert target==self.target
            return self.editor

        def send(self,target,proof,action,stop):
            assert self.read(target)==proof and not stop.is_set()
            assert action=={"type":"text","text":"Weekdays from 9 to 5"}
            self.actions.append(action["text"])
            Sandbox.editor = proof.after(action)

    for mode in ("lookup","batch","reject","transfer","combined"):
        root = tk.Tk()
        root.withdraw()
        Sandbox.actions = []
        Sandbox.editor = Editor(44,"",0,0)
        app = launcher(root)
        goal = 'Find "Weekdays" across '+ROOT+'index '+ROOT+'library'
        if mode not in ("lookup","batch"):
            goal += " then copy it into a new Notepad document"
        app.goal.set(goal)
        app.begin()
        wait(root,lambda: app.pending,4)
        app.next.invoke()
        ui = app.ui
        try:
            t = monotonic()
            with patch("web_app.Session",Offline),patch("note_transfer.Desktop",Sandbox), \
                 patch("web_app.messagebox.askyesno",side_effect=[True,mode!="reject",True]) as consent:
                ui.dry.set(False)
                if mode in ("batch","combined"):
                    ui.lookup.invoke()
                else:
                    ui.begin.invoke()
                def approve(kind):
                    wait(root,lambda: not ui.busy)
                    assert ui.proposal and ui.proposal.kind==kind,ui.preview.get()
                    wait(root,lambda: ui.approve.instate(["!disabled"]),4)
                    ui.approve.invoke()
                if mode not in ("batch","combined"):
                    approve("navigate")
                wait(root,lambda: not ui.busy)
                assert ROOT+"library" in ui.preview.get() and "Weekdays from 9 to 5" in ui.preview.get(),ui.preview.get()
                if mode in ("lookup","batch"):
                    assert consent.call_count==1
                    assert not ui.session.review and ui.proposal.kind=="done"
                else:
                    if mode=="combined":
                        wait(root,lambda: ui.transfer.winfo_manager()=="pack",4)
                        ui.transfer.invoke()
                    else:
                        approve("note_launch")
                    if mode=="reject":
                        assert not ui.session and not Sandbox.actions
                    else:
                        if mode!="combined":
                            approve("note_type")
                        wait(root,lambda: not ui.busy)
                        assert consent.call_count==(2 if mode=="combined" else 3)
                        assert "Weekdays from 9 to 5" in consent.call_args.args[1]
                        assert Sandbox.actions==["notepad","Weekdays from 9 to 5"]
                        assert Sandbox.editor.text=="Weekdays from 9 to 5"
                        assert ui.proposal.kind=="done" and not ui.session.review
                print(mode,"offline Edge + simulated desktop",round(monotonic()-t,3),"s",flush=True)
        finally:
            for callback in root.tk.call("after","info"):
                root.after_cancel(callback)
            pool = ui.pool
            ui.close()
            if pool:
                pool.shutdown(wait=True)

def check_windows(launcher):
    from tests.test_window_tasks import FakeWindows
    import tkinter as tk
    root = tk.Tk()
    root.withdraw()
    app = launcher(root)
    desktop = FakeWindows()
    try:
        app.goal.set("Launch Character Map then open Paint then minimize Paint then restore Paint")
        app.begin()
        wait(root,lambda: app.pending,4)
        with patch("window_tasks.Native",return_value=desktop):
            app.next.invoke()
            ui = app.ui
            ui.check.invoke()
            wait(root,lambda: not ui.busy)
            assert ui.dry.get() and ui.approve.instate(["disabled"]) and not desktop.actual
            ui.mode.invoke()
            ui.check.invoke()
            for count in range(4):
                wait(root,lambda: ui.approve.instate(["!disabled"]),4)
                assert len(desktop.actual)==count
                ui.approve.invoke()
            wait(root,lambda: not ui.busy)
            assert desktop.actual==["launch character map","launch paint","minimize paint","restore paint"]
            ui.cancel()
            assert ui.stop.is_set() and ui.approve.instate(["disabled"])
            print("Unified window review: plan only, four simulated actions and Stop passed",flush=True)
    finally:
        for callback in root.tk.call("after","info"):
            root.after_cancel(callback)
        root.destroy()

def check_single_review(launcher):
    import tkinter as tk
    from tests.test_task_run import Document
    from overlay_keys import dispatch
    root = tk.Tk()
    root.withdraw()
    app = launcher(root)
    fixture = Document()
    try:
        with patch("task_run.Desktop",return_value=fixture), \
                patch("tkinter.messagebox.askyesno",side_effect=[False,True,True,False,False]) as mic, \
                patch("voice.transcribe",return_value="Open Calculator.") as speech:
            app.voice_run.invoke()
            speech.assert_not_called()
            app.voice_run.invoke()
            wait(root,lambda: app.pending,3)
            dispatch(app,"stop")
            assert not app.pending
            app.voice_run.invoke()
            wait(root,lambda: "1/1 verified." in app.status.get(),8)
            assert fixture.actions==["calculator"]
            assert speech.call_count==2 and mic.call_count==3
            app.voice_run.invoke()
            wait(root,lambda: app.pending,3)
            assert mic.call_count==3
            app.goal.set("cancel pending")
            app.voice.invoke()
            assert mic.call_count==4
            app.voice_until[True]=0
            app.voice_run.invoke()
            assert mic.call_count==5 and speech.call_count==3
            app.goal.set('Open Notepad and type "Stark test" then open Calculator')
            app.begin()
            wait(root,lambda: app.pending,3)
            app.run_button.invoke()
            wait(root,lambda: "3/3 verified." in app.status.get(),6)
            assert fixture.actions[-1]=="calculator" and fixture.doc.text=="Stark test"
            assert len(fixture.actions)==4
            print("One-review typing, mock Voice Run consent, Stop and countdown passed",flush=True)
    finally:
        for callback in root.tk.call("after","info"):
            root.after_cancel(callback)
        root.destroy()

def check_agenda(launcher):
    import tkinter as tk
    from tests.test_desktop_agenda import Workspace
    from desktop_agenda import Review
    from agenda_adapter import DesktopAdapter
    root=tk.Tk()
    root.withdraw()
    app=launcher(root)
    d=Workspace()
    def proposal(goal,stop):
        def planner(g,labels):
            return [labels.index(x) for x in ("launch notepad","write blank notepad [Workshop]","maximize notepad")]
        return Review(goal,DesktopAdapter(d,lambda app:lambda target:True),stop,planner)
    try:
        with patch(launcher.__module__+".propose",proposal):
            app.goal.set('Put "Workshop" in Notepad and maximize it')
            app.begin()
            wait(root,lambda:app.pending,5)
            assert not d.actions and "maximize notepad" in app.status.get()
            app.stop()
            assert not d.actions
            app.begin()
            wait(root,lambda:app.pending,5)
            app.run_button.invoke()
            wait(root,lambda:"3/3 verified" in app.status.get(),6)
            assert d.doc.text=="Workshop" and d.mode=="maximized"
            print("Hidden agenda review, cancel and verified mixed workflow passed",flush=True)
    finally:
        root.after_cancel(app.timer)
        root.destroy()

def check_site(launcher):
    import tkinter as tk
    import site_search
    from threading import Event
    root=tk.Tk()
    root.withdraw()
    app=launcher(root)
    base="https://gallery.invalid/"
    dest=base+"visit/"
    pages={base:'<a href="/visit/">Visit</a>',dest:'<p>Opening hours are 9 to 5.</p>'}
    def offline(request,stop,progress):
        assert request.url==base
        return site_search.search(request,stop,progress,fixtures=pages)
    try:
        with patch(launcher.__module__+".site_search",side_effect=offline) as work:
            app.queue_spoken("open web WhatsApp and message Mira Sample hi")
            assert "Nothing opened or sent" in app.status.get() and not app.pending and not work.called
            app.queue_spoken("Could you please go to Python and find programming?")
            wait(root,lambda:app.pending,5)
            assert app.pending.url=="https://www.python.org/" and not work.called
            app.stop()
            app.queue_spoken("On gallery dot invalid open Visit then find opening hours")
            wait(root,lambda:app.pending,5)
            assert "https://gallery.invalid/" in app.status.get() and not work.called
            app.stop()
            assert not work.called
            app.goal.set("On gallery.invalid open Visit then find opening hours")
            app.begin()
            wait(root,lambda:app.pending,5)
            app.run_button.invoke()
            wait(root,lambda:app.entry.cget("state")=="normal",65)
            assert dest in app.status.get() and "9 to 5" in app.status.get(),app.status.get()
            app.goal.set("Now find orchids there")
            app.begin()
            wait(root,lambda:app.pending,5)
            assert app.pending.link=="Visit" and app.pending.phrase=="orchids" and work.call_count==1
            print("Reviewed site search, real Edge fixture, Stop and follow-up passed",flush=True)
    finally:
        root.after_cancel(app.timer)
        root.destroy()
    stop=Event()
    def cancel(message):
        if message.startswith("Following"):
            stop.set()
    try:
        offline(site_search.parse_site("On gallery.invalid open Visit then find hours"),stop,cancel)
    except site_search.AssistantError:
        assert stop.is_set()
    else:
        raise AssertionError("Navigation continued after Stop")

def check_talk(launcher):
    import tkinter as tk
    from overlay_keys import dispatch
    root=tk.Tk()
    root.withdraw()
    app=launcher(root)
    entered=[]
    spoken=[]
    start=monotonic()
    def recognize(finish,stop,seconds,on_decode):
        assert 1<=seconds<=12 and not finish.is_set()
        on_decode()
        return spoken.pop(0)
    def execute(plan,stop,progress):
        entered.append(plan.calculation)
        return "Calculator result verified: "+{"2":"4","3":"12"}[plan.calculation[0]]
    try:
        with patch.object(root,"winfo_viewable",return_value=True), \
             patch("voice.configured_model",return_value="fixture"), \
             patch("voice.transcribe",side_effect=recognize) as mic, \
             patch("tkinter.messagebox.askyesno",return_value=False) as consent, \
             patch(launcher.__module__+".run_task",side_effect=execute), \
             patch(launcher.__module__+".site_search") as site:
            app.talk_button.invoke()
            assert not mic.called
            consent.return_value=True
            spoken.extend(["Calculator 2 into 2","Now three times four.","what was the result?","Stop."])
            app.talk_button.invoke()
            wait(root,lambda:not app.talk_end,18)
            assert not spoken and consent.call_count==2 and mic.call_count==4
            assert entered==[("2","*","2"),("3","*","4")]
            assert app.dialogue.result.endswith("12") and "Stopped" in app.status.get()
            print("Talk: arithmetic, follow-up, recall and Stop",round(monotonic()-start,3),"s",flush=True)
            spoken.append("Check Python for programming")
            app.talk_button.invoke()
            wait(root,lambda:app.pending,4)
            assert not app.talk_end and app.pending.url=="https://www.python.org/" and not site.called
            app.stop()
            spoken.append("Open Calculator")
            app.talk_button.invoke()
            wait(root,lambda:app.pending,3)
            dispatch(app,"stop")
            assert not app.talk_end and not app.pending
            spoken.append("Cancel")
            app.talk_button.invoke()
            wait(root,lambda:not app.talk_end,3)
            assert not spoken and len(entered)==2
            spoken.append("Calculator 2 into 2")
            app.talk_button.invoke()
            wait(root,lambda:app.pending,3)
            app.talk_end=monotonic()-.01
            wait(root,lambda:not app.talk_end,2)
            assert not app.pending
            spoken.append("")
            app.talk_button.invoke()
            wait(root,lambda:not app.talk_end,2)
            assert "No clear speech" in app.status.get()
            assert not site.called and len(entered)==2
    finally:
        app.stop()
        for callback in root.tk.call("after","info"):
            root.after_cancel(callback)
        root.destroy()


def check_notes(launcher):
    import tkinter as tk
    import tempfile
    from pathlib import Path
    import new_note
    import site_search

    root=tk.Tk()
    root.withdraw()
    app=launcher(root)
    base="https://gallery.invalid/"
    pages={base:'<a href="/visit/">Visit</a>',base+"visit/":'<p>Opening hours are 9 to 5.</p>'}
    def offline(request,stop,progress):
        assert request.url==base
        return site_search.search(request,stop,progress,fixtures=pages)
    def submit(goal):
        app.goal.set(goal)
        app.begin()
        wait(root,lambda:app.pending,6)
    def create(name,expected):
        path=folder/name
        assert str(path) in app.status.get() and expected in app.status.get() and not path.exists()
        app.run_button.invoke()
        wait(root,lambda:app.entry.cget("state")=="normal",6)
        assert app.status.get()=="Saved and verified "+str(path),app.status.get()
        assert path.read_bytes()==expected.encode("utf-8")
    scratch=Path(__file__).absolute().parent/"build"
    scratch.mkdir(exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(dir=scratch) as tmp, patch(launcher.__module__+".site_search",side_effect=offline) as browser:
            folder=Path(tmp)/"Stark Notes"
            with patch.object(new_note,"ROOT",folder):
                app.queue_spoken("Create a note saying Plan the demo and save it as demo dot text")
                wait(root,lambda:app.pending,6)
                app.stop()
                assert not folder.exists()
                t=monotonic()
                submit('Write a new text note "Plan the demo" and save as demo.txt')
                create("demo.txt","Plan the demo")
                print("Note to disk",round(monotonic()-t,3),"s",flush=True)
                submit("Save a note saying Different as demo.txt")
                app.run_button.invoke()
                wait(root,lambda:app.entry.cget("state")=="normal",6)
                assert "Nothing overwritten" in app.status.get() and (folder/"demo.txt").read_bytes()==b"Plan the demo"
                search="On gallery.invalid open Visit then find opening hours"
                t=monotonic()
                submit(search+" and save as visit.txt")
                assert not browser.called
                app.run_button.invoke()
                wait(root,lambda:isinstance(app.pending,new_note.Note),65)
                expected=app.pending.body
                assert base+"visit/" in expected and "9 to 5" in expected
                create("visit.txt",expected)
                print("Edge match to disk",round(monotonic()-t,3),"s",flush=True)
                submit(search)
                app.run_button.invoke()
                wait(root,lambda:app.entry.cget("state")=="normal",65)
                submit("Save that as hours.txt")
                create("hours.txt",expected)
                assert browser.call_count==2
                print("Result follow-up verified without refetch",flush=True)
    finally:
        root.after_cancel(app.timer)
        root.destroy()


def check_rendered(launcher):
    import tkinter as tk
    import site_search
    import tempfile
    from pathlib import Path
    import new_note
    from threading import Event
    root=tk.Tk()
    root.withdraw()
    app=launcher(root)
    url="https://gallery.invalid/"
    target=url+"visit/"
    pages={url:"""<a href="/visit/">Visit</a><details><summary>Hours</summary><p></p></details>
        <script>document.querySelector('details').ontoggle=()=>{
          document.querySelector('p').textContent='Opening hours today 9 to 5'
        }</script>""",target:"""<p></p><script>setTimeout(()=>{
        document.querySelector('p').textContent='Opening hours today 9 to 5'},200)</script>"""}
    def offline(request,stop,progress):
        return site_search.search(request,stop,progress,fixtures=pages)
    task="Render gallery.invalid then expand Hours then find opening hours"
    link="Render gallery.invalid then follow Visit to gallery.invalid/visit/ then find opening hours"
    try:
        with tempfile.TemporaryDirectory(dir=Path(__file__).absolute().parent/"build") as tmp, \
                patch.object(new_note,"ROOT",Path(tmp)/"Stark Notes"), \
                patch(launcher.__module__+".site_search",side_effect=offline):
            for goal,source in [(task,url),(link,target)]:
                t=monotonic()
                app.goal.set(goal)
                app.begin()
                wait(root,lambda:app.pending,5)
                assert app.pending.rendered and source in app.status.get()
                app.run_button.invoke()
                wait(root,lambda:app.entry.cget("state")=="normal",55)
                assert app.dialogue.result=="Page match from "+source+"\nOpening hours today 9 to 5",app.status.get()
                print("Rendered",source,round(monotonic()-t,3),"s",flush=True)
            result=app.dialogue.result
            app.goal.set("Save that as visit.txt")
            app.begin()
            wait(root,lambda:app.pending,5)
            assert app.pending.body==result and not app.pending.path.exists()
            app.run_button.invoke()
            wait(root,lambda:app.entry.cget("state")=="normal",5)
            assert (new_note.ROOT/"visit.txt").read_bytes()==result.encode()
        # Replace the node at the second observation, keeping its label and URL.
        from playwright.sync_api import Page
        pause=Page.wait_for_timeout
        replaced=[]
        def change(page,ms):
            if ms==150 and not replaced:
                page.evaluate("()=>{let a=document.querySelector('a'); a.replaceWith(a.cloneNode(true))}")
                replaced.append(True)
            return pause(page,ms)
        with patch.object(Page,"wait_for_timeout",change):
            try:
                offline(site_search.parse_site(link),Event(),lambda _:None)
            except site_search.AssistantError as exc:
                assert replaced and "changed" in str(exc)
            else:
                raise AssertionError("Replacement accepted")
        for markup,reason in [
                ('<a href="/wrong/">Visit</a>',"differs"),
                ('<input type=password><p>Opening hours</p>',"sign-in")]:
            try:
                site_search.search(site_search.parse_site(link),Event(),lambda _:None,fixtures={url:markup})
            except site_search.AssistantError as exc:
                assert reason in str(exc),str(exc)
            else:
                raise AssertionError("Unsafe control accepted")
        stop=Event()
        def cancel(msg):
            if msg.startswith("Source verified"):
                stop.set()
        try:
            site_search.search(site_search.parse_site(link),stop,cancel,fixtures={url:pages[url]})
        except site_search.AssistantError as exc:
            assert stop.is_set() and "Stopped" in str(exc)
        else:
            raise AssertionError("Stop ignored")
        print("Rendered note, stale link, wrong destination, Stop and login guards passed",flush=True)
    finally:
        root.after_cancel(app.timer)
        root.destroy()


def check_draft(launcher):
    """Real native editor and files. Substitute only Notepad hosting and UIA probe."""
    import ctypes as c
    from ctypes import wintypes as w
    from pathlib import Path
    import os
    import tkinter as tk
    import tempfile
    import new_note
    import note_draft
    from navigation import Target
    from editor import Editor
    u=c.WinDLL("user32")
    u.CreateWindowExW.restype=w.HWND
    u.SendMessageW.restype=c.c_ssize_t

    class HiddenEditor:
        api=u
        document="Stark-blank-test.txt"
        def resolve(self,app):
            assert app=="notepad"
            return ("isolated",)
        def launch(self,app,proof,timer):
            assert proof==self.resolve(app)
            self.root=u.CreateWindowExW(0,"STATIC","Stark test",0,0,0,320,100,None,None,None,None)
            self.child=u.CreateWindowExW(0,"Edit","",0x50000004,0,0,300,80,w.HWND(self.root),None,None,None)
            assert self.root and self.child and not u.IsWindowVisible(w.HWND(self.root))
        def wait_for(self,app,timer):
            self.target=Target(app,self.root,os.getpid(),"Static",self.document)
            return self.target
        def foreground(self):
            return self.root
        def same_window(self,target):
            return target==self.target and u.IsChild(w.HWND(self.root),w.HWND(self.child))
        def read(self,target):
            assert self.same_window(target)
            buf=c.create_unicode_buffer(1024)
            u.SendMessageW(w.HWND(self.child),13,len(buf),buf)
            sel=u.SendMessageW(w.HWND(self.child),0xB0,0,0)
            def offset(i):
                return len(buf.value[:i].replace("\r\n","\n"))
            return Editor(self.child,buf.value.replace("\r\n","\n"),offset(sel&65535),offset(sel>>16))

    class FixtureControl(note_draft.EditControl):
        def __init__(self,desktop):
            self.desktop=desktop
        def verify(self,target,editor,timer):
            assert self.desktop.read(target)==editor

    def run(job,stop,progress):
        d=HiddenEditor()
        try:
            return note_draft.run(job,stop,progress,d,FixtureControl(d))
        finally:
            if getattr(d,"root",None):
                u.DestroyWindow(w.HWND(d.root))

    root=tk.Tk()
    root.withdraw()
    app=launcher(root)
    def submit(task):
        app.goal.set(task)
        app.begin()
        wait(root,lambda:app.pending,5)
    def approve():
        app.run_button.invoke()
        wait(root,lambda:app.entry.cget("state")=="normal",5)
    scratch=Path(__file__).absolute().parent/"build"
    scratch.mkdir(exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(dir=scratch) as tmp, patch.object(new_note,"ROOT",Path(tmp)/"notes"), \
                patch(launcher.__module__+".run_draft",side_effect=run) as adapter:
            submit('Create a note "Workshop" and save it as original.txt')
            approve()
            assert app.last_note.body=="Workshop",app.status.get()
            command="Append Room B to my last note in Notepad"
            submit(command)
            app.stop()
            assert not adapter.called
            t=monotonic()
            app.queue_spoken(command)
            wait(root,lambda:app.pending,5)
            assert not adapter.called and "Workshop\nRoom B" in app.status.get()
            approve()
            assert app.dialogue.result=="Verified Notepad draft:\nWorkshop\nRoom B",app.status.get()
            elapsed=monotonic()-t
            submit("Save that as revised.txt")
            approve()
            assert (new_note.ROOT/"original.txt").read_bytes()==b"Workshop"
            assert (new_note.ROOT/"revised.txt").read_bytes()==b"Workshop\nRoom B"
            print("Hidden native Edit draft",round(elapsed,3),"s, with verified new file",round(monotonic()-t,3),"s",flush=True)
    finally:
        root.after_cancel(app.timer)
        root.destroy()


def check_selection(launcher):
    """Exercise the real launcher and filesystem. Supply only the dialog's response."""
    import tempfile
    import tkinter as tk
    from pathlib import Path
    import document_read as docs
    import new_note
    from note_draft import Excerpt
    from word_fixture import sample

    root=tk.Tk()
    root.withdraw()
    app=launcher(root)
    def spoken(text):
        app.goal.set(text)
        app.queue_spoken(text)
        wait(root,lambda:app.pending,6)
    def approve():
        app.run_button.invoke()
        wait(root,lambda:app.entry.cget("state")=="normal",8)
    try:
        scratch=Path(__file__).absolute().parent/"build"
        scratch.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=scratch) as tmp, \
                patch.object(new_note,"ROOT",Path(tmp)/"Notes"), \
                patch("tkinter.filedialog.askopenfilename") as dialog:
            path=Path(tmp)/"Meeting (v2).docx"
            path.write_bytes(sample())
            dialog.return_value=""
            app.goal.set("Unfinished request")
            app.pick_file()
            assert not app.pending and "cancelled" in app.status.get()
            assert app.goal.get()=="Unfinished request"
            dialog.return_value=str(path)
            app.pick_file()
            wait(root,lambda:app.pending,6)
            assert app.pending.preview and app.pending.picked
            app.goal.set("Edited")
            assert not app.pending
            with patch.object(docs,"read",wraps=docs.read) as reader:
                spoken("Could you find the deadline in the selected file?")
                assert str(path) in app.status.get() and not reader.called
                approve()
                assert "P4: Deadline is Friday." in app.dialogue.result
            spoken("What about the venue?")
            assert app.pending.path==path
            approve()
            assert "P2: Venue is Room B." in app.dialogue.result
            expected=app.dialogue.result
            spoken("Save that as meeting notes.")
            assert isinstance(app.pending,docs.Copy) and not app.pending.path.exists()
            approve()
            assert (new_note.ROOT/"meeting notes.txt").read_bytes()==expected.encode()
            spoken("Show me a summary of this document.")
            with patch.object(docs,"select",side_effect=AssertionError("Unexpected model request")):
                approve()
            assert "labeled facts" in app.dialogue.result and "P4: Deadline" in app.dialogue.result
            spoken("Put that in Notepad.")
            assert isinstance(app.pending,Excerpt)
            path.write_bytes(b"Changed")
            with patch("note_draft.Desktop") as desktop:
                approve()
                assert "changed" in app.status.get() and not desktop.called
            with patch(launcher.__module__+".run_task") as execute:
                spoken("Open Notepad and type Workshop starts Friday.")
                assert 'type "Workshop starts Friday"' in app.pending.task and not execute.called
                app.stop()
            print("Chosen file, cancel, spoken review, follow-up, save, labeled summary and stale draft passed",flush=True)
    finally:
        root.after_cancel(app.timer)
        root.destroy()


def check_documents(launcher,live=False,word=False,pdf=False):
    import tkinter as tk
    import tempfile
    from pathlib import Path
    from functools import partial
    import document_read
    import new_note

    root=tk.Tk()
    root.withdraw()
    app=launcher(root)
    def plan_task(text):
        app.goal.set(text)
        app.begin()
        wait(root,lambda:app.pending or not app.status.get().startswith("Planning"),6)
        assert app.pending,app.status.get()
    def approve():
        app.run_button.invoke()
        wait(root,lambda:app.entry.cget("state")=="normal",50)
    scratch=Path(__file__).absolute().parent/"build"
    scratch.mkdir(exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(dir=scratch) as tmp, patch.object(new_note,"ROOT",Path(tmp)):
            from word_fixture import LINES,sample
            from pdf_fixture import sample as pdf_sample
            src=Path(tmp)/("brief.pdf" if pdf else "brief.docx" if word else "brief.md")
            refs=["p2 L1","p1 L2"] if pdf else ["P4","P2"] if word else ["L4","L2"]
            data="\n".join(LINES)
            original=pdf_sample() if pdf else sample() if word else data.encode()
            src.write_bytes(original)
            plan_task("Find deadline in "+src.name+" and save as cancelled.txt")
            app.stop()
            assert not app.pending and not (Path(tmp)/"cancelled.txt").exists()
            t=monotonic()
            plan_task("Find deadline in "+src.name)
            assert str(src) in app.status.get()
            approve()
            assert app.dialogue.result.endswith(refs[0]+": Deadline is Friday."),app.status.get()
            print(src.suffix,"Exact excerpt",round(monotonic()-t,3),"s",flush=True)
            plan_task("Now find venue in it")
            approve()
            assert app.dialogue.result.endswith(refs[1]+": Venue is Room B."),app.status.get()
            expected=app.dialogue.result
            plan_task("Save that as venue.txt")
            assert isinstance(app.pending,document_read.Copy)
            approve()
            assert (Path(tmp)/"venue.txt").read_bytes()==expected.encode(),app.status.get()
            t=monotonic()
            if live:
                plan_task("Summarize "+src.name+" then save as summary.txt")
                approve()
            else:
                with patch.object(document_read,"read",side_effect=partial(document_read.read,selector=lambda rows:[1,2,3])):
                    plan_task("Summarize "+src.name+" then save as summary.txt")
                    approve()
            assert isinstance(app.pending,document_read.Copy),app.status.get()
            out=Path(tmp)/"summary.txt"
            expected=app.pending.body
            assert not out.exists() and refs[0]+": Deadline is Friday." in expected
            for line in expected.splitlines()[1:]:
                n,body=line.split(": ",1)
                if pdf:
                    page,line=n.split(" L")
                    assert LINES[(int(page[1:])-1)*3+int(line)-1]==body
                else:
                    assert data.splitlines()[int(n[1:])-1]==body
            approve()
            assert out.read_bytes()==expected.encode() and src.read_bytes()==original
            method="labeled facts" if " | labeled facts" in expected else "local model" if live else "fixture selector"
            print("Reviewed summary to disk",round(monotonic()-t,3),"s,",method,flush=True)
            plan_task("Find deadline in "+src.name+" and save as stale.txt")
            approve()
            src.write_bytes(b"Changed")
            approve()
            assert "changed" in app.status.get() and not (Path(tmp)/"stale.txt").exists(),app.status.get()
            print("Source drift blocked before save",flush=True)
    finally:
        root.after_cancel(app.timer)
        root.destroy()


def check_scan(launcher):
    import tkinter as tk
    import tempfile
    from pathlib import Path
    import new_note
    from pdf_fixture import scan
    from document_read import Copy
    root=tk.Tk()
    root.withdraw()
    app=launcher(root)
    def plan(text):
        app.goal.set(text)
        app.begin()
        wait(root,lambda:app.pending or not app.status.get().startswith("Planning"),6)
        assert app.pending,app.status.get()
    def approve():
        app.run_button.invoke()
        wait(root,lambda:app.entry.cget("state")=="normal",30)
    scratch=Path(__file__).absolute().parent/"build"
    try:
        with tempfile.TemporaryDirectory(dir=scratch) as tmp, patch.object(new_note,"ROOT",Path(tmp)):
            path=Path(tmp)/"Scan.pdf"
            data=scan()
            path.write_bytes(data)
            t=monotonic()
            plan("Read Scan.pdf using OCR")
            assert app.pending.ocr and "English OCR" in app.status.get()
            approve()
            assert app.dialogue.result.endswith("p1 L1: Workshop planning\np2 L1: Deadline Friday"),app.status.get()
            print("Two-page OCR",round(monotonic()-t,3),"s",flush=True)
            t=monotonic()
            plan("Now find deadline in it")
            assert app.pending.ocr
            approve()
            body=app.dialogue.result
            assert "OCR - check original" in body and body.endswith("p2 L1: Deadline Friday")
            plan("Save that as result.txt")
            assert isinstance(app.pending,Copy)
            approve()
            out=Path(tmp)/"result.txt"
            assert out.read_bytes()==body.encode() and path.read_bytes()==data
            print("OCR follow-up to disk",round(monotonic()-t,3),"s",flush=True)
            plan("Read Scan.pdf using OCR and save as result.txt")
            approve()
            approve()
            assert "Nothing overwritten" in app.status.get() and out.read_bytes()==body.encode()
            plan("Read Scan.pdf using OCR and save as stale.txt")
            approve()
            path.write_bytes(b"Changed")
            approve()
            assert "changed" in app.status.get() and not (Path(tmp)/"stale.txt").exists()
            path.write_bytes(data)
            plan("Read Scan.pdf using OCR")
            app.run_button.invoke()
            app.stop()
            wait(root,lambda:not app.worker.is_alive(),12)
            assert not app.dialogue.result and not app.pending
            print("OCR collision, stale source and Stop passed",flush=True)
    finally:
        root.after_cancel(app.timer)
        root.destroy()
