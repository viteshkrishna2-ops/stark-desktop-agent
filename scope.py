"""Short lived grants for deterministic practice pages only."""
from dataclasses import dataclass
import time
from local_assistant import AssistantError

BROWSER_KINDS = {"browser", "show", "tab", "preview", "fill", "scroll"}
SAFE_NOTES = ("Shopping list", "Milk", "Bread", "Hello", "Local test")
LIMIT = 8
SECONDS = 90


def check_steps(steps):
    if not 1 <= len(steps) <= LIMIT:
        raise AssistantError("Task review allows 1 to 8 practice steps.")
    for step in steps:
        if step.value not in {"tab": ("guide",), "show": ("guide","notes"),
                              "scroll": ("up","down"), "preview": ("Preview",),
                              "fill": SAFE_NOTES}.get(step.kind, ()):
            raise AssistantError("Outside practice scope. Use separate review. No sensitive data or submissions.")


@dataclass
class Grant:
    owner: object
    instance: object
    steps: tuple
    index: int
    expected: object
    stop: object
    deadline: float
    revoked: bool = False

    @classmethod
    def issue(cls, flow, stop):
        remaining = flow.steps[flow.index:]
        check_steps(remaining)
        if (stop.is_set() or not flow.browser or flow.index != 1 or not flow.review
                or flow.steps[0].kind != "browser" or flow.review[1] != flow.browser_state
                or flow.browser_state is None or flow.browser_state.tab != "notes"
                or flow.browser_state.text or flow.browser_state.preview):
            raise AssistantError("A new verified practice session is required.")
        return cls(flow, flow.browser, flow.steps, flow.index, flow.browser_state,
                   stop, time.monotonic() + SECONDS)

    def authorized(self):
        flow = self.owner
        return (not self.revoked and not self.stop.is_set() and time.monotonic() < self.deadline
                and flow.browser is self.instance and flow.steps == self.steps
                and flow.index == self.index and self.index < len(self.steps)
                and flow.review == (self.steps[self.index], self.expected)
                and flow.browser_state == self.expected)

    def run_one(self):
        if not self.authorized():
            self.revoked = True
            raise AssistantError("Task approval expired or state changed.")
        flow = self.owner
        try:
            flow.approve(None, self, False)
            self.index += 1
            self.expected = flow.browser_state
            if self.index == len(self.steps):
                self.revoked = True
        except Exception:
            self.revoked = True
            raise

    def is_set(self):
        return (self.revoked or self.stop.is_set() or time.monotonic() >= self.deadline
                or self.owner.browser is not self.instance or self.owner.steps != self.steps)
