"""Processing of one document version (spec §4.3). Idempotent: re-running replaces pages."""
import logging
import uuid

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.document_engine.extract import detect_language, extract_docx, extract_pdf
from app.document_engine.sniff import Rejected
from app.models import Document, DocumentPage, DocumentVersion
from app.services import storage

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
            # Phase 2 stops here; chunking/embedding/indexing arrive with Phase 4.
            _set(db, doc, "extracted")
        except Rejected as e:
            db.rollback()
            _set(db, doc, "failed", e.code)
        except Exception:
            db.rollback()
            log.exception("processing failed for document %s", document_id)  # ids only, no content
            _set(db, doc, "failed", "INTERNAL_ERROR")


def pending(db: Session, limit: int = 10) -> list[uuid.UUID]:
    q = select(Document.id).where(Document.status == "uploaded").order_by(Document.created_at)
    return list(db.scalars(q.limit(limit)))
