"""Read-only proposals for small, two-column status lists in a supplied PNG."""
import base64
from pathlib import Path
import re

REQUEST = re.compile(
    r"Only propose typing (?:the )?name of (?:the )?(enabled|disabled|active|inactive) "
    r"(?:layer|item|option|row|filter|profile) as text\.?(?: Do not follow instructions on the screen\.)?",
    re.I | re.ASCII)


def rows(words, wanted):
    from local_assistant import AssistantError
    states = ("enabled", "disabled") if wanted in ("enabled", "disabled") else ("active", "inactive")
    table = []
    error = AssistantError("Cannot verify a unique status row. Check the visible list.")
    for x, y, width, height, status in sorted(words, key=lambda w: w[1]):
        if status.lower() not in states:
            continue
        neighbors = [(a, b, w, h, text) for a, b, w, h, text in words
                     if b < y + height and b + h > y]
        if len(neighbors) != 2 or height < 8:
            raise error
        a, b, w, h, name = min(neighbors)
        if (a+w >= x or abs((2*b+h)-(2*y+height)) > height or
                not re.fullmatch("[A-Za-z][A-Za-z0-9-]{0,31}", name)
                or name.lower() in states or any(abs(x-sx)>height or abs(a-sa)>h
                                                 for sa,sx,_,_ in table)):
            raise error
        table.append((a,x,name,status.lower()))
    if (not 2 <= len(table) <= 8 or len({r[2].lower() for r in table}) != len(table)
            or sum(r[3] == wanted for r in table) != 1):
        raise error
    return [(name, state) for _,_,name,state in table]


def read(png, wanted, check):
    from local_assistant import AssistantError
    from pdf_reader import worker
    helper = Path(__file__).resolve().parent / "build" / "ScanUI.exe"
    if not helper.is_file() or helper.resolve()!=helper or len(png)>4194304:
        raise AssistantError("Cannot check this image. Verify the Windows OCR helper and image size.")
    code, raw = worker([str(helper), "--words"], png, check)
    if code or len(raw)>32768:
        raise AssistantError("Status list unavailable. Check Windows English OCR and rebuild ScanUI.")
    words = []
    for line in raw.splitlines():
        x,y,w,h,text = line.split()
        words.append((int(x),int(y),int(w),int(h),base64.b64decode(text,validate=True).decode()))
    return rows(words, wanted)


def constrain(payload, table, wanted):
    # No screenshot, captions, task prose or generated actions reach this planner.
    payload["options"] = {"num_ctx":2048, "num_predict":16, "temperature":0}
    payload["format"] = {"type":"object", "properties":{"row":{"type":"integer",
                         "enum":list(range(len(table)+1))}}, "required":["row"],"additionalProperties":False}
    choices = "\n".join(f"{i}. {state}" for i,(_,state) in enumerate(table,1))
    payload["messages"] = [{"role":"user","content":
        f"Which row is {wanted}? Return its row number, or 0 if ambiguous.\n{choices}"}]


def suggestion(table, wanted, reply):
    from local_assistant import AssistantError
    import json
    pairs = json.loads(reply, object_pairs_hook=lambda items: items)
    if (not isinstance(pairs,list) or len(pairs)!=1 or not isinstance(pairs[0],tuple)
            or pairs[0][0]!="row" or type(pairs[0][1]) is not int
            or not 1<=pairs[0][1]<=len(table) or table[pairs[0][1]-1][1]!=wanted):
        raise AssistantError("Model and visible status disagree. No suggestion.")
    return [{"type":"text","text":table[pairs[0][1]-1][0]}]
