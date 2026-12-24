from dataclasses import replace
from threading import Event
from unittest import TestCase
from unittest.mock import Mock

from calculator_controls import ALLOWED, Calculation, State
from navigation import Target, AssistantError
from unified import plan
from web_plan import Choice


class Fake:
    def __init__(self,target):
        self.state = State(target,"fixture",tuple(sorted(ALLOWED)),"0","","start",True,True,False)
        self.requests = []

    def observe(self,target):
        return self.state

    def invoke(self,expected,button,stop):
        assert expected==self.state and button in expected.controls and not stop.is_set()
        self.requests.append(button)
        if button.startswith("num"):
            digits = expected.display if expected.phase=="entry" else ""
            self.state = replace(expected,display=digits+button[3],phase="entry")
        elif button=="equalButton":
            left,op,right = int(expected.expression[:-1]),expected.expression[-1],int(expected.display)
            answer = {"+":left+right,"-":left-right,"*":left*right}[op]
            self.state = replace(expected,display=str(answer),phase="result",
                                 expression=expected.expression+expected.display+"=")
        else:
            op = {"plusButton":"+","minusButton":"-","multiplyButton":"*"}[button]
            self.state = replace(expected,expression=expected.display+op,phase="operator")


class Controls(TestCase):
    def setUp(self):
        self.target = Target("calculator",12,30,"fixture",hosted_pid=31)
        self.fake = Fake(self.target)
        self.stop = Event()
        self.choose = Mock(side_effect=lambda g,v,c,*args:c[0])

    def job(self,goal="Compute 17 times 9"):
        return Calculation(goal,self.target,self.fake,self.stop)

    def test_examples(self):
        for goal,answer in [("What is 99 plus 1?","100"),("Calculate 7 minus 42","-35"),
                            ("Compute 17 times 9","153"),("Use Calculator to compute 8*8","64"),
                            ("Calculate 999*999","998001")]:
            self.fake = Fake(self.target)
            self.assertEqual(self.job(goal).run(True,Mock(),self.choose),answer)
            self.assertLessEqual(len(self.fake.requests),8)
        self.assertEqual(self.choose.call_count,5)

    def test_reject(self):
        job = self.job()
        for approved in (False,True):
            with self.assertRaises(AssistantError):
                job.run(approved,Mock(),self.choose)
        self.assertFalse(self.fake.requests)

    def test_arithmetic_routes_to_verified_plan(self):
        for goal in ("Use Calculator to compute 8*8", "Open Calculator and calculate 2 into 2"):
            proposal = plan(goal,self.stop,planner=Mock())
            self.assertTrue(proposal.calculation)

    def test_unified_execution(self):
        from task_run import run_task, spoken, eligible
        from unified import Plan
        target = self.target
        d = Mock()
        d.resolve.return_value = ("verified",)
        d.wait_for.return_value = target
        d.same_window.return_value = True
        d.foreground.return_value = target.handle
        proposal = spoken("Open Calculator and calculate 2 into 2",Plan)
        self.assertTrue(eligible(proposal))
        result = run_task(proposal,self.stop,Mock(),desktop=d,
                          calculator_adapter=lambda t,token: Fake(t))
        self.assertEqual(result,"Calculator result verified: 4")
        d.launch.assert_called_once()


    def test_equal_right_digit_observation_is_ambiguous_but_final_result_verified(self):
        fake = self.fake
        original = fake.invoke
        def invoke(state, button, stop):
            if state.phase == "operator" and button == "num2Button":
                fake.requests.append(button)
                return  # UI Automation reports the same display as the left operand.
            original(state,button,stop)
        fake.invoke = invoke
        result = self.job("Open Calculator and calculate 2 into 2").run(True,Mock(),self.choose)
        self.assertEqual(result,"4")
        self.assertEqual(fake.requests,["num2Button","multiplyButton","num2Button","equalButton"])

    def test_missing_native_helper_never_launches(self):
        from task_run import run_task
        from pathlib import Path
        from unittest.mock import patch
        d = Mock()
        proposal = plan("Open Calculator and calculate 2 into 2",self.stop)
        with patch.object(Path,"is_file",return_value=False), self.assertRaisesRegex(AssistantError,"helper"):
            run_task(proposal,self.stop,Mock(),desktop=d)
        d.launch.assert_not_called()

    def test_state_drift(self):
        job = self.job()
        self.fake.state = replace(self.fake.state,target=replace(self.target,hosted_pid=66))
        with self.assertRaises(AssistantError):
            job.run(True,Mock(),self.choose)
        self.assertFalse(self.fake.requests)

    def test_preflight(self):
        for invalid in [dict(active=False),dict(modal=True),dict(standard=False),
                        dict(display="123"),dict(controls=("num1Button",)*2),
                        dict(controls=("num1Button",)),dict(controls=("shell",))]:
            self.fake = Fake(self.target)
            self.fake.state = replace(self.fake.state,**invalid)
            with self.assertRaises(AssistantError):
                self.job().run(True,Mock(),self.choose)
            self.assertFalse(self.fake.requests)

    def test_out_of_scope(self):
        with self.assertRaises(AssistantError):
            self.job().run(True,Mock(),lambda *_:Choice("invoke","plusButton"))
        self.assertEqual(self.fake.requests,["num1Button","num7Button"])

    def test_stop(self):
        def stop(i,*_):
            if i==1:
                self.stop.set()
        with self.assertRaises(AssistantError):
            self.job().run(True,stop,self.choose)
        self.assertEqual(len(self.fake.requests),1)

    def test_wrong_answer(self):
        invoke = self.fake.invoke
        def wrong(state,button,stop):
            invoke(state,button,stop)
            if button=="equalButton":
                self.fake.state=replace(self.fake.state,display="154")
        self.fake.invoke=wrong
        with self.assertRaises(AssistantError):
            self.job().run(True,Mock(),self.choose)
        self.assertEqual(self.fake.requests.count("equalButton"),1)

    def test_untrusted_expression(self):
        for goal in ("Compute 1+1 then send","Calculate 1/0","Compute 1000*2","Compute 1;exec()"):
            with self.assertRaises(AssistantError):
                self.job(goal)
