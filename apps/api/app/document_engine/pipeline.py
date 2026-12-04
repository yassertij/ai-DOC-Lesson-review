"""Processing of one document version (spec §4.3). Idempotent: re-running replaces pages."""
import logging
import uuid

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.document_engine.extract import detect_language, extract_docx, extract_pdf
from app.document_engine.sniff import Rejected
from app.ai import gateway
from app.ai.providers.base import ProviderError
from app.models import Document, DocumentChunk, DocumentPage, DocumentVersion, EmbeddingModel
from app.rag.search import pack
from app.rag.text import chunk_pages
from app.services import storage

EMBED_BATCH = 64

log = logging.getLogger("docuai.pipeline")


def _set(db: Session, doc: Document, status: str, error: str | None = None) -> None:
    doc.status, doc.error_code = status, error
    db.commit()


def process(document_id: uuid.UUID) -> None:
    with SessionLocal() as db:
        # Atomic claim: only one worker moves a document out of 'uploaded'.
        claimed = db.execute(update(Document).where(
            Document.id == document_id, Document.status == "uploaded").values(status="scanning"))
        db.commit()
        if claimed.rowcount != 1:
            return
        doc = db.get(Document, document_id)
        v = db.get(DocumentVersion, doc.current_version_id)
        try:
            data = storage.get(v.storage_key, v.encryption_key_ref)
            _set(db, doc, "extracting")
            pages = extract_pdf(data) if doc.file_type == "pdf" else extract_docx(data)
            db.execute(delete(DocumentPage).where(DocumentPage.version_id == v.id))
            db.add_all(DocumentPage(document_id=doc.id, version_id=v.id, page_number=i + 1,
                                    extracted_text=t) for i, t in enumerate(pages))
            doc.page_count = len(pages)
            doc.language = detect_language("\n".join(pages))
            _set(db, doc, "chunking")
            chunks = [DocumentChunk(user_id=doc.user_id, document_id=doc.id, version_id=v.id,
                                    page_number=c.page, section_title=c.section, chunk_index=i,
                                    content=c.text) for i, c in enumerate(chunk_pages(pages))]
            db.execute(delete(DocumentChunk).where(DocumentChunk.version_id == v.id))
            db.add_all(chunks)
            db.commit()
            _embed(db, doc, chunks)
            # Search is computed at query time (see rag.search), so indexing is just the status flip.
            _set(db, doc, "indexed")
        except Rejected as e:
            db.rollback()
            _set(db, doc, "failed", e.code)
        except gateway.ConsentRequired:
            db.rollback()
            _set(db, doc, "failed", "CONSENT_REQUIRED")
        except ProviderError as e:
            db.rollback()
            _set(db, doc, "failed", e.code)
        except Exception:
            db.rollback()
            log.exception("processing failed for document %s", document_id)  # ids only, no content
            _set(db, doc, "failed", "INTERNAL_ERROR")


def _embed(db: Session, doc: Document, chunks: list[DocumentChunk]) -> None:
    """Embeds with the user's embedding route. No route: lexical search only (spec §6.2 BYOK)."""
    route = gateway.embedding_route(db, doc.user_id)
    if not route or not chunks:
        return
    _set(db, doc, "embedding")
    vectors = []
    for i in range(0, len(chunks), EMBED_BATCH):
        vectors += gateway.embed(db, doc.user_id, [c.content for c in chunks[i:i + EMBED_BATCH]]).vectors
    provider, model = route
    em = db.scalar(select(EmbeddingModel).where(EmbeddingModel.provider == provider,
                                                EmbeddingModel.model_name == model))
    if not em:
        em = EmbeddingModel(provider=provider, model_name=model, dimension=len(vectors[0]))
        db.add(em)
        db.flush()
    for c, vec in zip(chunks, vectors):
        c.embedding, c.embedding_model_id = pack(vec), em.id
    db.commit()


def pending(db: Session, limit: int = 10) -> list[uuid.UUID]:
    q = select(Document.id).where(Document.status == "uploaded").order_by(Document.created_at)
    return list(db.scalars(q.limit(limit)))
