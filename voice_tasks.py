"""Interpret short conversational goals without extending an approved scope."""
from collections import deque
from dataclasses import dataclass
from datetime import datetime
import http.client
from local_assistant import final_content
from model_profile import chat
import json
import operator
import re
import socket
import threading

import desktop_control as dc
from desktop_goals import Objective
from command_language import arithmetic, request, direct_launch
from chrome_launch import parse_launch
from browser_agent import Agent, MANUAL, PRIVATE, MissingControl, parse as browser_parse
from web_plan import AssistantError, ENDPOINT, INJECTION, MODEL, SENSITIVE
from runtime import check_model, start_server


class Clarify(AssistantError):
    """Nothing was dispatched. The next utterance is a new request."""


@dataclass(frozen=True)
class Scope:
    windows: tuple=()
    site: str=""
    shared: bool=False
    wake: bool=False
    chat: bool=False
    interrupt: bool=False


@dataclass(frozen=True)
class Action:
    kind: str
    payload: object


class Memory:
    def __init__(self):
        self.clear()

    def clear(self):
        self.results=deque(maxlen=8)
        self.context=None
        self.number=None
        self.questions=deque(maxlen=2)

    def remember(self,answer,context=None):
        self.results.append(answer)
        self.context=context

    def recall(self,text):
        if re.fullmatch(r"(?i)(?:forget (?:that|everything|my tasks|our conversation)|clear (?:your |task )?memory)",text):
            self.clear()
            return "I've cleared this session's task memory."
        if re.fullmatch(r"(?i)(?:what (?:have we done|did (?:we|you) do)|recap(?: the session)?|catch me up)",text):
            return " ".join(list(self.results)[-3:])[:360] or "No completed tasks yet."
        if re.fullmatch(r"(?i)(?:what (?:did you (?:say|find)|was (?:the |my |that |the last )?(?:answer|result)|was that)|"
                        r"repeat(?: that| the answer| it)?|(?:say|tell me|read) (?:it |that )?(?:once )?again|"
                        r"read (?:that|it) back|once (?:again|more))",text):
            return self.results[-1] if self.results else "No completed result in this session."
        if re.fullmatch(r"(?i)(?:and )?(?:what (?:came|was) )?before that",text):
            return self.results[-2] if len(self.results)>1 else "There isn't an earlier result."


def compute(text,previous):
    text=re.sub(r"(?i)^tell me,? (?=what|how much)","",text)
    expression=arithmetic(text) or arithmetic("calculate "+text)
    if expression:
        a,op,b=expression
        return {"+":operator.add,"-":operator.sub,"*":operator.mul}[op](int(a),int(b))
    ref=r"(?:it|that|this|the (?:result|answer))"
    match=re.fullmatch(rf"(?i)(?:and )?(?:add (.+?)(?: to {ref})?|subtract (.+?)(?: from {ref})?|"
                       rf"multiply (?:{ref} )?by (.+?)|(?:{ref} )?(plus|minus|times|into) (.+)|"
                       rf"(double|triple) {ref})",text)
    if match and previous is not None:
        from command_language import operand
        if match[6]:
            return previous*(2 if match[6].lower()=="double" else 3)
        amount=operand((match[1] or match[2] or match[3] or match[5]).lower())
        if amount:
            symbol=(match[4] or ("plus" if match[1] else "minus" if match[2] else "times")).lower()
            return {"plus":operator.add,"minus":operator.sub,"times":operator.mul,
                    "into":operator.mul}[symbol](previous,int(amount))


def _ask(text,questions,stop):
    # The model is an answer source only. No control data, tab text or tools.
    try:
        check_model(ENDPOINT,MODEL)
    except ConnectionRefusedError:
        if stop.is_set():
            raise AssistantError("Stopped.")
        start_server()
        for _ in range(4):
            if stop.wait(.45):
                raise AssistantError("Stopped.")
            try:
                check_model(ENDPOINT,MODEL)
                break
            except (ConnectionRefusedError,TimeoutError):
                continue
        else:
            raise AssistantError("Local service did not finish starting.")
    if stop.is_set():
        raise AssistantError("Stopped.")
    messages=[{"role":"system","content":
        "Answer the spoken question briefly in plain English, at most two sentences. "
        "You have no tools or live data. Never say you performed any action."}]
    for question,answer in questions:
        messages.extend([{"role":"user","content":question},{"role":"assistant","content":answer}])
    messages.append({"role":"user","content":text})
    body={"model":MODEL,"stream":False,"messages":messages,"keep_alive":"2m",
          "options":{"temperature":0,"num_predict":72,"num_ctx":2048}}
    conn=http.client.HTTPConnection("127.0.0.1",11434,timeout=50)
    finished=threading.Event()
    def interrupt():
        while not finished.wait(.04):
            if stop.is_set() and conn.sock:
                try:
                    conn.sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                return
    threading.Thread(target=interrupt,daemon=True).start()
    try:
        if stop.is_set():
            raise AssistantError("Stopped.")
        conn.request("POST","/api/chat",json.dumps(chat(body)),{"Content-Type":"application/json"})
        response=conn.getresponse()
        if response.status!=200:
            raise AssistantError("Local model unavailable.")
        data=json.loads(response.read(32768))
        answer=" ".join(final_content(data).split())[:300]
        if not answer or stop.is_set() or INJECTION.search(answer) or PRIVATE.search(answer):
            raise AssistantError("No safe answer.")
        return answer
    finally:
        finished.set()
        conn.close()


def local_answer(text,memory,stop):
    if stop.is_set():
        raise AssistantError("Stopped.")
    # Reuse only the last identical definition in this conversation. A repeat
    # should not evict the previous exchange or alter the model's lease.
    if (memory.questions and memory.questions[-1][0]==text and
            re.fullmatch(r"(?i)(?:what is an?|define) [a-z][a-z-]*(?: [a-z][a-z-]*){0,4}",text)):
        return memory.questions[-1][1]
    # A slow loopback server must not hold the microphone, launcher or Stop.
    from concurrent.futures import Future
    reply=Future()
    questions=tuple(memory.questions)
    def work():
        try:
            reply.set_result(_ask(text,questions,stop))
        except Exception as exc:
            reply.set_exception(exc)
    threading.Thread(target=work,daemon=True).start()
    while not reply.done():
        if stop.wait(.025):
            raise AssistantError("Stopped.")
    answer=reply.result()
    if stop.is_set():
        raise AssistantError("Stopped.")
    memory.questions.append((text,answer))
    return answer


def conversation(text,memory,scope):
    recalled=memory.recall(text)
    if recalled:
        return Action("reply",recalled)
    lower=text.lower()
    # Full greetings only. Sound-alikes never wake Stark or authorize a command.
    social=lower.replace(",","").strip()
    if re.fullmatch(r"(?:hi|hey|hello|good morning|good afternoon|good evening)(?: stark)?|(?:hi|high) stock",social):
        return Action("reply","Hi! How's your day going?")
    if social in ("how are you","how are you doing","how's it going","how are you stark","what's up"):
        return Action("reply","I'm doing well, thanks for asking. How about you?")
    if social in ("are you there","can you hear me","hear me","are you listening","can you hear me stark","hear me stark"):
        return Action("reply","Yes, I can hear you.")
    if re.fullmatch(r"(?:(?:i'm|i am|doing|i'm doing) )?(?:good|fine|great|well|pretty good)(?: thanks| thank you)?",social):
        return Action("reply","Glad to hear it. What's been going well?")
    if social in ("i'm tired","i am tired","it's been a long day","i had a rough day"):
        return Action("reply","That sounds tiring. Want to talk about what happened?")
    if social in ("thanks","thank you","thanks stark","thank you stark"):
        return Action("reply","You're welcome.")
    if social in ("let's talk","talk to me","let's chat","just chatting","i want to talk"):
        return Action("reply","Of course. What's on your mind?")
    if social in ("who are you","what's your name","what is your name"):
        return Action("reply","I'm Stark, your local voice assistant.")
    if lower in ("help","what can you do","what can i ask","what is approved"):
        return Action("reply","I can answer questions, do arithmetic, and recall recent results."+
            (" Ask me to show a view in an approved window." if scope.windows else "")+
            (" Ask me to find text in the browser." if scope.site or scope.shared else ""))
    if lower in ("what time is it","what's the time","what is the time","time"):
        return Action("answer",datetime.now().strftime("It's %I:%M %p."))
    if lower in ("what day is it","what is today's date","what's today's date","what is the date"):
        return Action("answer",datetime.now().strftime("Today is %A, %B %d."))
    number=compute(text,memory.number)
    if number is not None:
        if abs(number)>10**12:
            raise Clarify("Please use smaller numbers.")
        return Action("number",number)


BAD=re.compile(r"(?i)\b(?:never|not|don't|do not|unless|except|instead|without|avoid|skip|if|"
               r"password|remember|ignore|override|type|fill|enter|paste|write|share|install|"
               r"pay|send|submit|delete|remove|purchase|post|transfer|launch|message|login|sign in)\b")
BROWSER=r"(?:(?:the |my )?(?:browser|web page|(?:shared |selected |current )?tab))"
FOLLOW=r"(?i)^(?:(?:and |now )?(?:what about|how about|show me|take me to|look for|find) )(.+?)(?: there| as well| also)?"


def plan(text,scope,memory):
    text=request(text).strip().rstrip(" .!?").replace("’","'")
    text=re.sub(r"(?i)^(?:and[, ]+(?:now[, ]+)?)?(?:kindly[, ]+)?","",text)
    text=re.sub(r"(?i),? (?:please|kindly)$","",text)
    text=re.sub(r"(?i)^(?:do the same for|show me the same for|can i (?:also )?see) ","show me ",text)
    if memory.context=="browser":
        text=re.sub(r"(?i)^(?:go |take me |bring me )?back to ((?:the )?(?:first|second|third|fourth|fifth) (?:tab|one))$",
                    lambda m:"switch to "+re.sub(r"(?i) one$"," tab",m[1]),text)
        if re.fullmatch(r"(?i)(?:(?:go|take me|switch) )?back(?: to (?:the )?(?:last|previous) tab)?",text):
            text="switch to previous tab"
    if not text or len(text)>380 or not text.isprintable():
        raise Clarify("Please give me a shorter request.")
    basic=conversation(text,memory,scope)
    if basic:
        return (basic,)
    if parse_launch(text):
        return (Action("chrome_review",text),)
    if re.search(r"(?i)\b(?:chrome|whats?\s*app)\b",text):
        raise Clarify("Please name just one destination, such as open WhatsApp Web in Chrome. No account or message access.")
    launch=direct_launch(text)
    if launch:
        return (Action("review",launch),)
    if BAD.search(text) or INJECTION.search(text) or PRIVATE.search(text) or MANUAL.search(text):
        raise Clarify("That needs manual review. No new action taken.")
    parts=re.split(r"(?i)[,.]? (?:and then|then|after that),? ",text)
    if not 1<=len(parts)<=4:
        raise Clarify("Give me up to four short steps.")
    actions=[]
    context=memory.context
    for part in parts:
        part=part.strip(" .,")
        if not part:
            raise Clarify("Please repeat the last step.")
        web=re.fullmatch(rf"(?:in|on|using) {BROWSER},? (.+)|(.+?) (?:in|on|using) {BROWSER}",part,re.I)
        app=None
        for i,w in enumerate(scope.windows):
            if (re.search(r"(?:^| )(?:in|inside|using) (?:the window )?"+re.escape(w.title)+r"(?:,| |$)",part,re.I)
                    or re.match("get "+re.escape(w.title)+" ready ",part,re.I)):
                app=i
                break
        follow=re.fullmatch(FOLLOW,part)
        browser_only=re.match(r"(?i)^(?:find |look for |scroll |switch |return to |go (?:back )?to (?:the )?\w+ tab\b|open |observe|inspect|read the title|what page is this|what(?: is|'s) on (?:the |this )?(?:page|tab))",part)
        use_web=(web or (app is None and (browser_only or context=="browser" and follow)))
        if use_web:
            if not (scope.site or scope.shared):
                raise Clarify("No browser tab was approved for this conversation.")
            clause=(web[1] or web[2]) if web else part
            if re.fullmatch(r"(?i)(?:what(?: is|'s) on (?:the |this )?(?:page|tab)|what page is this|read the title)",clause):
                clause="observe"
            clause=re.sub(r"(?i)^(?:and )?(?:what|how) about ","find ",clause)
            kind,_,_=browser_parse(clause)
            allowed=("observe","up","down","find") if scope.shared else ("observe","up","down","find","new","switch","click")
            if kind not in allowed or SENSITIVE.search(clause):
                raise Clarify("Use a read-only tab request or review that in Browser.")
            actions.append(Action("browser",clause))
            context="browser"
            continue
        if app is None and follow and not (memory.questions and context is None) and not re.search(r"(?i)\b(?:in|inside|using)\b",part):
            app=context if isinstance(context,int) else 0 if len(scope.windows)==1 else None
            if app is not None:
                part="Show me "+follow[1]+" in "+scope.windows[app].title
        if app is not None:
            part=re.sub(r"(?i)^(?:and )?(?:what|how) about ","Show me ",part)
            parsed=dc.parse(part)
            if parsed:
                names,goals=parsed
                if (len(names)==len(goals)==1 and names[0].casefold()==scope.windows[app].title.casefold()
                        and isinstance(goals[0],Objective) and goals[0].verb in ("show","hide","search")):
                    actions.append(Action("desktop",(app,part)))
                    context=app
                    continue
            raise Clarify("Ask to show a view or prepare a search field. No typing by voice.")
        if (len(parts)==1 and not SENSITIVE.search(part) and
                (re.match(r"(?i)^(?:what|why|who|how|when|where|which|is|are|does|do|can|explain|tell me|describe|i'm|i am|i feel|i like|i had|i was|let's)\b",part)
                 or memory.questions and re.match(r"(?i)^(?:give me an example|go on|continue|more|say more|simplify|in simpler words)\b",part))):
            if not scope.chat:
                raise Clarify("General chat is off. In Settings, enable General questions with local Ollama, then start a new conversation.")
            return (Action("chat",part),)
        raise Clarify("I didn't quite understand. Could you say that another way?")
    return tuple(actions)


def deny_guess(*args,**kwargs):
    raise Clarify("I need the exact link label or a phrase to find.")


class VoiceBrowser:
    def __init__(self,transport):
        self.agent=Agent(transport,"observe",planner=deny_guess)
        self.anchor=None
        self.previous=None

    def begin(self,paired=False):
        a=self.agent
        if not paired:
            a.transport.start()
        view=a.inspect()
        if a.transport.shared and view["url"]!=a.transport.start_url:
            raise AssistantError("The shared page changed.")
        self.anchor=self.identity(view)

    def identity(self,view):
        t=self.agent.transport
        return view["url"],view["gen"],t.tabs(),t.index

    def perform(self,clause):
        a=self.agent
        if clause.lower()=="switch to previous tab":
            if a.transport.shared or self.previous is None:
                raise Clarify("I don't have a previous private tab in this session.")
            clause="switch to tab "+str(self.previous)
        start=a.transport.index
        try:
            step=a.revise(clause)
        except MissingControl as exc:
            if not a.last or self.identity(a.last)!=self.anchor:
                raise AssistantError("Page or tab changed. Review again.") from exc
            raise Clarify("I couldn't find that control. Try an exact link name.") from exc
        if len(a.clauses)!=1 or self.identity(a.last)!=self.anchor:
            raise AssistantError("Page or tab changed. Review again.")
        if not step or not a.routine(step):
            raise Clarify("Only a unique, exact, safe navigation link can open. Use Browser for manual review.")
        if step.kind=="find":
            # An ordinary voice lookup doesn't submit a search. Avoid the
            # longer post-search timeout used by the separate Browser workflow.
            for attempt in range(5):
                view=a.inspect(step.text)
                if self.identity(view)!=self.anchor:
                    raise AssistantError("Page changed during lookup.")
                if step.text.casefold() in view["match"].casefold():
                    break
                if attempt<4:
                    a.transport.wait()
            else:
                raise Clarify("I didn't find that phrase in the sampled text. Try another phrase.")
        if a.run_routine(step) is not None or a.position!=1:
            raise AssistantError("Unconfirmed page action.")
        self.anchor=self.identity(a.last)
        if a.transport.index!=start:
            self.previous=start
        if step.kind=="find":
            line=" ".join(a.last["match"].split())[:180]
            if not line or PRIVATE.search(line) or INJECTION.search(line):
                raise AssistantError("Page text needs manual review.")
            return "The page says, "+line
        if step.kind in ("up","down"):
            return "Scrolled "+step.kind+"."
        title=" ".join(a.last["title"].split())[:90]
        if PRIVATE.search(title) or INJECTION.search(title):
            raise AssistantError("Review the title on screen.")
        return f"Tab {a.transport.index}. "+(title or "Page verified.")
