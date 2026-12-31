"""Parse desired desktop outcomes. Control discovery happens only after review."""
from dataclasses import dataclass
import re

from web_plan import AssistantError


@dataclass(frozen=True)
class Objective:
    target: int
    verb: str
    label: str
    value: str=""
    tab: str=""

    def describe(self):
        if self.verb=="search":
            return "Prepare a search field. May reveal advanced view. No typing or submission."
        if self.verb=="filter":
            return f'Prepare the blank filter with “{self.value}”. No submission.'
        if self.verb=="hide":
            return f'Hide “{self.label}” using a display checkbox.'
        return f'Show “{self.label}” using a tab, tree item or display checkbox.'


PREFIX=r"(?:i(?:'d| would) like (?:to )?|i (?:need|want) (?:to )?|let me |help me )?"
VIEW=(r"(?:(?:show|bring up|pull up|display)(?: me)?|take me to|go to|navigate to|"
      r"see|view|look at|where (?:can i (?:find|see)|is|are)|get me to)")
SEARCH=(r"(?:get (?:ready|set) (?:to |for (?:a )?)|prepare (?:for )?|i (?:want|need) to )?"
        r"(?:(?:look up|search for|find) (?:a )?(?:character|symbol)(?: by name)?|"
        r"(?:(?:a |the )?(?:character |symbol )?)?search(?: by name| field| box)?|"
        r"search (?:by|for a) name)")
FILTER=r'(?:prepare (?:the )?|set (?:up )?(?:the )?)?filter(?: (?:by|for|to|with))? "([a-z0-9][a-z0-9 ,.-]{0,49})"'
OUTCOME=re.compile(rf"(?i)^{PREFIX}(?:{VIEW}|hide|{SEARCH}|{FILTER})(?: |$)")
UNSAFE=re.compile(r"(?i)\b(?:change|edit|write|clear|rename|move|copy|create|add|paste|open|press|"
                  r"toggle|click|type|run|execute|uninstall|activate|enable|disable|switch|apply|"
                  r"turn|only if|then|and|or|but|except|avoid|unless|don't|never|not|instead|no)\b")
HELP="Try “Show me the audio devices in System Information”. Name one exact open window per goal."


def parse(text,title_pattern,sensitive):
    """Accept a whole request, with a named window before or after the outcome."""
    text=text.replace("’","'").rstrip(" .!?")
    lead=rf"(?:in|inside|using) (?:the window )?{title_pattern}(?:, +| +(?={PREFIX}(?:{VIEW}|hide|{SEARCH}|{FILTER})))"
    names=[]
    goals=[]
    for part in re.split(r"(?i)[,.]? (?:and then|then) ",text):
        part=part.strip()
        prefix=re.fullmatch(lead+r"(.+)",part,re.I)
        suffix=re.fullmatch(rf"(.+?) (?:in|inside|using) (?:the window )?{title_pattern}",part,re.I)
        ready=re.fullmatch(rf"get {title_pattern} ready (?:to|for) (.+)",part,re.I)
        if prefix:
            title=prefix[1] or prefix[2]
            action=prefix.groups()[-1]
        elif suffix:
            action,title=suffix[1],suffix[2] or suffix[3]
        elif ready:
            title,action=ready[1] or ready[2],ready[3]
            if not re.fullmatch(SEARCH,action,re.I):
                raise AssistantError(HELP)
        elif goals:
            title,action=names[goals[-1].target],part
        else:
            return None
        if not OUTCOME.match(action):
            if not goals:
                return None
            raise AssistantError(HELP)
        if len(text)>480 or not text.isprintable() or len(goals)>=3:
            raise AssistantError("Give up to three short desktop goals.")
        title=title.strip()
        if (not title or sensitive(title) or sensitive(action) or UNSAFE.search(action) or
                action.count('"')%2 or not part.isprintable()):
            raise AssistantError("Only non-sensitive local display, search and filter goals are available.")
        if title not in names:
            names.append(title)
        subject=re.sub("^"+PREFIX,"",action,flags=re.I)
        tab=""
        on_tab=re.fullmatch(r"(.+?) (?:on|in) (?:the )?([a-z0-9][a-z0-9 -]{0,38}?) (?:tab|page|section)",subject,re.I)
        if on_tab:
            subject,tab=on_tab.groups()
        value=""
        fill=re.fullmatch(FILTER,subject,re.I)
        if fill:
            mode,label,value="filter","Filter",fill[1]
        elif re.fullmatch(SEARCH,subject,re.I):
            mode,label="search","Search"
        else:
            match=re.fullmatch(rf"({VIEW}|hide) (?:the |my |a )?([a-z0-9][a-z0-9 -]{{0,65}})",subject,re.I)
            if not match:
                raise AssistantError(HELP)
            mode="hide" if match[1].lower()=="hide" else "show"
            label=match[2].strip()
        goals.append(Objective(names.index(title),mode,label,value,tab))
    return tuple(names),tuple(goals)
