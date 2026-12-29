from threading import Event
import unittest
from unittest.mock import Mock

from command_language import arithmetic, direct_launch, spoken_draft
from dialogue import Dialogue
from task_run import eligible, spoken
from unified import Plan, plan
from web_plan import AssistantError


class CommandTests(unittest.TestCase):
    def test_local_arithmetic(self):
        planner=Mock()
        for goal, expected in (
            ("Stark, could you subtract five from twenty?",("20","-","5")),
            ("Could you please multiply twelve by 7?",("12","*","7")),
            ("What's twenty-three times four?",("23","*","4")),
            ("How much is one hundred and fifty six minus nineteen?",("156","-","19")),
            ("Open the calculator and add one hundred and ten to seven.",("110","+","7")),
            ("Please add twenty and one hundred and one",("20","+","101")),
            ("Calculate 12 - 5",("12","-","5")),
            ("What is 22 × 9?",("22","*","9")),
            ("Use Calculator to compute 11+2.",("11","+","2")),
            ("Calculator, 9 x 18.",("9","*","18")),
            ("What’s 5 plus twenty in the calculator?",("5","+","20")),
        ):
            with self.subTest(goal=goal):
                self.assertEqual(arithmetic(goal),expected)
                self.assertEqual(plan(goal,Event(),planner=planner).calculation,expected)
                self.assertTrue(eligible(spoken(goal,Plan)))
        planner.assert_not_called()

    def test_no_partial_actions(self):
        for goal in ("Please don't open calculator","He said open Notepad","What is twenty-five?",
                     "Multiply 2 and 3","Add two to three then send","What is 0 plus 7?",
                     "What is 25.4 times 3?", "Calculate 005 + 3", "Calculate 1000 + 3",
                     "What is two three plus 8", "Add 3 and 5 and 7", "Open Notepad\nthen type hi",
                     "Read this file","Could you put that in Notepad?", "Open Paint for me",
                     "Could you open calculator or notepad?", "What is twelve divided by 2?"):
            with self.subTest(goal=goal), self.assertRaises(AssistantError):
                spoken(goal,Plan)

    def test_launch_and_stop(self):
        self.assertEqual(direct_launch("Hey Stark, can you pull up Note Pad for me?"),"open notepad")
        self.assertIsNone(spoken("Stark, please stop.",Plan))
        self.assertEqual(spoken("Open up the Character Map app please.",Plan).task,"open character map")
        steps=plan("Open Character Map then minimize it then restore it?",Event()).windows
        self.assertEqual([s.verb for s in steps],["launch","minimize","restore"])

    def test_follow_up(self):
        context=Dialogue("Can you add two and twelve?")
        self.assertEqual(arithmetic(context.resolve("What about thirty-two minus 8?")),("32","-","8"))

    def test_draft_needs_manual_review(self):
        for text in ("Open Notepad and type Workshop starts Friday.", "Write Workshop starts Friday in Note Pad.",
                     "Could you make a note in Notepad saying Workshop starts Friday?"):
            with self.subTest(text=text):
                with self.assertRaises(AssistantError):
                    spoken(text,Plan)
                draft=spoken_draft(text)
                self.assertEqual(draft,'Open Notepad and type "Workshop starts Friday"')
                self.assertTrue(eligible(plan(draft,Event())))
        for text in ("Open Notepad and type hello then launch Calculator", "Write Hello",
                     "Write Hello in Notepad and save", "Do not open notepad and type yes"):
            self.assertIsNone(spoken_draft(text))
