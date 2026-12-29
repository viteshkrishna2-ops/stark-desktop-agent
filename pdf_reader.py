"""Bounded PDF worker transport. PDF bytes stay local."""
import json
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
    "empty":"No PDF text layer found. OCR not available.",
    "active":"Unsupported PDF actions, forms or attachments.",
    "invalid":"Malformed or unsupported PDF.",
}


def extract(data,check):
    check()
    if not data or len(data)>MAX_BYTES:
        raise AssistantError("Choose a PDF up to 4 MiB.")
    script=Path(__file__).resolve().with_name("pdf_worker.py")
    if script.resolve()!=script or not script.is_file():
        raise AssistantError("PDF helper unavailable.")
    deadline=time.monotonic()+TIMEOUT
    with subprocess.Popen([sys.executable,"-I","-B",str(script)],stdin=subprocess.PIPE,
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
    try:
        if proc.returncode or len(raw)>900000:
            raise ValueError()
        pages=json.loads(raw)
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
