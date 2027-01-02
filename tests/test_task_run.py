from dataclasses import replace
from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock,patch

from tests.test_workflow import Fake
from tests.test_window_tasks import FakeWindows
from task_run import AssistantError, eligible, run_task, spoken
from unified import Launcher,Plan,plan
from overlay_keys import attach,dispatch
from queue import Queue


class ShortcutChecks(TestCase):
    def test_hide_requires_registered_summon(self):
        for active in [(), ("stop",), ("summon",), ("summon","stop")]:
            with self.subTest(active=active):
                app = Mock(closed=False)
                app.on_hotkeys_ready = lambda keys: Launcher.on_hotkeys_ready(app,keys)
                keys = SimpleNamespace(events=Queue(),errors={"summon":1409,"stop":1409})
                keys.events.put(("ready",active))
                attach(app,keys)
                hint = app.quick_bar.placeholder.configure.call_args.kwargs["text"]
                self.assertEqual("K unavailable" in hint,"stop" not in active)
                self.assertEqual("J unavailable" in hint,"summon" not in active)
                Launcher.dismiss_quick_bar(app)
                app.stop.assert_called_once()
                if "summon" in active:
                    app.root.withdraw.assert_called_once()
                else:
                    app.root.withdraw.assert_not_called()
                    app.set_settings.assert_called_once_with(True)


class Document(Fake):
    document = "Stark-blank-synthetic.txt"

    def wait_for(self,app,stop):
        target = super().wait_for(app,stop)
        return replace(target,document=self.document) if app=="notepad" else target

    def same_window(self,target):
        return self.foreground()==target.handle


class TaskChecks(TestCase):
    def setUp(self):
        self.stop = Event()
        self.d = Document()
        self.task = Plan('Open Notepad and type "Stark test" then open Calculator')

    def test_one_review(self):
        log = []
        result = run_task(self.task,self.stop,log.append,self.d)
        self.assertEqual(self.d.doc.text,"Stark test")
        self.assertEqual(self.d.actions[-1],"calculator")
        self.assertTrue(self.d.disposable)
        self.assertIn("3/3",result)

    def test_cancel_during(self):
        def progress(text):
            if self.d.actions:
                self.stop.set()
        with self.assertRaises(AssistantError):
            run_task(self.task,self.stop,progress,self.d)
        self.assertEqual(self.d.actions,["notepad"])

    def test_modified_document(self):
        def progress(text):
            if self.d.actions:
                self.d.doc = replace(self.d.doc,text="other")
        with self.assertRaises(AssistantError):
            run_task(self.task,self.stop,progress,self.d)
        self.assertEqual(self.d.actions,["notepad"])

    def test_target_replaced(self):
        self.d.same_window = lambda _:False
        with self.assertRaises(AssistantError):
            run_task(self.task,self.stop,Mock(),self.d)
        self.assertEqual(self.d.actions,["notepad"])

    def test_unsupported(self):
        for task in ('Open Notepad then write "secret"','Switch to "Calculator"',
                     'Open Notepad and write "email"','Open browser','Open Notepad then open Notepad'):
            self.assertFalse(eligible(Plan(task)))
        self.assertFalse(eligible(Plan("Read",("https://example.org/",))))

    def test_spoken_boundaries(self):
        self.assertIsNone(spoken("Stark stop.",Plan))
        self.assertIsNone(spoken("Cancel",Plan))
        for text in ("Do not open Calculator","Open Calculator and delete files","He said open Calculator","Stark run open Calculator","Stark run open Notepad and type cancel confirm",
                     "Stark run open browser confirm","Stark run open Calculator confirm and submit",
                     "Stark run open Calculator then launch cmd confirm"):
            with self.subTest(text=text),self.assertRaises(AssistantError):
                spoken(text,Plan)
        self.assertEqual(spoken("Stark, run open Calculator, confirm.",Plan).task,"open calculator")

    def test_natural_launch(self):
        for phrase,expected in [("Open Calculator.","open calculator"),
                                ("Could you bring up Note Pad please?", "open notepad"),
                                ("Please launch the Character Map app","open character map")]:
            self.assertEqual(spoken(phrase,Plan).task,expected)

    def test_window_grant(self):
        d = FakeWindows()
        goal = "Launch Character Map then minimize it then restore it"
        run_task(plan(goal,self.stop),self.stop,Mock(),d)
        self.assertEqual(d.actual,["launch character map","minimize character map","restore character map"])

    def test_denied_planner(self):
        d = FakeWindows()
        task = plan("Open Character Map and Calculator",self.stop)
        with self.assertRaises(AssistantError):
            run_task(task,self.stop,Mock(),d,lambda *args:args[2][-1])
        self.assertFalse(d.actual)

    def test_fullscreen_summon(self):
        root = Mock()
        root.state.return_value = "iconic"
        launcher = SimpleNamespace(root=root,entry=Mock(),stop=Mock())
        dispatch(launcher,"summon")
        root.deiconify.assert_called_once()
        root.attributes.assert_called_once_with("-topmost",True)
        root.focus_force.assert_not_called()
        dispatch(launcher,"stop")
        launcher.stop.assert_called_once()

    def test_window_stop(self):
        ui = SimpleNamespace(stop=Event(),cancel=Mock())
        dispatch(SimpleNamespace(ui=ui),"stop")
        ui.cancel.assert_called_once()
