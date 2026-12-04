"""Retrieval evaluation against the hand-built set (spec §13.3).

Usage (from apps/api):  .venv/Scripts/python scripts/eval_rag.py ../../docs/eval/set.yaml

set.yaml:
  documents: {D1: files/cours.pdf, ...}           # paths relative to set.yaml
  questions:
    - {id: Q001, doc: D1, question: "...", pages: [3, 4]}
    - {id: X001, question: "...", off_topic: true}

Runs on a throw-away SQLite database with lexical search only (no provider, nothing leaves the
machine). Reports: correct source in top 5 (threshold 85 %) and off-topic refusal (threshold 90 %).
shortcut: the "cited pages correct" metric (>= 95 %) needs a real model; add a --chat mode with a
provider key once the set exists.
"""
import os
import sys
import tempfile
from pathlib import Path

import yaml

tmp = tempfile.mkdtemp()
os.environ.update(DATABASE_URL=f"sqlite:///{tmp}/eval.db", ENV="test", WORKER_MODE="inline",
                  STORAGE_DIR=f"{tmp}/storage",
                  MASTER_KEY=os.environ.get("MASTER_KEY") or "ZXZhbC1vbmx5LWtleS0zMi1ieXRlcy1sb25nLSEhISE=")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.db import Base, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.services import mailer  # noqa: E402


def main(path: str) -> int:
    spec = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    root = Path(path).parent
    Base.metadata.create_all(engine)
    c = TestClient(app)
    pw = "evaluation password 123"
    c.post("/api/v1/auth/register", json={"email": "eval@example.com", "password": pw})
    mailer.OUTBOX.clear()
    c.post("/api/v1/auth/login", json={"email": "eval@example.com", "password": pw})
    ids = {}
    for key, rel in spec["documents"].items():
        f = root / rel
        d = c.post("/api/v1/documents", files={"file": (f.name, f.read_bytes())}).json()
        status = c.get(f"/api/v1/documents/{d['id']}").json()
        print(f"{key}: {f.name} -> {status['status']} {status.get('error_code') or ''}")
        ids[key] = d["id"]

    hit = total = refused = off = 0
    for q in spec["questions"]:
        res = c.post("/api/v1/documents/search", json={"query": q["question"], "limit": 5}).json()
        if q.get("off_topic"):
            off += 1
            refused += not res
            if res:
                print(f"  {q['id']}: off-topic not refused (top: {res[0]['filename']} p.{res[0]['page']})")
            continue
        total += 1
        ok = any(r["document_id"] == ids[q["doc"]] and r["page"] in q["pages"] for r in res)
        hit += ok
        if not ok:
            print(f"  {q['id']}: expected {q['doc']} p.{q['pages']}, got "
                  f"{[(r['filename'], r['page']) for r in res]}")
    rec = hit / total if total else 0
    ref = refused / off if off else 0
    print(f"\nSource in top 5: {hit}/{total} = {rec:.0%} (threshold 85 %)")
    print(f"Off-topic refused: {refused}/{off} = {ref:.0%} (threshold 90 %)")
    return 0 if rec >= 0.85 and ref >= 0.90 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
