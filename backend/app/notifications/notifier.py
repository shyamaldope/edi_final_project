"""How an email leaves the system (SPEC F16): the `Notifier` interface.

* ConsoleNotifier (default, dev/tests): prints a short line to the log and keeps the
  message in memory (`outbox`), so tests and the demo can show it. No network.
* SmtpNotifier: real SMTP with optional STARTTLS/SSL and authentication.

Chosen by NOTIFIER=console|smtp.
"""

import contextlib
import logging
import re
import smtplib
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from email.message import EmailMessage
from functools import lru_cache
from typing import Protocol

from app.core.config import Settings, get_settings
from app.core.pii import mask_aadhaar

logger = logging.getLogger(__name__)

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")


def is_valid_email(address: str) -> bool:
    return bool(address and len(address) <= 320 and EMAIL_RE.match(address.strip()))


@dataclass
class Email:
    to: str
    subject: str
    body: str
    html_body: str | None = None


class Notifier(Protocol):
    name: str

    def send(self, email: Email) -> None: ...


@dataclass
class ConsoleNotifier:
    name: str = "console"
    outbox: list[Email] = field(default_factory=list)

    def send(self, email: Email) -> None:
        if not is_valid_email(email.to):
            raise ValueError("invalid_email")
        self.outbox.append(email)
        # Log the subject only: the body may hold personal details.
        logger.info("EMAIL (console) to=%s subject=%s", email.to, email.subject)


class SmtpConfigError(Exception):
    """Raised when real SMTP delivery is required but configuration is missing or invalid."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class SmtpDeliveryError(Exception):
    """Raised when an SMTP send fails, tagged with whether retrying is safe."""

    def __init__(self, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.message = message


def smtp_required(settings: Settings | None = None) -> bool:
    """Real SMTP is mandatory only in production. In development, demo and tests the
    console notifier is allowed (mock mode, CLAUDE.md rule 7): the email is written to the
    server log and the UI says so (delivery_mode "console")."""
    return (settings or get_settings()).app_env == "production"


def validate_smtp_config(settings: Settings | None = None, *, require_smtp: bool = True) -> None:
    """Validate SMTP configuration before queuing/sending real invitation emails."""
    cfg = settings or get_settings()
    if cfg.notifier != "smtp":
        if require_smtp:
            raise SmtpConfigError(
                "smtp_not_configured",
                f"Real SMTP email delivery is required (NOTIFIER=smtp), "
                f"but NOTIFIER is currently '{cfg.notifier}'.",
            )
        return
    if not cfg.smtp_host or not cfg.smtp_host.strip():
        raise SmtpConfigError("smtp_missing_host", "SMTP_HOST is not configured.")
    if not (1 <= cfg.smtp_port <= 65535):
        raise SmtpConfigError("smtp_invalid_port", "SMTP_PORT must be between 1 and 65535.")
    if not is_valid_email(cfg.mail_from):
        raise SmtpConfigError(
            "smtp_invalid_sender",
            "MAIL_FROM must be a valid email address for SMTP delivery.",
        )
    has_user = bool(cfg.smtp_username.strip())
    has_pass = bool(cfg.smtp_password.get_secret_value())
    if has_user != has_pass:
        raise SmtpConfigError(
            "smtp_incomplete_credentials",
            "Both SMTP_USERNAME and SMTP_PASSWORD must be configured together.",
        )
    host_lower = cfg.smtp_host.strip().lower()
    if host_lower not in ("localhost", "127.0.0.1", "::1") and not (has_user and has_pass):
        raise SmtpConfigError(
            "smtp_missing_credentials",
            "SMTP_USERNAME and SMTP_PASSWORD are required for external SMTP servers.",
        )


def _classify_smtp_error(exc: Exception) -> SmtpDeliveryError:
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return SmtpDeliveryError(
            "SMTP authentication failed. Verify SMTP_USERNAME and SMTP_PASSWORD.",
            retryable=False,
        )
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        return SmtpDeliveryError("Recipient address refused by SMTP server.", retryable=False)
    if isinstance(exc, smtplib.SMTPSenderRefused):
        return SmtpDeliveryError("Sender address refused by SMTP server.", retryable=False)
    if isinstance(exc, smtplib.SMTPResponseException):
        retryable = 400 <= exc.smtp_code < 500
        return SmtpDeliveryError(
            f"SMTP server error ({exc.smtp_code}).",
            retryable=retryable,
        )
    if isinstance(
        exc,
        smtplib.SMTPServerDisconnected | smtplib.SMTPConnectError | TimeoutError | OSError,
    ):
        return SmtpDeliveryError(
            f"Temporary SMTP connection error: {type(exc).__name__}", retryable=True
        )
    return SmtpDeliveryError(str(exc)[:300], retryable=False)


class SmtpNotifier:
    name = "smtp"

    def __init__(
        self,
        host: str,
        port: int,
        sender: str,
        username: str = "",
        password: str = "",
        use_tls: bool = True,
        use_ssl: bool = False,
    ) -> None:
        self.host = host
        self.port = port
        self.sender = sender
        self.username = username
        self.password = password
        self.use_tls = use_tls
        self.use_ssl = use_ssl

    def _build_message(self, email: Email) -> EmailMessage:
        if not is_valid_email(email.to):
            raise SmtpDeliveryError("invalid_email", retryable=False)
        msg = EmailMessage()
        msg["From"] = self.sender
        msg["To"] = email.to
        msg["Subject"] = email.subject
        msg.set_content(email.body)
        if email.html_body:
            msg.add_alternative(email.html_body, subtype="html")
        return msg

    def _connect(self) -> smtplib.SMTP:
        try:
            if self.use_ssl or self.port == 465:
                smtp: smtplib.SMTP = smtplib.SMTP_SSL(self.host, self.port, timeout=20)
            else:
                smtp = smtplib.SMTP(self.host, self.port, timeout=20)
                if self.use_tls:
                    smtp.starttls()
            if self.username and self.password:
                smtp.login(self.username, self.password)
            return smtp
        except Exception as exc:
            raise _classify_smtp_error(exc) from exc

    @contextmanager
    def open_connection(self) -> Iterator[smtplib.SMTP]:
        smtp = self._connect()
        try:
            yield smtp
        finally:
            with contextlib.suppress(Exception):
                smtp.quit()

    def send_on_connection(self, smtp: smtplib.SMTP, email: Email) -> None:
        msg = self._build_message(email)
        try:
            smtp.send_message(msg)
        except Exception as exc:
            raise _classify_smtp_error(exc) from exc

    def send(self, email: Email) -> None:
        msg = self._build_message(email)
        with self.open_connection() as smtp:
            try:
                smtp.send_message(msg)
            except Exception as exc:
                raise _classify_smtp_error(exc) from exc


@lru_cache
def _cached_console_notifier() -> ConsoleNotifier:
    return ConsoleNotifier()


def get_notifier() -> Notifier:
    settings = get_settings()
    if settings.notifier == "smtp":
        return SmtpNotifier(
            settings.smtp_host,
            settings.smtp_port,
            settings.mail_from,
            username=settings.smtp_username,
            password=settings.smtp_password.get_secret_value(),
            use_tls=settings.smtp_use_tls,
            use_ssl=settings.smtp_use_ssl,
        )
    return _cached_console_notifier()


def safe_email(to: str, subject: str, body: str, html_body: str | None = None) -> Email:
    """Every email goes through here: Aadhaar numbers are masked (CLAUDE.md rule 6)."""
    return Email(
        to=to.strip(),
        subject=mask_aadhaar(subject),
        body=mask_aadhaar(body),
        html_body=mask_aadhaar(html_body) if html_body else None,
    )
