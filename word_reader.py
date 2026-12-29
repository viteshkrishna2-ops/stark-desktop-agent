"""Bounded read-only WordprocessingML extraction. Never unpack or resolve external resources."""
from io import BytesIO
import re
import stat
import xml.etree.ElementTree as ET
from zipfile import ZipFile, BadZipFile, ZIP_STORED, ZIP_DEFLATED
from zlib import error as DeflateError

from web_plan import AssistantError

MAX_PACKAGE = 2*1024*1024
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
CT = "{http://schemas.openxmlformats.org/package/2006/content-types}"
MAIN = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
ALLOWED = re.compile(
    r"\[Content_Types\]\.xml|_rels/\.rels|docProps/(?:core|app|custom)\.xml|docProps/thumbnail\.jpeg|"
    r"word/(?:_rels/document\.xml\.rels|theme/theme[0-9]+\.xml|media/image[0-9]+\.(?:png|jpe?g)|"
    r"(?:document|styles|stylesWithEffects|fontTable|settings|webSettings|numbering|footnotes|endnotes|"
    r"header[0-9]+|footer[0-9]+)\.xml)|customXml/(?:item(?:Props)?[0-9]+\.xml|_rels/item[0-9]+\.xml\.rels)")


def require(ok):
    if not ok:
        raise AssistantError("Unsupported or unsafe Word document. Use a plain, unencrypted .docx without active or external content.")


def xml(data):
    text=data.decode("utf-8-sig")
    require("<!" not in text and "\x00" not in text)
    root=ET.fromstring(text)
    pending=[(root,1)]
    count=0
    while pending:
        node,level=pending.pop()
        count+=1
        require(level<=64 and count<=70000)
        pending.extend((child,level+1) for child in node)
    return root


def relationships(root,name,names):
    require(root.tag==REL+"Relationships")
    office=[]
    for item in root:
        target=item.get("Target","")
        kind=item.get("Type","")
        require(item.tag==REL+"Relationship" and item.get("TargetMode","Internal")=="Internal"
                and re.fullmatch(r"[a-zA-Z0-9_./-]+",target)
                and not re.search("(?i)oleObject|package$|vba|activex|attachedTemplate|externalLink|altChunk",kind))
        parts=[] if target.startswith("/") or name=="_rels/.rels" else [name.split("/")[0]]
        for part in target.lstrip("/").split("/"):
            if part=="..":
                require(parts)
                parts.pop()
            else:
                require(part and part!=".")
                parts.append(part)
        path="/".join(parts)
        require(path in names and not target.startswith("//"))
        if kind==OFFICE:
            office.append(path)
    if name=="_rels/.rels":
        require(office==["word/document.xml"])


def extract(data,check):
    check()
    require(len(data)<=MAX_PACKAGE and data.startswith(b"PK\x03\x04"))
    try:
        with ZipFile(BytesIO(data)) as archive:
            files=archive.infolist()
            require(1<=len(files)<=96 and sum(i.file_size for i in files)<=8*1024*1024)
            names={i.filename for i in files}
            require(len({s.casefold() for s in names})==len(files) and
                    {"word/document.xml","[Content_Types].xml","_rels/.rels"}<=names)
            document=None
            for entry in files:
                check()
                name=entry.filename
                require(entry.orig_filename==name and ALLOWED.fullmatch(name)
                        and not entry.flag_bits & 0x41 and entry.compress_type in (ZIP_STORED,ZIP_DEFLATED)
                        and stat.S_IFMT(entry.external_attr>>16) in (0,stat.S_IFREG)
                        and entry.file_size<=2*1024*1024 and entry.file_size<=200*max(entry.compress_size,1))
                raw=archive.read(entry)
                require(len(raw)==entry.file_size)
                if not name.endswith((".xml",".rels")):
                    continue
                root=xml(raw)
                if name=="[Content_Types].xml":
                    require(root.tag==CT+"Types" and
                            [e.get("ContentType") for e in root if e.tag==CT+"Override"
                             and e.get("PartName")=="/word/document.xml"]==[MAIN])
                    require(all(not re.search("macro|vba|activex|oleobject|encrypted",e.get("ContentType",""),re.I)
                                for e in root))
                elif name.endswith(".rels"):
                    relationships(root,name,names)
                elif name=="word/document.xml":
                    document=root
    except AssistantError:
        raise
    except (BadZipFile,ET.ParseError,UnicodeError,ValueError,DeflateError,EOFError,RuntimeError,LookupError) as exc:
        raise AssistantError("Damaged, encrypted or unsupported DOCX.") from exc
    check()
    require(document is not None and document.tag==W+"document")
    bodies=document.findall(W+"body")
    require(len(bodies)==1)
    body=bodies[0]
    blocked={"altChunk","object","instrText","fldSimple","fldChar","ins","del","moveFrom","moveTo",
             "vanish","webHidden","txbxContent","AlternateContent","dataBinding","subDoc"}
    require(not any(node.tag.split("}")[-1] in blocked for node in body.iter()))
    lines=[]
    total=0
    for paragraph in body.iter(W+"p"):
        check()
        chunks=[]
        for node in paragraph.iter():
            if node.tag==W+"t":
                chunks.append(node.text or "")
            elif node.tag in (W+"br",W+"tab",W+"cr"):
                chunks.append(" ")
        text="".join(chunks)
        total+=len(text)
        require("\n" not in text and "\r" not in text)
        if len(lines)>=1000 or total>64000:
            raise AssistantError("DOCX limit: 1000 body paragraphs and 64000 characters.")
        lines.append(text)
    if not any(line.strip() for line in lines):
        raise AssistantError("No body text found. Image-only documents need OCR.")
    return "\n".join(lines)
