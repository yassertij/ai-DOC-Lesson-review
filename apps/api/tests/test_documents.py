import os

from sqlalchemy import select

from app.db import SessionLocal
from app.models import DocumentVersion
from tests import files

D = "/api/v1/documents"
FR = "La loi d'Ohm est une relation entre la tension et le courant dans les circuits."
EN = "Ohm's law is the relation between voltage and current in the circuit."


def up(c, data, name="cours.pdf", **form):
    return c.post(D, files={"file": (name, data)}, data=form)


def test_pdf_upload_extracts_pages(alice):
    r = up(alice, files.pdf([FR, "Page deux : la résistance est en ohms."]))
    assert r.status_code == 201
    doc = alice.get(f"{D}/{r.json()['id']}").json()
    assert doc["status"] == "extracted" and doc["page_count"] == 2 and doc["language"] == "fr"
    pages = alice.get(f"{D}/{doc['id']}/pages").json()
    assert pages[0]["page_number"] == 1 and "Ohm" in pages[0]["text"]


def test_docx_upload_splits_on_page_breaks(alice):
    r = up(alice, files.docx([EN, "second page text"], page_break_after=0), "notes.docx")
    doc = alice.get(f"{D}/{r.json()['id']}").json()
    assert doc["file_type"] == "docx" and doc["status"] == "extracted"
    assert doc["page_count"] == 2 and doc["language"] == "en"


def test_extension_is_not_trusted(alice):
    r = up(alice, b"MZ\x90\x00 not a pdf at all", "evil.pdf")
    assert r.status_code == 422 and r.json()["title"] == "UNSUPPORTED_TYPE"


def test_zip_bomb_rejected(alice):
    r = up(alice, files.zip_bomb(), "bomb.docx")
    assert r.status_code == 422 and r.json()["title"] == "ARCHIVE_TOO_LARGE"


def test_password_protected_pdf_flagged(alice):
    r = up(alice, files.pdf([FR], password="secret-pw"))
    doc = alice.get(f"{D}/{r.json()['id']}/status").json()
    assert doc == {"status": "failed", "error_code": "PASSWORD_PROTECTED", "page_count": None}


def test_scanned_pdf_flagged_ocr_disabled(alice):
    r = up(alice, files.blank_pdf())
    assert alice.get(f"{D}/{r.json()['id']}/status").json()["error_code"] == "OCR_DISABLED"


def test_corrupted_pdf_flagged(alice):
    r = up(alice, b"%PDF-1.7\n garbage garbage")
    assert alice.get(f"{D}/{r.json()['id']}/status").json()["error_code"] == "CORRUPTED"


def test_size_limit(alice, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "max_file_mb", 0)
    assert up(alice, files.pdf([FR])).status_code == 413


def test_file_encrypted_at_rest(alice):
    data = files.pdf([FR])
    up(alice, data)
    with SessionLocal() as db:
        key = db.scalar(select(DocumentVersion.storage_key))
    raw = open(os.path.join(os.environ["STORAGE_DIR"], key), "rb").read()
    assert b"%PDF" not in raw and raw != data


def test_signed_download_roundtrip(alice):
    data = files.pdf([FR])
    doc_id = up(alice, data).json()["id"]
    url = alice.get(f"{D}/{doc_id}/download").json()["url"]
    r = alice.get(url)
    assert r.status_code == 200 and r.content == data
    assert r.headers["content-type"] == "application/pdf"


def test_tampered_or_expired_link_refused(alice, monkeypatch):
    doc_id = up(alice, files.pdf([FR])).json()["id"]
    url = alice.get(f"{D}/{doc_id}/download").json()["url"]
    assert alice.get(url[:-1] + ("0" if url[-1] != "0" else "1")).status_code == 403
    import time
    monkeypatch.setattr(time, "time", lambda: 10**12)
    assert alice.get(url).status_code == 403


def test_new_version_keeps_old_pages(alice):
    doc_id = up(alice, files.pdf([FR])).json()["id"]
    v1 = alice.get(f"{D}/{doc_id}/versions").json()[0]["id"]
    r = alice.post(f"{D}/{doc_id}/versions", files={"file": ("v2.pdf", files.pdf([EN, EN]))})
    assert r.status_code == 201
    vs = alice.get(f"{D}/{doc_id}/versions").json()
    assert [v["version_number"] for v in vs] == [1, 2]
    assert alice.get(f"{D}/{doc_id}").json()["page_count"] == 2
    old = alice.get(f"{D}/{doc_id}/pages", params={"version_id": v1}).json()
    assert len(old) == 1 and "Ohm" in old[0]["text"]


def test_delete_removes_files(alice):
    doc_id = up(alice, files.pdf([FR])).json()["id"]
    with SessionLocal() as db:
        key = db.scalar(select(DocumentVersion.storage_key))
    assert alice.delete(f"{D}/{doc_id}").status_code == 204
    assert not os.path.exists(os.path.join(os.environ["STORAGE_DIR"], key))
    assert alice.get(f"{D}/{doc_id}").status_code == 404


def test_reprocess_after_failure_is_idempotent(alice):
    doc_id = up(alice, files.pdf([FR])).json()["id"]
    assert alice.post(f"{D}/{doc_id}/process").status_code == 200
    assert alice.post(f"{D}/{doc_id}/process").status_code == 200
    assert len(alice.get(f"{D}/{doc_id}/pages").json()) == 1


def test_in_flight_limit(alice, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "worker_mode", "external")
    monkeypatch.setattr(settings, "max_in_flight_per_user", 1)
    assert up(alice, files.pdf([FR])).status_code == 201
    assert up(alice, files.pdf([FR])).status_code == 429


def test_list_filters_and_folders(alice):
    f = alice.post("/api/v1/folders", json={"name": "Électronique"}).json()
    up(alice, files.pdf([FR]), folder_id=f["id"])
    up(alice, files.docx([EN]), "n.docx")
    assert len(alice.get(D).json()["items"]) == 2
    assert [d["file_type"] for d in alice.get(D, params={"type": "docx"}).json()["items"]] == ["docx"]
    assert len(alice.get(D, params={"folder_id": f["id"]}).json()["items"]) == 1
    assert alice.post("/api/v1/folders", json={"name": "Électronique"}).status_code == 409
    assert alice.delete(f"/api/v1/folders/{f['id']}").status_code == 204
    assert all(d["folder_id"] is None for d in alice.get(D).json()["items"])


def test_rename_strips_paths(alice):
    doc_id = up(alice, files.pdf([FR]), "../../etc/passwd.pdf").json()["id"]
    assert alice.get(f"{D}/{doc_id}").json()["filename"] == "passwd.pdf"
    r = alice.patch(f"{D}/{doc_id}", json={"filename": "Cours <1>.pdf"})
    assert r.json()["filename"] == "Cours 1.pdf"
