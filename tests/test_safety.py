import json
import threading
import unittest
from unittest.mock import Mock, patch

from local_assistant import (ActionPlan, AssistantError, execute_desktop_action,
                             parse_model_actions, propose_actions)
from screen import Frame, clip, prepare, check_pointer


class SafetyTests(unittest.TestCase):
    def test_invalid_buttons_and_duplicate_fields(self):
        for case in ['{"actions":[],"actions":[]}', '{"actions":[{"type":"key","key":"a","key":"enter"}]}',
                     '{"actions":[{"type":"click","button":[],"x":0,"y":0}]}']:
            with self.assertRaises(AssistantError):
                parse_model_actions(case, 1, 1)

    def test_only_live_actions_supply_history(self):
        plan = ActionPlan()
        plan.set_task("test")
        for simulated in (True, False):
            plan.set_proposal([dict(type="key", key="enter")])
            plan.complete_action(simulated)
        self.assertEqual(plan.history, ["press enter"])
        plan.set_task("new")
        self.assertFalse(plan.history)

    @patch("local_assistant.http.client.HTTPConnection")
    def test_cloud_model_blocked_before_request(self, connect):
        with self.assertRaises(AssistantError):
            propose_actions("http://localhost", "gpt:cloud", "test", b"x", 1, 1)
        connect.assert_not_called()

    def test_interrupt_typing_and_scrolling(self):
        driver = Mock()
        stop = threading.Event()
        driver.write.side_effect = lambda *a, **kw: stop.set()
        with self.assertRaises(AssistantError):
            execute_desktop_action(dict(type="text", text="a"*500), driver, stop)
        driver.write.assert_called_once()
        stop.clear()
        driver.moveTo.side_effect = lambda *a, **kw: stop.set()
        execute_desktop_action(dict(type="scroll", x=1, y=1, amount=1), driver, stop)
        driver.scroll.assert_not_called()

    def test_clipped_window(self):
        self.assertEqual(clip((-10,-5,90,90),(80,80)), (0,0,80,80))
        with self.assertRaises(AssistantError):
            clip((-100,0,-1,90),(80,80))

    def test_projection_validated_before_scaling(self):
        frame = Frame((1000,800),(100,200,900,600),(400,200),(),b"")
        drag = dict(type="drag", start_x=10, start_y=0, end_x=399, end_y=199)
        self.assertEqual(frame.project(drag), dict(type="drag", start_x=120, start_y=200,
                                                  end_x=898, end_y=598, button="left"))
        with self.assertRaises(AssistantError):
            frame.project(dict(type="click", x=-1, y=0))

    def test_overlay_blocks_input(self):
        api = Mock()
        api.WindowFromPoint.return_value = 12
        api.GetAncestor.return_value = 5
        with self.assertRaises(AssistantError):
            check_pointer(api, 4, dict(x=1, y=2))

    def test_frame_invalidation(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Requires Pillow")
        im = Image.new("RGB",(1280,720),"white")
        identity = (123,(0,0,1024,700))
        frame, png = prepare(im, identity)
        self.assertTrue(png.startswith(b"\x89PNG"))
        self.assertEqual(frame.model_size[0],896)
        frame.verify(im, identity)
        with self.assertRaises(AssistantError):
            frame.verify(im, (124,identity[1]))
        with self.assertRaises(AssistantError):
            frame.verify(Image.new("RGB", im.size), identity)
