"""Bounded PDF worker transport. PDF bytes stay local."""
import json
import base64
from pathlib import Path
import subprocess
import sys
import time

from web_plan import AssistantError

MAX_BYTES=4*1024*1024
TIMEOUT=10
ERRORS={
    "dependency":"Install the pinned pypdf release in Stark's environment.",
    "encrypted":"Encrypted PDFs are unsupported.",
    "limit":"PDF exceeds the page, complexity, text or memory limit.",
    "active":"Unsupported PDF actions, forms or attachments.",
    "invalid":"Malformed or unsupported PDF.",
}


def extract(data,check,ocr=False):
    check()
    if not data or len(data)>MAX_BYTES:
        raise AssistantError("Choose a PDF up to 4 MiB.")
    script=Path(__file__).resolve().with_name("pdf_worker.py")
    if script.resolve()!=script or not script.is_file():
        raise AssistantError("PDF helper unavailable.")
    code,raw=worker([sys.executable,"-I","-B",str(script)],data,check)
    try:
        if code or len(raw)>900000:
            raise ValueError()
        pages=json.loads(raw)
        if isinstance(pages,dict) and type(pages.get("empty")) is int:
            if not ocr:
                raise AssistantError("No text layer. Try Read filename.pdf using OCR (up to 3 image-only pages).")
            return recognize(data,pages["empty"],check)
        if ocr and isinstance(pages,list):
            raise AssistantError("Text layer present. Use normal PDF reading without OCR.")
        if isinstance(pages,str):
            raise AssistantError(ERRORS.get(pages,ERRORS["invalid"]))
        if (not isinstance(pages,list) or not 1<=len(pages)<=32 or
                not all(isinstance(p,str) for p in pages) or sum(map(len,pages))>64000):
            raise ValueError()
    except AssistantError:
        raise
    except (ValueError,UnicodeError) as exc:
        raise AssistantError("PDF process failed. No verified result.") from exc
    return pages


def worker(command,data,check):
    check()
    deadline=time.monotonic()+TIMEOUT
    with subprocess.Popen(command,stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                          creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)) as proc:
        try:
            payload=data
            while True:
                check()
                if time.monotonic()>=deadline:
                    raise AssistantError("PDF reading timed out.")
                try:
                    raw,_=proc.communicate(payload,timeout=.15)
                    break
                except subprocess.TimeoutExpired:
                    payload=None
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    check()
    return proc.returncode,raw


def recognize(data,count,check):
    if not 1<=count<=3:
        raise AssistantError("OCR supports up to three image-only pages.")
    path=Path(__file__).resolve().parent/"build"/"ScanUI.exe"
    if path.resolve()!=path or not path.is_file():
        raise AssistantError("Local OCR missing. Run build-scan.cmd first.")
    code,raw=worker([str(path)],data,check)
    if code==2:
        raise AssistantError("Windows English OCR unavailable.")
    if code or len(raw)>100000 or len(raw.splitlines())!=count:
        raise AssistantError("OCR failed or reached a limit. No verified result.")
    try:
        pages=[base64.b64decode(line,validate=True).decode("utf8") for line in raw.splitlines()]
    except ValueError as exc:
        raise AssistantError("Unreadable OCR output.") from exc
    if any(not page.strip() for page in pages) or sum(map(len,pages))>13000:
        raise AssistantError("A scanned page could not be read. Check the original.")
    return pages
