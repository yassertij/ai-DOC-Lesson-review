"""Builds test documents in memory."""
import io
import zipfile


def pdf(pages: list[str], password: str | None = None) -> bytes:
    import pymupdf

    doc = pymupdf.open()
    for t in pages:
        doc.new_page().insert_text((72, 72), t)
    kw = {}
    if password:
        kw = dict(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=password, owner_pw=password)
    out = doc.tobytes(**kw)
    doc.close()
    return out


def blank_pdf() -> bytes:
    import pymupdf

    doc = pymupdf.open()
    doc.new_page()
    return doc.tobytes()


def docx(paragraphs: list[str], page_break_after: int | None = None) -> bytes:
    import docx as d
    from docx.enum.text import WD_BREAK

    doc = d.Document()
    for i, t in enumerate(paragraphs):
        p = doc.add_paragraph(t)
        if page_break_after is not None and i == page_break_after:
            p.add_run().add_break(WD_BREAK.PAGE)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def zip_bomb() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", b"0" * (20 * 1024 * 1024))  # ~1000:1
    return buf.getvalue()
