import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.api.deps import COOKIE, Current, current, set_session_cookie
from app.db import get_db
from app.security.ratelimit import auth_rate_limit
from app.services import auth

router = APIRouter(prefix="/auth", tags=["auth"])
limited = [Depends(auth_rate_limit)]
Password = Field(min_length=12, max_length=256)


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Password
    full_name: str | None = Field(None, max_length=200)
    preferred_language: Literal["fr", "ar", "en"] = "fr"


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=256)


class TokenIn(BaseModel):
    token: str = Field(max_length=128)


class EmailIn(BaseModel):
    email: EmailStr


class ResetIn(TokenIn):
    password: str = Password


class MeOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str | None
    role: str
    preferred_language: str
    timezone: str
    email_verified: bool


class SessionOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    last_seen_at: datetime
    current: bool


def _run(fn, *a):
    try:
        return fn(*a)
    except auth.AuthError as e:
        raise HTTPException(e.status, e.detail)


@router.post("/register", status_code=202, dependencies=limited)
def register(body: RegisterIn, db: Session = Depends(get_db)):
    auth.register(db, body.email, body.password, body.full_name, body.preferred_language)
    return {"status": "check_email"}


@router.post("/verify-email", status_code=204, dependencies=limited)
def verify_email(body: TokenIn, db: Session = Depends(get_db)):
    _run(auth.verify_email, db, body.token)


@router.post("/login", status_code=204, dependencies=limited)
def login(body: LoginIn, response: Response, db: Session = Depends(get_db)):
    set_session_cookie(response, _run(auth.login, db, body.email, body.password))


@router.post("/logout", status_code=204)
def logout(response: Response, c: Current = Depends(current), db: Session = Depends(get_db)):
    # Spec §4.1: logout revokes every session of the user.
    auth.revoke_all(db, c.user.id)
    response.delete_cookie(COOKIE, path="/")


@router.post("/logout-all", status_code=204)
def logout_all(response: Response, c: Current = Depends(current), db: Session = Depends(get_db)):
    auth.revoke_all(db, c.user.id)
    response.delete_cookie(COOKIE, path="/")


@router.get("/sessions", response_model=list[SessionOut])
def sessions(c: Current = Depends(current), db: Session = Depends(get_db)):
    return [SessionOut(id=s.id, created_at=s.created_at, last_seen_at=s.last_seen_at,
                       current=s.id == c.session.id) for s in auth.active_sessions(db, c.user.id)]


@router.delete("/sessions/{session_id}", status_code=204)
def revoke(session_id: uuid.UUID, c: Current = Depends(current), db: Session = Depends(get_db)):
    _run(auth.revoke_session, db, c.user.id, session_id)


@router.post("/forgot-password", status_code=202, dependencies=limited)
def forgot(body: EmailIn, db: Session = Depends(get_db)):
    auth.forgot_password(db, body.email)
    return {"status": "check_email"}


@router.post("/reset-password", status_code=204, dependencies=limited)
def reset(body: ResetIn, db: Session = Depends(get_db)):
    _run(auth.reset_password, db, body.token, body.password)


@router.get("/me", response_model=MeOut)
def me(c: Current = Depends(current)):
    u = c.user
    return MeOut(id=u.id, email=u.email, full_name=u.full_name, role=u.role,
                 preferred_language=u.preferred_language, timezone=u.timezone,
                 email_verified=u.email_verified_at is not None)
