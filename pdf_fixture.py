"""Generate small offline fixtures, with visible text or a one-pixel image."""
from io import BytesIO


def sample(lines=None,image=False,active=False,opening=False,encrypted=False,extra_pages=0):
    from pypdf import PdfWriter
    from pypdf.generic import NameObject as N, DictionaryObject as D, NumberObject as I, DecodedStreamObject
    from word_fixture import LINES
    writer=PdfWriter()
    rows=LINES if lines is None else lines
    font=D({N("/Type"):N("/Font"),N("/Subtype"):N("/Type1"),N("/BaseFont"):N("/Helvetica")})
    for part in ([rows[:3],rows[3:]] if not image else [[]])+[[]]*extra_pages:
        page=writer.add_blank_page(width=480,height=640)
        stream=DecodedStreamObject()
        if image:
            pic=DecodedStreamObject()
            pic.update({N("/Type"):N("/XObject"),N("/Subtype"):N("/Image"),N("/Width"):I(1),
                        N("/Height"):I(1),N("/ColorSpace"):N("/DeviceRGB"),N("/BitsPerComponent"):I(8)})
            pic.set_data(bytes([12,140,210]))
            page[N("/Resources")]=D({N("/XObject"):D({N("/Im0"):writer._add_object(pic)})})
            stream.set_data(b"q 120 0 0 120 10 10 cm /Im0 Do Q")
        else:
            page[N("/Resources")]=D({N("/Font"):D({N("/F1"):font})})
            stream.set_data(("BT /F1 12 Tf 20 600 Td 18 TL "+" ".join(
                "("+line+") Tj T*" for line in part)+" ET").encode("ascii"))
        page[N("/Contents")]=writer._add_object(stream)
    if active:
        writer.add_attachment("test.txt",b"fixture")
    if opening:
        writer.root_object[N("/OpenAction")]=D({N("/S"):N("/Named"),N("/N"):N("/NextPage")})
    if encrypted:
        writer.encrypt("fixture")
    buf=BytesIO()
    writer.write(buf)
    return buf.getvalue()


def scan():
    from PIL import Image, ImageDraw, ImageFont
    from io import BytesIO
    pages=[]
    for text in ("Workshop planning","Deadline Friday"):
        page=Image.new("RGB",(1100,650),"white")
        ImageDraw.Draw(page).text((90,150),text,font=ImageFont.truetype("arial.ttf",78),fill="black")
        pages.append(page)
    output=BytesIO()
    pages[0].save(output,format="PDF",save_all=True,append_images=pages[1:],resolution=140)
    return output.getvalue()
