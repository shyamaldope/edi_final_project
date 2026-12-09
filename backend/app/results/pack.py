"""Upload pack (SPEC F13): the student's documents resized/compressed to the portal's
file limits and renamed clearly, in one ZIP with a README.

The limits are configuration (PACK_MAX_KB, PACK_MAX_SIDE): the real portal limits
must be checked on the official portal before use. We never upload anything to a
portal (SPEC: no automatic submission).
"""

import io
import zipfile

import cv2
import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.documents.pipeline import page_image
from app.models import Document
from app.results.service import DISCLAIMER, StudentResults, review_text


def compress_jpeg(data: bytes, max_side: int, max_kb: int) -> bytes:
    """Resize so the longer side is <= max_side, then lower JPEG quality until the
    file is <= max_kb (or quality 35, whichever comes first)."""
    decoded = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if decoded is None:
        raise ValueError("not an image")
    image: np.ndarray = decoded
    height, width = image.shape[:2]
    scale = min(1.0, max_side / max(height, width))
    if scale < 1.0:
        image = cv2.resize(
            image, (int(width * scale), int(height * scale)), interpolation=cv2.INTER_AREA
        )
    out = b""
    for quality in range(90, 30, -5):
        ok, buffer = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
        out = buffer.tobytes() if ok else out
        if len(out) <= max_kb * 1024:
            break
    return out


def build_pack(db: Session, user_id: int, results: StudentResults) -> bytes:
    settings = get_settings()
    docs = db.scalars(
        select(Document)
        .where(Document.user_id == user_id, Document.status == "ready")
        .order_by(Document.id)
    ).all()
    lines = [
        "UPLOAD PACK (prepared by the eligibility pre-check)",
        DISCLAIMER,
        "",
        f"File limits used: longest side {settings.pack_max_side}px, at most "
        f"{settings.pack_max_kb} KB. Check the portal's current limits before uploading.",
        "",
        "Files:",
    ]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for index, doc in enumerate(docs, start=1):
            name = f"{index:02d}_{doc.doc_type or 'document'}.jpg"
            if doc.storage_path is None:
                lines.append(f"- {doc.doc_type}: original already deleted (24 h). Upload it again.")
                continue
            page, _ = page_image(doc, 1)
            jpeg = compress_jpeg(page, settings.pack_max_side, settings.pack_max_kb)
            archive.writestr(name, jpeg)
            note = " (page 1 of the PDF)" if doc.mime == "application/pdf" else ""
            lines.append(f"- {name}: {len(jpeg) // 1024} KB{note}")
        lines += ["", "Schemes you may apply for (official links):"]
        for r in results.results:
            if r.status in ("ELIGIBLE", "ELIGIBLE_BUT_DOCUMENT_ISSUES"):
                link = r.official_link or "official link not available in our data"
                lines.append(f"- {r.scheme_name.en}: {link}")
                lines.append(f"  {review_text(results.rules_review.get(r.scheme_id))}")
        lines += ["", DISCLAIMER]
        archive.writestr("README.txt", "\n".join(lines))
    return buffer.getvalue()
