"""When and how a document is sent to Gemini for reading (privacy gate + redaction).

Gemini is used for a document only if ALL of these hold:
  1. DOC_AI_PROVIDER=gemini and GEMINI_API_KEY is set (server configuration);
  2. the student gave the separate "ai_cloud" consent (DPDP: consent per purpose);
Otherwise the offline reader (OCR + label patterns) is used, as before.

What is sent:
  * the OCR rows, with Aadhaar numbers already masked (ocr.py, CLAUDE.md rule 6);
  * page images (if DOC_AI_VISION=true), at most MAX_PAGES, with every OCR line that
    contained an Aadhaar number blacked out. An Aadhaar card itself is NEVER sent as an
    image (text only), because its number is the main content.
Limitation (documented in PROGRESS.md): an Aadhaar number printed ONLY in Devanagari
digits on another document is not found by the Latin-only OCR, so it cannot be blacked
out; the prompt tells Gemini to output only the last 4 digits and the answer is masked again.
"""

import re

import cv2
import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.documents.ocr import OcrPage, render_pdf_page
from app.documents.preprocess import to_png
from app.llm.client import LLMClient, db_call_logger
from app.llm.providers import Attachment, gemini_from_settings
from app.models import Consent

MAX_PAGES = 3
PDF_DPI = 150  # Devanagari needs a bit more resolution than the 110 dpi preview
_MASKED = re.compile(r"XXXX XXXX \d{4}")


def ai_configured() -> bool:
    settings = get_settings()
    return settings.doc_ai_provider == "gemini" and bool(settings.gemini_api_key.get_secret_value())


def ai_consented(db: Session, user_id: int) -> bool:
    row = db.scalar(
        select(Consent)
        .where(
            Consent.user_id == user_id,
            Consent.purpose == "ai_cloud",
            Consent.revoked_at.is_(None),
        )
        .order_by(Consent.id.desc())
    )
    return row is not None and bool(row.granted)


def ai_client(db: Session) -> LLMClient:
    """A Gemini client that logs every call (metadata only) to llm_calls."""
    return LLMClient(provider=gemini_from_settings(get_settings()), call_logger=db_call_logger(db))


def redact(image: np.ndarray, page: OcrPage) -> np.ndarray:
    """Black out every OCR line that held an Aadhaar number (its text is masked)."""
    out = image.copy()
    height, width = out.shape[:2]
    for line in page.lines:
        if _MASKED.search(line.text):
            x0, y0, x1, y1 = line.box
            pad_x, pad_y = 0.01 * width, 0.005 * height
            cv2.rectangle(
                out,
                (int(x0 * width - pad_x), int(y0 * height - pad_y)),
                (int(x1 * width + pad_x), int(y1 * height + pad_y)),
                (0, 0, 0),
                thickness=-1,
            )
    return out


def page_images(
    doc_type: str | None,
    mime: str,
    pages: list[OcrPage],
    image: np.ndarray | None = None,
    pdf_data: bytes | None = None,
) -> list[Attachment]:
    """The redacted page images to send ([] = text only)."""
    if doc_type == "aadhaar" or not get_settings().doc_ai_vision:
        return []
    out: list[Attachment] = []
    if mime == "application/pdf" and pdf_data is not None:
        for page in pages[:MAX_PAGES]:
            png = render_pdf_page(pdf_data, page.page, dpi=PDF_DPI)
            array = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
            if array is None:
                continue
            out.append(Attachment("image/png", to_png(redact(array, page))))
    elif image is not None and pages:
        out.append(Attachment("image/png", to_png(redact(image, pages[0]))))
    return out
