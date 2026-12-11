"""Tests for Conversational Voice/Text-to-Application Auto-Fill (/api/intake)."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import Document, ExtractedField, Role, User
from app.schemes.real_catalogue import load_real_schemes
from tests.conftest import auth_header, login, make_user


def _student(client: TestClient, db: Session, email: str = "intake@example.test") -> dict[str, str]:
    load_real_schemes(db)
    make_user(db, Role.STUDENT, email)
    return auth_header(login(client, email))


def test_intake_progressive_questions_and_unconfirmed_docs(client: TestClient, db: Session) -> None:
    headers = _student(client, db, "intake_prog@example.test")
    u = db.query(User).filter_by(email="intake_prog@example.test").one()

    # Unconfirmed document must be surfaced, never auto-applied
    doc = Document(
        user_id=u.id,
        doc_type="income_certificate",
        filename="inc.pdf",
        mime="application/pdf",
        size_bytes=512,
        storage_path="x",
        sha256="1" * 64,
        status="ready",
        confirmed=False,
    )
    db.add(doc)
    db.flush()
    db.add(
        ExtractedField(
            document_id=doc.id,
            name="annual_family_income",
            value=150000,
            confidence=0.95,
            method="llm",
        )
    )
    db.commit()

    plan1 = client.get("/api/intake/next", headers=headers).json()
    assert len(plan1["unconfirmed_documents"]) == 1
    assert plan1["unconfirmed_documents"][0]["fields"]["annual_family_income"] == 150000
    q_fields = [q["field"] for q in plan1["next_questions"]]
    assert "annual_family_income" in q_fields  # still unanswered because doc is unconfirmed

    # Confirm course_level = pre_matric: UG/PG fields must not appear
    res = client.post(
        "/api/intake/confirm",
        headers=headers,
        json={"answers": {"course_level": "pre_matric", "school_class": 5}},
    )
    assert res.status_code == 200
    q_after = [q["field"] for q in res.json()["plan"]["next_questions"]]
    assert "course_level" not in q_after
    assert "school_class" not in q_after
    assert "latest_cgpa" not in q_after


def test_parse_multilingual_and_confirm_into_scheme_draft(client: TestClient, db: Session) -> None:
    headers = _student(client, db, "intake_scheme@example.test")
    u = db.query(User).filter_by(email="intake_scheme@example.test").one()

    # Confirmed income certificate = 168000 (locked)
    doc = Document(
        user_id=u.id,
        doc_type="income_certificate",
        filename="inc_ok.pdf",
        mime="application/pdf",
        size_bytes=512,
        storage_path="y",
        sha256="2" * 64,
        status="ready",
        confirmed=True,
    )
    db.add(doc)
    db.flush()
    db.add(
        ExtractedField(
            document_id=doc.id,
            name="annual_family_income",
            value=168000,
            confidence=0.98,
            method="llm",
        )
    )
    db.commit()

    # 1. Spoken/typed conflict against confirmed document
    p_conflict = client.post(
        "/api/intake/parse",
        headers=headers,
        json={
            "text": "माझे वार्षिक उत्पन्न 2.5 लाख आहे",
            "language": "mr",
            "target_field": "annual_family_income",
        },
    )
    assert p_conflict.status_code == 200
    cands = p_conflict.json()["candidates"]
    assert cands[0]["field"] == "annual_family_income"
    assert cands[0]["value"] == 250000
    assert cands[0]["conflicts_with_document"]["document_value"] == 168000

    # 2. Parse institution_name & confirm directly into mh_dte_shahu_fee_ebc draft
    p_inst = client.post(
        "/api/intake/parse",
        headers=headers,
        json={
            "text": "COEP Technological University",
            "language": "en",
            "target_field": "institution_name",
            "scheme_id": "mh_dte_shahu_fee_ebc",
        },
    )
    assert p_inst.status_code == 200
    assert p_inst.json()["candidates"][0]["value"] == "COEP Technological University"

    # Confirming locked income + new institution_name skips locked income and saves draft
    conf = client.post(
        "/api/intake/confirm",
        headers=headers,
        json={
            "scheme_id": "mh_dte_shahu_fee_ebc",
            "answers": {
                "annual_family_income": 250000,
                "institution_name": "COEP Technological University",
                "course_level": "ug",
                "course_year": 2,
            },
        },
    )
    assert conf.status_code == 200
    body = conf.json()
    assert "annual_family_income" in body["skipped_locked_fields"]
    assert "institution_name" in body["saved_fields"]
    assert body["workspace"]["draft_data"]["institution_name"] == "COEP Technological University"


def test_devanagari_invalid_inputs_approval_and_scheme_isolation(
    client: TestClient, db: Session
) -> None:
    headers = _student(client, db, "intake_edge@example.test")

    # Scenarios 2 & 3: Marathi & Hindi Devanagari combining-mark phrases
    for lang, text, expected_field, expected_val in [
        ("mr", "अभियांत्रिकी पदवी", "course_level", "ug"),
        ("mr", "बारावी", "course_level", "hsc"),
        ("mr", "अनुसूचित जाती", "category", "SC"),
        ("hi", "स्नातक", "course_level", "ug"),
        ("hi", "ओबीसी", "category", "OBC"),
        ("hi", "मेरी आय 1.8 लाख है", "annual_family_income", 180000),
    ]:
        r = client.post(
            "/api/intake/parse",
            headers=headers,
            json={"text": text, "language": lang},
        )
        assert r.status_code == 200
        cands = r.json()["candidates"]
        assert any(c["field"] == expected_field and c["value"] == expected_val for c in cands), (
            lang,
            text,
            cands,
        )

    # Scenario 9: Invalid inputs rejected in parse & confirm
    for target, raw_text, expected_err in [
        ("annual_family_income", "-500", "out_of_range"),
        ("previous_marks_percentage", "105", "out_of_range"),
        ("date_of_birth", "2099-01-01", "invalid_dob"),
        ("academic_year", "2026-29", "invalid_academic_year"),
    ]:
        pr = client.post(
            "/api/intake/parse",
            headers=headers,
            json={"text": raw_text, "language": "en", "target_field": target},
        ).json()
        assert pr["candidates"][0]["valid"] is False
        assert pr["candidates"][0]["error_code"] == expected_err

    assert (
        client.post(
            "/api/intake/confirm", headers=headers, json={"answers": {"age": -5}}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/intake/confirm",
            headers=headers,
            json={"answers": {"date_of_birth": "2099-01-01"}},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/intake/confirm", headers=headers, json={"answers": {"annual_family_income": -1}}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/intake/confirm",
            headers=headers,
            json={"answers": {"previous_marks_percentage": 105}},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/intake/confirm", headers=headers, json={"answers": {"institution_name": "   "}}
        ).status_code
        == 422
    )

    # Scenarios 12, 13 & 14: Persist profile + scheme draft, verify Profile & Application,
    # and ensure scheme-specific draft fields do NOT leak into another scheme
    conf = client.post(
        "/api/intake/confirm",
        headers=headers,
        json={
            "scheme_id": "mh_dte_shahu_fee_ebc",
            "answers": {
                "course_level": "ug",
                "course_year": 2,
                "degree_name": "B.E.",
                "domicile_state": "MH",
                "annual_family_income": 150000,
                "otr_number": "OTR-9999",
            },
        },
    )
    assert conf.status_code == 200
    form_fields = {
        f["field"]: f["value"]
        for s in client.get("/api/profile/form", headers=headers).json()["sections"]
        for f in s["fields"]
    }
    assert form_fields["annual_family_income"] == 150000

    ws1 = client.get("/api/applications/mh_dte_shahu_fee_ebc", headers=headers).json()
    assert ws1["draft_data"]["otr_number"] == "OTR-9999"

    ws2 = client.get("/api/applications/mh_dte_panjabrao_hostel", headers=headers).json()
    assert "otr_number" not in ws2["draft_data"]


def test_target_parsing_whole_words_and_three_languages() -> None:
    """Enum answers match whole words only ("first year" is not the category ST), and
    yes / no work in English, Marathi and Hindi."""
    from app.intake.service import _parse_for_target
    from app.rules.registry import load_registry

    reg = load_registry()
    assert _parse_for_target("I am in first year", "category", reg) == []
    assert _parse_for_target("my category is ST", "category", reg) == [("category", "ST")]
    assert _parse_for_target("pre matric", "course_level", reg) == [("course_level", "pre_matric")]
    for yes in ("yes", "होय", "हो", "हाँ", "हां"):
        assert _parse_for_target(yes, "has_disability", reg) == [("has_disability", True)], yes
    assert _parse_for_target("शासकीय शाळा", "institution_type", reg) == [
        ("institution_type", "government")
    ]
    assert _parse_for_target("विनाअनुदानित", "institution_type", reg) == [
        ("institution_type", "unaided")
    ]
    assert _parse_for_target("नियमित", "course_mode", reg) == [("course_mode", "regular")]
    for no in ("no", "नाही", "नहीं", "नही"):
        assert _parse_for_target(no, "passed_hsc", reg) == [("passed_hsc", False)], no


def test_intake_plan_reuses_saved_answers_and_follows_the_level(
    client: TestClient, db: Session
) -> None:
    """A saved answer is never asked again, and a Class 6 student is not asked college
    questions by the voice / text intake either (same rules as the profile form)."""
    load_real_schemes(db)
    make_user(db, Role.STUDENT, "intake6@example.test")
    headers = auth_header(login(client, "intake6@example.test"))
    first = client.get("/api/intake/next", headers=headers).json()
    assert first["next_questions"][0]["field"] == "course_level"
    body = {"answers": {"course_level": "pre_matric", "school_class": 6}}
    assert client.post("/api/intake/confirm", json=body, headers=headers).status_code == 200
    plan = client.get("/api/intake/next", headers=headers).json()
    asked = [q["field"] for q in plan["next_questions"]]
    assert "course_level" not in asked and "school_class" not in asked
    assert not {"admission_type", "is_hosteller", "passed_ssc", "course_stream"} & set(asked)


def test_dynamic_questionnaire_filters_irrelevant_handles_skip_and_picks_up_new_scheme(
    client: TestClient, db: Session
) -> None:
    """Voice/text input narrows possible schemes, drops irrelevant questions (needed_by_count=0),
    handles 'I don't know' skips, and dynamically includes newly published schemes."""
    from app.models import SchemeVersion

    headers = _student(client, db, "dynamic_q@example.test")

    # 1. Student speaks/types partial info -> parse + confirm
    parsed = client.post(
        "/api/intake/parse",
        headers=headers,
        json={"text": "I am a girl, undergraduate, OBC", "language": "en"},
    )
    assert parsed.status_code == 200
    answers = {
        c["field"]: c["value"]
        for c in parsed.json()["candidates"]
        if c["valid"]
    }
    assert answers["course_level"] == "ug"
    confirm = client.post("/api/intake/confirm", headers=headers, json={"answers": answers})
    assert confirm.status_code == 200
    plan = confirm.json()["plan"]
    asked = [q["field"] for q in plan["next_questions"]]
    # Already answered -> not repeated
    assert "course_level" not in asked
    assert "category" not in asked
    # Every non-required question must be needed by >= 1 still_possible scheme
    for q in plan["next_questions"]:
        if not q["required"]:
            assert q["needed_by_count"] > 0

    # 2. Unknown answer ("I don't know / later") moves question to skipped, not asked again
    first_field = plan["next_questions"][0]["field"]
    skipped_plan = client.get(f"/api/intake/next?skip={first_field}", headers=headers).json()
    assert first_field not in [q["field"] for q in skipped_plan["next_questions"]]
    assert first_field in [q["field"] for q in skipped_plan["skipped"]]

    # 3. Newly published scheme requiring `is_bpl` is immediately asked dynamically
    from app.models import Scheme

    new_scheme = Scheme(scheme_id="dyn_new_bpl_ug")
    db.add(new_scheme)
    db.flush()
    db.add(
        SchemeVersion(
            scheme_pk=new_scheme.id,
            version=1,
            status="published",
            dsl={
                "scheme_id": "dyn_new_bpl_ug",
                "version": 1,
                "name": {"en": "Dynamic BPL UG Grant"},
                "benefit": {"description": {"en": "Rs. 5,000 per year"}},
                "synthetic": True,
                "criteria": {
                    "all": [
                        {"id": "r1", "field": "course_level", "op": "in", "value": ["ug"]},
                        {
                            "id": "r2",
                            "field": "among_first_two_children",
                            "op": "==",
                            "value": True,
                        },
                    ]
                },
                "required_documents": [],
            },
        )
    )
    db.commit()
    after_new = client.get("/api/intake/next", headers=headers).json()
    assert "among_first_two_children" in [q["field"] for q in after_new["next_questions"]]
