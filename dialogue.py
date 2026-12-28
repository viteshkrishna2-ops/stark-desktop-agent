"""Session-local conversational continuity. No personal disk history or new authority."""
import re
from dataclasses import dataclass
from calculator_controls import arithmetic
from local_assistant import AssistantError

RETRY = re.compile(r"(?i)(?:please )?(?:retry(?: it| that)?|try again|do it again|repeat(?: it| that)?|run it again)[.!?]?$")
ASK_RESULT = re.compile(r"(?i)(?:what (?:is|was) (?:the |its )?(?:result|answer)|(?:show|tell) me (?:the |its )?(?:result|answer))[.!?]?$")

@dataclass
class Dialogue:
    goal: str = ""
    result: str = ""
    attempted: bool = False

    def resolve(self, text):
        text=text.strip()
        if RETRY.fullmatch(text):
            if not self.goal:
                raise AssistantError("No previous task in this Stark session. Say the full task once.")
            if self.attempted and not arithmetic(self.goal):
                raise AssistantError("Earlier actions may have completed. Review them before repeating a task.")
            return self.goal
        if ASK_RESULT.fullmatch(text):
            if self.result:
                return self.result
            raise AssistantError("No verified result from the previous task.")
        if re.fullmatch(r"(?i)(?:now |also )?(?:find|look for|search for) .+ (?:there|on that site)[.!?]?",text):
            from site_search import parse_site
            old=parse_site(self.goal)
            if old:
                query=re.sub(r"(?i)^(?:now |also )?","",text)
                query=re.sub(r"(?i) (?:there|on that site)[.!?]?$","",query)
                via="open "+old.link+" then " if old.link else ""
                return "On "+old.url+" "+via+query
        if arithmetic(self.goal):
            # Only carry the Calculator destination into another exact expression.
            follow = re.sub(r"(?i)^(?:and |now |then |what about )+", "", text)
            if arithmetic("calculate "+follow):
                return "calculate "+follow
        return text

    def set_goal(self, goal):
        self.goal=goal
        self.result=""
        self.attempted=False

    def started(self):
        self.attempted=True

    def finished(self, message):
        # Only explicit observed results may be answered conversationally.
        if message.startswith(("Calculator result verified:","Page match from https://")) or re.fullmatch(r"\d+/\d+ verified\. No further actions\.",message):
            self.result=message
