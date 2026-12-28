"""Bounded semantic-control prototype. Requires an explicitly supplied verified adapter."""
from dataclasses import dataclass
from operator import add, sub, mul
import re
import time
from typing import Protocol

from local_assistant import AssistantError
from navigation import Target
from web_plan import Choice, View, choose


@dataclass(frozen=True)
class State:
    target: Target
    generation: str
    controls: tuple[str, ...]
    display: str
    expression: str
    phase: str
    active: bool
    standard: bool
    modal: bool


class ControlAdapter(Protocol):
    def observe(self, target: Target) -> State:
        """Return normalized state for the pinned window or fail on identity drift."""
        ...

    def invoke(self, expected: State, control: str, stop) -> None:
        """Atomically recheck identity, focus, state and Stop before invoking a unique enabled button."""
        ...


OPS = {"+":("plusButton",add),"-":("minusButton",sub),"*":("multiplyButton",mul)}
WORDS = {"plus":"+","minus":"-","times":"*","into":"*","multiplied by":"*"}
ALLOWED = frozenset([f"num{i}Button" for i in range(10)]+[v[0] for v in OPS.values()]+["equalButton"])


def arithmetic(goal):
    # Local speech can emit words in one turn and digits in the next.
    numbers = "one two three four five six seven eight nine".split()
    goal = " ".join(str(numbers.index(token)+1) if token in numbers else token
                    for token in goal.lower().strip().rstrip("?.!").split())
    match = re.fullmatch(
        r"(?:please )?(?:(?:open|launch|start) calculator (?:and|then) )?(?:calculate|compute|what is|calculator,?|use calculator (?:to compute|to calculate)) "
        r"([1-9][0-9]{0,2}) *(plus|minus|times|into|multiplied by|[+*-]) *([1-9][0-9]{0,2})"
        r"(?: in calculator)?[?.]?", " ".join(goal.lower().split()))
    if not match:
        return None
    left,op,right = match.groups()
    return left,WORDS.get(op,op),right


class Calculation:
    """One reviewed expression. A failed or uncertain invocation cannot be replayed."""
    def __init__(self, goal, target, adapter:ControlAdapter, stop):
        expression = arithmetic(goal)
        if not expression or target.title!="calculator" or target.pid<=0 or target.handle<=0:
            raise AssistantError("Need a verified Calculator and one supported integer expression.")
        self.goal,self.expression = goal,expression
        self.adapter,self.stop,self.target = adapter,stop,target
        self.deadline = time.monotonic()+45
        self.used = False
        self.initial = self.observe()
        if self.initial.display!="0" or self.initial.expression or self.initial.phase!="start":
            raise AssistantError("Use a new empty Calculator. Existing calculations are never cleared.")

    def guard(self):
        if self.stop.is_set() or time.monotonic()>=self.deadline:
            raise AssistantError("Calculation stopped or expired.")

    def observe(self):
        self.guard()
        state = self.adapter.observe(self.target)
        self.guard()
        if (state.target!=self.target or not state.generation or not state.active
                or not state.standard or state.modal or len(set(state.controls))!=len(state.controls)
                or not set(state.controls)<=ALLOWED):
            raise AssistantError("Unverified window, mode or control set.")
        return state

    def steps(self):
        left,op,right = self.expression
        for i,digit in enumerate(left,1):
            yield f"num{digit}Button",left[:i],""
        yield OPS[op][0],left,left+op
        for i,digit in enumerate(right,1):
            yield f"num{digit}Button",right[:i],left+op
        yield "equalButton",str(OPS[op][1](int(left),int(right))),left+op+right+"="

    def summary(self):
        return (f"Calculator PID {self.target.pid}: {''.join(self.expression)}. "
                f"{len(tuple(self.steps()))} button presses, once within 45 seconds.")

    def run(self,approved,progress,planner=choose):
        if self.used:
            raise AssistantError("Review already consumed.")
        self.used = True
        if approved is not True:
            raise AssistantError("Calculation declined.")
        before = self.initial
        steps = tuple(self.steps())
        if any(button not in before.controls for button,_,_ in steps):
            raise AssistantError("A required control is missing.")
        for index,(button,display,expression) in enumerate(steps):
            if self.observe()!=before:
                raise AssistantError("Window changed since review.")
            if button in {item[0] for item in OPS.values()}:
                # Only local, normalized state goes to the selector. Never send UI labels or titles.
                choices = (Choice("invoke",button),Choice("blocked","Unsupported"))
                view = View("calculator",0,(),"",0,0,"Standard. Display "+before.display,())
                selected = planner(self.goal,view,choices,tuple(s[0] for s in steps[:index]),self.stop)
                if selected!=choices[0]:
                    raise AssistantError("Operation outside reviewed scope.")
            progress(index,len(steps),button)
            if self.observe()!=before:
                raise AssistantError("Target changed before invocation.")
            self.adapter.invoke(before,button,self.stop)
            end = time.monotonic()+1.5
            while True:
                after = self.observe()
                if (after.generation!=before.generation or after.controls!=before.controls):
                    raise AssistantError("Control set changed.")
                phase = "result" if button=="equalButton" else "entry" if button.startswith("num") else "operator"
                # Equal left/right digits can leave the Calculator accessibility
                # display indistinguishable from the operator phase. Accept only
                # the exact expected observable state after this single invocation;
                # the final expression and result must still be verified.
                equivalent_right = (phase == "entry" and before.phase == "operator"
                                    and after == before and after.display == display
                                    and after.expression == expression)
                if (after.display,after.expression,after.phase)==(display,expression,phase) or equivalent_right:
                    before = after
                    break
                if after!=before or time.monotonic()>=end or self.stop.wait(.025):
                    raise AssistantError("Result unconfirmed. Never retry blindly.")
        if self.observe()!=before:
            raise AssistantError("Result changed.")
        return before.display
