"""Phase 4: citizen documents (SPEC F1-F2, §9).

Fast tests use hand-made OCR pages. A few tests run the real offline OCR
(RapidOCR) on synthetic images from backend/eval/docs_synthetic/; they are
skipped if the [ml] extra is not installed.
"""

import io
import json
from datetime import timedelta
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.documents import pipeline, storage
from app.documents.classify import classify
from app.documents.extract import (
    DocExtraction,
    FoundField,
    build_fields,
    extract_document,
    regex_find,
    to_rows,
)
from app.documents.normalize import normalise, parse_course
from app.documents.ocr import OcrLine, OcrPage
from app.documents.quality import check_quality, decode_image
from app.ingestion.parsing import ocr_available
from app.llm.client import LLMClient
from app.llm.providers import MockProvider
from app.models import AuditLog, Document, Role
from app.models.base import utcnow
from tests.conftest import auth_header, login, make_user

DOCS = Path(__file__).resolve().parents[1] / "eval" / "docs_synthetic"
needs_ocr = pytest.mark.skipif(not ocr_available(), reason="needs the [ml] extra (RapidOCR)")


def page_of(*rows: str | tuple[str, ...]) -> OcrPage:
    """A fake OCR page: each row is a string, or a tuple of boxes on the same row."""
    lines = []
    for i, row in enumerate(rows):
        parts = row if isinstance(row, tuple) else (row,)
        for j, text in enumerate(parts):
            x0 = 0.1 + 0.4 * j
            box = (x0, 0.05 + 0.06 * i, x0 + 0.35, 0.09 + 0.06 * i)
            lines.append(OcrLine(text=text, confidence=0.95, box=box))
    return OcrPage(page=1, width=1000, height=1300, method="ocr", lines=lines)


INCOME = page_of(
    "GOVERNMENT OF MAHARASHTRA (SYNTHETIC SAMPLE)",
    "INCOMECERTIFICATE",
    ("Name:", "PriyaSunilPatil"),
    "Father's Name: Sunil Patil",
    "District: Pune",
    "Annual Family Income: Rs.2,40,000/-",
    "Financial Year: 2025-26",
    "Dateoflssue:27/04/2026",
)


def image_bytes(fmt: str = "JPEG", blur: float = 0.0, scale: float = 1.0) -> bytes:
    image = cv2.imread(str(DOCS / "d012_income_certificate.jpg"))
    if blur:
        image = cv2.GaussianBlur(image, (0, 0), blur)
    image = np.clip(image.astype(np.float32) * scale, 0, 255).astype(np.uint8)
    ok, buffer = cv2.imencode(".jpg" if fmt == "JPEG" else ".png", image)
    assert ok
    return buffer.tobytes()


# ------------------------------------------------------------------ normalise


@pytest.mark.parametrize(
    ("field", "raw", "expected"),
    [
        ("annual_family_income", "Rs. 2,40,000/-", 240000),
        ("annual_family_income", "Rs.95,000", 95000),
        ("date_of_birth", "15/06/2005", "2005-06-15"),
        ("issue_date", "31-02-2026", None),  # not a real date
        ("issue_date", "09/0712026", None),  # OCR read "/" as "1": not guessed
        ("category", "Scheduled Caste (SC)", "SC"),
        ("category", "VJNT", "VJNT"),
        ("category", "Other Backward Class", "OBC"),
        ("gender", "Female", "female"),
        ("financial_year", "2025-26", "2025-26"),
        ("financial_year", "2025-27", None),
        ("previous_marks_percentage", "78.40%", 78.4),
        ("course_year", "FirstYear", 1),
        ("institution_type", "Unaided", "unaided"),
        ("admission_type", "CAP (Centralised Admission Process)", "cap"),
        ("is_hosteller", "Yes", True),
        ("domicile_state", "Maharashtra", "MH"),
        ("aadhaar_last4", "XXXX XXXX 4658", "4658"),
        ("name", "PriyaSunilPatil", "Priya Sunil Patil"),
        ("name", "  Priya | Patil : ", "Priya Patil"),
    ],
)
def test_normalise(field: str, raw: str, expected: Any) -> None:
    assert normalise(field, raw) == expected


def test_parse_course() -> None:
    assert parse_course("B.E. (Engineering)") == ("ug", "engineering")
    assert parse_course("M.Sc. (Science)") == ("pg", "science")
    assert parse_course("B.Pharm. (Pharmacy)") == ("ug", "pharmacy")
    assert parse_course("Diploma in Engineering") == ("diploma", "engineering")
    assert parse_course("B.A. (Arts)") == ("ug", "arts")


# ------------------------------------------------------------------ classify + extract


def test_supporting_documents_of_real_schemes_are_recognised() -> None:
    """Real schemes ask for documents that give no rule value (CAP letter, declaration,
    fee receipt...). They must be uploadable as their own type so the check can pass."""
    from app.documents.extract import DOC_FIELDS, SUPPORTING_TYPES

    assert classify("CAP ALLOTMENT LETTER\nSeat allotted").doc_type == "cap_allotment_letter"
    assert classify("FEE RECEIPT\nReceipt No 12\nAmount paid").doc_type == "fee_receipt"
    assert classify("Family Declaration\nNumber of children: 2").doc_type == "family_declaration"
    assert classify("INCOME CERTIFICATE\nAnnual income").doc_type == "income_certificate"
    for doc_type in SUPPORTING_TYPES:
        assert DOC_FIELDS[doc_type] == ["name", "issue_date"]


def test_classify_handles_missing_spaces_and_marathi() -> None:
    assert classify("CASTECERTIFICATE\nCaste:Maratha").doc_type == "caste_certificate"
    assert classify("उत्पन्नाचा दाखला").doc_type == "income_certificate"
    validity = classify("CASTE VALIDITY CERTIFICATE\nScrutiny Committee")
    assert validity.doc_type == "caste_validity_certificate"
    nothing = classify("Hello world")
    assert nothing.doc_type is None and nothing.confidence == 0


def test_rows_merge_boxes_on_one_line() -> None:
    rows = to_rows([INCOME])
    assert rows[2].text == "Name: PriyaSunilPatil"
    assert rows[2].box[0] == pytest.approx(0.1) and rows[2].box[2] == pytest.approx(0.85)


def test_regex_extraction_with_boxes() -> None:
    result = extract_document([INCOME], use_llm=False)
    values = {f.name: f.value for f in result.fields}
    assert result.doc_type == "income_certificate" and result.type_method == "keywords"
    assert values == {
        "name": "Priya Sunil Patil",
        "father_name": "Sunil Patil",
        "district": "Pune",
        "annual_family_income": 240000,
        "financial_year": "2025-26",
        "issue_date": "2026-04-27",
    }
    income = next(f for f in result.fields if f.name == "annual_family_income")
    assert income.raw_text == "Rs.2,40,000/-" and income.page == 1
    assert income.bbox[1] == pytest.approx(0.05 + 0.06 * 5)  # the income row's box


def test_title_row_is_not_read_as_a_field() -> None:
    found = regex_find([(0, "CASTE CERTIFICATE"), (1, "Caste: Maratha")], "caste_certificate")
    assert [(f.name, f.text, f.row) for f in found] == [("caste", "Maratha", 1)]


def test_institution_name_row_is_not_read_as_the_institution_type() -> None:
    """A bonafide certificate names the college ("Institution: ...") and, on another row,
    its type ("Institution Type: Government"). Only the second is the type. (Regression:
    from commit 2cc406b until J6 the name row won, so the type was never read.)"""
    rows = [
        (0, "BONAFIDE CERTIFICATE"),
        (1, "Institution: Demo College of Studies (SYNTHETIC)"),
        (2, "Institution Type: Government"),
    ]
    found = {f.name: f.text for f in regex_find(rows, "bonafide_certificate")}
    assert found["institution_type"] == "Government"
    assert regex_find([(0, "Type of Institution: Aided")], "bonafide_certificate")[0].text == (
        "Aided"
    )
    assert regex_find([(0, "संस्थेचा प्रकार: शासकीय")], "bonafide_certificate")[0].text == ("शासकीय")


def test_fields_limited_to_the_document_type() -> None:
    page = page_of("AADHAAR", "Name: A B", "Annual Family Income: Rs. 1,00,000")
    result = extract_document([page], use_llm=False)
    assert result.doc_type == "aadhaar"
    assert "annual_family_income" not in {f.name for f in result.fields}


def test_mock_llm_path_matches_regex_and_logs_call() -> None:
    logged: list[Any] = []
    result = extract_document([INCOME], client=None, use_llm=True)
    assert result.method == "llm"
    regex = extract_document([INCOME], use_llm=False)
    assert {f.name: f.value for f in result.fields} == {f.name: f.value for f in regex.fields}
    # Through LLMClient: the call is logged with the prompt name.
    from app.documents.extract import default_client

    client = default_client(call_logger=logged.append)
    extract_document([INCOME], client=client)
    assert logged and logged[0].prompt_name == "doc_extract"


def _client_returning(payload: dict[str, Any]) -> tuple[LLMClient, MockProvider]:
    provider = MockProvider(model="fake", responses=[json.dumps(payload)])
    return LLMClient(provider=provider, max_retries=0), provider


def test_llm_value_not_in_its_row_is_dropped() -> None:
    """A hallucinated value (not printed in the row it names) never reaches the user."""
    rows = to_rows([INCOME])
    found = [
        FoundField(name="annual_family_income", text="Rs. 1,00,000", row=5, confidence=0.99),
        FoundField(name="district", text="Pune", row=4, confidence=0.9),
        FoundField(name="financial_year", text="2025-26", row=99, confidence=0.9),
    ]
    fields, dropped = build_fields(found, rows, "income_certificate", "llm")
    assert [f.name for f in fields] == ["district"]
    assert sorted(dropped) == ["annual_family_income", "financial_year"]


def test_llm_classifies_when_keywords_fail_and_sees_wrapped_masked_text() -> None:
    page = page_of("Some unusual header", "Name: Priya Patil", "UID: 1234 5678 9012")
    payload = DocExtraction(
        doc_type="aadhaar",
        fields=[FoundField(name="name", text="Priya Patil", row=1, confidence=0.8)],
    ).model_dump()
    client, provider = _client_returning(payload)
    result = extract_document([page], client=client)
    assert (result.doc_type, result.type_method, result.type_confidence) == ("aadhaar", "llm", 0.6)
    assert [f.value for f in result.fields] == ["Priya Patil"]
    _, user_prompt = provider.calls[0]
    assert "<document_data>" in user_prompt and "XXXX XXXX 9012" in user_prompt
    assert "1234 5678 9012" not in user_prompt


def test_ocr_image_masks_aadhaar_and_uses_page_fractions(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.documents import ocr

    fake = [[[[100, 200], [500, 200], [500, 240], [100, 240]], "Aadhaar No.: 2345 6789 0123", 0.9]]
    monkeypatch.setattr(ocr, "_rapidocr", lambda: lambda rgb: (fake, None))
    page = ocr.ocr_image(np.zeros((400, 1000, 3), dtype=np.uint8))
    assert page.lines[0].text == "Aadhaar No.: XXXX XXXX 0123"
    assert page.lines[0].box == pytest.approx((0.1, 0.5, 0.5, 0.6))


# ------------------------------------------------------------------ quality


def test_quality_blurry_and_dark_fail_good_passes() -> None:
    good = check_quality(decode_image(image_bytes()))
    assert good.ok and not [i for i in good.issues if i.severity == "fail"]
    blurry = check_quality(decode_image(image_bytes(blur=8)))
    assert not blurry.ok and "too_blurry" in [i.code for i in blurry.issues]
    dark = check_quality(decode_image(image_bytes(scale=0.12)))
    assert not dark.ok and "too_dark" in [i.code for i in dark.issues]


def test_quality_glare_and_low_resolution() -> None:
    image = np.full((1300, 1000, 3), 200, dtype=np.uint8)
    cv2.putText(image, "Name: Test", (80, 200), cv2.FONT_HERSHEY_SIMPLEX, 2, (0, 0, 0), 3)
    image[400:900, 300:800] = 255  # big reflection
    report = check_quality(image)
    assert ("glare", "fail") in [(i.code, i.severity) for i in report.issues]
    small = check_quality(cv2.resize(decode_image(image_bytes()), (300, 390)))
    assert "low_resolution" in [i.code for i in small.issues]


def test_sniffing_ignores_file_name() -> None:
    assert pipeline.sniff_mime(b"%PDF-1.7 ...") == "application/pdf"
    assert pipeline.sniff_mime(image_bytes("PNG")) == "image/png"
    assert pipeline.sniff_mime(b"MZ\x90\x00 an exe renamed to .jpg") is None


def test_storage_is_encrypted() -> None:
    path = storage.save_encrypted(b"secret certificate bytes")
    assert b"secret" not in Path(path).read_bytes()
    assert storage.load_decrypted(path) == b"secret certificate bytes"
    storage.delete_file(path)
    assert not Path(path).exists()


# ------------------------------------------------------------------ API


def _student(client: TestClient, db: Session, consent: bool = True) -> dict[str, str]:
    make_user(db, Role.STUDENT)
    headers = auth_header(login(client, "student@example.test"))
    if consent:
        r = client.post(
            "/api/consents", json={"purpose": "check", "granted": True}, headers=headers
        )
        assert r.status_code == 200, r.text
    return headers


def _upload(client: TestClient, headers: dict[str, str], data: bytes, name: str = "doc.jpg") -> Any:
    return client.post("/api/documents", files={"file": (name, io.BytesIO(data))}, headers=headers)


@pytest.fixture
def fake_ocr(monkeypatch: pytest.MonkeyPatch) -> None:
    """Skip the slow real OCR in API tests: every image 'reads' as INCOME."""
    monkeypatch.setattr(pipeline, "ocr_image", lambda image, page=1: INCOME)


def test_upload_needs_consent(client: TestClient, db: Session) -> None:
    headers = _student(client, db, consent=False)
    r = _upload(client, headers, image_bytes())
    assert r.status_code == 403 and r.json()["detail"]["code"] == "consent_required"
    consents = client.get("/api/consents", headers=headers).json()
    assert {c["purpose"]: c["granted"] for c in consents}["check"] is False


def test_upload_refusals(client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    headers = _student(client, db)
    r = _upload(client, headers, b"MZ not an image", "photo.jpg")
    assert r.status_code == 415 and r.json()["detail"]["code"] == "unsupported_type"
    r = _upload(client, headers, image_bytes(blur=8))
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert detail["code"] == "quality_failed"
    assert "too_blurry" in [i["code"] for i in detail["quality"]["issues"]]
    monkeypatch.setattr(pipeline.get_settings(), "doc_max_mb", 0)
    assert _upload(client, headers, image_bytes()).status_code == 413
    assert db.scalars(select(Document)).all() == []  # nothing stored for refused uploads


def test_upload_extract_edit_confirm_delete(
    client: TestClient, db: Session, fake_ocr: None
) -> None:
    headers = _student(client, db)
    r = _upload(client, headers, image_bytes())
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["status"] == "ready" and doc["doc_type"] == "income_certificate"
    assert doc["mime"] == "image/png" and doc["image_available"] and doc["pages"][0]["page"] == 1
    fields = {f["name"]: f for f in doc["fields"]}
    assert fields["annual_family_income"]["value"] == 240000
    assert fields["annual_family_income"]["bbox"] is not None

    # The stored file is encrypted; the API serves the decrypted (cleaned) image.
    stored = db.get(Document, doc["id"])
    assert stored is not None and stored.storage_path is not None
    assert not Path(stored.storage_path).read_bytes().startswith(b"\x89PNG")
    img = client.get(f"/api/documents/{doc['id']}/pages/1", headers=headers)
    assert img.status_code == 200 and img.content.startswith(b"\x89PNG")
    assert img.headers["cache-control"] == "no-store"

    # Edit: typed value is normalised; the OCR value is kept as original_value.
    fid = fields["annual_family_income"]["id"]
    r = client.patch(
        f"/api/documents/{doc['id']}/fields/{fid}", json={"value": "2,50,000"}, headers=headers
    )
    edited = {f["name"]: f for f in r.json()["fields"]}["annual_family_income"]
    assert (edited["value"], edited["original_value"], edited["user_edited"]) == (
        250000,
        240000,
        True,
    )
    bad = client.patch(
        f"/api/documents/{doc['id']}/fields/{fid}", json={"value": "abc"}, headers=headers
    )
    assert bad.status_code == 422

    assert client.post(f"/api/documents/{doc['id']}/confirm", headers=headers).json()["confirmed"]

    # Wrong type -> the user corrects it and fields are extracted again.
    r = client.patch(
        f"/api/documents/{doc['id']}", json={"doc_type": "caste_certificate"}, headers=headers
    )
    assert r.json()["doc_type"] == "caste_certificate" and r.json()["type_method"] == "user"
    assert "annual_family_income" not in {f["name"] for f in r.json()["fields"]}

    assert client.delete(f"/api/documents/{doc['id']}", headers=headers).status_code == 204
    assert not Path(stored.storage_path).exists()
    assert client.get("/api/documents", headers=headers).json() == []
    actions = {a.action for a in db.scalars(select(AuditLog)).all()}
    assert {"consent.grant", "document.upload", "document.delete"} <= actions


def test_other_users_cannot_see_documents(client: TestClient, db: Session, fake_ocr: None) -> None:
    headers = _student(client, db)
    doc_id = _upload(client, headers, image_bytes()).json()["id"]
    make_user(db, Role.STUDENT, "other@example.test")
    other = auth_header(login(client, "other@example.test"))
    assert client.get(f"/api/documents/{doc_id}", headers=other).status_code == 404
    assert client.get(f"/api/documents/{doc_id}/pages/1", headers=other).status_code == 404
    assert client.delete(f"/api/documents/{doc_id}", headers=other).status_code == 404
    make_user(db, Role.INSTITUTE_ADMIN)
    inst = auth_header(login(client, "institute_admin@example.test"))
    assert client.get("/api/documents", headers=inst).status_code == 403


def test_purge_removes_original_after_ttl(client: TestClient, db: Session, fake_ocr: None) -> None:
    headers = _student(client, db)
    doc_id = _upload(client, headers, image_bytes()).json()["id"]
    assert pipeline.purge_expired(db) == 0
    assert pipeline.purge_expired(db, now=utcnow() + timedelta(hours=25)) == 1
    doc = client.get(f"/api/documents/{doc_id}", headers=headers).json()
    assert doc["image_available"] is False and doc["fields"]  # fields stay
    assert client.get(f"/api/documents/{doc_id}/pages/1", headers=headers).status_code == 410


def test_delete_all_my_documents(client: TestClient, db: Session, fake_ocr: None) -> None:
    headers = _student(client, db)
    _upload(client, headers, image_bytes())
    _upload(client, headers, image_bytes())
    assert client.delete("/api/documents", headers=headers).status_code == 204
    assert client.get("/api/documents", headers=headers).json() == []


def test_processing_failure_is_recorded(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(image: Any, page: int = 1) -> OcrPage:
        raise RuntimeError("engine crashed")

    monkeypatch.setattr(pipeline, "ocr_image", boom)
    headers = _student(client, db)
    doc = _upload(client, headers, image_bytes()).json()
    assert (doc["status"], doc["error"]) == ("failed", "processing_failed")


def test_pdf_upload_uses_text_layer(client: TestClient, db: Session) -> None:
    import pymupdf

    pdf = pymupdf.open()
    page = pdf.new_page()
    for i, line in enumerate(
        ["INCOME CERTIFICATE", "Name: Priya Patil", "Annual Family Income: Rs. 3,10,000/-"]
    ):
        page.insert_text((72, 100 + 30 * i), line)
    data = pdf.tobytes()
    headers = _student(client, db)
    doc = _upload(client, headers, data, "cert.pdf").json()
    assert doc["mime"] == "application/pdf" and doc["pages"][0]["page"] == 1
    assert {f["name"]: f["value"] for f in doc["fields"]}["annual_family_income"] == 310000
    img = client.get(f"/api/documents/{doc['id']}/pages/1", headers=headers)
    assert img.content.startswith(b"\x89PNG")


# ------------------------------------------------------------------ real OCR


@needs_ocr
def test_real_ocr_on_synthetic_rotated_income_certificate() -> None:
    data = (DOCS / "d001_income_certificate.jpg").read_bytes()
    from app.documents.ocr import ocr_image
    from app.documents.preprocess import preprocess

    image, steps = preprocess(decode_image(data))
    result = extract_document([ocr_image(image)])
    labels = {
        json.loads(line)["id"]: json.loads(line)
        for line in (DOCS / "labels.jsonl").read_text("utf-8").splitlines()
    }
    truth = labels["d001_income_certificate"]["fields"]
    got = {f.name: f.value for f in result.fields}
    assert result.doc_type == "income_certificate"
    assert got["annual_family_income"] == truth["annual_family_income"]
    assert got["financial_year"] == truth["financial_year"]
    assert all(f.bbox is not None for f in result.fields)


@needs_ocr
def test_real_ocr_upload_end_to_end(client: TestClient, db: Session) -> None:
    headers = _student(client, db)
    doc = _upload(client, headers, (DOCS / "d000_aadhaar.jpg").read_bytes()).json()
    assert doc["doc_type"] == "aadhaar"
    values = {f["name"]: f["value"] for f in doc["fields"]}
    assert values["aadhaar_last4"] and len(values["aadhaar_last4"]) == 4
    stored = db.get(Document, doc["id"])
    assert stored is not None
    ocr_text = json.dumps(stored.ocr)
    import re

    assert not re.search(r"\d{4} \d{4} \d{4}", ocr_text)  # no full Aadhaar stored
    image = Image.open(
        io.BytesIO(client.get(f"/api/documents/{doc['id']}/pages/1", headers=headers).content)
    )
    assert image.width > 500


def test_same_file_twice_is_marked_duplicate(
    client: TestClient, db: Session, fake_ocr: None
) -> None:
    headers = _student(client, db)
    data = image_bytes()
    first = _upload(client, headers, data).json()["id"]
    second = _upload(client, headers, data).json()["id"]
    docs = {d["id"]: d for d in client.get("/api/documents", headers=headers).json()}
    assert docs[first]["duplicate_of"] is None
    assert docs[second]["duplicate_of"] == first


def test_hindi_and_multilingual_classification_and_normalisation() -> None:
    from app.documents.classify import classify
    from app.documents.extract import regex_find
    from app.documents.normalize import normalise, parse_course

    assert classify("आय प्रमाण पत्र\nवार्षिक आय: 1,50,000").doc_type == "income_certificate"
    assert classify("जाति प्रमाण पत्र\nप्रवर्ग: अन्य पिछड़ा वर्ग").doc_type == "caste_certificate"
    assert classify("निवास प्रमाण पत्र").doc_type == "domicile_certificate"
    assert classify("छात्रावास प्रमाण पत्र").doc_type == "hostel_certificate"

    assert normalise("date_of_birth", "2006-11-23") == "2006-11-23"
    assert normalise("issue_date", "15 April 2026") == "2026-04-15"
    assert normalise("issue_date", "१५ एप्रिल २०२६") == "2026-04-15"
    assert normalise("previous_marks_percentage", "512 / 600 (85.33%)") == 85.33
    assert normalise("course_year", "द्वितीय वर्ष") == 2
    assert normalise("institution_type", "शासकीय") == "government"
    assert normalise("institution_type", "विनाअनुदानित") == "unaided"
    assert normalise("admission_type", "केंद्रीभूत प्रवेश प्रक्रिया") == "cap"
    assert normalise("is_hosteller", "Hostel Resident") is True
    assert normalise("is_hosteller", "हाँ") is True
    assert normalise("category", "NT(B)") == "VJNT"
    assert normalise("category", "अराखीव") == "OPEN"
    assert parse_course("बी.टेक अभियांत्रिकी") == ("ug", "engineering")
    assert parse_course("B.Arch") == ("ug", "engineering")

    found = {
        f.name: f.text
        for f in regex_find(
            [
                (0, "1. Student Name: Priya Patil"),
                (1, "वार्षिक आय: रुपये 1,50,000"),
                (2, "Percentage of Marks: 88.50%"),
            ],
            None,
        )
    }
    assert found["name"] == "Priya Patil"
    assert found["annual_family_income"] == "रुपये 1,50,000"
    assert found["previous_marks_percentage"] == "88.50%"


def test_marksheet_multiple_percentages_and_parse_percent() -> None:
    from app.documents.extract import regex_find
    from app.documents.normalize import normalise

    # 4-digit total marks must not be split into 150 + 2
    assert normalise("previous_marks_percentage", "1502 / 1600 %Marks 93.88") == 93.88
    assert normalise("previous_marks_percentage", "%Marks93.88") == 93.88

    # Aggregate label wins over semester/credit percentage
    agg = {
        f.name: f
        for f in regex_find(
            [
                (0, "Semester Percentage: 88.20%"),
                (1, "Total Credits Acquired: 180"),
                (2, "Aggregate Marks Percentage: 91.45%"),
            ],
            "marksheet",
        )
    }
    assert agg["previous_marks_percentage"].text == "91.45%"
    assert agg["previous_marks_percentage"].confidence == 0.9

    # Multiple percentages without an aggregate label are flagged (< 0.8) for confirmation
    ambig = {
        f.name: f
        for f in regex_find(
            [
                (0, "Percentage: 81.00%"),
                (1, "Percentage: 84.00%"),
            ],
            "marksheet",
        )
    }
    assert ambig["previous_marks_percentage"].confidence < 0.8


def test_real_world_income_caste_marksheet_regex_fallback() -> None:
    from app.documents.extract import regex_find

    income_fields = {
        f.name: f.text
        for f in regex_find(
            [
                (0, "INCOME CERTIFICATE"),
                (1, "This is to certify that annual family income is Rs. 1,50,000/-"),
                (2, "for the year 2024-25."),
                (3, "Date: 02/06/2025"),
            ],
            "income_certificate",
        )
    }
    assert income_fields["annual_family_income"] == "1,50,000"
    assert income_fields["financial_year"] == "2024-25"
    assert income_fields["issue_date"] == "02/06/2025"

    caste_fields = {
        f.name: f.text
        for f in regex_find(
            [
                (0, "FormofcertificatetobeissuedtoSociallyandEducationallyBackwardCategorypersons"),
                (1, "ApplicationDate"),
                (2, "25/06/2025"),
            ],
            "caste_certificate",
        )
    }
    assert caste_fields["category"] == "SEBC"

    marksheet_fields = {
        f.name: f.text
        for f in regex_find(
            [
                (0, "Maharashtra State Board of Secondary and Higher Secondary Education"),
                (1, "Higher Secondary Certificate Examination May 2024"),
                (2, "Total Marks 465 / 500"),
                (3, "Percentage 93.00%"),
                (4, "Result PASS"),
            ],
            "marksheet",
        )
    }
    assert marksheet_fields["marks_obtained"] == "465"
    assert marksheet_fields["total_marks"] == "500"
    assert marksheet_fields["previous_marks_percentage"] == "93.00%"
    assert marksheet_fields["result_status"] == "PASS"
    assert marksheet_fields["last_exam_passing_year"] == "2024"

    # Marathi income certificate where RapidOCR reads table numbers & signature block
    marathi_income = {
        f.name: f.text
        for f in regex_find(
            [
                (0, "2025-2026"),
                (1, "75,000"),
                (2, "Date:2026-06-2305:5a"),
                (3, "latur"),
            ],
            "income_certificate",
        )
    }
    assert marathi_income["financial_year"] == "2025-2026"
    assert marathi_income["annual_family_income"] == "75,000"
    assert marathi_income["issue_date"] == "2026-06-23"
    assert marathi_income["district"] == "Latur"

    # Real-world Maharashtra caste certificate prose with dropped spaces
    real_caste = {
        f.name: f.text
        for f in regex_find(
            [
                (0, "FormofcertificatetobeissuedtoSociallyandEducationallyBackwardCategorypersons"),
                (
                    1,
                    "This istocertifty thatShri Dope Shyamal YuvrajDaughter of "
                    "Shri Dope Yuvraj Shamrao",
                ),
                (2, "in the District Latur of the State of Maharashtra belongs to the"),
                (3, "Maratha Caste underthe Government Resolution"),
                (4, "Dated:02/07/2025"),
            ],
            "caste_certificate",
        )
    }
    assert real_caste["name"] == "Dope Shyamal Yuvraj"
    assert real_caste["father_name"] == "Dope Yuvraj Shamrao"
    assert real_caste["caste"] == "Maratha"
    assert real_caste["category"] == "SEBC"
    assert real_caste["district"] == "Latur"
    assert real_caste["issue_date"] == "02/07/2025"

    # Real-world bilingual Aadhaar card OCR output
    real_aadhaar = {
        f.name: f.text
        for f in regex_find(
            [
                (0, "Government of India"),
                (1, "IssueDate:21/02/2014"),
                (2, "Shyamal Yuvraj Dope"),
                (3, "e/DOB:03/04/2007"),
                (4, "F/Female"),
                (5, "XXXX XXXX 4694"),
            ],
            "aadhaar",
        )
    }
    assert real_aadhaar["name"] == "Shyamal Yuvraj Dope"
    assert real_aadhaar["date_of_birth"] == "03/04/2007"
    assert real_aadhaar["gender"] == "Female"
    assert real_aadhaar["aadhaar_last4"] == "4694"


def test_hybrid_pdf_with_short_text_layer_and_image_runs_ocr(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import pymupdf

    from app.documents import ocr as ocr_mod

    pdf = pymupdf.open()
    page = pdf.new_page()
    # Short 30-char text layer + embedded image (like DigiLocker/scanned SSC.pdf)
    page.insert_text((72, 100), "Shyamal Dope Meena Dope")
    page.insert_image(pymupdf.Rect(50, 150, 300, 400), stream=image_bytes())
    data = pdf.tobytes()

    called = {"ocr": 0}

    def fake_ocr_image(_img: Any, page_num: int = 1) -> OcrPage:
        called["ocr"] += 1
        return OcrPage(
            page=page_num,
            width=600,
            height=800,
            method="ocr",
            lines=[
                OcrLine(text="Name: Shyamal Dope", confidence=0.95, box=(0.1, 0.1, 0.5, 0.15)),
                OcrLine(
                    text="Percentage: 92.40%", confidence=0.95, box=(0.1, 0.2, 0.5, 0.25)
                ),
            ],
        )

    monkeypatch.setattr(ocr_mod, "ocr_image", fake_ocr_image)
    pages = ocr_mod.ocr_pdf(data)
    assert called["ocr"] == 1
    assert pages[0].method == "ocr"
    assert any("92.40%" in ln.text for ln in pages[0].lines)


def test_real_world_bonafide_prose_extraction() -> None:
    from app.documents.extract import regex_find
    from app.documents.normalize import normalise, parse_course

    bonafide = {
        f.name: f.text
        for f in regex_find(
            [
                (0, "Vishwakarma Institute of Technology, Pune"),
                (1, "Date: 26-Sep-2025"),
                (2, "This is to certify that Ms.DOPE SHYAMAL YUVRAJ"),
                (3, "in Second Year of BACHELOR OF TECHNOLOGY in Computer"),
                (4, "Science and Engineering (Artificial Intelligence) during the academic"),
                (5, "year 2025-26."),
            ],
            "bonafide_certificate",
        )
    }
    assert bonafide["institution_name"] == "Vishwakarma Institute of Technology"
    assert bonafide["issue_date"] == "26-Sep-2025"
    assert normalise("issue_date", bonafide["issue_date"]) == "2025-09-26"
    assert bonafide["course_year"] == "Second Year"
    assert normalise("course_year", bonafide["course_year"]) == 2
    assert parse_course(bonafide["course"]) == ("ug", "engineering")
