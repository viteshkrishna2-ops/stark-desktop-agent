import json
import os
import tempfile
import threading
import unittest
from unittest.mock import patch

import desktop_agenda
import model_profile as profile
import voice_tasks
from local_assistant import AssistantError, final_content, propose_actions


class ProfileTests(unittest.TestCase):
    def test_setting_is_local_allowlisted_and_restart_only(self):
        running = profile.MODEL
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, LOCALAPPDATA=folder):
            self.assertEqual(profile.selected(), profile.QWEN)
            profile.save(profile.BONSAI)
            self.assertEqual(profile.selected(), profile.BONSAI)
            self.assertEqual(profile.MODEL, running)
            with self.assertRaises(ValueError):
                profile.save("anything:cloud")
            profile.preference().write_bytes(b"bonsai-2:9b\nextra")
            self.assertEqual(profile.selected(), profile.QWEN)
            profile.save(profile.QWEN)
            self.assertEqual(profile.selected(), profile.QWEN)

    def test_bonsai_warmup_matches_voice_context(self):
        request = profile.chat({"model":profile.BONSAI,"messages":[]})
        self.assertIs(request["think"], False)
        self.assertEqual(request["options"]["num_ctx"], 2048)

    def test_only_final_content(self):
        self.assertEqual(final_content({"message":{"thinking":"hidden","content":"ok"}}), "ok")
        for reply in (None, {"message":{"content":42}}, {"message":{"content":""}},
                      {"message":{"content":"<think>hidden</think>ok"}},
                      {"message":{"content":"hidden</THINK>ok"}},
                      {"message":{"content":"ok","tool_calls":[{}]}},
                      {"message":{"content":"partial"},"done":False},
                      {"message":{"content":"partial"},"done_reason":"length"}):
            with self.assertRaises(AssistantError):
                final_content(reply)

    @patch("voice_tasks.MODEL", profile.BONSAI)
    @patch("voice_tasks.check_model")
    @patch("voice_tasks.http.client.HTTPConnection")
    def test_voice_uses_compact_final_only(self, connection, check):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"message":{"thinking":"hidden","content":"Blue."}}'
        answer = voice_tasks._ask("Which colour?", (), threading.Event())
        self.assertEqual(answer, "Blue.")
        body = json.loads(connection.return_value.request.call_args.args[2])
        self.assertIs(body["think"], False)
        self.assertEqual(body["options"]["num_ctx"], 2048)
        self.assertEqual(body["model"], profile.BONSAI)
        check.assert_called_once()

    @patch("local_assistant.http.client.HTTPConnection")
    def test_image_protocol_preserves_review_schema(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps({"message":{
            "thinking":"hidden","content":'{"actions":[{"type":"key","key":"enter"}]}'}}).encode()
        for model in (profile.BONSAI, profile.QWEN):
            result = propose_actions("http://localhost:11434", model, "Press Enter", b"png", 80, 80)
            self.assertEqual(result, [{"type":"key","key":"enter"}])
            body = json.loads(connection.return_value.request.call_args.kwargs["body"])
            self.assertEqual(body["model"], model)
            self.assertIn("format", body)
            self.assertIn("untrusted data", body["messages"][0]["content"])
            self.assertTrue(body["messages"][1]["images"])
            if model == profile.BONSAI:
                self.assertIs(body["think"], False)
            else:
                self.assertNotIn("think", body)

    @patch("desktop_agenda.http.client.HTTPConnection")
    def test_remote_model_rejected_before_desktop_goal_sent(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps({"models":[
            {"name":desktop_agenda.MODEL,"remote_host":"https://example.invalid"}]}).encode()
        with self.assertRaisesRegex(AssistantError, "Remote models"):
            desktop_agenda.ollama("Open Calculator", ["launch calculator"])
        connection.return_value.request.assert_called_once_with("GET", "/api/tags")
