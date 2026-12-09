"""OCR with line bounding boxes (SPEC F2).

Output for every page: text lines, each with a confidence and a box in page
FRACTIONS (x0, y0, x1, y1 between 0 and 1), so the frontend can draw the box on
any image size. Aadhaar numbers are masked in the text before anything is stored
(CLAUDE.md rule 6); the box still points at where the number was printed.

* Images: RapidOCR (offline; Latin script only, see PROGRESS known gaps).
* PDFs: PyMuPDF text layer (exact boxes); scanned pages are rendered and OCR'd.
"""

import cv2
import numpy as np
import pymupdf
from pydantic import BaseModel

from app.core.pii import mask_aadhaar
from app.ingestion.parsing import _rapidocr

Box = tuple[float, float, float, float]


class OcrLine(BaseModel):
    text: str
    confidence: float
    box: Box


class OcrPage(BaseModel):
    page: int
    width: int
    height: int
    method: str  # "ocr" | "text_layer"
    lines: list[OcrLine] = []

    @property
    def text(self) -> str:
        return "\n".join(line.text for line in self.lines)


def _sort_lines(lines: list[OcrLine]) -> list[OcrLine]:
    """Reading order: top to bottom, then left to right for boxes on one row."""
    return sorted(lines, key=lambda ln: (round(ln.box[1] * 60), ln.box[0]))


def ocr_image(image: np.ndarray, page: int = 1) -> OcrPage:
    height, width = image.shape[:2]
    rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    result, _ = _rapidocr()(rgb)  # raises OcrUnavailableError without the [ml] extra
    lines = []
    for points, text, score in result or []:
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        box = (min(xs) / width, min(ys) / height, max(xs) / width, max(ys) / height)
        lines.append(
            OcrLine(text=mask_aadhaar(str(text)), confidence=round(float(score), 3), box=box)
        )
    return OcrPage(page=page, width=width, height=height, method="ocr", lines=_sort_lines(lines))


def ocr_pdf(data: bytes) -> list[OcrPage]:
    pages = []
    with pymupdf.open(stream=data, filetype="pdf") as doc:  # type: ignore[no-untyped-call]
        for index, page in enumerate(doc, start=1):
            w, h = page.rect.width, page.rect.height
            lines = []
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines", []):
                    text = " ".join(span["text"] for span in line["spans"]).strip()
                    if text:
                        x0, y0, x1, y1 = line["bbox"]
                        box = (x0 / w, y0 / h, x1 / w, y1 / h)
                        lines.append(OcrLine(text=mask_aadhaar(text), confidence=1.0, box=box))
            if len("".join(ln.text for ln in lines)) >= 20:
                pages.append(
                    OcrPage(
                        page=index,
                        width=int(w),
                        height=int(h),
                        method="text_layer",
                        lines=_sort_lines(lines),
                    )
                )
                continue
            pix = page.get_pixmap(dpi=200, colorspace=pymupdf.csRGB, alpha=False)
            image = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
            pages.append(ocr_image(cv2.cvtColor(image, cv2.COLOR_RGB2BGR), index))
    return pages


def render_pdf_page(data: bytes, page: int, dpi: int = 110) -> bytes:
    """PNG of one PDF page (110 dpi for the highlight view; more for AI reading)."""
    with pymupdf.open(stream=data, filetype="pdf") as doc:  # type: ignore[no-untyped-call]
        png: bytes = doc[page - 1].get_pixmap(dpi=dpi).tobytes("png")
    return png
