"""Bridge to Stark's trusted desktop controls. Requires a fresh-launch witness."""
import re
from app_registry import APPS, CHILDREN

from desktop_agenda import require, WINDOW
from calculator_controls import Calculation
from window_tasks import OPS
from editor import verify_result


class DesktopAdapter:
    def __init__(self, desktop, witness, calculator=None):
        # witness(app) returns a single-use predicate for a newly created
        # target. Windows must supply this before enabling the UI path.
        self.d = desktop
        self.d.disposable = True
        self.witness = witness
        self.calculator = calculator
        self.targets = {}

    def supports(self, action):
        return (action.app in APPS and action.verb in APPS[action.app].actions
                and callable(self.witness) and
                (action.verb!="calculate" or callable(self.calculator)))

    def proof(self, app):
        return self.d.resolve(app)

    def observe(self):
        snapshot = []
        for target in self.targets.values():
            require(self.d.same_window(target))
            snapshot.append((target,self.d.state(target),self.d.foreground()==target.handle))
        return tuple(snapshot)

    def perform(self, action, proof, timer):
        app,verb = action.app,action.verb
        d = self.d
        timer.check()
        require(self.supports(action) and proof==d.resolve(app))
        strategy = APPS[app].strategy
        if verb=="launch":
            require(app not in self.targets)
            fresh = self.witness(app)
            require(callable(fresh))
            timer.check()
            d.launch(app,proof,timer)
            target = d.wait_for(app,timer)
            timer.check()
            require(target.title==app and target.pid>0 and target.handle>0
                    and fresh(target) is True and d.same_window(target)
                    and d.foreground()==target.handle and d.state(target)!="minimized")
            if strategy=="document":
                require(target.document==d.document and
                        re.fullmatch(r"Stark-blank-[A-Za-z0-9_-]+\.txt",target.document))
            self.targets[app] = target
            return action.label
        target = self.targets[app]
        require(d.same_window(target))
        if verb in WINDOW:
            before = d.state(target)
            require(verb=="focus" or before!=OPS[verb])
            require(verb!="focus" or before!="minimized")
            timer.check()
            d.change(target,verb,timer)
            require(d.same_window(target))
            if verb=="focus":
                require(d.foreground()==target.handle and d.state(target)!="minimized")
            else:
                require(d.state(target)==OPS[verb])
            return action.label
        require(d.foreground()==target.handle and d.state(target)!="minimized")
        if verb=="write blank" and strategy=="document":
            require(d.document==target.document)
            blank = d.read(target)
            require(not blank.text and blank.start==blank.end==0)
            edit = {"type":"text","text":action.argument}
            expected = blank.after(edit)
            timer.check()
            require(d.same_window(target) and d.foreground()==target.handle and d.read(target)==blank)
            d.send(target,blank,edit,timer)
            verify_result(lambda:d.read(target),expected,timer)
            require(d.same_window(target) and d.foreground()==target.handle and d.read(target)==expected)
            return "Verified disposable document text"
        require(verb=="calculate" and strategy=="calculator" and self.calculator is not None)
        job = Calculation("calculate "+action.argument,target,self.calculator(target,timer),timer)
        value = job.run(True,lambda *_:timer.check(),planner=lambda g,v,choices,*_:choices[0])
        require(d.same_window(target) and d.foreground()==target.handle)
        return "Verified Calculator result "+value


def compound(goal):
    # Route only new mixed editor/window requests, never arbitrary app names.
    body = re.sub(r'"[^"]*"', '', goal.lower())
    strategies = {v.strategy for k,v in APPS.items() if re.search(r"\b"+re.escape(k)+r"\b",body)}
    return ("document" in strategies and "calculator" not in strategies and goal.count('"')==2
            and bool(re.search(rf"\b(?:{CHILDREN}|maximi[sz]ed?|minimi[sz]ed?|restore|expand)\b",body))
            and not re.search(r"(?i)\b(?:existing|append|replace|open file|close|"
                              r"unless|if|avoid|except|instead|skip|paste|clipboard|browser)\b",body))


def propose(goal,stop):
    from desktop_agenda import Review, REGISTRY
    from window_tasks import Native
    require(compound(goal))
    d = Native()
    def witness(app):
        # Only our unique disposable document or a pinned live child.
        # No Calculator reuse or targeting of previously open documents.
        if APPS[app].strategy=="document":
            require(not getattr(d,"document",None))
            return lambda t: bool(t.document and t.document==d.document and d.matches_document(t))
        require(APPS[app].strategy=="child" and app not in getattr(d,"_children",{}))
        return lambda t: d.owns(app,t)
    return Review(goal,DesktopAdapter(d,witness),stop,
                  registry=tuple(c for c in REGISTRY if APPS[c[0]].strategy in ("child","document")))
