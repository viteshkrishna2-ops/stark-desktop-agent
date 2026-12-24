"""Hidden GUI smoke test against offline fixtures with synthetic confirmations and choices."""
from threading import Event
from time import monotonic,sleep
from unittest.mock import patch
import tkinter as tk
from web_app import Window
from web_plan import AssistantError
from web_session import Session,ScrollGrant
from benchmark_web import ROOT,PAGES


def test_ui():
    class Demo(Session):
        def __init__(self,*args,**kwargs):
            assert kwargs["fixtures"] is PAGES and not kwargs["online"]
            super().__init__(*args,headless=True,**kwargs)

        def plan(self):
            def scripted(goal,view,options,history,stop,port):
                kind=["expand","navigate","fill","done"][len(history)]
                return next(item for item in options if item.kind==kind)
            return super().plan(scripted)

    root=tk.Tk()
    root.withdraw()
    ui=Window(root)
    def wait():
        deadline=monotonic()+30
        while ui.busy and monotonic()<deadline:
            root.update()
            sleep(.02)
        assert not ui.busy,ui.status.get()
    try:
        with patch("web_app.Session",Demo),patch("web_app.messagebox.askyesno",side_effect=[False,True]):
            ui.begin.invoke()
            assert ui.session is None
            ui.dry.set(False)
            ui.begin.invoke()
            wait()
            for kind in ("expand","navigate","fill"):
                assert ui.proposal and ui.proposal.kind==kind,ui.preview.get()
                end=monotonic()+1.5
                while ui.approve.instate(["disabled"]) and monotonic()<end:
                    root.update()
                    sleep(.02)
                ui.approve.invoke()
                wait()
            assert ui.proposal.kind=="done" and len(ui.session.history)==3
            print("Hidden Tk: declined request, three separate approvals and Stop passed")
    finally:
        ui.close()


def test_guards():
    for name in ("bad","journal"):
        session=Session("Read this", (ROOT+name,),Event(), PAGES,headless=True)
        try:
            session.start()
            if name=="bad":
                try:
                    session.plan(lambda *_: (_ for _ in ()).throw(AssertionError("unexpected inference")))
                except AssistantError as exc:
                    assert "Suspicious" in str(exc)
                    print("Blocked untrusted page before inference")
                else:
                    raise AssertionError("untrusted page accepted")
            else:
                session.plan(lambda g,v,c,*_:next(x for x in c if x.kind=="down"))
                grant=ScrollGrant(session)
                grant.run()
                assert len(session.history)==3 and grant.left==0
                print("Three-scroll cap passed")
        finally:
            session.close()


if __name__=="__main__":
    test_ui()
    test_guards()
