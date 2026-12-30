"""Small deterministic Word reports, compatible with Stark's offline DOCX reader."""
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import re
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

import new_note
from web_plan import AssistantError
from word_reader import W, CT, MAIN, OFFICE, REL, extract

ET.register_namespace("w",W[1:-1])
WIDTHS=(2900,6460)


def finding(facts):
    """Surface discrepancies for review. Differently worded sources can both be correct."""
    lines=[f.text.casefold().strip().rstrip(".") for f in facts]
    if len(set(lines))==1:
        return "The sources use the same wording."
    figures=[tuple(re.findall(r"(?<!\w)[$£€]?\d+(?:[.,:]\d+)*%?",line)) for line in lines]
    if len({values for values in figures if values})>1:
        if all(len(values)==1 for values in figures):
            values=", ".join(dict.fromkeys(row[0] for row in figures))
            return f"Possible conflict. The figures differ ({values}). Check the dates, units and conditions."
        return "Possible conflict. The figures differ. Check the dates, units and conditions."
    negative=r"\b(?:no|not|never|cannot|closed|unavailable|prohibited)\b|n['’]t\b"
    if len({bool(re.search(negative,line)) for line in lines})>1:
        return "Possible conflict. Check whether the sources describe the same conditions."
    # Highlight an explicit qualification without inferring what the other
    # sites believe from its absence. The complete excerpts stay alongside it.
    for fact in facts:
        phrase=re.search(r"\b(?:without|except|unless|subject to|provided that|only if|up to) [^,;.!?]{3,64}(?=[,;.!?]|$)",fact.text,re.I)
        if phrase and sum(phrase[0].casefold() in line for line in lines)==1:
            return f'Of these excerpts, only {urlsplit(fact.url).hostname} specifies “{phrase[0]}”.'
    if len(set(figures))==1 and figures[0]:
        return "The figures match. The descriptions differ in wording."
    # Highlight a shared passage without treating matching language as independent proof.
    words=facts[0].text.rstrip(".").split()
    for size in range(min(12,len(words)),4,-1):
        for start in range(len(words)-size+1):
            phrase=" ".join(words[start:start+size]).strip(",.")
            if (len(phrase)<=85 and phrase.casefold() not in facts[0].topic.casefold()
                    and all(re.search(r"(?<!\w)"+re.escape(phrase)+r"(?!\w)",f.text,re.I) for f in facts[1:])):
                return f'All excerpts include “{phrase}”.'
    return "The descriptions differ in wording."


@dataclass(frozen=True)
class Report:
    name: str
    path: Path
    sections: tuple
    urls: tuple

    @property
    def title(self):
        return self.path.stem

    @property
    def references(self):
        return tuple(f"[{i}] {url}" for i,url in enumerate(self.urls,1))

    @property
    def body(self):
        blocks=[self.title]
        for topic,summary,rows in self.sections:
            blocks.append("\n".join([topic,summary]+[f"{host} [{ref}]\n{text}" for host,ref,text in rows]))
        blocks.append("Sources\n"+"\n".join(self.references))
        return "\n\n".join(blocks)

    def render(self):
        document=ET.Element(W+"document")
        body=ET.SubElement(document,W+"body")
        paragraph(body,self.title,"Title")
        for topic,summary,rows in self.sections:
            paragraph(body,topic,"Heading1")
            paragraph(body,summary,"Summary")
            table=element(body,"tbl")
            properties=element(table,"tblPr")
            element(properties,"tblW",w=sum(WIDTHS),type="dxa")
            borders=element(properties,"tblBorders")
            for edge in ("top","left","bottom","right","insideH","insideV"):
                element(borders,edge,val="single",sz=5,color="D9D9D9")
            element(properties,"tblLayout",type="fixed")
            margins=element(properties,"tblCellMar")
            for edge in ("top","left","bottom","right"):
                element(margins,edge,w=110,type="dxa")
            grid=element(table,"tblGrid")
            for width in WIDTHS:
                element(grid,"gridCol",w=width)
            for n,(host,ref,text) in enumerate((("Source",None,"Excerpt"),)+rows):
                row=element(table,"tr")
                style=element(row,"trPr")
                element(style,"cantSplit")
                if not n:
                    element(style,"tblHeader")
                for i,value in enumerate((host,text)):
                    cell=element(row,"tc")
                    props=element(cell,"tcPr")
                    element(props,"tcW",w=WIDTHS[i],type="dxa")
                    element(props,"shd",fill="264A65" if not n else "F1F5F8" if n%2==0 else "FFFFFF")
                    element(props,"vAlign",val="top")
                    p=paragraph(cell,value,"Column" if not n else "Site" if not i else "Excerpt")
                    if not i and ref:
                        link=element(p,"hyperlink",anchor="Source"+str(ref))
                        marker=element(element(link,"r"),"t")
                        marker.set("{http://www.w3.org/XML/1998/namespace}space","preserve")
                        marker.text=f" [{ref}]"
        paragraph(body,"Sources","Heading1")
        for i,line in enumerate(self.references,1):
            p=paragraph(body,line,"Reference")
            p.insert(1,ET.Element(W+"bookmarkStart",{W+"id":str(i),W+"name":"Source"+str(i)}))
            element(p,"bookmarkEnd",id=i)
        section=element(body,"sectPr")
        element(section,"pgSz",w=12240,h=15840)
        element(section,"pgMar",top=1440,bottom=1440,left=1440,right=1440,header=720,footer=720,gutter=0)
        return package(document)

    def verify(self,data,check):
        # Parse the actual file with the regular bounded reader as well as checking
        # package bytes. This covers the visible text, table cells and references.
        lines=[self.title]
        for topic,summary,rows in self.sections:
            lines.extend((topic,summary,"Source","Excerpt"))
            for host,ref,text in rows:
                lines.extend((f"{host} [{ref}]",text))
        lines.extend(("Sources",*self.references))
        if data!=self.render() or extract(data,check)!="\n".join(lines):
            raise AssistantError("Saved Word report changed or could not be verified.")


def layout(name,topics,urls,facts):
    if len(facts)!=len(topics)*len(urls):
        raise AssistantError("Each website needs evidence for every topic.")
    sources=[]
    sections=[]
    for i,topic in enumerate(topics):
        group=facts[i::len(topics)]
        rows=[]
        for url,fact in zip(urls,group):
            host=urlsplit(url).hostname
            if fact.topic!=topic or urlsplit(fact.url).hostname!=host:
                raise AssistantError("The reference does not match the reviewed website and topic.")
            if fact.citation not in sources:
                sources.append(fact.citation)
            rows.append((host,sources.index(fact.citation)+1,fact.text))
        sections.append((topic[0].upper()+topic[1:],finding(group),tuple(rows)))
    return Report(name,new_note.word_destination(name),tuple(sections),tuple(sources))


def element(parent,tag,**attrs):
    return ET.SubElement(parent,W+tag,{W+k:str(v) for k,v in attrs.items()})


def paragraph(parent,text,style):
    p=element(parent,"p")
    element(element(p,"pPr"),"pStyle",val=style)
    element(element(p,"r"),"t").text=text
    return p


def styles():
    root=ET.Element(W+"styles")
    for name,size in (("Normal",24),("Title",36),("Heading1",30),("Summary",24),
                      ("Column",23),("Site",22),("Excerpt",24),("Reference",22)):
        s=element(root,"style",type="paragraph",styleId=name)
        if name=="Normal":
            s.set(W+"default","1")
        element(s,"name",val="heading 1" if name=="Heading1" else name)
        if name!="Normal":
            element(s,"basedOn",val="Normal")
        p=element(s,"pPr")
        if name in ("Title","Heading1","Summary","Column"):
            element(p,"keepNext")
        element(p,"keepLines")
        element(p,"spacing",before=240 if name=="Heading1" else 0,
                after=0 if name in ("Column","Site","Excerpt") else 120,line=264,lineRule="auto")
        if name=="Heading1":
            element(p,"outlineLvl",val=0)
        r=element(s,"rPr")
        element(r,"rFonts",ascii="Times New Roman",hAnsi="Times New Roman",eastAsia="Times New Roman",cs="Times New Roman")
        if name in ("Title","Heading1","Column"):
            element(r,"b")
        element(r,"color",val="FFFFFF" if name=="Column" else "1F4866" if name=="Site" else "000000")
        element(r,"sz",val=size)
    return root


def package(document):
    types=ET.Element(CT+"Types")
    ET.SubElement(types,CT+"Default",Extension="rels",ContentType="application/vnd.openxmlformats-package.relationships+xml")
    ET.SubElement(types,CT+"Default",Extension="xml",ContentType="application/xml")
    ET.SubElement(types,CT+"Override",PartName="/word/document.xml",ContentType=MAIN)
    ET.SubElement(types,CT+"Override",PartName="/word/styles.xml",
                  ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml")
    def rel(kind,target):
        root=ET.Element(REL+"Relationships")
        ET.SubElement(root,REL+"Relationship",Id="rId1",Type=kind,Target=target)
        return root
    result=BytesIO()
    with ZipFile(result,"w") as archive:
        for path,part in (("[Content_Types].xml",types),("_rels/.rels",rel(OFFICE,"word/document.xml")),
                          ("word/document.xml",document),("word/styles.xml",styles()),
                          ("word/_rels/document.xml.rels",rel(OFFICE.rsplit("/",1)[0]+"/styles","styles.xml"))):
            archive.writestr(ZipInfo(path),ET.tostring(part,encoding="utf-8",xml_declaration=True),ZIP_DEFLATED)
    return result.getvalue()
