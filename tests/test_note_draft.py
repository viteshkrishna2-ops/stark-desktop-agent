from dataclasses import replace
from threading import Event
import unittest
from unittest.mock import Mock

from editor import Editor
from navigation import Target
from new_note import prepare,parse_note
from note_draft import parse_draft,run,AssistantError
from task_run import spoken
from unified import Plan


class DraftTests(unittest.TestCase):
    def setUp(self):
        self.note=prepare("plan.txt","Workshop")
        self.task='Append "Room B" to my last note in Notepad'
        self.job=parse_draft(self.task,self.note)
        self.stop=Event()
        self.d=Mock(document="Stark-blank-demo.txt")
        self.d.wait_for.return_value=Target("notepad",11,23,"Notepad",self.d.document)
        self.d.foreground.return_value=11
        self.d.same_window.return_value=True
        self.d.read.return_value=Editor(12,"",0,0)
        self.control=Mock()
        def edit(desktop,target,before,text,timer):
            desktop.read.return_value=before.after({"type":"text","text":text})
        self.control.insert.side_effect=edit

    def perform(self,progress=lambda msg:None):
        return run(self.job,self.stop,progress,self.d,self.control)

    def test_readback_and_save(self):
        result=self.perform()
        self.assertEqual(result,"Workshop\nRoom B")
        self.assertEqual(self.control.verify.call_count,3)
        self.assertEqual(parse_note("Save that as new.txt","Verified Notepad draft:\n"+result).body,result)

    def test_no_unreviewed_voice_or_unknown_source(self):
        with self.assertRaises(AssistantError):
            spoken(self.task,Plan)
        with self.assertRaises(AssistantError):
            parse_draft(self.task,None)
        self.assertIsNone(parse_draft("Append hi to a personal file",self.note))
        with self.assertRaises(AssistantError):
            parse_draft(self.task.replace("Room B","password"),self.note)

    def test_drift_before_copy(self):
        self.d.read.return_value=Editor(12,"unrelated",0,0)
        with self.assertRaises(AssistantError):
            self.perform()
        self.control.insert.assert_not_called()

    def test_foreground_loss(self):
        self.d.foreground.return_value=22
        with self.assertRaises(AssistantError):
            self.perform()
        self.control.insert.assert_not_called()

    def test_stop_before_launch(self):
        self.stop.set()
        with self.assertRaises(AssistantError):
            self.perform()
        self.d.launch.assert_not_called()

    def test_partial_stop(self):
        def progress(msg):
            if msg.startswith("Appending"):
                self.stop.set()
        with self.assertRaises(AssistantError):
            self.perform(progress)
        self.assertEqual(self.control.insert.call_count,1)
        self.assertEqual(self.d.read.return_value.text,"Workshop")

    def test_selection_or_handle_drift(self):
        def progress(msg):
            if msg.startswith("Appending"):
                self.d.read.return_value=replace(self.d.read.return_value,start=0)
        with self.assertRaises(AssistantError):
            self.perform(progress)
        self.assertEqual(self.control.insert.call_count,1)

    def test_uia_refusal_no_replay(self):
        self.control.verify.side_effect=[None,AssistantError("Unexpected control")]
        with self.assertRaises(AssistantError):
            self.perform()
        self.assertEqual(self.control.insert.call_count,1)
