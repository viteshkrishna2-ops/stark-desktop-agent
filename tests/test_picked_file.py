from dataclasses import replace
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch, Mock

import document_read as docs
import new_note
import note_draft
import pdf_fixture
import word_fixture
from web_plan import AssistantError


class SelectionGrammar(unittest.TestCase):
    def test_requests_have_no_path(self):
        for text in ("Could you find the deadline in the file I choose?",
                     "Search for deadline in this PDF.", "Show me the deadline in the selected document.",
                     "When is the deadline in this file?", "Look for deadline in my file"):
            self.assertEqual(docs.parse_source(text,Event()),docs.Pick("deadline","",False))
        self.assertEqual(docs.parse_source("Give me a summary of this file and save it as notes dot text.",Event()),
                         docs.Pick("","notes.txt",False))
        self.assertEqual(docs.parse_source("Read the selected file using O C R.",Event()),
                         docs.Pick("","",True,True))

    def test_no_transcript_paths(self):
        for text in ("Read D:/outside.txt",r"Read \\server\share\whatever.pdf",r"Read ..\file.txt",
                     "Read this file and open Notepad","Do not summarize this file","Read this file:stream",
                     "Summarize this file except the first page"):
            self.assertIsNone(docs.parse_source(text,Event()))
        with self.assertRaises(AssistantError):
            docs.parse_source("Read this file then save as D:/outside.txt",Event())


@unittest.skipUnless(os.name=="nt","Windows handle checks")
class ChosenFile(unittest.TestCase):
    def setUp(self):
        base=Path(__file__).absolute().parents[1]/"build"
        base.mkdir(exist_ok=True)
        folder=TemporaryDirectory(dir=base)
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)
        self.notes=self.root/"notes"
        self.notes.mkdir()
        self.enterContext(patch.object(new_note,"ROOT",self.notes))
        self.file=self.root/"Meeting notes (v2.1).txt"
        self.file.write_bytes(b"Workshop\nVenue is Room B.\nDeadline Friday.")
        self.stop=Event()

    def read(self,job,**kwargs):
        return docs.read(job,self.stop,lambda _:None,**kwargs)

    def test_no_implicit_outside_access(self):
        with self.assertRaises(AssistantError):
            docs.inspect(self.file,self.stop)
        with patch.object(docs,"inspect",wraps=docs.inspect) as inspect:
            job=docs.Pick().bind(self.file,self.stop)
            inspect.assert_called_once_with(self.file,self.stop,picked=True)
        self.assertIn(str(self.file),job.review())
        self.assertIn("Preview 3",self.read(job).body)

    def test_no_aliases_and_special_paths(self):
        for path in (r"\\server\share\a.txt",r"\\?\C:\x.txt",r"C:\a\..\file.txt",r"C:\one.txt:x.txt",
                     r"C:\CON.md",r"C:\x.exe",r"C:\a.\brief.pdf",r"C:\bad "+ "\u202e"+".txt",
                     r"C:\password.txt",r"C:\a\LPT1.foo.txt",r"c:relative.txt",r"C:\conin$.md"):
            with self.subTest(path=path),self.assertRaises(AssistantError):
                docs.check_path(Path(path),True)

    def test_link_and_junction(self):
        import _winapi
        link=self.root/"linked.txt"
        os.link(self.file,link)
        with self.assertRaises(AssistantError):
            docs.Pick().bind(link,self.stop)
        (self.notes/"one.txt").write_text("Workshop")
        alias=self.root/"alias"
        _winapi.CreateJunction(str(self.notes),str(alias))
        try:
            with self.assertRaises(AssistantError):
                docs.Pick().bind(alias/"one.txt",self.stop)
        finally:
            alias.rmdir()

    def test_followup_does_not_switch_folders(self):
        (self.notes/self.file.name).write_text("Venue is Room A.")
        job=docs.Pick().bind(self.file,self.stop)
        for goal in ("Now find venue in it", "What about the venue?", "Search for venue"):
            follow=docs.parse_source(goal,self.stop,job)
            self.assertEqual(follow.path,self.file)
            self.assertTrue(follow.picked)
            evidence=self.read(follow)
            self.assertIn("L2: Venue is Room B.",evidence.body)
        copy=docs.copy_of(new_note.prepare("New.txt",evidence.body),evidence)
        self.assertIn("Saved and verified",docs.save_copy(copy,self.stop))
        self.assertEqual((self.notes/"New.txt").read_bytes(),evidence.body.encode())
        self.assertNotIn(str(self.root),evidence.body)
        self.assertIn("Nothing overwritten",docs.save_copy(copy,self.stop))

    def test_change_before_run_followup_copy_and_notepad(self):
        job=docs.Pick().bind(self.file,self.stop)
        proof=self.read(job)
        draft=note_draft.parse_draft("Put that in Notepad.",None,proof)
        copy=docs.copy_of(new_note.prepare("Result.txt",proof.body),proof)
        self.file.write_bytes(b"Changed")
        desktop=Mock()
        for action in (lambda:self.read(job),lambda:docs.parse_source("Read it",self.stop,job),
                       lambda:docs.save_copy(copy,self.stop),
                       lambda:note_draft.run(draft,self.stop,Mock(),desktop,Mock())):
            with self.assertRaises(AssistantError):
                action()
        desktop.launch.assert_not_called()
        self.assertFalse(copy.path.exists())

    def test_safe_long_excerpt(self):
        self.file.write_text("x"*410+"deadline"+"y"*200)
        job=docs.Pick("deadline","",False).bind(self.file,self.stop)
        self.assertIn("L1[346-515]: "+"x"*65+"deadline",self.read(job).body)

    def test_word_and_stop(self):
        path=self.root/"Workshop (2).docx"
        path.write_bytes(word_fixture.sample())
        job=docs.Pick("deadline","",False).bind(path,self.stop)
        self.assertIn("P4: Deadline is Friday.",self.read(job).body)
        self.stop.set()
        with self.assertRaises(AssistantError):
            self.read(job)

    def test_reuse_only_checked_pdf(self):
        path=self.root/"Workshop.pdf"
        path.write_bytes(pdf_fixture.sample())
        job=docs.Pick().bind(path,self.stop)
        result=self.read(job)
        follow=docs.parse_source("Find deadline in it",self.stop,job)
        with patch("pdf_reader.extract",return_value=["Deadline Friday."]) as extract:
            self.assertIn("p2 L1",self.read(follow,previous=result).body)
            extract.assert_not_called()
            for old in (replace(result,digest=b"changed"),replace(result,expires=0),
                        replace(result,source=replace(job,ocr=True)),
                        replace(result,source=replace(job,path=self.notes/path.name))):
                self.assertIn("p1 L1",self.read(follow,previous=old).body)
            self.assertEqual(extract.call_count,4)
        path.write_bytes(b"changed")
        with self.assertRaises(AssistantError):
            self.read(follow,previous=result)
