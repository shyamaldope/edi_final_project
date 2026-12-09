"""Phase 5: cross-document consistency, name matching, Secure QR (SPEC F3-F5)."""

from datetime import date
from pathlib import Path

import cv2
import numpy as np
import pytest
import qrcode
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.orm import Session

from app.consistency.checker import DocView, FieldView, check_documents
from app.consistency.names import char_diff, compare_names, to_latin
from app.consistency.secure_qr import (
    QrError,
    build_test_payload,
    check_qr,
    parse_payload,
)
from app.rules.profile import Trust
from tests.test_documents import _student, _upload, fake_ocr, image_bytes  # noqa: F401

AS_OF = date(2026, 12, 6)  # financial year 2026-27; 2025-26 is still accepted

# ------------------------------------------------------------------ names


@pytest.mark.parametrize(
    ("a", "b", "verdict", "reason"),
    [
        ("Priya Sunil Patil", "Priya Sunil Patil", "match", "exact"),
        ("PRIYA SUNIL PATIL", "Priya Sunil Patil", "match", "case_spacing"),
        ("Kum. Priya Sunil Patil", "Priya Sunil Patil", "match", "titles"),
        ("Patil Priya Sunil", "Priya Sunil Patil", "match", "word_order"),
        ("प्रिया सुनील पाटील", "Priya Sunil Patil", "match", "script"),
        ("P. S. Patil", "Priya Sunil Patil", "minor", "initials"),
        ("Priya Patil", "Priya Sunil Patil", "minor", "missing_middle"),
        ("Priya Sunil Pattil", "Priya Sunil Patil", "minor", "spelling"),
        ("Priya Sunil Pawar", "Priya Sunil Patil", "major", "different"),
        ("Mahesh Sachin Bhosale", "Ramesh Sachin Bhosale", "major", "different"),
    ],
)
def test_compare_names(a: str, b: str, verdict: str, reason: str) -> None:
    result = compare_names(a, b)
    assert (result.verdict, result.reason) == (verdict, reason)


def test_transliteration_and_char_diff() -> None:
    assert to_latin("पाटील") == "pATIl".lower()
    left, right = char_diff("Priya Patil", "Priya Pawar")
    assert ("equal", "Priya Pa") in left and any(op == "changed" for op, _ in right)


# ------------------------------------------------------------------ checker


def doc(doc_id: int, doc_type: str, method: str = "ocr", **values: object) -> DocView:
    fields = {
        name: FieldView(name=name, value=value, field_id=doc_id * 10 + i, method=method)  # type: ignore[arg-type]
        for i, (name, value) in enumerate(values.items())
    }
    return DocView(id=doc_id, doc_type=doc_type, fields=fields)


def codes(docs: list[DocView], expected: list[str] | None = None) -> dict[str, str]:
    report = check_documents(docs, AS_OF, expected)
    return {i.code: i.severity for i in report.issues}


def test_consistent_documents_have_no_issues() -> None:
    docs = [
        doc(1, "aadhaar", name="Priya Sunil Patil", date_of_birth="2005-06-15", gender="female"),
        doc(2, "income_certificate", name="PRIYA SUNIL PATIL", financial_year="2025-26"),
        doc(3, "domicile_certificate", name="प्रिया सुनील पाटील", date_of_birth="2005-06-15"),
    ]
    assert codes(docs) == {}


def test_mismatches_point_at_both_documents() -> None:
    docs = [
        doc(1, "aadhaar", name="Priya Sunil Patil", date_of_birth="2005-06-15"),
        doc(2, "caste_certificate", name="Priya Sunil Pawar", date_of_birth="2005-06-16"),
        doc(3, "income_certificate", name="Priya Sunil Pattil", district="Pune"),
        doc(4, "domicile_certificate", district="Nashik"),
    ]
    report = check_documents(docs, AS_OF)
    names = [i for i in report.issues if i.code == "name_mismatch"]
    assert {(i.documents[0].document_id, i.severity) for i in names} == {(2, "fail"), (3, "warn")}
    assert all(i.reference and i.reference.document_id == 1 for i in names)
    fail = next(i for i in names if i.severity == "fail")
    assert fail.detail["diff_document"]  # character diff for the side-by-side view
    assert codes(docs)["date_of_birth_mismatch"] == "fail"
    assert codes(docs)["district_mismatch"] == "warn"
    # Fails are listed first.
    assert report.issues[0].severity == "fail"


def test_validity_checks() -> None:
    docs = [
        doc(1, "income_certificate", financial_year="2023-24", issue_date="2027-01-01"),
        doc(2, "disability_certificate", expiry_date="2026-01-31"),
        doc(3, "caste_certificate", category="OBC"),
    ]
    found = codes(docs, ["aadhaar", "income_certificate"])
    assert found["wrong_financial_year"] == "fail"
    assert found["future_issue_date"] == "fail"
    assert found["expired"] == "fail"
    assert found["caste_validity_missing"] == "warn"
    assert found["missing_document"] == "fail"  # aadhaar
    docs.append(doc(4, "caste_validity_certificate", category="OBC"))
    assert "caste_validity_missing" not in codes(docs)


def test_unread_fields_and_unknown_type_are_warnings() -> None:
    docs = [doc(1, "income_certificate", annual_family_income=None)]
    docs.append(DocView(id=2, doc_type=None, quality_warnings=["glare"]))
    docs[1].quality_warnings = ["glare"]
    found = codes(docs)
    assert found == {"field_not_read": "warn", "unknown_type": "warn", "image_quality": "warn"}


def test_profile_uses_the_most_trusted_value() -> None:
    docs = [
        doc(1, "income_certificate", "typed", name="Priya Patil"),
        doc(2, "caste_certificate", "ocr", name="Priya Sunil Patil", category="OBC"),
        doc(3, "aadhaar", "qr", name="Priya Sunil Patil"),
    ]
    report = check_documents(docs, AS_OF)
    name = report.profile.values["name"]
    assert name.source.trust == Trust.HIGH and name.source.document_id == "3"
    assert report.profile.values["category"].source.trust == Trust.MEDIUM
    # The typed (low trust) value is compared against the QR-verified one.
    issue = next(i for i in report.issues if i.code == "name_mismatch")
    assert issue.reference and issue.reference.document_id == 3
    assert {d.document_id for d in report.profile.documents} == {"1", "2", "3"}


# ------------------------------------------------------------------ Secure QR

QR_FIELDS = {
    "indicator": "3",
    "reference_id": "465820261206101010",
    "name": "Priya Sunil Patil",
    "dob": "15-06-2005",
    "gender": "F",
    "district": "Pune",
    "state": "Maharashtra",
}


def _key_file(tmp_path: Path, key: rsa.RSAPrivateKey, name: str = "pub.pem") -> str:
    path = tmp_path / name
    path.write_bytes(
        key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    )
    return str(path)


def _qr_image(text: str) -> np.ndarray:
    """A clean QR on a white page. Whole pixels per module (box_size), so the
    detector always sees an even grid whatever the payload size."""
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=4, box_size=6)
    qr.add_data(text)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
    page = Image.new("RGB", (img.width + 200, img.height + 200), (255, 255, 255))
    page.paste(img, (100, 100))
    return cv2.cvtColor(np.array(page), cv2.COLOR_RGB2BGR)


@pytest.fixture(scope="module")
def test_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def test_qr_payload_round_trip(test_key: rsa.RSAPrivateKey) -> None:
    data = parse_payload(build_test_payload(QR_FIELDS, test_key))
    assert (data.version, data.name, data.date_of_birth, data.gender, data.aadhaar_last4) == (
        "V2",
        "Priya Sunil Patil",
        "2005-06-15",
        "female",
        "4658",
    )
    with pytest.raises(QrError):
        parse_payload("hello")


def test_qr_verifies_and_compares_printed_fields(
    tmp_path: Path, test_key: rsa.RSAPrivateKey
) -> None:
    image = _qr_image(build_test_payload(QR_FIELDS, test_key))
    printed = {"name": "PRIYA SUNIL PATIL", "date_of_birth": "2005-06-15", "gender": "male"}
    result = check_qr(image, printed, _key_file(tmp_path, test_key))
    assert result.verified and result.aadhaar_last4 == "4658"
    assert result.matches == {"name": True, "date_of_birth": True, "gender": False}
    # Only the result is kept: no decoded name/DOB in what is stored.
    assert "Priya" not in str(result.to_json())


def test_qr_signed_with_another_key_is_rejected(
    tmp_path: Path, test_key: rsa.RSAPrivateKey
) -> None:
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    image = _qr_image(build_test_payload(QR_FIELDS, other))
    result = check_qr(image, {}, _key_file(tmp_path, test_key))
    assert (result.found, result.verified, result.error) == (True, False, "bad_signature")


def test_no_qr_and_no_certificate(tmp_path: Path, test_key: rsa.RSAPrivateKey) -> None:
    blank = np.full((500, 500, 3), 255, np.uint8)
    assert check_qr(blank, {}, None).found is False
    image = _qr_image(build_test_payload(QR_FIELDS, test_key))
    result = check_qr(image, {}, str(tmp_path / "missing.pem"))
    assert (result.verified, result.error) == (False, "no_certificate")


# ------------------------------------------------------------------ API


def test_consistency_api(client: TestClient, db: Session, fake_ocr: None) -> None:  # noqa: F811
    headers = _student(client, db)
    first = _upload(client, headers, image_bytes()).json()
    second = _upload(client, headers, image_bytes()).json()
    # Rule 3: read values are not used until the student confirms the document.
    report = client.get("/api/consistency?as_of=2026-12-06", headers=headers).json()
    assert {i["code"] for i in report["issues"]} == {"not_confirmed"}
    assert "annual_family_income" not in report["profile"]["values"]
    for doc in (first, second):
        client.post(f"/api/documents/{doc['id']}/confirm", headers=headers)
    report = client.get("/api/consistency?as_of=2026-12-06", headers=headers).json()
    assert report["issues"] == []
    assert report["profile"]["values"]["annual_family_income"]["value"] == 240000

    # The student types a different name on the second document.
    fid = next(f["id"] for f in second["fields"] if f["name"] == "name")
    client.patch(
        f"/api/documents/{second['id']}/fields/{fid}",
        json={"value": "Rahul Pawar"},
        headers=headers,
    )
    report = client.get("/api/consistency?as_of=2026-12-06", headers=headers).json()
    issue = next(i for i in report["issues"] if i["code"] == "name_mismatch")
    assert issue["severity"] == "fail"
    assert issue["reference"]["document_id"] == first["id"]  # OCR beats typed
    assert issue["documents"][0]["trust"] == "low"
    assert issue["documents"][0]["bbox"] is not None

    # Two years later the 2025-26 income certificate is too old.
    later = client.get("/api/consistency?as_of=2028-06-01", headers=headers).json()
    assert "wrong_financial_year" in {i["code"] for i in later["issues"]}


def test_consistency_api_is_for_students_only(client: TestClient) -> None:
    assert client.get("/api/consistency").status_code == 401
