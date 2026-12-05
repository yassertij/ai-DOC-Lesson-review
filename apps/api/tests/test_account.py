"""Account data rights (spec §8.9, §11.6, §13.1): profile, ZIP export, deletion grace, purge."""
import io
import json
import zipfile
from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.core.config import settings
from app.db import SessionLocal
from app.main import app
from app.models import AuditLog, Conversation, DocumentVersion, Export, User, now
from app.services import account
from tests import files
from tests.conftest import PW

SECRET = "sk-test-SECRET-account-1234"


def test_profile_update(alice):
    r = alice.patch("/api/v1/account", json={"full_name": "Alice A", "preferred_language": "ar",
                                            "timezone": "Africa/Casablanca"})
    assert r.json() == {"full_name": "Alice A", "preferred_language": "ar", "timezone": "Africa/Casablanca"}
    assert alice.get("/api/v1/auth/me").json()["preferred_language"] == "ar"
    assert alice.patch("/api/v1/account", json={"timezone": "Mars/Base"}).status_code == 422
    assert alice.patch("/api/v1/account", json={"preferred_language": "de"}).status_code == 422


def test_export_zip_has_data_and_files_but_no_secrets(alice, monkeypatch):
    from app.ai import gateway
    import httpx
    monkeypatch.setattr(gateway, "TRANSPORT", httpx.MockTransport(lambda r: httpx.Response(200, json={"data": []})))
    pdf = files.pdf(["Alice notes"])
    doc = alice.post("/api/v1/documents", files={"file": ("notes.pdf", pdf)}).json()
    alice.post("/api/v1/ai/providers", json={"provider": "openai", "api_key": SECRET})
    alice.post("/api/v1/flashcards", json={"question": "Q?", "answer": "A."})
    with SessionLocal() as db:
        uid = db.scalar(select(User.id).where(User.email == "alice@example.com"))
        db.add(Conversation(user_id=uid, title="chat"))
        db.commit()

    e = alice.post("/api/v1/account/exports")
    assert e.status_code == 201
    assert alice.post("/api/v1/account/exports").status_code == 429
    r = alice.get(f"/api/v1/account/exports/{e.json()['id']}")
    assert r.headers["content-type"] == "application/zip" and r.headers["cache-control"] == "no-store"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    data = json.loads(z.read("data.json"))
    assert data["user"][0]["email"] == "alice@example.com"
    assert [d["filename"] for d in data["documents"]] == ["notes.pdf"]
    assert data["flashcards"][0]["question"] == "Q?" and data["conversations"][0]["title"] == "chat"
    assert data["ai_providers"][0]["provider"] == "openai"
    raw = z.read("data.json").decode()
    for bad in (SECRET, "password_hash", "encrypted_api_key", "token_hash", "storage_key", PW):
        assert bad not in raw
    stored = [n for n in z.namelist() if n.startswith(f"documents/{doc['id']}/")]
    assert len(stored) == 1 and z.read(stored[0]) == pdf
    assert alice.get("/api/v1/account/exports").json()[0]["status"] == "ready"


def test_export_expires_after_24h(alice):
    eid = alice.post("/api/v1/account/exports").json()["id"]
    with SessionLocal() as db:
        db.execute(update(Export).values(expires_at=now() - timedelta(minutes=1)))
        db.commit()
    assert alice.get(f"/api/v1/account/exports/{eid}").status_code == 410
    with SessionLocal() as db:
        key = db.scalar(select(Export.file_key))
        assert account.purge(db)["exports"] == 1
    assert not (Path(settings.storage_dir) / key).exists()
    assert alice.get(f"/api/v1/account/exports/{eid}").status_code == 410


def test_deletion_grace_then_purge(alice):
    doc = alice.post("/api/v1/documents", files={"file": ("a.pdf", files.pdf(["A"]))}).json()
    assert alice.request("DELETE", "/api/v1/account", json={"password": "wrong"}).status_code == 403
    r = alice.request("DELETE", "/api/v1/account", json={"password": PW})
    assert r.status_code == 202 and r.json() == {"deleted_after_days": 30}
    assert alice.get("/api/v1/auth/me").status_code == 401  # every session revoked

    # Signing in during the grace period cancels the deletion.
    c = TestClient(app)
    assert c.post("/api/v1/auth/login", json={"email": "alice@example.com", "password": PW}).status_code == 204
    assert c.get(f"/api/v1/documents/{doc['id']}").status_code == 200
    assert c.request("DELETE", "/api/v1/account", json={"password": PW}).status_code == 202

    with SessionLocal() as db:
        db.execute(update(User).values(deleted_at=now() - timedelta(days=29)))
        db.commit()
        assert account.purge(db)["users"] == 0
        db.execute(update(User).values(deleted_at=now() - timedelta(days=31)))
        key = db.scalar(select(DocumentVersion.storage_key))
        db.commit()
    assert TestClient(app).post("/api/v1/auth/login", json={"email": "alice@example.com", "password": PW}).status_code == 401
    with SessionLocal() as db:
        assert account.purge(db)["users"] == 1
        assert db.scalar(select(User)) is None
        assert db.scalar(select(DocumentVersion)) is None
        assert db.scalar(select(AuditLog.action).where(AuditLog.action == "account.purged"))
    assert not (Path(settings.storage_dir) / key).exists()


def test_old_logs_are_purged(alice):
    with SessionLocal() as db:
        db.add_all([AuditLog(action="old", created_at=now() - timedelta(days=91)), AuditLog(action="recent")])
        db.commit()
        account.purge(db)
        assert sorted(db.scalars(select(AuditLog.action))) == ["recent"]


def test_production_mail_uses_starttls(monkeypatch):
    from app.services import mailer
    sent = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            sent["host"] = (host, port)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def starttls(self, context):
            sent["tls"] = True

        def login(self, u, p):
            assert sent.get("tls"), "login before STARTTLS"
            sent["login"] = u

        def send_message(self, m):
            sent["to"] = m["To"]

    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(settings, "env", "production")
    monkeypatch.setattr(settings, "smtp_host", "")
    import pytest
    with pytest.raises(RuntimeError):
        mailer.send("a@example.com", "s", "b")
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "smtp_user", "u")
    mailer.send("a@example.com", "s", "b")
    assert sent == {"host": ("smtp.example.com", 587), "tls": True, "login": "u", "to": "a@example.com"}


def test_production_refuses_unsafe_settings():
    import base64
    import pytest
    from app.core.config import Settings, check_production
    good = dict(env="production", master_key=base64.b64encode(b"k" * 32).decode(),
                frontend_origin="https://docuai.example.org", database_url="postgresql+psycopg://u:p@db/d")
    check_production(Settings(**good))
    for bad in ({"master_key": ""}, {"master_key": "c2hvcnQ="}, {"frontend_origin": "http://x"},
                {"database_url": "sqlite:///x.db"}):
        with pytest.raises(RuntimeError):
            check_production(Settings(**{**good, **bad}))
