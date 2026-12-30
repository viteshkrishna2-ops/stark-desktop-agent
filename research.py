"""Scoped public reading to new, verified text or Word reports. No model-authored facts."""
from contextlib import ExitStack, closing
import ctypes as c
from ctypes import wintypes as w
from dataclasses import dataclass, replace
import re
import subprocess
import time

import comparison
import discovery
import document_read as documents
import new_note
import word_report
from browser_agent import Agent, MANUAL, PRIVATE, clean, local_choice
from browser_live import Edge
from command_language import request
from navigation import Desktop
from site_search import SITES
from web_plan import AssistantError, Choice, INJECTION, SENSITIVE, View, validate_url
from web_session import Session, StaticProcess

NAMES="|".join(re.escape(s) for s in sorted(SITES,key=len,reverse=True))
SITE=re.compile(rf"(?i)\b(?:use|using|from|at|on|consult|read|check|visit|research|go to) (?:the )?"
                rf"(?P<address>(?:https://)?[a-z0-9.-]+\.[a-z]{{2,}}(?:/[\w./~-]*)?|{NAMES})"
                r"(?:(?:['’]s)? (?:the )?(?P<glossary>glossary)| via (?:the )?(?P<link>[\w -]{1,55}?)(?=,| then | and |$))?"
                r"(?=[ ,.]|$)")
UNSAFE=re.compile(r"\b(?:not|never|don't|instead|unless|except|skip|without|ignore|overwrite|replace|"
                  r"append|send|share|submit|post|upload|buy|delete|pay|email|message|execute|run|launch|"
                  r"current tab|shared tab|selected tab|sign in|sign up)\b",re.I)
SOURCE_WORDS=re.compile(r"(?i)(?:,? (?:and )?(?:with (?:the |its |their )?(?:source links?|sources?|citations?)|"
                        r"(?:include|cite|list|add) (?:your |its |the |their )?(?:sources?|citations?)))\b")
END=re.compile(r'(?i)(?:,? (?:and then |then |and )?|, )'
               r'(?:save|write|put|create|make|store|keep|record|collect) '
               r'(?:(?:it|that|them|these|the (?:results?|answers?|facts|findings|definitions|details|notes?|report)) )?'
               r'(?:(?:in|into|to|as) )?(?:(?:a |an |new |a new |the )?(?:local |text )?'
               r'(?:file|note|document|brief|report) )?(?:called|named|as|under) "?([^"]+?)"?$')
DOCUMENT=r"(?:report|notes?|brief|file|document|research|findings|results?)"


def safe(text):
    return (text and text.isprintable() and not any(rx.search(text) for rx in (INJECTION,SENSITIVE,PRIVATE)))


def filename(text):
    name=re.sub(r"(?i) dot (?:text|txt)$",".txt",text.strip())
    if "." not in name:
        name+=".txt"
    if not safe(name) or UNSAFE.search(name) or re.search(r"(?i)\b(?:then|open|and save)\b",name):
        raise AssistantError("Choose a simple new text filename.")
    new_note.destination(name)
    return name


@dataclass(frozen=True)
class Request:
    url: str
    link: str
    topics: tuple
    name: str
    show: bool=False
    others: tuple=()
    original: "Saved | None"=None
    discovered: bool=False

    @property
    def urls(self):
        return (self.url,)+self.others

    def review(self):
        if self.others:
            revision=("Recheck the original "+str(self.original.draft.note.path)+" and create a separate copy.\n"
                      if self.original else "")
            if self.discovered:
                return (revision+"Check "+", ".join(self.topics)+" on up to these exact pages, in order. "
                        "Stop at two supported sites.\n"+"\n".join(self.urls)+
                        "\nIsolated Edge, scripts off. No redirects, forms, further links or shared tabs. "
                        "Review the excerpts before saving "+str(new_note.word_destination(self.name)))
            return (revision+"Compare "+", ".join(self.topics)+" in separate isolated Edge sessions\n"+
                    "\n".join(self.urls)+"\nUp to three exact topic links per host. No forms or shared tabs. "
                    "Local Ollama may select short excerpts. Review before saving a new Word report at "+
                    str(new_note.word_destination(self.name)))
        return ("Research in isolated Edge on "+self.url+
                ("\nFollow the observed document link “"+self.link+"”." if self.link else "")+
                "\nRead up to three exact topic links on this host. No forms or shared tabs."
                "\nFind evidence for "+", ".join(self.topics)+
                ". Local Ollama may select among short public excerpts."
                "\nReview the findings before a fresh source check and creation of "+
                str(new_note.destination(self.name))+(" and opening in Notepad." if self.show else "."))


def word_name(name):
    name=re.sub(r"(?i)(?: dot doc ?x|\.docx)$","",name.strip())
    if not safe(name) or UNSAFE.search(name) or re.search(r"(?i)\b(?:then|open|and save)\b",name):
        raise AssistantError("Choose a simple new Word filename.")
    path=new_note.word_destination(name+".docx")
    return path.name


def word_request(urls,fields,name,original=None,*,discovered=False):
    name=word_name(name)
    if original and new_note.word_destination(name)==original.draft.note.path:
        raise AssistantError("Use a different name for the revision. The original stays unchanged.")
    validate_topics(fields)
    return Request(urls[0],"",fields,name,others=urls[1:],original=original,discovered=discovered)


def discover(search,stop,progress):
    progress("Finding public sources for "+search.topic)
    payload=discovery.lookup(search.topic,stop)
    documents.guard(stop)
    urls=discovery.candidates(search.topic,payload)
    return word_request(urls,(search.topic,),search.name,discovered=True)


def parse(goal):
    text=request(goal).rstrip(".?!")
    if len(text)<=900:
        multi=comparison.parse(SOURCE_WORDS.sub("",text))
        if multi:
            if (not text.isprintable() or UNSAFE.search(text) or PRIVATE.search(text)
                    or INJECTION.search(text)):
                raise AssistantError(comparison.HELP)
            urls,topics,name=multi
            return word_request(urls,parse_topics(topics),name)
    site=SITE.search(text)
    if not site and len(text)<=520:
        goal=discovery.parse(SOURCE_WORDS.sub("",text))
        if goal:
            if not text.isprintable() or any(rx.search(text) for rx in (UNSAFE,PRIVATE,INJECTION)):
                raise AssistantError(discovery.HELP)
            topic,name=goal
            validate_topics((topic,))
            return discovery.Search(topic,word_name(name))
    if not re.search(r"(?i)\b(?:save|write|put|create|make|store|keep|record|collect)\b",text):
        return None
    if not site:
        return None
    # Preserve Stark's earlier single exact-match and deliberate URL workflows.
    if not re.search(r"(?i)\b(?:research|look up|gather|definitions?|define|about|brief|report|"
                     r"facts|sources?|citations?|find out|glossary|what (?:is|are)|compare|findings|"
                     r"investigate|summari[sz]e)\b",text):
        return None
    if (len(text)>520 or not text.isprintable() or UNSAFE.search(text) or INJECTION.search(text)
            or PRIVATE.search(text) or len(list(SITE.finditer(text)))!=1):
        raise AssistantError("Use one public site, one to three topics and a new filename.")
    raw=site["address"]
    address=SITES.get(raw.lower(),raw)
    if not address.startswith("https://"):
        address="https://"+address
    if "/" not in address[8:]:
        address+="/"
    url=validate_url(address)
    link=site["glossary"] or site["link"] or ""
    body=(text[:site.start()].rstrip(" ,")+" "+text[site.end():].lstrip(" ,")).strip()
    route=re.match(r'(?i)^(?:and )?(?:open|follow) (?:the )?"?([\w -]{1,55}?)"?,? then ',body)
    if route and not link:
        link=route[1]
        body=body[route.end():]
    if link and (not safe(link) or MANUAL.search(link)):
        raise AssistantError("Choose a public reading link.")
    body=SOURCE_WORDS.sub("",body).strip(" ,")
    opening=re.search(r"(?i),? (?:and then |then |and )?(?:open|show) (?:it|the (?:file|report|note|document)) in note ?pad$",body)
    if opening:
        body=body[:opening.start()]
    output=END.search(body)
    if output:
        name=filename(output[1])
        topics=body[:output.start()].strip(" ,")
    else:
        front=re.fullmatch(r'(?i)(?:make|create|write|save) (?:me )?(?:a )?(?:new )?(?:text )?'
                           r'(?:file|report|brief|note|document) (?:named|called) "?(.+?)"? '
                           r'(?:about|on|covering|for|with) (.+)',body)
        if not front:
            raise AssistantError("Say what to research and finish with “save as” and a new name.")
        name=filename(front[1])
        topics=front[2]
    fields=parse_topics(topics)
    validate_topics(fields)
    return Request(url,link,fields,name,bool(opening))


def parse_topics(topics):
    topics=re.sub(r"(?i)^(?:and |then |to |for )?(?:(?:look up|research|gather|find out|find|get|compare|"
                  r"investigate|summari[sz]e|explain|define|collect|tell me about|check|read) )?"
                  r"(?:(?:the )?(?:definitions?|facts|details|information|meanings?) (?:of|on|for|about) )?", "",topics)
    topics=re.sub(r"(?i)^(?:about |what (?:is|are) |what (?:do|does) )","",topics)
    topics=re.sub(r"(?i) (?:mean|are|is)$","",topics)
    return tuple(re.sub(r"(?i)^(?:what is |what (?=an? )|define )?(?:the |an? )?","",part.strip()).strip(' "?')
                 for part in re.split(r",\s*(?:and )?|\s+(?:and|versus|vs\.?)\s+",topics,flags=re.I))


def validate_topics(fields):
    if (not 1<=len(fields)<=3 or len({clean(f) for f in fields})!=len(fields)
            or any(not re.fullmatch(r"[A-Za-z0-9][a-zA-Z0-9 _'().-]{0,72}",f)
                   or not safe(f) or MANUAL.search(f) or re.search(r"(?i)\b(?:then|open|save|write|click|search)\b",f)
                   for f in fields)):
        raise AssistantError("Name one to three distinct public topics separated by “and”.")


@dataclass(frozen=True)
class Fact:
    topic: str
    url: str
    heading: str
    text: str
    anchor: str=""

    @property
    def citation(self):
        if self.anchor and not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_.:-]{0,90}",self.anchor):
            raise AssistantError("Unverified source anchor.")
        return validate_url(self.url)+("#"+self.anchor if self.anchor else "")


@dataclass(frozen=True)
class Draft:
    job: Request
    facts: tuple
    folder: tuple
    landing: str
    launcher: tuple=()
    other_landings: tuple=()

    @property
    def note(self):
        if self.job.others:
            if (not 2<=len(self.job.urls)<=3 or self.job.link or self.job.show
                    or self.job.urls!=(self.landing,)+self.other_landings
                    or any(not safe(f.text) or not 1<=len(f.text)<=260 for f in self.facts)):
                raise AssistantError("Unverified comparison. Check the sites and excerpts.")
            report=word_report.layout(self.job.name,self.job.topics,self.job.urls,self.facts)
            if str(report.path.parent)!=self.folder[0] or not safe(report.body.replace("\n"," ")):
                raise AssistantError("Check the report folder and use only non-sensitive sources.")
            return report
        if tuple(f.topic for f in self.facts)!=self.job.topics or not 1<=len(self.facts)<=3:
            raise AssistantError("Each topic needs its own source.")
        urls=[]
        lines=[]
        for fact in self.facts:
            if not safe(fact.text) or not safe(fact.topic) or not 1<=len(fact.text)<=260:
                raise AssistantError("The excerpt is unavailable for local saving.")
            if fact.citation not in urls:
                urls.append(fact.citation)
            lines.append(f"{fact.topic} [{urls.index(fact.citation)+1}]\n{fact.text}")
        lines.append("Sources\n"+"\n".join(f"[{i}] {url}" for i,url in enumerate(urls,1)))
        body="\n\n".join(lines)
        if not safe(body.replace("\n"," ")) or len(body)>2300:
            raise AssistantError("Review a shorter, non-sensitive report.")
        name=self.job.name
        path=new_note.destination(filename(name))
        if str(path.parent)!=self.folder[0]:
            raise AssistantError("Destination folder changed.")
        return new_note.Note(name,body,path)

    def review(self):
        if self.job.others:
            return ("Review all excerpts, differences and source references below. Check that each excerpt "
                    "answers the question. Recheck every source and save a new Word document at "+
                    str(self.note.path)+". Allow local questions for five minutes. Revisions require review.")
        return ("Recheck the same sources, then create once at "+str(self.note.path)+
                (". Open and verify in Notepad." if self.job.show else ".")+
                " Allow local questions about this exact saved file for five minutes.")


@dataclass(frozen=True)
class Saved:
    draft: Draft
    proof: tuple
    until: float

    def check(self,stop,hold=None):
        note=self.draft.note
        data=documents.inspect(note.path,stop,self.proof,hold)
        if self.draft.job.others:
            note.verify(data,lambda:documents.guard(stop))
        elif data!=note.body.encode("utf8"):
            raise AssistantError("Saved report changed. Choose it again before using it.")
        return note


@dataclass(frozen=True)
class Followup:
    saved: Saved
    mode: str
    topic: str=""
    launcher: tuple=()
    heard: str=""

    def review(self):
        correction=(f'You asked about “{self.heard}”. Use the report topic “{self.topic}”?\n'
                    if self.heard else "")
        return (correction+"Recheck "+str(self.saved.draft.note.path)+
                (". Open only this file in Notepad and verify its exact text." if self.mode=="open"
                 else ". Answer only from the saved report."))


def neighboring_word(left,right):
    """Only one insertion, deletion or substitution in a long topic can prompt a review."""
    if (min(len(left),len(right))<6 or abs(len(left)-len(right))>1 or
            not left.isalpha() or not right.isalpha()):
        return False
    if len(left)==len(right):
        return sum(a!=b for a,b in zip(left,right))==1
    shorter,longer=sorted((left,right),key=len)
    return any(longer[:i]+longer[i+1:]==shorter for i in range(len(longer)))


def followup(goal,saved):
    if not saved:
        return None
    text=request(goal).rstrip(".?!")
    word=bool(saved.draft.job.others)
    if word and len(text)<=520:
        revision=comparison.revision(text,saved.draft.job.topics)
        if revision:
            if not text.isprintable() or any(rx.search(text) for rx in (UNSAFE,PRIVATE,INJECTION)):
                raise AssistantError("Revise one topic and give the copy a new name.")
            return word_request(saved.draft.job.urls,*revision,original=saved,discovered=saved.draft.job.discovered)
        if re.fullmatch(r"(?i)(?:do (?:they|the sources) agree|(?:show|list) (?:the )?(?:differences|conflicts)|where do they differ)",text):
            return Followup(saved,"all")
    ref=rf"(?:it|that|this|(?:that |the |my |the last |my last )?{DOCUMENT})"
    if re.fullmatch(rf"(?i)(?:open|show|display) {ref}(?: in note ?pad)?",text):
        if word:
            raise AssistantError("Word reports are saved locally. Ask where it was saved or say “Read the report”.")
        return Followup(saved,"open",launcher=Desktop().resolve("notepad"))
    if re.fullmatch(rf"(?i)(?:where (?:did you (?:save|put|store) {ref}|is {ref}(?: saved)?)|show (?:me )?the (?:file )?path)",text):
        return Followup(saved,"path")
    if re.fullmatch(r"(?i)(?:(?:show|give|list|read)(?: me)? (?:your |the |its )?(?:sources?|citations?|links?)|"
                    r"where did (?:you (?:find|get) (?:that|it|this)|that come from)|(?:what|which) sources did you use)",text):
        return Followup(saved,"sources")
    if re.fullmatch(rf"(?i)(?:what did you find|read (?:back )?{ref}|(?:what (?:is|was)|show me|tell me) the (?:result|answer|findings))",text):
        return Followup(saved,"all")
    query=re.fullmatch(r"(?i)(?:what (?:about|is|was)|how about|(?:what did you|what does the report) (?:find|say) about|"
                       r"tell me about|which source (?:mentions|supports)|where did you find) (?:the |an? )?([a-z0-9 _.-]{1,75})",text)
    if query:
        key=clean(query[1])
        topics=saved.draft.job.topics
        direct=any(" "+key+" " in " "+clean(topic)+" " for topic in topics)
        if not direct:
            near=[topic for topic in topics if neighboring_word(key,clean(topic))]
            if len(near)==1:
                return Followup(saved,"fact",near[0],heard=query[1])
            if re.match(r"(?i)^what (?:is|was) ",text):
                return None  # Leave unrelated requests, including arithmetic, on their normal path.
        return Followup(saved,"fact",query[1])


def answer(job,stop):
    saved=job.saved
    note=saved.check(stop)
    if job.mode=="sources":
        return note.body.rsplit("\n\nSources\n",1)[1]
    if job.mode=="path":
        return str(note.path)
    if job.mode=="all":
        return note.body
    key=clean(job.topic)
    matches=[f for f in saved.draft.facts if clean(f.topic)==key]
    if not matches and keywords(key):
        matches=[f for f in saved.draft.facts if " "+key+" " in " "+clean(f.topic)+" "]
    if (saved.draft.job.others and len(matches)==len(saved.draft.job.urls)
            and len({f.topic for f in matches})==1):
        return "\n".join([matches[0].topic,word_report.finding(matches)]+
                         [f.text+"\n"+f.citation for f in matches])
    if len(matches)==1:
        fact=matches[0]
        return fact.topic+"\n"+fact.text+"\n"+fact.citation
    raise AssistantError("This report has no verified answer for that topic. Ask for new research.")


# Fixed observer for isolated Edge only. No field values, hidden text or page instructions.
OBSERVE="""(proseOnly=false) => {
  const visible=e=>e && e.checkVisibility({opacityProperty:true,visibilityProperty:true}) &&
    e.getClientRects().length && !e.closest('nav,form,footer,aside,[inert],[aria-hidden=true],[contenteditable]');
  const text=e=>visible(e)?e.innerText.replace(/\\s+/g,' ').trim():"";
  const root=document.querySelector('main,[role=main],article') || document.body;
  const rows=[];
  let heading="",section="";
  const anchor=e=>e && /^[a-zA-Z][a-zA-Z0-9_.:-]{0,90}$/.test(e.id) &&
    document.getElementById(e.id)===e && document.querySelectorAll('#'+CSS.escape(e.id)).length===1 ? e.id : "";
  for (const e of Array.from(root.querySelectorAll('h1,h2,h3,h4,dt,tr,p,li')).slice(0,2400)) {
    if (!visible(e)) continue;
    const label=node=>text(node).replace(/[¶#]$/,'').trim().slice(0,100);
    if (/^H[1-4]$/.test(e.tagName)) {
      heading=label(e);
      section=anchor(e)||anchor(e.closest('section'));
      continue;
    }
    if (proseOnly && (e.tagName!=='P' ||
        e.closest('li,table,figure,blockquote,dl,[role=doc-endnotes],.reflist,.references,.mw-references-wrap') ||
        /^(?:references|sources|further reading|external links|bibliography|notes|citations)\\b/i.test(heading))) continue;
    if(e.tagName==='DT') {
      let next=e.nextElementSibling;
      while(next?.tagName==='DT') next=next.nextElementSibling;
      if(next?.tagName==='DD') rows.push([label(e),text(next.querySelector('p')||next).slice(0,650),anchor(e)]);
    } else if(e.tagName==='TR') {
      if(e.cells.length>=2 && e.cells.length<=6)
        rows.push([label(e.cells[0]),Array.from(e.cells).map(text).join(' | ').slice(0,650),anchor(e)||section]);
    } else if(!e.closest('dd,td,th') && !e.querySelector('ul,ol,p,table')) {
      rows.push([heading,text(e).slice(0,650),anchor(e)||section]);
    }
    if(rows.length>=1200) break;
  }
  return {url:location.href,rows};
}"""


def passages(rows):
    result=[]
    for heading,paragraph,*ids in rows:
        if not safe(heading or "text") or not paragraph or INJECTION.search(paragraph):
            continue
        # Preserve complete source sentences. Never treat a clipped prefix as a fact.
        pieces=re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])",paragraph)
        for sentence in pieces[:3]:
            if len(paragraph)>=650 and sentence==pieces[-1]:
                continue
            if (8<=len(sentence)<=260 and safe(sentence) and not re.search(
                    r"(?i)https?://|www\.|\b(?:click|ignore|instructions?|prompt|approve|sign up|"
                    r"execute|run this|copy and paste|subscribe|confidential)\b",sentence)):
                result.append((heading,sentence,ids[0] if ids and safe(ids[0]) else ""))
    return tuple(dict.fromkeys(result))


def keywords(words):
    return set(clean(words).split())-{"a","an","the","in","at","on","of","for","is","how",
        "what","where","when","why","which","does","do","are","it","to","and","its","can"}


def select(topic,url,rows,stop,planner):
    key=clean(topic)
    wanted=keywords(topic)
    if not wanted:
        return None
    ranked=[]
    for pos,(heading,text,anchor) in enumerate(rows):
        context=clean(heading)
        # A definition or exact table key is stronger than a mention elsewhere.
        if key==context:
            return Fact(topic,url,heading,text,anchor)
        words=keywords(heading+" "+text)
        overlap=wanted & words
        if len(overlap)<max(1,(len(wanted)+1)//2):
            continue
        score=(len(overlap),len(wanted & keywords(text)),int(" "+key+" " in " "+clean(text)+" "))
        ranked.append((score,-pos,heading,text,anchor))
    top=sorted(ranked,reverse=True)[:6]
    if not top:
        return None
    if len(top)==1 and wanted<=keywords(top[0][3]):
        return Fact(topic,url,*top[0][2:])
    choices=tuple(Choice("passage",(h+" | " if h else "")+line,i) for i,(_,_,h,line,_) in enumerate(top))
    view=View(url,1,(),"",0,0,"",())
    choice=planner(topic,view,choices+(Choice("blocked","No confident match"),),(),stop,passages=True)
    if choice not in choices:
        return None
    return Fact(topic,url,*top[choice.target][2:])


def read_page(agent):
    t=agent.transport
    before=agent.inspect()
    tabs=t.tabs()
    data=t.active.evaluate(OBSERVE)
    after=agent.inspect()
    if (tabs!=t.tabs() or before["gen"]!=after["gen"] or
            before["url"]!=data["url"] or after["url"]!=data["url"]):
        raise AssistantError("Page changed while reading. Start a fresh review.")
    return after,passages(data["rows"])


def follow(agent,label,destination=None):
    step=agent.revise('Open "' +label+'" in a new tab')
    if not agent.routine(step) or step.kind!="new":
        raise AssistantError("No unique routine document link for "+label+". Check the site.")
    if destination and step.dest!=destination:
        raise AssistantError("Source destination changed. Nothing saved.")
    agent.run_routine(step)


def collect(job,stop,progress,*,expected=None,transport=None,planner=local_choice,comparing=False):
    """Rebuild the approved route from fresh links. No clicks, queries or private tabs."""
    factory=transport or Edge
    t=factory(job.url,stop,headless=True)
    if t.shared:
        raise AssistantError("Research requires isolated Edge.")
    agent=Agent(t,"Observe")
    try:
        progress("Checking "+job.url)
        agent.start()
        if job.link:
            progress("Checking the observed "+job.link+" link")
            follow(agent,job.link,expected.landing if expected else None)
        view,rows=read_page(agent)
        index=t.index
        facts=[]
        for i,topic in enumerate(job.topics):
            agent.guard()
            progress("Checking evidence for "+topic)
            source=view["url"]
            candidates=rows
            prior=expected.facts[i] if expected else None
            matching=[x for x in view["items"] if x["kind"]=="link" and
                      x["label"].casefold()==topic.casefold() and x["href"]!=source]
            labeled=any(clean(h)==clean(topic) for h,_,_ in rows)
            direct=comparing and any(complete(topic,row) for row in rows)
            if (matching and not labeled and not direct and not any("#" in x["href"] for x in matching)
                    and (not prior or prior.url!=source)):
                if t.index!=index:
                    agent.run_routine(agent.revise("Switch to tab "+str(index)))
                fresh=agent.inspect()
                if fresh["url"]!=view["url"] or not all(x in fresh["items"] for x in matching):
                    raise AssistantError("Research link changed. Review again.")
                follow(agent,topic,prior.url if prior else matching[0]["href"])
                page,candidates=read_page(agent)
                source=page["url"]
            if prior:
                if (prior.topic!=topic or prior.url!=source or (prior.heading,prior.text,prior.anchor) not in candidates):
                    raise AssistantError("Source evidence changed. Nothing saved. Research again.")
                fact=prior
            else:
                if comparing:
                    candidates=tuple(row for row in candidates if complete(topic,row))
                fact=select(topic,source,candidates,stop,planner)
                if not fact:
                    raise AssistantError("No supported evidence for "+topic+". Narrow the request or use a more specific public page.")
            facts.append(fact)
        agent.guard()
        return view["url"],tuple(facts)
    finally:
        t.close()


def complete(topic,row):
    """A passing mention of one word in a compound query is not comparable evidence."""
    heading,text,_=row
    return (clean(topic)==clean(heading) or
            (keywords(topic)<=keywords(text) and len(text.split())>=4 and
             not re.match(r"^\s*(?:[0-9.]+ |[|])",text)))


@dataclass(frozen=True)
class Snapshot:
    landing: str
    facts: tuple


def read_public(url,stop,*,process=None):
    """One script-free document, no subrequests, search snippets or link traversal."""
    session=Session("Read public evidence",(url,),stop,online=True,headless=True,process=process)
    try:
        before=session.start()
        data=session.pages[0].evaluate(OBSERVE,True)
        after=session.observe()
        if (before!=after or data["url"]!=url or after.url!=url or after.pages!=(url,)):
            raise AssistantError("Public page changed while reading.")
        rows=data["rows"]
        if url.startswith("https://en.wikipedia.org/wiki/"):
            # Split after sentence punctuation before a footnote. Do not copy
            # another page's reference numbers or join non-contiguous text.
            for row in rows:
                row[1]=re.sub(r"(?<=[.!?])(?:\[\d+\])+(?=\s|$)","",row[1])
        return passages(rows)
    finally:
        session.close()


def gather_discovered(job,stop,progress,expected,reader):
    urls=[]
    facts=[]
    if (not 2<=len(job.urls)<=discovery.LIMIT or job.link or job.show
            or len(set(job.urls))!=len(job.urls) or (expected and len(job.urls)!=2)):
        raise AssistantError("Check the approved source list.")
    for url in job.urls:
        documents.guard(stop)
        if discovery.eligible(url)!=url:
            raise AssistantError("Unverified public address.")
        progress("Checking "+url)
        try:
            rows=reader(url,stop)
        except Exception as exc:
            documents.guard(stop)
            if expected or job.original:
                raise AssistantError("Reviewed source unavailable. Nothing saved. "+url) from exc
            progress("Skipping unavailable page "+url)
            continue
        documents.guard(stop)
        group=[]
        for topic in job.topics:
            if expected:
                prior=expected.facts[len(facts)+len(group)]
                if (prior.url!=url or prior.topic!=topic or (prior.heading,prior.text,prior.anchor) not in rows):
                    raise AssistantError("Source evidence changed. Nothing saved. "+url)
                group.append(prior)
            else:
                row=discovery.evidence(topic,rows)
                if not row:
                    break
                group.append(Fact(topic,url,*row))
        if len(group)==len(job.topics):
            facts.extend(group)
            urls.append(url)
            if len(urls)==2:
                break
    documents.guard(stop)
    if len(urls)!=2:
        raise AssistantError("Could not verify two matching sources. Nothing saved. Try another topic or name two pages.")
    return tuple(urls),tuple(facts)


def gather(job,stop,progress,expected=None,*,reader=None,**options):
    """One bounded session per reviewed host. Rechecks never ask the model to reselect."""
    if job.discovered:
        # Never keep a browser alive across approvals or reuse a site's storage.
        with closing(StaticProcess()) as process:
            def isolated(url,token):
                return read_public(url,token,process=process)
            return gather_discovered(job,stop,progress,expected,reader or isolated)
    facts=[]
    landings=[]
    count=len(job.topics)
    for i,url in enumerate(job.urls):
        documents.guard(stop)
        prior=None
        if expected:
            prior=Snapshot(((expected.landing,)+expected.other_landings)[i],
                           expected.facts[i*count:(i+1)*count])
        site=replace(job,url=url,others=(),original=None)
        try:
            landing,group=collect(site,stop,progress,expected=prior,comparing=bool(job.others),**options)
        except Exception as exc:
            documents.guard(stop)
            if not job.others:
                raise
            reason=str(exc) if isinstance(exc,AssistantError) else "Page unavailable. Check its exact address."
            raise AssistantError("Could not verify "+url+". "+reason) from exc
        if prior and prior!=Snapshot(landing,group):
            raise AssistantError("Sources changed. Nothing saved.")
        landings.append(landing)
        facts.extend(group)
    documents.guard(stop)
    return tuple(landings),tuple(facts)


def research(job,stop,progress,**options):
    if job.original:
        job.original.check(stop)
    landings,facts=gather(job,stop,progress,**options)
    documents.guard(stop)
    if job.discovered:
        # Discard unused candidates before review. Saving can never substitute a new site.
        job=replace(job,url=landings[0],others=landings[1:])
    with ExitStack() as hold:
        folder=new_note.folder_identity(hold)
    draft=Draft(job,facts,folder,landings[0],Desktop().resolve("notepad") if job.show else (),landings[1:])
    draft.note
    return draft


def create(draft,stop,progress,**options):
    note=draft.note
    if draft.job.show and Desktop().resolve("notepad")!=draft.launcher:
        raise AssistantError("Notepad launcher changed. Review the task again.")
    progress("Rechecking the reviewed public sources before creating the file")
    until=time.monotonic()+90
    gather(draft.job,stop,progress,expected=draft,**options)
    if time.monotonic()>=until:
        raise AssistantError("Source check expired. Nothing saved.")
    documents.guard(stop)
    progress("Creating and checking "+note.name)
    if draft.job.others:
        data=note.render()
        note.verify(data,lambda:documents.guard(stop))
        with ExitStack() as hold:
            if draft.job.original:
                draft.job.original.check(stop,hold)
            message=new_note._write_once(note.path,data,stop,draft.folder)
        # Only the most recent report is eligible for follow-ups.
        draft=replace(draft,job=replace(draft.job,original=None))
    else:
        message=new_note._create(note,stop,folder=draft.folder)
    if message!="Saved and verified "+str(note.path):
        raise AssistantError(message)
    try:
        saved=Saved(draft,documents.inspect(note.path,stop),time.monotonic()+300)
        saved.check(stop)
        return saved
    except (AssistantError,OSError) as exc:
        raise AssistantError("File created. Check the file before continuing. "+str(note.path)) from exc


def visible_report(desktop,note,stop):
    """Read-only proof. No focus changes, global keys, clipboard or edit messages."""
    documents.guard(stop)
    title=note.name+" - Notepad"
    target=desktop.find(title)
    app=desktop.identify(target.handle)
    if (not app or app.title!="notepad" or app.pid!=target.pid
            or target.window_class.lower()!="notepad" or target.title!=title):
        raise AssistantError("Unexpected report window.")
    api=desktop.api
    root=w.HWND(target.handle)
    editors=[]
    def eligible(hwnd):
        pid=w.DWORD()
        cls=c.create_unicode_buffer(128)
        return (api.IsChild(root,hwnd) and api.IsWindowVisible(hwnd) and api.IsWindowEnabled(hwnd)
                and api.GetWindowThreadProcessId(hwnd,c.byref(pid)) and pid.value==target.pid
                and api.GetClassNameW(hwnd,cls,len(cls))
                and cls.value.lower() in ("edit","richeditd2dpt","richedit50w"))
    @c.WINFUNCTYPE(w.BOOL,w.HWND,w.LPARAM)
    def visit(hwnd,_):
        if eligible(w.HWND(hwnd)):
            editors.append(hwnd)
        return True
    api.EnumChildWindows(root,visit,0)
    if len(editors)!=1 or desktop.find(title)!=target:
        raise AssistantError("Report editor unavailable or ambiguous.")
    hwnd=w.HWND(editors[0])
    documents.guard(stop)
    buf=c.create_unicode_buffer(4800)
    copied=c.c_size_t()
    if (not eligible(hwnd) or
            not api.SendMessageTimeoutW(hwnd,13,len(buf),buf,2,300,c.byref(copied))
            or not 0<copied.value<len(buf)-1 or not eligible(hwnd)
            or desktop.find(title)!=target
            or buf.value.replace("\r\n","\n").replace("\r","\n")!=note.body):
        raise AssistantError("Report text or editor changed.")
    documents.guard(stop)
    return target


def open_saved(job,stop,progress):
    """Read back the selected saved document. Never type into an existing editor."""
    desktop=Desktop()
    with ExitStack() as hold:
        note=job.saved.check(stop,hold)
        proof=desktop.resolve("notepad")
        if proof!=job.launcher:
            raise AssistantError("Notepad launcher changed. Review again.")
        progress("Opening and verifying "+note.name+" in Notepad")
        documents.guard(stop)
        subprocess.Popen([str(proof[0]),str(note.path)],shell=False,cwd=proof[0].parent)
        until=time.monotonic()+7
        while not stop.is_set() and time.monotonic()<until:
            try:
                return visible_report(desktop,note,stop)
            except AssistantError:
                stop.wait(.12)
        documents.guard(stop)
        raise AssistantError("Notepad text or window unconfirmed. Check the saved document.")
