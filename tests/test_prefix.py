import sys
from threading import Event
from unittest import TestCase
from unittest.mock import Mock, patch

from editor import Editor, UnsettledSelection
from navigation import Desktop, AssistantError


class PrefixTests(TestCase):
    def setUp(self):
        self.desktop = Desktop.__new__(Desktop)
        self.desktop.api = Mock()
        self.desktop.api.GetAsyncKeyState.return_value = 0
        self.blank = Editor(1,"",0,0)
        self.prefix = Editor(1,"Stark te",8,8)
        self.final = Editor(1,"Stark test",10,10)
        self.driver = Mock()
        self.stop = Event()

    def send(self, *reads):
        self.desktop.read = Mock(side_effect=[self.blank]*3+list(reads))
        with patch.dict(sys.modules,{"pyautogui":self.driver}):
            self.desktop.send(None,self.blank,{"type":"text","text":"Stark test"},self.stop)

    def test_observation_race(self):
        self.send(UnsettledSelection("pending"),self.blank,self.prefix,self.prefix,self.final)
        self.assertEqual([c.args[0] for c in self.driver.write.call_args_list],["Stark te","st"])

    def test_changed_editor(self):
        with self.assertRaises(AssistantError):
            self.send(self.prefix,Editor(2,"Stark te",8,8))
        self.driver.write.assert_called_once()

    def test_focus_loss(self):
        with self.assertRaises(AssistantError):
            self.send(AssistantError("lost focus"))
        self.driver.write.assert_called_once()

    def test_stop_before_suffix(self):
        self.driver.write.side_effect = lambda *a,**kw: self.stop.set()
        with self.assertRaises(AssistantError):
            self.send(self.prefix)
        self.driver.write.assert_called_once()
