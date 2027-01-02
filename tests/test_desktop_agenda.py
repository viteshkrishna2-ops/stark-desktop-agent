from threading import Event
from unittest import TestCase
from unittest.mock import Mock, patch
from dataclasses import replace
import json

from tests.test_task_run import Document
from tests.test_calculator_controls import Fake
from desktop_agenda import Review, AssistantError, ollama
from agenda_adapter import DesktopAdapter

GOAL = 'Put "Workshop" in a fresh Notepad, work out 12 times 3 in Calculator and return to Notepad'
ORDER = ["launch notepad","write blank notepad [Workshop]","launch calculator",
         "calculate calculator [12 times 3]","focus notepad"]


class Workspace(Document):
    def __init__(self):
        super().__init__()
        self.lost = False
        self.mode = "normal"

    def same_window(self,target):
        return not self.lost

    def state(self,target):
        return self.mode

    def change(self,target,verb,timer):
        self.actions.append(verb)
        if verb=="focus":
            self.active = target.handle
        if verb=="maximize":
            self.mode = "maximized"


class DesktopAgendaTests(TestCase):
    def setUp(self):
        self.d = Workspace()
        self.stop = Event()
        self.adapter = DesktopAdapter(self.d,lambda app:lambda t:t.title==app,
                                      lambda target,timer:Fake(target))

    def plan(self,goal=GOAL,order=ORDER):
        return Review(goal,self.adapter,self.stop,lambda g,c:[c.index(x) for x in order])

    @patch("desktop_agenda._select",return_value=[0,1])
    def test_atomic_note(self,select):
        labels = ["launch notepad","maximize notepad","write blank notepad [Meeting]"]
        self.assertEqual(ollama("note",labels),[0,2,1])
        self.assertEqual(select.call_args.args[1],["launch notepad then write blank notepad [Meeting]",
                                                  "maximize notepad"])

    def test_cross_app(self):
        p = self.plan()
        self.assertFalse(self.d.actions)
        progress = Mock()
        r = p.run(p.preview,True,progress)
        self.assertEqual(r.verified[-2:],("Verified Calculator result 36","focus notepad"))
        self.assertEqual(self.d.doc.text,"Workshop")
        self.assertEqual(self.d.foreground(),10)
        self.assertEqual(progress.call_count,5)
        self.assertEqual(len(r.verified),5)

    def test_unrequested_window_operation(self):
        with self.assertRaises(AssistantError):
            Review("Open Calculator",self.adapter,self.stop,lambda *_:[0,1])
        self.assertFalse(self.d.actions)

    def test_missing_helper(self):
        self.adapter.calculator = None
        with self.assertRaises(AssistantError):
            self.plan()
        self.assertFalse(self.d.actions)

    def test_focus_loss(self):
        p = self.plan()
        def interrupt(n,*_):
            if n==1:
                self.d.active = 71
        self.assertEqual(len(p.run(p.preview,True,interrupt).verified),1)
        self.assertEqual(self.d.actions,["notepad"])

    def test_window(self):
        p = self.plan("Give Character Map the whole screen",["launch character map","maximize character map"])
        self.assertEqual(len(p.run(p.preview,True,Mock()).verified),2)

    def test_unknown_missing_repeated_and_wrong_order(self):
        for indices in ([99],[False],[0,0],[-1],[1,0],[],[0],{"shell":"cmd"},[0]*9):
            with self.assertRaises(AssistantError):
                Review(GOAL,self.adapter,self.stop,lambda *_:indices)
        self.assertFalse(self.d.actions)

    def test_scope(self):
        model = Mock()
        for goal in ["Email my Notepad text","Run powershell with Calculator",
                     "Open Calculator and buy tickets",'Calculator "extra input"',
                     "delete Notepad","open unknown","open Calculator and submit",
                     'Notepad "password"','open https://example.org/ in Notepad']:
            with self.assertRaises(AssistantError):
                Review(goal,self.adapter,self.stop,model)
        model.assert_not_called()

    def test_denial_or_substitution(self):
        p = self.plan()
        self.assertEqual(p.run(p.preview,False,Mock()).status,"declined")
        with self.assertRaises(AssistantError):
            p.run(p.preview,True,Mock())
        p = self.plan()
        self.assertEqual(p.run(replace(p.preview),True,Mock()).status,"declined")
        self.assertFalse(self.d.actions)

    def test_reused_window(self):
        self.adapter.witness = lambda app:lambda target:False
        p = self.plan()
        self.assertFalse(p.run(p.preview,True,Mock()).verified)
        self.assertEqual(self.d.actions,["notepad"])

    def test_changed_proof(self):
        p = self.plan()
        self.d.resolve = lambda app:(app,12)
        self.assertFalse(p.run(p.preview,True,Mock()).verified)
        self.assertFalse(self.d.actions)

    def test_shifted_identity(self):
        p = self.plan()
        def drift(n,*_):
            self.d.lost = n>0
        self.assertEqual(len(p.run(p.preview,True,drift).verified),1)
        self.assertEqual(self.d.actions,["notepad"])

    def test_stop(self):
        p = self.plan()
        def cancel(n,*_):
            if n==2:
                self.stop.set()
        self.assertEqual(len(p.run(p.preview,True,cancel).verified),2)
        self.assertNotIn("calculator",self.d.actions)

    def test_partial_no_retry(self):
        self.d.fault = "partial"
        p = self.plan()
        self.assertEqual(len(p.run(p.preview,True,Mock()).verified),1)
        self.assertEqual(self.d.doc.text,"Worksho")
        with self.assertRaises(AssistantError):
            p.run(p.preview,True,Mock())
        self.assertEqual(len(self.d.actions),2)

    def test_missing_postcondition(self):
        self.d.change = Mock()
        p = self.plan("Maximize Calculator",["launch calculator","maximize calculator"])
        self.assertEqual(len(p.run(p.preview,True,Mock()).verified),1)

    @patch("desktop_agenda.check_model", return_value=100)
    @patch("desktop_agenda.http.client.HTTPConnection")
    def test_local_transport(self,connection,check):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps({"done":True,"message":{"content":"[0]"}}).encode()
        self.assertEqual(ollama("Open Calculator",["launch calculator"]),[0])
        check.assert_called_once()
        body = json.loads(connection.return_value.request.call_args.args[2])
        self.assertEqual(body["options"]["num_ctx"], 2048)
        connection.assert_called_once_with("127.0.0.1",11434,timeout=30)
        response.read.return_value = b'{"done":true,"message":{"content":"[0]","tool_calls":[1]}}'
        with self.assertRaises(AssistantError):
            ollama("Open Calculator",["launch calculator"])
