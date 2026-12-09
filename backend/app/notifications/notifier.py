"""How an email leaves the system (SPEC F16): the `Notifier` interface.

* ConsoleNotifier (default, dev/tests): prints a short line to the log and keeps the
  message in memory (`outbox`), so tests and the demo can show it. No network.
* SmtpNotifier: real SMTP with optional STARTTLS/SSL and authentication.

Chosen by NOTIFIER=console|smtp.
"""

import logging
import re
import smtplib
from dataclasses import dataclass, field
from email.message import EmailMessage
from functools import lru_cache
from typing import Protocol

from app.core.config import get_settings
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

    def send(self, email: Email) -> None:
        if not is_valid_email(email.to):
            raise ValueError("invalid_email")
        msg = EmailMessage()
        msg["From"] = self.sender
        msg["To"] = email.to
        msg["Subject"] = email.subject
        msg.set_content(email.body)
        if email.html_body:
            msg.add_alternative(email.html_body, subtype="html")
        if self.use_ssl or self.port == 465:
            with smtplib.SMTP_SSL(self.host, self.port, timeout=15) as smtp:
                if self.username and self.password:
                    smtp.login(self.username, self.password)
                smtp.send_message(msg)
            return
        with smtplib.SMTP(self.host, self.port, timeout=15) as smtp:
            if self.use_tls:
                smtp.starttls()
            if self.username and self.password:
                smtp.login(self.username, self.password)
            smtp.send_message(msg)


@lru_cache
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
    return ConsoleNotifier()


def safe_email(to: str, subject: str, body: str, html_body: str | None = None) -> Email:
    """Every email goes through here: Aadhaar numbers are masked (CLAUDE.md rule 6)."""
    return Email(
        to=to.strip(),
        subject=mask_aadhaar(subject),
        body=mask_aadhaar(body),
        html_body=mask_aadhaar(html_body) if html_body else None,
    )
