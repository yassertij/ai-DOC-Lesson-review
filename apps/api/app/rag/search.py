"""Hybrid search (spec §4.4): BM25 + cosine similarity, fused by Reciprocal Rank Fusion, restricted
to the user's own indexed documents, then filtered by a relevance threshold."""
import math
import uuid
from array import array
from collections import Counter
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import gateway
from app.core.config import settings
from app.models import Document, DocumentChunk, EmbeddingModel
from app.rag.text import terms


def pack(vec: list[float]) -> bytes:
    return array("f", vec).tobytes()


def unit(vec) -> list[float]:
    n = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / n for x in vec]

RRF_K = 60


@dataclass
class Hit:
    chunk: DocumentChunk
    document: Document
    score: float  # RRF
    coverage: float  # share of query terms found in the chunk
    similarity: float | None


def candidates(db: Session, user_id: uuid.UUID, doc_ids: list[uuid.UUID] | None):
    q = (select(DocumentChunk, Document)
         .join(Document, Document.id == DocumentChunk.document_id)
         .where(DocumentChunk.user_id == user_id, Document.user_id == user_id,
                Document.status == "indexed",
                DocumentChunk.version_id == Document.current_version_id))
    if doc_ids is not None:
        q = q.where(Document.id.in_(doc_ids))
    # shortcut: scores every chunk of the selected documents in Python; move to pgvector + tsvector
    # queries in Postgres when a user's library makes this slow.
    return db.execute(q).all()


def bm25(query: list[str], docs: list[list[str]], k1=1.5, b=0.75) -> list[float]:
    n = len(docs)
    avg = sum(map(len, docs)) / n if n else 0
    df = Counter(t for d in docs for t in set(d))
    out = []
    for d in docs:
        tf, s = Counter(d), 0.0
        for t in set(query):
            if tf[t]:
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                s += idf * tf[t] * (k1 + 1) / (tf[t] + k1 * (1 - b + b * len(d) / (avg or 1)))
        out.append(s)
    return out


def query_vector(db: Session, user_id: uuid.UUID, query: str) -> tuple[list[float], uuid.UUID] | None:
    route = gateway.embedding_route(db, user_id)
    if not route:
        return None
    provider, model = route
    em = db.scalar(select(EmbeddingModel).where(EmbeddingModel.provider == provider,
                                                EmbeddingModel.model_name == model))
    if not em:  # nothing indexed with this model yet
        return None
    # The question is the user's own text, not document content: no consent needed.
    vec = gateway.embed(db, user_id, [query], contains_document=False).vectors[0]
    return unit(vec), em.id


def search(db: Session, user_id: uuid.UUID, query: str, doc_ids: list[uuid.UUID] | None = None,
           limit: int | None = None, per_document: bool = False) -> list[Hit]:
    rows = candidates(db, user_id, doc_ids)
    q = terms(query)
    if not rows or not q:
        return []
    toks = [terms(c.content) for c, _ in rows]
    lex = bm25(q, toks)
    qset = set(q)
    cov = [len(qset & set(t)) / len(qset) for t in toks]

    sims: list[float | None] = [None] * len(rows)
    qv = query_vector(db, user_id, query)
    if qv is not None:
        v, model_id = qv
        for i, (c, _) in enumerate(rows):
            if c.embedding is not None and c.embedding_model_id == model_id:
                e = array("f")
                e.frombytes(c.embedding)
                if len(e) == len(v):
                    sims[i] = sum(a * b for a, b in zip(unit(e), v))

    rrf = [0.0] * len(rows)
    for scores in (lex, [s if s is not None else -1 for s in sims]):
        order = sorted(range(len(rows)), key=lambda i: scores[i], reverse=True)
        for rank, i in enumerate(order):
            if scores[i] > 0:
                rrf[i] += 1 / (RRF_K + rank + 1)

    relevant = [i for i in range(len(rows))
                if cov[i] >= settings.rag_min_coverage
                or (sims[i] is not None and sims[i] >= settings.rag_min_similarity)]
    relevant.sort(key=lambda i: rrf[i], reverse=True)
    hits = [Hit(rows[i][0], rows[i][1], rrf[i], cov[i], sims[i]) for i in relevant]
    k = limit or settings.rag_top_k
    if per_document and doc_ids:  # comparison: balanced share per document
        share = max(1, k // len(doc_ids))
        by: dict[uuid.UUID, list[Hit]] = {}
        for h in hits:
            by.setdefault(h.document.id, []).append(h)
        return [h for d in doc_ids for h in by.get(d, [])[:share]]
    return hits[:k]
