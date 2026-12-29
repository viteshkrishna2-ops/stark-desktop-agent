"""Reviewed, local text search over one public HTML page and one exact link."""
from dataclasses import dataclass
import re
from time import monotonic

from web_plan import AssistantError, INJECTION, SENSITIVE, options, validate_url
from web_session import Session

HOST = r"(?:https://)?[a-z0-9.-]+\.[a-z]{2,}(?:/[a-z0-9_./~-]*)?"
TERM = r"[a-z0-9][a-z0-9 ,'-]{0,69}"

RISK = re.compile(r"\b(?:sign|log|register|logout|subscribe|cart|checkout|pay|remove|edit|post|"
                  r"message|share|upload|reset|confirm|join|apply|cancel|reply|redirect|callback|"
                  r"add|vote|donate|book|unsubscribe|activate|redeem|invite|action|new)\b",re.I)


@dataclass(frozen=True)
class Request:
    url: str
    link: str
    phrase: str
    rendered: bool=False
    expand: str=""
    target: str=""

    def review(self):
        if self.rendered:
            step = ("Follow "+self.link+" to "+self.target if self.target else
                    "Expand "+self.expand if self.expand else "")
            return "Read "+self.url+"\n"+step+"\nRender inline scripts offline. Find locally: "+self.phrase
        via = f' and follow "{self.link}" on this same host' if self.link else ''
        return (f"Read {self.url}{via}.\nFind locally: {self.phrase}\n"
                "Public HTML only. Site sees up to two page requests. No forms or sign-in.")


# Hand-reviewed destinations only. Never ask a model for an address.
SITES = {
    "python": "www.python.org",
    "python website": "www.python.org",
    "python docs": "docs.python.org/3/",
    "python documentation": "docs.python.org/3/",
    "wikipedia": "en.wikipedia.org/wiki/Main_Page",
    "english wikipedia": "en.wikipedia.org/wiki/Main_Page",
    "mdn": "developer.mozilla.org/en-US/",
    "mozilla developer network": "developer.mozilla.org/en-US/",
    "w3c": "www.w3.org",
}
KNOWN = "|".join(re.escape(x) for x in sorted(SITES,key=len,reverse=True))
ASK = r"(?:find|look for|search for|locate|look up|show me|check for)"


def normalize_site(text):
    text = re.sub(r"^(?:(?:now|also|then) )?(?:(?:could|would|can) you )?(?:please )?", "", text.strip(),flags=re.I)
    # Resolve names only in the destination slot, never inside the search phrase.
    simple = re.fullmatch(rf"(?:check|search|look on) (?:the )?({KNOWN}) for ({TERM})[.?!]?",text,re.I)
    if simple:
        return "On "+SITES[simple[1].lower()]+" find "+simple[2]
    prefix = re.fullmatch(
        rf"(?:on|at|open|visit|go to|check) (?:the )?({KNOWN}),? "
        rf"(?:(?:and|then) )?((?:(?:open|follow) {TERM}? (?:and|then) )?{ASK} {TERM}[.?!]?)",
        text,re.I)
    if prefix:
        return "On "+SITES[prefix[1].lower()]+" "+prefix[2]
    suffix = re.fullmatch(rf"({ASK} {TERM}?) (?:on|at|in) (?:the )?({KNOWN})[.?!]?",text,re.I)
    if suffix:
        return suffix[1]+" on "+SITES[suffix[2].lower()]
    return text


def followup(text,previous):
    if len(text)>160 or not text.isascii() or not text.isprintable():
        return None
    m=re.fullmatch(rf"(?:(?:now|also|then) )?(?:{ASK}|what about|how about) "
                   rf"({TERM}?)(?: (?:there|on that site|on the same page))?[.?!]?",text,re.I)
    if not m or not re.search(r"(?i)^(?:what about|how about|now |also |then )|"
                              r" (?:there|on that site|on the same page)[.?!]?$",text):
        return None
    if re.search(r"(?i)\b(?:on|at|in|instead|open|switch|visit|except|without|not|don't)\b",m[1]):
        return None
    old=parse_site(previous)
    if not old:
        return None
    if old.rendered:
        step=(" then follow "+old.link+" to "+old.target if old.target else
              " then expand "+old.expand if old.expand else "")
        new="Render "+old.url+step+" then find "+m[1]
        return new if parse_site(new) else None
    via="open "+old.link+" then " if old.link else ""
    new="On "+old.url+" "+via+"find "+m[1]
    return new if parse_site(new) else None


def parse_site(text):
    if not text or len(text)>320 or not text.isascii() or not text.isprintable():
        return None
    if re.match(r"(?i)^(?:please )?render\b",text):
        text = re.sub(r"(?<=[a-zA-Z]) dot (?=[a-zA-Z])",".",text,flags=re.I)
    # Explicit opt-in. A link label alone never authorizes a second GET.
    if re.match(r"(?i)^(?:please )?render\b",text):
        m = re.fullmatch(rf"(?i)(?:please )?render ({HOST})(?: then (?:expand ({TERM}?)|follow ({TERM}?) to ({HOST})))? (?:then|and) {ASK} ({TERM})[.?!]?",text)
        if not m or SENSITIVE.search(text) or INJECTION.search(text):
            raise AssistantError("Try Render docs.python.org/3/ and find Python.")
        host,expand,label,target,phrase=m.groups()
        from rendered_site import allowed
        def exact(raw):
            host,_,path=re.sub("^https://","",raw,flags=re.I).partition("/")
            url="https://"+host.lower()+"/"+path
            allowed(url)
            return url
        url=exact(host)
        if (target and allowed(exact(target)).hostname!=allowed(url).hostname) or RISK.search(label or expand or ""):
            raise AssistantError("Use a safe control and the same reviewed host.")
        return Request(url,label or "",phrase,True,expand or "",exact(target) if target else "")
    text = normalize_site(text)
    text = re.sub(r"(?<=[a-zA-Z0-9]) dot (?=[a-zA-Z])",".",text,flags=re.I)
    m = re.fullmatch(rf"on ({HOST}),? (?:(?:open|follow) ({TERM}?) (?:then|and) )?{ASK} ({TERM})[.?!]?",text,re.I)
    if m:
        site,link,phrase=m.groups()
    else:
        m = re.fullmatch(rf"{ASK} ({TERM}?) (?:on|at) ({HOST})[.?!]?",text,re.I)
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
    if request.rendered:
        from rendered_site import render
        return render(request,stop,progress,fixtures)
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
