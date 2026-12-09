"""Guided profile form and the application preparation journey.

Proves: questions are progressive and only what rules need; approval needs an explicit
confirmation and no blockers; hand-off only after approval; reference numbers and
portal status are only ever entered by the student; local progress and the
government-reported status are separate; a change after approval needs re-approval.
"""

from datetime import date
from typing import Any

import yaml
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import Role
from app.rules.registry import load_registry
from app.schemes.catalog import DATA_DIR, REAL_DIR, load_scheme_files
from app.schemes.real_catalogue import load_real_schemes
from tests.conftest import auth_header, login, make_user

CASES = yaml.safe_load((DATA_DIR / "real_scheme_cases.yaml").read_text(encoding="utf-8"))
REAL = {s.scheme_id: s for s in load_scheme_files(REAL_DIR)}


def _passing_persona(scheme_id: str) -> dict[str, Any]:
    persona = next(
        p for p in CASES["personas"] if p["expect"].get(scheme_id, {}).get("outcome") == "pass"
    )
    values = {**CASES["base"], **persona["profile"]}
    for name in persona.get("drop", []):
        values.pop(name, None)
    registry = load_registry()
    out = {}
    for name, value in values.items():
        spec = registry.get(name)
        if spec is None or spec.derived_from:
            continue
        out[name] = value.isoformat() if isinstance(value, date) else value
    return out


def _fill_required(client: TestClient, url: str, headers: dict[str, str]) -> None:
    """The application-only answer every form requires (review gate)."""
    draft = {"bank_aadhaar_seeded": True}
    r = client.post(url, json={"action": "save_draft", "draft": draft}, headers=headers)
    assert r.status_code == 200, r.text


def _student(client: TestClient, db: Session) -> dict[str, str]:
    make_user(db, Role.STUDENT, "stud@example.test")
    return auth_header(login(client, "stud@example.test"))


def test_profile_form_is_progressive_and_rule_driven(client: TestClient, db: Session) -> None:
    load_real_schemes(db)
    headers = _student(client, db)
    form = client.get("/api/profile/form", headers=headers).json()
    names = {f["field"] for s in form["sections"] for f in s["fields"]}
    assert "annual_family_income" in names and "category" in names
    assert "ssc_percentage" not in names  # only after the education level
    assert "course_stream" not in names  # only after a post-matric course level
    assert form["answered"] == 0 and form["percent"] == 0
    # Education comes first: the level decides which questions are asked.
    assert form["sections"][0]["key"] == "education"
    assert [f["field"] for f in form["sections"][0]["fields"]] == ["course_level"]

    # Conditionally required answers must come with their trigger.
    url = "/api/profile/answers?section=education"
    shown = {"course_level": "ug", "course_year": None, "degree_name": None}  # empty = null
    bad = client.put(url, json=shown, headers=headers)
    assert bad.status_code == 422
    missing = {e["field"] for e in bad.json()["detail"]["errors"] if e["code"] == "required"}
    assert missing == {"course_year", "degree_name"}
    answers = {
        "course_level": "ug",
        "ssc_percentage": 81.5,
        "course_year": 2,
        "degree_name": "B.E.",
    }
    assert client.put(url, json=answers, headers=headers).status_code == 200
    form = client.get("/api/profile/form", headers=headers).json()
    names = {f["field"] for s in form["sections"] for f in s["fields"]}
    assert {"ssc_percentage", "course_stream", "admission_category"} <= names
    assert "passed_ssc" not in names  # implied by studying for a degree
    typed = next(f for s in form["sections"] for f in s["fields"] if f["field"] == "course_level")
    assert typed["source"] == "typed" and not typed["locked"]
    assert form["answered"] == 4 and 0 < form["percent"] < 100


def test_application_journey_never_fakes_submission(client: TestClient, db: Session) -> None:
    scheme_id = "mh_obc_fee_freeship"
    # Document checks are covered elsewhere; here the scheme needs no upload so the
    # journey can be walked with typed answers only.
    no_docs = REAL[scheme_id].model_copy(update={"required_documents": []})
    load_real_schemes(db, [no_docs])
    headers = _student(client, db)
    url = f"/api/applications/{scheme_id}"

    ws = client.get(url, headers=headers).json()
    assert ws["stage"] == "not_started" and "missing_fields" in ws["blockers"]
    assert ws["government_status"] == "not_reported" and ws["official_reference"] is None
    assert client.post(url, json={"action": "approve", "confirm": True}, headers=headers).json()[
        "detail"
    ] == {"code": "not_ready"}
    assert client.post(url, json={"action": "hand_off"}, headers=headers).status_code == 409

    client.put("/api/profile/answers", json=_passing_persona(scheme_id), headers=headers)
    ws = client.get(url, headers=headers).json()
    assert ws["eligibility"] == "ELIGIBLE", ws
    # review gate (J5): every required form field filled
    assert ws["blockers"] == ["draft_missing"]
    _fill_required(client, url, headers)
    ws = client.get(url, headers=headers).json()
    assert ws["can_approve"] and ws["blockers"] == []
    assert all(f["value"] is not None for f in ws["fields"])
    assert ws["manual_checks"] == [u.text for u in REAL[scheme_id].unmapped_conditions]

    # explicit confirmation is required
    no_tick = client.post(url, json={"action": "approve"}, headers=headers)
    assert no_tick.status_code == 422
    done = client.post(url, json={"action": "approve", "confirm": True}, headers=headers)
    assert done.status_code == 200 and done.json()["workspace"]["stage"] == "approved"

    # a reference before hand-off is refused; the app never makes one up
    early = client.post(url, json={"action": "reference", "reference": "ABC123"}, headers=headers)
    assert early.status_code == 409
    handed = client.post(url, json={"action": "hand_off"}, headers=headers).json()
    assert handed["official_link"] == REAL[scheme_id].official_link
    assert handed["workspace"]["stage"] == "handed_off"
    assert handed["workspace"]["official_reference"] is None
    assert handed["workspace"]["government_status"] == "not_reported"

    bad = client.post(url, json={"action": "reference", "reference": "<x>"}, headers=headers)
    assert bad.status_code == 422
    ok = client.post(url, json={"action": "reference", "reference": "MH2026/123"}, headers=headers)
    assert ok.json()["workspace"]["official_reference"] == "MH2026/123"
    status = client.post(
        url,
        json={"action": "government_status", "status": "under_scrutiny", "note": "seen on portal"},
        headers=headers,
    ).json()["workspace"]
    assert status["government_status"] == "under_scrutiny" and status["stage"] == "handed_off"
    events = [h["event"] for h in status["history"]]
    assert events == [
        "started",
        "draft_saved",
        "approved",
        "handed_off",
        "reference_entered",
        "government_status_reported",
    ]
    listed = client.get("/api/applications", headers=headers).json()
    assert listed[0]["scheme_id"] == scheme_id and listed[0]["official_reference"] == "MH2026/123"


def test_changing_details_after_approval_needs_reapproval(client: TestClient, db: Session) -> None:
    scheme_id = "mh_obc_fee_freeship"
    load_real_schemes(db, [REAL[scheme_id].model_copy(update={"required_documents": []})])
    headers = _student(client, db)
    url = f"/api/applications/{scheme_id}"
    answers = _passing_persona(scheme_id)
    client.put("/api/profile/answers", json=answers, headers=headers)
    _fill_required(client, url, headers)
    client.post(url, json={"action": "approve", "confirm": True}, headers=headers)
    # change one value that this scheme's rules use
    ws = client.get(url, headers=headers).json()
    registry = load_registry()
    field = next(
        f["field"]
        for f in ws["fields"]
        if f["source"] == "typed" and (registry.get(f["field"]).values or [None, None])[1:]
    )
    other = next(v for v in registry.get(field).values if v != answers[field])
    changed = {field: other}
    client.put("/api/profile/answers", json=changed, headers=headers)
    ws = client.get(url, headers=headers).json()
    assert ws["approval_stale"] is True
    assert client.post(url, json={"action": "hand_off"}, headers=headers).status_code == 409


def test_real_scheme_with_missing_documents_cannot_be_approved(
    client: TestClient, db: Session
) -> None:
    scheme_id = "mh_obc_fee_freeship"
    load_real_schemes(db, [REAL[scheme_id]])
    headers = _student(client, db)
    client.put("/api/profile/answers", json=_passing_persona(scheme_id), headers=headers)
    ws = client.get(f"/api/applications/{scheme_id}", headers=headers).json()
    assert "documents" in ws["blockers"] and not ws["can_approve"]


def test_applications_are_student_only(client: TestClient, db: Session) -> None:
    make_user(db, Role.REVIEWER, "rev@example.test")
    headers = auth_header(login(client, "rev@example.test"))
    assert client.get("/api/applications", headers=headers).status_code == 403
    assert client.get("/api/profile/form", headers=headers).status_code == 403


def test_save_draft_prefills_and_persists_with_nsp_links(client: TestClient, db: Session) -> None:
    scheme_id = "in_nsp_csss"
    load_real_schemes(db, [REAL[scheme_id].model_copy(update={"required_documents": []})])
    headers = _student(client, db)
    url = f"/api/applications/{scheme_id}"

    ws = client.get(url, headers=headers).json()
    assert ws["portal"] == "NSP"
    assert ws["official_link_is_general"] is True
    assert len(ws["guideline_urls"]) >= 1
    assert ws["preparation_status"] == "missing_information"

    # Save draft with application-only fields + a registry field
    res = client.post(
        url,
        json={
            "action": "save_draft",
            "draft": {
                "institution_name": "COEP Technological University",
                "bank_aadhaar_seeded": True,
                "otr_number": "OTR2026001",
                "annual_family_income": 300000,
            },
        },
        headers=headers,
    )
    assert res.status_code == 200, res.text
    updated = res.json()["workspace"]
    assert updated["draft_data"]["institution_name"] == "COEP Technological University"
    assert updated["draft_data"]["bank_aadhaar_seeded"] is True
    # Reopen and verify persistence + prefill
    reopened = client.get(url, headers=headers).json()
    flat = {f["field"]: f for sec in reopened["sections"] for f in sec["fields"]}
    assert flat["institution_name"]["value"] == "COEP Technological University"
    assert flat["institution_name"]["source"] == "draft"
    assert flat["annual_family_income"]["value"] == 300000
    assert flat["annual_family_income"]["source"] == "typed"
