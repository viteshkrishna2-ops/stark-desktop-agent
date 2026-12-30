"""Observe, offer one bounded action, consume approval and verify the result."""
from dataclasses import dataclass, replace
from queue import Empty, Queue
import re
from threading import Thread
import time
from urllib.parse import quote_plus, urlsplit

from browser_live import origin, same_site
from web_plan import AssistantError, Choice, View, choose, SENSITIVE, INJECTION, validate_url, LIMIT

MANUAL=re.compile(r"\b(?:submit|send|share|publish|delete|remove|purchase|buy|order|pay|checkout|"
                  r"subscribe|unsubscribe|post|message|confirm|register|book|sign in|log in|login|"
                  r"cart|download|upload|transfer|donate|reply|accept|install|join|invite|save|"
                  r"apply|agree|authorize|grant|reset|update|edit|cancel|sign out|"
                  r"log out|logout|sign up|payment|payments|revoke|enable|disable)\b",re.I)
PRIVATE=re.compile(r"password|secret|credential|billing|account|credit|debit|[0-9]{5}|@|\bpin\b|\botp\b|token",re.I)
CHANGE=re.compile(r"\b(?:add|create|set|settings|profile|connect|disconnect|follow|vote|like|"
                  r"report|activate|redeem|mark|start|stop|run|execute|switch|action|redirect|"
                  r"consent|allow|permissions|sync|subscribe|preferences|manage|continue)\b",re.I)
SCOPE_SECONDS=120


class MissingControl(AssistantError):
    pass


class ReviewChanged(AssistantError):
    """A different observed link needs a new, individual decision."""


def local_choice(goal,view,choices,history,stop,*,timings=None,passages=False):
    """A slow loopback model must not hold the Edge worker open after Stop."""
    messages=Queue(maxsize=1)
    def select():
        try:
            messages.put(choose(goal,view,choices,history,stop,live=True,timings=timings,passages=passages))
        except Exception as exc:
            messages.put(exc)
    Thread(target=select,daemon=True).start()
    while not stop.is_set():
        try:
            answer=messages.get(timeout=.08)
        except Empty:
            continue
        if isinstance(answer,Exception):
            raise AssistantError("Local planner unavailable. Use a visible control label instead.")
        return answer
    raise AssistantError("Stopped while planning.")


def clean(text):
    return " ".join(re.findall(r"[a-z0-9]+",text.casefold()))


def literal(text):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9 _.,'?!-]{0,99}",text) or SENSITIVE.search(text) or INJECTION.search(text):
        raise AssistantError("Use a short, non-sensitive literal value.")
    return text


def split_goal(goal):
    if (not goal.strip() or len(goal)>600 or not goal.isprintable() or INJECTION.search(goal)
            or PRIVATE.search(goal) or goal.count('"')%2):
        raise AssistantError("Use a short non-sensitive task with balanced quotes.")
    parts=re.split(r'("[^"]*")',goal.strip())
    for i in range(0,len(parts),2):
        if re.search(r"\b(?:not|never|don't|unless|except|instead|without|avoid|skip|if)\b",parts[i],re.I):
            raise AssistantError("State each positive browser step explicitly.")
        parts[i]=re.sub(r'[,.;]?\s+(?:and then|then|after that|once there|and(?= (?:click|open|find|scroll|switch|type|search|fill|go to|take me to|verify|check|look for|return|jump to)\b)),?\s+',
                        "\n",parts[i],flags=re.I)
    clauses=tuple(s.strip() for s in "".join(parts).splitlines())
    if not 1<=len(clauses)<=LIMIT or any(not c for c in clauses):
        raise AssistantError("Use 1 to 12 complete steps.")
    return clauses


def parse(clause):
    s=re.sub(r"(?i)^(?:(?:could|can|would) you )?(?:please )?","",clause.strip()).rstrip(".!?")
    if re.fullmatch(r"(?i)(?:observe|inspect)(?: (?:this |the )?(?:page|tab|controls))?",s):
        return "observe","",""
    m=re.fullmatch(r"(?i)(?:scroll|page|move) (?:the page )?(up|down)(?: (?:a bit|one page|a page))?",s)
    if m:
        return m[1].lower(),"",""
    m=re.fullmatch(r"(?i)(?:switch|go|return|change|jump|hop)(?: back)? to (?:the |my )?((?:tab )?(?:[1-5]|one|two|three|four|five)|(?:first|second|third|fourth|fifth) tab)",s)
    if m:
        return "switch",m[1],""
    m=re.fullmatch(r"(?i)(?:switch|return|change)(?: back)? to (?:the )?(.+)",s)
    if m:
        return "switch",m[1].strip('"'),""
    m=re.fullmatch(r'(?i)(?:(?:check|verify|make sure) (?:that |whether )?(?:it|(?:this|the) page) (?:says|contains|mentions|shows)|find|locate|look for|verify|check for|show me(?! where to find )|wait for) (?:the (?:phrase|text) )?"?([^"]+?)"?(?: on (?:this|the) page)?',s)
    if m:
        return "find","",literal(m[1])
    m=re.fullmatch(r'(?i)search(?: (?:the |this )?site)? for "?([^"]+?)"?',s)
    if m:
        return "search","",literal(m[1])
    m=re.fullmatch(r'(?i)(?:type|enter|put|write) "?([^"]+?)"? (?:in|into) (?:the )?"?([^"]+)"?',s)
    if m:
        return "fill",m[2],literal(m[1])
    m=re.fullmatch(r'(?i)fill (?:in )?(?:the )?"?([^"]+?)"? with "?([^"]+)"?',s)
    if m:
        return "fill",m[1],literal(m[2])
    m=re.fullmatch(r'(?i)(?:click(?: on)?|follow|go to|visit|open|select|expand|press|choose|(?:take|bring|lead|get) me to|navigate to|pull up|head to|jump to) (?:the )?"?([^"]+?)"?(?: (?:link|button))?( in (?:(?:a )?new|another) tab)?',s)
    if m:
        return ("new" if m[2] else "click"),m[1],""
    m=re.fullmatch(r'(?i)(?:(?:help me|let me|i want to|i would like to|i[\x27’]d like to|can i|where can i) '
                   r'(?:explore|read(?: about)?|learn about|browse|see|find|look at)|'
                   r'(?:point me to|show me where to find|where is)) (?:the )?"?([^"]+?)"?',s)
    if m:
        return "topic",m[1],""
    return "goal",s,""


def safe_link(url,base):
    if not same_site(url,base) or MANUAL.search(urlsplit(url).path.replace("_"," ")) or INJECTION.search(url):
        return False
    try:
        validate_url(url.split("#")[0])
        return not urlsplit(url).fragment or bool(re.fullmatch(r"[a-zA-Z0-9_.:-]{1,100}",urlsplit(url).fragment))
    except AssistantError:
        return False


@dataclass(frozen=True)
class Step:
    kind: str
    label: str
    item: tuple=()
    text: str=""
    dest: str=""
    tab: int=0
    inferred: bool=False


def action(item,kind,value,base,shared):
    label=item["label"]
    stamp=tuple(sorted(item.items()))
    if not label or not label.isprintable() or INJECTION.search(label) or PRIVATE.search(label):
        return None
    if item["danger"] or MANUAL.search(label):
        return Step("manual","Manual review on the site only: "+label,stamp)
    if item["kind"]=="link":
        dest=item["href"]
        if not safe_link(dest,base):
            return None
        if kind=="new":
            if shared:
                return None
            return Step("new","Open observed link in a new private tab: "+label,stamp,dest=dest)
        return Step("navigate","Follow link: "+label,stamp,dest=dest)
    if kind=="fill" and not item["occupied"]:
        return Step("fill","Fill "+label+" with "+repr(value)+" (site scripts can read it)",stamp,value)
    if kind=="search" and item["search"] and not item["occupied"]:
        url=item["search"]
        if (not safe_link(url,base) or "#" in url or not re.fullmatch(r"[A-Za-z]{1,10}",item["key"])):
            return None
        # A reviewed GET with just the observed query name. Never serialize the form.
        encoded=quote_plus(value).replace("~","%7E")
        return Step("search","Send public search "+repr(value)+" using "+label,stamp,value,
                    url+"?"+item["key"]+"="+encoded)
    if item["kind"] in ("click","expand"):
        return Step("click","Click: "+label+" (site scripts may run)",stamp)
    return None


def terms(label):
    return set(clean(label).split())-{"a","an","the","of","for","in","on","to","and","me","please"}


def related_link(name,options,*,topic=False):
    """Allow a small wording change or reordered terms, never a fuzzy button."""
    wanted=terms(name)
    if not wanted or (len(wanted)<2 and not topic):
        return None
    matches=[]
    for label,step in options:
        if step.kind not in ("navigate","new"):
            continue
        seen=terms(label)
        extra=seen-wanted
        if (topic and wanted<=seen and len(extra)<=1 and
                extra<={"reference","overview","documentation","guide","manual","section","page","index"}):
            matches.append(step)
        elif len(wanted & seen)>=2 and len(wanted ^ seen)<=1:
            matches.append(step)
    if len({s.dest for s in matches})==1:
        return replace(matches[0],inferred=True)


def same_named_links(view,item):
    """Ignore unrelated DOM churn. Refuse duplicates with conflicting effects."""
    key=clean(item["label"])
    return (not view.get("limited") and item in view["items"] and
            all(x["kind"]=="link" and x["href"]==item["href"] and not x["danger"]
                for x in view["items"] if clean(x["label"])==key))


def propose(clause,obs,tabs,index,base,shared,stop,history,planner=choose):
    kind,name,value=parse(clause)
    if kind=="observe":
        return Step("observe","Check the current page and its controls")
    if kind in ("up","down","find"):
        return Step(kind,"Find rendered text: "+value if value else "Scroll "+kind,text=value)
    if kind=="switch":
        if shared:
            raise AssistantError("Only the shared tab is authorized. Stop and share another tab explicitly.")
        key=clean(name)
        for number,url in tabs:
            ordinal={1:"first",2:"second",3:"third",4:"fourth",5:"fifth"}[number]
            spoken=("one","two","three","four","five")[number-1]
            if key in (str(number),"tab "+str(number),ordinal+" tab",spoken,"tab "+spoken,clean(url)):
                return Step(kind,"Switch to private tab "+str(number),dest=url,tab=number)
        raise AssistantError("Choose one of the numbered private tabs.")
    if MANUAL.search(name):
        return Step("manual","Review this action directly on the site. Stark will not send, pay or submit: "+name)
    options=[]
    for item in obs["items"]:
        if kind in ("search","fill") and item["kind"]!="fill": continue
        if kind not in ("search","fill") and item["kind"]=="fill": continue
        if kind=="new" and item["kind"]!="link": continue
        step=action(item,kind,value,base,shared)
        if step:
            options.append((clean(item["label"]),step))
    if kind=="search":
        matches=[s for _,s in options if s.kind=="search"]
        if matches and len({s.dest for s in matches})==1:
            return matches[0]
        if matches:
            raise AssistantError("Ambiguous search. Inspect the visible search fields.")
        raise MissingControl("Need a visible, empty public GET search field with one unambiguous destination.")
    key=clean(name)
    if not key:
        raise AssistantError("Give a meaningful control name.")
    exact=[s for n,s in options if n==key]
    matches=exact or [s for n,s in options if " "+key+" " in " "+n+" "]
    if kind not in ("goal","topic") and matches:
        if len(matches)==1 or (matches[0].kind in ("navigate","new") and len({s.dest for s in matches})==1):
            return matches[0]
        raise AssistantError("Ambiguous control. Choose a more specific visible label.")
    if kind=="topic" and len({s.dest for s in matches if s.kind=="navigate"})>1:
        raise AssistantError("Several links match that topic. Choose a visible label.")
    if kind in ("click","new","goal","topic"):
        suggestion=related_link(name,options,topic=kind=="topic")
        if suggestion:
            return suggestion
    if kind not in ("goal","topic"):
        raise MissingControl("No matching available control. Inspect the observed list and revise this step.")
    # A free-form clause can propose one observed action. Only its measured
    # effect is reported. A model never supplies the evidence or declares success.
    if shared:
        raise AssistantError("Use a visible label or an exact search, fill, scroll or find step.")
    # Keep the cold prompt small. Collapse repeated links, never merge distinct buttons.
    wanted=terms(key)
    unique={}
    for label,step in options:
        if (step.kind=="navigate" or (kind!="topic" and step.kind=="click")) and step.label not in history:
            target=step.dest or step.item
            score=len(terms(label) & wanted)
            if target not in unique or score>unique[target][0]:
                unique[target]=(score,step)
    candidates=[s for _,s in sorted(unique.values(),key=lambda pair:-pair[0])[:8]]
    if not candidates:
        raise MissingControl("No available navigation controls. Observe the page again.")
    choices=tuple(Choice("observed",dict(step.item)["label"],i) for i,step in enumerate(candidates))
    view=View(obs["url"],index,(),obs["gen"],obs["y"],obs["max"],"",())
    result=planner(clause,view,choices+(Choice("blocked","No confident match"),),tuple(history[-2:]),stop)
    if result not in choices:
        raise AssistantError("No safe next action. Use a visible label.")
    return replace(candidates[result.target],inferred=True)


class Agent:
    def __init__(self,transport,goal,*,planner=local_choice):
        self.transport=transport
        self.stop=transport.stop
        self.planner=planner
        self.clauses=split_goal(goal)
        self.position=self.attempts=0
        self.recoveries=0
        self.history=[]
        self.ticket=None
        self.deadline=time.monotonic()+600
        self.last=None
        self.uncertain=False
        self.results=[]

    def guard(self):
        if self.stop.is_set() or time.monotonic()>=self.deadline:
            raise AssistantError("Session stopped or expired.")

    def inspect(self,phrase=""):
        self.guard()
        data=self.transport.call({"op":"observe","phrase":phrase})
        self.guard()
        if data.get("error") or not same_site(data["url"],self.transport.start_url):
            raise AssistantError("Inactive, private or changed page. Return to the selected public tab.")
        if INJECTION.search(data["title"]+" "+data["match"]):
            raise AssistantError("Suspicious page content. Review manually.")
        self.last=data
        return data

    def start(self):
        self.guard()
        self.transport.start()
        return self.plan()

    def plan(self,verified=None):
        self.ticket=None
        self.guard()
        if self.uncertain:
            raise AssistantError("Last action uncertain. Inspect and enter a new goal before proceeding.")
        if self.position>=len(self.clauses):
            return None
        if self.attempts>=LIMIT:
            raise AssistantError("Action limit reached. Start a fresh task.")
        clause=self.clauses[self.position]
        until=time.monotonic()+(4 if self.position else 1.5)
        anchor=None
        while True:
            # Within a batch the previous verification is a fresh observation.
            # Execution still obtains a separate live observation before acting.
            view=verified if verified is not None else self.inspect()
            verified=None
            tabs=self.transport.tabs()
            index=self.transport.index
            here=(view["gen"],view["url"],tabs,index)
            if anchor and anchor!=here:
                raise AssistantError("Page or tab changed while waiting. Observe again.")
            anchor=here
            try:
                step=propose(clause,view,tabs,index,self.transport.start_url,self.transport.shared,
                             self.stop,self.history,self.planner)
                break
            except MissingControl:
                # Delayed rendering may change available controls. Never repeat
                # the action that caused the transition.
                if time.monotonic()>=until:
                    raise
                self.transport.wait()
        self.guard()
        if step.kind!="manual":
            self.ticket=(step,view,tabs,index,time.monotonic()+60)
        return step

    def revise(self,goal):
        self.ticket=None
        self.clauses=split_goal(goal)
        self.position=0
        self.uncertain=False
        return self.plan()

    def routine(self,step):
        """Decide independently for every clause, including newly observed targets."""
        if not self.ticket or step is not self.ticket[0] or step.inferred:
            return False
        _,view,tabs,_,_=self.ticket
        if step.kind in ("observe","find","up","down"):
            return True
        if self.transport.shared:
            return False
        if step.kind=="switch":
            return (step.tab,step.dest) in tabs
        if step.kind not in ("navigate","new"):
            return False
        item=dict(step.item)
        _,name,_=parse(self.clauses[self.position])
        label=item["label"]
        dest=step.dest
        if (item["kind"]!="link" or item["danger"] or item["href"]!=dest or
                name.casefold()!=label.casefold() or not safe_link(dest,self.transport.start_url)):
            return False
        path=urlsplit(dest).path
        description=label+" "+path.replace("_"," ")
        if (not path.endswith(("/",".html",".htm")) or "#" in dest or
                CHANGE.search(description) or MANUAL.search(description) or SENSITIVE.search(description)):
            return False
        return same_named_links(view,item)

    def run_routine(self,step,progress=None):
        """One invocation consumes one UI grant. No stored or resumable permission."""
        if not self.routine(step):
            raise AssistantError("Review this step separately.")
        goal=self.clauses
        transport=self.transport
        base=transport.start_url
        until=min(self.deadline,time.monotonic()+SCOPE_SECONDS)
        while self.routine(step):
            self.guard()
            if self.clauses is not goal or self.transport is not transport or transport.start_url!=base:
                raise AssistantError("Task changed. Review it again.")
            _,_,tabs,index,_=self.ticket
            if progress:
                progress(self.position+1,step.label)
            self.execute(step,routine_until=until)
            expected=list(tabs)
            if step.kind=="new":
                index=len(tabs)+1
                expected.append((index,step.dest))
            elif step.kind=="switch":
                index=step.tab
            elif step.kind=="navigate":
                expected[index-1]=(index,step.dest)
            if transport.index!=index or transport.tabs()!=tuple(expected):
                raise AssistantError("Tab set changed. Review the remaining task.")
            self.guard()
            step=self.plan(verified=self.last)
        return step

    def refresh_link(self,step,now,ticket,routine_until):
        """Recover before dispatch only. Never repeat an action or retarget a grant."""
        _,before,tabs,index,expires=ticket
        t=self.transport
        old=dict(step.item)
        _,name,_=parse(self.clauses[self.position])
        changed="Control changed. Observe again. Nothing sent."
        if (t.shared or self.recoveries>=2 or step.kind not in ("navigate","new") or
                step.inferred or name.casefold()!=old["label"].casefold() or
                not same_named_links(before,old)):
            raise AssistantError(changed)
        self.recoveries+=1
        deadline=min(expires,routine_until or expires,time.monotonic()+.9)
        previous=None
        for attempt in range(4):
            if attempt:
                t.wait()
                now=self.inspect()
            self.guard()
            if (time.monotonic()>=deadline or now.get("limited") or t.index!=index or
                    t.tabs()!=tabs or now["gen"]!=before["gen"] or now["url"]!=before["url"]):
                break
            matches=[x for x in now["items"] if clean(x["label"])==clean(name)]
            if not matches:
                previous=None
                continue
            if len(matches)!=1:
                break
            candidate=matches[0]
            if (candidate["kind"]!="link" or candidate["label"]!=old["label"] or
                    type(candidate["id"]) is not int or candidate["danger"]):
                break
            fresh=action(candidate,step.kind,"",t.start_url,False)
            if not fresh or fresh.kind!=step.kind:
                break
            if previous==fresh:
                # Only a routine grant covers a DOM replacement with unchanged
                # semantics. Any different URL needs an explicit new review.
                if routine_until is not None and candidate==dict(old,id=candidate["id"]):
                    return fresh,now
                fresh=replace(fresh,inferred=True,label="Target changed. Review again. "+fresh.label)
                self.ticket=(fresh,now,tabs,index,time.monotonic()+60)
                raise ReviewChanged(changed)
            previous=fresh
        raise AssistantError(changed)

    def execute(self,step,*,routine_until=None):
        ticket,self.ticket=self.ticket,None
        self.guard()
        if not ticket or step is not ticket[0] or time.monotonic()>=ticket[4] or self.attempts>=LIMIT:
            raise AssistantError("Review a fresh step.")
        _,before,tabs,index,_=ticket
        t=self.transport
        expected=""
        if step.kind=="click" and self.position+1<len(self.clauses):
            # A late result can change text without adding another button.
            follow,_,phrase=parse(self.clauses[self.position+1])
            if follow=="find":
                expected=phrase
        now=self.inspect(expected)
        if (t.index!=index or t.tabs()!=tabs or before["url"]!=now["url"] or before["gen"]!=now["gen"]
                or (step.kind in ("up","down") and now["y"]!=before["y"])):
            raise AssistantError("Page, control or tab changed. Observe again. Nothing sent.")
        if step.item and dict(step.item) not in now["items"]:
            step,now=self.refresh_link(step,now,ticket,routine_until)
        self.guard()
        if time.monotonic()>=ticket[4]:
            raise AssistantError("Step expired. Observe again.")
        if routine_until is not None:
            if time.monotonic()>=routine_until:
                raise AssistantError("Task approval expired. Review again.")
            if step.kind in ("navigate","new") and not same_named_links(now,dict(step.item)):
                raise AssistantError("Controls changed during task approval. Observe again.")
        self.attempts+=1
        self.uncertain=True
        start=time.monotonic()
        req={"op":step.kind,"item":dict(step.item),"text":step.text,"dest":step.dest,
             "gen":now["gen"],"url":now["url"],"until":int(time.time()*1000)+3500}
        if routine_until is not None:
            req["direct"]=True
            req["until"]=min(req["until"],int((time.time()+routine_until-time.monotonic())*1000))
        if step.kind=="new":
            t.open(step.dest)
        elif step.kind=="switch":
            t.switch(step.tab)
        elif step.kind not in ("find","observe"):
            if step.kind in ("up","down"):
                req.update(op="scroll",direction=1 if step.kind=="down" else -1,y=now["y"])
            elif step.kind=="search":
                req["op"]="navigate"
            self.guard()
            if not t.call(req).get("sent"):
                raise AssistantError("Action not acknowledged. Inspect the page and revise.")
        result=self.verify(step,now,req,expected)
        self.guard()
        self.uncertain=False
        self.history.append(step.label)
        self.position+=1
        if step is not ticket[0]:
            result="Rechecked replacement link · "+result
        self.results.append((result,round(time.monotonic()-start,3)))
        return result

    def verify(self,step,before,req,expected_text=""):
        t=self.transport
        # A search URL can be ready before a site's client-side index arrives.
        # Wait only for evidence. Never re-send the query.
        timeout=20 if step.kind=="find" else 6
        deadline=time.monotonic()+timeout
        while True:
            self.guard()
            after=self.inspect(step.text if step.kind=="find" else expected_text)
            if step.kind in ("new","switch","navigate","search"):
                if (after["url"]==step.dest and (step.kind!="switch" or t.index==step.tab) and
                    (step.kind in ("new","switch") or before["url"]!=step.dest or after["gen"]!=before["gen"])):
                    return ("Search page reached" if step.kind=="search" else "Tab "+str(t.index))+" · "+after["url"]
            elif after["url"]!=before["url"] or after["gen"]!=before["gen"]:
                raise AssistantError("Unexpected navigation. Inspect before continuing.")
            elif step.kind=="observe":
                return f'{len(after["items"])} observed controls · '+after["url"]
            elif step.kind=="find" and after["match"] and step.text.casefold() in after["match"].casefold():
                if PRIVATE.search(after["match"]):
                    raise AssistantError("Sensitive result. Inspect manually.")
                return after["url"]+"\n"+after["match"]
            elif step.kind in ("up","down") and (after["y"]-before["y"])*req["direction"]>0:
                return f'Scroll position {before["y"]} → {after["y"]}'
            elif step.kind=="fill":
                expected=dict(step.item,occupied=True)
                if expected in after["items"] and t.call(dict(req,op="check",item=expected,until=int(time.time()*1000)+2500)).get("equal"):
                    return "Exact field value verified · "+expected["label"]
            elif step.kind=="click":
                current=dict(step.item)
                if (expected_text and not before["match"] and
                        expected_text.casefold() in after["match"].casefold()):
                    return "Requested text appeared · "+expected_text
                for item in after["items"]:
                    if (item["id"]==current["id"] and item["label"]==current["label"]
                            and item["flag"]!=current["flag"] and item["flag"] in ("true","false")):
                        return current["label"]+" changed to "+item["flag"]
                old={(item["kind"],item["label"]) for item in before["items"]}
                added=[item["label"] for item in after["items"] if (item["kind"],item["label"]) not in old
                       and not PRIVATE.search(item["label"]) and not INJECTION.search(item["label"])]
                if self.position+1<len(self.clauses):
                    kind,name,_=parse(self.clauses[self.position+1])
                    if kind=="fill":
                        added=[label for label in added if clean(name) in clean(label)]
                if added:
                    return "New control observed · "+added[0]
            if time.monotonic()>=deadline:
                if step.kind=="find":
                    self.uncertain=False
                    raise AssistantError("Text not found in sampled rendered content. Edit the goal or observe again.")
                raise AssistantError("No verified change. Inspect the tab. No automatic retry.")
            t.wait()

    def close(self):
        self.stop.set()
        self.ticket=None
        self.transport.close()
