"""Auth rules from spec §4.1. Routes stay thin; all checks live here."""
import uuid
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import settings as S
from app.models import User, UserSession, VerificationToken, aware, now
from app.security.tokens import (DUMMY_HASH, hash_password, hash_token, new_token,
                                 verify_password)
from app.services import mailer


class AuthError(Exception):
    def __init__(self, status: int, detail: str):
        self.status, self.detail = status, detail


def _issue_token(db: Session, user: User, purpose: str, ttl: timedelta) -> str:
    raw, h = new_token()
    db.add(VerificationToken(user_id=user.id, purpose=purpose, token_hash=h,
                             expires_at=now() + ttl))
    return raw


def _consume_token(db: Session, raw: str, purpose: str) -> User:
    t = db.scalar(select(VerificationToken).where(
        VerificationToken.token_hash == hash_token(raw),
        VerificationToken.purpose == purpose).with_for_update())
    if not t or t.used_at or aware(t.expires_at) < now():
        raise AuthError(400, "Invalid or expired token")
    t.used_at = now()
    return db.get(User, t.user_id)


def register(db: Session, email: str, password: str, full_name: str | None, lang: str) -> None:
    email = email.lower()
    if db.scalar(select(User.id).where(User.email == email)):
        # Same response as success, so registration does not reveal existing accounts.
        mailer.send(email, "DOCUAI", "An account already exists for this address.")
        return
    user = User(email=email, password_hash=hash_password(password), full_name=full_name,
                preferred_language=lang)
    db.add(user)
    db.flush()
    raw = _issue_token(db, user, "email_verify", timedelta(hours=S.verify_token_hours))
    db.commit()
    mailer.send(email, "DOCUAI: verify your email", f"{S.frontend_origin}/{lang}/verify?token={raw}")


def verify_email(db: Session, raw: str) -> None:
    user = _consume_token(db, raw, "email_verify")
    user.email_verified_at = user.email_verified_at or now()
    db.commit()


def login(db: Session, email: str, password: str) -> str:
    user = db.scalar(select(User).where(User.email == email.lower()))
    if user and user.deleted_at and aware(user.deleted_at) + timedelta(days=30) <= now():
        user = None  # past the grace period: waiting for the purge job
    if not user:
        verify_password(DUMMY_HASH, password)
        raise AuthError(401, "Invalid credentials")
    if user.locked_until and aware(user.locked_until) > now():
        raise AuthError(423, "Account temporarily locked")
    if not verify_password(user.password_hash, password):
        user.failed_logins += 1
        if user.failed_logins >= S.max_failed_logins:
            user.locked_until = now() + timedelta(minutes=S.lockout_minutes)
            user.failed_logins = 0
        db.commit()
        raise AuthError(401, "Invalid credentials")
    user.failed_logins, user.locked_until = 0, None
    user.deleted_at = None  # signing in during the grace period cancels the deletion (spec §8.9)
    raw, h = new_token()
    t = now()
    db.add(UserSession(user_id=user.id, token_hash=h, created_at=t, last_seen_at=t, rotated_at=t,
                       expires_at=t + timedelta(days=S.session_absolute_days)))
    db.commit()
    return raw


def authenticate(db: Session, raw: str) -> tuple[User, UserSession, str | None]:
    """Returns user, session and a new raw token when the token was rotated."""
    s = db.scalar(select(UserSession).where(UserSession.token_hash == hash_token(raw)))
    t = now()
    if (not s or s.revoked_at or aware(s.expires_at) < t
            or aware(s.last_seen_at) + timedelta(days=S.session_idle_days) < t):
        raise AuthError(401, "Not authenticated")
    user = db.get(User, s.user_id)
    if not user or user.deleted_at:
        raise AuthError(401, "Not authenticated")
    s.last_seen_at = t
    rotated = None
    if aware(s.rotated_at) + timedelta(hours=S.session_rotate_hours) < t:
        rotated, s.token_hash = new_token()
        s.rotated_at = t
    db.commit()
    return user, s, rotated


def revoke_all(db: Session, user_id: uuid.UUID) -> None:
    db.execute(update(UserSession).where(UserSession.user_id == user_id,
                                         UserSession.revoked_at.is_(None)).values(revoked_at=now()))
    db.commit()


def revoke_session(db: Session, user_id: uuid.UUID, session_id: uuid.UUID) -> None:
    # Filter by owner: another user's session id behaves exactly like a missing one.
    s = db.scalar(select(UserSession).where(UserSession.id == session_id,
                                            UserSession.user_id == user_id))
    if not s:
        raise AuthError(404, "Not found")
    s.revoked_at = s.revoked_at or now()
    db.commit()


def active_sessions(db: Session, user_id: uuid.UUID) -> list[UserSession]:
    return list(db.scalars(select(UserSession).where(
        UserSession.user_id == user_id, UserSession.revoked_at.is_(None),
        UserSession.expires_at > now()).order_by(UserSession.created_at.desc())))


def forgot_password(db: Session, email: str) -> None:
    user = db.scalar(select(User).where(User.email == email.lower(), User.deleted_at.is_(None)))
    if not user:
        return  # same response either way
    raw = _issue_token(db, user, "password_reset", timedelta(minutes=S.reset_token_minutes))
    db.commit()
    mailer.send(user.email, "DOCUAI: reset your password",
                f"{S.frontend_origin}/{user.preferred_language}/reset-password?token={raw}")


def reset_password(db: Session, raw: str, password: str) -> None:
    user = _consume_token(db, raw, "password_reset")
    user.password_hash = hash_password(password)
    user.failed_logins, user.locked_until = 0, None
    db.flush()
    revoke_all(db, user.id)


def expires_for(s: UserSession) -> datetime:
    return min(aware(s.expires_at), aware(s.last_seen_at) + timedelta(days=S.session_idle_days))
