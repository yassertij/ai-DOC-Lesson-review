"""Admin sees account metadata only, never user content (spec §3.3)."""
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Current, admin
from app.db import get_db
from app.models import User, aware, now

router = APIRouter(prefix="/admin", tags=["admin"])


class UserRow(BaseModel):
    id: uuid.UUID
    email: str
    role: str
    email_verified: bool
    locked: bool
    created_at: datetime


@router.get("/users", response_model=list[UserRow])
def users(_: Current = Depends(admin), db: Session = Depends(get_db)):
    rows = db.scalars(select(User).where(User.deleted_at.is_(None)).order_by(User.created_at))
    t = now()
    return [UserRow(id=u.id, email=u.email, role=u.role, email_verified=bool(u.email_verified_at),
                    locked=bool(u.locked_until and aware(u.locked_until) > t),
                    created_at=u.created_at) for u in rows]
