from unittest import TestCase
from dialogue import Dialogue
from local_assistant import AssistantError

class DialogueTests(TestCase):
    def test_retry_calc(self):
        d=Dialogue()
        d.set_goal("open calculator and calculate 2 into 2")
        d.started()
        self.assertEqual(d.resolve("retry it"),d.goal)
        self.assertEqual(d.resolve("now 3 into 4"),"calculate 3 into 4")
        self.assertEqual(d.resolve("what about 3 plus 6"),"calculate 3 plus 6")

    def test_missing_previous(self):
        with self.assertRaises(AssistantError):
            Dialogue().resolve("retry it")

    def test_no_duplicate_action(self):
        d=Dialogue("Open Notepad and type hello", attempted=True)
        with self.assertRaises(AssistantError):
            d.resolve("try again")

    def test_result_only_verified(self):
        d=Dialogue("calculate 2 into 2", attempted=True)
        d.finished("Paused. Result unconfirmed.")
        with self.assertRaises(AssistantError):
            d.resolve("what was the result?")
        d.finished("Calculator result verified: 4")
        self.assertEqual(d.resolve("what was the result?"),"Calculator result verified: 4")

    def test_failed_plan_retry(self):
        d=Dialogue("read at https://example.org/")
        self.assertEqual(d.resolve("try again"),d.goal)

    def test_explicit_new_goal(self):
        d=Dialogue("calculate 2 into 2", attempted=True)
        self.assertEqual(d.resolve("open browser"),"open browser")

    def test_whisper_mixed_number_formats(self):
        from calculator_controls import arithmetic
        d=Dialogue("Calculator 2 times 2.")
        self.assertEqual(arithmetic(d.resolve("Now three times four.")),("3","*","4"))
        self.assertFalse(arithmetic("calculate three times four then delete"))
