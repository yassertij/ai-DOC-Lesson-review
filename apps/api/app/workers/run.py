"""Document worker for WORKER_MODE=external: `python -m app.workers.run`.

The queue is the documents table itself (status='uploaded'), so no broker is needed."""
import time

from app.db import SessionLocal
from app.document_engine.pipeline import pending, process


def main() -> None:
    while True:
        with SessionLocal() as db:
            ids = pending(db)
        for i in ids:
            process(i)
        if not ids:
            time.sleep(2)


if __name__ == "__main__":
    main()
