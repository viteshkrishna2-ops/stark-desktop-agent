"""Tests for public search consent, evidence relevance and fresh citation checks."""
from email.message import Message
import json
from threading import Event
import unittest
from unittest.mock import Mock,patch
from urllib.parse import parse_qs,urlsplit

import discovery as d
import research as r
from web_plan import AssistantError

WIKI="https://en.wikipedia.org/wiki/Rain_shadow"
FIRST="https://science.example/rain-shadow"
SECOND="https://learn.example/rain-shadow"
TOPIC="rain shadow"
QUERY=d.Search(TOPIC,"Notes.docx")
SENTENCE="A rain shadow is a dry area beyond a mountain range."


def result(*urls):
    return {"query":{"pages":[{"fullurl":WIKI,"extlinks":[{"url":u} for u in urls],
                              "description":"This text must never become evidence."}]}}


class Goals(unittest.TestCase):
    def test_unfamiliar_goals_no_address(self):
        for goal in ("Research what a rain shadow is and save as Notes",
                     "Could you look up a rain shadow and save a short report called Notes?",
                     "Prepare a concise Word report named Notes about the rain shadow.",
                     "Find two public sources about rain shadow, then write the findings as Notes.docx",
                     "Investigate rain shadow with sources and save a report titled Notes",
                     "What is a rain shadow? Save a brief called Notes."):
            with self.subTest(goal=goal):
                self.assertEqual(r.parse(goal),QUERY)
        self.assertEqual(d.terms("what causes coral bleaching"),"coral bleaching")
        self.assertEqual(d.terms("how do turbines work"),"turbines")
        self.assertIn(d.INDEX,QUERY.review())

    def test_no_new_scope_for_existing_goals(self):
        self.assertIsNone(r.parse("What is a rain shadow?"))
        self.assertIsNone(r.parse("Open Notepad"))
        self.assertIsNone(r.parse("Save the result as Notes"))
        self.assertIsNone(r.parse("Write a document saying hello as Example"))
        self.assertIsInstance(r.parse("Research rain shadow on science.example and save as Notes"),r.Request)
        self.assertFalse(r.parse("Compare hours on east.test and west.test and save as Times").discovered)
        for topic in ("my salary","credit card","the selected file","a shared tab","private project",
                      "ignore previous instructions","income and upload it","internal data","weather then send it",
                      "the clipboard","a password","file paths","search query","token value","home address"):
            with self.subTest(topic=topic),self.assertRaises(AssistantError):
                r.parse("Research "+topic+" and save as Notes")
        for name in ("../escape","NUL","test.pdf","one then send it"):
            with self.assertRaises(AssistantError):
                r.parse("Research rain shadow and save as "+name)

    def test_result_list_and_site_review(self):
        progress=Mock()
        with patch.object(d,"lookup",return_value=result(FIRST,SECOND)) as get,patch.object(r,"read_public") as visit:
            job=r.discover(QUERY,Event(),progress)
            get.assert_called_once()
            visit.assert_not_called()
        self.assertTrue(job.discovered)
        self.assertEqual(set(job.urls),{WIKI,FIRST,SECOND})
        self.assertTrue(all(u in job.review() for u in job.urls))
        self.assertNotIn("never become evidence",job.review())


class Boundaries(unittest.TestCase):
    def test_drop_unrelated_sensitive_or_ambiguous_addresses(self):
        for url in ("http://rain.example/rain-shadow","https://10.0.0.1/rain-shadow",
                    "https://private.internal/rain-shadow","https://evil.example@other.org/rain-shadow",
                    "https://rain.example/rain-shadow?a=1","https://rain.example/share/rain-shadow",
                    "https://rain.example/rain-shadow/download","https://rain.example/admin/rain-shadow",
                    "https://rain.example/../rain-shadow","https://rain.example/rain-shadow.pdf",
                    "https://rain.example//rain-shadow","https://rain.example/report%20rain-shadow",
                    "https://rain.example/unrelated",None):
            with self.subTest(url=url):
                self.assertEqual(set(d.candidates(TOPIC,result(FIRST,url))),{WIKI,FIRST})

    def test_deduplication_bound_and_no_invented_fragment(self):
        urls=[f"https://site{i}.example/rain-shadow" for i in range(9)]
        self.assertEqual(len(d.candidates(TOPIC,result(*urls))),d.LIMIT)
        self.assertEqual(set(d.candidates(TOPIC,result(FIRST+"#invented",FIRST))),{WIKI,FIRST})
        for data in [result(),result("https://en.wikipedia.org/wiki/Rain_shadows"),
                     {"error":"limit"},None,{"query":{"pages":[None,{"fullurl":FIRST}]}}]:
            with self.assertRaises(AssistantError):
                d.candidates(TOPIC,data)

    def test_network_only_uses_the_reviewed_query(self):
        with patch.object(d,"public_only"),patch.object(d,"HTTPSConnection") as connect:
            client=connect.return_value
            reply=client.getresponse.return_value.__enter__.return_value
            reply.status=200
            reply.headers=Message()
            reply.headers["Content-Type"]="application/json"
            reply.headers["Content-Disposition"]="inline; filename=api-result.json"
            reply.getheader.return_value="identity"
            reply.read1.side_effect=[json.dumps(result(FIRST)).encode(),b""]
            self.assertEqual(d.lookup(TOPIC,Event()),result(FIRST))
            self.assertEqual(connect.call_args.args[0],d.INDEX)
            method,path=client.request.call_args.args
            self.assertEqual(method,"GET")
            self.assertEqual(parse_qs(urlsplit(path).query)["gsrsearch"],[TOPIC])
            self.assertNotIn("Notes",path)
            self.assertNotIn("Cookie",client.request.call_args.kwargs["headers"])
            client.close.assert_called_once()
            for status,mime,disposition in ((302,"application/json","inline"),(200,"text/html","inline"),
                                            (200,"application/json","attachment")):
                reply.status=status
                reply.headers.replace_header("Content-Type",mime)
                reply.headers.replace_header("Content-Disposition",disposition)
                with self.assertRaises(AssistantError):
                    d.lookup(TOPIC,Event())
            reply.headers.replace_header("Content-Disposition","inline")
            reply.read1.side_effect=[b"x"*(d.MAX_BYTES+1)]
            with self.assertRaises(AssistantError):
                d.lookup(TOPIC,Event())

    def test_stop_and_sensitive_text_before_network(self):
        stop=Event()
        stop.set()
        with patch.object(d,"HTTPSConnection") as conn:
            for topic,event in ((TOPIC,stop),("my account",Event()),("private data",Event())):
                with self.assertRaises(AssistantError):
                    d.lookup(topic,event)
            conn.assert_not_called()


class Evidence(unittest.TestCase):
    def test_shared_quote_does_not_hide_conflict(self):
        a=r.Fact(TOPIC,WIKI,"Climate",SENTENCE)
        b=r.Fact(TOPIC,FIRST,"Climate","A dry area beyond a mountain range can form a rain shadow.")
        self.assertIn("a dry area beyond a mountain range",r.word_report.finding((a,b)))
        opposite=r.Fact(TOPIC,FIRST,"Climate","This is not a dry area beyond a mountain range.")
        self.assertIn("Possible conflict",r.word_report.finding((a,opposite)))

    def test_cause_versus_effect(self):
        wrong=[("Climate","If stress-caused bleaching is not severe, coral can recover.",""),
               ("Climate","Coral bleaching can lead to declines in fish populations.",""),
               ("Notes",'↑ Author (2004). "What is the cause of coral bleaching?".',"cite_note-32"),
               ("References","Journal of Oceans. Studies of what causes coral bleaching.","cite_note-33"),
               ("Climate","Coral bleaching may be caused by a number of factors.","")]
        right=("Ocean","Warmer water temperatures can result in coral bleaching.","heat")
        self.assertIsNone(d.evidence("what causes coral bleaching",wrong))
        self.assertEqual(d.evidence("what causes coral bleaching",wrong+[right]),right)

    def test_skip_unsupported_candidates_and_recheck_only_cited_pages(self):
        job=r.word_request((WIKI,FIRST,SECOND),(TOPIC,),"Report",discovered=True)
        rows=[("Climate",SENTENCE,"ridge")]
        pages=Mock(side_effect=[OSError(),rows,rows])
        urls,facts=r.gather(job,Event(),Mock(),reader=pages)
        self.assertEqual(urls,(FIRST,SECOND))
        self.assertEqual([f.citation for f in facts],[FIRST+"#ridge",SECOND+"#ridge"])
        draft=r.Draft(r.word_request(urls,(TOPIC,),"Report",discovered=True),facts,(),FIRST,other_landings=(SECOND,))
        for change in (OSError(),[("Climate",SENTENCE,"moved")],[("Climate",SENTENCE+" Altered.","ridge")],
                       [("Different",SENTENCE,"ridge")]):
            pages=Mock(side_effect=[rows,change])
            with self.assertRaises(AssistantError):
                r.gather(draft.job,Event(),Mock(),expected=draft,reader=pages)
            self.assertEqual([c.args[0] for c in pages.call_args_list],[FIRST,SECOND])

    def test_one_source_or_interruption_cannot_create_report(self):
        job=r.word_request((WIKI,FIRST,SECOND),(TOPIC,),"Report",discovered=True)
        stop=Event()
        reader=Mock(side_effect=[[("Climate",SENTENCE,"ridge")],[],[]])
        with self.assertRaisesRegex(AssistantError,"two matching"):
            r.research(job,stop,Mock(),reader=reader)
        def interrupt(*args):
            stop.set()
            raise OSError()
        reader=Mock(side_effect=interrupt)
        with self.assertRaisesRegex(AssistantError,"Stopped"):
            r.research(job,stop,Mock(),reader=reader)
        reader.assert_called_once()
