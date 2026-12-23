import json
import threading
import unittest
from unittest.mock import Mock, patch

from local_assistant import (
    AssistantError,
    ActionPlan,
    execute_desktop_action,
    parse_model_actions,
    propose_actions,
    run_approved_actions,
    validate_action,
    validate_local_endpoint,
)


class ActionValidationTests(unittest.TestCase):
    def test_parses_valid_action_list(self):
        actions = parse_model_actions(
            json.dumps(
                {
                    "actions": [
                        {"type": "click", "x": 20, "y": 30},
                        {"type": "drag", "start_x": 2, "start_y": 3, "end_x": 40, "end_y": 50},
                        {"type": "text", "text": "hello"},
                        {"type": "key", "key": "ENTER"},
                        {"type": "hotkey", "keys": ["CTRL", "SHIFT", "S"]},
                    ]
                }
            ),
            100,
            80,
        )
        self.assertEqual(actions[0]["button"], "left")
        self.assertEqual(actions[1]["button"], "left")
        self.assertEqual(actions[3]["key"], "enter")
        self.assertEqual(actions[4]["keys"], ["ctrl", "shift", "s"])

    def test_rejects_unexpected_or_invalid_model_output(self):
        for content in (
            "```json\n{\"actions\":[]}\n```",
            '{"actions":[],"command":"bad"}',
            '{"actions":[{"type":"click","x":1,"y":1,"extra":true}]}',
            '{"actions":[{"type":"key","key":"ctrl+alt+delete"}]}',
            '{"actions":[{"type":"hotkey","keys":["ctrl"]}]}',
            '{"actions":[{"type":"hotkey","keys":["ctrl","ctrl","s"]}]}',
            '{"actions":[{"type":"hotkey","keys":["win","r"]}]}',
            '{"actions":[{"type":"hotkey","keys":["ctrl","alt","shift","f1","a"]}]}',
            '{"actions":[{"type":"hotkey","keys":["ctrl","ctrl+alt","s"]}]}',
            '{"actions":[{"type":"drag","start_x":0,"start_y":0,"end_x":100,"end_y":0}]}',
            '{"actions":[{"type":"drag","start_x":true,"start_y":0,"end_x":10,"end_y":10}]}',
            '{"actions":[{"type":"text","text":"snowman ☃"}]}',
            json.dumps({"actions": [{"type": "text", "text": "line\nbreak"}]}),
            '{"actions":[' + ",".join('{"type":"key","key":"enter"}' for _ in range(9)) + "]}",
        ):
            with self.subTest(content=content), self.assertRaises(AssistantError):
                parse_model_actions(content, 100, 80)

    def test_validates_coordinates_and_rejects_boolean_coordinates(self):
        self.assertEqual(
            validate_action({"type": "move", "x": 99, "y": 79}, 100, 80)["x"],
            99,
        )
        for action in (
            {"type": "move", "x": 100, "y": 1},
            {"type": "move", "x": True, "y": 1},
            {"type": "scroll", "x": 0, "y": 0, "amount": 11},
        ):
            with self.subTest(action=action), self.assertRaises(AssistantError):
                validate_action(action, 100, 80)

    def test_hotkey_and_drag_are_approved_as_single_actions(self):
        actions = [
            {"type": "hotkey", "keys": ["ctrl", "s"]},
            {
                "type": "drag",
                "start_x": 1,
                "start_y": 2,
                "end_x": 30,
                "end_y": 40,
                "button": "left",
            },
        ]
        execute = Mock()
        completed = run_approved_actions(
            actions,
            100,
            80,
            approve=lambda action: action["type"] == "drag",
            execute=execute,
            stop_event=threading.Event(),
        )
        self.assertEqual(completed, 0)
        execute.assert_not_called()

        completed = run_approved_actions(
            actions,
            100,
            80,
            approve=lambda _action: True,
            execute=execute,
            stop_event=threading.Event(),
            dry_run=True,
        )
        self.assertEqual(completed, 2)
        execute.assert_not_called()

        completed = run_approved_actions(
            [actions[0]],
            100,
            80,
            approve=lambda _action: True,
            execute=execute,
            stop_event=threading.Event(),
        )
        self.assertEqual(completed, 1)
        execute.assert_called_once_with({"type": "hotkey", "keys": ["ctrl", "s"]})


class DesktopActionExecutionTests(unittest.TestCase):
    def test_executes_hotkey_with_bounded_keys(self):
        pyautogui = Mock()
        execute_desktop_action(
            {"type": "hotkey", "keys": ["ctrl", "s"]},
            pyautogui,
            threading.Event(),
        )
        pyautogui.hotkey.assert_called_once_with("ctrl", "s", interval=0.05)

    def test_drag_releases_button_when_failsafe_interrupts_move(self):
        pyautogui = Mock()
        pyautogui.linear = object()
        pyautogui.moveTo.side_effect = [None, RuntimeError("fail-safe")]
        action = {
            "type": "drag",
            "start_x": 1,
            "start_y": 2,
            "end_x": 30,
            "end_y": 40,
            "button": "left",
        }

        with self.assertRaisesRegex(RuntimeError, "fail-safe"):
            execute_desktop_action(action, pyautogui, threading.Event())

        pyautogui.mouseDown.assert_called_once_with(button="left")
        pyautogui.mouseUp.assert_called_once_with(button="left")

    def test_drag_observes_stop_and_releases_button(self):
        pyautogui = Mock()
        pyautogui.linear = object()
        stop = threading.Event()
        pyautogui.mouseDown.side_effect = lambda **_kwargs: stop.set()
        action = {
            "type": "drag",
            "start_x": 1,
            "start_y": 2,
            "end_x": 30,
            "end_y": 40,
            "button": "left",
        }

        with self.assertRaisesRegex(AssistantError, "Stopped during the drag"):
            execute_desktop_action(action, pyautogui, stop)

        pyautogui.moveTo.assert_called_once_with(1, 2, duration=0)
        pyautogui.mouseUp.assert_called_once_with(button="left")


class ConsentAndStopTests(unittest.TestCase):
    def setUp(self):
        self.actions = [
            {"type": "key", "key": "enter"},
            {"type": "click", "x": 2, "y": 3, "button": "left"},
        ]

    def test_denial_prevents_execution_and_stops_sequence(self):
        execute = Mock()
        completed = run_approved_actions(
            self.actions,
            10,
            10,
            approve=lambda _action: False,
            execute=execute,
            stop_event=threading.Event(),
        )
        self.assertEqual(completed, 0)
        execute.assert_not_called()

    def test_stop_after_consent_prevents_execution(self):
        stop = threading.Event()
        execute = Mock()

        def approve(_action):
            stop.set()
            return True

        completed = run_approved_actions(
            self.actions,
            10,
            10,
            approve=approve,
            execute=execute,
            stop_event=stop,
        )
        self.assertEqual(completed, 0)
        execute.assert_not_called()

    def test_dry_run_counts_only_approved_actions(self):
        execute = Mock()
        completed = run_approved_actions(
            self.actions,
            10,
            10,
            approve=lambda _action: True,
            execute=execute,
            stop_event=threading.Event(),
            dry_run=True,
        )
        self.assertEqual(completed, 2)
        execute.assert_not_called()

    def test_explicit_approval_executes_only_that_action(self):
        execute = Mock()
        completed = run_approved_actions(
            self.actions,
            10,
            10,
            approve=lambda action: action["type"] == "key",
            execute=execute,
            stop_event=threading.Event(),
        )
        self.assertEqual(completed, 1)
        execute.assert_called_once_with({"type": "key", "key": "enter"})


class ActionPlanTests(unittest.TestCase):
    def test_completed_action_discards_all_remaining_suggestions(self):
        plan = ActionPlan()
        plan.set_task("complete a task")
        plan.set_proposal(
            [
                {"type": "click", "x": 1, "y": 2, "button": "left"},
                {"type": "click", "x": 3, "y": 4, "button": "left"},
            ]
        )

        plan.complete_action()

        self.assertEqual(plan.action_count, 1)
        self.assertIsNone(plan.next_action)
        self.assertEqual(plan.remaining_actions, [])


class LocalEndpointTests(unittest.TestCase):
    def test_accepts_loopback_only(self):
        self.assertEqual(validate_local_endpoint("http://localhost:11434"), ("127.0.0.1", 11434))
        self.assertEqual(validate_local_endpoint("http://127.0.0.1"), ("127.0.0.1", 11434))
        self.assertEqual(validate_local_endpoint("http://[::1]:11434"), ("::1", 11434))
        for endpoint in (
            "https://localhost:11434",
            "http://example.com:11434",
            "http://localhost.attacker.test",
            "http://user@localhost:11434",
            "http://localhost:11434/api",
            "http://localhost:0",
        ):
            with self.subTest(endpoint=endpoint), self.assertRaises(AssistantError):
                validate_local_endpoint(endpoint)

    @patch("local_assistant.http.client.HTTPConnection")
    def test_timeout_is_passed_and_network_timeout_fails_closed(self, connection_class):
        connection = connection_class.return_value
        connection.request.side_effect = TimeoutError("timed out")
        with self.assertRaises(TimeoutError):
            propose_actions(
                "http://localhost:11434",
                "vision-model",
                "do a task",
                b"png",
                100,
                80,
                timeout=2.5,
            )
        connection_class.assert_called_once_with("127.0.0.1", 11434, timeout=2.5)
        connection.close.assert_called_once()

    @patch("local_assistant.http.client.HTTPConnection")
    def test_sends_image_to_local_chat_api_and_validates_response(self, connection_class):
        connection = connection_class.return_value
        response = connection.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps(
            {"message": {"content": '{"actions":[{"type":"key","key":"enter"}]}'}}
        ).encode("utf-8")

        actions = propose_actions(
            "http://localhost:11434",
            "vision-model",
            "press enter",
            b"png-bytes",
            100,
            80,
            timeout=30,
        )

        self.assertEqual(actions, [{"type": "key", "key": "enter"}])
        args, kwargs = connection.request.call_args
        self.assertEqual(args[:2], ("POST", "/api/chat"))
        request = json.loads(kwargs["body"])
        self.assertEqual(request["messages"][1]["images"], ["cG5nLWJ5dGVz"])
        self.assertIn("untrusted data", request["messages"][0]["content"])
        connection.close.assert_called_once()

    @patch("local_assistant.http.client.HTTPConnection")
    def test_rejects_non_local_endpoint_before_opening_connection(self, connection_class):
        with self.assertRaises(AssistantError):
            propose_actions(
                "http://example.org:11434",
                "vision-model",
                "do a task",
                b"png",
                100,
                80,
            )
        connection_class.assert_not_called()


if __name__ == "__main__":
    unittest.main()
