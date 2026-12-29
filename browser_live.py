"""Isolated Edge transport. Each tracked page is created by this task."""
from pathlib import Path
from functools import lru_cache
import gzip
import http.client
import io
import re
import sys
import time
from urllib.parse import urlsplit, urldefrag

from practice_browser import browser_path
from web_plan import AssistantError, public_only, validate_url

@lru_cache(maxsize=1)
def observer():
    return (Path(__file__).with_name("stark_tab")/"page.js").read_text(encoding="utf8")


def playwright():
    for base in (Path(__file__).resolve().parent,Path(__file__).resolve().parent.parent/"stark-browser"):
        deps=base/"build"/"browser_deps"
        if deps.is_dir() and str(deps) not in sys.path:
            sys.path.append(str(deps))
    from playwright.sync_api import sync_playwright
    return sync_playwright()


def origin(url):
    return "https://"+urlsplit(url).netloc


def script_path(parts):
    if (not parts.path.startswith("/") or not parts.path.endswith((".js",".mjs"))
            or parts.fragment or (parts.query and not re.fullmatch(r"(?:v|ver|version)=[a-zA-Z0-9_.-]{1,64}",parts.query))):
        return None
    return parts.path+("?"+parts.query if parts.query else "")


def same_site(url,base):
    try:
        p=urlsplit(url)
        return (p.scheme=="https" and p.netloc==urlsplit(base).netloc and not p.username
                and not p.password and len(url)<=1024 and url.isascii() and url.isprintable()
                and not re.search(r"\\|(?:^|/)\.\.?(?:/|$)|%2[fFeE]|%5[cC]",p.path))
    except (TypeError,ValueError):
        return False


class Edge:
    shared=False

    def __init__(self,url,stop,*,headless=False,fixtures=None):
        self.start_url=validate_url(url)
        self.stop,self.headless,self.fixtures=stop,headless,fixtures
        self.pages=[]
        self.active=None
        self.loaded={}
        self.driver=self.browser=self.context=None
        self.ticket=None
        self.invalid=False
        self.blocked=0
        self.scripts=None
        self.last_script=0
        self.cache={}

    def guard(self):
        if self.stop.is_set() or self.invalid:
            raise AssistantError("Browser stopped or unexpected dialog, download or popup. Start a new review.")

    def route(self,route):
        req=route.request
        if (not self.invalid and not self.stop.is_set() and req.method=="GET" and
                same_site(req.url,self.start_url) and not req.redirected_from):
            if req.resource_type=="document":
                if self.ticket==(req.frame,req.url):
                    self.ticket=None
                    return self.send(route)
            elif req.resource_type in ("script","stylesheet","font","image","xhr","fetch") and req.frame.page in self.pages:
                return self.send(route)
        self.blocked+=1
        route.abort()

    def static_script(self,route):
        """Stream public JS directly from the reviewed host. No cookies or redirects."""
        parts=urlsplit(route.request.url)
        path=script_path(parts)
        if not path or not same_site(route.request.url,self.start_url):
            return route.abort()
        self.guard()
        cached=self.cache.get(path)
        if cached and time.monotonic()<cached[0]:
            return route.fulfill(body=cached[1],headers=cached[2],status=200)
        if self.scripts and time.monotonic()-self.last_script>4:
            self.scripts.close()
        if not self.scripts:
            self.scripts=http.client.HTTPSConnection(urlsplit(self.start_url).hostname,timeout=7)
        self.guard()
        end=time.monotonic()+16
        self.scripts.request("GET",path,headers={"Accept-Encoding":"gzip","Accept":"*/*"})
        with self.scripts.getresponse() as reply:
            headers={k.lower():v for k,v in reply.getheaders()}
            mime=headers.get("content-type","").split(";")[0].strip().lower()
            encoding=headers.get("content-encoding","identity").lower()
            if (reply.status!=200 or mime not in ("text/javascript","application/javascript","application/x-javascript")
                    or encoding not in ("gzip","identity") or "content-disposition" in headers):
                self.scripts.close()
                return route.abort()
            data=bytearray()
            while True:
                self.guard()
                if len(data)>8*1024*1024 or time.monotonic()>end:
                    self.scripts.close()
                    return route.abort()
                block=reply.read1(65536)
                if not block:
                    break
                data.extend(block)
            if reply.length:
                self.scripts.close()
                return route.abort()
        body=bytes(data)
        limit=16*1024*1024
        if encoding=="gzip":
            with gzip.GzipFile(fileobj=io.BytesIO(body)) as compressed:
                body=compressed.read(limit+1)
        if len(body)>limit:
            return route.abort()
        self.last_script=time.monotonic()
        policy=headers.get("cache-control","").lower()
        age=re.search(r"(?:^|,)\s*max-age=(\d{1,9})\b",policy)
        reusable=(age and "set-cookie" not in headers and "vary" not in headers
                  and not re.search("private|no-cache|no-store",policy))
        for name in ("content-encoding","content-length","transfer-encoding","connection","set-cookie","keep-alive"):
            headers.pop(name,None)
        self.guard()
        if reusable and len(self.cache)<50 and sum(len(v[1]) for v in self.cache.values())+len(body)<=8*1024*1024:
            seconds=max(0,int(age[1])-int(headers.get("age","0")))
            self.cache[path]=(time.monotonic()+min(60,seconds),body,headers)
        route.fulfill(body=body,headers=headers,status=200)

    def send(self,route):
        if self.fixtures is not None:
            body=self.fixtures.get(route.request.url)
            if body is None:
                return route.abort()
            return route.fulfill(content_type="text/html; charset=utf-8",body=body)
        try:
            url=urlsplit(route.request.url)
            if route.request.resource_type=="script" and script_path(url):
                return self.static_script(route)
            response=route.fetch(max_redirects=0,timeout=15000)
            if (self.stop.is_set() or 300<=response.status<400 or
                    "content-disposition" in response.headers or
                    (route.request.resource_type=="document" and
                     response.headers.get("content-type","").split(";")[0].strip()!="text/html")):
                return route.abort()
            if route.request.resource_type=="document":
                if not response.ok:
                    return route.abort()
                self.loaded[route.request.frame]=route.request.url
            route.fulfill(response=response)
        except Exception:
            if self.scripts:
                self.scripts.close()
            route.abort()

    def unexpected(self,*args):
        self.invalid=True

    def start(self):
        self.guard()
        if self.fixtures is None:
            public_only(self.start_url)
        self.guard()
        self.driver=playwright().start()
        self.browser=self.driver.chromium.launch(executable_path=str(browser_path()),headless=self.headless,
            chromium_sandbox=True,timeout=20000,args=["--disable-background-networking","--no-first-run"])
        self.guard()
        self.context=self.browser.new_context(viewport={"width":1152,"height":760},permissions=[],
            service_workers="block",accept_downloads=False,offline=self.fixtures is not None)
        self.context.set_default_timeout(3500)
        self.context.route("**/*",self.route)
        self.context.route_web_socket("**/*",lambda ws:ws.close())
        self.context.on("dialog",lambda d:(self.unexpected(),d.dismiss()))
        self.open(self.start_url)

    def open(self,url):
        self.guard()
        if len(self.pages)>=5 or not same_site(url,self.start_url):
            raise AssistantError("Use at most five isolated tabs on the reviewed host.")
        page=self.context.new_page()
        page.on("popup",self.unexpected)
        page.on("download",self.unexpected)
        self.pages.append(page)
        self.active=page
        self.guard()
        self.ticket=(page.main_frame,urldefrag(url).url)
        try:
            response=page.goto(url,wait_until="domcontentloaded",timeout=15000)
            self.guard()
            if not response or not response.ok or page.url!=url or self.ticket:
                raise AssistantError("Page did not reach the expected address.")
        finally:
            self.ticket=None

    def tabs(self):
        self.guard()
        if any(p.is_closed() for p in self.pages) or set(self.context.pages)!=set(self.pages):
            raise AssistantError("Private tabs changed. Stop and open a new session.")
        return tuple((i+1,p.url) for i,p in enumerate(self.pages))

    def switch(self,index):
        self.guard()
        self.active=self.pages[index-1]
        self.active.bring_to_front()

    @property
    def index(self):
        return self.pages.index(self.active)+1

    def call(self,req):
        self.guard()
        page=self.active
        if not same_site(page.url,self.start_url):
            raise AssistantError("Page left the reviewed site. Stop this session.")
        navigation=req["op"]=="navigate"
        if navigation:
            dest=req["dest"]
            if not same_site(dest,self.start_url):
                raise AssistantError("Navigation outside the reviewed site.")
            self.ticket=(page.main_frame,urldefrag(dest).url)
        try:
            result=page.evaluate("("+observer()+")",dict(req,origin=origin(self.start_url)))
            if req["op"]=="observe" and result.get("error")=="inactive":
                # A user may have switched inside this disposable window. Do
                # not read its controls under the old review or change focus.
                raise AssistantError("Return to the reviewed private tab, then use the numbered tab switcher.")
            if navigation and result.get("sent"):
                end=time.monotonic()+12
                while page.url!=dest and time.monotonic()<end:
                    self.guard()
                    page.wait_for_timeout(50)
                if page.url!=dest:
                    raise AssistantError("Navigation unconfirmed. Check the page before continuing.")
                if self.fixtures is None and self.loaded.get(page.main_frame)!=urldefrag(dest).url:
                    raise AssistantError("Destination response unconfirmed. Inspect the page.")
                end=time.monotonic()+20
                while page.evaluate("document.readyState")== "loading":
                    self.guard()
                    if time.monotonic()>=end:
                        raise AssistantError("Page still loading. Inspect and observe again.")
                    page.wait_for_timeout(100)
            self.guard()
            return result
        finally:
            self.ticket=None

    def wait(self):
        self.guard()
        # Wake on rendered changes. Back off expensive full observations while
        # the page is quiet. Always bound this wait so Stop remains responsive.
        self.active.evaluate("""() => new Promise(resolve => {
          const done=()=>{ observer.disconnect(); clearTimeout(timer); resolve(true); };
          const observer=new MutationObserver(done);
          const timer=setTimeout(done,180);
          observer.observe(document.documentElement,{subtree:true,childList:true,
            characterData:true,attributes:true,attributeFilter:['hidden','aria-expanded',
            'aria-selected','aria-pressed','aria-disabled','disabled','aria-label']});
        })""")
        self.guard()

    def close(self):
        self.cache.clear()
        try:
            if self.scripts:
                self.scripts.close()
            if self.browser:
                self.browser.close()
        finally:
            if self.driver:
                self.driver.stop()
            self.invalid=True
