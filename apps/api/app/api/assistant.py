"""Knowledge assistant routes (spec §8.3)."""
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import gateway
from app.ai.providers.base import ProviderError
from app.api.deps import Current, current
from app.db import get_db
from app.models import ChatMessage, Conversation, Document, MessageSource
from app.rag import assistant
from app.rag.search import search as hybrid
from app.services import documents as svc

router = APIRouter(tags=["assistant"])


class ChatIn(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    document_ids: list[uuid.UUID] | None = Field(None, max_length=50)
    conversation_id: uuid.UUID | None = None
    mode: Literal["ask", "compare"] = "ask"


class SearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    document_ids: list[uuid.UUID] | None = Field(None, max_length=50)
    limit: int = Field(10, ge=1, le=50)


class SummaryIn(BaseModel):
    section: str | None = Field(None, max_length=300)


def ai_errors(fn, *a, **kw):
    """Gateway failures surface as-is: no fallback (spec §4.10)."""
    try:
        return fn(*a, **kw)
    except gateway.NoRoute as e:
        raise HTTPException(409, f"NO_ROUTE:{e.args[0]}")
    except gateway.ConsentRequired:
        raise HTTPException(409, "CONSENT_REQUIRED")
    except ProviderError as e:
        raise HTTPException(502, e.code)


def check_docs(db: Session, user_id: uuid.UUID, ids: list[uuid.UUID] | None) -> None:
    if ids and not assistant.own_docs(db, user_id, ids):
        raise HTTPException(404, "Not found")


@router.post("/chat")
def chat(body: ChatIn, c: Current = Depends(current), db: Session = Depends(get_db)):
    check_docs(db, c.user.id, body.document_ids)
    if body.mode == "compare" and len(set(body.document_ids or [])) < 2:
        raise HTTPException(422, "Select at least two documents to compare")
    try:
        a = ai_errors(assistant.ask, db, c.user.id, body.question, body.document_ids,
                      body.conversation_id, compare=body.mode == "compare")
    except LookupError:
        raise HTTPException(404, "Not found")
    return vars(a)


@router.post("/documents/search")
def search(body: SearchIn, c: Current = Depends(current), db: Session = Depends(get_db)):
    check_docs(db, c.user.id, body.document_ids)
    hits = ai_errors(hybrid, db, c.user.id, body.query, body.document_ids, body.limit)
    return [{"document_id": h.document.id, "filename": h.document.filename,
             "page": h.chunk.page_number, "section": h.chunk.section_title,
             "snippet": h.chunk.content[:300], "score": round(h.score, 5),
             "similarity": h.similarity} for h in hits]


@router.post("/documents/{doc_id}/summarize")
def summarize(doc_id: uuid.UUID, body: SummaryIn, c: Current = Depends(current),
              db: Session = Depends(get_db)):
    try:
        doc = svc.own_doc(db, c.user.id, doc_id)
    except svc.NotFound:
        raise HTTPException(404, "Not found")
    try:
        return ai_errors(assistant.summarize, db, c.user.id, doc, body.section)
    except LookupError:
        raise HTTPException(409, "NOT_INDEXED")


@router.get("/conversations")
def conversations(c: Current = Depends(current), db: Session = Depends(get_db)):
    rows = db.scalars(select(Conversation).where(Conversation.user_id == c.user.id)
                      .order_by(Conversation.created_at.desc()).limit(100))
    return [{"id": r.id, "title": r.title, "created_at": r.created_at} for r in rows]


def own_conv(db: Session, user_id: uuid.UUID, cid: uuid.UUID) -> Conversation:
    conv = db.get(Conversation, cid)
    if not conv or conv.user_id != user_id:
        raise HTTPException(404, "Not found")
    return conv


@router.get("/conversations/{conversation_id}")
def conversation(conversation_id: uuid.UUID, c: Current = Depends(current),
                 db: Session = Depends(get_db)):
    conv = own_conv(db, c.user.id, conversation_id)
    msgs = list(db.scalars(select(ChatMessage).where(ChatMessage.conversation_id == conv.id)
                           .order_by(ChatMessage.created_at)))
    srcs: dict[uuid.UUID, list] = {}
    for s, d in db.execute(select(MessageSource, Document)
                           .join(Document, Document.id == MessageSource.document_id)
                           .where(MessageSource.message_id.in_([m.id for m in msgs]),
                                  Document.user_id == c.user.id)
                           .order_by(MessageSource.citation)):
        srcs.setdefault(s.message_id, []).append(
            assistant.source_dict(s.citation, d, s.page_number, None, s.quoted_text))
    return {"id": conv.id, "title": conv.title, "created_at": conv.created_at, "messages": [
        {"id": m.id, "role": m.role, "content": "" if m.content == assistant.NO_SOURCE else m.content,
         "no_source": m.content == assistant.NO_SOURCE, "created_at": m.created_at,
         "sources": srcs.get(m.id, [])} for m in msgs]}


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: uuid.UUID, c: Current = Depends(current),
                        db: Session = Depends(get_db)):
    db.delete(own_conv(db, c.user.id, conversation_id))
    db.commit()

