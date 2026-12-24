import json
import queue
import threading
import unittest
from unittest.mock import Mock, patch

from dictation import dictation_step
from local_assistant import AssistantError, ActionPlan, describe_action
from runtime import check_model
from voice import transcribe


class DictationTests(unittest.TestCase):
    def test_literal_uses_only_verified_history(self):
        task = "Type: First\nSecond!"
        history = []
        for expected in ["type 'First'", "press enter", "type 'Second!'"]:
            action, = dictation_step(task, history)
            self.assertEqual(describe_action(action), expected)
            history.append(expected)
        self.assertEqual(dictation_step(task, history), [])
        with self.assertRaises(AssistantError):
            dictation_step(task, ["press tab"])

    def test_ranges_and_limit(self):
        self.assertEqual(dictation_step("Write numbers 8 to 10, one per line", []),
                         [{"type":"text","text":"8"}])
        with self.assertRaises(AssistantError):
            dictation_step("Write numbers 3 to 11, one per line", [])

    def test_unrelated_task_goes_to_model(self):
        for task in ("describe the page", "press enter", "type and click Save"):
            self.assertIsNone(dictation_step(task, []))

    def test_newline_and_append(self):
        self.assertEqual(dictation_step("Type hello and then append world.", [])[0]["text"],
                         "hello world")
        self.assertEqual(dictation_step("Type red, new line, and write blue.", ["type 'red'"]),
                         [{"type":"key","key":"enter"}])


class RuntimeTests(unittest.TestCase):
    @patch("runtime.http.client.HTTPConnection")
    def test_check_requires_vision_and_rejects_cloud(self, conn):
        reply = conn.return_value.getresponse.return_value
        reply.status = 200
        for metadata in [{"remote_host":"server"}, {"remote_model":"x"}, {"capabilities":["chat"]}]:
            reply.read.return_value = json.dumps({"models":[{"name":"test",**metadata}]})
            with self.assertRaises(AssistantError):
                check_model("http://localhost","test")
        reply.read.return_value = '{"models":[{"name":"test:latest","capabilities":["vision"]}]}'
        check_model("http://localhost","test")
        reply.status = 302
        with self.assertRaises(AssistantError):
            check_model("http://localhost","test")

    @patch("voice.whisper_model")
    def test_finish_keeps_audio_but_stop_discards(self, model):
        sound = Mock()
        numpy = Mock()
        sound.rec.return_value = [0.0] * 16000
        model.return_value.transcribe.return_value = ([Mock(text="hello")],None)
        finish, cancel = threading.Event(), threading.Event()
        finish.set()
        with patch.dict("sys.modules",sounddevice=sound,numpy=numpy), patch.dict(
            "os.environ",LOCAL_ASSISTANT_WHISPER_MODEL="."), patch("voice.time.monotonic", side_effect=[0, .5, .5]):
            self.assertEqual(transcribe(finish,cancel,1),"hello")
            cancel.set()
            self.assertEqual(transcribe(finish,cancel,1),"")
        model.assert_called_once()
        self.assertEqual(sound.stop.call_count,1)
        sound.rec.assert_called_once()


class AppTests(unittest.TestCase):
    def setUp(self):
        from app import DesktopAssistant
        self.ui = ui = DesktopAssistant.__new__(DesktopAssistant)
        ui.root = Mock()
        ui.messages = queue.Queue()
        ui.stop_event = threading.Event()
        ui.voice_cancel = threading.Event()
        ui.voice_cancel.set()
        ui.plan = ActionPlan()
        ui.plan.set_task("test")
        ui.plan.set_proposal([dict(type="key",key="enter")])
        ui.screen_size = (20,20)
        ui.request_id = 1
        ui.busy = True
        ui.execution_active = False
        ui.editor = ui.last_edit = None
        ui.frame = Mock()
        for key in ("approve_button","reject_button","dry_run","status","proposal",
                    "_set_busy","_append_log","voice_button","task"):
            setattr(ui,key,Mock())

    @patch("app.execute_desktop_action")
    def test_locked_or_captured_dry_run_cannot_be_armed(self, execute):
        for locked, simulating in [(True,False),(False,True)]:
            ui = self.ui
            ui.locked, ui.simulating = locked,simulating
            ui.dry_run.get.return_value = False
            ui.plan.set_proposal([dict(type="key",key="enter")])
            ui.approve_action()
            kind, payload = ui.messages.get(timeout=2)
            self.assertEqual(kind,"action_done")
            self.assertTrue(payload[3])
            ui.messages.put((kind,payload))
            ui._poll_messages()
            self.assertIsNone(ui.plan.next_action)
            self.assertFalse(ui.plan.history)
        execute.assert_not_called()
        ui.root.withdraw.assert_not_called()

    def test_stop_ignores_late_proposal_and_transcript(self):
        ui = self.ui
        ui.voice_cancel.clear()
        ui.stop()
        ui.messages.put(("proposal",(1,[dict(type="key",key="enter")],1,1,0)))
        ui.messages.put(("transcript",("late",ui.voice_cancel)))
        ui._poll_messages()
        self.assertIsNone(ui.plan.next_action)
        ui.task.insert.assert_not_called()

    def test_capture_message_routes_frame(self):
        ui = self.ui
        ui._request_proposal = Mock()
        ui.messages.put(("captured",(1,"task",30,b"png",ui.frame,20,20,42,"test",0)))
        ui._poll_messages()
        ui._request_proposal.assert_called_once_with(1,"task",30,b"png",ui.frame,20,20,0,ui.stop_event)
