from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db import get_db
from app.models import User, UserSession
from app.services import auth

COOKIE = "docuai_session"


def set_session_cookie(resp: Response, raw: str) -> None:
    resp.set_cookie(COOKIE, raw, httponly=True, secure=not settings.is_dev, samesite="lax",
                    max_age=settings.session_absolute_days * 86400, path="/")


@dataclass
class Current:
    user: User
    session: UserSession


def current(request: Request, response: Response, db: Session = Depends(get_db)) -> Current:
    raw = request.cookies.get(COOKIE)
    if not raw:
        raise HTTPException(401, "Not authenticated")
    try:
        user, s, rotated = auth.authenticate(db, raw)
    except auth.AuthError as e:
        raise HTTPException(e.status, e.detail)
    if rotated:
        set_session_cookie(response, rotated)
    return Current(user, s)


def verified(c: Current = Depends(current)) -> Current:
    """Gate for AI features: email must be verified (spec §4.1)."""
    if not c.user.email_verified_at:
        raise HTTPException(403, "Email not verified")
    return c


def admin(c: Current = Depends(current)) -> Current:
    if c.user.role != "admin":
        raise HTTPException(403, "Forbidden")
    return c
