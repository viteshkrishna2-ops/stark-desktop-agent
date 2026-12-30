"""Opt-in Windows research checks with fresh local documents and real isolated Edge."""
import sys
from pathlib import Path
import tempfile
from threading import Event
from time import monotonic
import tkinter as tk
from unittest.mock import patch

from browser_live import Edge
from check_unified import wait
from unified import Launcher
from web_plan import AssistantError
import new_note
import research

HOME="https://museum.invalid/"
FIRST=HOME+"exhibits/"
SECOND=HOME+"tours/"
SITE={HOME:'<main><a href="/exhibits/">Exhibits</a><a href="/tours/">Tours</a></main>',
      FIRST:"<main><h1>Exhibits</h1><p>Exhibits open at ten on weekdays.</p></main>",
      SECOND:"<main><h1>Tours</h1><p>Tours start at noon on Saturdays.</p></main>"}
MUSEUM="Research exhibits and tours on museum.invalid and save the findings with sources as Museum visit"
SPOKEN="Using Python documentation glossary, look up iterator and iterable and save the findings as Study notes."
LOOPS=("Research how the break statement works and what the continue statement does on "
       "https://docs.python.org/3/tutorial/controlflow.html and save the findings as Loop notes")


def setup(text):
    root=tk.Tk()
    root.withdraw()
    app=Launcher(root)
    if text:
        app.goal.set(text)
        app.begin()
        assert isinstance(app.pending,research.Request),app.status.get()
    return root,app


def finish(root,app):
    wait(root,lambda:app.closed or (not (getattr(app,"worker",None) and app.worker.is_alive()) and
         app.events.empty() and app.entry.cget("state")=="normal"),100)
    assert not app.closed,"Test launcher closed during the operation"


def close(root,app):
    app.close()


def ask(root,app,text):
    app.goal.set(text)
    app.begin()
    finish(root,app)
    assert not app.pending,app.status.get()
    return app.report_preview.get("1.0","end-1c") if app.report_box.winfo_manager() else app.status.get()


def approve(root,app):
    assert app.pending,app.status.get()
    app.run_button.invoke()
    finish(root,app)


def verify(root,app):
    assert isinstance(app.pending,research.Draft),app.status.get()
    draft=app.pending
    assert not draft.note.path.exists()
    assert app.report_preview.get("1.0","end-1c")==draft.note.body
    approve(root,app)
    assert app.report and app.report.draft==draft,app.status.get()
    assert draft.note.path.read_bytes()==draft.note.body.encode("utf8")
    sources=ask(root,app,"Show me the sources")
    assert str(draft.note.path)==ask(root,app,"Where did you save it?")
    for fact in draft.facts:
        assert fact.citation in sources
        answer=ask(root,app,"What about "+fact.topic+"?")
        assert fact.text in answer and fact.citation in answer,answer
    assert ask(root,app,"What did you find?")==draft.note.body
    assert "no verified answer" in ask(root,app,"What about something missing?").lower()
    return draft.note


def offline():
    pages=SITE.copy()
    def edge(url,stop,**options):
        return Edge(url,stop,fixtures=pages,**options)
    with tempfile.TemporaryDirectory() as folder,patch.object(new_note,"ROOT",Path(folder)/"Stark Notes"), \
            patch.object(research,"Edge",edge):
        root,app=setup(MUSEUM)
        try:
            approve(root,app)
            note=verify(root,app)
            assert FIRST in note.body and SECOND in note.body
            assert "ten on weekdays" in note.body and "noon on Saturdays" in note.body
            app.stop()
            app.goal.set("Show the sources")
            app.begin()
            assert isinstance(app.pending,research.Followup)
            approve(root,app)
            note.path.write_text("Edited by another app",encoding="utf8")
            app.goal.set("What about exhibits?")
            app.begin()
            approve(root,app)
            assert "changed" in app.status.get().lower()
            print("Two source pages, byte readback, citations, follow-ups and changed file passed",flush=True)
        finally:
            close(root,app)
        root,app=setup(MUSEUM.replace("Museum visit","Updated visit"))
        try:
            approve(root,app)
            assert isinstance(app.pending,research.Draft),app.status.get()
            path=app.pending.note.path
            pages[SECOND]=pages[SECOND].replace("noon","four")
            approve(root,app)
            assert "changed" in app.status.get() and not path.exists(),app.status.get()
            pages.update(SITE)
            app.goal.set(MUSEUM.replace("Museum visit","Race"))
            app.begin()
            approve(root,app)
            dest=app.pending.note.path
            dest.write_text("Other app",encoding="utf8")
            approve(root,app)
            assert dest.read_text()=="Other app" and not app.report
            assert "exists" in app.status.get(),app.status.get()
            print("Changed website and file created after review both refused",flush=True)
        finally:
            close(root,app)
        root,app=setup(MUSEUM.replace("Museum visit","Cancelled"))
        try:
            app.run_button.invoke()
            app.stop()
            finish(root,app)
            assert not app.pending and not app.report
            app.begin()
            approve(root,app)
            assert isinstance(app.pending,research.Draft),app.status.get()
            path=app.pending.note.path
            app.run_button.invoke()
            app.stop()
            finish(root,app)
            assert not app.pending and not path.exists()
            print("Stop during collection and during source recheck prevented the save",flush=True)
        finally:
            close(root,app)


def live(voice=False):
    from check_voice_browser import Stream,synthesize
    with tempfile.TemporaryDirectory() as folder,patch.object(new_note,"ROOT",Path(folder)/"Stark Notes"):
        root,app=setup("" if voice else LOOPS)
        start=monotonic()
        try:
            if voice:
                audio=Path(folder)/"example.wav"
                synthesize(audio,SPOKEN)
                with patch("sounddevice.InputStream",side_effect=lambda **kw:Stream(audio)), \
                        patch("tkinter.messagebox.askyesno",return_value=True):
                    app.voice_run.invoke()
                    wait(root,lambda:app.pending is not None or
                         (not app.finish and not app.worker.is_alive() and app.goal.get()),45)
                    print("Recognized",app.goal.get(),flush=True)
                    wait(root,lambda:app.pending is not None,4)
                assert isinstance(app.pending,research.Request) and app.pending.url=="https://docs.python.org/3/"
                assert app.pending.link.lower()=="glossary" and not app.pending.show
            approve(root,app)
            note=verify(root,app)
            if voice:
                assert "#term-iterator" in note.body and "#term-iterable" in note.body
                assert "stream of data" in note.body and "members one at a time" in note.body
                synthesize(audio,"What about the iterator?")
                with patch("sounddevice.InputStream",side_effect=lambda **kw:Stream(audio)), \
                        patch("tkinter.messagebox.askyesno",return_value=True):
                    app.voice_run.invoke()
                    wait(root,lambda:app.pending or app.report_box.winfo_manager(),35)
                    if app.pending:
                        assert isinstance(app.pending,research.Followup) and app.pending.heard
                        assert app.pending.topic=="iterator" and not app.report_box.winfo_manager()
                        print("Explicitly confirmed proposed topic",app.pending.topic,flush=True)
                        approve(root,app)
                    assert "stream of data" in app.report_preview.get("1.0","end-1c")
                    print("Spoken follow-up verified",app.goal.get(),flush=True)
                synthesize(audio,"Show me the sources.")
                with patch("sounddevice.InputStream",side_effect=lambda **kw:Stream(audio)), \
                        patch("tkinter.messagebox.askyesno",return_value=True):
                    app.voice_run.invoke()
                    wait(root,lambda:app.report_box.winfo_manager(),35)
                    assert not app.pending and "#term-iterable" in app.report_preview.get("1.0","end-1c")
                    print("Spoken source recall verified",app.goal.get(),flush=True)
            else:
                assert "innermost enclosing" in note.body and "next iteration" in note.body
                assert "https://docs.python.org/3/tutorial/controlflow.html" in note.body
            print("Live verified report",note.name,len(note.body.encode()),"bytes",
                  round(monotonic()-start,3),"s including follow-ups",flush=True)
        finally:
            close(root,app)


if __name__=="__main__":
    offline()
    if sys.argv[1:]==["--public"]:
        live()
        live(voice=True)
