"""Local model plus simulated targets only. No microphone or desktop control."""
from threading import Event
from time import monotonic
from benchmark_web import local_model
from desktop_agenda import Review, ollama
from tests.test_desktop_agenda import Workspace
from agenda_adapter import DesktopAdapter, compound


def check():
    with local_model() as port:
        for goal in ('Put "Workshop" in Notepad and maximize it',
                     'Give me a maximized Notepad with "Field notes"'):
            assert compound(goal)
            d = Workspace()
            adapter = DesktopAdapter(d,lambda app:lambda t:True)
            start = monotonic()
            r = Review(goal,adapter,Event(),lambda g,c:ollama(g,c,port))
            print([x.label for x in r.preview.steps], round(monotonic()-start,2),flush=True)
            assert tuple(x.verb for x in r.preview.steps)==("launch","write blank","maximize")
            assert not d.actions
            outcome = r.run(r.preview,True,lambda *_:None)
            assert len(outcome.verified)==3 and d.doc.text==goal.split('"')[1] and d.mode=="maximized"


if __name__=="__main__":
    check()
