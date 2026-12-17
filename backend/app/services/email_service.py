"""Email delivery service (Brevo HTTPS API, STARTTLS SMTP, and local dev file outbox)."""

from __future__ import annotations

import html
import json
import re
import smtplib
import ssl
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path

import httpx

from app.core.config import get_settings
from app.core.logging import logger, redact_sensitive
from app.core.time_utils import format_utc_iso


@dataclass(frozen=True)
class EmailDeliveryResult:
    delivered: bool
    mode: str
    error: str | None = None
    message_id: str | None = None
    provider_status: int | None = None


class EmailDeliveryError(RuntimeError):
    """Raised when configured email delivery fails."""


class EmailService:
    def send_email(self, *, to_email: str, subject: str, body_text: str, metadata: dict | None = None) -> EmailDeliveryResult:
        settings = get_settings()
        if settings.EMAIL_MODE == "brevo":
            return self._send_via_brevo(to_email=to_email, subject=subject, body_text=body_text)
        if settings.EMAIL_MODE == "smtp":
            return self._send_via_smtp(to_email=to_email, subject=subject, body_text=body_text)
        return self._send_via_outbox(to_email=to_email, subject=subject, body_text=body_text, metadata=metadata)

    def _send_via_brevo(self, *, to_email: str, subject: str, body_text: str) -> EmailDeliveryResult:
        settings = get_settings()
        issue = settings.email_configuration_issue()
        if issue is not None:
            raise EmailDeliveryError(issue)

        api_key = settings.BREVO_API_KEY.strip()
        from_email = settings.BREVO_FROM_EMAIL.strip()
        from_name = (settings.BREVO_FROM_NAME or "EvidenceTrace").strip()
        api_url = settings.BREVO_API_URL.strip()
        max_retries = max(0, min(int(settings.EMAIL_RETRY_ATTEMPTS), 3))

        payload = {
            "sender": {"name": from_name, "email": from_email},
            "to": [{"email": to_email}],
            "subject": subject,
            "textContent": body_text,
            "htmlContent": self._render_html_body(subject=subject, body_text=body_text),
        }
        headers = {
            "accept": "application/json",
            "content-type": "application/json",
            "api-key": api_key,
        }

        last_exc: EmailDeliveryError | None = None
        for attempt in range(max_retries + 1):
            try:
                with httpx.Client(timeout=15.0) as client:
                    resp = client.post(api_url, json=payload, headers=headers)
            except httpx.TimeoutException as exc:
                logger.error("Brevo HTTPS email request timed out (attempt=%s/%s)", attempt + 1, max_retries + 1)
                last_exc = EmailDeliveryError(
                    "Email delivery request timed out reaching the transactional HTTPS provider."
                )
                if attempt < max_retries:
                    time.sleep(0.4 * (attempt + 1))
                    continue
                raise last_exc from exc
            except httpx.HTTPError as exc:
                logger.error(
                    "Brevo HTTPS transport error (%s, attempt=%s/%s)",
                    type(exc).__name__,
                    attempt + 1,
                    max_retries + 1,
                )
                last_exc = EmailDeliveryError(
                    f"Transactional email HTTPS connection failed ({type(exc).__name__})."
                )
                if attempt < max_retries:
                    time.sleep(0.4 * (attempt + 1))
                    continue
                raise last_exc from exc

            if 200 <= resp.status_code < 300:
                msg_id = self._extract_brevo_message_id(resp)
                recipient_domain = to_email.split("@", 1)[-1].lower() if "@" in to_email else "unknown"
                logger.info(
                    "Email delivered via Brevo HTTPS API (status=%s, message_id=%s, recipient_domain=%s, subject=%s)",
                    resp.status_code,
                    msg_id or "none",
                    recipient_domain,
                    subject,
                )
                return EmailDeliveryResult(
                    delivered=True,
                    mode="brevo",
                    message_id=msg_id,
                    provider_status=resp.status_code,
                )

            safe_provider_detail = self._extract_safe_brevo_error(resp, secret_to_scrub=api_key)
            if resp.status_code in {401, 403}:
                logger.error(
                    "Brevo HTTPS API authorization/sender error HTTP %s (sender=%s, detail=%s)",
                    resp.status_code,
                    from_email,
                    safe_provider_detail,
                )
                raise EmailDeliveryError(
                    f"Email provider rejected authorization or sender (HTTP {resp.status_code}). "
                    "Verify BREVO_API_KEY and confirm BREVO_FROM_EMAIL is a verified sender in Brevo."
                )

            if resp.status_code == 429 or resp.status_code >= 500:
                logger.warning(
                    "Transient Brevo HTTPS error HTTP %s (attempt=%s/%s, detail=%s)",
                    resp.status_code,
                    attempt + 1,
                    max_retries + 1,
                    safe_provider_detail,
                )
                last_exc = EmailDeliveryError(
                    f"Email provider temporary error (HTTP {resp.status_code}). Please retry shortly."
                )
                if attempt < max_retries:
                    time.sleep(0.4 * (attempt + 1))
                    continue
                raise last_exc

            logger.error("Brevo HTTPS API rejected request HTTP %s (detail=%s)", resp.status_code, safe_provider_detail)
            raise EmailDeliveryError(
                f"Email provider rejected request (HTTP {resp.status_code}). Verify sender and recipient configuration."
            )

        assert last_exc is not None
        raise last_exc

    @staticmethod
    def _extract_brevo_message_id(resp: httpx.Response) -> str | None:
        try:
            data = resp.json()
            if isinstance(data, dict):
                mid = data.get("messageId") or (data.get("messageIds") or [None])[0]
                return str(mid)[:160] if mid else None
        except Exception:
            pass
        return None

    @staticmethod
    def _render_html_body(*, subject: str, body_text: str) -> str:
        """Render clean escaped HTML alongside plaintext without exposing extra tokens in logs."""
        escaped_lines: list[str] = []
        url_re = re.compile(r"(https://[^\s<]+|http://localhost[^\s<]+)")
        for line in body_text.splitlines():
            escaped = html.escape(line)
            linked = url_re.sub(
                r'<a href="\1" style="color:#172C4B;font-weight:600;word-break:break-all">\1</a>',
                escaped,
            )
            escaped_lines.append(linked or "<br>")
        body_html = "<br>".join(escaped_lines)
        return (
            "<!doctype html><html><body style=\"font-family:Segoe UI,Arial,sans-serif;color:#171717;background:#F6F8FB;padding:20px\">"
            "<div style=\"max-width:560px;margin:auto;background:#ffffff;border:1px solid #C6D0DB;border-radius:10px;padding:24px\">"
            f"<h2 style=\"margin-top:0;color:#172C4B\">{html.escape(subject)}</h2>"
            f"<p style=\"font-size:14px;line-height:1.6;color:#262626\">{body_html}</p>"
            "<hr style=\"border:none;border-top:1px solid #EAF0F6;margin:20px 0\">"
            "<p style=\"font-size:12px;color:#555555\">EvidenceTrace Digital Forensics Platform</p>"
            "</div></body></html>"
        )

    @staticmethod
    def _extract_safe_brevo_error(resp: httpx.Response, *, secret_to_scrub: str) -> str:
        try:
            data = resp.json()
            raw = f"{data.get('code', '')}:{data.get('message', '')}".strip(":")
        except Exception:
            raw = (resp.text or "")[:180]
        cleaned = redact_sensitive(raw)
        if secret_to_scrub:
            cleaned = cleaned.replace(secret_to_scrub, "[REDACTED]")
        return cleaned[:180] or f"http_{resp.status_code}"

    def _send_via_smtp(self, *, to_email: str, subject: str, body_text: str) -> EmailDeliveryResult:
        settings = get_settings()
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

    def _send_via_outbox(
        self,
        *,
        to_email: str,
        subject: str,
        body_text: str,
        metadata: dict | None = None,
    ) -> EmailDeliveryResult:
        settings = get_settings()
        try:
            outbox = Path(settings.EMAIL_OUTBOX_DIR)
            outbox.mkdir(parents=True, exist_ok=True)
            entry = {
                "id": str(uuid.uuid4()),
                "to": to_email,
                "subject": subject,
                "body": body_text,
                "metadata": metadata or {},
                "sent_at": format_utc_iso(datetime.now(timezone.utc)),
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
        if not host or (settings.APP_ENV == "production" and host == "localhost"):
            missing.append("SMTP_HOST")
        if not from_email or "@" not in from_email or "CHANGE_ME" in from_email:
            missing.append("SMTP_FROM_EMAIL")
        if username or host in {"smtp.gmail.com", "smtp.office365.com"}:
            if not username or "CHANGE_ME" in username:
                missing.append("SMTP_USERNAME")
            if not password or "CHANGE_ME" in password:
                missing.append("SMTP_PASSWORD")
        if missing:
            raise EmailDeliveryError(
                f"SMTP mode enabled but missing required configuration: {', '.join(missing)}."
            )
