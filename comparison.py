"""Full-utterance comparison and revision commands. Addresses never come from page text."""
import re
from urllib.parse import urlsplit

from site_search import SITES
from web_plan import AssistantError, validate_url

PLACES={
    **SITES,
    "python overview":"www.python.org/about/",
    "python tutorial":"docs.python.org/3/tutorial/index.html",
    "python glossary":"docs.python.org/3/glossary.html",
    "python documentation glossary":"docs.python.org/3/glossary.html",
    "python docs glossary":"docs.python.org/3/glossary.html",
    "iana":"www.iana.org/help/example-domains",
    "iana example domains":"www.iana.org/help/example-domains",
    "example dot com":"example.com/",
    "example domain":"example.com/",
}
ALIASES="|".join(re.escape(x) for x in sorted(PLACES,key=len,reverse=True))
ADDRESS=rf"(?:(?:https://)?[a-z0-9.-]+\.[a-z]{{2,}}(?:/[\w./~-]*)?|{ALIASES})"
SITE=rf"(?:the )?({ADDRESS})"
JOIN=r"(?:, ?(?:and )?| (?:and|with|against|versus|vs\.?|to) )(?:on |from )?"
PAIR=rf"{SITE}{JOIN}{SITE}(?:{JOIN}{SITE})?"
ROUTE=r"(?:from|on|using|across|between|at|according to|consult|check|use)"
COMPARE=r"(?:compare|contrast|cross[- ]check|research|look up|check|investigate|gather|find out|find)"
OUTPUT=r'(?:a |a new |new )?(?:formatted )?(?:word |docx )?(?:comparison |research )?(?:report|document|file|brief|table)'
NAME=r'(?:"([^"]+)"|([^"]+))'
END=re.compile(
    rf'(?i)(?:, |,? (?:and then |then |and )?)(?:save|write|put|store|create|make|export|keep) '
    rf'(?:(?:it|this|that|them|the (?:results?|findings|comparison|report|revision|copy)) )?'
    rf'(?:(?:as|in|into|to) )?(?:{OUTPUT} )?(?:named|called|titled|as|under) {NAME}$')
FRONT=re.compile(rf'(?i)(?:write|create|make|prepare|save|give me) (?:me )?{OUTPUT} '
                 rf'(?:named|called|titled) (?:"([^"]+)"|([^"]+?)) (?:about|on|covering|for|comparing) (.+)')
HELP="Name a topic, two or three public sites and a new Word filename. Try “Compare modules on Python overview and Python tutorial and save as Module notes”."


def address(value):
    value=PLACES.get(value.lower(),value)
    host,_,path=re.sub("^https://","",value,flags=re.I).partition("/")
    return validate_url("https://"+host.lower()+"/"+path)


def parse(text):
    """Return a proposal only when there is an explicit comparison or Word output."""
    if not re.search(r"(?i)\b(?:compare|contrast|cross[- ]check|comparison|word (?:report|document|file|brief|table)|docx)\b",text):
        return None
    if not re.search(r"(?i)\b(?:write|create|make|prepare|save|put|store|export|keep|give me)\b",text):
        return None
    # Leave named local document operations and single-site text requests alone.
    if not re.search(rf"(?i)(?:^| ){PAIR}(?=,| |$)",text):
        if re.search(r"(?i)\b(?:compare|contrast|cross[- ]check|comparison)\b",text) and (
                re.search(r"\b\d+(?:\.\d+){3}\b",text) or
                len(re.findall(r"(?i)\b[a-z0-9.-]+\.[a-z]{2,}\b(?!\.)(?<!\.txt)(?<!\.docx)",text))>1):
            raise AssistantError(HELP)
        return None
    end=END.search(text)
    front=FRONT.fullmatch(text)
    if end:
        name=end[1] or end[2]
        body=text[:end.start()].strip(" ,")
    elif front:
        name=front[1] or front[2]
        body=front[3]
    else:
        raise AssistantError(HELP)
    body=re.sub(r"(?i)^(?:compare|contrast|cross[- ]check) (?:what |how )?","",body)
    after=re.fullmatch(rf"(?i)(.+?),? {ROUTE} {PAIR}",body)
    before=re.fullmatch(rf"(?i)(?:{ROUTE} )?{PAIR},? (?:and |then )?(?:(?:{COMPARE}|for|about|on|say about|describe|define) )?(.+)",body)
    if after:
        topics,*sites=after.groups()
    elif before:
        *sites,topics=before.groups()
    else:
        raise AssistantError(HELP)
    topics=re.sub(r"(?i)^(?:compare|contrast|cross[- ]check) ","",topics)
    if re.search(r"(?i)\b(?:on|from|using|visit|website|consult|versus|against|across|with|then)\b|[a-z]\.[a-z]",topics):
        raise AssistantError(HELP)
    urls=tuple(address(s) for s in sites if s)
    if len({urlsplit(u).hostname.removeprefix("www.") for u in urls})!=len(urls):
        raise AssistantError("Choose separate public websites for comparison.")
    return urls,topics,name


def revision(text,topics):
    """Specify a new filename every time. No implicit write, overwrite or site change."""
    end=END.search(text)
    if not end:
        return None
    body=text[:end.start()].strip(" ,")
    edit=re.fullmatch(r"(?i)(?:revise (?:it|the report) (?:to |by )?)?"
                      r"(add|include|keep only|remove|drop) (.+?)(?: (?:to|from|in) (?:it|the report|the comparison))?",body)
    if edit:
        operation,topic=edit[1].lower(),edit[2].strip(' "')
        previous=next((t for t in topics if t.casefold()==topic.casefold()),None)
        if operation in ("add","include"):
            if re.search(r"(?i)\b(?:and|using|from|website|on|with|then)\b|[a-z]\.[a-z]",topic):
                raise AssistantError("Add one topic on the same sites.")
            updated=topics+(topic,)
        elif previous:
            updated=(previous,) if operation=="keep only" else tuple(t for t in topics if t!=previous)
        else:
            raise AssistantError("Name an exact topic in the saved comparison.")
    elif re.fullmatch(r"(?i)(?:refresh|update|recheck) (?:it|the report|the comparison)",body):
        updated=topics
    else:
        return None
    return updated,end[1] or end[2]
