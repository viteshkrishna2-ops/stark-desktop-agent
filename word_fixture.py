"""Small project-only WordprocessingML samples for offline checks."""
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED

TYPES = """<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>"""
RELS = """<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""
LINES=["Workshop planning","Venue is Room B.","Lunch is optional.","Deadline is Friday.",
       "Mira owns the schedule.","Budget is ten dollars."]


def paragraph(text):
    from xml.sax.saxutils import escape
    return "<w:p><w:r><w:t>"+escape(text)+"</w:t></w:r></w:p>"


def sample(body=None,extra=None,types=TYPES,rels=RELS):
    if body is None:
        body="".join(paragraph(s) for s in LINES[:3])
        body+=("""<w:tbl><w:tblPr/><w:tblGrid><w:gridCol w:w="4000"/></w:tblGrid><w:tr><w:tc>
        <w:p><w:r><w:t>Dead</w:t></w:r><w:r><w:t>line is Friday.</w:t></w:r></w:p>
        </w:tc></w:tr></w:tbl>""")
        body+="".join(paragraph(s) for s in LINES[4:])
    document=('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
              '<w:body>'+body+'<w:sectPr/></w:body></w:document>')
    out=BytesIO()
    with ZipFile(out,"w",compression=ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",types)
        z.writestr("_rels/.rels",rels)
        z.writestr("word/document.xml",document)
        for name,value in (extra or {}).items():
            z.writestr(name,value)
    return out.getvalue()
