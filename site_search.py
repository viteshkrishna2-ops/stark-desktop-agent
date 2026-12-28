"""Reviewed, local text search over one public HTML page and one exact link."""
from dataclasses import dataclass
import re
from time import monotonic

from web_plan import AssistantError, INJECTION, SENSITIVE, options, validate_url
from web_session import Session

HOST = r"(?:https://)?[a-z0-9.-]+\.[a-z]{2,}(?:/[a-z0-9_./~-]*)?"
TERM = r"[a-z0-9][a-z0-9 ,'-]{0,69}"
SEARCH = r"(?:find|look for|search for|locate)"
RISK = re.compile(r"\b(?:sign|log|register|logout|subscribe|cart|checkout|pay|remove|edit|post|"
                  r"message|share|upload|reset|confirm|join|apply|cancel|reply|redirect|callback|"
                  r"add|vote|donate|book|unsubscribe|activate|redeem|invite|action|new)\b",re.I)


@dataclass(frozen=True)
class Request:
    url: str
    link: str
    phrase: str

    def review(self):
        via = f' and follow "{self.link}" on this same host' if self.link else ''
        return (f"Read {self.url}{via}.\nFind locally: {self.phrase}\n"
                "Public HTML only. Site sees up to two page requests. No forms or sign-in.")


def parse_site(text):
    if not text or len(text)>320 or not text.isascii() or not text.isprintable():
        return None
    text = re.sub(r"^(?:please |can you |could you )","",text.strip(),flags=re.I)
    text = re.sub(r"(?<=[a-zA-Z0-9]) dot (?=[a-zA-Z])",".",text,flags=re.I)
    m = re.fullmatch(rf"on ({HOST}),? (?:(?:open|follow) ({TERM}?) (?:then|and) )?{SEARCH} ({TERM})[.?!]?",text,re.I)
    if m:
        site,link,phrase=m.groups()
    else:
        m = re.fullmatch(rf"{SEARCH} ({TERM}?) (?:on|at) ({HOST})[.?!]?",text,re.I)
        if not m:
            return None
        phrase,site=m.groups()
        link=""
    host,slash,path=re.sub("^https://","",site,flags=re.I).partition("/")
    url=validate_url("https://"+host.lower()+"/"+path)
    link=(link or "").strip()
    phrase=phrase.strip()
    if (not phrase or SENSITIVE.search(text) or INJECTION.search(text)
            or RISK.search(link+" "+path.replace("_","-")) or re.search(r"\b(?:then|instead|unless|ignore)\b",phrase,re.I)):
        raise AssistantError("Choose a public reading page and one non-sensitive phrase.")
    return Request(url,link,phrase)


def follow(s,v,label):
    def same(name):
        return " ".join(name.split()).casefold()==label.casefold()
    hrefs={href for kind,name,href,_ in v.items if kind=="a" and same(name)}
    if len(hrefs)!=1:
        return None
    href=next(iter(hrefs))
    if RISK.search(href.replace("_","-")):
        return None
    return next((c for c in options(s.goal,s.urls,v,True)
                 if c.kind=="discover" and c.text==href and same(v.items[c.target][1])),None)


def search(request,stop,progress,fixtures=None):
    if stop.is_set():
        raise AssistantError("Stopped before opening.")
    s=Session("Read public page",(request.url,),stop,fixtures=fixtures,
              online=fixtures is None,headless=True)
    s.deadline=min(s.deadline,monotonic()+60)
    s.site_phrase=request.phrase
    s.explore=True
    try:
        progress("Opening "+request.url)
        s.guard()
        v=s.start()
        options(s.goal,s.urls,v,True)
        if request.link:
            step=follow(s,v,request.link)
            if not step:
                return "Paused. No unique safe link with that label on "+v.url
            progress("Following "+step.text)
            s.guard()
            s.review=(v,step)
            v=s.execute(step)
        options(s.goal,s.urls,v,True)
        if s.observe()!=v:
            raise AssistantError("Page changed. No verified result.")
        s.guard()
        if not v.matches:
            return "No match in sampled page text on "+v.url
        return "Page match from "+v.url+"\n"+"\n".join(v.matches[:2])
    finally:
        s.close()
