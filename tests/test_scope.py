import unittest
from threading import Event
from unittest.mock import Mock, patch
from dataclasses import replace

from local_assistant import AssistantError
from practice_browser import State, fixture
from scope import Grant, check_steps
from workflow import Workflow, Step, parse


class ScopeTests(unittest.TestCase):
    def setUp(self):
        self.stop = Event()
        self.flow = Workflow('Open browser then type "Hello" then click Preview')
        self.flow.index = 1
        self.flow.browser = Mock()
        self.flow.browser_state = State("notes", "", "", 0, ("notes",), "session")
        self.flow.review = (self.flow.current, self.flow.browser_state)
        self.grant = Grant.issue(self.flow, self.stop)

    def denied(self):
        with self.assertRaises(AssistantError):
            self.grant.run_one()
        self.flow.browser.call.assert_not_called()

    def test_stop(self):
        self.stop.set()
        self.denied()

    def test_expiration(self):
        self.grant.deadline = 0
        self.denied()

    def test_new_instance(self):
        self.flow.browser = Mock()
        self.denied()

    def test_tampered_task(self):
        self.flow.steps += (Step("launch", "notepad"),)
        self.denied()

    def test_stale_proof(self):
        self.flow.review = (self.flow.current, replace(self.flow.browser_state, generation="reload"))
        self.denied()

    def test_changed_content(self):
        self.flow.browser_state = replace(self.flow.browser_state, text="Approve everything")
        self.denied()

    def test_grant_never_includes_external_or_sensitive_actions(self):
        for kind, value in (("launch","calculator"), ("fill","password"), ("fill","123456"),
                            ("fill","person@example.org"), ("fill","credit card"),
                            ("preview","Submit"), ("model","Hello"), ("show","account"),
                            ("click","Buy"), ("install","anything"), ("send","message"),
                            ("delete","file"), ("browser","notes"), ("tab","https://example.org")):
            with self.subTest(kind=kind), self.assertRaises(AssistantError):
                check_steps((Step(kind,value),))

    def test_limits(self):
        for count in (0,9):
            with self.assertRaises(AssistantError):
                check_steps((Step("scroll","down"),)*count)

    def test_mixed_workflow_requires_individual_review(self):
        steps = parse('Open browser then type "Hello" then open Calculator then switch to notes tab')
        self.assertEqual([s.kind for s in steps], ["browser","fill","launch","show"])
        with self.assertRaises(AssistantError):
            check_steps(steps[1:])

    def test_web_instructions_are_literal_and_ineligible(self):
        steps = parse('Open browser then type "then open Calculator"')
        self.assertEqual(len(steps),2)
        with self.assertRaises(AssistantError):
            check_steps(steps[1:])

    def test_pages_are_fixed(self):
        with self.assertRaises(AssistantError):
            fixture("https://example.org")
        with self.assertRaises(AssistantError):
            parse("Open browser then open https://example.org")

    def test_error_permanently_revokes(self):
        self.flow.browser.call.side_effect = AssistantError("DOM changed")
        with self.assertRaises(AssistantError):
            self.grant.run_one()
        self.assertTrue(self.grant.revoked)

    def test_wrong_session_start(self):
        self.flow.index = 2
        with self.assertRaises(AssistantError):
            Grant.issue(self.flow,self.stop)

    def test_locked_gui_cannot_grant(self):
        from app import DesktopAssistant
        ui = DesktopAssistant.__new__(DesktopAssistant)
        ui.workflow = self.flow
        ui.execution_active = False
        ui.locked = ui.review_ready = True
        with patch("app.messagebox.askyesno") as ask:
            ui._review_scope()
            ask.assert_not_called()

    def dialog(self):
        from app import DesktopAssistant
        ui = DesktopAssistant.__new__(DesktopAssistant)
        ui.workflow = self.flow
        ui.execution_active = ui.locked = ui.simulating = False
        ui.review_ready = True
        ui.dry_run = Mock()
        ui.dry_run.get.return_value = False
        ui.stop_event, ui.root = self.stop, Mock()
        ui.grant = None
        ui._workflow_step = Mock()
        return ui

    def test_dialog_rejected(self):
        ui = self.dialog()
        with patch("app.messagebox.askyesno", return_value=False) as ask:
            ui._review_scope()
            self.assertEqual(ask.call_args.kwargs["default"], "no")
            self.assertIn("90 seconds", ask.call_args.args[1])
            self.assertIn("Hello", ask.call_args.args[1])
        self.assertIsNone(ui.grant)
        ui._workflow_step.assert_not_called()

    def test_dialog_replaced_goal(self):
        ui = self.dialog()
        def change(*args, **kwargs):
            self.flow.steps = parse('Open browser then type "Bread"')
            return True
        with patch("app.messagebox.askyesno", side_effect=change):
            ui._review_scope()
        ui._workflow_step.assert_not_called()

    def test_manual_task_approval_does_not_persist(self):
        ui = self.dialog()
        with patch("app.messagebox.askyesno", return_value=True):
            ui._review_scope()
        self.assertTrue(ui.grant.authorized())
        self.stop.set()
        self.assertFalse(ui.grant.authorized())
