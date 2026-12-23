"""Bounded, literal dictation for focused editors. No generated commands or shortcuts."""
import re

from local_assistant import AssistantError, describe_action, validate_action


TASK_LIMIT = 16


def dictation_step(task, history, editor=None):
    """Return None for ambiguous tasks. Recompute one step on every new capture."""
    if len(task) > 2000:
        raise AssistantError("Task exceeds 2000 characters.")
    if re.match(r"append\b", task, re.I):
        match = re.fullmatch(r'append "([^"]+)"(?: to "([^"]+)")?', task, re.I)
        if not match or editor is None:
            raise AssistantError('Use Append " text" with a focused Notepad document.')
        if editor.start != editor.end or editor.end != len(editor.text):
            raise AssistantError("Place the caret at the end without a selection.")
        action = validate_action({"type":"text", "text":match[1]}, 1, 1)
        if history:
            if list(history) == [describe_action(action)] and editor.text.endswith(match[1]):
                return []
            raise AssistantError("Append progress changed. Review the document.")
        editor.after(action)
        return [action]
    replacement = re.fullmatch(
        r"(?:in notepad,\s*)?replace (?:the word )?([\w-]+) with ([\w-]+)\.?",
        task.strip(), re.I | re.ASCII)
    if replacement:
        old, new = replacement.groups()
        if editor is None:
            raise AssistantError("Replacement requires a verified Notepad document.")
        if history == ["press ctrl+a", describe_action({"type":"text","text":new})]:
            if editor.text == new:
                return []
            raise AssistantError("Document changed after replacement.")
        if editor.text != old or old == new:
            raise AssistantError("Replace requires the entire document to equal the old word.")
        if not history:
            return [{"type":"hotkey","keys":["ctrl","a"]}]
        if list(history) != ["press ctrl+a"] or (editor.start, editor.end) != (0, len(old)):
            raise AssistantError("Selection changed. Inspect Notepad and start a new task.")
        return [validate_action({"type":"text","text":new}, 1, 1)]
    if re.match(r"(?:in notepad,\s*)?replace\b", task.strip(), re.I):
        raise AssistantError("Use Replace OLD with NEW on a single-word document.")
    match = re.fullmatch(r"(?:in (?:a |an )?(?:blank )?notepad(?: document)?,\s*)?"
                         r"(?:type|write|insert)(:?)\s+(.+)", task.strip(), re.I | re.S)
    if not match:
        return None
    literal, body = match.groups()
    if literal:
        lines = body.splitlines()
    else:
        body = body.removesuffix(".")
        numbers = re.fullmatch(r"(?:the )?(?:integers|numbers) (\d{1,5}) (?:through|to) "
                               r"(\d{1,5}),? (?:one per line|on separate lines)", body, re.I)
        if numbers:
            start, end = map(int, numbers.groups())
            if not start <= end < start + TASK_LIMIT:
                raise AssistantError("Invalid or oversized range.")
            lines = list(map(str, range(start, end+1)))
        else:
            lines = re.split(r",?\s+(?:start a new line|new line|on a new line),?"
                             r"\s+(?:and )?(?:type |write )?", body, flags=re.I)
            if len(lines) == 1 and not re.search(r"\s+and (?:then )?append\s+", body, re.I):
                return None
            lines = [re.sub(r"\s+and (?:then )?append\s+", " ", line, flags=re.I) for line in lines]
            if any(not re.fullmatch(r"[\w -]+", line, re.ASCII) for line in lines):
                return None
    steps = []
    for i, line in enumerate(lines):
        if i:
            steps.append({"type":"key", "key":"enter"})
        if line:
            steps.append({"type":"text", "text":line})
    if len(steps) > TASK_LIMIT:
        raise AssistantError(f"Dictation needs {len(steps)} steps. Split it into shorter tasks.")
    for step in steps:
        validate_action(step, 1, 1)
    if len(history) > len(steps):
        raise AssistantError("Unexpected editing history.")
    if tuple(map(describe_action, steps[:len(history)])) != tuple(history):
        raise AssistantError("Dictation progress differs. Inspect the editor and start a new task.")
    return [validate_action(step, 1, 1) for step in steps[len(history):len(history)+1]]
