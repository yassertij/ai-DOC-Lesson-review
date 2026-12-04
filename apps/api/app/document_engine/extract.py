"""Text extraction per page (spec §4.3 step 2). Documents are never executed."""
import io
import re

from app.core.config import settings
from app.document_engine.sniff import Rejected

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def extract_pdf(data: bytes) -> list[str]:
    import pymupdf

    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception:
        raise Rejected("CORRUPTED")
    with doc:
        if doc.needs_pass:
            raise Rejected("PASSWORD_PROTECTED")
        if doc.page_count > settings.max_pdf_pages:
            raise Rejected("TOO_MANY_PAGES")
        pages = [p.get_text("text") for p in doc]
    if not any(t.strip() for t in pages):
        raise Rejected("OCR_DISABLED")  # scanned PDF: OCR is off by default (spec §4.3)
    return pages


def extract_docx(data: bytes) -> list[str]:
    import docx

    try:
        d = docx.Document(io.BytesIO(data))
    except Exception:
        raise Rejected("CORRUPTED")
    # DOCX has no fixed pages: split wherever a page break sits, in reading order.
    pages, cur, line = [], [], []
    for el in d.element.body.iter(W + "t", W + "br", W + "lastRenderedPageBreak", W + "p"):
        if el.tag == W + "t":
            line.append(el.text or "")
        elif el.tag == W + "p":  # paragraphs nest their runs, so a new <w:p> ends the previous line
            if "".join(line).strip():
                cur.append("".join(line))
            line = []
        elif el.tag == W + "lastRenderedPageBreak" or el.get(W + "type") == "page":
            if "".join(line).strip():
                cur.append("".join(line))
            line = []
            if cur:
                pages.append("\n".join(cur))
                cur = []
    if "".join(line).strip():
        cur.append("".join(line))
    # Table cells are <w:p> inside the body too, so they are already read in place above.
    if cur or not pages:
        pages.append("\n".join(cur))
    if not any(t.strip() for t in pages):
        raise Rejected("EMPTY_DOCUMENT")
    return pages


_AR = re.compile(r"[؀-ۿ]")
_FR = {"le", "la", "les", "des", "est", "une", "et", "du", "que", "pour", "dans"}
_EN = {"the", "is", "and", "of", "to", "in", "that", "for", "with", "are", "this"}


def detect_language(text: str) -> str | None:
    # shortcut: script + stopword heuristic for fr/en/ar only; swap for a real detector if more languages arrive
    sample = text[:20000]
    letters = sum(c.isalpha() for c in sample) or 1
    if len(_AR.findall(sample)) / letters > 0.3:
        return "ar"
    words = re.findall(r"[a-zà-ÿ]+", sample.lower())
    fr, en = sum(w in _FR for w in words), sum(w in _EN for w in words)
    if fr == en == 0:
        return None
    return "fr" if fr >= en else "en"
