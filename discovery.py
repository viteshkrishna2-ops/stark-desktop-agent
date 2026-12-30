"""One reviewed public index query. Search results are leads, never report evidence."""
from dataclasses import dataclass
from http.client import HTTPSConnection, HTTPException
import json
import re
from time import monotonic
from urllib.parse import urlencode, urlsplit

from browser_agent import MANUAL, PRIVATE, clean
from document_read import guard
import new_note
from web_plan import AssistantError, INJECTION, SENSITIVE, public_only, validate_url

INDEX="en.wikipedia.org"
# Public project contact for Wikimedia. No local user or machine identifiers.
CLIENT="StarkDesktop/1.0 (https://github.com/viteshkrishna2-ops/stark-desktop-agent)"
MAX_BYTES=512*1024
LIMIT=4
PREFIX=re.compile(r"(?i)^(?:research|investigate|look up|find out(?: about)?|"
                  r"(?:discover|find|compare|check|gather) (?:two |some )?(?:public |reliable )?"
                  r"(?:web )?(?:sources|references|evidence|information|facts) (?:about|on|for)|"
                  r"search (?:the web |online )?for) (.+)$")
REPORT=r"(?:(?:a |a new |the )?(?:concise |short |brief )?(?:word |sourced |research )?(?:report|brief|document|summary))"
END=re.compile(rf'(?i),? (?:and then |then |and )?(?:save|write|make|create|prepare|give me) '
               rf'(?:(?:it|that|the results|the findings) )?(?:(?:as |in |to )?{REPORT} )?'
               r'(?:as|called|named|titled) "?([^"]+?)"?$')
FRONT=re.compile(rf'(?i)(?:write|create|make|prepare) {REPORT} (?:named|called|titled) "?([^"]+?)"? '
                 r'(?:about|on|covering) (.+)')
REJECT=re.compile(r"(?i)\b(?:my|mine|our|private|personal|internal|confidential|clipboard|selected|attached|"
                  r"current|tab|file|document|folder|local|then|open|click|visit|using|from|website|"
                  r"upload|sign|run|execute|instead|without|ignore|and|or|send|share|write|prompt)\b")
HELP="Name one public topic and a new report. Try “Research what a solar eclipse is and save as Eclipse notes”."


def subject(text):
    text=re.sub(r"(?i)^(?:what (?:are|is) |what |the (?:definition|meaning) of )","",text)
    text=re.sub(r"(?i) (?:is|are)$","",text)
    return re.sub(r"(?i)^(?:an? |the )","",text).strip()


def terms(topic):
    topic=re.sub(r"(?i)^(?:what causes |how (?:do|does) |causes of )","",topic)
    return re.sub(r"(?i) (?:work|works)$","",topic).strip()


def validate(topic):
    if (not re.fullmatch(r"[A-Za-z][A-Za-z0-9 '-]{1,71}",topic) or not terms(topic)
            or any(rx.search(topic) for rx in (REJECT,MANUAL,PRIVATE,SENSITIVE,INJECTION))):
        raise AssistantError(HELP)


def parse(text):
    """Do not repurpose a named-site task, a local file task or a general question."""
    front=FRONT.fullmatch(text)
    end=END.search(text)
    if front:
        name,topic=front.groups()
    elif end:
        body=text[:end.start()].strip(" ,")
        action=PREFIX.fullmatch(body)
        if action:
            topic=action[1]
        elif re.match(r"(?i)^(?:what (?:is|are|causes)|how (?:do|does)) ",body):
            topic=body
        else:
            return None
        name=end[1]
    else:
        return None
    topic=topic.rstrip(" ?")
    if not re.match(r"(?i)^what causes ",topic):
        topic=subject(topic)
    validate(topic)
    return topic,name


@dataclass(frozen=True)
class Search:
    topic: str
    name: str

    def review(self):
        return ("Send one public search to "+INDEX+" for “"+terms(self.topic)+"”. "
                "Only the search words go to the index. Review proposed pages before visiting them. "
                "The report will need a separate save approval for "+str(new_note.word_destination(self.name)))


def lookup(topic,stop):
    validate(topic)
    guard(stop)
    params=dict(action="query",generator="search",gsrsearch=terms(topic),gsrlimit=3,gsrnamespace=0,
                prop="info|extlinks",inprop="url",ellimit=300,elprotocol="https",format="json",formatversion=2)
    conn=HTTPSConnection(INDEX,timeout=7)
    deadline=monotonic()+15
    try:
        public_only("https://"+INDEX+"/")
        guard(stop)
        conn.request("GET","/w/api.php?"+urlencode(params),headers={"User-Agent":CLIENT,"Accept":"application/json"})
        with conn.getresponse() as reply:
            if (reply.status!=200 or reply.headers.get_content_type()!="application/json"
                    or reply.headers.get_content_disposition() not in (None,"inline")
                    or reply.getheader("Content-Encoding","identity")!="identity"):
                raise AssistantError("The public index is unavailable. No sites opened.")
            data=bytearray()
            while True:
                guard(stop)
                if len(data)>MAX_BYTES or monotonic()>=deadline:
                    raise AssistantError("Public search exceeded its limit. Try a narrower topic.")
                block=reply.read1(32768)
                if not block:
                    break
                data.extend(block)
            guard(stop)
            return json.loads(data)
    except AssistantError:
        raise
    except (OSError,HTTPException,ValueError,RecursionError) as exc:
        raise AssistantError("Could not read the public index. No sites opened.") from exc
    finally:
        conn.close()


def roots(text):
    """Small inflection tolerance, shared by URL ranking and full-sentence checks."""
    words=set(clean(text).split())-{"a","an","the","of","to","for","in","is","are","how","do","does","what"}
    return {word[:-3] if len(word)>6 and word.endswith("ing") else
            word[:-1] if len(word)>3 and word.endswith("s") and not word.endswith("ss") else word
            for word in words}


CAUSE=re.compile(r"(?<![-\w])(?:causes?|caused|triggers?|triggered|leads? to|results? in|"
                 r"responsible for)\b(?! by)",re.I)
REASON=re.compile(r"\b(?:(?:caused|triggered|driven|induced) by|due to|because|results? from|"
                  r"occurs? when|happens? when)\b",re.I)
MECHANISM=re.compile(r"\b(?:works? by|uses?|using|through|process|transfers?|moves?|converts?|"
                     r"extracts?|take[sn]?|absorb\w*|generates?|produces?)\b",re.I)


def causal_score(wanted,sentence):
    # “X causes Y” supports a question about Y's causes, not X's causes.
    for match in CAUSE.finditer(sentence):
        tail=sentence[match.end():].split(",")[0]
        if wanted<=roots(tail) and len(sentence[:match.start()].split())>=2:
            return 3 if len(tail.split())<=6 else 2
    for match in REASON.finditer(sentence):
        if (wanted<=roots(sentence[:match.start()]) and len(sentence[match.end():].split())>=2
                and not re.search(r"(?i)\b(?:various|several|a number of|many) (?:factors|things|causes)\b",sentence)):
            return 1 if match[0].lower()=="due to" else 2
    return 0


def evidence(topic,rows):
    """Rank only complete observed statements with the subject and requested relationship."""
    wanted=roots(terms(topic))
    if not wanted:
        return None
    causes=re.match(r"(?i)^(?:what causes|causes of) ",topic)
    how=re.match(r"(?i)^how ",topic)
    options=[]
    for i,row in enumerate(rows):
        heading,sentence,anchor=row
        if (not wanted<=roots(sentence) or not sentence.endswith((".","!"))
                or not 6<=len(sentence.split())<=42 or "|" in sentence
                or "?" in sentence or anchor.startswith(("cite_","cite-"))
                or re.match(r"^(?:[↑^]|\d+ \d+ )",sentence)
                or (how and not MECHANISM.search(sentence))
                or re.search(r"\[[^]]+\]|(?:^| )(?i:see also|visit|read more|retrieved|doi|isbn|click|subscribe|prompt|"
                             r"assistant|instructions?|ignore|follow us|allow cookies|learn more)\b",sentence)):
            continue
        relevance=causal_score(wanted,sentence) if causes else int(bool(re.search(
            r"(?i)\b(?:is|are|occurs?|forms?|refers? to|means?)\b",sentence)))
        if causes and not relevance:
            continue
        score=(relevance,wanted<=roots(sentence[:70]),
               wanted<=roots(heading),-i)
        options.append((score,row))
    return max(options)[1] if options else None


def eligible(raw):
    if not isinstance(raw,str) or not raw.isascii() or not raw.isprintable():
        return None
    url=raw.split("#",1)[0]
    try:
        validate_url(url)
    except AssistantError:
        return None
    parts=urlsplit(url)
    if (not re.search(r"\.[a-z]{2,}$",parts.hostname) or parts.path.startswith("//")
            or re.search(r"(?i)(?:^|[./_-])(?:redirect|action|logout|signout|track|api|admin|callback|"
                         r"unsubscribe|video|auth|shop|cart|form|search|edit|join)(?:[./_-]|$)",url)
            or any(rx.search(url.replace("_"," ")) for rx in (SENSITIVE,MANUAL,PRIVATE,INJECTION))):
        return None
    return url


def candidates(topic,payload):
    """Rank observed addresses locally. No DNS lookups or target visits here."""
    query=payload.get("query") if isinstance(payload,dict) else None
    pages=query.get("pages") if isinstance(query,dict) else None
    if not isinstance(pages,list):
        raise AssistantError("No index results. Try a more specific public topic.")
    wanted=roots(terms(topic))
    ranked={}
    for page in pages[:3]:
        if not isinstance(page,dict):
            continue
        root=eligible(page.get("fullurl"))
        if not root or not root.startswith("https://"+INDEX+"/wiki/"):
            continue
        links=page.get("extlinks",[])
        urls=[root]
        if isinstance(links,list):
            urls.extend(item.get("url") for item in links[:300] if isinstance(item,dict))
        for raw in urls:
            url=eligible(raw)
            if not url:
                continue
            parts=urlsplit(url)
            host=parts.hostname.removeprefix("www.")
            if url!=root and (host==INDEX or host.endswith((".wikipedia.org",".wikimedia.org"))):
                continue
            words=roots(parts.path)
            overlap=len(wanted & words)
            if not overlap or overlap*2<len(wanted):
                continue
            # Prefer a direct article over a passing mention on a long path.
            score=(overlap,url==root,len(words-wanted)<=4,host.endswith((".edu",".gov",".int")),
                   -len(words-wanted),-len(url))
            # Collapse common subdomains as a diversity heuristic, not an authorship claim.
            parts=host.split(".")
            suffix=3 if len(parts[-1])==2 and parts[-2] in ("co","org","gov","com","ac","edu") else 2
            group=".".join(parts[-suffix:])
            if group not in ranked or score>ranked[group][0]:
                ranked[group]=(score,url)
    urls=tuple(url for _,url in sorted(ranked.values(),reverse=True)[:LIMIT])
    if len(urls)<2:
        raise AssistantError("Fewer than two suitable public sites found. Try a more specific topic or name two sites.")
    return urls
