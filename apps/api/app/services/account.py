"""Account data rights (spec §8.9, §11.6): ZIP export, deletion after a 30-day grace period,
retention purge. Secrets (password and token hashes, encrypted API keys) are never exported."""
import io
import json
import zipfile
from datetime import timedelta

from sqlalchemy import delete, inspect, select
from sqlalchemy.orm import Session

from app.db import Base
from app.models import (AIUsageLog, AuditLog, ChatMessage, Conversation, Course, CourseModule, Document,
                        DocumentVersion, Export, Lesson, LessonSource, User, UserSession, VerificationToken,
                        aware, now)
from app.services import storage

GRACE = timedelta(days=30)
EXPORT_TTL = timedelta(hours=24)
LOG_RETENTION = timedelta(days=90)
SECRET = ("hash", "encrypted", "key_ref", "nonce", "storage_key", "file_key", "embedding")


def _row(o) -> dict:
    return {c.key: getattr(o, c.key) for c in inspect(o).mapper.column_attrs
            if not any(s in c.key for s in SECRET)}


def export_zip(db: Session, user: User) -> bytes:
    uid = user.id
    data: dict[str, list] = {"user": [_row(user)]}
    # every table with a user_id column, plus children reached through an owned parent
    for mapper in Base.registry.mappers:
        cls = mapper.class_
        if cls in (User, UserSession, VerificationToken, Export) or "user_id" not in mapper.columns:
            continue
        data[cls.__tablename__] = [_row(o) for o in db.scalars(select(cls).where(cls.user_id == uid))]
    conv = select(Conversation.id).where(Conversation.user_id == uid)
    data["messages"] = [_row(o) for o in db.scalars(select(ChatMessage).where(ChatMessage.conversation_id.in_(conv)))]
    mods = select(CourseModule.id).join(Course, Course.id == CourseModule.course_id).where(Course.user_id == uid)
    data["modules"] = [_row(o) for o in db.scalars(select(CourseModule).where(CourseModule.id.in_(mods)))]
    lessons = list(db.scalars(select(Lesson).where(Lesson.module_id.in_(mods))))
    data["lessons"] = [_row(o) for o in lessons]
    data["lesson_sources"] = [_row(o) for o in db.scalars(
        select(LessonSource).where(LessonSource.lesson_id.in_([x.id for x in lessons])))]

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("data.json", json.dumps(data, ensure_ascii=False, indent=1, default=str))
        z.writestr("README.txt", "DOCUAI export: data.json holds your account data; documents/ your original files.\n")
        for d in db.scalars(select(Document).where(Document.user_id == uid)):
            for v in db.scalars(select(DocumentVersion).where(DocumentVersion.document_id == d.id)):
                name = f"documents/{d.id}/v{v.version_number}-{_safe(d.filename)}"
                z.writestr(name, storage.get(v.storage_key, v.encryption_key_ref))
    return buf.getvalue()


def _safe(name: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "._- " else "_" for ch in name)[:120] or "file"


def create_export(db: Session, user: User) -> Export:
    blob = export_zip(db, user)
    key, ref = storage.put(blob)
    e = Export(user_id=user.id, file_key=key, key_ref=ref, file_size=len(blob), expires_at=now() + EXPORT_TTL)
    db.add(e)
    db.commit()
    return e


def request_deletion(db: Session, user: User) -> None:
    from app.services.auth import revoke_all
    user.deleted_at = now()
    revoke_all(db, user.id)
    db.add(AuditLog(actor_user_id=user.id, action="account.delete_requested", target_type="user", target_id=user.id))
    db.commit()


def purge(db: Session) -> dict[str, int]:
    """Run periodically (worker, or cron with `python -m app.services.account`)."""
    t = now()
    out = {"users": 0, "exports": 0, "logs": 0}
    for e in db.scalars(select(Export).where(Export.status == "ready", Export.expires_at < t)):
        storage.delete(e.file_key)
        e.status, e.file_key, e.key_ref = "expired", None, None
        out["exports"] += 1
    for u in db.scalars(select(User).where(User.deleted_at.is_not(None))):
        if aware(u.deleted_at) + GRACE > t:
            continue
        keys = list(db.scalars(select(DocumentVersion.storage_key).join(Document, Document.id == DocumentVersion.document_id)
                               .where(Document.user_id == u.id)))
        keys += [k for k in db.scalars(select(Export.file_key).where(Export.user_id == u.id)) if k]
        db.add(AuditLog(actor_user_id=None, action="account.purged", target_type="user", target_id=u.id))
        db.delete(u)  # every user-owned row cascades (spec §7.3)
        db.flush()
        for k in keys:
            storage.delete(k)
        out["users"] += 1
    old = t - LOG_RETENTION
    out["logs"] = (db.execute(delete(AuditLog).where(AuditLog.created_at < old)).rowcount
                   + db.execute(delete(AIUsageLog).where(AIUsageLog.created_at < old)).rowcount)
    db.execute(delete(UserSession).where(UserSession.expires_at < old))
    db.execute(delete(VerificationToken).where(VerificationToken.expires_at < old))
    db.commit()
    return out


if __name__ == "__main__":
    from app.db import SessionLocal
    with SessionLocal() as s:
        print(purge(s))
