"""Isolated stdin-only text extractor. Never opens the source path or runs a viewer."""
from io import BytesIO
import json
import sys


def memory_limit():
    import ctypes as c
    from ctypes import wintypes as w
    class Basic(c.Structure):
        _fields_=[("times",c.c_longlong*2),("flags",w.DWORD),("sizes",c.c_size_t*2),
                  ("processes",w.DWORD),("affinity",c.c_size_t),("priority",w.DWORD*2)]
    class Extended(c.Structure):
        _fields_=[("basic",Basic),("io",c.c_ulonglong*6),("memory",c.c_size_t*4)]
    kernel=c.WinDLL("kernel32")
    kernel.CreateJobObjectW.restype=w.HANDLE
    job=w.HANDLE(kernel.CreateJobObjectW(None,None))
    limits=Extended()
    limits.basic.flags=0x100
    limits.memory[0]=256*1024*1024
    if (not job or not kernel.SetInformationJobObject(job,9,c.byref(limits),c.sizeof(limits))
            or not kernel.AssignProcessToJobObject(job,w.HANDLE(-1))):
        raise RuntimeError("No memory limit")
    # Keep the handle open for the lifetime of this short-lived process.


def parse(data):
    import pypdf
    from pypdf.generic import IndirectObject
    if pypdf.__version__!="7.4.2":
        return "dependency"
    if not data.startswith(b"%PDF-") or not data.rstrip().endswith(b"%%EOF"):
        return "invalid"
    reader=pypdf.PdfReader(BytesIO(data),strict=True)
    if reader.is_encrypted:
        return "encrypted"
    if not 1<=reader.get_num_pages()<=32:
        return "limit"
    forbidden={"/OpenAction","/AA","/JS","/JavaScript","/AcroForm","/EmbeddedFiles",
               "/EF","/AF","/XFA","/RichMediaContent","/Launch","/SubmitForm","/URI",
               "/GoToR","/GoToE","/ImportData","/Rendition","/Movie","/Sound","/FileAttachment",
               "/EmbeddedFile","/Filespec","/Action","/ObjStm","/3D","/RichMedia","/Collection"}
    pending=[reader.trailer]
    seen=set()
    for _ in range(50000):
        if not pending:
            break
        item=pending.pop()
        if isinstance(item,IndirectObject):
            key=(item.idnum,item.generation)
            if key in seen:
                continue
            seen.add(key)
            item=item.get_object()
        if isinstance(item,dict):
            if forbidden.intersection(item) or "/A" in item or any(
                    isinstance(v,str) and v in forbidden for v in item.values()):
                return "active"
            if "/F" in item and "/Length" in item:
                return "active"
            pending.extend(item.values())
        elif isinstance(item,list):
            pending.extend(item)
        if len(pending)>50000:
            return "limit"
    else:
        return "limit"
    pages=[]
    total=0
    for page in reader.pages:
        text=page.extract_text().replace("\r\n","\n").replace("\r","\n")
        total+=len(text)
        if len(text)>16000 or total>64000 or text.count("\n")>1000:
            return "limit"
        pages.append(text)
    return pages if any(s.strip() for s in pages) else {"empty":len(pages)}


if __name__=="__main__":
    try:
        if sys.platform=="win32":
            memory_limit()
        data=sys.stdin.buffer.read(4194305)
        result=parse(data) if len(data)<=4194304 else "limit"
    except ImportError:
        result="dependency"
    except MemoryError:
        result="limit"
    except Exception:
        result="invalid"
    sys.stdout.buffer.write(json.dumps(result,ensure_ascii=True).encode("ascii"))
