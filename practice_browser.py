"""Private, local-only browser demonstration. No personal browser attachment."""
from dataclasses import dataclass
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import re
import sys

from local_assistant import AssistantError

ORIGIN = "https://stark.invalid/"
TABS = ("notes", "guide")
BROWSER = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")


def browser_path():
    if not BROWSER.is_file() or BROWSER.resolve() != BROWSER:
        raise AssistantError("The expected system Edge installation is missing.")
    return BROWSER


def fixture(name):
    if name not in TABS:
        raise AssistantError("Unknown practice page.")
    return f"""<!doctype html><title>Stark practice | {name}</title>
    <meta charset=utf-8><style>body{{font:20px system-ui;margin:5%;color:#123;min-height:200vh}}
    input,button{{font:inherit;padding:.5em}}button{{background:#00564d;color:white}}</style>
    <main data-page="{name}"><h1>Stark | {name.title()}</h1>
    <p>Offline practice page. Nothing is submitted or saved.</p>
    <input aria-label="Practice note" maxlength="100" autocomplete="off">
    <button type="button">Preview</button><p id="result"></p>
    <p style="margin-top:90vh">End of the practice page</p></main>
    <script>document.querySelector('button').onclick=()=>{{
    document.querySelector('#result').textContent=document.querySelector('input').value}}</script>"""


@dataclass(frozen=True)
class State:
    tab: str
    text: str
    preview: str
    scroll: int
    pages: tuple
    generation: str


class PracticeBrowser:
    def __init__(self, headless=False):
        self.headless = headless
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.tabs = {}
        self.templates = {}
        self.generations = {}
        self.current = None
        self.driver = self.browser = self.context = None
        self.closed = False

    def call(self, method, *args):
        if self.closed:
            raise AssistantError("Browser session ended. Start a new task.")
        return self.pool.submit(method, *args).result(timeout=22)

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.pool.submit(self._close)
        self.pool.shutdown(wait=False)

    def _close(self):
        try:
            if self.browser:
                self.browser.close()
        finally:
            if self.driver:
                self.driver.stop()

    def _start(self):
        local = Path(__file__).resolve().parent / "build" / "browser_deps"
        if local.is_dir() and str(local) not in sys.path:
            sys.path.append(str(local))
        from playwright.sync_api import sync_playwright
        self.driver = sync_playwright().start()
        self.browser = self.driver.chromium.launch(executable_path=str(browser_path()),
            headless=self.headless, chromium_sandbox=True, timeout=12000,
            args=["--disable-background-networking", "--no-first-run"])
        self.context = self.browser.new_context(accept_downloads=False, service_workers="block",
            offline=True, permissions=[], viewport={"width":950, "height":680})
        self.context.set_default_timeout(1800)

        def route(request):
            url = request.request.url
            if (url in [ORIGIN + name for name in TABS] and request.request.method == "GET"
                    and request.request.resource_type == "document"):
                request.fulfill(content_type="text/html", body=fixture(url[len(ORIGIN):]),
                                headers={"Content-Security-Policy":
                                "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; form-action 'none'; base-uri 'none'"})
            else:
                request.abort()
        self.context.route("**/*", route)

    def _observe(self):
        if self.context is None:
            return None
        if set(self.context.pages) != set(self.tabs.values()) or self.current not in self.tabs:
            raise AssistantError("Practice tabs changed. Start a new task.")
        page = self.tabs[self.current]
        if page.url != ORIGIN + self.current or page.is_closed():
            raise AssistantError("Unexpected page. No action sent.")
        if page.evaluate("() => document.documentElement.outerHTML") != self.templates[self.current]:
            raise AssistantError("Unexpected practice page content. Task stopped.")
        data = page.evaluate("""() => [document.querySelector('main')?.dataset.page,
            document.querySelector('input')?.value, document.querySelector('#result')?.textContent,
            Math.round(scrollY), String(performance.timeOrigin), document.visibilityState]""")
        if data[4] != self.generations[self.current]:
            raise AssistantError("Practice page reloaded. Start over.")
        if data[0] != self.current or data[5] != "visible":
            raise AssistantError("Practice tab is not visible. Return to it before retrying.")
        return State(self.current, data[1], data[2], data[3], tuple(self.tabs), data[4])

    def _execute(self, step, proof, stop):
        kind, value = step.kind, step.value
        if stop.is_set() or self._observe() != proof:
            raise AssistantError("Browser changed or stopped. Review again.")
        if kind == "browser":
            if self.context is not None or value != "notes":
                raise AssistantError("Unexpected browser launch.")
            self._start()
        if stop.is_set():
            raise AssistantError("Stopped.")
        if kind in ("browser", "tab"):
            if value not in TABS or value in self.tabs:
                raise AssistantError("Invalid practice tab.")
            page = self.context.new_page()
            self.tabs[value] = page
            if stop.is_set():
                raise AssistantError("Stopped.")
            page.goto(ORIGIN + value)
            self.generations[value] = page.evaluate("() => String(performance.timeOrigin)")
            self.templates[value] = page.evaluate("() => document.documentElement.outerHTML")
            self.current = value
        elif kind == "show":
            page = self.tabs[value]
            if (page.url != ORIGIN + value
                    or page.evaluate("() => String(performance.timeOrigin)") != self.generations[value]
                    or page.evaluate("() => document.documentElement.outerHTML") != self.templates[value]
                    or stop.is_set()):
                raise AssistantError("Tab navigated away.")
            page.bring_to_front()
            self.current = value
        else:
            page = self.tabs[self.current]
            if kind == "fill" and not proof.text and re.fullmatch(r"[ -~]{1,100}", value):
                page.get_by_role("textbox", name="Practice note").fill(value)
            elif kind == "preview" and proof.text and proof.preview != proof.text:
                import html
                page.get_by_role("button", name="Preview", exact=True).click()
                self.templates[self.current] = self.templates[self.current].replace(
                    '<p id="result"></p>', '<p id="result">' + html.escape(proof.text, quote=False) + '</p>')
            elif kind == "scroll" and value in ("down","up"):
                page.evaluate("(dy) => window.scrollBy(0,dy)", 420 if value=="down" else -420)
            else:
                raise AssistantError("Unsupported or redundant action. No submission permitted.")
        result = self._observe()
        if stop.is_set() or not (
            (kind in ("browser", "tab", "show") and result.tab == value)
            or (kind == "fill" and result.text == value)
            or (kind == "preview" and result.preview == proof.text)
            or (kind == "scroll" and (result.scroll-proof.scroll)*(1 if value=="down" else -1)>0)
        ):
            raise AssistantError("Browser outcome unconfirmed. Inspect before continuing.")
        return result
