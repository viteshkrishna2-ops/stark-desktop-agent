import unittest
from threading import Event
from unittest.mock import Mock, patch

from editor import Editor
from navigation import Desktop, Target, switch
from workflow import Workflow, parse
from local_assistant import AssistantError


class Fake:
    def __init__(self):
        self.doc = Editor(14, "", 0, 0)
        self.actions = []
        self.active = None
        self.target = Target("Calculator", 22, 44, "calc")
        self.fault = None

    def resolve(self, app):
        return (app, 77)

    def launch(self, app, proof, stop):
        self.actions.append(app)
        self.active = 10 if app == "notepad" else 22

    def wait_for(self, app, stop):
        return Target(app, self.active, 44, "editor")

    def read(self, window):
        if self.active != window.handle:
            raise AssistantError("lost focus")
        return self.doc

    def send(self, window, proof, action, stop):
        self.actions.append(action)
        if self.fault == "before":
            raise AssistantError("busy")
        insertion = action.get("text", "\n")
        value = self.doc.text + insertion
        if self.fault == "partial":
            value = value[:-1]
        self.doc = Editor(14, value, len(value), len(value))
        if self.fault:
            raise AssistantError("read failed")

    def refocus(self, window, stop):
        self.active = window.handle

    def find(self, title):
        return self.target

    def foreground(self):
        return self.active

    def focus(self, handle):
        self.actions.append("switch")
        self.active = handle
        return True


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.d = Fake()
        self.stop = Event()
        self.flow = Workflow('Open Notepad and type "Plan" then open Calculator')
        self.flow.prepare(self.d, self.stop)

    def approve(self):
        self.flow.approve(self.d, self.stop, False)

    def test_each_approval_does_one_thing(self):
        self.assertEqual(self.d.actions, [])
        self.approve()
        self.assertEqual(self.d.actions, ["notepad"])
        self.assertEqual(self.flow.current.value, "Plan")
        self.approve()
        self.assertEqual(self.d.doc.text, "Plan")
        self.assertEqual(len(self.d.actions), 2)
        self.approve()
        self.assertIsNone(self.flow.current)
        with self.assertRaises(AssistantError):
            self.approve()

    def test_literal_cannot_launch(self):
        steps = parse('Please launch Notepad then write "first then open Calculator"')
        self.assertEqual(len(steps), 2)
        self.assertEqual(steps[-1].value, "first then open Calculator")

    def test_invalid_entire_request(self):
        for task in ("open cmd", "launch notepad.exe /arg", "open Notepad then open powershell",
                     "start calculator and type hello", 'switch to "a\\b" then launch unknown',
                     "open Notepad and type " + "x"*501,
                     'open notepad and type "' + "a\n"*9 + '"'):
            with self.subTest(task=task), self.assertRaises(AssistantError):
                parse(task)

    def test_no_shell(self):
        with patch("subprocess.Popen") as run:
            with self.assertRaises(AssistantError):
                Desktop.__new__(Desktop).launch("anything", (), self.stop)
            run.assert_not_called()

    def test_dry_consumes_review(self):
        self.flow.approve(self.d, self.stop, True)
        with self.assertRaises(AssistantError):
            self.approve()
        self.assertFalse(self.d.actions)

    def test_cancel_after_launch(self):
        self.approve()
        self.stop.set()
        with self.assertRaises(AssistantError):
            self.approve()
        self.assertEqual(self.d.actions, ["notepad"])

    def test_changed_launcher(self):
        self.d.resolve = lambda app: (app, 78)
        with self.assertRaises(AssistantError):
            self.approve()
        self.assertFalse(self.d.actions)

    def test_ambiguous_launch_never_repeated(self):
        self.d.wait_for = Mock(side_effect=AssistantError("unknown outcome"))
        with self.assertRaises(AssistantError):
            self.approve()
        with self.assertRaises(AssistantError):
            self.flow.prepare(self.d, self.stop)
        self.assertEqual(self.d.actions, ["notepad"])

    def test_existing_text(self):
        self.d.doc = Editor(14, "old", 3, 3)
        with self.assertRaises(AssistantError):
            self.approve()
        self.assertIsNone(self.flow.review)
        self.assertEqual(self.d.actions, ["notepad"])

    def test_changed_caret_between_review_and_input(self):
        self.approve()
        self.d.doc = Editor(14, "x", 1, 1)
        with self.assertRaises(AssistantError):
            self.approve()
        self.assertEqual(self.d.actions, ["notepad"])

    def test_late_confirmation_no_duplicate(self):
        self.approve()
        self.d.fault = "after"
        with self.assertRaises(AssistantError):
            self.approve()
        self.flow.prepare(self.d, self.stop)
        self.assertEqual(self.flow.current.value, "calculator")
        self.assertEqual(len(self.d.actions), 2)

    def test_unchanged_requires_new_review(self):
        self.approve()
        self.d.fault = "before"
        with self.assertRaises(AssistantError):
            self.approve()
        self.flow.prepare(self.d, self.stop)
        self.assertEqual(self.flow.current.value, "Plan")
        self.assertEqual(self.d.doc.text, "")

    def test_partial_blocks_progress(self):
        self.approve()
        self.d.fault = "partial"
        with self.assertRaises(AssistantError):
            self.approve()
        with self.assertRaises(AssistantError):
            self.flow.prepare(self.d, self.stop)
        self.assertIsNone(self.flow.review)

    def test_stale_switch(self):
        old = self.d.target
        self.d.target = Target("Calculator", 22, 45, "calc")
        with self.assertRaises(AssistantError):
            switch(self.d, old, self.stop, False)
        self.assertFalse(self.d.actions)

    def test_switch_timeout(self):
        self.d.focus = lambda handle: True
        with self.assertRaises(AssistantError):
            switch(self.d, self.d.target, self.stop, False, timeout=0)

    def test_switch_dry_run(self):
        switch(self.d, self.d.target, self.stop, True)
        self.assertFalse(self.d.actions)

    def test_switch_stop(self):
        self.stop.set()
        with self.assertRaises(AssistantError):
            switch(self.d, self.d.target, self.stop, False)
        self.assertFalse(self.d.actions)

    def test_gui_requires_distinct_approvals(self):
        from app import DesktopAssistant
        from queue import Queue
        from unittest.mock import MagicMock
        ui = DesktopAssistant.__new__(DesktopAssistant)
        ui.workflow = self.flow
        ui.execution_active = ui.locked = ui.simulating = False
        ui.request_id, ui.stop_event = 5, self.stop
        ui.messages = Queue()
        for name in ("root", "approve_button", "reject_button", "proposal", "status",
                     "progress", "progress_text", "dry_run", "_append_log", "_set_busy"):
            setattr(ui, name, MagicMock())
        ui.dry_run.get.return_value = False
        ui._workflow_result((5, self.flow, False, False, ""))
        with patch("app.Desktop", return_value=self.d):
            for index in range(3):
                ui.approve_action()
                self.assertEqual(len(self.d.actions), index)
                ui.root.after.call_args.args[1]()
                ui.approve_action()
                kind, payload = ui.messages.get(timeout=2)
                self.assertEqual(kind, "workflow")
                ui._workflow_result(payload)
                self.assertEqual(len(self.d.actions), index+1)
        ui.proposal.set.assert_called_with("All steps verified.")

    def test_mocked_launch_only_fixed_argv(self):
        from pathlib import Path
        desktop = Desktop.__new__(Desktop)
        proof = (Path("system/notepad.exe"), 1, 2, 3)
        desktop.resolve = Mock(return_value=proof)
        with patch("subprocess.Popen") as run:
            desktop.launch("notepad", proof, self.stop)
            run.assert_called_once_with([str(proof[0])], shell=False, cwd=proof[0].parent)

    def test_disposable_document_guard(self):
        desktop = Desktop.__new__(Desktop)
        desktop.api = Mock()
        target = Target("notepad", 33, 44, "Notepad", "Stark-blank-test.txt")
        def title(value):
            def read(hwnd, buffer, count):
                buffer.value = value
            desktop.api.GetWindowTextW.side_effect = read
        title("Other - Notepad")
        self.assertFalse(desktop.matches_document(target))
        title("*Stark-blank-test.txt - Notepad")
        self.assertTrue(desktop.matches_document(target))
        title("Stark-blank-test.txt.bak - Notepad")
        self.assertFalse(desktop.matches_document(target))

    def test_disposable_switch_to_another_tab(self):
        from dataclasses import replace
        desktop = Desktop.__new__(Desktop)
        target = Target("notepad", 33, 44, "Notepad", "Stark-blank-test.txt")
        desktop.identify = Mock(return_value=replace(target, document=""))
        desktop.matches_document = Mock(return_value=False)
        desktop.focus = Mock()
        with self.assertRaises(AssistantError):
            desktop.refocus(target, self.stop)
        desktop.focus.assert_not_called()

    def test_changed_hosted_calculator_pid_blocks_switch(self):
        from dataclasses import replace
        old = Target("Calculator", 22, 44, "ApplicationFrameWindow", hosted_pid=123)
        self.d.target = replace(old, hosted_pid=456)
        with self.assertRaises(AssistantError):
            switch(self.d, old, self.stop, False)
        self.assertFalse(self.d.actions)

    def test_host_requires_verified_calculator_child(self):
        from ctypes import create_unicode_buffer
        desktop = Desktop.__new__(Desktop)
        desktop.api = Mock()
        desktop.api.EnumChildWindows.side_effect = lambda hwnd, callback, _: callback(101, 0)
        def set_name(hwnd, name, size):
            name.value = "Windows.UI.Core.CoreWindow"
        desktop.api.GetClassNameW.side_effect = set_name
        desktop.identify = Mock(return_value=None)
        self.assertIsNone(desktop._calculator_child(11))
        desktop.identify.return_value = Target("calculator", 101, 102, "Windows.UI.Core.CoreWindow")
        self.assertEqual(desktop._calculator_child(11), 102)
