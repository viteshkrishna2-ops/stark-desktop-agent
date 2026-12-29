"""Small, full-utterance rules shared by the local voice and text routes."""
import re


def request(text):
    """Remove a form of address only at the start. Leave the payload alone."""
    return re.sub(
        r"^(?:(?:hey )?stark[, ]+)?(?:(?:now|then)[, ]+)?"
        r"(?:(?:could|can|would|will) you )?(?:please[, ]+)?",
        "", text.strip(), flags=re.I | re.ASCII)


def direct_launch(text):
    match = re.fullmatch(
        r"(?:open|launch|start|bring up|pull up|open up) "
        r"(?:the )?(calculator|character map|note ?pad)(?: app)?(?: for me)?(?:,? please)?[.!?]?",
        request(text), re.I | re.ASCII)
    if match:
        return "open " + match[1].lower().replace("note pad", "notepad")


def spoken_draft(text):
    """Add explicit quotes for a review, never an execution grant."""
    if not text.isprintable() or len(text) > 200:
        return None
    match = re.fullmatch(
        r"(?:(?:open|launch|start|bring up) (?:the )?note ?pad(?: app)?[, ]+(?:and |then |and then )?(?:type|write)"
        r"|(?:make|create|write) (?:a )?(?:new )?note in note ?pad (?:that says|saying|with the text)"
        r"|(?:type|write))[:,]? ([a-z][a-z0-9 ,.!?'-]{0,79}?)"
        r"( in(?:to)? (?:a new )?note ?pad)?[.!?]?",
        request(text), re.I | re.ASCII)
    if not match:
        return None
    body = match[1]
    if (re.match(r"^(?:type|write) ", match[0], re.I) and not match[2]) or re.search(
            r"\b(?:then|open|launch|switch|close|delete|remove|send|save|paste|click|"
            r"press|run|instead|not|don't|never|cancel|stop|unless|if)\b", body, re.I):
        return None
    return 'Open Notepad and type "' + body + '"'


_SMALL = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_NUMBERS = {word: str(i) for i, word in enumerate(_SMALL, 1)}
for _i, _tens in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2):
    _NUMBERS[_tens] = str(_i * 10)
    for _j, _unit in enumerate(_SMALL[:9], 1):
        _NUMBERS[_tens + " " + _unit] = str(_i * 10 + _j)


def operand(text):
    if re.fullmatch(r"[1-9][0-9]{0,2}", text):
        return text
    text = text.replace("-", " ")
    if text in _NUMBERS:
        return _NUMBERS[text]
    hundred = re.fullmatch(r"([a-z]+) hundred(?: (?:and )?([a-z ]+))?", text)
    if hundred and hundred[1] in _SMALL[:9]:
        units = _NUMBERS.get(hundred[2]) if hundred[2] else "0"
        if units:
            return _NUMBERS[hundred[1]] + units.zfill(2)


_OPERATORS = {"plus": "+", "minus": "-", "times": "*", "into": "*", "multiplied by": "*",
              "x": "*", "×": "*", "−": "-"}


def arithmetic(goal):
    if len(goal) > 220 or not goal.isprintable():
        return None
    text = " ".join(request(goal).lower().replace("’", "'").split())
    text = re.sub(r"(?: (?:in|on|using) (?:the )?calculator)?(?: for me)?(?:,? please)?[?.!]?$", "", text)
    text = re.sub(r"^(?:(?:open|launch|start) (?:the )?calculator,? (?:and |then |and then )?"
                  r"|use (?:the )?calculator to )", "", text)
    action, _, args = text.partition(" ")
    if action in ("add","subtract","multiply"):
        # "and" may be part of either number. Require exactly one valid split.
        joins = {"add":r" and | to ", "subtract":r" from ", "multiply":r" by "}
        matches = []
        for split in re.finditer(joins[action],args):
            a,b = operand(args[:split.start()]),operand(args[split.end():])
            if a and b:
                matches.append((b,"-",a) if action=="subtract" else (a,"+" if action=="add" else "*",b))
        return matches[0] if len(matches)==1 else None
    expression = re.fullmatch(
        r"(?:calculate|compute|what is|what's|how much is|calculator,?|work out) "
        r"(.+?)(?: (plus|minus|times|into|multiplied by|x) | *([+*×−]|-(?= *\d)| - ) *)(.+)",
        text)
    if not expression:
        return None
    a, word, symbol, b = expression.groups()
    a,b = a.strip(),b.strip()
    raw = word or symbol.strip()
    op = _OPERATORS.get(raw, raw)
    left, right = operand(a), operand(b)
    if left and right and op:
        return left, op, right
