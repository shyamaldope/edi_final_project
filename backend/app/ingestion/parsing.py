"""Turn a GR PDF into page texts (SPEC F15).

1. PyMuPDF reads the PDF's text layer (fast and exact for digital GRs).
2. A page with (almost) no text is a scan: we render it to an image and run OCR.
   RapidOCR (offline ONNX models, from the optional `[ml]` extra) is used; it reads
   English/Latin script only. Marathi scans need Tesseract with `mar` data, which is
   not wired yet (see PROGRESS.md known gaps).
"""

import logging
from dataclasses import dataclass, field
from typing import Any

import pymupdf

from app.core.config import get_settings

logger = logging.getLogger(__name__)

MIN_TEXT_CHARS = 20  # fewer characters than this on a page = treat it as a scan
OCR_DPI = 200


@dataclass
class PageText:
    page: int  # 1-based, as people count pages
    text: str
    method: str  # "text_layer" | "ocr" | "empty"
    ocr_confidence: float | None = None
    lines: list[str] = field(default_factory=list)


class OcrUnavailableError(Exception):
    pass


_ocr_engine: Any = None


def _rapidocr() -> Any:
    """Load RapidOCR once (model loading takes about a second)."""
    global _ocr_engine
    if _ocr_engine is None:
        try:
            from rapidocr_onnxruntime import RapidOCR  # noqa: PLC0415 (optional extra)
        except ImportError as exc:
            raise OcrUnavailableError('OCR needs the [ml] extra: pip install -e ".[ml]"') from exc
        _ocr_engine = RapidOCR()
    return _ocr_engine


def ocr_available() -> bool:
    if get_settings().ocr_engine == "none":
        return False
    try:
        _rapidocr()
    except OcrUnavailableError:
        return False
    return True


def ocr_image(image: bytes) -> tuple[list[str], float | None]:
    """OCR one image (PNG/JPEG bytes). Returns text lines (top to bottom) and mean
    confidence."""
    result, _ = _rapidocr()(image)
    if not result:
        return [], None
    # Each item: [box (4 points), text, score]. Sort by the top-left y, then x.
    items = sorted(result, key=lambda r: (round(r[0][0][1] / 10), r[0][0][0]))
    lines = [str(r[1]) for r in items]
    confidence = float(sum(float(r[2]) for r in items) / len(items))
    return lines, confidence


def _page_image(page: pymupdf.Page) -> bytes:
    pix = page.get_pixmap(dpi=OCR_DPI, colorspace=pymupdf.csRGB, alpha=False)
    png: bytes = pix.tobytes("png")  # type: ignore[no-untyped-call]
    return png


def parse_pdf(data: bytes) -> list[PageText]:
    pages: list[PageText] = []
    with pymupdf.open(stream=data, filetype="pdf") as doc:  # type: ignore[no-untyped-call]
        for index, page in enumerate(doc, start=1):
            text = page.get_text("text")
            lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
            if len("".join(lines)) >= MIN_TEXT_CHARS:
                pages.append(PageText(index, "\n".join(lines), "text_layer", lines=lines))
                continue
            if not ocr_available():
                logger.warning("Page %d looks scanned but OCR is not available", index)
                pages.append(PageText(index, "\n".join(lines), "empty", lines=lines))
                continue
            ocr_lines, confidence = ocr_image(_page_image(page))
            pages.append(PageText(index, "\n".join(ocr_lines), "ocr", confidence, ocr_lines))
    return pages


def parse_text(data: bytes) -> list[PageText]:
    """Plain-text GRs (one page; a form-feed character starts a new page)."""
    pages = data.decode("utf-8", errors="replace").split("\f")
    out = []
    for index, raw in enumerate(pages, start=1):
        lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        out.append(PageText(index, "\n".join(lines), "text_layer", lines=lines))
    return out


def parse_document(data: bytes, mime: str) -> list[PageText]:
    if mime == "application/pdf":
        return parse_pdf(data)
    if mime.startswith("text/"):
        return parse_text(data)
    raise ValueError(f"Unsupported GR file type: {mime}")
