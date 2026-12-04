from app.core.config import settings

# Development outbox: tests and local dev read links from here.
# shortcut: no SMTP yet; add a real transport before profile B goes public.
OUTBOX: list[dict] = []


def send(to: str, subject: str, body: str) -> None:
    if not settings.is_dev:
        raise RuntimeError("No mail transport configured for this environment")
    OUTBOX.append({"to": to, "subject": subject, "body": body})
    if settings.env == "development":
        # Local dev only: the link is how a developer verifies. Never reached in production.
        print(f"[dev mail] to={to} subject={subject}\n{body}", flush=True)
