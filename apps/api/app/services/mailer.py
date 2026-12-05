import smtplib
import ssl
from email.message import EmailMessage

from app.core.config import settings

# Development outbox: tests and local dev read links from here.
OUTBOX: list[dict] = []


def send(to: str, subject: str, body: str) -> None:
    if settings.is_dev:
        OUTBOX.append({"to": to, "subject": subject, "body": body})
        if settings.env == "development":
            # Local dev only: the link is how a developer verifies. Never reached in production.
            print(f"[dev mail] to={to} subject={subject}\n{body}", flush=True)
        return
    if not settings.smtp_host:
        raise RuntimeError("SMTP_HOST is not configured")
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = settings.mail_from, to, subject
    msg.set_content(body)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as s:
        s.starttls(context=ssl.create_default_context())  # never send credentials in clear text
        if settings.smtp_user:
            s.login(settings.smtp_user, settings.smtp_password)
        s.send_message(msg)
