from threading import Event
import unittest
from unittest.mock import Mock, patch

from navigation import Target
from unified import plan
from window_tasks import AssistantError, Run, scope
from web_plan import Choice


class FakeWindows:
    def __init__(self):
        self.states = {}
        self.actual = []
        self.active = 0

    def resolve(self,app):
        return (app,1)

    def launch(self,app,proof,stop):
        assert proof==self.resolve(app) and not stop.is_set()
        self.active = 100+len(self.states)
        self.states[self.active] = "normal"
        self.actual.append("launch "+app)

    def wait_for(self,app,stop):
        return Target(app,self.active,self.active+100,"fake","blank" if app=="notepad" else "")

    def foreground(self):
        return self.active

    def state(self,target):
        return self.states[target.handle]

    def change(self,target,verb,stop):
        assert not stop.is_set()
        self.actual.append(verb+" "+target.title)
        if verb=="focus":
            self.active = target.handle
        else:
            self.states[target.handle] = {"maximize":"maximized","minimize":"minimized",
                                          "restore":"normal"}[verb]
        return self.state(target)


class WindowTests(unittest.TestCase):
    def setUp(self):
        self.stop = Event()
        self.d = FakeWindows()
        self.goal = "Open Character Map and Calculator then minimize Calculator then focus Character Map"
        self.choose = Mock(side_effect=lambda goal,view,options,*args:options[0])
        self.run_task = Run(self.goal,self.stop,self.d,self.choose)

    def test_unified_routing(self):
        proposal = plan(self.goal,self.stop)
        self.assertEqual(len(proposal.windows),4)
        self.assertIn("Character Map",proposal.summary())
        self.assertFalse(plan('Open Notepad and type "minimize Calculator"',self.stop).windows)

    def test_loop(self):
        run = self.run_task
        for i in range(4):
            run.plan()
            self.assertEqual(len(self.d.actual),i)
            run.approve()
            with self.assertRaises(AssistantError):
                run.approve()
        self.assertEqual(self.d.actual,["launch character map","launch calculator",
                                       "minimize calculator","focus character map"])
        self.assertIn("verified",run.plan())
        run = Run("Open Character Map and Calculator and Notepad",self.stop,FakeWindows(),self.choose)
        run.plan()
        run.approve()
        run.plan()
        self.assertTrue(any("normal" in args.args[1].visible for args in self.choose.call_args_list))

    def test_restore(self):
        run = Run("Launch Notepad then maximize it and restore it",self.stop,self.d,self.choose)
        for _ in range(3):
            run.plan()
            run.approve()
        self.assertEqual(self.d.states[100],"normal")

    def test_forbidden(self):
        for task in ("Open Character Map then delete files","Close Calculator and open Character Map",
                     "Open Calculator then focus Notepad","Open Character Map and launch cmd",
                     "Open Character Map then click OK","Open Calculator and minimize it twice"):
            with self.subTest(task=task),self.assertRaises(AssistantError):
                scope(task)

    def test_no_model_authority(self):
        self.choose.side_effect = lambda *_: Choice("window","Launch Shell",0)
        with self.assertRaises(AssistantError):
            self.run_task.plan()
        self.assertIsNone(self.run_task.review)
        self.assertFalse(self.d.actual)

    def test_stop(self):
        self.run_task.plan()
        self.stop.set()
        with self.assertRaises(AssistantError):
            self.run_task.approve()
        self.assertFalse(self.d.actual)

    def test_stale_recheck(self):
        run = self.run_task
        run.plan()
        run.approve()
        run.plan()
        self.d.states[100]="minimized"
        with self.assertRaises(AssistantError):
            run.approve()
        self.assertEqual(len(self.d.actual),1)
        self.assertIsNone(run.review)
        run.plan()
        self.assertEqual(run.review[0].app,"calculator")

    def test_order_authority(self):
        run = Run("Launch Calculator after Character Map then focus Calculator",self.stop,self.d,self.choose)
        for _ in range(3):
            run.plan()
            run.approve()
        self.choose.assert_not_called()
        self.assertEqual(self.d.actual,["launch character map","launch calculator","focus calculator"])

    def test_changed_during_plan(self):
        run = Run("Open Character Map and Calculator and Notepad",self.stop,self.d,self.choose)
        run.plan()
        run.approve()
        def disturb(goal,view,choices,*args):
            self.d.states[100]="minimized"
            return choices[0]
        self.choose.side_effect = disturb
        with self.assertRaises(AssistantError):
            run.plan()
        self.assertIsNone(run.review)

    def test_no_replay(self):
        run = self.run_task
        run.plan()
        with patch.object(self.d,"wait_for",side_effect=AssistantError("uncertain")):
            with self.assertRaises(AssistantError):
                run.approve()
        with self.assertRaises(AssistantError):
            run.plan()
        self.assertEqual(len(self.d.actual),1)

    def test_expiry(self):
        run = self.run_task
        run.plan()
        with patch("window_tasks.time.monotonic",return_value=run.review[-1]+1):
            with self.assertRaises(AssistantError):
                run.approve()
        self.assertFalse(self.d.actual)
