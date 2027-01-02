"""A time-limited, opt-in conversation owns its audio, tabs and volatile memory."""
import re
import time
import threading

import desktop_control as dc
import microphone
from browser_live import Edge
from session_voice import Audio
from command_language import arithmetic
from voice_tasks import Clarify, Memory, VoiceBrowser, plan, local_answer
from web_plan import AssistantError

STOP=re.compile(r"(?i)(?:(?:hey[, ]+)?stark[, ]+)?(?:(?:please|kindly) )?(?:stop|cancel|stop listening|end (?:the )?(?:session|conversation)|goodbye|that's all)(?:,? please)?[.!?]?")
SLEEP=re.compile(r"(?i)(?:go (?:back )?to sleep|stand by)[.!?]?")


class Session:
    def __init__(self,scope,owner,stop,post,*,paired=None):
        self.scope=scope
        self.owner=owner
        self.stop=stop
        self.post=post
        self.stamp=dc.last_input()
        self.deadline=time.monotonic()+300
        self.memory=Memory()
        self.launch_review=None
        self.audio=Audio(stop,self.indicate)
        self.device=self.audio.device=microphone.default_input()
        self.check_device_at=0
        self.cut=self.audio.cut
        self.audio.interrupt=scope.interrupt
        self.audio.halt=self.halt
        self.paired=paired
        self.browser=None
        self.moving=False
        self.sleeping=False
        self.turns=0
        self.remaining=20
        self.launcher=owner
        self.reason="Session ended. Microphone off."

    def halt(self,reason):
        if not self.stop.is_set():
            self.reason=reason
            self.stop.set()

    def monitor(self):
        # Also called by the GUI while a local recognizer or page is busy.
        if self.stop.is_set():
            return
        if self.device is not None and time.monotonic()>=self.check_device_at:
            self.check_device_at=time.monotonic()+.25
            if microphone.default_input()!=self.device:
                self.halt(microphone.CHANGED)
                return
        if time.monotonic()>=self.deadline:
            self.halt("Voice permission expired. Microphone off.")
        elif not self.sleeping:
            if dc.last_input()!=self.stamp:
                self.halt("Manual takeover. Check the last action.")
            elif not self.moving and dc.foreground()!=self.owner:
                self.halt("Focus changed. Voice control stopped.")

    def guard(self):
        self.monitor()
        if self.stop.is_set():
            raise AssistantError("Stopped.")

    def indicate(self,mode):
        # Do not open a microphone until the visible Tk indicator has painted.
        ack=threading.Event()
        self.post("mic",(mode,ack))
        if mode not in ("off","decode"):
            until=time.monotonic()+2
            while not ack.wait(.02):
                self.guard()
                if time.monotonic()>until:
                    raise AssistantError("Microphone indicator unavailable.")
            self.guard()

    def say(self,text,*,progress=False):
        self.guard()
        if not progress:
            self.audio.wait()
            self.guard()
            if self.cut.is_set():
                return
        self.post("progress" if progress else "answer",text)
        self.audio.say(text,background=progress)
        self.guard()

    def awaken(self):
        self.sleeping=True
        self.post("progress","Waiting locally for Hey Stark. Say it separately.")
        if not self.audio.wake() or self.stop.is_set():
            self.halt("Wake listening ended.")
            return
        self.stamp=dc.last_input()
        self.owner=dc.foreground()
        self.sleeping=False
        self.guard()
        self.say("Yes?")

    def desktop(self,item):
        i,text=item
        target=self.scope.windows[i]
        task=dc.plan(text)
        if not task or task.windows!=(target,):
            raise AssistantError("Approved window changed.")
        if self.owner not in (self.launcher,*(w.hwnd for w in self.scope.windows)):
            raise AssistantError("Another app has focus. Review again.")
        self.guard()
        self.moving=True
        try:
            result=dc.run(task,self.owner,self.stamp,self.stop,lambda message:self.post("progress",message))
            if dc.foreground()!=target.hwnd:
                raise AssistantError("Focus changed.")
            self.owner=target.hwnd
        finally:
            self.moving=False
        self.guard()
        self.post("detail",result)
        if "goal verified in" not in result:
            raise AssistantError("Goal not verified.")
        last=result.split(". ",1)[1].split(" / ")[-1].rstrip(".")
        verb,_,label=last.partition(" ")
        if verb=="focus":
            return "The search field is ready in "+target.title+"."
        if verb in ("check","uncheck"):
            return label+" is "+("on." if verb=="check" else "off.")
        return target.title+" is showing "+label+"."

    def handle(self,text):
        self.launch_review=None
        try:
            actions=plan(text,self.scope,self.memory)
        except AssistantError as error:
            if isinstance(error,Clarify):
                raise
            raise Clarify("I couldn't safely interpret that. Please rephrase.") from error
        self.guard()
        answers=[]
        for action in actions:
            if answers:
                self.audio.wait()
            self.guard()
            if self.cut.is_set():
                break
            kind,value=action.kind,action.payload
            context=None
            if kind=="chrome_review":
                self.launch_review=value
                return "I'll turn off the microphone. Check the destination and approve Open Chrome."
            if kind=="review":
                self.launch_review=value
                return "To open "+value[5:]+", say review launch. I'll turn off the mic and show the plan for approval."
            if kind=="reply":
                if self.browser and not self.memory.results:
                    self.browser.previous=None
                return value
            if kind=="desktop":
                self.say("Checking the window.",progress=True)
                context=value[0]
                answer=self.desktop(value)
            elif kind=="browser":
                if not self.browser:
                    raise Clarify("No approved browser.")
                self.say("Checking the page.",progress=True)
                context="browser"
                try:
                    answer=self.browser.perform(value)
                except Clarify as exc:
                    if answers:
                        raise AssistantError("Some steps completed. Check the last result.") from exc
                    raise
            elif kind=="chat":
                self.say("Let me think.",progress=True)
                try:
                    answer=local_answer(value,self.memory,self.stop)
                except Exception:
                    self.guard()
                    raise Clarify("I couldn't reach a usable answer from local Ollama. Check the local model. We can still chat or do maths.")
            elif kind=="number":
                answer="That's "+str(value)+"."
            elif kind=="answer":
                answer=value
            else:
                raise AssistantError("Unknown task.")
            self.guard()
            self.memory.number=value if kind=="number" else None
            self.memory.remember(answer,context)
            self.post("detail",answer)
            answers.append(answer)
        return " ".join(answers)[:380]

    def mic_check(self):
        """A user-operated dry run. No task dispatcher, tab or model chat."""
        report=None
        try:
            self.guard()
            db,wake=self.audio.calibrate()
            self.guard()
            text=self.audio.listen(9,mode="test")
            self.guard()
            if STOP.fullmatch(text):
                self.halt("Mic check stopped.")
                return
            good=arithmetic(text)==("7","*","6")
            report=(self.audio.floor,self.audio.alternate,
                    f"{self.audio.rate} Hz. Speech {db} dB above room. Wake {'passed' if wake else 'missed'}. "
                    f"Command {'passed' if good else 'missed'}. Mic off. "
                    +("Calibrated until exit." if good and wake else "Check input and try again."),
                    good and wake)
        except AssistantError as error:
            if not self.stop.is_set():
                self.reason=str(error)
        except Exception as error:
            if not self.stop.is_set():
                self.reason=str(microphone.explain(error))+" Mic off."
        finally:
            if report and not self.stop.is_set():
                self.post("checked",report)
            else:
                self.post("done",self.reason)

    def run(self):
        failures=0
        try:
            self.guard()
            if self.scope.shared or self.scope.site:
                if self.scope.shared:
                    if self.paired is None or self.paired.stop is not self.stop:
                        raise AssistantError("A fresh tab pairing is required.")
                    transport=self.paired
                else:
                    transport=Edge(self.scope.site,self.stop,headless=True)
                self.browser=VoiceBrowser(transport)
                self.post("progress","Checking the approved public page.")
                self.browser.begin(paired=self.scope.shared)
                self.guard()
            if self.scope.wake:
                self.awaken()
            else:
                self.say("I'm listening.")
            while self.turns<self.remaining and not self.stop.is_set():
                self.guard()
                seconds=min(12,int(self.deadline-time.monotonic()))
                if seconds<1:
                    break
                try:
                    text=self.audio.listen(seconds).strip()
                except Exception as error:
                    self.guard()
                    if isinstance(error,AssistantError):
                        self.halt(str(error))
                        break
                    issue=microphone.explain(error)
                    failures+=1
                    if not issue.retry or failures>=2:
                        self.halt(str(issue)+" Mic off.")
                        break
                    self.say(str(issue))
                    self.turns+=1
                    continue
                self.guard()
                failures=0
                if STOP.fullmatch(text):
                    self.halt("Stopped. Conversation cleared.")
                    break
                if not text or SLEEP.fullmatch(text):
                    if not self.scope.wake:
                        if not text:
                            self.reason="No speech detected. Mic off. Try Mic check in Settings, then speak when Listening appears."
                        break
                    self.launch_review=None
                    self.awaken()
                    continue
                self.turns+=1
                self.post("heard",text)
                if self.launch_review and re.fullmatch(r"(?i)review launch[.!?]?",text):
                    self.guard()
                    self.post("launch_review",self.launch_review)
                    break
                try:
                    answer=self.handle(text)
                except Clarify as exc:
                    answer=str(exc)
                self.say(answer)
                if self.launch_review:
                    from chrome_launch import parse_launch
                    if parse_launch(self.launch_review):
                        self.guard()
                        self.post("launch_review",self.launch_review)
                        break
        except Exception:
            if not self.stop.is_set():
                self.reason="Session paused. Check the window, tab and local speech devices. No automatic retry."
                try:
                    self.say("I've paused. Check the last step.")
                except Exception:
                    pass
        finally:
            self.stop.set()
            self.launch_review=None
            self.memory.clear()
            if self.browser:
                self.browser.previous=None
            try:
                if self.browser:
                    self.browser.agent.close()
                elif self.paired:
                    self.paired.close()
            finally:
                self.post("done",self.reason)
