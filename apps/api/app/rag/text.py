"""Chunking and token normalisation for fr/en/ar (spec §4.3 step 7, §4.4)."""
import math
import re
import unicodedata
from dataclasses import dataclass

MAX_TOKENS = 800
OVERLAP = 0.10
TOKENS_PER_WORD = 1.3  # shortcut: word-count estimate, no tokenizer dependency; fine for 300-800 bounds

_HEADING = re.compile(
    r"^((\d+(\.\d+)*|[IVXLC]+)[.)]?\s+\S|(chapitre|chapter|section|partie|part|annexe|appendix)\b"
    r"|(الفصل|الباب|القسم|المبحث))", re.I)
_AR_MAP = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ة": "ه", "ى": "ي", "ـ": None})
_WORD = re.compile(r"\w+")
STOP = set("""
le la les un une des de du d l et ou en au aux a à est sont dans pour par sur avec que qui quoi
ce cet cette ces se sa son ses leur leurs il elle ils elles on nous vous je tu ne pas plus comme
the a an of and or in on at to for by with is are was were be been it its this that these those
what which who how why when where do does did can could should would will from as into about
في من على إلى الى عن مع هذا هذه ذلك التي الذي ما هل كيف لماذا او أو و ثم كان كانت هو هي
""".split())


def normalise(text: str) -> str:
    # NFKD + dropping combining marks removes French accents and Arabic tashkeel alike.
    t = "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))
    return t.translate(_AR_MAP)


def terms(text: str) -> list[str]:
    return [w for w in _WORD.findall(normalise(text)) if len(w) > 1 and w not in STOP]


def tokens(words: int) -> int:
    return math.ceil(words * TOKENS_PER_WORD)


def is_heading(line: str) -> bool:
    s = line.strip()
    if not s or len(s) > 120 or s.endswith((".", ",", ";")):
        return False
    letters = [c for c in s if c.isalpha()]
    return bool(_HEADING.match(s)) or (len(letters) >= 4 and all(c.isupper() for c in letters))


@dataclass
class Chunk:
    page: int
    section: str | None
    text: str


def chunk_pages(pages: list[str]) -> list[Chunk]:
    """Chunks never cross a page (exact page citations) or a heading; long runs split at
    MAX_TOKENS with 10 % overlap. Short pages give chunks under 300 tokens by design."""
    max_words = int(MAX_TOKENS / TOKENS_PER_WORD)
    keep = int(max_words * OVERLAP)
    out: list[Chunk] = []
    section = None
    for pno, page in enumerate(pages, 1):
        cur: list[str] = []

        def flush():
            if cur:
                out.append(Chunk(pno, section, " ".join(cur)))
            cur.clear()

        for line in page.splitlines():
            if is_heading(line):
                flush()
                section = line.strip()[:300]
            cur.extend(line.split())
            while len(cur) > max_words:
                out.append(Chunk(pno, section, " ".join(cur[:max_words])))
                del cur[:max_words - keep]
        flush()
    return out
