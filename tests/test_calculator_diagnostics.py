from unittest import TestCase
from native_calculator import diagnostic
class Diagnostics(TestCase):
    def test_one_shot_stamp(self):
        from threading import Event
        from unittest.mock import Mock,call
        from native_calculator import NativeCalculator
        from navigation import Target,AssistantError
        token=Event()
        target=Target("calculator",14,19,"fixture")
        adapter=NativeCalculator(target,token)
        stamp="100-101-42.8|0||start"
        adapter.call=Mock(side_effect=[stamp,"sent"])
        before=adapter.observe(target)
        adapter.invoke(before,"num2Button",token)
        with self.assertRaises(AssistantError):
            adapter.invoke(before,"num2Button",token)
        self.assertEqual(adapter.call.call_args_list,[call(),call("num2Button",stamp)])

    def test_atomic_invocation_failure_is_final(self):
        from threading import Event
        from unittest.mock import Mock
        from native_calculator import NativeCalculator
        from calculator_controls import Calculation
        from navigation import Target,AssistantError
        token=Event()
        target=Target("calculator",14,19,"fixture")
        adapter=NativeCalculator(target,token)
        adapter.call=Mock(side_effect=["100-101-42.8|0||start",AssistantError("Stale")])
        job=Calculation("Calculate two plus five",target,adapter,token)
        with self.assertRaisesRegex(AssistantError,"Stale"):
            job.run(True,Mock())
        self.assertEqual(adapter.call.call_count,2)
        self.assertIsNone(adapter.last)

    def test_stages(self):
        self.assertIn("Standard mode",diagnostic("STARK_CALC:mode"))
        self.assertIn("expression format",diagnostic("STARK_CALC:expression-format"))
        self.assertIn("Header",diagnostic("STARK_CALC:control-Header"))
        self.assertIn("num2Button",diagnostic("STARK_CALC:button-num2Button"))
    def test_no_raw_error_data(self):
        self.assertEqual(diagnostic("STARK_CALC:control-private"),
                         "Calculator state unverified. Inspect before retrying.")
        self.assertNotIn("secret data",diagnostic("secret data"))

    def test_provider_failure_is_not_a_dialog(self):
        self.assertIn("query failed", diagnostic("STARK_CALC:window-query"))
        self.assertIn("Nested", diagnostic("STARK_CALC:modal"))

    def test_process_birth(self):
        from task_run import fresh_calculator
        from local_assistant import AssistantError
        fresh_calculator("10-102-42.8.1",100)
        for value in ("10-99-42.8.1","unknown","102-"):
            with self.assertRaises(AssistantError):
                fresh_calculator(value,100)

    def test_spoken_short_form(self):
        from calculator_controls import arithmetic
        self.assertEqual(arithmetic("Calculator 2 into 2"),("2","*","2"))
        self.assertEqual(arithmetic("Calculator, 2 into 2."),("2","*","2"))
        self.assertFalse(arithmetic("Calculator 2 into 2 then send"))

    def test_skip_previous_foreground_while_launching(self):
        from unittest.mock import Mock
        from navigation import Desktop, Target
        d = Mock(before_calculator=10)
        d.foreground.side_effect = [10,20,20]
        target = Target("calculator",20,3,"fixture")
        d.identify.return_value = target
        stop = Mock()
        stop.is_set.return_value = False
        self.assertEqual(Desktop.wait_for(d,"calculator",stop),target)
        d.identify.assert_called_once_with(20)
