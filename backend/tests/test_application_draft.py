"""Journey v2, J4 (Step 7): layered form maps, a draft for every scheme, the PDF
application sheet and the application pack.

Acceptance criteria (SPEC_VOICE_ASSISTANT.md section 8, J4):
* Every published scheme reaches a draft and a PDF pack on the synthetic personas.
* No field is marked verified without a source.
* Fields outside a verified map are listed under "You enter this on the portal".
* For the researched schemes the draft matches a hand-filled correct form.
* Sensitive fields are never stored.
"""

import io
import json
import zipfile
from datetime import date
from html import escape
from pathlib import Path
from typing import Any

import pymupdf as pm
import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.applications import service as app_service
from app.applications.form_maps import FormField, form_for, load_form_maps
from app.applications.sheet import labels, sheet_html
from app.intake import service as intake
from app.models import ApplicationRecord, Document, ExtractedField, Role, User
from app.results.service import student_results
from app.schemes.real_catalogue import load_real_schemes
from app.schemes.versioning import published_schemes
from tests.conftest import auth_header, login, make_user
from tests.test_conversation import CASES, _persona_values

HAND_FILLED = Path(__file__).parent / "hand_filled"
REPO = Path(__file__).resolve().parents[2]
SENSITIVE = {"aadhaar_number", "bank_account_number", "password_otp_captcha", "declaration"}
# A female diploma student: no reference persona makes the AICTE Pragati diploma
# scheme possible, so this one is added (synthetic).
PRAGATI_DIPLOMA = {
    **CASES["base"],
    "gender": "female",
    "category": "OPEN",
    "course_level": "diploma",
    "course_year": 1,
    "annual_family_income": 300000,
    "date_of_birth": "2008-06-01",
}


def _student(client: TestClient, db: Session, email: str) -> tuple[User, dict[str, str]]:
    user = make_user(db, Role.STUDENT, email)
    return user, auth_header(login(client, email))


def _possible(db: Session, user_id: int) -> list[str]:
    res = student_results(db, user_id, date.today())
    return [
        r.scheme_id
        for r in res.results
        if r.scheme_id not in res.not_relevant and r.status != "NOT_ELIGIBLE"
    ]


def _fields(ws: app_service.Workspace) -> list[app_service.ApplicationField]:
    return [f for s in ws.sections for f in s.fields]


# ------------------------------------------------------------------ the maps themselves


def test_every_map_field_has_a_known_source_and_base_maps_are_unknown() -> None:
    """Each field's value comes from a registry field, an application-only field or the
    account. The base maps are all "unknown" until the owner records the live forms."""
    from app.rules.registry import load_registry

    registry = load_registry().fields
    maps = load_form_maps()
    assert {"mahadbt_base_profile", "nsp_otr_base"} <= set(maps)
    for map_id, form_map in maps.items():
        keys = [f.key for f in form_map.fields]
        assert len(keys) == len(set(keys)), map_id
        for f in form_map.fields:
            if f.from_ is not None:
                assert (
                    f.from_ in registry
                    or f.from_ in app_service.APP_ONLY_SPECS
                    or f.from_.startswith("account.")
                ), (map_id, f.key)
    for base in ("mahadbt_base_profile", "nsp_otr_base"):
        assert all(f.verification == "unknown" for f in maps[base].fields), base
        assert {f.key for f in maps[base].fields if f.sensitive} >= SENSITIVE, base


def test_no_field_is_marked_verified_without_a_source() -> None:
    with pytest.raises(ValueError, match="needs source_url and basis"):
        FormField(key="x", section="personal", from_="category", verification="official_source")
    with pytest.raises(ValueError, match="needs source_url and basis"):
        FormField(
            key="x",
            section="personal",
            verification="owner_confirmed_on_portal",
            source_url="https://example.test",
        )
    with pytest.raises(ValueError, match="sensitive field must not have a source"):
        FormField(key="aadhaar_number", section="personal", from_="x", sensitive=True)
    official = 0
    for form_map in load_form_maps().values():
        for f in form_map.fields:
            if f.verification != "unknown":
                official += 1
                assert f.source_url and f.source_url.startswith("https://"), f.key
                assert f.basis, f.key
    assert official > 40  # batch 2 and 3 rows labelled "Verified" in the research


def test_every_published_scheme_has_a_form_built_from_the_layers(db: Session) -> None:
    load_real_schemes(db)
    researched = {m for m, body in load_form_maps().items() if body.base}
    schemes = published_schemes(db)
    assert len(schemes) == 69
    for scheme in schemes:
        form = form_for(scheme)
        keys = [f.key for f in form]
        assert len(keys) == len(set(keys)), scheme.scheme_id
        assert {f.key for f in form if f.sensitive} >= SENSITIVE, scheme.scheme_id
        # every field an eligibility rule of the scheme checks is on its form
        # (derived ones such as age are asked through their inputs)
        sourced = {f.from_ for f in form}
        from app.rules.dsl import iter_conditions
        from app.rules.registry import load_registry

        registry = load_registry()
        for cond in iter_conditions(scheme.criteria):
            spec = registry.get(cond.field)
            if spec is not None and not spec.derived_from:
                assert cond.field in sourced, (scheme.scheme_id, cond.field)
        if scheme.scheme_id in researched:
            assert any(f.map_id == scheme.scheme_id for f in form), scheme.scheme_id
    assert len(researched) == 11  # the 12 researched minus one not published


# ------------------------------------------------------------------ drafts for every scheme


def test_every_published_scheme_reaches_a_draft_and_a_pdf_pack(
    client: TestClient, db: Session
) -> None:
    """For every published scheme, the first synthetic persona for whom it is still
    possible gets a draft, both PDF sheets and the ZIP pack."""
    load_real_schemes(db)
    todo = {s.scheme_id for s in published_schemes(db)}
    personas = [(p["id"], _persona_values(p)) for p in CASES["personas"]]
    personas.append(("pragati_diploma", PRAGATI_DIPLOMA))
    drafts = 0
    for n, (persona_id, values) in enumerate(personas):
        if not todo:
            break
        user, headers = _student(client, db, f"draft{n}@example.test")
        intake.confirm_answers(db, user.id, values)
        db.commit()
        for sid in [s for s in _possible(db, user.id) if s in todo]:
            todo.discard(sid)
            ws = client.get(f"/api/applications/{sid}", headers=headers).json()
            fields = [f for s in ws["sections"] for f in s["fields"]]
            assert fields, (persona_id, sid)
            for f in fields:
                assert f["form_key"] not in SENSITIVE, (sid, f["form_key"])
                if f["value"] is not None:
                    # only confirmed values: never a candidate
                    assert f["value_status"] in ("typed", "derived"), (sid, f)
            assert {p["form_key"] for p in ws["portal_only"]} >= SENSITIVE
            for lang in ("en", "mr"):
                pdf = client.get(f"/api/applications/{sid}/sheet.pdf?lang={lang}", headers=headers)
                assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF"), (sid, lang)
            pack = client.get(f"/api/applications/{sid}/pack.zip", headers=headers)
            assert pack.status_code == 200, sid
            names = zipfile.ZipFile(io.BytesIO(pack.content)).namelist()
            assert {
                "application-sheet-en.pdf",
                "application-sheet-mr.pdf",
                "application-sheet.txt",
            } <= set(names), sid
            drafts += 1
    assert todo == set(), f"never reached a draft: {sorted(todo)}"
    assert drafts == 69


def test_the_marathi_sheet_is_in_marathi_and_lists_fields_by_where_they_go(
    client: TestClient, db: Session
) -> None:
    load_real_schemes(db)
    user, headers = _student(client, db, "sheet@example.test")
    values = _persona_values(next(p for p in CASES["personas"] if p["id"] == "sc_engineering"))
    intake.confirm_answers(db, user.id, values)
    db.commit()
    ws = app_service.workspace(db, user.id, "mh_sjsa_goi_post_matric_sc")
    fields = _fields(ws)
    official = [f for f in fields if not f.on_portal]
    on_portal = [f for f in fields if f.on_portal]
    assert official and on_portal
    # "unknown" fields are always listed under "You enter this on the portal"
    assert all(f.verification == "unknown" for f in on_portal)
    assert all(f.verification != "unknown" and f.source_url for f in official)

    html = sheet_html(ws, "Synthetic Student", "en", date(2026, 12, 9))
    head_official = html.index(escape("Fields named on the scheme's official page"))
    head_portal = html.index("You enter this on the portal")
    head_only_you = html.index("Only you enter these")
    assert head_official < head_portal < head_only_you
    official_part = html[head_official:head_portal]
    portal_part = html[head_portal:head_only_you]
    en = labels()["en"]
    assert escape(en["fields"]["annual_family_income"]) in official_part
    assert escape(en["formKeys"]["applicant_name"]) in portal_part
    assert "Full Aadhaar number" in html[head_only_you:]
    assert "Pre-check only. Final verification by the government authority." in html

    pdf = client.get(
        "/api/applications/mh_sjsa_goi_post_matric_sc/sheet.pdf?lang=mr", headers=headers
    )
    # Shaped Devanagari does not survive PDF text extraction, so check the Marathi
    # content in the HTML and that the PDF embeds a Devanagari font (it renders
    # correctly: checked by eye on a rendered page during J4).
    mr_html = sheet_html(ws, "Synthetic Student", "mr", date(2026, 12, 9))
    assert "अर्ज पत्रक" in mr_html  # the title
    assert "हे तुम्ही पोर्टलवर भरा" in mr_html  # "You enter this on the portal"
    assert "Pre-check only. Final verification by the government authority." in mr_html
    fonts = [f[3] for page in pm.open("pdf", pdf.content) for f in page.get_fonts()]
    assert any("Devanagari" in name for name in fonts), fonts


# ------------------------------------------------------------------ only confirmed values


def _income_certificate(db: Session, user: User, income: int) -> Document:
    doc = Document(
        user_id=user.id,
        doc_type="income_certificate",
        filename="income.pdf",
        mime="application/pdf",
        size_bytes=512,
        storage_path="x",
        sha256="3" * 64,
        status="ready",
        confirmed=False,
    )
    db.add(doc)
    db.flush()
    db.add(
        ExtractedField(
            document_id=doc.id,
            name="annual_family_income",
            value=income,
            confidence=0.95,
            method="ocr",
        )
    )
    db.commit()
    return doc


def test_the_draft_uses_a_document_value_only_after_it_is_confirmed(
    client: TestClient, db: Session
) -> None:
    load_real_schemes(db)
    user, headers = _student(client, db, "confirm@example.test")
    values = _persona_values(next(p for p in CASES["personas"] if p["id"] == "sc_engineering"))
    intake.confirm_answers(db, user.id, values)
    doc = _income_certificate(db, user, 240000)

    def income() -> app_service.ApplicationField:
        ws = app_service.workspace(db, user.id, "mh_sjsa_goi_post_matric_sc")
        return next(f for f in _fields(ws) if f.field == "annual_family_income")

    before = income()  # the document is read but not confirmed: the typed answer stays
    assert (before.value, before.value_status, before.locked) == (200000, "typed", False)
    assert client.post(f"/api/documents/{doc.id}/confirm", headers=headers).status_code == 200
    db.expire_all()  # the API changed the document in its own session
    after = income()
    assert (after.value, after.value_status, after.locked) == (240000, "from_document", True)
    assert after.document_type == "income_certificate"


# ------------------------------------------------------------------ sensitive fields


@pytest.mark.parametrize(
    "draft",
    [
        {"aadhaar_number": "123412341234"},
        {"bank_account_number": "001234567890"},
        {"password_otp_captcha": "secret"},
        {"declaration": True},
        {"otp": "123456"},
    ],
)
def test_sensitive_fields_are_refused(
    client: TestClient, db: Session, draft: dict[str, Any]
) -> None:
    load_real_schemes(db)
    _, headers = _student(client, db, "sensitive@example.test")
    r = client.post(
        "/api/applications/mh_obc_post_matric",
        json={"action": "save_draft", "draft": draft},
        headers=headers,
    )
    assert r.status_code == 422 and r.json()["detail"]["code"] == "bad_draft_field"


@pytest.mark.parametrize(
    "field",
    ["taluka", "parent_occupation", "hsc_roll_number", "father_name", "institution_name"],
)
def test_a_full_aadhaar_number_typed_into_any_text_field_is_refused(
    client: TestClient, db: Session, field: str
) -> None:
    load_real_schemes(db)
    user, headers = _student(client, db, "aadhaar@example.test")
    for typed in ("2345 6789 0123", "234567890123"):
        r = client.post(
            "/api/applications/mh_obc_post_matric",
            json={"action": "save_draft", "draft": {field: typed}},
            headers=headers,
        )
        assert r.status_code == 422 and r.json()["detail"]["code"] == "sensitive_value"
    stored = json.dumps([r.draft_data for r in db.scalars(select(ApplicationRecord)).all()])
    assert "234567890123" not in stored and "2345 6789 0123" not in stored


def test_application_only_fields_are_checked(client: TestClient, db: Session) -> None:
    load_real_schemes(db)
    _, headers = _student(client, db, "apponly@example.test")
    url = "/api/applications/mh_dte_panjabrao_hostel"
    good = {"pincode": "411001", "hostel_accommodation_type": "private_rented", "taluka": "Haveli"}
    r = client.post(url, json={"action": "save_draft", "draft": good}, headers=headers)
    assert r.status_code == 200
    fields = {f["field"]: f for s in r.json()["workspace"]["sections"] for f in s["fields"]}
    assert fields["pincode"]["value"] == "411001"
    assert fields["pincode"]["value_status"] == "typed"
    assert fields["hostel_accommodation_type"]["values"] == ["govt_institute", "private_rented"]
    for bad in (
        {"pincode": "12345"},
        {"hostel_accommodation_type": "tent"},
        {"father_deceased": "yes"},
    ):
        r = client.post(url, json={"action": "save_draft", "draft": bad}, headers=headers)
        assert r.status_code == 422, bad


# ------------------------------------------------------------------ the conversation asks


def test_the_conversation_asks_scheme_specific_fields_but_never_sensitive_ones(
    db: Session,
) -> None:
    load_real_schemes(db)
    user = make_user(db, Role.STUDENT, "ask@example.test")
    values = _persona_values(next(p for p in CASES["personas"] if p["id"] == "sc_engineering"))
    intake.confirm_answers(db, user.id, values)
    plan = intake.intake_plan(db, user.id, scheme_id="in_nsp_csss")
    asked = {q.field for q in plan.next_questions if q.section == "application"}
    assert "hsc_roll_number" in asked  # researched for CSSS (Class 12 board roll number)
    assert "otr_number" in asked  # NSP base map
    never = SENSITIVE | {"mobile", "ifsc_code", "face_authentication"}
    assert not asked & never
    assert not any(f.startswith("account.") for f in asked)


# ------------------------------------------------------------------ labels


def test_backend_labels_are_the_frontend_labels() -> None:
    """form_labels.json is a copy of the frontend i18n (scripts/sync_form_labels.py)."""
    if not (REPO / "frontend" / "src" / "i18n" / "en.json").exists():
        pytest.skip("frontend not present")
    import importlib.util

    spec = importlib.util.spec_from_file_location("sync", REPO / "scripts" / "sync_form_labels.py")
    assert spec and spec.loader
    sync = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sync)
    stored = (Path(app_service.__file__).parent / "form_labels.json").read_text(encoding="utf-8")
    assert stored == sync.render(), "run: python scripts/sync_form_labels.py"


def test_every_form_field_has_an_english_and_marathi_label() -> None:
    for lang in ("en", "mr"):
        text = labels()[lang]
        for form_map in load_form_maps().values():
            for f in form_map.fields:
                assert f.key in text["formKeys"] or f.key in text["fields"], (lang, f.key)
        for name in app_service.APP_ONLY_SPECS:
            assert name in text["fields"], (lang, name)


# ------------------------------------------------------------------ hand-filled forms


SHEETS = sorted(HAND_FILLED.glob("*.yaml"))


def test_there_is_a_hand_fill_sheet_for_every_researched_scheme() -> None:
    researched = {m for m, body in load_form_maps().items() if body.base}
    assert {p.stem for p in SHEETS} == researched


@pytest.mark.parametrize("path", SHEETS, ids=[p.stem for p in SHEETS])
def test_the_draft_matches_the_hand_filled_correct_form(
    client: TestClient, db: Session, path: Path
) -> None:
    sheet = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not sheet.get("filled_by"):
        pytest.skip(f"NOT TESTED: {path.name} has not been filled in by hand yet")
    load_real_schemes(db)
    user = User(
        email=sheet["student_email"],
        full_name=sheet["student_name"],
        role=Role.STUDENT,
        password_hash="x",
        preferred_language="en",
    )
    db.add(user)
    db.commit()
    intake.confirm_answers(db, user.id, sheet["student_facts"])
    ws = app_service.workspace(db, user.id, sheet["scheme_id"])
    draft = {f.form_key: f.value for f in _fields(ws)}
    expected = {k: (None if v == "missing" else v) for k, v in sheet["expected"].items()}
    assert set(draft) == set(expected), "the form's fields differ from the hand-filled form"
    wrong = {k: (draft[k], v) for k, v in expected.items() if str(draft[k]) != str(v)}
    assert wrong == {}, "field: (draft, hand-filled)"
    assert {p.form_key for p in ws.portal_only} == set(sheet["never_has_a_value"])
