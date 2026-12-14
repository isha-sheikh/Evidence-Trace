"""Email delivery service (Gmail/STARTTLS SMTP in production, safe file outbox in dev/test)."""

from __future__ import annotations

import json
import smtplib
import ssl
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path

from app.core.config import get_settings
from app.core.logging import logger


@dataclass(frozen=True)
class EmailDeliveryResult:
    delivered: bool
    mode: str
    error: str | None = None


class EmailDeliveryError(RuntimeError):
    """Raised when configured email delivery fails."""


class EmailService:
    def send_email(self, *, to_email: str, subject: str, body_text: str, metadata: dict | None = None) -> EmailDeliveryResult:
        settings = get_settings()
        if settings.EMAIL_MODE == "smtp":
            self._validate_smtp_settings()
            host = settings.SMTP_HOST.strip()
            port = int(settings.SMTP_PORT)
            username = settings.SMTP_USERNAME.strip()
            password = settings.SMTP_PASSWORD.strip()
            from_email = settings.SMTP_FROM_EMAIL.strip()
            from_name = (settings.SMTP_FROM_NAME or "").strip()

            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = formataddr((from_name, from_email)) if from_name else from_email
            msg["To"] = to_email
            msg.set_content(body_text)

            tls_context = ssl.create_default_context()
            use_starttls = bool(settings.SMTP_USE_TLS or port == 587)
            try:
                if port == 465:
                    with smtplib.SMTP_SSL(host, port, timeout=15, context=tls_context) as server:
                        if username:
                            server.login(username, password)
                        server.send_message(msg)
                else:
                    with smtplib.SMTP(host, port, timeout=15) as server:
                        server.ehlo()
                        if use_starttls:
                            server.starttls(context=tls_context)
                            server.ehlo()
                        if username:
                            server.login(username, password)
                        server.send_message(msg)
                logger.info("Email delivered via SMTP host=%s port=%s starttls=%s", host, port, use_starttls)
                return EmailDeliveryResult(delivered=True, mode="smtp")
            except smtplib.SMTPAuthenticationError as exc:
                logger.error("SMTP authentication failed for host=%s", host)
                raise EmailDeliveryError(
                    "SMTP authentication failed. Verify SMTP_USERNAME and your Gmail App Password."
                ) from exc
            except TimeoutError as exc:
                logger.error("SMTP connection timeout for host=%s port=%s", host, port)
                raise EmailDeliveryError(
                    f"SMTP connection timed out reaching {host}:{port}. Verify outbound SMTP port {port} access."
                ) from exc
            except (smtplib.SMTPException, OSError) as exc:
                logger.error("SMTP delivery error (%s) for host=%s:%s", type(exc).__name__, host, port)
                raise EmailDeliveryError(
                    f"SMTP email delivery failed ({type(exc).__name__}). Verify SMTP_HOST, SMTP_PORT, and STARTTLS settings."
                ) from exc

        try:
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
            path = outbox / f"{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f')}_{uuid.uuid4().hex[:8]}.json"
            path.write_text(json.dumps(entry, indent=2), encoding="utf-8")
            logger.info("Email written to local development outbox (subject=%s)", subject)
            return EmailDeliveryResult(delivered=True, mode="outbox")
        except OSError as exc:
            logger.error("Failed writing email to local outbox dir=%s (%s)", settings.EMAIL_OUTBOX_DIR, type(exc).__name__)
            raise EmailDeliveryError("Failed to persist email in local development outbox.") from exc

    @staticmethod
    def _validate_smtp_settings() -> None:
        settings = get_settings()
        missing: list[str] = []
        host = settings.SMTP_HOST.strip()
        from_email = settings.SMTP_FROM_EMAIL.strip()
        username = settings.SMTP_USERNAME.strip()
        password = settings.SMTP_PASSWORD.strip()
        if not host:
            missing.append("SMTP_HOST")
        if not from_email or "@" not in from_email:
            missing.append("SMTP_FROM_EMAIL")
        if host in {"smtp.gmail.com", "smtp.office365.com"}:
            if not username:
                missing.append("SMTP_USERNAME")
            if not password or "CHANGE_ME" in password:
                missing.append("SMTP_PASSWORD")
        if missing:
            raise EmailDeliveryError(
                f"SMTP mode enabled but missing required configuration: {', '.join(missing)}."
            )
