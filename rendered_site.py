"""Render a bounded public HTML snapshot offline in a fresh sandboxed browser."""
from contextlib import closing
import http.client
import ipaddress
from pathlib import Path
import socket
import ssl
import sys
import time
from urllib.parse import urljoin, urlsplit

from practice_browser import browser_path
from web_plan import AssistantError, validate_url, SENSITIVE, INJECTION

LIMIT = 1_500_000
SNAPSHOT = "https://stark-snapshot.invalid/"
POLICY = ("sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; "
          "style-src 'unsafe-inline'; form-action 'none'; base-uri 'none'; "
          "frame-ancestors 'none'; connect-src 'none'; worker-src 'none'")


def allowed(url):
    from site_search import RISK
    parts = urlsplit(validate_url(url))
    if RISK.search((parts.hostname+" "+parts.path).replace("_","-")) or SENSITIVE.search(url) or not parts.hostname.split(".")[-1].isalpha():
        raise AssistantError("Choose a public reading page without account or action links.")
    return parts


def fetch(url,guard):
    parts = allowed(url)
    host = parts.hostname
    addresses = socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)
    for record in addresses:
        ip = ipaddress.ip_address(record[4][0])
        if not ip.is_global or ip.is_multicast or ip.is_reserved or getattr(ip,"ipv4_mapped",None):
            raise AssistantError("Nonpublic destination refused.")
    if not addresses:
        raise AssistantError("No public address found.")
    # Connect to a checked numeric address, keeping hostname verification and SNI.
    family,kind,proto,_,address = min(addresses,key=lambda row:row[0]!=socket.AF_INET)
    guard()
    with socket.socket(family,kind,proto) as raw:
        raw.settimeout(8)
        raw.connect(address)
        context=ssl.create_default_context()
        try:
            import certifi
        except ImportError:
            try:
                from pip._vendor import certifi
            except ImportError:
                certifi=None
        if certifi:
            context.load_verify_locations(cafile=certifi.where())
        with context.wrap_socket(raw,server_hostname=host) as tls:
            guard()
            tls.sendall(("GET "+parts.path+" HTTP/1.1\r\nHost: "+host+
                         "\r\nAccept: text/html\r\nConnection: close\r\n\r\n").encode("ascii"))
            with closing(http.client.HTTPResponse(tls)) as response:
                response.begin()
                if (response.status!=200 or response.getheader("Location") or
                        response.getheader("Content-Disposition") or response.getheader("Content-Encoding") or
                        response.headers.get_content_type()!="text/html"):
                    raise AssistantError("Expected a direct public HTML page. Redirects and downloads refused.")
                data=bytearray()
                while len(data)<=LIMIT:
                    guard()
                    chunk=response.read1(65536)
                    if not chunk:
                        break
                    data.extend(chunk)
                if len(data)>LIMIT or response.length:
                    raise AssistantError("Page too large or incomplete.")
                return data.decode("utf-8")


def render(request,stop,progress,fixtures=None):
    allowed(request.url)
    if bool(request.link)!=bool(request.target) or (request.expand and request.link):
        raise AssistantError("Invalid reviewed route.")
    if request.target and (not request.link or allowed(request.target).hostname!=allowed(request.url).hostname):
        raise AssistantError("Only an exact same-host target is supported.")
    deadline=time.monotonic()+45
    faults=[]
    def guard():
        if stop.is_set() or time.monotonic()>deadline or faults:
            raise AssistantError("Stopped, timed out or unexpected browser action. No verified match.")
    def report(message):
        guard()
        progress(message)
        guard()
    def document(url):
        report("Reading "+url)
        html=fetch(url,guard) if fixtures is None else fixtures[url]
        guard()
        return html
    try:
        html=document(request.url)
    except ssl.SSLCertVerificationError as exc:
        raise AssistantError("Public site certificate could not be verified.") from exc
    root=Path(__file__).resolve().parent
    for base in (root,root.parent/"stark-browser"):
        deps=base/"build"/"browser_deps"
        if deps.is_dir() and str(deps) not in sys.path:
            sys.path.append(str(deps))
    from playwright.sync_api import sync_playwright
    with sync_playwright() as driver:
        report("Rendering offline in isolated Edge")
        browser=driver.chromium.launch(executable_path=str(browser_path()),headless=True,
            chromium_sandbox=True,timeout=20000,args=["--disable-background-networking",
            "--host-resolver-rules=MAP * ~NOTFOUND","--disable-quic","--no-first-run",
            "--force-webrtc-ip-handling-policy=disable_non_proxied_udp"])
        try:
            def open_snapshot(source):
                guard()
                ctx=browser.new_context(offline=True,accept_downloads=False,service_workers="block",
                                        permissions=[],java_script_enabled=True)
                ctx.set_default_timeout(2000)
                ctx.add_init_script("""for(const key of ['RTCPeerConnection','webkitRTCPeerConnection'])
                    Object.defineProperty(window,key,{value:undefined,configurable:false});""")
                page=ctx.new_page()
                used=False
                def route(r):
                    nonlocal used
                    req=r.request
                    if not used and req.url==SNAPSHOT and req.method=="GET" and req.resource_type=="document":
                        used=True
                        r.fulfill(body=source,content_type="text/html; charset=utf-8",
                                  headers={"Content-Security-Policy":POLICY,"X-DNS-Prefetch-Control":"off"})
                    else:
                        faults.append("unexpected request")
                        r.abort()
                ctx.route("**/*",route)
                ctx.on("page",lambda p:faults.append("popup"))
                page.on("download",lambda d:faults.append("download"))
                page.on("dialog",lambda d:(faults.append("dialog"),d.dismiss()))
                page.goto(SNAPSHOT,wait_until="domcontentloaded",timeout=5000)
                if not used:
                    raise AssistantError("No verified snapshot.")
                return page
            page=open_snapshot(html)
            def check():
                guard()
                if (page.url!=SNAPSHOT or len(page.frames)!=1 or len(page.context.pages)!=1
                        or page.locator('input[type=password],input[autocomplete=username],meta[http-equiv="refresh" i]').count()):
                    raise AssistantError("Unexpected navigation or sign-in. Reading stopped.")
            url=request.url
            label=request.link or request.expand
            if label:
                report("Locating exact control: "+label)
                selector="a[href]" if request.link else "details:not([open]) > summary"
                def locate():
                    check()
                    matches=[]
                    controls=page.locator(selector)
                    if controls.count()>100:
                        raise AssistantError("Too many controls.")
                    for item in controls.element_handles():
                        guard()
                        if item.is_visible() and " ".join(item.inner_text().split()).casefold()==label.casefold():
                            matches.append(item)
                    if len(matches)!=1:
                        raise AssistantError("Expected one visible control with the exact label.")
                    item=matches[0]
                    if item.evaluate("e=>!!e.closest('form,[contenteditable],[download],[target],[aria-disabled=true]')"):
                        raise AssistantError("Unapproved control.")
                    if request.link and urljoin(url,item.get_attribute("href"))!=request.target:
                        raise AssistantError("Observed link differs from the reviewed URL.")
                    return item
                for _ in range(10):
                    page.wait_for_timeout(120)
                    check()
                    if page.locator(selector).count():
                        break
                item=locate()
                report("Checking "+label+" again on "+url)
                page.wait_for_timeout(150)
                if not item.evaluate("(a,b)=>a===b && a.isConnected",locate()):
                    raise AssistantError("Control changed. No action taken.")
                guard()
                if request.link:
                    page.context.close()
                    url=request.target
                    report("Source verified. Reading approved link "+url)
                    page=open_snapshot(document(url))
                else:
                    guard()
                    item.click(timeout=1500)
                    page.wait_for_timeout(120)
                    check()
                    if not item.evaluate("e=>e.isConnected && e.parentElement.open===true"):
                        raise AssistantError("Expansion unconfirmed.")
            report("Searching rendered text on "+url)
            def sample():
                check()
                body=page.locator("body").inner_text()
                if len(body)>200000:
                    raise AssistantError("Too much text for a verified result.")
                return [" ".join(line.split()) for line in body.splitlines()
                        if request.phrase.lower() in " ".join(line.split()).lower()]
            for _ in range(15):
                page.wait_for_timeout(120)
                lines=sample()
                if lines:
                    break
            if not lines:
                guard()
                return "No match in rendered text on "+url
            report("Verifying the visible match on "+url)
            page.wait_for_timeout(250)
            if lines!=sample():
                raise AssistantError("Match changed during verification.")
            excerpt=lines[0]
            start=max(0,excerpt.lower().index(request.phrase.lower())-100)
            text=excerpt[start:start+280]
            if not text.isprintable() or SENSITIVE.search(text) or INJECTION.search(text):
                raise AssistantError("Unsafe result withheld.")
            guard()
            return "Page match from "+url+"\n"+text
        finally:
            browser.close()
