"""Gemini document reading: provider, extraction, privacy gate, API journey.

ALL tests in this file are MOCKED: no network, no API key. The Gemini HTTP API is
replaced by an httpx.MockTransport (provider tests) or by a MockProvider returning a
Gemini-shaped answer (extraction / API tests). The one REAL API test is at the end,
marked `real_gemini`, and is skipped unless RUN_REAL_GEMINI=1 and GEMINI_API_KEY are set
(see scripts/gemini_smoke.py).
"""

import json
import os
from datetime import date
from typing import Any

import cv2
import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.documents import ai_reader, pipeline
from app.documents.extract import ReadDocument, ReadField, extract_document
from app.documents.normalize import normalise
from app.documents.ocr import OcrLine, OcrPage
from app.llm.client import LLMClient
from app.llm.gemini_gate import (
    AI_CLOUD_TEXT_VERSION,
    GateDecision,
    age_on,
    confirmed_birth_date,
    gemini_gate,
)
from app.llm.providers import (
    Attachment,
    GeminiProvider,
    MockProvider,
    ProviderUnavailableError,
    get_provider,
    inline_refs,
)
from app.models import AuditLog, Consent, Document, ExtractedField, ProfileAnswer, Role, User
from tests.conftest import make_user
from tests.test_documents import INCOME, _student, _upload, image_bytes, page_of
from tests.test_schemes_api import seed_schemes

KEY = "test-key-not-real"

# ------------------------------------------------------------------ provider (HTTP mocked)


def gemini_reply(text: str, finish: str = "STOP", thought: str | None = None) -> dict[str, Any]:
    parts: list[dict[str, Any]] = [{"text": text}]
    if thought is not None:
        parts.insert(0, {"text": thought, "thought": True})
    return {
        "candidates": [{"content": {"parts": parts}, "finishReason": finish}],
        "usageMetadata": {"promptTokenCount": 120, "candidatesTokenCount": 30},
    }


def provider_with(
    *responses: httpx.Response | Exception,
) -> tuple[GeminiProvider, list[httpx.Request]]:
    """A GeminiProvider whose HTTP calls get the given responses in order."""
    seen: list[httpx.Request] = []
    queue = list(responses)

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    provider = GeminiProvider(KEY, transport=httpx.MockTransport(handler), retry_wait_s=0)
    return provider, seen


SCHEMA = ReadDocument.model_json_schema()


def test_success_sends_key_in_header_schema_and_images() -> None:
    answer = json.dumps({"doc_type": "aadhaar", "readable": True, "language": "en", "fields": []})
    provider, seen = provider_with(httpx.Response(200, json=gemini_reply(answer, thought="hmm")))
    out = provider.complete_json("sys", "user", SCHEMA, [Attachment("image/png", b"\x89PNG..")])
    assert out.text == answer  # the "thought" part is skipped
    assert (out.input_tokens, out.output_tokens) == (120, 30)
    request = seen[0]
    assert request.headers["x-goog-api-key"] == KEY
    assert KEY not in str(request.url)  # never in the URL (URLs end up in logs)
    assert str(request.url).endswith("/models/gemini-3.5-flash-lite:generateContent")
    body = json.loads(request.content)
    config = body["generationConfig"]
    assert config["responseMimeType"] == "application/json" and config["temperature"] == 0
    assert "$defs" not in json.dumps(config["responseJsonSchema"])  # refs inlined
    assert body["contents"][0]["parts"][1]["inlineData"]["mimeType"] == "image/png"
    assert body["systemInstruction"]["parts"][0]["text"] == "sys"


def test_quota_is_not_retried() -> None:
    provider, seen = provider_with(httpx.Response(429, json={"error": {"message": "quota"}}))
    with pytest.raises(ProviderUnavailableError) as err:
        provider.complete_json("s", "u", SCHEMA)
    assert err.value.code == "quota" and len(seen) == 1


@pytest.mark.parametrize(("status", "code"), [(401, "auth"), (403, "auth"), (404, "bad_request")])
def test_http_errors_have_codes(status: int, code: str) -> None:
    provider, _ = provider_with(httpx.Response(status, json={"error": {"message": "x"}}))
    with pytest.raises(ProviderUnavailableError) as err:
        provider.complete_json("s", "u", SCHEMA)
    assert err.value.code == code


def test_server_error_and_timeout_are_retried_once() -> None:
    ok = httpx.Response(200, json=gemini_reply("{}"))
    provider, seen = provider_with(httpx.Response(503), ok)
    assert provider.complete_json("s", "u", SCHEMA).text == "{}" and len(seen) == 2
    provider, seen = provider_with(httpx.ReadTimeout("slow"), httpx.ReadTimeout("slow"))
    with pytest.raises(ProviderUnavailableError) as err:
        provider.complete_json("s", "u", SCHEMA)
    assert err.value.code == "timeout" and len(seen) == 2
    provider, _ = provider_with(httpx.ConnectError("down"), httpx.ConnectError("down"))
    with pytest.raises(ProviderUnavailableError) as err:
        provider.complete_json("s", "u", SCHEMA)
    assert err.value.code == "network"


def test_rejected_schema_is_retried_without_it() -> None:
    bad = httpx.Response(400, json={"error": {"message": "Invalid JSON payload: schema"}})
    provider, seen = provider_with(bad, httpx.Response(200, json=gemini_reply("{}")))
    assert provider.complete_json("s", "u", SCHEMA).text == "{}"
    second = json.loads(seen[1].content)
    assert "responseJsonSchema" not in second["generationConfig"]
    assert "must match this schema" in second["systemInstruction"]["parts"][0]["text"]


def test_blocked_answers() -> None:
    blocked = {"promptFeedback": {"blockReason": "SAFETY"}}
    provider, _ = provider_with(httpx.Response(200, json=blocked))
    with pytest.raises(ProviderUnavailableError) as err:
        provider.complete_json("s", "u", SCHEMA)
    assert err.value.code == "blocked"
    provider, _ = provider_with(httpx.Response(200, json=gemini_reply("", finish="RECITATION")))
    with pytest.raises(ProviderUnavailableError):
        provider.complete_json("s", "u", SCHEMA)
    provider, _ = provider_with(httpx.Response(200, json={"candidates": []}))
    assert provider.complete_json("s", "u", SCHEMA).text == ""  # -> invalid -> fallback


def test_inline_refs_and_config() -> None:
    schema = inline_refs(SCHEMA)
    assert schema["properties"]["fields"]["items"]["properties"]["row"]["type"] == "integer"
    settings = Settings(llm_provider="gemini", gemini_api_key=SecretStr(KEY))
    assert isinstance(get_provider(settings), GeminiProvider)
    with pytest.raises(Exception, match="GEMINI_API_KEY"):
        GeminiProvider("")
    assert KEY not in repr(settings)  # SecretStr: the key is never printed


def test_client_maps_unavailable_and_logs_metadata_only() -> None:
    from app.llm.client import LLMUnavailableError

    logged: list[Any] = []
    provider, _ = provider_with(httpx.Response(429, json={}))
    client = LLMClient(provider=provider, call_logger=logged.append)
    with pytest.raises(LLMUnavailableError) as err:
        extract_with(client, [INCOME], images=[])
    assert err.value.code == "quota"
    assert logged and logged[0].error.startswith("unavailable: quota")


def extract_with(client: LLMClient, pages: list[OcrPage], images: list[Attachment]) -> Any:
    from app.documents.extract import gemini_read, to_rows

    return gemini_read(to_rows(pages), None, client, images)


# ------------------------------------------------------------------ extraction (Gemini mocked)


def fake_gemini(
    doc_type: str, *fields: ReadField, readable: bool = True
) -> tuple[LLMClient, MockProvider]:
    answer = ReadDocument(doc_type=doc_type, readable=readable, language="mr", fields=list(fields))
    provider = MockProvider(model="fake-gemini", responses=[answer.model_dump_json()])
    return LLMClient(provider=provider, max_retries=0), provider


# A Marathi income certificate: the Latin-only OCR reads only the English bits.
MARATHI_OCR = page_of("GOVERNMENT OF MAHARASHTRA", "?? ???? ????", "UID: XXXX XXXX 4658")


def test_marathi_income_read_from_image_is_capped_and_unboxed() -> None:
    client, provider = fake_gemini(
        "income_certificate",
        ReadField(name="name", text="प्रिया सुनील पाटील", row=-1, confidence=0.95),
        ReadField(name="annual_family_income", text="रुपये १.५ लाख", row=-1, confidence=0.9),
        ReadField(name="financial_year", text="२०२५-२६", row=-1, confidence=0.9),
        ReadField(name="district", text="पुणे", row=-1, confidence=0.9),
    )
    image = Attachment("image/png", b"png")
    result = extract_document([MARATHI_OCR], client, doc_type="income_certificate", images=[image])
    values = {f.name: f for f in result.fields}
    assert values["annual_family_income"].value == 150000
    assert values["financial_year"].value == "2025-26"
    assert values["name"].value == "प्रिया सुनील पाटील"  # kept in its own script
    assert all(f.method == "gemini_image" and f.bbox is None for f in result.fields)
    assert all(f.confidence <= 0.7 for f in result.fields)  # image-only: never "sure"
    assert result.info == {
        "reader": "gemini",
        "vision": True,
        "fallback": None,
        "language": "mr",
        "readable": True,
    }
    assert provider.attachments[0] == [image]
    _, user = provider.calls[0]
    assert "<document_data>" in user and "XXXX XXXX 4658" in user


def test_grounded_value_keeps_its_box_and_a_wrong_row_is_dropped() -> None:
    client, _ = fake_gemini(
        "income_certificate",
        ReadField(name="annual_family_income", text="Rs.2,40,000/-", row=5, confidence=0.97),
        ReadField(name="district", text="Nashik", row=4, confidence=0.9),  # row says Pune
        ReadField(name="caste", text="Maratha", row=2, confidence=0.9),  # not an income field
    )
    result = extract_document([INCOME], client, images=[])
    assert [(f.name, f.value, f.method) for f in result.fields] == [
        ("annual_family_income", 240000, "gemini")
    ]
    assert result.fields[0].bbox is not None
    assert result.dropped == ["district"]
    assert result.info["vision"] is False


def test_text_only_mode_drops_image_only_values() -> None:
    """Without images (e.g. Aadhaar) a value with row -1 cannot be checked: dropped."""
    client, _ = fake_gemini(
        "income_certificate",
        ReadField(name="annual_family_income", text="Rs.2,40,000/-", row=5, confidence=0.97),
        ReadField(name="name", text="Someone Else", row=-1, confidence=0.9),
    )
    result = extract_document([INCOME], client, images=[])
    assert [f.name for f in result.fields] == ["annual_family_income"]


def test_full_aadhaar_number_from_gemini_is_masked() -> None:
    client, _ = fake_gemini(
        "income_certificate",
        ReadField(name="name", text="Priya 2345 6789 0123", row=-1, confidence=0.9),
    )
    result = extract_document([MARATHI_OCR], client, images=[Attachment("image/png", b"x")])
    assert result.fields[0].raw_text == "Priya XXXX XXXX 0123"


@pytest.mark.parametrize(
    ("responses", "code"),
    [(["not json"], "invalid_output"), ([], "quota")],
)
def test_failures_fall_back_to_the_local_reader(responses: list[str], code: str) -> None:
    if code == "quota":
        provider: Any = provider_with(httpx.Response(429, json={}))[0]
    else:
        provider = MockProvider(model="fake", responses=responses)
    client = LLMClient(provider=provider, max_retries=0)
    result = extract_document([INCOME], client, images=[Attachment("image/png", b"x")])
    assert result.method == "regex" and result.info["fallback"] == code
    assert result.info["reader"] == "local"
    assert {f.name: f.value for f in result.fields}["annual_family_income"] == 240000


def test_unreadable_answer_falls_back_and_says_so() -> None:
    client, _ = fake_gemini("income_certificate", readable=False)
    result = extract_document([INCOME], client, images=[Attachment("image/png", b"x")])
    assert result.info["fallback"] == "no_fields" and result.info["readable"] is False
    assert result.fields  # the label patterns still found the English values


def test_normaliser_reads_marathi_and_indian_amounts() -> None:
    assert normalise("annual_family_income", "2025-26 : रु. 2,40,000") == 240000
    assert normalise("annual_family_income", "Rs 8 lakhs") == 800000
    assert normalise("annual_family_income", "3.25.000/-") == 325000  # dots as group marks
    assert normalise("annual_family_income", "रुपये १.५ लाख") == 150000
    assert normalise("annual_family_income", "Rs. 2,40,000.00") == 240000
    assert normalise("financial_year", "२०२५-२६") == "2025-26"
    assert normalise("date_of_birth", "१५/०६/२००५") == "2005-06-15"
    assert normalise("category", "इतर मागास वर्ग") == "OBC"
    assert normalise("category", "अनुसूचित जमाती") == "ST"
    assert normalise("gender", "स्त्री") == "female"


# ------------------------------------------------------------------ privacy (what is sent)


def test_aadhaar_card_image_is_never_sent() -> None:
    image = np.full((100, 100, 3), 255, np.uint8)
    assert ai_reader.page_images("aadhaar", "image/png", [INCOME], image=image) == []


def test_lines_with_an_aadhaar_number_are_blacked_out() -> None:
    page = OcrPage(
        page=1,
        width=200,
        height=100,
        method="ocr",
        lines=[OcrLine(text="UID XXXX XXXX 4658", confidence=0.9, box=(0.1, 0.4, 0.6, 0.6))],
    )
    image = np.full((100, 200, 3), 255, np.uint8)
    out = ai_reader.redact(image, page)
    assert out[50, 70].tolist() == [0, 0, 0]  # inside the line: black
    assert out[5, 5].tolist() == [255, 255, 255]  # elsewhere untouched
    assert image[50, 70].tolist() == [255, 255, 255]  # the original is not modified
    sent = ai_reader.page_images("income_certificate", "image/png", [page], image=image)
    decoded = cv2.imdecode(np.frombuffer(sent[0].data, np.uint8), cv2.IMREAD_COLOR)
    assert decoded[50, 70].tolist() == [0, 0, 0]


def test_vision_off_sends_text_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "doc_ai_vision", False)
    image = np.full((100, 100, 3), 255, np.uint8)
    assert ai_reader.page_images("income_certificate", "image/png", [INCOME], image=image) == []


# ------------------------------------------------------------------ API journey (Gemini mocked)


@pytest.fixture
def gemini_on(monkeypatch: pytest.MonkeyPatch) -> list[MockProvider]:
    """Server configured for Gemini; every reading goes to a fake Gemini that answers
    like the real one would for INCOME (OCR) + a Marathi image. Returns the providers."""
    settings = get_settings()
    monkeypatch.setattr(settings, "doc_ai_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", SecretStr(KEY))
    monkeypatch.setattr(settings, "gemini_tier", "paid")  # J1 data-use gate
    monkeypatch.setattr(pipeline, "ocr_image", lambda image, page=1: INCOME)
    made: list[MockProvider] = []

    def fake_client(db: Session) -> LLMClient:
        client, provider = fake_gemini(
            "income_certificate",
            ReadField(name="name", text="PriyaSunilPatil", row=2, confidence=0.95),
            ReadField(name="annual_family_income", text="Rs.2,40,000/-", row=5, confidence=0.95),
            ReadField(name="financial_year", text="2026-27", row=-1, confidence=0.9),
        )
        made.append(provider)
        return client

    monkeypatch.setattr(pipeline, "ai_client", fake_client)
    return made


def _consent_ai(client: TestClient, headers: dict[str, str], granted: bool = True) -> None:
    r = client.post(
        "/api/consents", json={"purpose": "ai_cloud", "granted": granted}, headers=headers
    )
    assert r.status_code == 200, r.text


def _born(client: TestClient, headers: dict[str, str], dob: str = "2000-01-01") -> None:
    """The student types (confirms) a date of birth: the J1 age gate needs 18+."""
    r = client.put("/api/profile/answers", json={"date_of_birth": dob}, headers=headers)
    assert r.status_code == 200, r.text


def test_doc_ai_status_never_shows_the_key(
    client: TestClient, db: Session, gemini_on: list[MockProvider]
) -> None:
    headers = _student(client, db)
    r = client.get("/api/doc-ai", headers=headers)
    assert r.json() == {
        "available": True,
        "vision": True,
        "consented": False,
        "allowed": False,
        "reason": "no_consent",
    }
    assert KEY not in r.text
    _consent_ai(client, headers)
    status = client.get("/api/doc-ai", headers=headers).json()
    assert status["consented"] is True and status["reason"] == "age_unknown"
    _born(client, headers)
    assert client.get("/api/doc-ai", headers=headers).json()["allowed"] is True


def test_without_ai_consent_the_local_reader_is_used(
    client: TestClient, db: Session, gemini_on: list[MockProvider]
) -> None:
    headers = _student(client, db)
    doc = _upload(client, headers, image_bytes()).json()
    assert gemini_on == []  # nothing was sent to Gemini
    assert doc["extract_info"]["reader"] == "local"
    assert doc["extract_info"]["ai_skipped"] == "no_consent"


def test_journey_upload_gemini_confirm_save_recalculate(
    client: TestClient, db: Session, gemini_on: list[MockProvider]
) -> None:
    """Upload -> Gemini extraction -> student fixes/confirms -> saved -> eligibility recomputed."""
    seed_schemes(db)
    headers = _student(client, db)
    _consent_ai(client, headers)
    answers = {
        "category": "OBC",
        "admission_type": "cap",
        "course_level": "ug",
        "course_stream": "engineering",
        "gender": "female",
        "date_of_birth": "2004-05-01",  # 22 on the test date: passes the J1 age gate
    }
    assert client.put("/api/profile/answers", json=answers, headers=headers).status_code == 200

    def obc_status() -> tuple[str, set[str]]:
        data = client.get("/api/results?as_of=2026-12-06", headers=headers).json()
        assert (
            data["disclaimer"] == "Pre-check only. Final verification by the government authority."
        )
        status = {r["scheme_id"]: r["status"] for r in data["results"]}["syn_obc_tuition_support"]
        return status, {q["field"] for q in data["questions"]}

    before, questions = obc_status()
    assert "annual_family_income" in questions

    # 1. Upload: read by (fake) Gemini, the image was sent redacted.
    doc = _upload(client, headers, image_bytes()).json()
    assert len(gemini_on) == 1 and gemini_on[0].attachments[0][0].mime == "image/png"
    assert doc["extract_info"]["reader"] == "gemini" and doc["confirmed"] is False
    fields = {f["name"]: f for f in doc["fields"]}
    assert fields["annual_family_income"]["value"] == 240000
    assert fields["financial_year"]["method"] == "gemini_image"
    assert fields["financial_year"]["bbox"] is None
    assert "district" in doc["missing_fields"]

    # 2. Not confirmed yet: the values do not count (rule 3).
    assert obc_status() == (before, questions)

    # 3. The student types the missing district and corrects the income.
    r = client.post(
        f"/api/documents/{doc['id']}/fields",
        json={"name": "district", "value": "Pune"},
        headers=headers,
    )
    assert r.status_code == 200 and "district" not in r.json()["missing_fields"]
    bad = client.post(
        f"/api/documents/{doc['id']}/fields", json={"name": "caste", "value": "x"}, headers=headers
    )
    assert bad.status_code == 422
    fid = fields["annual_family_income"]["id"]
    r = client.patch(
        f"/api/documents/{doc['id']}/fields/{fid}", json={"value": "Rs. 2,50,000"}, headers=headers
    )
    assert r.status_code == 200

    # 4. Confirm -> saved -> results recalculated from the confirmed values.
    r = client.post(f"/api/documents/{doc['id']}/confirm", headers=headers)
    assert r.json()["confirmed"] is True
    saved = db.get(Document, doc["id"])
    assert saved is not None
    db.refresh(saved)
    assert saved.confirmed and saved.extract_info["reader"] == "gemini"
    assert {f.name: f.value for f in saved.fields}["annual_family_income"] == 250000
    after, questions_after = obc_status()
    assert "annual_family_income" not in questions_after
    assert (before, after) == (
        "CANNOT_DECIDE",
        "ELIGIBLE_BUT_DOCUMENT_ISSUES",
    )  # caste docs missing
    profile = client.get("/api/consistency?as_of=2026-12-06", headers=headers).json()["profile"]
    assert profile["values"]["annual_family_income"]["value"] == 250000
    assert profile["values"]["annual_family_income"]["source"]["trust"] == "low"  # typed


def test_gemini_quota_on_upload_falls_back_and_is_shown(
    client: TestClient, db: Session, gemini_on: list[MockProvider], monkeypatch: pytest.MonkeyPatch
) -> None:
    def quota_client(db: Session) -> LLMClient:
        return LLMClient(provider=provider_with(httpx.Response(429, json={}))[0], max_retries=0)

    monkeypatch.setattr(pipeline, "ai_client", quota_client)
    headers = _student(client, db)
    _consent_ai(client, headers)
    _born(client, headers)
    doc = _upload(client, headers, image_bytes()).json()
    assert doc["status"] == "ready"
    assert doc["extract_info"]["fallback"] == "quota" and doc["extract_info"]["reader"] == "local"
    assert {f["name"]: f["value"] for f in doc["fields"]}["annual_family_income"] == 240000


# ------------------------------------------------------------------ REAL Gemini (opt-in)

real_gemini = pytest.mark.skipif(
    not (
        os.environ.get("RUN_REAL_GEMINI") == "1"
        and get_settings().gemini_api_key.get_secret_value()  # env or backend/.env
    ),
    reason="REAL API test: set RUN_REAL_GEMINI=1 and GEMINI_API_KEY to run it",
)


@real_gemini
def test_real_gemini_reads_a_synthetic_marathi_income_certificate() -> None:
    """Calls the real Gemini API once (costs a little quota). Synthetic data only."""
    report = _smoke_module().smoke()
    assert report["ok"], report


def test_vision_value_pointing_at_a_garbled_ocr_row_is_image_only() -> None:
    """The Latin-only OCR garbles Devanagari: Gemini may name that row. Kept, image-only."""
    client, _ = fake_gemini(
        "income_certificate",
        ReadField(name="financial_year", text="२०२५-२६", row=1, confidence=0.95),
    )
    result = extract_document([MARATHI_OCR], client, images=[Attachment("image/png", b"x")])
    field = result.fields[0]
    assert (field.value, field.method, field.bbox) == ("2025-26", "gemini_image", None)
    assert field.confidence == 0.7


def test_an_aadhaar_number_on_a_certificate_does_not_make_it_an_aadhaar_card() -> None:
    from app.documents.classify import classify

    text = "INCOME CERTIFICATE\nAadhaar No.: XXXX XXXX 1234\nAnnual Income: Rs. 1,00,000"
    assert classify(text).doc_type == "income_certificate"
    assert classify("Government of India\nAadhaar\nXXXX XXXX 1234").doc_type == "aadhaar"
    assert classify("उत्पन्नाचे प्रमाणपत्र आधार क्र. XXXX XXXX 1234").doc_type == "income_certificate"


def test_thinking_level_is_sent_and_dropped_if_the_model_rejects_it() -> None:
    bad = httpx.Response(400, json={"error": {"message": "thinking_level is not supported"}})
    provider, seen = provider_with(bad, httpx.Response(200, json=gemini_reply("{}")))
    provider.thinking = "low"
    assert provider.complete_json("s", "u", SCHEMA).text == "{}"
    first, second = (json.loads(r.content)["generationConfig"] for r in seen)
    assert first["thinkingConfig"] == {"thinkingLevel": "low"}
    assert "thinkingConfig" not in second and provider.thinking == ""


def _smoke_module() -> Any:
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "scripts" / "gemini_smoke.py"
    spec = importlib.util.spec_from_file_location("gemini_smoke", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@real_gemini
@pytest.mark.parametrize("fmt", ["PNG", "PDF"])
def test_real_gemini_api_journey(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch, fmt: str
) -> None:
    """REAL API: upload a synthetic Marathi certificate (image or PDF) -> real Gemini ->
    confirm -> saved -> the confirmed income reaches the eligibility profile."""
    import io as _io

    from PIL import Image

    monkeypatch.setattr(get_settings(), "doc_ai_provider", "gemini")
    monkeypatch.setattr(get_settings(), "gemini_tier", "free_demo")  # synthetic test account
    bgr = _smoke_module().certificate_image()
    buffer = _io.BytesIO()
    Image.fromarray(bgr[:, :, ::-1]).save(buffer, fmt, resolution=150)
    headers = _student(client, db)
    _consent_ai(client, headers)
    _born(client, headers)
    name = "certificate.pdf" if fmt == "PDF" else "certificate.png"
    doc = _upload(client, headers, buffer.getvalue(), name).json()
    assert doc["status"] == "ready", doc
    assert doc["extract_info"]["reader"] == "gemini", doc["extract_info"]
    values = {f["name"]: f["value"] for f in doc["fields"]}
    assert doc["doc_type"] == "income_certificate"
    assert values["annual_family_income"] == 185000 and values["financial_year"] == "2025-26"
    client.post(f"/api/documents/{doc['id']}/confirm", headers=headers)
    report = client.get("/api/consistency?as_of=2026-12-06", headers=headers).json()
    assert report["profile"]["values"]["annual_family_income"]["value"] == 185000


def test_bare_aadhaar_mention_does_not_suppress_image_or_lock_type(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A Marathi certificate whose Latin OCR only reads 'Aadhaar No.' must still send
    its image to Gemini and accept Gemini's visual doc_type classification."""
    garbled_with_aadhaar = OcrPage(
        page=1,
        width=1000,
        height=1400,
        method="ocr",
        lines=[
            OcrLine(text="aR4f a-", confidence=0.4, box=(0.1, 0.1, 0.4, 0.14)),
            OcrLine(text="Aadhaar No: XXXX XXXX 1234", confidence=0.9, box=(0.1, 0.2, 0.6, 0.24)),
        ],
    )
    monkeypatch.setattr(pipeline, "ocr_image", lambda img, page=1: garbled_with_aadhaar)
    gem, seen = fake_gemini(
        "income_certificate",
        ReadField(name="name", text="प्रिया पाटील", row=-1, confidence=0.95),
        ReadField(name="annual_family_income", text="रुपये १,८५,०००/-", row=-1, confidence=0.95),
    )
    settings = get_settings()
    monkeypatch.setattr(settings, "doc_ai_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", SecretStr(KEY))
    monkeypatch.setattr(settings, "gemini_tier", "paid")
    monkeypatch.setattr(pipeline, "ai_client", lambda _db: gem)
    headers = _student(client, db)
    _consent_ai(client, headers)
    _born(client, headers)
    doc = _upload(client, headers, image_bytes()).json()
    assert len(seen.attachments[0]) == 1  # image WAS sent to Gemini
    assert doc["doc_type"] == "income_certificate"
    assert {f["name"]: f["value"] for f in doc["fields"]}["annual_family_income"] == 185000


def test_json_fence_is_stripped_from_llm_response() -> None:
    payload = '{"doc_type": "income_certificate", "readable": true, "language": "en", "fields": []}'
    provider = MockProvider(responses=[f"```json\n{payload}\n```"])
    out = LLMClient(provider=provider).generate(
        "doc_read_gemini",
        ReadDocument,
        variables={
            "doc_types": "income_certificate",
            "fields": "",
            "doc_type": "unknown",
            "document": "",
        },
        prompt_version=2,
    )
    assert out.doc_type == "income_certificate"


def test_default_model_is_gemini_3_5_flash_lite() -> None:
    """Owner decision (2026-12-09, SPEC_VOICE_ASSISTANT decision 6): document extraction
    uses gemini-3.5-flash-lite. Changing the model needs tests and the owner's approval.

    Field defaults are checked (not Settings()), so a local .env cannot hide a change.
    """
    assert Settings.model_fields["gemini_model"].default == "gemini-3.5-flash-lite"
    assert GeminiProvider(KEY).model == "gemini-3.5-flash-lite"


# ------------------------------------------------------------------ J1 data-use gates


@pytest.mark.parametrize(
    ("tier", "consent", "dob", "reason"),
    [
        ("off", True, "2000-01-01", "tier_off"),  # the default: nobody's data goes out
        ("paid", False, "2000-01-01", "no_consent"),
        ("paid", True, None, "age_unknown"),  # unknown age is never assumed to be 18+
        ("paid", True, "2012-03-04", "under_18"),
    ],
)
def test_gemini_is_never_called_when_a_gate_fails(
    client: TestClient,
    db: Session,
    gemini_on: list[MockProvider],
    monkeypatch: pytest.MonkeyPatch,
    tier: str,
    consent: bool,
    dob: str | None,
    reason: str,
) -> None:
    monkeypatch.setattr(get_settings(), "gemini_tier", tier)
    headers = _student(client, db)
    if consent:
        _consent_ai(client, headers)
    if dob:
        _born(client, headers, dob)
    doc = _upload(client, headers, image_bytes()).json()
    assert gemini_on == []  # the fake Gemini was never even created
    assert doc["extract_info"]["reader"] == "local"
    assert doc["extract_info"]["ai_skipped"] == reason
    logged = db.scalars(select(AuditLog).where(AuditLog.action == "gemini.skipped")).all()
    assert [row.details for row in logged] == [{"reason": reason}]


def test_gemini_is_used_only_when_every_gate_passes(
    client: TestClient, db: Session, gemini_on: list[MockProvider]
) -> None:
    headers = _student(client, db)
    _consent_ai(client, headers)
    _born(client, headers, "2000-01-01")
    doc = _upload(client, headers, image_bytes()).json()
    assert len(gemini_on) == 1 and doc["extract_info"]["reader"] == "gemini"
    assert "ai_skipped" not in doc["extract_info"]


def test_old_consent_text_no_longer_counts(
    client: TestClient, db: Session, gemini_on: list[MockProvider]
) -> None:
    """An "ai_cloud" consent given on an older text is shown as not given and asked again."""
    headers = _student(client, db)
    _born(client, headers)
    user = db.scalar(select(User).where(User.email == "student@example.test"))
    assert user is not None
    db.add(Consent(user_id=user.id, purpose="ai_cloud", granted=True, text_version="v1"))
    db.commit()
    consents = {c["purpose"]: c for c in client.get("/api/consents", headers=headers).json()}
    assert consents["ai_cloud"]["granted"] is False
    assert client.get("/api/doc-ai", headers=headers).json()["reason"] == "consent_outdated"
    doc = _upload(client, headers, image_bytes()).json()
    assert gemini_on == [] and doc["extract_info"]["ai_skipped"] == "consent_outdated"
    _consent_ai(client, headers)  # agrees again: saved on the current text
    consents = {c["purpose"]: c for c in client.get("/api/consents", headers=headers).json()}
    assert consents["ai_cloud"] == {
        **consents["ai_cloud"],
        "granted": True,
        "text_version": AI_CLOUD_TEXT_VERSION,
    }


def test_free_demo_tier_allows_only_synthetic_demo_accounts(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "doc_ai_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", SecretStr(KEY))
    monkeypatch.setattr(settings, "gemini_tier", "free_demo")
    today = date(2026, 12, 9)
    for email, expected in [
        ("asha@demo.test", GateDecision(True, "ok")),
        ("someone@gmail.com", GateDecision(False, "not_demo_account")),
    ]:
        user = make_user(db, Role.STUDENT, email=email)
        db.add(
            Consent(
                user_id=user.id,
                purpose="ai_cloud",
                granted=True,
                text_version=AI_CLOUD_TEXT_VERSION,
            )
        )
        db.add(ProfileAnswer(user_id=user.id, field="date_of_birth", value="2001-07-15"))
        db.commit()
        assert gemini_gate(db, user.id, today) == expected


def test_age_gate_uses_only_confirmed_dates_and_the_birthday(db: Session) -> None:
    user = make_user(db, Role.STUDENT)
    # A date of birth read from a document the student has NOT confirmed does not count.
    doc = Document(
        user_id=user.id,
        status="ready",
        filename="x.png",
        mime="image/png",
        size_bytes=1,
        sha256="0" * 64,
    )
    db.add(doc)
    db.flush()
    db.add(ExtractedField(document_id=doc.id, name="date_of_birth", value="1990-01-01"))
    db.commit()
    assert confirmed_birth_date(db, user.id) is None
    doc.confirmed = True
    db.commit()
    assert confirmed_birth_date(db, user.id) == date(1990, 1, 1)
    # 18 on the birthday itself, not the day before.
    assert age_on(date(2008, 12, 9), date(2026, 12, 9)) == 18
    assert age_on(date(2008, 12, 10), date(2026, 12, 9)) == 17


def test_not_configured_server_records_no_skip_reason(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without a Gemini key nothing changes for students: no skip note, no audit row."""
    monkeypatch.setattr(get_settings(), "doc_ai_provider", "local")
    monkeypatch.setattr(pipeline, "ocr_image", lambda image, page=1: INCOME)
    headers = _student(client, db)
    doc = _upload(client, headers, image_bytes()).json()
    assert doc["extract_info"]["reader"] == "local" and "ai_skipped" not in doc["extract_info"]
    assert db.scalars(select(AuditLog).where(AuditLog.action == "gemini.skipped")).all() == []
