"""PII protection: Aadhaar masking (CLAUDE.md rule 6, SPEC §9).

An Aadhaar number is 12 digits, often printed in groups of 4 ("1234 5678 9012").
We replace the first 8 digits with X and keep the last 4: "XXXX XXXX 9012".

This module is used:
  * by the logging filter below, so no log line can contain a full Aadhaar,
  * by the LLM client, before any text is sent to a model,
  * later by OCR/extraction before anything is stored.
"""

import logging
import re

# 12 digits, optionally split into 4-4-4 by a space or hyphen.
# The look-arounds stop us matching inside longer numbers (e.g. a 16-digit card number).
AADHAAR_PATTERN = re.compile(r"(?<!\d)\d{4}([ -]?)\d{4}\1(\d{4})(?!\d)")


def mask_aadhaar(text: str) -> str:
    """Return `text` with every Aadhaar-like number masked to its last 4 digits."""
    return AADHAAR_PATTERN.sub(lambda m: f"XXXX XXXX {m.group(2)}", text)


def last4(aadhaar: str) -> str:
    """Last 4 digits of an Aadhaar number (the only part we may keep)."""
    digits = re.sub(r"\D", "", aadhaar)
    if len(digits) != 12:
        raise ValueError("Aadhaar must have exactly 12 digits")
    return digits[-4:]


class AadhaarMaskingFilter(logging.Filter):
    """Logging filter that masks Aadhaar numbers in every log record.

    We render the final message (msg % args) first, so numbers passed as
    arguments are masked too, then replace the record's message with the masked one.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        masked = mask_aadhaar(message)
        if masked != message:
            record.msg = masked
            record.args = None
        return True  # never drop the record, only clean it


def install_logging(level: str = "INFO") -> None:
    """Configure root logging with the masking filter on every handler."""
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for handler in logging.getLogger().handlers:
        if not any(isinstance(f, AadhaarMaskingFilter) for f in handler.filters):
            handler.addFilter(AadhaarMaskingFilter())
