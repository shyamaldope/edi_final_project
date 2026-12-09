"""REAL Gemini smoke test: one synthetic Marathi income certificate, read by the live API.

This is the only place in the repo that calls the real Gemini API. Everything else
(`make test`) is mocked and works offline (CLAUDE.md rule 7).

    # PowerShell, from the repo root (the key is read from the environment / .env only)
    $env:GEMINI_API_KEY = "<your key>"
    backend\\.venv\\Scripts\\python.exe scripts\\gemini_smoke.py

    # or as a pytest test
    $env:RUN_REAL_GEMINI = "1"; cd backend
    .venv\\Scripts\\python.exe -m pytest tests/test_gemini.py -k real

What it does: draws a SYNTHETIC Marathi income certificate (no real person), runs the
same steps as an upload (OCR -> redacted page image -> Gemini -> grounding ->
normalisation) and compares the result with the values it printed. Costs one request.
The key is never printed; only the reader info, fields and pass/fail are shown.
"""

import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import get_settings  # noqa: E402
from app.documents import ai_reader  # noqa: E402
from app.documents.extract import extract_document  # noqa: E402
from app.documents.ocr import OcrPage  # noqa: E402
from app.ingestion.parsing import ocr_available  # noqa: E402
from app.llm.client import LLMClient  # noqa: E402
from app.llm.providers import GeminiProvider  # noqa: E402

# What the synthetic certificate prints, and what the reader must return.
EXPECTED = {
    "annual_family_income": 185000,
    "financial_year": "2025-26",
    "district": "पुणे",
}
LINES = [
    "महाराष्ट्र शासन (नमुना / SYNTHETIC SAMPLE)",
    "उत्पन्नाचे प्रमाणपत्र",
    "नाव : प्रिया सुनील पाटील",
    "जिल्हा : पुणे",
    "आर्थिक वर्ष : २०२५-२६",
    "वार्षिक उत्पन्न : रुपये १,८५,०००/-",
    "दिनांक : १५/०४/२०२६",
    "तहसीलदार, हवेली (नमुना)",
]
FONTS = [
    "C:/Windows/Fonts/Nirmala.ttc",
    "C:/Windows/Fonts/mangal.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansDevanagari-Regular.ttf",
]


def certificate_image() -> np.ndarray:
    """The synthetic certificate as a BGR image (PIL; Devanagari font needed)."""
    from PIL import Image, ImageDraw, ImageFont

    font_path = next((f for f in FONTS if Path(f).exists()), None)
    if font_path is None:
        raise SystemExit("No Devanagari font found (tried: " + ", ".join(FONTS) + ")")
    font = ImageFont.truetype(font_path, 34)
    page = Image.new("RGB", (1240, 900), "white")
    draw = ImageDraw.Draw(page)
    for i, line in enumerate(LINES):
        draw.text((80, 70 + i * 95), line, fill="black", font=font)
    rgb = np.array(page)
    return rgb[:, :, ::-1].copy()


def smoke() -> dict[str, Any]:
    settings = get_settings()
    key = settings.gemini_api_key.get_secret_value()
    if not key:
        return {"ok": False, "error": "GEMINI_API_KEY is not set (nothing was sent)"}
    image = certificate_image()
    if ocr_available():
        from app.documents.ocr import ocr_image

        pages = [ocr_image(image)]
    else:  # no local OCR: Gemini reads the image alone
        pages = [
            OcrPage(page=1, width=image.shape[1], height=image.shape[0], method="ocr", lines=[])
        ]
    images = ai_reader.page_images("income_certificate", "image/png", pages, image=image)
    provider = GeminiProvider(key, model=settings.gemini_model, timeout_s=settings.gemini_timeout_s)
    calls: list[Any] = []
    client = LLMClient(provider=provider, call_logger=calls.append, max_retries=1)
    result = extract_document(pages, client, images=images)
    got = {f.name: f.value for f in result.fields}
    checks = {name: got.get(name) == want for name, want in EXPECTED.items()}
    call = calls[-1] if calls else None
    return {
        "ok": result.info.get("fallback") is None and all(checks.values()),
        "model": settings.gemini_model,
        "doc_type": result.doc_type,
        "info": result.info,
        "checks": checks,
        "fields": [
            {"name": f.name, "value": f.value, "method": f.method, "confidence": f.confidence}
            for f in result.fields
        ],
        "latency_ms": getattr(call, "latency_ms", None),
        "tokens": [getattr(call, "input_tokens", None), getattr(call, "output_tokens", None)],
    }


if __name__ == "__main__":
    report = smoke()
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    print("REAL GEMINI API SMOKE TEST (synthetic document)")
    print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    sys.exit(0 if report["ok"] else 1)
