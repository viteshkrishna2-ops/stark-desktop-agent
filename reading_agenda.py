"""Collect source quotes for compound questions. No generated browser actions."""
import re
from web_plan import Choice, AssistantError

STOP = set("""the a an and please find get show tell give me about look up check
compare list what is are how much does do when where for on at in of to
their both then also can you out report identify with from""".split())


def terms(text):
    return set(re.findall(r"[a-z0-9]+", text.lower())) - STOP


class Agenda:
    def __init__(self, goal):
        text = re.sub(r"https://\S+", "", goal.lower())
        pieces = re.split(r"\s+(?:and|versus|vs\.?)\s+|[,;]", text)
        self.pending = [terms(x) for x in pieces if terms(x)]
        if len(self.pending) < 2:
            self.pending = []
        elif len(self.pending) > 4:
            raise AssistantError("Ask for at most four topics per reading task.")
        self.quotes = []
        self.visited = set()

    def propose(self, goal, view, choices, history, stop, port):
        # Only choose options already produced by the trusted page adapter.
        best = {}
        labels = [
            terms(label) for kind,label,_,_ in view.items if kind in ("a","summary")
        ]
        for c in choices:
            if c.kind == "evidence":
                words = terms(c.text)
                if words in labels or (view.url, c.text) in self.quotes:
                    continue
                score = sum(t < words for t in self.pending)
                if score:
                    best[c] = 100 + score
            elif c.kind in ("discover", "link", "expand", "navigate"):
                label = view.items[c.target][1] if c.kind != "navigate" else c.label
                score = max(len(t & terms(label)) / len(t) for t in self.pending)
                if score and c.label not in history:
                    best[c] = score
        if best:
            return max(best, key=best.get)
        # Revisit a reviewed starting page once after a new result or dead end.
        if not any(x.kind in ("link", "discover", "expand") for x in choices):
            for c in choices:
                if (c.kind == "select" and c.label not in history
                        and view.pages[c.target] in self.visited):
                    return c
        # The local model can search an indirect route, never certify evidence.
        moves = tuple(c for c in choices if c.kind in
                      ("down", "up", "expand", "navigate", "link", "discover", "select")
                      and c.label not in history)
        blocked = next(c for c in choices if c.kind == "blocked")
        if not moves:
            return blocked
        from web_plan import choose
        selected = choose("Seek evidence for " + " and ".join(
            " ".join(sorted(t)) for t in self.pending), view, moves+(blocked,), history, stop, port)
        if selected not in moves:
            return blocked
        return selected

    def record(self, view, step):
        if step.kind != "evidence" or step.text not in view.excerpts:
            raise AssistantError("Missing observed quote.")
        remaining = [t for t in self.pending if not t < terms(step.text)]
        if len(remaining) == len(self.pending):
            raise AssistantError("Quote did not cover an outstanding topic.")
        self.pending = remaining
        self.quotes.append((view.url, step.text))

    def result(self):
        title = ("Incomplete. Missing " + ", ".join(" ".join(sorted(t)) for t in self.pending)
                 if self.pending else "Matching source excerpts. Check the details.")
        return Choice("blocked" if self.pending else "done", title + "".join(
            "\n" + url + "\n" + line for url, line in self.quotes))
