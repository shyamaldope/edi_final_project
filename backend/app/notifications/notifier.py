"""How an email leaves the system (SPEC F16): the `Notifier` interface.

* ConsoleNotifier (default, dev/tests): prints a short line to the log and keeps the
  message in memory (`outbox`), so tests and the demo can show it. No network.
* SmtpNotifier: plain SMTP (Mailpit/MailHog in Docker on port 1025, or a real relay).

Chosen by NOTIFIER=console|smtp. A Gmail-API notifier (gmail.send scope only) would
be one more class with the same `send` method; it is not built.
"""

import logging
import smtplib
from dataclasses import dataclass, field
from email.message import EmailMessage
from functools import lru_cache
from typing import Protocol

from app.core.config import get_settings
from app.core.pii import mask_aadhaar

logger = logging.getLogger(__name__)


@dataclass
class Email:
    to: str
    subject: str
    body: str


class Notifier(Protocol):
    name: str

    def send(self, email: Email) -> None: ...


@dataclass
class ConsoleNotifier:
    name: str = "console"
    outbox: list[Email] = field(default_factory=list)

    def send(self, email: Email) -> None:
        self.outbox.append(email)
        # Log the subject only: the body may hold personal details.
        logger.info("EMAIL (console) to=%s subject=%s", email.to, email.subject)


class SmtpNotifier:
    name = "smtp"

    def __init__(self, host: str, port: int, sender: str) -> None:
        self.host, self.port, self.sender = host, port, sender

    def send(self, email: Email) -> None:
        msg = EmailMessage()
        msg["From"] = self.sender
        msg["To"] = email.to
        msg["Subject"] = email.subject
        msg.set_content(email.body)
        with smtplib.SMTP(self.host, self.port, timeout=10) as smtp:
            smtp.send_message(msg)


@lru_cache
def get_notifier() -> Notifier:
    settings = get_settings()
    if settings.notifier == "smtp":
        return SmtpNotifier(settings.smtp_host, settings.smtp_port, settings.mail_from)
    return ConsoleNotifier()


def safe_email(to: str, subject: str, body: str) -> Email:
    """Every email goes through here: Aadhaar numbers are masked (CLAUDE.md rule 6)."""
    return Email(to=to, subject=mask_aadhaar(subject), body=mask_aadhaar(body))
