"""Session-local conversational continuity. No personal disk history or new authority."""
import re
from chrome_launch import parse_launch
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
        if parse_launch(text):
            return text
        if re.search(r"(?i)\bwhats?\s*app\b",text):
            raise AssistantError("WhatsApp account access and messaging are unavailable. Nothing opened or sent.")
        from site_search import followup
        next_search=followup(text,self.goal)
        if next_search:
            return next_search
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
        launch=parse_launch(self.goal)
        if launch and message==launch.result():
            self.result=message
            return
        control=re.fullmatch(r"([1-9]|10)/\1 verified in (?:1 window|[23] windows)\. "
                             r"(?:changed|already|visible|ocr)(?:, (?:changed|already|visible|ocr))*\.",message)
        if re.fullmatch(r"([123])/\1 goals? verified in (?:1 window|[23] windows)\. [A-Za-z0-9 ()_./-]{1,755}\.",message):
            self.result=message
            return
        if control or message.startswith(("Verified Notepad draft:\n","Saved and verified ","Calculator result verified:","Page match from https://")) or re.fullmatch(r"\d+/\d+ verified\. No further actions\.",message):
            self.result=message
