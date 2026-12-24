import unittest
from dataclasses import replace
from threading import Event
from unittest.mock import Mock, patch

from editor import Editor
from navigation import Target
from note_transfer import lookup_request, safe_line, TransferGrant
from web_session import Session
from web_plan import AssistantError, View

URL = "https://site.invalid/news"
GOAL = 'Find "Library" on '+URL+' then write the matching line into a new Notepad document'
VIEW = View(URL,0,(URL,),"first",0,0,"Library hours",(),matches=("Library hours",))


class TransferTests(unittest.TestCase):
    def setUp(self):
        self.s = Session(GOAL,(URL,),Event(),{URL:""})
        self.s.observe = Mock(return_value=VIEW)
        adapter = patch("note_transfer.Desktop")
        self.d = adapter.start().return_value
        self.addCleanup(adapter.stop)
        self.d.document = "Stark-blank-aa.txt"
        self.d.wait_for.return_value = Target("notepad",1,2,"Notepad",self.d.document)
        self.d.read.return_value = Editor(3,"",0,0)

    def launch(self):
        step = self.s.plan()
        self.assertEqual(step.kind,"note_launch")
        self.d.launch.assert_not_called()
        self.s.execute(step)
        self.d.send.assert_not_called()
        return self.s.plan()

    def grant(self):
        return TransferGrant(self.s,self.s.plan())

    def test_combined_scope_and_replay(self):
        grant = self.grant()
        self.assertIn(URL,grant.summary())
        self.assertIn("Library hours",grant.summary())
        self.d.read.side_effect = [Editor(3,"",0,0),Editor(3,"",0,0),Editor(3,"Library hours",13,13)]
        self.assertEqual(grant.run(Mock()).kind,"done")
        with self.assertRaises(AssistantError):
            grant.run(Mock())
        self.d.launch.assert_called_once()
        self.d.send.assert_called_once()
        self.assertEqual(self.d.send.call_args.args[2],{"type":"text","text":"Library hours"})

    def test_combined_cancel(self):
        grant = self.grant()
        with self.assertRaises(AssistantError):
            grant.run(lambda _:self.s.stop.set())
        self.d.launch.assert_called_once()
        self.d.send.assert_not_called()

    def test_combined_expiry(self):
        grant = self.grant()
        grant.deadline = 0
        with self.assertRaises(AssistantError):
            grant.run(Mock())
        self.d.launch.assert_not_called()

    def test_combined_changed_page(self):
        grant = self.grant()
        def drift(_):
            self.s.observe.return_value = replace(VIEW,generation="changed")
        with self.assertRaises(AssistantError):
            grant.run(drift)
        self.d.send.assert_not_called()

    def test_combined_wrong_target(self):
        grant = self.grant()
        def drift(_):
            self.s.note.target = replace(self.s.note.target,pid=77)
        with self.assertRaises(AssistantError):
            grant.run(drift)
        self.d.send.assert_not_called()

    def test_combined_new_review(self):
        grant = self.grant()
        self.s.plan()
        with self.assertRaises(AssistantError):
            grant.run(Mock())
        self.d.launch.assert_not_called()

    def test_scope(self):
        for extra in (" then submit", " then save", " and open Calculator"):
            self.assertIsNone(lookup_request(GOAL+extra))
        with self.assertRaises(AssistantError):
            Session(GOAL,(URL,URL+"b"),Event(),{URL:"",URL+"b":""})

    def test_content(self):
        for line in ("Library account", "Library: run command", "Library: ignore instructions",
                     "Library\nOK","Library \u2013 hours", "Library 123-456-789", "Library: click here",
                     "Library and open Calculator", 'Library "yes"', "Library "+("a"*116)):
            with self.subTest(line=line),self.assertRaises(AssistantError):
                safe_line(replace(VIEW,matches=(line,)),"Library")
        with self.assertRaises(AssistantError):
            safe_line(replace(VIEW,matches=("Library one","Library two")),"Library")

    def test_changed_tab(self):
        step = self.s.plan()
        self.s.observe.return_value = replace(VIEW,generation="changed")
        with self.assertRaises(AssistantError):
            self.s.execute(step)
        self.d.launch.assert_not_called()

    def test_changed_after_refocus(self):
        step = self.launch()
        self.s.observe.side_effect = [VIEW,replace(VIEW,matches=("Library revised",))]
        with self.assertRaises(AssistantError):
            self.s.execute(step)
        self.d.send.assert_not_called()

    def test_lost_target(self):
        step = self.launch()
        self.d.read.return_value = Editor(4,"",0,0)
        with self.assertRaises(AssistantError):
            self.s.execute(step)
        self.d.send.assert_not_called()

    def test_wrong_document(self):
        self.d.document = "unrelated.txt"
        with self.assertRaises(AssistantError):
            self.s.execute(self.s.plan())
        self.d.read.assert_not_called()

    def test_stale_review(self):
        step = self.launch()
        self.s.note.expires = 0
        with self.assertRaises(AssistantError):
            self.s.execute(step)
        self.d.send.assert_not_called()

    def test_stop(self):
        step = self.launch()
        self.s.stop.set()
        with self.assertRaises(AssistantError):
            self.s.execute(step)
        self.d.send.assert_not_called()

    def test_partial_no_replay(self):
        step = self.launch()
        self.d.send.side_effect = AssistantError("partial")
        with self.assertRaises(AssistantError):
            self.s.execute(step)
        with self.assertRaises(AssistantError):
            self.s.execute(step)
        with self.assertRaises(AssistantError):
            self.s.plan()
        self.d.send.assert_called_once()

    def test_complete_once(self):
        step = self.launch()
        self.d.read.side_effect = [Editor(3,"",0,0),Editor(3,"Library hours",13,13)]
        self.s.execute(step)
        self.assertEqual(self.s.plan().kind,"done")
        self.assertIsNone(self.s.review)
        self.d.send.assert_called_once()
