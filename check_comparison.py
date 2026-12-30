"""Opt-in launcher, isolated Edge and native Windows Word-file regression checks."""
from io import BytesIO
from pathlib import Path
import sys
import tempfile
from threading import Event
from time import monotonic
from unittest.mock import patch
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from browser_live import Edge
from check_research import approve, ask, close, finish, setup, wait
import new_note
import research as r
from word_reader import W, extract

FIRST="https://city.invalid/"
SECOND="https://guide.invalid/"
TASK="Compare what city.invalid and guide.invalid say about admission and save as Museum rates"
SPOKEN="Compare third party modules on Python overview and Python tutorial and save as Python modules."
DOMAINS=("Create a Word report called Example domains comparing documentation and service "
         "from https://www.iana.org/help/example-domains and https://example.com/")


def museum(price):
    return (f'<main><h1 id="entry">Admission</h1><p id="price"></p>'
            f'<script>document.querySelector("p").innerText="Adult admission costs {price} euros.";</script>'
            '<h2 id="tours">Tours</h2><p>Tours start at noon.</p></main>')


def inspect(draft):
    note=draft.note
    data=note.path.read_bytes()
    assert data==note.render()
    text=extract(data,lambda:None)
    with ZipFile(BytesIO(data)) as archive:
        doc=ET.fromstring(archive.read("word/document.xml"))
        tables=list(doc.iter(W+"tbl"))
        assert len(tables)==len(draft.job.topics)
        headings=[p for p in doc.iter(W+"pStyle") if p.get(W+"val")=="Heading1"]
        assert len(headings)==len(tables)+1
        links=[p.get(W+"anchor") for p in doc.iter(W+"hyperlink")]
        names=[p.get(W+"name") for p in doc.iter(W+"bookmarkStart")]
        assert set(links)==set(names) and len(names)==len(note.urls)
        for i,table in enumerate(tables):
            rows=table.findall(W+"tr")
            assert len(rows)==len(draft.job.urls)+1
            for j,row in enumerate(rows[1:]):
                fact=draft.facts[j*len(tables)+i]
                ref=row.find(".//"+W+"hyperlink").get(W+"anchor")
                assert note.urls[names.index(ref)]==fact.citation
                assert fact.citation in text and fact.text in text
                assert row.findall(W+"tc")[1].find(".//"+W+"t").text==fact.text
    return text


def run(root,app):
    assert isinstance(app.pending,r.Request),app.status.get()
    start=monotonic()
    approve(root,app)
    assert isinstance(app.pending,r.Draft),app.status.get()
    draft=app.pending
    assert not draft.note.path.exists()
    assert app.report_preview.get("1.0","end-1c")==draft.note.body
    approve(root,app)
    assert app.report and app.report.draft.note==draft.note,app.status.get()
    text=inspect(draft)
    assert ask(root,app,"What did you find?")==draft.note.body
    assert ask(root,app,"Where did you save it?")==str(draft.note.path)
    sources=ask(root,app,"Show me the sources")
    for topic in draft.job.topics:
        answer=ask(root,app,"What about "+topic+"?")
        for fact in draft.facts:
            if fact.topic==topic:
                assert fact.text in answer and fact.citation in answer and fact.citation in sources
    print("Verified",draft.note.name,len(draft.facts),"excerpts,",len(draft.note.urls),"references,",
          round(monotonic()-start,1),"s including rechecks and questions",flush=True)
    return draft.note.path,text


def begin(app,goal):
    app.goal.set(goal)
    app.begin()
    assert isinstance(app.pending,r.Request),app.status.get()


def offline():
    pages={FIRST:museum(12),SECOND:museum(15)}
    at_second=Event()
    def edge(url,stop,**options):
        if url==SECOND:
            at_second.set()
        return Edge(url,stop,fixtures=pages,**options)
    with tempfile.TemporaryDirectory() as folder,patch.object(new_note,"ROOT",Path(folder)/"Reports"), \
            patch.object(r,"Edge",edge):
        root,app=setup(TASK)
        try:
            original,text=run(root,app)
            assert "Possible conflict" in text and "12 euros" in text and "15 euros" in text
            assert FIRST+"#price" in text and SECOND+"#price" in text
            before=original.read_bytes()
            begin(app,"Include tours in the report and save the revision as Weekend visit")
            revision,updated=run(root,app)
            assert revision!=original and original.read_bytes()==before
            assert "same wording" in updated and FIRST+"#tours" in updated and "noon" not in text
            assert "Possible conflict" in ask(root,app,"Do the sources agree?")
            app.stop()
            app.goal.set("What about admission?")
            app.begin()
            assert isinstance(app.pending,r.Followup)
            approve(root,app)
            begin(app,"Keep only tours and save as Guided visits")
            approve(root,app)
            dest=app.pending.note.path
            revision.write_bytes(b"Updated externally")
            approve(root,app)
            assert not dest.exists() and "changed" in app.status.get(),app.status.get()
            print("Conflict, agreement, original preservation, changed revision base and revoked consent passed",flush=True)
            begin(app,TASK.replace("Museum rates","Moved citation"))
            approve(root,app)
            path=app.pending.note.path
            pages[SECOND]=museum(15).replace("price","renumbered")
            approve(root,app)
            assert "changed" in app.status.get() and not path.exists(),app.status.get()
            pages[SECOND]=museum(15)
            for saving in (False,True):
                begin(app,TASK.replace("Museum rates","Stopped report"))
                if saving:
                    approve(root,app)
                    assert isinstance(app.pending,r.Draft),app.status.get()
                at_second.clear()
                app.run_button.invoke()
                wait(root,at_second.is_set,30)
                app.stop()
                finish(root,app)
                assert not app.pending and not (new_note.ROOT/"Stopped report.docx").exists()
            assert original.read_bytes()==before
            print("Moved anchor refused. Stop on second host during research and recheck prevented writes.",flush=True)
        finally:
            close(root,app)


def speak(root,app,task,audio):
    from check_voice_browser import Stream,synthesize
    synthesize(audio,task)
    with patch("sounddevice.InputStream",side_effect=lambda **kw:Stream(audio)), \
            patch("tkinter.messagebox.askyesno",return_value=True):
        app.voice_run.invoke()
        wait(root,lambda:app.pending is not None or
             (not app.finish and not app.worker.is_alive() and app.goal.get()),45)
        print("Recognized",app.goal.get(),flush=True)
        wait(root,lambda:app.pending is not None,6)
        assert isinstance(app.pending,r.Request),app.status.get()


def public(folder):
    with patch.object(new_note,"ROOT",folder/"Reports"):
        root,app=setup("")
        try:
            audio=folder/"example.wav"
            speak(root,app,SPOKEN,audio)
            assert app.pending.urls==("https://www.python.org/about/","https://docs.python.org/3/tutorial/index.html")
            path,text=run(root,app)
            assert "Python Package Index" in text and "third party Python modules" in text
            assert "py-modindex" not in text
            before=path.read_bytes()
            speak(root,app,"Add standard library and save as Python libraries.",audio)
            assert app.pending.original is app.report
            copy,updated=run(root,app)
            assert path!=copy and before==path.read_bytes()
            assert updated.lower().count("standard library")>=3
            begin(app,DOMAINS)
            _,text=run(root,app)
            assert "documentation purposes" in text and "documentation examples" in text
            assert "https://www.iana.org/help/example-domains" in text and "https://example.com/" in text
        finally:
            close(root,app)


if __name__=="__main__":
    offline()
    if sys.argv[1:]==["--public"]:
        with tempfile.TemporaryDirectory() as folder:
            public(Path(folder))
