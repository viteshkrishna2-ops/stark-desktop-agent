"""Reviewed local outputs. No open-existing or overwrite operation."""
from contextlib import ExitStack
import ctypes as c
from ctypes import wintypes as w
from dataclasses import dataclass
import os
from pathlib import Path
import re

from site_search import Request, parse_site
from web_plan import AssistantError, SENSITIVE, INJECTION

ROOT = Path(__file__).absolute().parent / "Stark Notes"
RESERVED = re.compile(r"(?i)(?:con|prn|aux|nul|com[0-9]|lpt[0-9])")


def destination(name):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9 _-]{0,47}\.[tT][xX][tT]",name) or (
            name[-5]==" " or RESERVED.fullmatch(name[:-4])):
        raise AssistantError("Choose a simple new .txt name in Stark Notes. No paths or reserved names.")
    return ROOT / name


def word_destination(name):
    if name.endswith(".docx"):
        try:
            return destination(name[:-5]+".txt").with_suffix(".docx")
        except AssistantError:
            pass
    raise AssistantError("Choose a simple new .docx name in Stark Notes. No paths or reserved names.")


@dataclass(frozen=True)
class Note:
    name: str
    body: str
    path: Path

    def review(self):
        return "Create once, no overwrite\n"+str(self.path)+"\nExact UTF-8 text below\n"+self.body


@dataclass(frozen=True)
class ReadNote:
    site: Request
    name: str

    def review(self):
        return self.site.review()+"\nThen review the match before saving to "+str(destination(self.name))


def prepare(name,text):
    if (not text.strip() or len(text)>650 or text.count("\n")>4
            or not text.replace("\n","").isprintable() or SENSITIVE.search(text)
            or INJECTION.search(text) or re.search(r"[\u202a-\u202e\u2066-\u2069]",text)):
        raise AssistantError("Use a short, non-sensitive plain text note. Nothing saved.")
    return Note(name,text,destination(name))


def from_result(name,result):
    if result.startswith("Source "):
        return prepare(name,result)
    if result.startswith("Verified Notepad draft:\n"):
        return prepare(name,result.split("\n",1)[1])
    if not result.startswith(("Page match from https://","Calculator result verified:")):
        raise AssistantError("No verified page match or Calculator result to save.")
    return prepare(name,result)


def parse_note(goal,previous=""):
    if len(goal)>600:
        return None
    match = re.fullmatch(r'(?i)(?:please )?(.+?) (?:as|named|called) (.+?)[.!?]?',goal.strip())
    if not match:
        return None
    command,name = match.groups()
    direct = re.fullmatch(r'(?i)(?:make|write|create|save) (?:a )?(?:new )?(?:text )?'
                          r'(?:note|document|file) (?:with (?:the )?text |saying |containing |with )?'
                          r'("[^"]+"|[^"]+?)(?: (?:and|then) save(?: it)?)?',command)
    recall = re.fullmatch(r'(?i)(?:now )?save (?:it|that|this|(?:the )?(?:result|answer|match))',command)
    read = re.fullmatch(r'(?i)(.+) (?:and|then) save(?: (?:it|that|the result))?',command)
    if not (direct or recall or read):
        return None
    if len(goal)>600 or not goal.isprintable() or SENSITIVE.search(name) or INJECTION.search(goal):
        raise AssistantError("Use a short non-sensitive task.")
    if re.fullmatch(r'"[^"]+"',name):
        name=name[1:-1]
    name = re.sub(r"(?i) dot (?:txt|text)$",".txt",name)
    if "." not in name:
        name += ".txt"
    destination(name)
    if direct:
        return prepare(name,direct[1].strip('"'))
    if recall:
        return from_result(name,previous)
    site = parse_site(read[1])
    if not site:
        raise AssistantError("Specify a supported site search first.")
    return ReadNote(site,name)


def pin(path,stack):
    # Open the directory itself, denying concurrent write/delete handles.
    # Check each ancestor before descending, including mount points and junctions.
    kernel = c.WinDLL("kernel32",use_last_error=True)
    kernel.CreateFileW.restype = w.HANDLE
    handle = kernel.CreateFileW(str(path),0x80,1,None,3,0x02200000,None)
    if handle == w.HANDLE(-1).value:
        raise c.WinError(c.get_last_error())
    stack.callback(kernel.CloseHandle,w.HANDLE(handle))
    info=(w.DWORD*2)()
    if (not kernel.GetFileInformationByHandleEx(w.HANDLE(handle),9,c.byref(info),8)
            or info[0]&0x400 or not info[0]&0x10):
        raise AssistantError("Unsafe notes folder. Nothing saved.")
    return w.HANDLE(handle)


def folder_identity(stack):
    """Bind a review to the fixed-drive directory or its verified parent if absent."""
    if os.name!="nt" or not re.fullmatch(r"[A-Za-z]:",ROOT.drive) or c.windll.kernel32.GetDriveTypeW(ROOT.anchor)!=3:
        raise AssistantError("Use a local fixed drive.")
    handle=None
    for parent in reversed(ROOT.parents):
        if parent!=Path(ROOT.anchor):
            handle=pin(parent,stack)
    try:
        handle=pin(ROOT,stack)
        exists=True
    except FileNotFoundError:
        exists=False
    info=(w.DWORD*13)()
    if not handle or not c.windll.kernel32.GetFileInformationByHandle(handle,c.byref(info)):
        raise AssistantError("Cannot identify the document folder.")
    return (str(ROOT),exists,info[7],info[11],info[12])


def save(note,stop):
    if not isinstance(note,Note) or prepare(note.name,note.body)!=note or os.name!="nt":
        raise AssistantError("Invalid save review.")
    return _create(note,stop)


def _create(note,stop,*,folder=None):
    """Shared Windows writer. Callers validate the specific reviewed format first."""
    if os.name!="nt" or destination(note.name)!=note.path:
        raise AssistantError("Invalid local document target.")
    return _write_once(note.path,note.body.encode("utf-8"),stop,folder)


def _write_once(path,data,stop,folder):
    if os.name!="nt" or path!=(word_destination(path.name) if path.suffix==".docx" else destination(path.name)):
        raise AssistantError("Invalid local document target.")
    import msvcrt
    created=False
    try:
        with ExitStack() as stack:
            if stop.is_set():
                return "Stopped before saving."
            current=folder_identity(stack)
            if folder is not None and folder!=current:
                raise AssistantError("Document folder changed. Nothing saved.")
            if not current[1]:
                ROOT.mkdir()
                pin(ROOT,stack)
            if stop.is_set():
                return "Stopped before saving."
            kernel=c.WinDLL("kernel32",use_last_error=True)
            kernel.CreateFileW.restype=w.HANDLE
            # CREATE_NEW, exclusive access, no following final reparse points.
            handle=kernel.CreateFileW(str(path),0xc0000000,0,None,1,0x00200080,None)
            if handle==w.HANDLE(-1).value:
                if c.get_last_error() in (80,183):
                    return "Already exists. Nothing overwritten. Choose another name."
                raise c.WinError(c.get_last_error())
            created=True
            try:
                fd=msvcrt.open_osfhandle(handle,os.O_BINARY|os.O_RDWR)
            except Exception:
                kernel.CloseHandle(w.HANDLE(handle))
                raise
            with os.fdopen(fd,"r+b",buffering=0) as file:
                if stop.is_set():
                    return "Stopped. Empty file created at "+str(path)
                if file.write(data)!=len(data):
                    raise OSError("Partial write")
                os.fsync(fd)
                file.seek(0)
                if file.read()!=data:
                    raise OSError("Verification failed")
        return "Saved and verified "+str(path)
    except OSError:
        if created:
            return "Incomplete or unverified file. Inspect "+str(path)
        return "Cannot create this note safely. No file written."
