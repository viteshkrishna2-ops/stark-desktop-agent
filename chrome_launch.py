"""Reviewed, one-shot Chrome launch. No page content or existing profile access."""
from dataclasses import dataclass
import os
from pathlib import Path
import re
import threading

from command_language import request
from site_search import SITES
from web_plan import AssistantError, public_only

WHATSAPP="https://web.whatsapp.com/"
DESTINATIONS={k:"https://"+v+("/" if "/" not in v else "") for k,v in SITES.items() if k!="python"}
DESTINATIONS.update(dict.fromkeys(("web whatsapp","whatsapp web","web whats app","whats app web"),WHATSAPP))
CHROME=r"(?:google )?chrome(?: browser)?"
OPEN=r"(?:open|launch|start|bring up|open up)"
VISIT=r"(?:open|visit|go to|navigate to|take me to|show me)"

@dataclass(frozen=True)
class Launch:
    url:str

    def review(self):
        return ("Open "+(self.url or "a blank window")+" in a fresh, temporary Google Chrome profile. "
                "No existing tabs, account access or page reading. Close this window when done. "
                "Quitting Stark also closes it.")

    def result(self):
        return "Verified Google Chrome at "+(self.url or "about:blank")


def parse_launch(text):
    if not text.isprintable() or len(text)>200:
        return None
    text=" ".join(request(text).lower().rstrip(" .!?").split())
    text=re.sub(r",? please$","",text)
    if re.fullmatch(rf"{OPEN} {CHROME}",text):
        return Launch("")
    mixed=re.fullmatch(rf"{OPEN} {CHROME}[,.]? (?:and then|and|then|to) (?:{VISIT} )?(.+)",text)
    direct=re.fullmatch(rf"{VISIT} (.+?)(?: (?:in|on|using) {CHROME})?",text)
    if not mixed and not direct:
        return None
    name=re.sub(r"^(?:the )?(?:public )?","",(mixed or direct)[1])
    url=DESTINATIONS.get(name)
    return Launch(url) if url else None


def executable():
    for key in ("ProgramW6432","ProgramFiles","ProgramFiles(x86)"):
        root=os.environ.get(key)
        if root and Path(root).is_absolute():
            path=Path(root)/"Google/Chrome/Application/chrome.exe"
            if path.is_file() and path.resolve()==path:
                return path
    raise AssistantError("Google Chrome wasn't found in Program Files. Check the Chrome installation. No other browser was opened.")


def verify_browser(browser,path):
    import psutil
    session=browser.new_browser_cdp_session()
    try:
        rows=session.send("SystemInfo.getProcessInfo")["processInfo"]
        ids=[row["id"] for row in rows if row["type"]=="browser"]
        if len(ids)!=1 or not path.samefile(psutil.Process(ids[0]).exe()):
            raise AssistantError("Could not verify the Google Chrome process.")
    finally:
        session.detach()


def open_window(job,stop,closing,report):
    """Keep the private window alive independently of subsequent launcher tasks."""
    stage="start Chrome"
    verified=False
    def guard():
        if stop.is_set() or closing.is_set():
            raise AssistantError("Chrome launch stopped.")
    try:
        import browser_live
        guard()
        if job.url and job.url not in DESTINATIONS.values():
            raise AssistantError("Unknown destination. Nothing opened.")
        path=executable()
        if job.url:
            stage="resolve the public site"
            public_only(job.url)
        guard()
        stage="start isolated Google Chrome"
        with browser_live.playwright() as driver:
            browser=driver.chromium.launch(executable_path=str(path),headless=False,
                chromium_sandbox=True,timeout=12000,args=["--disable-background-networking","--no-first-run"])
            try:
                guard()
                verify_browser(browser,path)
                context=browser.new_context(no_viewport=True,permissions=[],accept_downloads=False,service_workers="block")
                page=context.new_page()
                guard()
                if job.url:
                    stage="verify the exact HTTPS destination"
                    def navigation(route):
                        req=route.request
                        if stop.is_set() or closing.is_set() or (req.is_navigation_request() and
                                (req.method!="GET" or req.url!=job.url or req.frame!=page.main_frame or req.redirected_from)):
                            return route.abort()
                        route.continue_()
                    context.route("**/*",navigation)
                    response=page.goto(job.url,wait_until="commit",timeout=12000)
                    if not response or response.status!=200 or response.url!=job.url:
                        raise AssistantError("Chrome did not confirm the requested landing page. Check connectivity and retry.")
                    context.unroute("**/*",navigation)
                guard()
                if context.pages!=[page] or page.url!=(job.url or "about:blank"):
                    raise AssistantError("Chrome destination changed. Closed the temporary window.")
                verified=True
                report(job.result())
                # The user owns the window now. No DOM, storage or further navigation.
                while not closing.is_set() and not page.is_closed():
                    page.wait_for_timeout(300)
            finally:
                browser.close()
    except Exception as error:
        if not verified:
            report(str(error) if isinstance(error,AssistantError) else
                   "Could not "+stage+". Check Chrome and the network. No personal tabs were used.")


def launch(job,stop,closing):
    done=threading.Event()
    result=[]
    def report(message):
        result.append(message)
        done.set()
    threading.Thread(target=open_window,args=(job,stop,closing,report),daemon=False).start()
    while not done.wait(.05):
        if stop.is_set() or closing.is_set():
            return "Chrome launch stopped."
    return result[0]
