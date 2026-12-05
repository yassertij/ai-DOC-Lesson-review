"""Load test (spec §13.4): 10 documents of 20 pages processed at the same time, without degrading
the API, and each 20-page PDF (no OCR) processed in under 60 s.

Run against a live server with a verified account:
    DOCUAI_URL=http://localhost:8000 DOCUAI_EMAIL=... DOCUAI_PASSWORD=... python scripts/load_test.py
Exit code 1 if a criterion fails. Prints a JSON report."""
import json
import os
import statistics
import sys
import threading
import time

import httpx
import pymupdf

URL = os.environ.get("DOCUAI_URL", "http://localhost:8000").rstrip("/") + "/api/v1"
DOCS, PAGES = int(os.environ.get("DOCUAI_DOCS", 10)), int(os.environ.get("DOCUAI_PAGES", 20))
MAX_DOC_SECONDS = 60
PARA = ("La respiration cellulaire transforme le glucose en énergie utilisable par la cellule. "
        "Elle se déroule principalement dans les mitochondries et produit de l'ATP. ") * 6


def make_pdf(n: int) -> bytes:
    doc = pymupdf.open()
    for p in range(PAGES):
        page = doc.new_page()
        page.insert_textbox(pymupdf.Rect(56, 56, 540, 800), f"Document {n}, page {p + 1}\n\n{PARA * 3}", fontsize=10)
    out = doc.tobytes()
    doc.close()
    return out


def latency(c: httpx.Client) -> float:
    t = time.perf_counter()
    c.get(f"{URL}/health").raise_for_status()
    return time.perf_counter() - t


def main() -> int:
    c = httpx.Client(timeout=120)
    r = c.post(f"{URL}/auth/login", json={"email": os.environ["DOCUAI_EMAIL"], "password": os.environ["DOCUAI_PASSWORD"]})
    r.raise_for_status()
    base = [latency(c) for _ in range(20)]
    pdfs = [make_pdf(i) for i in range(DOCS)]

    under_load: list[float] = []
    stop = threading.Event()

    def probe():
        while not stop.is_set():
            under_load.append(latency(c))
            time.sleep(0.2)

    started: dict[str, float] = {}
    lock = threading.Lock()

    def upload(i: int):
        t = time.perf_counter()
        d = c.post(f"{URL}/documents", files={"file": (f"load-{i}.pdf", pdfs[i], "application/pdf")})
        d.raise_for_status()
        with lock:
            started[d.json()["id"]] = t

    th = threading.Thread(target=probe)
    th.start()
    ups = [threading.Thread(target=upload, args=(i,)) for i in range(DOCS)]
    [u.start() for u in ups]
    [u.join() for u in ups]
    done: dict[str, tuple[str, float]] = {}
    deadline = time.perf_counter() + MAX_DOC_SECONDS * 3
    while len(done) < len(started) and time.perf_counter() < deadline:
        for did, t0 in started.items():
            if did in done:
                continue
            s = c.get(f"{URL}/documents/{did}/status").json()["status"]
            if s in ("indexed", "extracted", "failed", "rejected"):
                done[did] = (s, time.perf_counter() - t0)
        time.sleep(0.5)
    stop.set()
    th.join()
    for did in started:  # leave no test data behind
        c.delete(f"{URL}/documents/{did}")

    p95 = lambda xs: statistics.quantiles(xs, n=20)[-1] if len(xs) >= 2 else max(xs)  # noqa: E731
    times = [d[1] for d in done.values()]
    report = {
        "documents": DOCS, "pages": PAGES, "finished": len(done),
        "statuses": sorted({d[0] for d in done.values()}),
        "doc_seconds_max": round(max(times), 2) if times else None,
        "doc_seconds_median": round(statistics.median(times), 2) if times else None,
        "health_ms_p95_idle": round(1000 * p95(base), 1),
        "health_ms_p95_load": round(1000 * p95(under_load), 1) if under_load else None,
    }
    ok = (len(done) == DOCS and report["statuses"] in (["indexed"], ["extracted"])
          and max(times) < MAX_DOC_SECONDS and report["health_ms_p95_load"] < max(500, 5 * report["health_ms_p95_idle"]))
    report["pass"] = ok
    print(json.dumps(report, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
