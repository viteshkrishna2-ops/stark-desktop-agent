"""Opt-in, reviewed research through the launcher. Writes only temporary reports."""
from pathlib import Path
from contextlib import closing
import sys
import tempfile
from threading import Event
from time import monotonic
from unittest.mock import patch

from check_comparison import run
from check_research import approve, close, finish, setup, wait
from check_voice_browser import Stream, synthesize
import discovery
import new_note
import research as r
from web_session import Session, StaticProcess

SPOKEN="Research what a solar eclipse is and save a short report called Eclipse notes."
QUESTION="Find public sources about what causes coral bleaching and write a brief called Reef stress."
LOCAL="Investigate what a rain shadow is and save as Weather notes"
ARTICLE="https://en.wikipedia.org/wiki/Rain_shadow"
OTHER="https://weather.example/rain-shadow"
SPARE="https://museum.example/rain-shadow"


def plan(app,text):
    app.goal.set(text)
    app.begin()
    assert isinstance(app.pending,discovery.Search),app.status.get()


def offline():
    payload={"query":{"pages":[{"fullurl":ARTICLE,"extlinks":[{"url":OTHER},{"url":SPARE}]}]}}
    with tempfile.TemporaryDirectory() as folder,patch.object(new_note,"ROOT",Path(folder)/"Notes"), \
            patch.object(discovery,"lookup",return_value=payload) as lookup,patch.object(r,"read_public") as read:
        root,app=setup("")
        try:
            plan(app,LOCAL)
            assert not lookup.called and not read.called
            app.goal.set("Different request")
            assert not app.pending
            plan(app,LOCAL)
            app.note_deadline=0
            app.start_run()
            assert not app.pending and not lookup.called
            entered=Event()
            def interrupt(topic,stop):
                entered.set()
                stop.wait(8)
                return payload
            lookup.side_effect=interrupt
            plan(app,LOCAL)
            app.run_button.invoke()
            wait(root,entered.is_set,10)
            app.stop()
            finish(root,app)
            assert not app.pending and not read.called
            lookup.side_effect=None
            plan(app,LOCAL)
            approve(root,app)
            assert app.pending.discovered and not read.called
            assert all(url in app.report_preview.get("1.0","end-1c") for url in app.pending.urls)
            scope=app.pending.urls
            def page(url,stop,**options):
                if url==ARTICLE:
                    raise OSError("unavailable")
                return [("Climate","A rain shadow is a dry area beyond a mountain range.","ridge")]
            read.side_effect=page
            approve(root,app)
            assert isinstance(app.pending,r.Draft),app.status.get()
            assert app.pending.job.urls==scope[1:] and not app.pending.note.path.exists()
            read.side_effect=lambda url,stop,**kw:[("Climate",page(url,stop)[0][1],"moved")]
            approve(root,app)
            assert "changed" in app.status.get() and not app.report
            assert [call.args[0] for call in read.call_args_list]==[*scope,scope[1]]
            assert not new_note.ROOT.exists()
            print("Search edit, expiry, Stop, separate site review, approved fallback and changed anchor passed.",flush=True)
        finally:
            close(root,app)


def isolation():
    """Repeat a single origin so leaking even same-site cookies would be visible."""
    with closing(StaticProcess()) as process:
        for i in range(2):
            fixture={OTHER:"<main><p>Rain shadow evidence for isolation checks.</p></main>"}
            with closing(Session("Read evidence",(OTHER,),Event(),fixtures=fixture,
                                 headless=True,process=process)) as session:
                view=session.start()
                assert not session.context.cookies() and view.pages==(OTHER,)
                assert len(process.browser.contexts)==1
                if not i:
                    browser=process.browser
                    session.context.add_cookies([{"name":"fixture","value":"one","url":OTHER}])
                    assert len(session.context.cookies())==1
                else:
                    assert browser is process.browser
            assert not browser.contexts
    assert not browser.is_connected()
    print("One process, separate contexts, no cookies carried over, browser closed.",flush=True)


def public():
    with tempfile.TemporaryDirectory() as folder,patch.object(new_note,"ROOT",Path(folder)/"Notes"):
        root,app=setup("")
        try:
            audio=Path(folder)/"voice.wav"
            synthesize(audio,SPOKEN)
            with patch("sounddevice.InputStream",side_effect=lambda **kw:Stream(audio)), \
                    patch("tkinter.messagebox.askyesno",return_value=True):
                app.voice_run.invoke()
                wait(root,lambda:app.pending or (not app.finish and not app.worker.is_alive() and app.goal.get()),45)
                print("Recognized",app.goal.get(),flush=True)
                wait(root,lambda:app.pending,6)
            for i,topic in enumerate(("solar eclipse","coral bleaching")):
                if i:
                    plan(app,QUESTION)
                assert isinstance(app.pending,discovery.Search),app.status.get()
                assert discovery.terms(app.pending.topic).casefold()==topic
                start=monotonic()
                approve(root,app)
                assert isinstance(app.pending,r.Request) and app.pending.discovered,app.status.get()
                sites=app.pending.urls
                print("Proposed",sites,flush=True)
                path,text=run(root,app)
                draft=app.report.draft
                assert path.exists() and len(draft.job.urls)==2 and set(draft.job.urls)<=set(sites)
                assert len(draft.facts)==len(draft.note.urls)==2
                for f in draft.facts:
                    assert f.citation in text and f.text in text
                    assert discovery.roots(topic)<=discovery.roots(f.text)
                    if i:
                        assert discovery.causal_score(discovery.roots(topic),f.text)
                        assert not f.anchor.startswith("cite") and "?" not in f.text
                        assert any(x in f.text.casefold() for x in ("warm","water","temperature","algae","heat","stress"))
                    else:
                        assert "moon" in f.text.casefold() and "sun" in f.text.casefold()
                    print("Confirmed",f.citation,ascii(f.text),flush=True)
                print("Index to verified readback and questions",round(monotonic()-start,1),"s",flush=True)
        finally:
            close(root,app)


if __name__=="__main__":
    offline()
    isolation()
    if sys.argv[1:]==["--public"]:
        public()
