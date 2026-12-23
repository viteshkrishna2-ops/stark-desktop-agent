import unittest
from threading import Event
from unittest.mock import Mock

from dictation import dictation_step
from editor import Editor, verify_result
from local_assistant import AssistantError, describe_action


class EditingTests(unittest.TestCase):
    def test_numeric_progress(self):
        history = []
        document = Editor(7, "", 0, 0)
        task = "Write numbers 3 to 7, one per line"
        for i in range(9):
            step, = dictation_step(task, history, document)
            document = document.after(step)
            history.append(describe_action(step))
        self.assertEqual(document, Editor(7, "3\n4\n5\n6\n7", 9, 9))
        self.assertEqual(dictation_step(task, history, document), [])

    def test_replace_selection(self):
        task = "Replace abc with def"
        old = Editor(7, "abc", 3, 3)
        select, = dictation_step(task, [], old)
        history = [describe_action(select)]
        with self.assertRaises(AssistantError):
            dictation_step(task, history, old)
        selected = old.after(select)
        edit, = dictation_step(task, history, selected)
        self.assertEqual(selected.after(edit), Editor(7, "def", 3, 3))

    def test_reject_ambiguous_replacement(self):
        for doc in (None, Editor(1, "draft draft", 0, 0), Editor(1, "Draft", 0, 0)):
            with self.assertRaises(AssistantError):
                dictation_step("Replace draft with final", [], doc)

    def test_preflight(self):
        for task in ("Type: ok\nbad\tline", "Type: a\n" + "x"*501,
                     "Write numbers 10 to 3, one per line", "Replace a with b and save"):
            with self.assertRaises(AssistantError):
                dictation_step(task, [])

    def test_retry_only_observes(self):
        expected = Editor(7, "b", 1, 1)
        read = Mock(side_effect=[Editor(8, "b", 1, 1), expected])
        verify_result(read, expected, Event())
        self.assertEqual(read.call_count, 2)

    def test_cancel_verification(self):
        stop = Event()
        stop.set()
        read = Mock()
        with self.assertRaises(AssistantError):
            verify_result(read, Editor(1, "", 0, 0), stop)
        read.assert_not_called()

    def test_focus_loss_cuts_off_long_input(self):
        from local_assistant import execute_desktop_action
        driver = Mock()
        with self.assertRaises(AssistantError):
            execute_desktop_action(
                {"type":"text", "text":"123456789"}, driver, Event(),
                check_focus=Mock(side_effect=[True, False]))
        driver.write.assert_called_once_with("12345678", interval=0, _pause=False)

    def test_append_exact_space_once(self):
        doc = Editor(3, "start", 5, 5)
        task = 'Append " end"'
        step, = dictation_step(task, [], doc)
        self.assertEqual(doc.after(step).text, "start end")
        self.assertEqual(dictation_step(task, [describe_action(step)], doc.after(step)), [])
        with self.assertRaises(AssistantError):
            dictation_step(task, [], Editor(3, "start", 0, 2))
