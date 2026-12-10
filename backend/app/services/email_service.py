"""Email delivery service (SMTP in production, secure file outbox in dev/test)."""

from __future__ import annotations

import json
import smtplib
import uuid
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path

from app.core.config import get_settings
from app.core.logging import logger


class EmailService:
    def send_email(self, *, to_email: str, subject: str, body_text: str, metadata: dict | None = None) -> None:
        settings = get_settings()
        if settings.EMAIL_MODE == "smtp":
            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = settings.SMTP_FROM_EMAIL
            msg["To"] = to_email
            msg.set_content(body_text)
            with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as server:
                if settings.SMTP_USE_TLS:
                    server.starttls()
                if settings.SMTP_USERNAME:
                    server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
                server.send_message(msg)
            logger.info("Verification/notification email queued via SMTP to %s", to_email)
        else:
            outbox = Path(settings.EMAIL_OUTBOX_DIR)
            outbox.mkdir(parents=True, exist_ok=True)
            entry = {
                "id": str(uuid.uuid4()),
                "to": to_email,
                "subject": subject,
                "body": body_text,
                "metadata": metadata or {},
                "sent_at": datetime.now(timezone.utc).isoformat(),
            }
            path = outbox / f"{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:8]}.json"
            path.write_text(json.dumps(entry, indent=2), encoding="utf-8")
            logger.info("Email written to development outbox for %s (subject=%s)", to_email, subject)
