"""Comparison grammar, provenance, package structure and non-destructive revisions."""
from dataclasses import replace
from io import BytesIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import Mock, patch
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import new_note
import research as r
from web_plan import AssistantError
from word_reader import W, extract
from word_report import finding

GOAL="Compare admission on east.example and west.example and save as Museum"
URLS=("https://east.example/","https://west.example/")


class Commands(unittest.TestCase):
    def test_site_first_topic_first_and_spoken_forms(self):
        for text in (
            "Please compare admission between east.example and west.example and save as Museum",
            "Using east.example and west.example, cross-check admission and write a Word report named Museum",
            "Prepare a Word document titled Museum about admission from east.example and west.example",
            "Compare what east.example and west.example say about admission then save as Museum dot doc x",
            "Check admission on east.example and west.example and put it in a Word document called Museum",
            "Could you contrast east.example with west.example on admission, cite your sources and save it as Museum.docx?",
            "Compare admission across https://east.example/ and https://west.example/ then save as a Word report called Museum"):
            with self.subTest(text=text):
                job=r.parse(text)
                self.assertEqual(job.urls,URLS)
                self.assertEqual(job.name,"Museum.docx")
                self.assertEqual(job.topics,("admission",))
                self.assertTrue(all(url in job.review() for url in URLS))

    def test_multiple_hosts_preserve_url_case_and_topics(self):
        job=r.parse("Compare fees, hours and tours on a.test/Visit, b.test/Info.html and c.test and save as Visit")
        self.assertEqual(job.urls,("https://a.test/Visit","https://b.test/Info.html","https://c.test/"))
        self.assertEqual(job.topics,("fees","hours","tours"))
        self.assertIsNone(r.parse("Find highlights in Sample.docx"))
        self.assertIsNone(r.parse("Save this as a Word document called Notes"))

    def test_reject_unsafe_scope_and_partial_parses(self):
        for wrong in ("www.east.example","east.example/More","b.test and c.test and d.test",
                      "192.168.1.1","private.local","west.example?extra","west.example/#frag",
                      "west.example and pay now","west.example then send it","west.example and submit a form"):
            with self.subTest(wrong=wrong):
                try:
                    job=r.parse(GOAL.replace("west.example",wrong))
                except AssistantError:
                    continue
                self.assertIsNone(job)
        for name in ("NUL","../other","bad.txt","museum and upload it","folder/file.docx"):
            with self.assertRaises(AssistantError):
                r.parse(GOAL.replace("Museum",name))
        for topic in ("secret","password","admission and admission","a and b and c and d"):
            with self.assertRaises(AssistantError):
                r.parse(GOAL.replace("admission",topic))

    def test_comparison_requires_complete_evidence(self):
        self.assertFalse(r.complete("annual fee",("Home","This page lists the fee.","")))
        self.assertTrue(r.complete("annual fee",("Annual fee","The price is 12 euros.","")))
        self.assertTrue(r.complete("annual fee",("Home","The annual fee is 40 euros.","")))
        self.assertFalse(r.complete("modules",("Guide"," | modulefinder | Find modules used by a script.","")))


class Reports(unittest.TestCase):
    def setUp(self):
        self.job=r.parse(GOAL)
        self.facts=tuple(r.Fact("admission",url,"Admission",f"Adult admission costs {n} euros.","rates")
                         for n,url in enumerate(URLS,12))
        self.draft=r.Draft(self.job,self.facts,(str(new_note.ROOT),),URLS[0],other_landings=URLS[1:])
        self.saved=r.Saved(self.draft,(),0)

    def test_no_automatic_resolution_of_conflicts(self):
        self.assertIn("Possible conflict",finding(self.facts))
        self.assertIn("same wording",finding(self.facts[:1]*2))
        self.assertIn("Possible conflict",finding((self.facts[0],replace(self.facts[1],text="Admission is not available."))))
        self.assertIn("differ in wording",finding((self.facts[0],replace(self.facts[1],text="Adults pay 12 euros."))))
        self.assertIn("12, 13",finding(self.facts))
        qualifier=replace(self.facts[1],text="Admission is free only if accompanied by a member.")
        self.assertIn("west.example",finding((self.facts[0],qualifier)))

    def test_three_hosts_and_three_topics_with_shared_references(self):
        job=r.parse("Compare fees, hours and tours across east.example, west.example and north.example and save as Visits")
        facts=tuple(r.Fact(topic,url,topic,"See the timetable for "+topic+".")
                    for url in job.urls for topic in job.topics)
        draft=replace(self.draft,job=job,facts=facts,other_landings=job.others)
        note=draft.note
        note.verify(note.render(),lambda:None)
        self.assertEqual(note.urls,job.urls)
        self.assertEqual(len(note.sections),3)
        for _,_,rows in note.sections:
            self.assertEqual([row[1] for row in rows],[1,2,3])
        drop=r.followup("Remove hours and save as Short visit",replace(self.saved,draft=draft))
        self.assertEqual(drop.topics,("fees","tours"))
        self.assertEqual(drop.urls,job.urls)

    def test_word_file_internals(self):
        note=self.draft.note
        data=note.render()
        note.verify(data,lambda:None)
        text=extract(data,lambda:None)
        with ZipFile(BytesIO(data)) as zipfile:
            self.assertEqual(len(zipfile.namelist()),5)
            root=ET.fromstring(zipfile.read("word/document.xml"))
            self.assertEqual(len(list(root.iter(W+"tr"))),3)
            self.assertEqual(len(list(root.iter(W+"tblHeader"))),1)
            self.assertEqual([p.get(W+"anchor") for p in root.iter(W+"hyperlink")],["Source1","Source2"])
            self.assertEqual([p.get(W+"name") for p in root.iter(W+"bookmarkStart")],["Source1","Source2"])
            self.assertNotIn(b"External",zipfile.read("word/_rels/document.xml.rels"))
            self.assertNotIn(b"Users",zipfile.read("word/document.xml"))
        for i,fact in enumerate(self.facts,1):
            self.assertIn(fact.text,text)
            self.assertIn(f"[{i}] {fact.citation}",text)
        with self.assertRaises(AssistantError):
            note.verify(data+b"changed",lambda:None)

    def test_wrong_host_missing_or_invalid_reference(self):
        for facts in (self.facts[::-1],self.facts[:1],(replace(self.facts[0],anchor="x/y"),self.facts[1]),
                      (replace(self.facts[0],topic="hours"),self.facts[1])):
            with self.assertRaises(AssistantError):
                replace(self.draft,facts=facts).note

    def test_readback_and_followups(self):
        with patch.object(r.documents,"inspect",return_value=self.draft.note.render()) as read:
            answer=r.answer(r.followup("What about admission?",self.saved),Event())
            for fact in self.facts:
                self.assertIn(fact.text,answer)
                self.assertIn(fact.citation,answer)
            self.assertIn("Possible conflict",answer)
            with self.assertRaises(AssistantError):
                r.followup("Open it in Notepad",self.saved)
            read.return_value=b"edited"
            with self.assertRaises(AssistantError):
                r.answer(r.followup("Show sources",self.saved),Event())

    def test_revision_carries_only_original_scope(self):
        for command,topics in (("Add tours",("admission","tours")),("Keep only admission",("admission",)),
                               ("Refresh the comparison",("admission",))):
            proposal=r.followup(command+" and save as New report",self.saved)
            self.assertIs(proposal.original,self.saved)
            self.assertEqual(proposal.urls,self.job.urls)
            self.assertEqual(proposal.topics,topics)
            self.assertEqual(proposal.name,"New report.docx")
        for command in ("Remove admission and save as Empty","Add tours and save as MUSEUM.docx",
                        "Add tours from third.example and save as Other","Add admission and save as Again",
                        "Add tours and send it and save as Other","Keep only missing and save as Other"):
            with self.subTest(command=command),self.assertRaises(AssistantError):
                r.followup(command,self.saved)

    def test_interrupt_and_second_source_drift_fail_closed(self):
        stop=Event()
        def interrupt(*args,**kw):
            stop.set()
            return URLS[0],self.facts[:1]
        with patch.object(new_note,"_write_once") as write,patch.object(r,"collect",side_effect=interrupt) as collect:
            with self.assertRaises(AssistantError):
                r.create(self.draft,stop,Mock())
            self.assertEqual(collect.call_count,1)
            stop.clear()
            collect.side_effect=[(URLS[0],self.facts[:1]),(URLS[1],(replace(self.facts[1],anchor="other"),))]
            with self.assertRaises(AssistantError):
                r.create(self.draft,stop,Mock())
            write.assert_not_called()

    @unittest.skipUnless(os.name=="nt","Windows local file handles")
    def test_collision_original_lock_and_revision_copy(self):
        def read(job,*args,**kw):
            return job.url,(self.facts[URLS.index(job.url)],)
        scratch=Path(__file__).absolute().parents[1]/"build"
        scratch.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=scratch) as tmp,patch.object(new_note,"ROOT",Path(tmp)/"Reports"), \
                patch.object(r,"collect",side_effect=read):
            stop=Event()
            draft=r.research(self.job,stop,Mock())
            saved=r.create(draft,stop,Mock())
            original=draft.note.path.read_bytes()
            job=r.followup("Refresh it and save as Second",saved)
            another=r.research(job,stop,Mock())
            another.note.path.write_bytes(b"unrelated")
            with self.assertRaisesRegex(AssistantError,"exists"):
                r.create(another,stop,Mock())
            self.assertEqual(another.note.path.read_bytes(),b"unrelated")
            third=r.research(replace(job,name="Third.docx"),stop,Mock())
            copy=r.create(third,stop,Mock())
            self.assertEqual(copy.check(stop),third.note)
            self.assertIsNone(copy.draft.job.original)
            self.assertEqual(original,draft.note.path.read_bytes())
            draft.note.path.write_bytes(b"changed")
            with self.assertRaises(AssistantError):
                r.research(job,stop,Mock())
