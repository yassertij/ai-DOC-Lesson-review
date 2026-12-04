"""AI provider routes (spec §8.4). Keys go in, never come out: responses show the last 4 characters."""
import uuid
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import Integer, cast, func, select
from sqlalchemy.orm import Session

from app.ai import gateway
from app.ai.providers import REGISTRY
from app.ai.providers.base import ProviderError
from app.api.deps import Current, current
from app.api.documents import schedule
from app.db import get_db
from app.models import PROCESSING, TASKS, AIProvider, AITaskRoute, AIUsageLog, Document, now
from app.security.crypto import encrypt_secret

router = APIRouter(prefix="/ai", tags=["ai"])
ProviderName = Literal["openai", "anthropic", "google", "mistral", "groq", "ollama"]
Task = Literal[TASKS]  # type: ignore[valid-type]


class ProviderIn(BaseModel):
    provider: ProviderName
    api_key: str | None = Field(None, min_length=8, max_length=512)
    default_model: str | None = Field(None, max_length=128)


class ProviderPatch(BaseModel):
    api_key: str | None = Field(None, min_length=8, max_length=512)
    default_model: str | None = Field(None, max_length=128)
    is_active: bool | None = None
    consent: bool | None = None  # document content may be sent to this provider


class ProviderOut(BaseModel):
    id: uuid.UUID
    provider: str
    key_hint: str | None
    default_model: str | None
    is_active: bool
    consented: bool
    created_at: datetime


class RouteIn(BaseModel):
    provider_id: uuid.UUID
    model: str = Field(min_length=1, max_length=128)
    confirm_reindex: bool = False  # embedding changes re-send every document (spec §6.2)


def out(p: AIProvider) -> ProviderOut:
    return ProviderOut(id=p.id, provider=p.provider, key_hint=p.key_last4 and f"••••{p.key_last4}",
                       default_model=p.default_model, is_active=p.is_active,
                       consented=p.consented_at is not None, created_at=p.created_at)


def own(db: Session, user_id: uuid.UUID, pid: uuid.UUID) -> AIProvider:
    p = db.get(AIProvider, pid)
    if not p or p.user_id != user_id:
        raise HTTPException(404, "Not found")
    return p


def check_key(name: str, key: str | None) -> None:
    """Test the key against the provider before storing it."""
    if not gateway.available(name):
        raise HTTPException(422, "UNAVAILABLE")
    if gateway.needs_key(name) and not key:
        raise HTTPException(422, "KEY_REQUIRED")
    res = gateway.call_with_key(name, key, lambda a: a.validate_key())
    if not res.ok:
        raise HTTPException(422, res.error)


def set_key(p: AIProvider, key: str | None) -> None:
    key = key.strip() if key else None
    if key:
        p.encrypted_api_key, p.key_nonce, p.key_version = encrypt_secret(key, gateway.aad(p))
    p.key_last4 = key[-4:] if key else None


@router.get("/providers")
def providers(c: Current = Depends(current), db: Session = Depends(get_db)):
    rows = db.scalars(select(AIProvider).where(AIProvider.user_id == c.user.id)
                      .order_by(AIProvider.created_at))
    return {"available": [{"name": n, "needs_key": a.needs_key, "capabilities": vars(a.capabilities)}
                          for n, a in REGISTRY.items() if gateway.available(n)],
            "configured": [out(p) for p in rows]}


@router.post("/providers", status_code=201, response_model=ProviderOut)
def add_provider(body: ProviderIn, c: Current = Depends(current), db: Session = Depends(get_db)):
    if db.scalar(select(AIProvider.id).where(AIProvider.user_id == c.user.id,
                                             AIProvider.provider == body.provider)):
        raise HTTPException(409, "Provider already configured; replace its key instead")
    check_key(body.provider, body.api_key)
    p = AIProvider(id=uuid.uuid4(), user_id=c.user.id, provider=body.provider,
                   default_model=body.default_model)
    set_key(p, body.api_key if gateway.needs_key(body.provider) else None)
    db.add(p)
    db.commit()
    return out(p)


@router.post("/providers/{provider_id}/test")
def test_provider(provider_id: uuid.UUID, c: Current = Depends(current), db: Session = Depends(get_db)):
    p = own(db, c.user.id, provider_id)
    try:
        res = gateway.call(p, lambda a: a.validate_key())
    except ProviderError as e:
        return {"ok": False, "error": e.code, "models": []}
    return {"ok": res.ok, "error": res.error, "models": res.models}


@router.patch("/providers/{provider_id}", response_model=ProviderOut)
def patch_provider(provider_id: uuid.UUID, body: ProviderPatch, c: Current = Depends(current),
                   db: Session = Depends(get_db)):
    p = own(db, c.user.id, provider_id)
    if body.api_key:
        check_key(p.provider, body.api_key)
        set_key(p, body.api_key)
    if body.default_model is not None:
        p.default_model = body.default_model or None
    if body.is_active is not None:
        p.is_active = body.is_active
    if body.consent is not None:
        p.consented_at = now() if body.consent else None
    db.commit()
    return out(p)


@router.delete("/providers/{provider_id}", status_code=204)
def delete_provider(provider_id: uuid.UUID, c: Current = Depends(current), db: Session = Depends(get_db)):
    db.delete(own(db, c.user.id, provider_id))  # its task routes cascade
    db.commit()


@router.get("/models")
def models(provider_id: uuid.UUID, c: Current = Depends(current), db: Session = Depends(get_db)):
    p = own(db, c.user.id, provider_id)
    try:
        return {"models": gateway.call(p, lambda a: a.models())}
    except ProviderError as e:
        raise HTTPException(502, e.code)


@router.get("/routes")
def routes(c: Current = Depends(current), db: Session = Depends(get_db)):
    have = {r.task_type: r for r in db.scalars(select(AITaskRoute).where(AITaskRoute.user_id == c.user.id))}
    return [{"task_type": t, "provider_id": have[t].provider_id if t in have else None,
             "model": have[t].model if t in have else None} for t in TASKS]


@router.put("/routes/{task_type}")
def set_route(task_type: Task, body: RouteIn, bg: BackgroundTasks, c: Current = Depends(current),
              db: Session = Depends(get_db)):
    p = own(db, c.user.id, body.provider_id)
    if task_type == "embedding" and not gateway.capabilities(p.provider).embeddings:
        raise HTTPException(422, "NO_EMBEDDINGS")
    r = db.scalar(select(AITaskRoute).where(AITaskRoute.user_id == c.user.id,
                                            AITaskRoute.task_type == task_type))
    reindex: list[Document] = []
    if task_type == "embedding" and (not r or (r.provider_id, r.model) != (p.id, body.model)):
        # One embedding model per document: a new model means re-embedding the whole library.
        reindex = list(db.scalars(select(Document).where(
            Document.user_id == c.user.id, Document.status.not_in(PROCESSING),
            Document.current_version_id.is_not(None))))
        if reindex and not body.confirm_reindex:
            raise HTTPException(409, "REINDEX_REQUIRED")
    if not r:
        r = AITaskRoute(user_id=c.user.id, task_type=task_type)
        db.add(r)
    r.provider_id, r.model = p.id, body.model
    for d in reindex:
        d.status, d.error_code = "uploaded", None
    db.commit()
    for d in reindex:
        schedule(bg, d)
    return {"task_type": task_type, "provider_id": p.id, "model": r.model, "reindexing": len(reindex)}


@router.get("/usage")
def usage(days: int = Query(30, ge=1, le=365), c: Current = Depends(current),
          db: Session = Depends(get_db)):
    L = AIUsageLog
    rows = db.execute(
        select(L.provider, L.model, L.task_type, func.count(), func.sum(L.input_tokens),
               func.sum(L.output_tokens), func.sum(L.estimated_cost),
               func.count(L.estimated_cost), func.sum(cast(L.status != "ok", Integer)))
        .where(L.user_id == c.user.id, L.created_at >= now() - timedelta(days=days))
        .group_by(L.provider, L.model, L.task_type)).all()
    return {"pricing_version": gateway.prices()["version"], "indicative": True, "items": [
        {"provider": p, "model": m, "task_type": t, "calls": n, "input_tokens": i or 0,
         "output_tokens": o or 0, "errors": e or 0,
         # Unknown price for any call -> no total rather than an understated one.
         "estimated_cost": round(cost or 0, 6) if priced == n else None}
        for p, m, t, n, i, o, cost, priced, e in rows]}
