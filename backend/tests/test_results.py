"""Phase 6: results, fix-it roadmap, what-if, benefit summary, report, upload pack."""

import io
import time
import zipfile
from datetime import date

import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.consistency.checker import ConsistencyReport
from app.results.roadmap import apply_fix, build_roadmap, load_guides
from app.results.service import benefit_summary, complete_profile
from app.results.whatif import WhatIfError, WhatIfRequest, what_if
from app.rules.engine import evaluate_all
from app.rules.profile import DocumentIssue, DocumentState, Profile
from app.schemes.catalog import SYNTHETIC_DIR, load_scheme_files
from tests.test_documents import _student, _upload, fake_ocr, image_bytes  # noqa: F401
from tests.test_schemes_api import seed_schemes

AS_OF = date(2026, 12, 6)
SCHEMES = load_scheme_files(SYNTHETIC_DIR)
OBC = "syn_obc_tuition_support"


def obc_student(fy: str = "2026-27", validity: bool = True) -> Profile:
    """An OBC engineering student with every document for the OBC scheme."""
    docs = [
        DocumentState(document_id="1", type="caste_certificate"),
        DocumentState(document_id="2", type="income_certificate", financial_year=fy),
        DocumentState(document_id="3", type="admission_letter"),
    ]
    if validity:
        docs.append(DocumentState(document_id="4", type="caste_validity_certificate"))
    return Profile.from_plain(
        {
            "category": "OBC",
            "annual_family_income": 300000,
            "admission_type": "cap",
            "course_level": "ug",
            "course_stream": "engineering",
            "gender": "female",
        },
        docs,
        method="ocr",
    )


def status(profile: Profile, scheme_id: str = OBC) -> str:
    return next(r.status for r in evaluate_all(SCHEMES, profile, AS_OF) if r.scheme_id == scheme_id)


def roadmap(profile: Profile) -> list:  # type: ignore[type-arg]
    results = evaluate_all(SCHEMES, profile, AS_OF)
    report = ConsistencyReport(issues=[], profile=profile)
    return build_roadmap(SCHEMES, profile, results, report, AS_OF, set())


def test_old_income_certificate_blocks_and_the_fix_unlocks() -> None:
    assert status(obc_student()) == "ELIGIBLE"
    old = obc_student(fy="2023-24")
    assert status(old) == "ELIGIBLE_BUT_DOCUMENT_ISSUES"
    items = roadmap(old)
    first = items[0]
    assert (first.code, first.document_type) == ("wrong_financial_year", "income_certificate")
    assert OBC in first.unlocks and first.unlock_amount >= 15000
    assert first.text["en"]["title"].startswith("Get a new {document}")
    assert set(first.text) == {"en", "mr", "hi"}
    # Official facts we have not verified are marked, never invented (CLAUDE.md rule 2).
    assert first.office == "TODO_VERIFY_FROM_GR"
    assert status(apply_fix(old, "wrong_financial_year", "income_certificate", None, AS_OF)) == (
        "ELIGIBLE"
    )


def test_missing_document_and_missing_value_are_in_the_roadmap() -> None:
    profile = obc_student(validity=False)
    del profile.values["admission_type"]
    items = roadmap(profile)
    found = {(i.code, i.document_type or i.field) for i in items}
    assert ("missing_document", "caste_validity_certificate") in found
    assert ("missing_value", "admission_type") in found
    asked = next(i for i in items if i.code == "missing_value")
    assert asked.unlocks == []  # a value cannot be simulated, only asked


def test_roadmap_orders_by_impact() -> None:
    profile = obc_student(fy="2023-24")
    profile.documents[0].issues = [DocumentIssue(code="image_quality", severity="warn")]
    items = roadmap(profile)
    assert items[0].code == "wrong_financial_year"  # unlocks a scheme
    assert len(items[0].unlocks) >= len(items[-1].unlocks)


def test_every_guide_has_three_languages() -> None:
    for key, guide in load_guides().items():
        for lang in ("en", "mr", "hi"):
            assert guide[lang]["title"] and guide[lang]["steps"], (key, lang)


def test_benefit_summary_only_adds_verified_amounts() -> None:
    results = evaluate_all(SCHEMES, obc_student(), AS_OF)
    summary = benefit_summary(results)
    eligible = [r for r in results if r.status == "ELIGIBLE"]
    assert summary.total_verified == sum(r.benefit_amount or 0 for r in eligible)
    assert all(r.benefit_amount is None or r.benefit_amount > 0 for r in results)


def test_derived_validity_and_typed_answers_never_override_documents() -> None:
    profile = obc_student()
    report = ConsistencyReport(issues=[], profile=profile)
    done = complete_profile(report, {"category": "SC", "is_hosteller": True})
    assert done.values["has_caste_validity"].value is True
    assert done.values["category"].value == "OBC"  # document value kept
    assert done.values["is_hosteller"].source.trust == "low"


def test_what_if_unlocks_and_marks_simulation() -> None:
    profile = obc_student(validity=False)
    result = what_if(
        SCHEMES, profile, WhatIfRequest(add_documents=["caste_validity_certificate"]), AS_OF
    )
    assert result.simulation and OBC in result.unlocked
    locked = what_if(
        SCHEMES, obc_student(), WhatIfRequest(values={"annual_family_income": 900000}), AS_OF
    )
    assert OBC in locked.locked
    with pytest.raises(WhatIfError):
        what_if(SCHEMES, profile, WhatIfRequest(values={"age": 20}), AS_OF)  # derived field
    with pytest.raises(WhatIfError):
        what_if(SCHEMES, profile, WhatIfRequest(values={"category": "XYZ"}), AS_OF)


def test_what_if_is_fast_for_100_schemes() -> None:
    """SPEC F8: < 300 ms for 100 schemes."""
    many = [
        s.model_copy(update={"scheme_id": f"{s.scheme_id}_{i}"}) for i in range(13) for s in SCHEMES
    ][:100]
    started = time.perf_counter()
    what_if(many, obc_student(), WhatIfRequest(values={"annual_family_income": 700000}), AS_OF)
    assert (time.perf_counter() - started) * 1000 < 300


# ------------------------------------------------------------------ API


def test_results_api_flow(client: TestClient, db: Session, fake_ocr: None) -> None:  # noqa: F811
    seed_schemes(db)
    headers = _student(client, db)
    assert _upload(client, headers, image_bytes()).status_code == 201  # income certificate

    data = client.get("/api/results?as_of=2026-12-06", headers=headers).json()
    assert data["disclaimer"] == "Pre-check only. Final verification by the government authority."
    assert len(data["results"]) == 8
    statuses = {r["scheme_id"]: r["status"] for r in data["results"]}
    assert statuses[OBC] == "CANNOT_DECIDE"  # category etc. unknown
    # The education level is asked first; college questions follow once it is known.
    asked = {q["field"] for q in data["questions"]}
    assert "course_level" in asked and "admission_type" not in asked
    client.put("/api/profile/answers", json={"course_level": "ug"}, headers=headers)
    data = client.get("/api/results?as_of=2026-12-06", headers=headers).json()
    question = next(q for q in data["questions"] if q["field"] == "admission_type")
    assert question["type"] == "enum" and "cap" in question["values"]
    codes = {i["code"] for i in data["roadmap"]}
    assert "missing_value" in codes and "missing_document" in codes

    # Typed answers: validated against the field registry.
    bad = client.put("/api/profile/answers", json={"category": "XYZ"}, headers=headers)
    assert bad.status_code == 422
    ok = client.put("/api/profile/answers", json={"admission_type": "cap"}, headers=headers)
    assert ok.json() == {"admission_type": "cap", "course_level": "ug"}

    # What-if: nothing is saved.
    body = {"values": {"category": "OBC", "course_level": "ug"}}
    sim = client.post("/api/results/what-if?as_of=2026-12-06", json=body, headers=headers).json()
    assert sim["simulation"] is True and sim["elapsed_ms"] < 300
    again = client.get("/api/results?as_of=2026-12-06", headers=headers).json()
    assert {r["scheme_id"]: r["status"] for r in again["results"]}[OBC] == "CANNOT_DECIDE"

    # Roadmap progress.
    key = again["roadmap"][0]["key"]
    assert client.post(
        "/api/roadmap/steps", json={"key": key, "done": True}, headers=headers
    ).json() == [key]
    after = client.get("/api/results?as_of=2026-12-06", headers=headers).json()
    assert next(i for i in after["roadmap"] if i["key"] == key)["done"] is True

    # PDF report with the disclaimer on every page.
    pdf = client.get("/api/results/report.pdf", headers=headers)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    with pymupdf.open(stream=pdf.content, filetype="pdf") as doc:  # type: ignore[no-untyped-call]
        texts = [page.get_text() for page in doc]
    assert all("Pre-check only" in t for t in texts)
    assert "Fix-it roadmap" in "".join(texts)

    # Upload pack: compressed images + README with links and the disclaimer.
    pack = client.get("/api/results/upload-pack.zip", headers=headers)
    with zipfile.ZipFile(io.BytesIO(pack.content)) as archive:
        names = archive.namelist()
        readme = archive.read("README.txt").decode()
        image = archive.read("01_income_certificate.jpg")
    assert "README.txt" in names and len(image) <= 500 * 1024
    assert "Pre-check only" in readme


def test_results_are_for_students_only(client: TestClient) -> None:
    assert client.get("/api/results").status_code == 401


def test_gr_page_of_a_published_scheme_is_shown_with_the_quote(
    client: TestClient, db: Session
) -> None:
    from app.ingestion import connectors
    from app.ingestion.pipeline import create_source

    seed_schemes(db)
    pdf_dir = SYNTHETIC_DIR.parent / "synthetic_grs" / "pdf"
    row = connectors.CsvRow(
        doc_id="gr_syn_obc_tuition_support",
        scheme_id=OBC,
        title=None,
        location="gr_syn_obc_tuition_support.pdf",
        synthetic=True,
    )
    create_source(db, connectors.load_csv_row(row, pdf_dir), origin="csv", doc_id=row.doc_id)
    db.commit()
    headers = _student(client, db)
    page = client.get("/api/sources/gr_syn_obc_tuition_support/pages/2", headers=headers)
    assert page.status_code == 200 and page.content.startswith(b"\x89PNG")
    assert client.get("/api/sources/gr_unknown/pages/1", headers=headers).status_code == 404
    assert client.get("/api/sources/gr_syn_obc_tuition_support/pages/2").status_code == 401
