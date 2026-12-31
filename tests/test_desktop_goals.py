"""Outcome and voice routing without inspecting the user's desktop."""
import unittest
from unittest.mock import patch

import desktop_control as dc
from desktop_goals import Objective
from dialogue import Dialogue
from web_plan import AssistantError


class DesktopGoalTests(unittest.TestCase):
    def test_requests_describe_outcomes(self):
        for text in ("Show me the sound devices in Viewer", "Where can I see my sound devices in Viewer?",
                     "Hey Stark, could you take me to the sound devices in Viewer?",
                     "In Viewer, I'd like to see the sound devices.", "In Viewer show me my sound devices"):
            with self.subTest(text=text):
                self.assertEqual(dc.parse(text),(("Viewer",),(Objective(0,"show","sound devices"),)))

    def test_multiple_goals(self):
        self.assertEqual(dc.parse('In "My Tool", show me the report totals then hide report totals '
                                  'then get Character Map ready for a symbol search.'),
                         (("My Tool","Character Map"),(Objective(0,"show","report totals"),
                          Objective(0,"hide","report totals"),Objective(1,"search","Search"))))

    def test_filter_value_and_tab_are_separate(self):
        self.assertEqual(dc.parse('Prepare the filter with "North" on the Reports tab in Viewer'),
                         (("Viewer",),(Objective(0,"filter","Filter","North","Reports"),)))

    def test_no_silent_partial_goal(self):
        for text in ('Show me advanced view in Viewer then send it', 'Show me reports in Viewer then click Next',
                     'In Viewer, show me reports then show me totals then show me details then hide totals',
                     'In Viewer, show me reports and delete them', 'In Viewer, hide totals unless it is a draft',
                     'In Viewer, show me the password', 'Show me the checkout in Store',
                     'Show me the report in Browser', 'In Viewer, set filter to "login"',
                     'Show me the accounts in Viewer', 'Show me the report in Viewer then never hide totals'):
            with self.subTest(text=text),self.assertRaises(AssistantError):
                dc.parse(text)

    def test_no_implicit_window(self):
        for text in ('take me to storage','prepare a search','show me the result',
                     'Find community on python.org','Open Character Map','Research reports and save notes'):
            self.assertIsNone(dc.parse(text),text)

    def test_binding_does_not_invoke_accessibility(self):
        target=dc.Target(12,333,5,"Viewer.exe","Viewer")
        with patch.object(dc,"resolve",return_value=target),patch.object(dc.Path,"is_file",return_value=True), \
                patch.object(dc.subprocess,"Popen") as spawn:
            task=dc.plan("Show me my reports in Viewer")
            review=task.review()
            self.assertIn("Viewer.exe",review)
            self.assertIn("reports",review)
            self.assertIn("ten",review)
            self.assertIn("take over",review)
            self.assertNotIn("OCR",review)
            spawn.assert_not_called()

    def test_only_verified_goals_are_recalled(self):
        d=Dialogue()
        d.finished("1/2 goals verified in 2 windows. tab Reports.")
        self.assertFalse(d.result)
        route="1/1 goal verified in 1 window. expand Hardware / select Display."
        d.finished(route)
        self.assertEqual(d.resolve("What was the result?"),route)
