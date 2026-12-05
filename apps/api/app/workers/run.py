"""Document worker for WORKER_MODE=external: `python -m app.workers.run`.

The queues are the documents (status='uploaded') and courses (status='queued') tables, so no broker is needed."""
import time

from app.services import account

from app.db import SessionLocal
from app.document_engine.pipeline import pending, process
from app.learning import engine


PURGE_EVERY = 3600


def main() -> None:
    last_purge = 0.0
    while True:
        if time.monotonic() - last_purge > PURGE_EVERY:  # retention (spec §11.6)
            with SessionLocal() as db:
                account.purge(db)
            last_purge = time.monotonic()
        with SessionLocal() as db:
            ids = pending(db)
            courses = engine.pending(db)
        for i in ids:
            process(i)
        for c in courses:
            engine.generate(c)
        if not ids and not courses:
            time.sleep(2)


if __name__ == "__main__":
    main()
