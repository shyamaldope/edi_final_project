"""REAL Gemini document test: every sample through the upload path, against its labels.

    backend\\.venv\\Scripts\\python.exe scripts\\gemini_doc_eval.py            # all samples
    backend\\.venv\\Scripts\\python.exe scripts\\gemini_doc_eval.py income,ncl  # only these ids

Calls the REAL Gemini API (one request per file; GEMINI_API_KEY from backend/.env), so it
is NOT part of `make test` / `make eval`. Samples: backend/eval/docs_gemini (SYNTHETIC,
see scripts/generate_gemini_samples.py) plus the Aadhaar / disability / hostel samples of
backend/eval/docs_synthetic (also SYNTHETIC). No genuine document is used.

Steps per file = what an upload does (pipeline.py): quality check -> preprocess -> OCR ->
keyword classification -> redacted page images -> Gemini -> grounding -> normalisation.
Writes docs/eval_results/gemini_real_docs.json and prints one line per file.
"""

import json
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.consistency.names import compare_names  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.documents import ai_reader  # noqa: E402
from app.documents.classify import classify  # noqa: E402
from app.documents.extract import DOC_FIELDS, extract_document  # noqa: E402
from app.documents.normalize import ascii_digits  # noqa: E402
from app.documents.ocr import ocr_image, ocr_pdf  # noqa: E402
from app.documents.pipeline import DocumentError, check_upload  # noqa: E402
from app.documents.preprocess import preprocess  # noqa: E402
from app.documents.quality import decode_image  # noqa: E402
from app.llm.client import LLMClient  # noqa: E402
from app.llm.providers import gemini_from_settings  # noqa: E402

GEMINI_DIR = ROOT / "backend" / "eval" / "docs_gemini"
SYNTH_DIR = ROOT / "backend" / "eval" / "docs_synthetic"
OUT = ROOT / "docs" / "eval_results" / "gemini_real_docs.json"
PAUSE_S = 4.5  # stay under the free-tier requests-per-minute limit


def samples() -> list[dict[str, Any]]:
    out = []
    labels = json.loads((GEMINI_DIR / "labels.json").read_text("utf-8"))
    for doc_id, label in labels.items():
        for variant in label["variants"]:
            name = {"render_png": f"{doc_id}.png", "render_pdf": f"{doc_id}.pdf"}.get(
                variant,
                f"{doc_id}__{variant}.pdf"
                if variant.endswith("pdf")
                else f"{doc_id}__{variant}.jpg",
            )
            out.append({**label, "id": doc_id, "variant": variant, "file": GEMINI_DIR / name})
    # Older synthetic set: the types the new set does not cover (English, Latin script).
    seen: set[str] = set()
    for line in (SYNTH_DIR / "labels.jsonl").read_text("utf-8").splitlines():
        row = json.loads(line)
        if row["doc_type"] in ("aadhaar", "disability_certificate", "hostel_certificate"):
            if row["doc_type"] in seen or row["expect_reject"]:
                continue
            seen.add(row["doc_type"])
            out.append(
                {
                    "id": row["id"],
                    "doc_type": row["doc_type"],
                    "language": "en",
                    "synthetic": True,
                    "variant": row["condition"],
                    "file": SYNTH_DIR / row["file"],
                    "expected": row["fields"],
                }
            )
    return out


def same(field: str, got: Any, want: Any) -> bool:
    """Names: the app's own name matcher (titles like Mr./कु. and word order do not count,
    exactly as in the cross-document check). Other text: same characters, any digits."""
    if field in ("name", "father_name") and isinstance(want, str) and isinstance(got, str):
        return compare_names(got, want).verdict == "match"
    if isinstance(want, str) and isinstance(got, str):
        squash = lambda s: "".join(ascii_digits(s).lower().split())  # noqa: E731
        return squash(got) == squash(want)
    if isinstance(want, float) and isinstance(got, int | float):
        return abs(float(got) - want) < 0.01
    return bool(got == want)


def run_one(sample: dict[str, Any], client: LLMClient, calls: list[Any]) -> dict[str, Any]:
    data = sample["file"].read_bytes()
    result: dict[str, Any] = {k: sample[k] for k in ("id", "doc_type", "language", "variant")}
    result["file"] = sample["file"].name
    try:
        mime, quality = check_upload(data)
    except DocumentError as exc:
        return {**result, "outcome": f"refused_upload:{exc.code}"}
    if quality is not None and not quality.ok:  # the API refuses these (422), like here
        return {**result, "outcome": "refused_quality:" + ",".join(i.code for i in quality.issues)}
    result["quality_warnings"] = [i.code for i in quality.issues] if quality else []
    image = None
    if mime == "application/pdf":
        pages = ocr_pdf(data)
        pdf_data: bytes | None = data
    else:
        image, _ = preprocess(decode_image(data))
        pages = [ocr_image(image)]
        pdf_data = None
    known = classify(" ".join(p.text for p in pages)).doc_type
    images = ai_reader.page_images(known, mime, pages, image=image, pdf_data=pdf_data)
    before = len(calls)
    started = time.time()
    extraction = extract_document(pages, client, images=images)
    call = calls[-1] if len(calls) > before else None
    got = {f.name: f.value for f in extraction.fields}
    raw = {f.name: f.raw_text for f in extraction.fields}
    expected = sample["expected"]
    checks = {name: same(name, got.get(name), want) for name, want in expected.items()}
    allowed = set(DOC_FIELDS.get(sample["doc_type"], []))
    return {
        **result,
        "outcome": "ok",
        "keyword_type": known,
        "got_type": extraction.doc_type,
        "type_ok": extraction.doc_type == sample["doc_type"],
        "info": extraction.info,
        "images_sent": len(images),
        "checks": checks,
        "wrong": {
            n: {"want": expected[n], "got": got.get(n), "printed": raw.get(n)}
            for n, ok in checks.items()
            if not ok
        },
        "extra": {n: v for n, v in got.items() if n not in expected and n in allowed},
        "methods": sorted({f.method for f in extraction.fields}),
        "seconds": round(time.time() - started, 1),
        "tokens": [getattr(call, "input_tokens", None), getattr(call, "output_tokens", None)],
    }


def main() -> None:
    settings = get_settings()
    if not settings.gemini_api_key.get_secret_value():
        raise SystemExit("GEMINI_API_KEY is not set (nothing sent)")
    calls: list[Any] = []
    client = LLMClient(
        provider=gemini_from_settings(settings), call_logger=calls.append, max_retries=1
    )
    # Optional: comma-separated id prefixes; only those are re-run, other results are kept.
    prefixes = tuple(sys.argv[1].split(",")) if len(sys.argv) > 1 else ("",)
    todo = [s for s in samples() if s["id"].startswith(prefixes)]
    old = json.loads(OUT.read_text("utf-8"))["results"] if OUT.exists() else []
    results = [r for r in old if not r["id"].startswith(prefixes)]
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    for i, sample in enumerate(todo):
        r = run_one(sample, client, calls)
        results.append(r)
        bad = ", ".join(
            f"{n}: want {w['want']!r} got {w['got']!r} ({w['printed']!r})"
            for n, w in r.get("wrong", {}).items()
        )
        print(
            f"{r['id']:<28}{r['variant']:<11}{r['outcome']:<8}"
            f"type={'ok' if r.get('type_ok') else r.get('got_type')} "
            f"fields={sum(r.get('checks', {}).values())}/{len(r.get('checks', {}))} "
            f"{(r.get('info') or {}).get('reader', '')}/{(r.get('info') or {}).get('fallback')} "
            f"{r.get('seconds', '')}s {bad}"
        )
        if i < len(todo) - 1:
            time.sleep(PAUSE_S)
    total = [r for r in results if r["outcome"] == "ok"]
    fields = [ok for r in total for ok in r["checks"].values()]
    summary = {
        "model": settings.gemini_model,
        "thinking": settings.gemini_thinking,
        "files": len(results),
        "read": len(total),
        "gemini_answered": sum(1 for r in total if r["info"].get("fallback") is None),
        "type_accuracy": round(sum(r["type_ok"] for r in total) / max(len(total), 1), 3),
        "field_accuracy": round(sum(fields) / max(len(fields), 1), 3),
        "synthetic_only": True,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        json.dumps(
            {"summary": summary, "results": results}, ensure_ascii=False, indent=2, default=str
        ),
        "utf-8",
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
