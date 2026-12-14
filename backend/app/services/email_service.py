"""Email delivery service (SMTP with STARTTLS/SSL in production, safe file outbox in dev/test)."""

from __future__ import annotations

import json
import smtplib
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path

import httpx

from app.core.config import get_settings
from app.core.logging import logger, redact_sensitive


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
        if settings.EMAIL_MODE == "resend":
            return self._send_via_resend(to_email=to_email, subject=subject, body_text=body_text)
        if settings.EMAIL_MODE == "smtp":
            self._validate_smtp_settings()
            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = settings.SMTP_FROM_EMAIL
            msg["To"] = to_email
            msg.set_content(body_text)

            try:
                if settings.SMTP_PORT == 465:
                    with smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as server:
                        if settings.SMTP_USERNAME:
                            server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
                        server.send_message(msg)
                else:
                    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as server:
                        server.ehlo()
                        if settings.SMTP_USE_TLS:
                            server.starttls()
                            server.ehlo()
                        if settings.SMTP_USERNAME:
                            server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
                        server.send_message(msg)
                logger.info("Email delivered via SMTP host=%s port=%s", settings.SMTP_HOST, settings.SMTP_PORT)
                return EmailDeliveryResult(delivered=True, mode="smtp")
            except smtplib.SMTPAuthenticationError as exc:
                logger.error("SMTP authentication failed for host=%s user=%s", settings.SMTP_HOST, settings.SMTP_USERNAME)
                raise EmailDeliveryError(
                    "SMTP authentication failed. Verify SMTP_USERNAME and your provider App Password in .env."
                ) from exc
            except (smtplib.SMTPException, OSError) as exc:
                logger.error("SMTP delivery error (%s) for host=%s:%s", type(exc).__name__, settings.SMTP_HOST, settings.SMTP_PORT)
                raise EmailDeliveryError(
                    f"SMTP email delivery failed ({type(exc).__name__}). Verify SMTP_HOST, SMTP_PORT, and TLS settings."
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
        if not settings.SMTP_HOST:
            missing.append("SMTP_HOST")
        if not settings.SMTP_FROM_EMAIL:
            missing.append("SMTP_FROM_EMAIL")
        if settings.SMTP_HOST in {"smtp.gmail.com", "smtp.office365.com"}:
            if not settings.SMTP_USERNAME:
                missing.append("SMTP_USERNAME")
            if not settings.SMTP_PASSWORD or "CHANGE_ME" in settings.SMTP_PASSWORD:
                missing.append("SMTP_PASSWORD")
        if missing:
            raise EmailDeliveryError(
                f"SMTP mode enabled but missing required configuration: {', '.join(missing)}."
            )

    @staticmethod
    def _send_via_resend(*, to_email: str, subject: str, body_text: str) -> EmailDeliveryResult:
        settings = get_settings()
        sender = (settings.RESEND_FROM_EMAIL or settings.SMTP_FROM_EMAIL or "").strip()
        api_key = settings.RESEND_API_KEY.strip()
        if not api_key or "CHANGE_ME" in api_key:
            raise EmailDeliveryError("Resend mode enabled but RESEND_API_KEY is missing or placeholder.")
        if not sender:
            raise EmailDeliveryError("Resend mode enabled but RESEND_FROM_EMAIL is missing.")

        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.post(
                    "https://api.resend.com/emails",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                        "User-Agent": "EvidenceTrace/1.0",
                    },
                    json={
                        "from": sender,
                        "to": [to_email],
                        "subject": subject,
                        "text": body_text,
                    },
                )
            if resp.status_code >= 400:
                provider_msg = ""
                err_name = ""
                try:
                    err_body = resp.json()
                    if isinstance(err_body, dict):
                        provider_msg = redact_sensitive(str(err_body.get("message") or "")).strip()[:240]
                        err_name = redact_sensitive(str(err_body.get("name") or "")).strip()[:64]
                except ValueError:
                    provider_msg = ""
                logger.error(
                    "Resend API error status=%s name=%s msg=%s",
                    resp.status_code,
                    err_name or "unknown",
                    provider_msg or "no_message",
                )
                if resp.status_code == 403:
                    hint = (
                        "Verify your sender domain in Resend and set RESEND_FROM_EMAIL to that domain "
                        "(Resend's onboarding@resend.dev test sender only delivers to your own Resend account email)."
                    )
                    detail = f"Email delivery API rejected request (HTTP 403): {provider_msg}. {hint}" if provider_msg else f"Email delivery API rejected request (HTTP 403). {hint}"
                    raise EmailDeliveryError(detail)
                detail = (
                    f"Email delivery API rejected request (HTTP {resp.status_code}): {provider_msg}"
                    if provider_msg
                    else f"Email delivery API rejected request (HTTP {resp.status_code})."
                )
                raise EmailDeliveryError(detail)
            logger.info("Email delivered via Resend HTTPS API")
            return EmailDeliveryResult(delivered=True, mode="resend")
        except EmailDeliveryError:
            raise
        except httpx.HTTPError as exc:
            logger.error("Resend HTTPS delivery failed (%s)", type(exc).__name__)
            raise EmailDeliveryError(f"HTTPS email delivery failed ({type(exc).__name__}).") from exc
