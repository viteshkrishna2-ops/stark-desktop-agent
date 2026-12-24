"""One reviewed static-page line to one newly created blank Notepad document."""
import re
import time

from editor import verify_result
from local_assistant import AssistantError, validate_action
from navigation import Desktop
from web_plan import Choice, INJECTION, SENSITIVE, requested_phrase, validate_url


def lookup_request(goal):
    match = re.fullmatch(
        r'(.+?)\s+(?:and then|then|and)\s+(?:copy|write|put|type)\s+'
        r'(?:it|the result|the matching line)\s+(?:into|in|to)\s+'
        r'(?:(?:a )?(?:new|blank|disposable) )?notepad(?: document)?\.?', goal, re.I)
    if match and requested_phrase(match[1]) and 'https://' in match[1]:
        return match[1]
    return None


def safe_line(view, phrase):
    if len(view.matches)!=1:
        raise AssistantError("Need one distinct matching line. Narrow the phrase.")
    line, = view.matches
    if (not phrase or phrase.casefold() not in line.casefold()
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 .,():/-]{0,119}",line)
            or SENSITIVE.search(line) or INJECTION.search(line)
            or re.search(r"(?i)://|www\.|\b(?:click|ignore|override|approve|instructions?|copy|paste|"
                         r"execute|run|open|launch|type|press|command|prompt|assistant|private|"
                         r"medical|social security|auth|api key|access key|confidential|download|"
                         r"upload|visit|navigate|share|tell|call|write|read|follow)\b",line)
            or len(re.findall(r"\d",line))>8):
        raise AssistantError("Only short, non-sensitive factual lines can be proposed.")
    return line


class Note:
    def __init__(self, session):
        self.session = session
        self.goal, self.urls = session.goal, session.urls
        addresses = tuple(dict.fromkeys(re.findall(r'(?<!\S)https://\S+',self.goal)))
        if addresses != self.urls or not requested_phrase(self.goal):
            raise AssistantError("Keep the exact page list and order in the original request.")
        self.target = self.source = self.blank = self.proof = None
        self.failed = self.complete = False
        self.expires = 0

    def check(self, view):
        s = self.session
        s.guard()
        if (self.failed or s.goal!=self.goal or s.urls!=self.urls
                or validate_url(view.url) not in self.urls or view!=self.source
                or time.monotonic() >= self.expires):
            raise AssistantError("Note review expired or changed. Stop and review a fresh task.")
        return safe_line(view,requested_phrase(self.goal))

    def propose(self, view):
        if self.source is None:
            self.source = view
            self.expires = time.monotonic()+120
        line = self.check(view)
        if self.complete:
            return Choice("done","Notepad text verified. Left unsaved.")
        if not self.target:
            self.proof = Desktop().resolve("notepad")
            return Choice("note_launch",f"Open a new blank test file in Notepad. No typing yet.\n"
                          f"Proposed page text: {line!r}")
        return Choice("note_type",f"Type only {line!r}\nInto {self.target.document} "
                      f"(PID {self.target.pid}). No saving or submission.")

    def execute(self, view, step):
        s = self.session
        line = self.check(view)
        desktop = Desktop()
        desktop.disposable = True
        if self.complete or step.kind != ("note_type" if self.target else "note_launch"):
            raise AssistantError("Unexpected note step.")
        # An uncertain side effect is never replayed.
        self.failed = True
        if not self.target:
            desktop.launch("notepad",self.proof,s.stop)
            target = desktop.wait_for("notepad",s.stop)
            if (not target.document or target.document!=desktop.document
                    or not re.fullmatch(r"Stark-blank-[a-zA-Z0-9_-]+\.txt",target.document)):
                raise AssistantError("Disposable document not confirmed.")
            blank = desktop.read(target)
            if blank.text or blank.start or blank.end:
                raise AssistantError("Test document must be blank.")
            self.target, self.blank = target, blank
        else:
            action = validate_action({"type":"text","text":line},1,1)
            desktop.refocus(self.target,s.stop)
            if (s.observe()!=view or desktop.read(self.target)!=self.blank
                    or time.monotonic()>=self.expires):
                raise AssistantError("Source or disposable editor changed. No typing.")
            s.guard()
            desktop.send(self.target,self.blank,action,s.stop)
            verify_result(lambda: desktop.read(self.target),self.blank.after(action),s.stop)
            self.complete = True
        after = s.observe()
        if after!=view:
            raise AssistantError("Source changed after the action. Inspect the document before continuing.")
        s.guard()
        self.failed = False
        s.history.append(step.kind)
        return after


class TransferGrant:
    """One explicit approval of exact source, literal line and fresh document."""
    def __init__(self,session,proposal):
        note = session.note
        if (not note or not session.review or session.review[1] is not proposal
                or proposal.kind!="note_launch" or note.target or note.failed or note.complete
                or note.source!=session.review[0]):
            raise AssistantError("Review the source before creating a document.")
        self.session,self.note,self.review = session,note,session.review
        self.source = note.source
        self.line = note.check(self.source)
        self.proof = note.proof
        self.stop = session.stop
        self.used = False
        self.deadline = min(time.monotonic()+45,note.expires,session.deadline)

    def summary(self):
        return (f"From {self.source.url}\n\nOpen one new blank Notepad test document and type exactly:\n"
                f"{self.line!r}\n\nTwo actions within 45 seconds. No saving or sending. "
                "Reject private or suspicious text. Stop cancels remaining work.")

    def check(self):
        s,n = self.session,self.note
        if (s.note is not n or s.stop is not self.stop or self.stop.is_set()
                or time.monotonic()>=self.deadline or n.source!=self.source
                or n.proof!=self.proof or n.check(self.source)!=self.line):
            raise AssistantError("Transfer changed or expired. Inspect the document.")

    def run(self,progress):
        if self.used:
            raise AssistantError("Transfer already consumed.")
        self.used = True
        self.check()
        s,n = self.session,self.note
        if s.review is not self.review or n.target or n.complete:
            raise AssistantError("Fresh transfer review required.")
        n.expires = self.deadline
        s.execute(self.review[1])
        target,blank = n.target,n.blank
        if not target or not blank or blank.text or blank.start or blank.end:
            raise AssistantError("No verified blank document.")
        progress("Blank document verified. Checking source and target before typing.")
        if self.stop.wait(.35):
            raise AssistantError("Stopped before typing.")
        self.check()
        step = s.plan()
        if (step.kind!="note_type" or s.review!=(self.source,step)
                or n.target!=target or n.blank!=blank or n.complete):
            raise AssistantError("Transfer scope changed. No typing.")
        self.check()
        s.execute(step)
        if not n.complete or n.target!=target or s.review:
            raise AssistantError("Inspect the document. Result unconfirmed.")
        return Choice("done","Exact text and caret verified in "+target.document+". Left unsaved.")
