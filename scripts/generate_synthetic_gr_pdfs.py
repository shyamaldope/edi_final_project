"""Make PDF versions of the synthetic GRs (backend/data/synthetic_grs/*.json).

    python scripts/generate_synthetic_gr_pdfs.py

Writes backend/data/synthetic_grs/pdf/:
  gr_<scheme>.pdf           digital PDF with a text layer (fpdf2)
  gr_<scheme>_scanned.pdf   the same pages as images only (no text layer), slightly
                            rotated and noisy, to exercise the OCR path
Every page says SYNTHETIC. These are not real Government Resolutions.
Deterministic: same input JSON -> same PDFs (fixed seed, fixed creation date).
"""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pymupdf
from fpdf import FPDF
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
GR_DIR = ROOT / "backend" / "data" / "synthetic_grs"
OUT = GR_DIR / "pdf"
SCANNED = {"gr_syn_hostel_allowance", "gr_syn_first_year_merit"}  # scanned variants
FIXED_DATE = datetime(2026, 12, 6, tzinfo=UTC)


def text_pdf(gr: dict) -> bytes:
    pdf = FPDF(format="A4")
    pdf.set_creation_date(FIXED_DATE)
    pdf.set_auto_page_break(auto=True, margin=15)
    for number, lines in enumerate(gr["pages"], start=1):
        pdf.add_page()
        pdf.set_font("Helvetica", "B", 12)
        pdf.multi_cell(0, 7, gr["title"] if number == 1 else f"(page {number}) SYNTHETIC GR")
        pdf.ln(3)
        for line in lines:
            heading = line.endswith(":")
            pdf.set_font("Helvetica", "B" if heading else "", 11)
            pdf.multi_cell(0, 7, line)  # one paragraph per sentence
            pdf.ln(2)
    return bytes(pdf.output())


def scanned_pdf(digital: bytes, seed: int) -> bytes:
    """Rasterise each page, add a small rotation + noise, and rebuild an image PDF."""
    rng = np.random.default_rng(seed)
    out = pymupdf.open()
    with pymupdf.open(stream=digital, filetype="pdf") as doc:
        for page in doc:
            pix = page.get_pixmap(dpi=150, colorspace=pymupdf.csGRAY, alpha=False)
            img = Image.frombytes("L", (pix.width, pix.height), pix.samples)
            img = img.rotate(float(rng.uniform(-1.0, 1.0)), expand=False, fillcolor=255)
            arr = np.asarray(img, dtype=np.int16) + rng.normal(0, 8, (img.height, img.width))
            img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
            png = Path(OUT / "_tmp.jpg")
            img.save(png, quality=60)
            new = out.new_page(width=page.rect.width, height=page.rect.height)
            new.insert_image(new.rect, filename=str(png))
            png.unlink()
    data: bytes = out.tobytes(garbage=3, deflate=True)
    out.close()
    return data


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for i, path in enumerate(sorted(GR_DIR.glob("gr_*.json"))):
        gr = json.loads(path.read_text("utf-8"))
        digital = text_pdf(gr)
        (OUT / f"{gr['doc_id']}.pdf").write_bytes(digital)
        if gr["doc_id"] in SCANNED:
            (OUT / f"{gr['doc_id']}_scanned.pdf").write_bytes(scanned_pdf(digital, seed=2026 + i))
    print(f"Wrote PDFs to {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
