"""One ephemeral loopback connection to a user-invoked activeTab extension."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from queue import Empty, Queue
import re
import secrets
import threading
import time

from browser_live import origin
from web_plan import AssistantError, public_only, validate_url


class _Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_POST(self):
        bridge=self.server.bridge
        try:
            self.connection.settimeout(2)
            host=self.headers.get("Host")
            extension=self.headers.get("Origin","")
            length=int(self.headers.get("Content-Length","0"))
            if (self.path!="/stark" or host!="127.0.0.1:"+str(self.server.server_port)
                    or not re.fullmatch("chrome-extension://[a-p]{32}",extension)
                    or self.headers.get("Content-Type")!="application/json" or not 1<=length<=900000):
                self.send_error(403)
                return
            body=json.loads(self.rfile.read(length))
            reply=bridge.poll(extension,body)
            result=json.dumps(reply).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type","application/json")
            self.send_header("Cache-Control","no-store")
            self.send_header("Content-Length",str(len(result)))
            self.end_headers()
            self.wfile.write(result)
        except (OSError,ValueError,KeyError,TypeError,AttributeError):
            self.close_connection=True


class Shared:
    shared=True
    index=1

    def __init__(self,stop):
        self.stop=stop
        self.key=secrets.token_hex(16)
        self.server=HTTPServer(("127.0.0.1",0),_Handler)
        self.server.bridge=self
        self.code=str(self.server.server_port)+"-"+self.key
        self.outgoing=Queue()
        self.incoming=Queue()
        self.ready=threading.Event()
        self.peer=None
        self.thread=None
        self.start_url=None
        self.current=None
        self.expiry=time.monotonic()+600

    def guard(self):
        if self.stop.is_set() or time.monotonic()>self.expiry:
            raise AssistantError("Tab sharing stopped or expired.")

    def poll(self,extension,body):
        finish={"end":True}
        if (not secrets.compare_digest(self.key,body["key"]) or self.stop.is_set()
                or time.monotonic()>self.expiry or type(body["tab"]) is not int):
            return finish
        peer=(extension,body["tab"])
        if self.peer is None:
            if body.get("start") is not True:
                return finish
            self.peer=peer
            self.start_url=self.current=body["url"]
            self.ready.set()
        elif self.peer!=peer or body.get("start"):
            return finish
        if "reply" in body:
            self.incoming.put((body["seq"],body["reply"]))
        for _ in range(25):
            if self.stop.is_set():
                return finish
            try:
                seq,request=self.outgoing.get(timeout=.08)
                if self.stop.is_set():
                    return finish
                return {"seq":seq,"request":request}
            except Empty:
                pass
        return {}

    def start(self):
        self.guard()
        self.thread=threading.Thread(target=self.server.serve_forever,args=(.08,),daemon=True)
        self.thread.start()
        until=time.monotonic()+90
        while not self.ready.wait(.08):
            self.guard()
            if time.monotonic()>=until:
                raise AssistantError("Pairing expired. Stop and request another code.")
        self.guard()
        public_only(validate_url(self.start_url.split("#")[0]))
        if len(self.start_url)>500:
            raise AssistantError("Choose a simple public document URL.")

    def tabs(self):
        return ((1,self.current),)

    def wait(self):
        self.stop.wait(.09)
        self.guard()

    def call(self,req):
        self.guard()
        seq=secrets.token_hex(8)
        self.outgoing.put((seq,dict(req,origin=origin(self.start_url))))
        end=time.monotonic()+14
        while time.monotonic()<end:
            self.guard()
            try:
                n,result=self.incoming.get(timeout=.08)
                if seq!=n:
                    continue
                self.guard()
                if result.get("error"):
                    raise AssistantError("Shared tab unavailable, private or changed. Check it and observe again.")
                if req["op"]=="observe":
                    self.current=result["url"]
                return result
            except Empty:
                pass
        self.stop.set()
        raise AssistantError("Selected tab did not respond. Inspect it before starting over.")

    def close(self):
        self.stop.set()
        if self.thread and self.thread.is_alive():
            self.server.shutdown()
        self.server.server_close()
