"""Journey v2, J5 (Step 8): the strict review gate and the autofill assistant's server
side (one-time codes, per-page fill plans) against the MOCK portal.

The in-page part (fill.js: dry run, fill, undo, exclusions) is tested in the frontend
(src/test/autofill.test.ts, against the same mock pages) and in Playwright.
"""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.applications import autofill
from app.applications.autofill import NEVER_RECORDED, RecordedPage, load_recordings
from app.applications.form_maps import load_form_maps
from app.models import Document, ExtractedField, Role, User
from app.schemes.real_catalogue import load_real_schemes
from tests.conftest import auth_header, login, make_user
from tests.test_applications import CASES, REAL, _passing_persona

MOCK = "http://localhost:5173/mock-portal"
RESEARCHED = sorted(m for m, body in load_form_maps().items() if body.base)
# Valid synthetic answers for the application-only fields (so the fill has values).
APP_ONLY_SAMPLE: dict[str, Any] = {
    "bank_aadhaar_seeded": True,
    "mahadbt_username_ready": True,
    "otr_number": "12345678901234",
    "institution_name": "Synthetic College of Engineering",
    "father_name": "Synthetic Parent",
    "taluka": "Haveli",
    "pincode": "411001",
    "parent_occupation": "Farmer",
    "udid_number": "MH0000000000000",
    "disability_type": "Locomotor",
    "udise_code": "27250100101",
    "hsc_roll_number": "M123456",
    "father_deceased": False,
    "parent_registered_labour": False,
    "parent_marginal_landholder": True,
    "hostel_accommodation_type": "govt_institute",
    "previous_mahadbt_application_id": "MAHADBT-SYN-0001",
}


# Researched schemes that no reference persona passes outright (synthetic).
EXTRA_PERSONAS: dict[str, dict[str, Any]] = {
    "mh_dhe_shahu_fee_ebc": {
        "category": "OPEN",
        "admission_category": "OPEN",
        "annual_family_income": 500000,
        "course_level": "ug",
        "course_stream": "arts",
        "course_year": 2,
    },
}


def _persona(scheme_id: str) -> dict[str, Any]:
    if scheme_id not in EXTRA_PERSONAS:
        return _passing_persona(scheme_id)
    return {**CASES["base"], **EXTRA_PERSONAS[scheme_id]}


def _approved(client: TestClient, db: Session, scheme_id: str) -> dict[str, str]:
    """A student who passed the review gate for one scheme (its documents are left out
    of the scheme here, as in test_applications: document checks are tested apart)."""
    load_real_schemes(db, [REAL[scheme_id].model_copy(update={"required_documents": []})])
    make_user(db, Role.STUDENT, "fill@example.test")
    headers = auth_header(login(client, "fill@example.test"))
    url = f"/api/applications/{scheme_id}"
    assert (
        client.put("/api/profile/answers", json=_persona(scheme_id), headers=headers).status_code
        == 200
    )
    ws = client.get(url, headers=headers).json()
    keys = {f["field"] for s in ws["sections"] for f in s["fields"]}
    draft = {k: v for k, v in APP_ONLY_SAMPLE.items() if k in keys}
    # Known engine quirk (PROGRESS J5 gaps): a field under an "any" branch that is
    # already satisfied is still listed as missing, so the student answers it.
    draft.update({f: _persona(scheme_id).get(f) for f in ws["missing_fields"]})
    assert (
        client.post(url, json={"action": "save_draft", "draft": draft}, headers=headers).status_code
        == 200
    )
    r = client.post(url, json={"action": "approve", "confirm": True}, headers=headers)
    assert r.status_code == 200, client.get(url, headers=headers).json()["blockers"]
    assert r.json()["workspace"]["fill_ready"] is True
    return headers


def _plan(client: TestClient, headers: dict[str, str], scheme_id: str, page: str) -> dict[str, Any]:
    code = client.post(f"/api/applications/{scheme_id}/fill-code", headers=headers)
    assert code.status_code == 200, code.text
    r = client.post("/api/fill", json={"code": code.json()["code"], "url": f"{MOCK}/{page}"})
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------ recordings


def test_recordings_cover_both_base_maps_and_every_researched_scheme_on_the_mock_only() -> None:
    pages = {p.page_id: p for p in load_recordings()}
    assert {"mock_mahadbt_profile", "mock_nsp_otr"} <= set(pages)
    assert {f"mock_scheme_{s}" for s in RESEARCHED} <= set(pages)
    maps = load_form_maps()
    for page in pages.values():
        # Only the local MOCK portal is recorded: no real portal host, nothing owner-recorded.
        assert page.mock and page.recorded_by == "mock_portal" and page.host == "localhost:5173"
        assert page.path.startswith("/mock-portal/")
        keys = {f.form_key for f in page.fields}
        assert not keys & NEVER_RECORDED, page.page_id
        source = (
            maps[page.scheme_id]
            if page.scheme_id
            else maps["mahadbt_base_profile" if page.portal == "MahaDBT" else "nsp_otr_base"]
        )
        assert keys <= {f.key for f in source.fields}, page.page_id
        assert all(f.selector.startswith("#ctl00_") for f in page.fields)


@pytest.mark.parametrize("key", sorted(NEVER_RECORDED))
def test_a_sensitive_field_can_never_be_recorded(key: str) -> None:
    with pytest.raises(ValueError, match="sensitive field recorded"):
        RecordedPage(
            page_id="x",
            host="h",
            path="/p",
            portal="MahaDBT",
            recorded_by="mock_portal",
            mock=True,
            fields=[{"form_key": key, "selector": "#x"}],  # type: ignore[list-item]
        )


def test_the_recordings_file_is_what_the_mock_portal_builder_writes() -> None:
    raw = yaml.safe_load(autofill.RECORDINGS_PATH.read_text(encoding="utf-8"))
    assert all(p["recorded_by"] == "mock_portal" for p in raw["pages"].values())


# ------------------------------------------------------------------ review gate


def test_the_review_gate_blocks_until_every_required_field_is_filled(
    client: TestClient, db: Session
) -> None:
    scheme_id = "mh_obc_post_matric"
    load_real_schemes(db, [REAL[scheme_id].model_copy(update={"required_documents": []})])
    make_user(db, Role.STUDENT, "gate@example.test")
    headers = auth_header(login(client, "gate@example.test"))
    url = f"/api/applications/{scheme_id}"
    client.put("/api/profile/answers", json=_passing_persona(scheme_id), headers=headers)
    ws = client.get(url, headers=headers).json()
    assert ws["blockers"] == ["draft_missing"] and ws["fill_ready"] is False
    r = client.post(url, json={"action": "approve", "confirm": True}, headers=headers)
    assert r.json()["detail"] == {"code": "not_ready"}
    # no code before the review gate
    code = client.post(f"{url}/fill-code", headers=headers)
    assert code.status_code == 409 and code.json()["detail"] == {"code": "review_needed"}
    client.post(
        url, json={"action": "save_draft", "draft": {"bank_aadhaar_seeded": True}}, headers=headers
    )
    # the tick is required
    assert client.post(url, json={"action": "approve"}, headers=headers).status_code == 422
    assert (
        client.post(url, json={"action": "approve", "confirm": True}, headers=headers).status_code
        == 200
    )
    assert client.get(url, headers=headers).json()["fill_ready"] is True
    # any change after approval: stale, no autofill until approved again
    client.post(url, json={"action": "save_draft", "draft": {"taluka": "Haveli"}}, headers=headers)
    ws = client.get(url, headers=headers).json()
    assert ws["approval_stale"] is True and ws["fill_ready"] is False
    assert client.post(f"{url}/fill-code", headers=headers).status_code == 409


def test_the_review_gate_needs_this_schemes_documents_confirmed(
    client: TestClient, db: Session
) -> None:
    scheme_id = "mh_obc_post_matric"
    load_real_schemes(db, [REAL[scheme_id]])
    user = make_user(db, Role.STUDENT, "unconf@example.test")
    headers = auth_header(login(client, "unconf@example.test"))
    url = f"/api/applications/{scheme_id}"
    client.put("/api/profile/answers", json=_passing_persona(scheme_id), headers=headers)

    def add(doc_type: str, field: str, value: Any, sha: str) -> None:
        doc = Document(
            user_id=user.id,
            doc_type=doc_type,
            filename="d.pdf",
            mime="application/pdf",
            size_bytes=1,
            storage_path="x",
            sha256=sha * 64,
            status="ready",
            confirmed=False,
        )
        db.add(doc)
        db.flush()
        db.add(
            ExtractedField(
                document_id=doc.id, name=field, value=value, confidence=0.9, method="ocr"
            )
        )
        db.commit()

    # read but unconfirmed, of a type this scheme does not ask for: does not block
    add("disability_certificate", "disability_percentage", 45, "6")
    assert "unconfirmed_documents" not in client.get(url, headers=headers).json()["blockers"]
    # one this scheme needs: blocks until the student confirms it
    add("income_certificate", "annual_family_income", 150000, "7")
    assert "unconfirmed_documents" in client.get(url, headers=headers).json()["blockers"]


# ------------------------------------------------------------------ codes


def test_a_code_works_once_and_expires(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    scheme_id = "mh_obc_post_matric"
    headers = _approved(client, db, scheme_id)
    code = client.post(f"/api/applications/{scheme_id}/fill-code", headers=headers).json()["code"]
    assert len(code) == 8
    body = {"code": code.lower(), "url": f"{MOCK}/mahadbt-profile.html"}
    assert client.post("/api/fill", json=body).status_code == 200
    assert client.post("/api/fill", json=body).status_code == 404  # used up
    assert client.post("/api/fill", json={**body, "code": "ZZZZZZZZ"}).status_code == 404
    late = client.post(f"/api/applications/{scheme_id}/fill-code", headers=headers).json()["code"]
    user_id, sid, _ = autofill._codes[late]
    autofill._codes[late] = (user_id, sid, datetime.now(UTC) - timedelta(seconds=1))
    assert client.post("/api/fill", json={**body, "code": late}).status_code == 404


# ------------------------------------------------------------------ fill plans


def _check_plan(plan: dict[str, Any], page_id: str) -> None:
    page = next(p for p in load_recordings() if p.page_id == page_id)
    recorded = {f.form_key: f.selector for f in page.fields}
    assert plan["page_id"] == page_id and plan["mock"] is True and plan["reason"] is None
    assert plan["fill"], page_id
    for item in plan["fill"]:
        assert item["form_key"] not in NEVER_RECORDED
        assert item["selector"] == recorded[item["form_key"]]  # only recorded fields
        assert item["value_status"] in ("typed", "from_document", "issuer_signed", "derived")
        assert item["value"] not in (None, "")
    filled = {i["form_key"] for i in plan["fill"]}
    skipped = {s["form_key"]: s["reason"] for s in plan["skipped"]}
    # every recorded field is either filled or reported as skipped, with a reason
    assert set(recorded) <= filled | set(skipped), page_id


@pytest.mark.parametrize("scheme_id", RESEARCHED)
def test_the_fill_plan_for_the_profile_page_and_the_schemes_own_page(
    client: TestClient, db: Session, scheme_id: str
) -> None:
    headers = _approved(client, db, scheme_id)
    portal = REAL[scheme_id].catalogue.portal  # type: ignore[union-attr]
    profile_page, profile_id = (
        ("nsp-otr.html", "mock_nsp_otr")
        if portal == "NSP"
        else ("mahadbt-profile.html", "mock_mahadbt_profile")
    )
    _check_plan(_plan(client, headers, scheme_id, profile_page), profile_id)
    _check_plan(
        _plan(client, headers, scheme_id, f"scheme-{scheme_id}.html"), f"mock_scheme_{scheme_id}"
    )
    # another portal's page, another scheme's page and an unrecorded page fill nothing
    other = "mahadbt-profile.html" if portal == "NSP" else "nsp-otr.html"
    assert _plan(client, headers, scheme_id, other)["reason"] == "other_portal"
    another = next(s for s in RESEARCHED if s != scheme_id and REAL[s].catalogue.portal == portal)  # type: ignore[union-attr]
    assert _plan(client, headers, scheme_id, f"scheme-{another}.html")["reason"] == "other_scheme"
    for real in (
        "https://mahadbt.maharashtra.gov.in/SchemeData/SchemeData",
        "https://scholarships.gov.in/fresh/newstdRegfrmInstruction",
    ):
        code = client.post(f"/api/applications/{scheme_id}/fill-code", headers=headers).json()[
            "code"
        ]
        plan = client.post("/api/fill", json={"code": code, "url": real}).json()
        assert plan["fill"] == [] and plan["reason"] == "page_not_recorded"


def test_a_value_that_is_not_confirmed_is_never_in_a_fill_plan(
    client: TestClient, db: Session
) -> None:
    """A document read after approval but not confirmed: its value is not in the draft,
    so the plan still carries what the student typed."""
    scheme_id = "mh_obc_post_matric"
    headers = _approved(client, db, scheme_id)
    user = db.query(User).filter(User.email == "fill@example.test").one()
    typed = _persona(scheme_id)["annual_family_income"]
    doc = Document(
        user_id=user.id,
        doc_type="income_certificate",
        filename="i.pdf",
        mime="application/pdf",
        size_bytes=1,
        storage_path="x",
        sha256="5" * 64,
        status="ready",
        confirmed=False,
    )
    db.add(doc)
    db.flush()
    db.add(
        ExtractedField(
            document_id=doc.id,
            name="annual_family_income",
            value=typed + 1,
            confidence=0.9,
            method="ocr",
        )
    )
    db.commit()
    plan = _plan(client, headers, scheme_id, "mahadbt-profile.html")
    income = next(i for i in plan["fill"] if i["form_key"] == "annual_family_income")
    assert (income["value"], income["value_status"]) == (typed, "typed")
    assert all(i["value_status"] != "candidate" for i in plan["fill"])


def test_every_recorded_selector_is_on_its_mock_page_exactly_once() -> None:
    import re
    from pathlib import Path

    public = Path(__file__).resolve().parents[2] / "frontend" / "public"
    if not public.exists():
        pytest.skip("frontend not present")
    for page in load_recordings():
        html = (public / page.path.lstrip("/")).read_text(encoding="utf-8")
        assert "MOCK PORTAL" in html, page.page_id
        for f in page.fields:
            ids = re.findall(rf'id="{re.escape(f.selector[1:])}"', html)
            assert len(ids) == 1, (page.page_id, f.selector)
