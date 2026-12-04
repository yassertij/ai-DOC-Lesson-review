import uuid
from datetime import datetime
from typing import Literal
from urllib.parse import quote

from fastapi import (APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query,
                     Response, UploadFile)
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import Current, current
from app.core.config import settings
from app.db import get_db
from app.document_engine import pipeline
from app.models import Document, DocumentVersion, Folder
from app.security.crypto import sign, unsign
from app.services import documents as svc
from app.services import storage

router = APIRouter(tags=["documents"])
MIME = {"pdf": "application/pdf",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


class DocOut(BaseModel):
    id: uuid.UUID
    filename: str
    file_type: str
    file_size: int
    status: str
    error_code: str | None
    language: str | None
    page_count: int | None
    folder_id: uuid.UUID | None
    current_version_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class DocPage(BaseModel):
    items: list[DocOut]
    next_cursor: datetime | None


class PatchIn(BaseModel):
    filename: str | None = Field(None, min_length=1, max_length=255)
    folder_id: uuid.UUID | None = None
    move_to_root: bool = False


class PageOut(BaseModel):
    page_number: int
    text: str


class VersionOut(BaseModel):
    id: uuid.UUID
    version_number: int
    file_size: int
    checksum: str
    created_at: datetime

    model_config = {"from_attributes": True}


class FolderIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    parent_id: uuid.UUID | None = None


class FolderOut(BaseModel):
    id: uuid.UUID
    name: str
    parent_id: uuid.UUID | None

    model_config = {"from_attributes": True}


async def read_limited(f: UploadFile) -> bytes:
    limit = settings.max_file_mb * 1024 * 1024
    data = await f.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"File larger than {settings.max_file_mb} MB")
    return data


def schedule(bg: BackgroundTasks, doc: Document) -> None:
    if settings.worker_mode == "inline" and doc.status == "uploaded":
        bg.add_task(pipeline.process, doc.id)


def guard(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except svc.NotFound:
        raise HTTPException(404, "Not found")
    except svc.Busy:
        raise HTTPException(429, f"At most {settings.max_in_flight_per_user} documents in processing")
    except svc.Rejected as e:
        raise HTTPException(422, e.code)


# ---------- documents ----------

@router.post("/documents", status_code=201, response_model=DocOut)
async def upload(bg: BackgroundTasks, file: UploadFile = File(...),
                 folder_id: uuid.UUID | None = Form(None), c: Current = Depends(current),
                 db: Session = Depends(get_db)):
    data = await read_limited(file)
    doc = guard(svc.create, db, c.user.id, file.filename or "document", data, folder_id)
    schedule(bg, doc)
    return doc


@router.get("/documents", response_model=DocPage)
def list_docs(type: Literal["pdf", "docx"] | None = None, folder_id: uuid.UUID | None = None,
              created_after: datetime | None = None, created_before: datetime | None = None,
              cursor: datetime | None = None, limit: int = Query(50, ge=1, le=100),
              c: Current = Depends(current), db: Session = Depends(get_db)):
    items = svc.listing(db, c.user.id, file_type=type, folder_id=folder_id, after=created_after,
                        before=created_before, cursor=cursor, limit=limit)
    # shortcut: created_at cursor can skip rows sharing the exact same timestamp; add id tiebreak if it matters
    return DocPage(items=items, next_cursor=items[-1].created_at if len(items) == limit else None)


@router.get("/documents/{doc_id}", response_model=DocOut)
def get_doc(doc_id: uuid.UUID, c: Current = Depends(current), db: Session = Depends(get_db)):
    return guard(svc.own_doc, db, c.user.id, doc_id)


@router.patch("/documents/{doc_id}", response_model=DocOut)
def patch_doc(doc_id: uuid.UUID, body: PatchIn, c: Current = Depends(current),
              db: Session = Depends(get_db)):
    doc = guard(svc.own_doc, db, c.user.id, doc_id)
    if body.filename:
        doc.filename = svc.clean_name(body.filename) or doc.filename
    if body.folder_id:
        guard(svc.own_folder, db, c.user.id, body.folder_id)
        doc.folder_id = body.folder_id
    elif body.move_to_root:
        doc.folder_id = None
    db.commit()
    return doc


@router.post("/documents/{doc_id}/versions", status_code=201, response_model=DocOut)
async def add_version(doc_id: uuid.UUID, bg: BackgroundTasks, file: UploadFile = File(...),
                      c: Current = Depends(current), db: Session = Depends(get_db)):
    data = await read_limited(file)
    doc = guard(svc.add_version, db, c.user.id, doc_id, file.filename or "", data)
    schedule(bg, doc)
    return doc


@router.get("/documents/{doc_id}/versions", response_model=list[VersionOut])
def list_versions(doc_id: uuid.UUID, c: Current = Depends(current), db: Session = Depends(get_db)):
    return guard(svc.versions, db, c.user.id, doc_id)


@router.delete("/documents/{doc_id}", status_code=204)
def delete_doc(doc_id: uuid.UUID, c: Current = Depends(current), db: Session = Depends(get_db)):
    guard(svc.remove, db, c.user.id, doc_id)


@router.post("/documents/{doc_id}/process", response_model=DocOut)
def process(doc_id: uuid.UUID, bg: BackgroundTasks, c: Current = Depends(current),
            db: Session = Depends(get_db)):
    doc = guard(svc.requeue, db, c.user.id, doc_id)
    schedule(bg, doc)
    return doc


@router.get("/documents/{doc_id}/status")
def status(doc_id: uuid.UUID, c: Current = Depends(current), db: Session = Depends(get_db)):
    doc = guard(svc.own_doc, db, c.user.id, doc_id)
    return {"status": doc.status, "error_code": doc.error_code, "page_count": doc.page_count}


@router.get("/documents/{doc_id}/pages", response_model=list[PageOut])
def pages(doc_id: uuid.UUID, version_id: uuid.UUID | None = None, c: Current = Depends(current),
          db: Session = Depends(get_db)):
    rows = guard(svc.pages, db, c.user.id, doc_id, version_id)
    return [PageOut(page_number=p.page_number, text=p.extracted_text) for p in rows]


@router.get("/documents/{doc_id}/download")
def download_url(doc_id: uuid.UUID, version_id: uuid.UUID | None = None,
                 c: Current = Depends(current), db: Session = Depends(get_db)):
    doc = guard(svc.own_doc, db, c.user.id, doc_id)
    vid = version_id or doc.current_version_id
    if not db.scalar(select(DocumentVersion.id).where(DocumentVersion.id == vid,
                                                      DocumentVersion.document_id == doc.id)):
        raise HTTPException(404, "Not found")
    token = sign(f"{vid}:{c.user.id}", settings.download_url_seconds)
    return {"url": f"/api/v1/files/{token}", "expires_in": settings.download_url_seconds}


@router.get("/files/{token}")
def file(token: str, db: Session = Depends(get_db)):
    payload = unsign(token)
    if not payload:
        raise HTTPException(403, "Invalid or expired link")
    vid, uid = (uuid.UUID(x) for x in payload.split(":"))
    row = db.execute(select(DocumentVersion, Document).join(
        Document, Document.id == DocumentVersion.document_id).where(
        DocumentVersion.id == vid, Document.user_id == uid)).first()
    if not row:
        raise HTTPException(404, "Not found")
    v, doc = row
    data = storage.get(v.storage_key, v.encryption_key_ref)
    return Response(data, media_type=MIME.get(doc.file_type, "application/octet-stream"),
                    headers={"Content-Disposition":
                             f"attachment; filename*=UTF-8''{quote(doc.filename)}",
                             "Cache-Control": "private, no-store"})


# ---------- folders ----------

@router.get("/folders", response_model=list[FolderOut])
def folders(c: Current = Depends(current), db: Session = Depends(get_db)):
    return list(db.scalars(select(Folder).where(Folder.user_id == c.user.id).order_by(Folder.name)))


def name_taken(db: Session, user_id: uuid.UUID, parent_id: uuid.UUID | None, name: str,
               exclude: uuid.UUID | None = None) -> bool:
    # The unique constraint cannot catch root folders: SQL treats each NULL parent_id as distinct.
    q = select(Folder.id).where(Folder.user_id == user_id, Folder.name == name,
                                Folder.parent_id.is_(None) if parent_id is None
                                else Folder.parent_id == parent_id)
    if exclude:
        q = q.where(Folder.id != exclude)
    return db.scalar(q) is not None


@router.post("/folders", status_code=201, response_model=FolderOut)
def create_folder(body: FolderIn, c: Current = Depends(current), db: Session = Depends(get_db)):
    guard(svc.own_folder, db, c.user.id, body.parent_id)
    if name_taken(db, c.user.id, body.parent_id, body.name):
        raise HTTPException(409, "A folder with this name already exists")
    f = Folder(user_id=c.user.id, parent_id=body.parent_id, name=body.name)
    db.add(f)
    try:
        db.commit()
    except IntegrityError:
        raise HTTPException(409, "A folder with this name already exists")
    return f


@router.patch("/folders/{folder_id}", response_model=FolderOut)
def rename_folder(folder_id: uuid.UUID, body: FolderIn, c: Current = Depends(current),
                  db: Session = Depends(get_db)):
    f = guard(svc.own_folder, db, c.user.id, folder_id)
    if name_taken(db, c.user.id, f.parent_id, body.name, exclude=f.id):
        raise HTTPException(409, "A folder with this name already exists")
    f.name = body.name
    try:
        db.commit()
    except IntegrityError:
        raise HTTPException(409, "A folder with this name already exists")
    return f


@router.delete("/folders/{folder_id}", status_code=204)
def delete_folder(folder_id: uuid.UUID, c: Current = Depends(current),
                  db: Session = Depends(get_db)):
    # Documents inside are kept and move to the root (folder_id ON DELETE SET NULL).
    f = guard(svc.own_folder, db, c.user.id, folder_id)
    db.delete(f)
    db.commit()
