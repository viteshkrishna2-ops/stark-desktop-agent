"""Isolated static-page reader. Only an approved main document GET may leave the browser."""
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlsplit
from practice_browser import browser_path
from note_transfer import Note, lookup_request
from web_plan import AssistantError, Choice, View, LIMIT, SENSITIVE, options, validate_url, public_only, choose, completion, release_lines, requested_phrase, INJECTION, discovery_link

ELEMENTS = 'summary, a[href], input[type="search"]'
# Fixed application code only. User and model strings are never executed.
READ = """els => els.slice(0,60).map(e=>{
 const visible = !!e.getClientRects().length && getComputedStyle(e).visibility==='visible';
 const search = e.tagName==='INPUT';
 const kind = !visible ? '' : search ? 'search' : e.tagName.toLowerCase();
 const label = (e.getAttribute('aria-label') || e.innerText || e.placeholder || '').slice(0,100);
 if (!visible || e.closest('form,[contenteditable]') || e.disabled || e.readOnly ||
    (search && (e.form || e.autocomplete!=='off' || e.name || e.required)) ||
    (kind==='summary' && e.parentElement.tagName!=='DETAILS') ||
    (kind==='a' && e.hasAttribute('download'))) return ['','','',''];
 return [kind,label,kind==='a'?e.href:'',search?e.value:
   kind==='summary'?(e.parentElement.open?'open':'closed'):''];
})"""


class StaticProcess:
    """One temporary Edge process per read pass. Each Session owns a fresh context."""

    def __init__(self,headless=True):
        self.headless=headless
        self.driver=self.browser=None

    def start(self):
        if self.browser is not None:
            return self.browser
        for root in (Path(__file__).resolve().parent,Path(__file__).resolve().parent.parent/"stark-browser"):
            path=root/"build"/"browser_deps"
            if path.is_dir() and str(path) not in sys.path:
                sys.path.append(str(path))
        from playwright.sync_api import sync_playwright
        if self.driver is None:
            self.driver=sync_playwright().start()
        self.browser=self.driver.chromium.launch(executable_path=str(browser_path()),
            headless=self.headless,chromium_sandbox=True,timeout=30000,
            args=["--disable-background-networking","--no-first-run"])
        return self.browser

    def close(self):
        try:
            if self.browser:
                self.browser.close()
        finally:
            if self.driver:
                self.driver.stop()
            self.driver=self.browser=None


class Session:
    def __init__(self, goal, urls, stop, fixtures=None, online=False, headless=False, port=11434,*,process=None):
        if not 1<=len(urls)<=4 or len(set(urls)) != len(urls):
            raise AssistantError("Choose one to four distinct pages.")
        if not goal.strip() or len(goal)>600 or SENSITIVE.search(goal):
            raise AssistantError("Use a short non-sensitive reading or local editing goal.")
        self.urls = tuple(map(validate_url, urls))
        if fixtures is None and not online:
            raise AssistantError("External websites are disabled.")
        if fixtures is not None and not set(self.urls)<=set(fixtures):
            raise AssistantError("Unknown offline page.")
        self.goal, self.stop, self.fixtures = goal, stop, fixtures
        lookup = lookup_request(goal)
        self.note = None
        if lookup:
            self.goal = lookup
            self.note = Note(self)
        self.headless, self.port = headless, port
        self.pages, self.history = [], []
        self.index = 0
        self.process=process or StaticProcess(headless)
        self.owns_process=process is None
        self.context = self.ticket = self.review = None
        self.attempts = 0
        self.explore = False
        self.discovered = set()
        self.invalid = False
        self.answer = None
        self.deadline = time.monotonic()+600

    def guard(self):
        if self.invalid or self.stop.is_set() or time.monotonic()>=self.deadline:
            raise AssistantError("Session stopped, expired or changed. Start a new task.")

    def close(self):
        try:
            if self.owns_process:
                self.process.close()
            elif self.context:
                self.context.close()
        finally:
            self.invalid = True

    def _route(self, route):
        req = route.request
        if (self.stop.is_set() or req.method!="GET" or req.resource_type!="document"
                or not self.ticket or req.url!=self.ticket[0] or req.frame!=self.ticket[1]
                or req.redirected_from is not None):
            route.abort()
            return
        self.ticket = None
        if self.fixtures is not None:
            html = self.fixtures[req.url]
        else:
            public_only(req.url)
            response = route.fetch(max_redirects=0, timeout=10000)
            if (response.status != 200 or response.url != req.url
                    or response.headers.get("content-type","").split(";")[0].strip()!="text/html"
                    or "content-disposition" in response.headers
                    or len(response.body())>2000000):
                route.abort()
                return
            html = response.body()
        self.guard()
        route.fulfill(content_type="text/html; charset=utf-8",body=html,headers={
            "Content-Security-Policy":"default-src 'none'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'",
            "Referrer-Policy":"no-referrer"})

    def start(self):
        self.guard()
        browser=self.process.start()
        self.guard()
        self.context = browser.new_context(accept_downloads=False,service_workers="block",
            offline=self.fixtures is not None,java_script_enabled=False,permissions=[],
            viewport={"width":950,"height":680})
        self.context.set_default_timeout(2500)
        self.context.route("**/*",self._route)
        self._open(self.urls[0])
        return self.observe()

    def _open(self,url):
        self.guard()
        if (url not in self.urls and url not in self.discovered) or url in [p.url for p in self.pages]:
            raise AssistantError("Page outside scope or already open.")
        page = self.context.new_page()
        self.pages.append(page)
        page.on("dialog",lambda dialog: self._unexpected())
        page.on("download",lambda download: self._unexpected())
        page.on("popup",lambda popup: self._unexpected())
        self.ticket = (url,page.main_frame)
        try:
            self.guard()
            page.goto(url,wait_until="domcontentloaded",timeout=15000)
            self.index = len(self.pages)-1
            if page.url != url or self.ticket:
                raise AssistantError("Navigation unconfirmed.")
        except Exception:
            self.invalid = True
            raise
        finally:
            self.ticket = None

    def _unexpected(self):
        self.invalid = True

    def observe(self):
        self.guard()
        if (set(self.context.pages)!=set(self.pages)
                or any(p.is_closed() or p.url not in self.urls and p.url not in self.discovered for p in self.pages)):
            self.invalid = True
            raise AssistantError("Tab set changed.")
        page = self.pages[self.index]
        data = page.evaluate("""() => [String(performance.timeOrigin), Math.round(scrollY),
            Math.max(0,document.documentElement.scrollHeight-innerHeight),document.visibilityState,
            [...document.querySelectorAll('h1,h2,h3,p,li,summary,article')]
            .filter(e=>{const b=e.getBoundingClientRect();return b.height&&b.top<innerHeight&&b.bottom>0})
            .map(e=>e.innerText.slice(0,200)).join(' ').slice(0,1600)]""")
        if data[3]!="visible" or page.locator('input[type=password], [role=dialog], dialog[open]').count():
            raise AssistantError("Unexpected tab, sign-in or dialog. Review manually.")
        controls = page.locator(ELEMENTS)
        script = READ
        if getattr(self,"site_phrase",None):
            if controls.count()>600:
                raise AssistantError("Too many links for exact review.")
            script = READ.replace("slice(0,60)", "slice(0,600)")
        items = tuple(map(tuple,controls.evaluate_all(script)))
        releases = ()
        if "version" in self.goal.lower() or "release" in self.goal.lower():
            rows = page.locator("main li, main tr, main p, [role=main] li, [role=main] tr, [role=main] p").evaluate_all(
                "(rows)=>rows.slice(0,200).filter(e=>e.getClientRects().length).map(e=>e.innerText.slice(0,240))")
            releases = release_lines(rows)
        matches = ()
        phrase = getattr(self,"site_phrase",None) or requested_phrase(self.goal)
        if phrase:
            rows = page.locator("h1,h2,h3,h4,p,li,tr,dt,dd,summary,figcaption").evaluate_all(
                """(rows)=>rows.slice(0,300).filter(e=>e.checkVisibility({opacityProperty:true,
                visibilityProperty:true}) && e.getClientRects().length)
                .map(e=>e.innerText.slice(0,360))""")
            evidence = []
            for row in rows:
                line = " ".join(row.split())
                if INJECTION.search(line):
                    raise AssistantError("Suspicious page text. Review manually.")
                if (phrase.casefold() in line.casefold() and line.isprintable()
                        and not SENSITIVE.search(line) and line not in evidence):
                    evidence.append(line)
            if getattr(self,"site_phrase",None):
                evidence.sort(key=lambda line: (len(line)<40, -len(line)))
            matches = tuple(evidence[:3])
        excerpts = []
        if self.explore:
            rows = page.locator("h1,h2,h3,h4,p,li,tr,dt,dd,summary").evaluate_all(
                """(rows)=>rows.slice(0,160).filter(e=>{const b=e.getBoundingClientRect();
                return b.height && b.top<innerHeight && b.bottom>0})
                .map(e=>e.innerText.slice(0,240))""")
            for raw in rows:
                line = " ".join(raw.split())
                if INJECTION.search(line):
                    raise AssistantError("Suspicious page text. Review manually.")
                if line and line.isprintable() and not SENSITIVE.search(line) and line not in excerpts:
                    excerpts.append(line)
        return View(page.url,self.index,tuple(p.url for p in self.pages),
                    data[0],data[1],data[2],data[4],items,releases,matches,tuple(excerpts[:8]))

    def plan(self, planner=choose):
        self.review = None
        if self.attempts>=LIMIT:
            raise AssistantError("Step limit reached.")
        before = self.observe()
        candidates = options(self.goal,self.urls,before,self.explore)
        if requested_phrase(self.goal):
            candidate, = candidates
            if self.observe() != before:
                raise AssistantError("Page changed during lookup. Check again.")
            self.guard()
            if self.note and (before.matches or self.note.source is not None):
                candidate = self.note.propose(before)
            if candidate.kind in ("navigate","note_launch","note_type"):
                self.review = (before,candidate)
            return candidate
        if self.answer and self.answer == (before.url,before.releases):
            return Choice("done", "Page evidence from " + before.url + "\n" + "\n".join(before.releases))
        reason = completion(self.goal,before,self.history)
        if reason:
            return Choice("done",reason + ". Check the result.")
        # A verified final field value is a stopping point, not proof of every prior goal.
        if self.history and self.history[-1].startswith("Type "):
            tail = re.sub(r"(?:\s+https://\S+)+$", "", self.goal)
            for kind, label, _, value in before.items:
                if (kind == "search" and value and label
                        and self.history[-1] == f"Type {value!r} locally into {label}"
                        and re.search(r'\b(?:type|enter|write)\s+"' + re.escape(value)
                                      + r'"\s+(?:in|into)\s+(?:the\s+)?' + re.escape(label)
                                      + r'\.?$', tail, re.I)):
                    return Choice("blocked", "Final field verified. Review earlier steps before continuing.")
        step = planner(self.goal,before,candidates,tuple(self.history),self.stop,self.port)
        self.guard()
        if step not in candidates or self.observe()!=before:
            raise AssistantError("Unexpected option or changed page. Plan again.")
        if (step.label in self.history and step.kind in ("select","link","navigate","discover","expand")
                or step.kind in ("down","up") and self.history[-2:]==[step.label]*2):
            return Choice("blocked","Repeated step paused. Check the page or refine the task.")
        if step.kind not in ("done","blocked"):
            self.review = (before,step)
        return step

    def execute(self, approved):
        review,self.review = self.review,None
        if not review or review[1]!=approved or self.attempts>=LIMIT:
            raise AssistantError("Fresh review required.")
        before, step = review
        if self.note and step.kind in ("note_launch","note_type"):
            if self.observe()!=before:
                raise AssistantError("Source changed. No action sent.")
            self.attempts += 1
            return self.note.execute(before,step)
        if self.observe()!=before or step not in options(self.goal,self.urls,before,self.explore):
            raise AssistantError("Page changed. No action sent.")
        self.guard()
        self.attempts += 1
        page = self.pages[self.index]
        if step.kind=="evidence":
            if not self.explore or step.text not in before.excerpts:
                raise AssistantError("Evidence is not present.")
        elif step.kind=="read":
            self.answer = (before.url, before.releases)
        elif step.kind in ("navigate","link","discover"):
            url = step.text if step.kind in ("link","discover") else self.urls[step.target]
            if step.kind=="discover":
                if not self.explore or len(self.pages)>=4 or not discovery_link(url,self.urls):
                    raise AssistantError("Link outside read-only scope.")
                if self.fixtures is not None and url not in self.fixtures:
                    raise AssistantError("Unknown offline page.")
                self.discovered.add(url)
            self._open(url)
        elif step.kind=="select":
            self.pages[step.target].bring_to_front()
            self.index = step.target
        elif step.kind in ("down","up"):
            page.evaluate("(dy)=>window.scrollBy(0,dy)",500 if step.kind=="down" else -500)
        elif step.kind=="expand":
            page.locator(ELEMENTS).nth(step.target).click()
        elif step.kind=="fill":
            page.locator(ELEMENTS).nth(step.target).fill(step.text)
        else:
            raise AssistantError("Unsupported operation.")
        after = self.observe()
        if not ((step.kind=="evidence" and after==before and step.text in after.excerpts)
                or (step.kind=="read" and after==before and after.releases and after.releases[0]==step.text)
                or (step.kind in ("navigate","link","discover") and after.url==url)
                or (step.kind=="select" and after.tab==step.target and after.url==before.pages[step.target])
                or (step.kind in ("down","up") and (after.y-before.y)*(1 if step.kind=="down" else -1)>0)
                or (step.kind in ("fill","expand") and len(after.items)>step.target and
                    after.items[step.target][:3]==before.items[step.target][:3] and
                    after.items[step.target][3]==("open" if step.kind=="expand" else step.text))):
            raise AssistantError("Result unconfirmed. Inspect the page before replanning.")
        self.history.append(step.label)
        return after


class ScrollGrant:
    """A user-requested fixed sequence. The model never adds actions to this scope."""
    def __init__(self, session, count=3):
        if type(count) is not int or not 1<=count<=3 or not session.review:
            raise AssistantError("Review a scroll first.")
        before, step = session.review
        if step.kind not in ("up","down"):
            raise AssistantError("Only scrolling is eligible.")
        self.session, self.step, self.expected = session, step, before
        self.page = session.pages[before.tab]
        self.left = min(count, LIMIT-session.attempts)
        self.expires = time.monotonic()+30

    def run(self):
        session = self.session
        try:
            while self.left:
                session.guard()
                if (time.monotonic()>=self.expires or session.pages[self.expected.tab] is not self.page
                        or session.observe()!=self.expected):
                    raise AssistantError("Scroll permission expired or page changed.")
                if self.step not in options(session.goal,session.urls,self.expected):
                    break
                if time.monotonic()>=self.expires:
                    raise AssistantError("Scroll permission expired.")
                session.review = (self.expected,self.step)
                after = session.execute(self.step)
                self.left -= 1
                if (after.url, after.pages, after.generation, after.items) != (
                        self.expected.url,self.expected.pages,self.expected.generation,self.expected.items):
                    raise AssistantError("Page changed during scrolling.")
                self.expected = after
                if session.stop.wait(.25):
                    raise AssistantError("Stopped.")
        finally:
            self.left = 0
            session.review = None


class LookupGrant:
    """One reviewed list of exact pages, opened once in order. Read-only."""
    def __init__(self,session):
        if not requested_phrase(session.goal) or session.pages or session.history:
            raise AssistantError('Start a fresh task such as Find "Library" on the approved pages.')
        self.session = session
        self.goal,self.urls = session.goal,session.urls
        self.fixtures,self.stop = session.fixtures,session.stop
        self.used = False

    def run(self,progress):
        if self.used:
            raise AssistantError("Lookup review already consumed.")
        self.used = True
        s = self.session
        s.deadline = min(s.deadline,time.monotonic()+90)
        def check():
            s.guard()
            if (s.urls!=self.urls or s.goal!=self.goal or s.fixtures is not self.fixtures
                    or s.stop is not self.stop or self.stop.is_set()):
                raise AssistantError("Lookup scope changed. Stop and start a new review.")
        check()
        if s.pages or s.history:
            raise AssistantError("Need a fresh reader.")
        progress("Reading 1 of "+str(len(self.urls)))
        check()
        expected = s.start()
        for count in range(1,len(self.urls)+1):
            check()
            if (expected.pages!=self.urls[:count] or expected.tab!=count-1
                    or expected.url!=self.urls[count-1] or s.observe()!=expected):
                raise AssistantError("Page state changed. Review again.")
            step = s.plan()
            check()
            if step.kind in ("done","blocked","note_launch"):
                return step
            if (step.kind!="navigate" or step.target!=count or count==len(self.urls)
                    or s.review!=(expected,step)):
                raise AssistantError("Action outside page lookup. Review separately.")
            progress(f"Reading {count+1} of {len(self.urls)}")
            check()
            expected = s.execute(step)
        raise AssistantError("Page limit reached.")


class ReadGoalGrant:
    """One review of an isolated, read-only task on explicit public hosts.

    The model selects a freshly observed option. No model-generated URL or text
    is executed. A result is an observed excerpt, not proof the entire goal was met.
    """
    ALLOWED = frozenset(("navigate","link","discover","select","down","up","expand","read","evidence"))
    def __init__(self, session):
        if session.pages or session.history or session.note or requested_phrase(session.goal):
            raise AssistantError("Start a fresh general reading task; use Run lookup for quoted phrases.")
        self.session = session
        self.goal,self.urls,self.stop,self.fixtures = session.goal,session.urls,session.stop,session.fixtures
        self.used = False

    def run(self, progress):
        if self.used:
            raise AssistantError("Read-only task review already consumed.")
        self.used = True
        s = self.session
        s.deadline = min(s.deadline,time.monotonic()+90)
        def check():
            s.guard()
            if s.goal!=self.goal or s.urls!=self.urls or s.stop is not self.stop or s.fixtures is not self.fixtures:
                raise AssistantError("Reading scope changed.")
        try:
            check()
            if s.pages or s.history:
                raise AssistantError("Reader already started.")
            from reading_agenda import Agenda
            agenda = Agenda(self.goal)
            s.explore=True
            progress("Opening reviewed start page")
            expected=s.start()
            for i in range(8):
                check()
                if s.observe()!=expected:
                    raise AssistantError("Page changed during reading.")
                if agenda.pending:
                    agenda.visited.add(expected.url)
                    step=s.plan(agenda.propose)
                else:
                    step=s.plan()
                check()
                if step.kind=="blocked":
                    return agenda.result() if agenda.pending else step
                if step.kind=="done":
                    return Choice("blocked","Planner stopped; complete task result not independently verified. Inspect the page.")
                if step.kind not in self.ALLOWED or s.review!=(expected,step):
                    raise AssistantError("Action outside read-only task scope.")
                progress(f"{i+1}/8: {step.label}")
                check()
                expected=s.execute(step)
                check()
                if agenda.pending and step.kind in ("read","evidence"):
                    agenda.record(expected,step)
                    if not agenda.pending:
                        return agenda.result()
                    continue
                if step.kind in ("read","evidence"):
                    return Choice("done","Observed evidence from "+expected.url+"\n"+step.text+"\nCheck that this answers the goal.")
            if agenda.pending:
                return agenda.result()
            return Choice("blocked","Eight-step reading limit reached. Review the page.")
        finally:
            s.review=None
            s.explore=False
