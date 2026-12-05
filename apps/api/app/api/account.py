"""Account and data routes (spec §8.9)."""
import uuid
from datetime import timedelta
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import COOKIE, Current, current
from app.db import get_db
from app.models import Export, aware, now
from app.security.tokens import verify_password
from app.services import account, storage

router = APIRouter(prefix="/account", tags=["account"])
EXPORT_COOLDOWN = timedelta(minutes=10)


class AccountPatch(BaseModel):
    full_name: str | None = Field(None, max_length=200)
    preferred_language: Literal["fr", "ar", "en"] | None = None
    timezone: str | None = Field(None, max_length=64)

    @field_validator("timezone")
    @classmethod
    def tz(cls, v):
        if v is not None:
            try:
                ZoneInfo(v)
            except (ZoneInfoNotFoundError, ValueError):
                raise ValueError("unknown time zone")
        return v


class DeleteIn(BaseModel):
    password: str = Field(min_length=1, max_length=200)


def export_out(e: Export) -> dict:
    return {"id": e.id, "status": e.status, "file_size": e.file_size, "expires_at": aware(e.expires_at),
            "created_at": aware(e.created_at)}


@router.patch("")
def patch_account(body: AccountPatch, c: Current = Depends(current), db: Session = Depends(get_db)):
    for k, v in body.model_dump(exclude_unset=True).items():
        if v is not None or k == "full_name":
            setattr(c.user, k, v)
    db.commit()
    u = c.user
    return {"full_name": u.full_name, "preferred_language": u.preferred_language, "timezone": u.timezone}


@router.post("/exports", status_code=201)
def create_export(c: Current = Depends(current), db: Session = Depends(get_db)):
    last = db.scalar(select(Export).where(Export.user_id == c.user.id).order_by(Export.created_at.desc()))
    if last and aware(last.created_at) + EXPORT_COOLDOWN > now():
        raise HTTPException(429, "EXPORT_TOO_SOON")
    return export_out(account.create_export(db, c.user))


@router.get("/exports")
def list_exports(c: Current = Depends(current), db: Session = Depends(get_db)):
    rows = db.scalars(select(Export).where(Export.user_id == c.user.id).order_by(Export.created_at.desc()).limit(20))
    return [export_out(e) for e in rows]


@router.get("/exports/{export_id}")
def download_export(export_id: uuid.UUID, c: Current = Depends(current), db: Session = Depends(get_db)):
    e = db.get(Export, export_id)
    if not e or e.user_id != c.user.id:
        raise HTTPException(404, "Not found")
    if e.status != "ready" or aware(e.expires_at) <= now():
        raise HTTPException(410, "EXPORT_EXPIRED")
    return Response(storage.get(e.file_key, e.key_ref), media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="docuai-export-{e.created_at:%Y%m%d}.zip"',
        "Cache-Control": "no-store"})


@router.delete("", status_code=202)
def delete_account(body: DeleteIn, response: Response, c: Current = Depends(current),
                   db: Session = Depends(get_db)):
    if not verify_password(c.user.password_hash, body.password):
        raise HTTPException(403, "WRONG_PASSWORD")
    account.request_deletion(db, c.user)
    response.delete_cookie(COOKIE, path="/")
    return {"deleted_after_days": account.GRACE.days}
