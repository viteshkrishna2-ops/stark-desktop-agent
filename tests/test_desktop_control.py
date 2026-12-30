"""No real windows, controls or user input."""
from dataclasses import replace
import threading
import unittest
from unittest.mock import patch

import desktop_control as dc
from dialogue import Dialogue
from web_plan import AssistantError


class ControlTests(unittest.TestCase):
    def test_spoken_scope(self):
        names,steps=dc.parse("Hey Stark, could you please in Character Map check Advanced view, "
                             "then verify Search for. Then in System Information select Display under Components.")
        self.assertEqual(names,("Character Map","System Information"))
        self.assertEqual(steps,(dc.Step(0,"check","Advanced view"),dc.Step(0,"verify","Search for"),
                                dc.Step(1,"select","Display",branch="Components")))

    def test_reuse_window_and_targeted_text(self):
        names,steps=dc.parse('In "Sales - June", enter "Week 1" into Filter then in Other, choose Overview '
                             'then in "Sales - June", type "North" into Region on the Reports tab')
        self.assertEqual(names,("Sales - June","Other"))
        self.assertEqual(steps,(dc.Step(0,"fill","Filter","Week 1"),dc.Step(1,"select","Overview"),
                                dc.Step(0,"type","Region","North",tab="Reports")))

    def test_scope_only(self):
        for text in ("open notepad","Review this file","Research solar eclipses and write a report",
                     "What did you find?", "Select Reports", "In Python find documentation"):
            self.assertIsNone(dc.parse(text))

    def test_navigation_must_prove_a_new_state(self):
        names,steps=dc.parse('In Viewer, press Next then look for Contents')
        self.assertEqual([s.verb for s in steps],["click","verify"])
        for clause in ["click next","click Confirm then verify Done","click Next then in Two, verify Details",
                       "click Next then select Reports","press Store then verify Receipt"]:
            with self.subTest(clause=clause),self.assertRaises(AssistantError):
                dc.parse("In Viewer, "+clause)

    def test_refuse_sensitive_instructions(self):
        for clause in ['type "hello" into Password','check send','choose Payment','verify token',
                       'select Display under accounts','check Advanced view on the Privacy tab',
                       'type "123456" into Filter','type "hello" into message','check Admin',
                       'check Include totals then click Delete','check Items and check Details',
                       'check totals if available','check "Reports then select Other"','click Submit',
                       'type "two\nlines" into Filter','press Enter','click Next then verify Purchase',
                       'type "anything" into command','choose Download','check allow updates']:
            with self.subTest(clause=clause),self.assertRaises(AssistantError):
                dc.parse("In Viewer, "+clause)
        self.assertRaises(AssistantError,dc.parse,'In "Payment options", select Region')

    def test_limits(self):
        for goal in ["In A, check Flag"+" then check Flag"*10,
                     " then ".join("In "+s+", check Flag" for s in "ABCD")]:
            self.assertRaises(AssistantError,dc.parse,goal)
        self.assertEqual(len(dc.parse("In A, check Flag"+" then check Flag"*9)[1]),10)

    def test_excluded_apps(self):
        for exe in ["Chrome.exe","msedge.exe","pwsh.exe","WindowsTerminal.exe","OUTLOOK.EXE","cmd.exe"]:
            self.assertTrue(dc.BLOCKED.fullmatch(exe),exe)

    def test_review_identity(self):
        target=dc.Target(9,78,230,"Example.exe","Viewer")
        with patch.object(dc,"resolve",return_value=target),patch.object(dc.Path,"is_file",return_value=True):
            task=dc.plan('In Viewer, type "North" into Region on the Reports tab')
            for key in ("Viewer","PID 78","North","Region","Reports","OCR","Stop"):
                self.assertIn(key,task.review())
            self.assertRaises(AssistantError,dc.plan,"In Viewer, check Flag then in VIEWER, select Team")

    def test_reject_changed_plan_input_or_owner_before_start(self):
        target=dc.Target(9,78,230,"Example.exe","Viewer")
        task=dc.Task("In Viewer, check Flag",(target,),(dc.Step(0,"check","Flag"),))
        stop=threading.Event()
        for fresh,owner,stamp in ((replace(task,windows=(replace(target,birth=231),)),1,2),
                                 (replace(task,steps=(dc.Step(0,"check","Other"),)),1,2),
                                 (task,3,2),(task,1,3)):
            with patch.object(dc,"plan",return_value=fresh),patch.object(dc,"foreground",return_value=owner), \
                    patch.object(dc,"last_input",return_value=stamp),patch.object(dc.subprocess,"Popen") as spawn:
                self.assertRaises(AssistantError,dc.run,task,1,2,stop,None)
                spawn.assert_not_called()
        stop.set()
        with patch.object(dc,"plan") as plan:
            self.assertRaises(AssistantError,dc.run,task,1,2,stop,None)
            plan.assert_not_called()

    def test_verified_result_only(self):
        dialogue=Dialogue()
        dialogue.finished("1/3 verified. Paused. Check the app.")
        self.assertEqual(dialogue.result,"")
        result="2/2 verified in 1 window. changed, visible."
        dialogue.finished(result)
        self.assertEqual(dialogue.resolve("What was the result?"),result)
