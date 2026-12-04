"""Document rules (spec §4.2). Every query filters by user_id: a foreign id behaves like a missing one."""
import hashlib
import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings as S
from app.document_engine.sniff import Rejected, sniff
from app.models import PROCESSING, Document, DocumentPage, DocumentVersion, Folder
from app.services import storage


class NotFound(Exception):
    pass


class Busy(Exception):
    pass


def own_doc(db: Session, user_id: uuid.UUID, doc_id: uuid.UUID) -> Document:
    d = db.scalar(select(Document).where(Document.id == doc_id, Document.user_id == user_id))
    if not d:
        raise NotFound
    return d


def own_folder(db: Session, user_id: uuid.UUID, folder_id: uuid.UUID | None) -> Folder | None:
    if folder_id is None:
        return None
    f = db.scalar(select(Folder).where(Folder.id == folder_id, Folder.user_id == user_id))
    if not f:
        raise NotFound
    return f


def _check_capacity(db: Session, user_id: uuid.UUID) -> None:
    n = db.scalar(select(func.count()).select_from(Document).where(
        Document.user_id == user_id, Document.status.in_(PROCESSING)))
    if n >= S.max_in_flight_per_user:
        raise Busy


def _store_version(db: Session, doc: Document, data: bytes, number: int) -> None:
    key, key_ref = storage.put(data)
    v = DocumentVersion(document_id=doc.id, version_number=number, storage_key=key,
                        checksum=hashlib.sha256(data).hexdigest(), encryption_key_ref=key_ref,
                        file_size=len(data))
    db.add(v)
    db.flush()
    doc.current_version_id, doc.file_size = v.id, len(data)
    doc.status, doc.error_code, doc.page_count, doc.language = "uploaded", None, None, None


def create(db: Session, user_id: uuid.UUID, filename: str, data: bytes,
           folder_id: uuid.UUID | None) -> Document:
    own_folder(db, user_id, folder_id)
    _check_capacity(db, user_id)
    kind = sniff(data)  # raises Rejected
    doc = Document(user_id=user_id, folder_id=folder_id, filename=clean_name(filename),
                   file_type=kind, file_size=len(data))
    db.add(doc)
    db.flush()
    _store_version(db, doc, data, 1)
    db.commit()
    return doc


def add_version(db: Session, user_id: uuid.UUID, doc_id: uuid.UUID, filename: str,
                data: bytes) -> Document:
    doc = own_doc(db, user_id, doc_id)
    _check_capacity(db, user_id)
    doc.file_type = sniff(data)
    doc.filename = clean_name(filename) or doc.filename
    last = db.scalar(select(func.max(DocumentVersion.version_number))
                     .where(DocumentVersion.document_id == doc.id))
    # Older versions and their pages stay: existing references remain valid (spec §4.2).
    _store_version(db, doc, data, (last or 0) + 1)
    db.commit()
    return doc


def remove(db: Session, user_id: uuid.UUID, doc_id: uuid.UUID) -> None:
    doc = own_doc(db, user_id, doc_id)
    keys = list(db.scalars(select(DocumentVersion.storage_key)
                           .where(DocumentVersion.document_id == doc.id)))
    doc.current_version_id = None
    db.flush()
    db.delete(doc)
    db.commit()
    for k in keys:  # files go immediately after the rows (spec §11.6)
        storage.delete(k)


def requeue(db: Session, user_id: uuid.UUID, doc_id: uuid.UUID) -> Document:
    doc = own_doc(db, user_id, doc_id)
    if doc.status in PROCESSING:
        return doc
    _check_capacity(db, user_id)
    doc.status, doc.error_code = "uploaded", None
    db.commit()
    return doc


def listing(db: Session, user_id: uuid.UUID, *, file_type: str | None, folder_id: uuid.UUID | None,
            after: datetime | None, before: datetime | None, cursor: datetime | None,
            limit: int) -> list[Document]:
    q = select(Document).where(Document.user_id == user_id)
    if file_type:
        q = q.where(Document.file_type == file_type)
    if folder_id:
        q = q.where(Document.folder_id == folder_id)
    if after:
        q = q.where(Document.created_at >= after)
    if before:
        q = q.where(Document.created_at < before)
    if cursor:
        q = q.where(Document.created_at < cursor)
    return list(db.scalars(q.order_by(Document.created_at.desc()).limit(limit)))


def pages(db: Session, user_id: uuid.UUID, doc_id: uuid.UUID,
          version_id: uuid.UUID | None) -> list[DocumentPage]:
    doc = own_doc(db, user_id, doc_id)
    vid = version_id or doc.current_version_id
    return list(db.scalars(select(DocumentPage).where(
        DocumentPage.document_id == doc.id, DocumentPage.version_id == vid)
        .order_by(DocumentPage.page_number)))


def versions(db: Session, user_id: uuid.UUID, doc_id: uuid.UUID) -> list[DocumentVersion]:
    doc = own_doc(db, user_id, doc_id)
    return list(db.scalars(select(DocumentVersion).where(DocumentVersion.document_id == doc.id)
                           .order_by(DocumentVersion.version_number)))


def clean_name(name: str) -> str:
    # Display name only; storage never uses it. Strip paths and control characters.
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    return "".join(c for c in base if c.isprintable() and c not in '"<>|:*?')[:255]


__all__ = ["Rejected"]
