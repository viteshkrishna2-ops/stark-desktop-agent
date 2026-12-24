from dataclasses import replace
from threading import Event
from unittest import TestCase
from unittest.mock import Mock

from tests.test_web import VIEW, URL
from web_session import Session, LookupGrant
from web_plan import AssistantError, Choice


class LookupChecks(TestCase):
    def setUp(self):
        self.urls = (URL,URL+"new")
        self.s = Session('Find "Museum"',self.urls,Event(),dict.fromkeys(self.urls,""))
        self.s.start = Mock(return_value=VIEW)
        self.s.observe = Mock(return_value=VIEW)
        self.s.execute = Mock()
        self.grant = LookupGrant(self.s)

    def test_no_replay(self):
        self.s.plan = Mock(return_value=Choice("done","found"))
        self.grant.run(Mock())
        with self.assertRaises(AssistantError):
            self.grant.run(Mock())
        self.s.start.assert_called_once()

    def test_escalation(self):
        self.s.plan = Mock(return_value=Choice("fill","untrusted"))
        with self.assertRaises(AssistantError):
            self.grant.run(Mock())
        self.s.execute.assert_not_called()

    def test_no_desktop_input(self):
        self.s.plan = Mock(return_value=Choice("note_launch","review"))
        self.assertEqual(self.grant.run(Mock()).kind,"note_launch")
        self.s.execute.assert_not_called()

    def test_cancel_before_start(self):
        with self.assertRaises(AssistantError):
            self.grant.run(lambda _:self.s.stop.set())
        self.s.start.assert_not_called()

    def test_wrong_url(self):
        self.s.urls = self.urls[::-1]
        with self.assertRaises(AssistantError):
            self.grant.run(Mock())
        self.s.start.assert_not_called()

    def test_new_document(self):
        self.s.observe.return_value = replace(VIEW,generation="new")
        with self.assertRaises(AssistantError):
            self.grant.run(Mock())
        self.s.execute.assert_not_called()

    def test_cancel_next_page(self):
        def progress(message):
            if "Reading 2" in message:
                self.s.stop.set()
        with self.assertRaises(AssistantError):
            self.grant.run(progress)
        self.s.execute.assert_not_called()
