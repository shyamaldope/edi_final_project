"""Personalised profile form: questions by education level, guidance-friendly limits,
validation of typed answers, removal of answers that no longer fit, year reminder."""

from datetime import UTC, date, datetime

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import ProfileAnswer, Role
from app.profile.onboarding import academic_year_start
from app.schemes.real_catalogue import load_real_schemes
from tests.conftest import auth_header, login, make_user

URL = "/api/profile/answers"


def _student(client: TestClient, db: Session, email: str = "stud@example.test") -> dict[str, str]:
    load_real_schemes(db)
    make_user(db, Role.STUDENT, email)
    return auth_header(login(client, email))


def _fields(client: TestClient, headers: dict[str, str]) -> dict[str, dict]:
    form = client.get("/api/profile/form", headers=headers).json()
    return {f["field"]: f for s in form["sections"] for f in s["fields"]}


def _put(client: TestClient, headers: dict[str, str], body: dict, section: str = "") -> object:
    return client.put(URL + (f"?section={section}" if section else ""), json=body, headers=headers)


ENGINEERING = {"course_stream", "degree_name", "branch", "current_semester", "latest_cgpa"}


def test_school_student_never_sees_college_questions(client: TestClient, db: Session) -> None:
    headers = _student(client, db)
    r = _put(client, headers, {"course_level": "pre_matric", "school_class": 5}, "education")
    assert r.status_code == 200, r.text
    fields = _fields(client, headers)
    assert {"school_class", "school_board"} <= fields.keys()
    assert not ENGINEERING & fields.keys()
    college = {"hsc_percentage", "graduation_percentage", "admission_type", "passed_ssc"}
    college |= {"is_professional_course", "is_hosteller", "gap_years", "admission_category"}
    assert not college & fields.keys()
    assert fields["school_class"]["values"] == [str(c) for c in range(1, 9)]


def test_junior_college_gets_school_streams_and_11th_12th(client: TestClient, db: Session) -> None:
    headers = _student(client, db)
    assert (
        _put(client, headers, {"course_level": "hsc", "course_year": 2}, "education").status_code
        == 200
    )
    fields = _fields(client, headers)
    # The stream is asked only when a scheme for 11th/12th uses it; never engineering.
    if "course_stream" in fields:
        assert "engineering" not in fields["course_stream"]["values"]
    assert fields["course_year"]["values"] == ["1", "2"]
    assert "passed_ssc" not in fields  # implied by studying in 11th / 12th
    assert "school_board" in fields and "current_semester" not in fields
    r = _put(client, headers, {"course_stream": "engineering"})
    assert r.json()["detail"]["errors"][0]["code"] == "not_for_level"


def test_ug_and_pg_questions(client: TestClient, db: Session) -> None:
    headers = _student(client, db)
    ug = {
        "course_level": "ug",
        "course_year": 2,
        "degree_name": "B.E.",
        "grade_system": "cgpa",
        "cgpa_scale": 10,
        "latest_cgpa": 8.2,
    }
    assert _put(client, headers, ug, "education").status_code == 200
    fields = _fields(client, headers)
    assert {
        "degree_name",
        "branch",
        "university",
        "current_semester",
        "latest_sgpa",
    } <= fields.keys()
    assert "school_class" not in fields and "pg_course" not in fields
    pg = {"course_level": "pg", "course_year": 1, "pg_course": "M.Sc. Physics"}
    assert _put(client, headers, pg, "education").status_code == 200
    fields = _fields(client, headers)
    assert {"pg_course", "previous_degree"} <= fields.keys()
    assert "degree_name" not in fields  # the UG answer no longer fits and was removed


def test_validation_messages(client: TestClient, db: Session) -> None:
    headers = _student(client, db)
    base = {"course_level": "ug", "course_year": 2, "degree_name": "B.Sc."}
    assert _put(client, headers, base, "education").status_code == 200

    def codes(body: dict, section: str = "") -> dict[str, str]:
        r = _put(client, headers, body, section)
        assert r.status_code == 422, r.text
        return {e["field"]: e["code"] for e in r.json()["detail"]["errors"]}

    assert codes({"previous_marks_percentage": 104}) == {
        "previous_marks_percentage": "out_of_range"
    }
    assert codes({"annual_family_income": -5}) == {"annual_family_income": "out_of_range"}
    assert codes({"grade_system": "cgpa", "cgpa_scale": 4, "latest_cgpa": 8.5}) == {
        "latest_cgpa": "above_scale"
    }
    assert codes({"current_semester": 7}) == {"current_semester": "semester_mismatch"}
    assert codes({"last_exam_passing_year": date.today().year + 1}) == {
        "last_exam_passing_year": "future_year"
    }
    assert codes({"course_year": 6}) == {"course_year": "not_for_level"}
    assert codes({"has_disability": True, "disability_percentage": None}, "category") == {
        "disability_percentage": "required"
    }
    # A question this save reveals (CGPA after "grade points") is not required yet.
    assert _put(client, headers, {"grade_system": "cgpa"}, "education").status_code == 200
    # Without a form section the same partial answer is accepted (what-if, scripts).
    assert _put(client, headers, {"passed_ssc": True}).status_code == 200
    assert _put(client, headers, {"current_semester": 4, "latest_sgpa": None}).status_code == 200


def test_stale_answers_never_reach_the_engine(client: TestClient, db: Session) -> None:
    headers = _student(client, db)
    ug = {
        "course_level": "ug",
        "course_year": 3,
        "degree_name": "B.E.",
        "course_stream": "engineering",
    }
    assert _put(client, headers, ug, "education").status_code == 200
    assert (
        _put(
            client, headers, {"course_level": "pre_matric", "school_class": 5}, "education"
        ).status_code
        == 200
    )
    stored = {r.field for r in db.query(ProfileAnswer).all()}
    assert "course_stream" not in stored and "course_year" not in stored


def test_year_reminder_after_new_academic_year(client: TestClient, db: Session) -> None:
    headers = _student(client, db)
    assert (
        _put(
            client,
            headers,
            {"course_level": "ug", "course_year": 1, "degree_name": "B.A."},
            "education",
        ).status_code
        == 200
    )
    assert client.get("/api/profile/form", headers=headers).json()["update_year_reminder"] is False
    row = db.query(ProfileAnswer).filter_by(field="course_year").one()
    start = academic_year_start(date.today())
    row.created_at = datetime(start.year - 1, 7, 1, tzinfo=UTC)
    db.commit()
    assert client.get("/api/profile/form", headers=headers).json()["update_year_reminder"] is True


def test_five_personas_tailored_questions(client: TestClient, db: Session) -> None:
    # 1. Class 5 student
    h5 = _student(client, db, "class5@example.com")
    c5 = {
        "course_level": "pre_matric",
        "school_class": 5,
        "institution_name": "ZP School",
        "academic_year": "2026-27",
    }
    assert _put(client, h5, c5, "education").status_code == 200
    f5 = _fields(client, h5)
    assert {"school_class", "school_board", "institution_name", "academic_year"} <= set(f5)
    assert not ({"degree_name", "cgpa_scale", "current_semester", "pg_course"} & set(f5))

    # 2. Class 10 student
    h10 = _student(client, db, "class10@example.com")
    c10 = {"course_level": "ssc", "school_class": 10}
    assert _put(client, h10, c10, "education").status_code == 200
    f10 = _fields(client, h10)
    assert f10["school_class"]["values"] == ["9", "10"]
    assert "latest_cgpa" not in f10

    # 3. Class 12 student
    h12 = _student(client, db, "class12@example.com")
    c12 = {"course_level": "hsc", "course_year": 2, "course_stream": "science"}
    assert _put(client, h12, c12, "education").status_code == 200
    f12 = _fields(client, h12)
    assert "current_semester" not in f12 and "passed_ssc" not in f12
    assert f12["course_year"]["values"] == ["1", "2"]

    # 4. UG Engineering student
    hug = _student(client, db, "ug@example.com")
    ug = {
        "course_level": "ug",
        "course_year": 2,
        "degree_name": "B.E.",
        "course_stream": "engineering",
        "grade_system": "cgpa",
        "cgpa_scale": 10,
        "latest_cgpa": 8.4,
    }
    assert _put(client, hug, ug, "education").status_code == 200
    fug = _fields(client, hug)
    assert "current_semester" in fug and "latest_cgpa" in fug and "pg_course" not in fug

    # 5. PG student
    hpg = _student(client, db, "pg@example.com")
    pg = {"course_level": "pg", "course_year": 1, "pg_course": "M.Sc. Physics"}
    assert _put(client, hpg, pg, "education").status_code == 200
    fpg = _fields(client, hpg)
    assert "previous_degree" in fpg and "graduation_percentage" in fpg

    # New validations: invalid_dob & invalid_academic_year
    bad_dob = _put(client, h5, {"date_of_birth": "2025-01-01"})
    assert bad_dob.status_code == 422
    assert any(e["code"] == "invalid_dob" for e in bad_dob.json()["detail"]["errors"])

    bad_ay = _put(client, h5, {"academic_year": "2026/27"})
    assert bad_ay.status_code == 422
    assert any(e["code"] == "invalid_academic_year" for e in bad_ay.json()["detail"]["errors"])


def test_complete_field_by_field_validation_boundaries(client: TestClient, db: Session) -> None:
    import math

    from app.models import Document, ExtractedField, User
    from app.rules.engine import lookup
    from app.rules.profile import TRUST_BY_METHOD, Profile, ProfileValue, ValueSource
    from app.rules.registry import load_registry

    reg = load_registry()
    # NaN / Inf rejected by FieldSpec.accepts and in_range
    pct_spec = reg.get("previous_marks_percentage")
    assert pct_spec is not None
    assert not pct_spec.accepts(math.nan)
    assert not pct_spec.accepts(math.inf)
    assert not pct_spec.in_range(math.nan)
    assert not pct_spec.in_range(math.inf)

    # Derived age never negative on future document DOB
    future_profile = Profile(
        values={
            "date_of_birth": ProfileValue(
                value="2099-01-01",
                source=ValueSource(method="ocr", trust=TRUST_BY_METHOD["ocr"]),
            )
        }
    )
    assert lookup(future_profile, "age", date.today()) is None

    headers = _student(client, db, "bounds@example.test")
    ug_init = {"course_level": "ug", "course_year": 2, "degree_name": "B.E."}
    assert _put(client, headers, ug_init, "education").status_code == 200

    # Age cannot be written directly
    assert _put(client, headers, {"age": 20}).status_code == 422

    # Date of birth boundaries
    assert _put(client, headers, {"date_of_birth": "2006-05-15"}).status_code == 200
    assert _put(client, headers, {"date_of_birth": "1900-01-01"}).status_code == 422
    assert _put(client, headers, {"date_of_birth": "not-a-date"}).status_code == 422

    # Percentage boundaries (0 and 100 pass; -0.1, 100.1, bool fail)
    pct_fields = (
        "previous_marks_percentage",
        "ssc_percentage",
        "hsc_percentage",
        "graduation_percentage",
        "disability_percentage",
    )
    for pf in pct_fields:
        assert _put(client, headers, {pf: 0}).status_code == 200
        assert _put(client, headers, {pf: 100}).status_code == 200
        assert _put(client, headers, {pf: -0.1}).status_code == 422
        assert _put(client, headers, {pf: 100.1}).status_code == 422
        assert _put(client, headers, {pf: True}).status_code == 422

    # CGPA/SGPA multi-scale & scale change against existing CGPA
    cgpa_ok = {"grade_system": "cgpa", "cgpa_scale": 7, "latest_cgpa": 6.9}
    assert _put(client, headers, cgpa_ok).status_code == 200
    assert _put(client, headers, {"latest_cgpa": 7.1}).status_code == 422
    assert _put(client, headers, {"cgpa_scale": 4}).status_code == 422  # 6.9 > 4

    # Annual family income boundaries
    assert _put(client, headers, {"annual_family_income": 0}).status_code == 200
    assert _put(client, headers, {"annual_family_income": -1}).status_code == 422
    assert _put(client, headers, {"annual_family_income": 1.5}).status_code == 422

    # Academic year logical consistency
    assert _put(client, headers, {"academic_year": "2026-27"}).status_code == 200
    assert _put(client, headers, {"academic_year": "2026-2027"}).status_code == 200
    for bad_ay in ("2026-25", "2026-29", "1800-01", "2026/27"):
        assert _put(client, headers, {"academic_year": bad_ay}).status_code == 422

    # Passing year boundaries
    yr_now = date.today().year
    assert _put(client, headers, {"last_exam_passing_year": yr_now}).status_code == 200
    assert _put(client, headers, {"last_exam_passing_year": yr_now + 1}).status_code == 422
    assert _put(client, headers, {"last_exam_passing_year": 2010}).status_code == 422  # < 2006 + 8
    assert _put(client, headers, {"last_exam_passing_year": 1979}).status_code == 422

    # Dropdown unsupported values & text whitespace/length
    assert _put(client, headers, {"category": "INVALID"}).status_code == 422
    assert _put(client, headers, {"institution_name": "   "}).status_code == 422
    assert _put(client, headers, {"institution_name": "A" * 201}).status_code == 422
    assert _put(client, headers, {"institution_name": "  COEP Tech  "}).status_code == 200

    # Registration email & blank full_name validation
    reg_url = "/api/auth/register"
    bad_em = {"email": "not-an-email", "password": "Password123!", "full_name": "Test"}
    bad_nm = {"email": "blankname@example.test", "password": "Password123!", "full_name": "   "}
    bad_pw = {"email": "shortpw@example.test", "password": "123", "full_name": "Test"}
    assert client.post(reg_url, json=bad_em).status_code == 422
    assert client.post(reg_url, json=bad_nm).status_code == 422
    assert client.post(reg_url, json=bad_pw).status_code == 422

    # Certificate number non-restrictive validation on document field edit
    u = db.query(User).filter_by(email="bounds@example.test").one()
    doc = Document(
        user_id=u.id,
        doc_type="income_certificate",
        filename="inc.pdf",
        mime="application/pdf",
        size_bytes=1234,
        storage_path="x",
        sha256="0" * 64,
        status="ready",
    )
    db.add(doc)
    db.flush()
    ef = ExtractedField(
        document_id=doc.id,
        name="certificate_number",
        value="OLD123",
        confidence=0.9,
        method="ocr",
    )
    db.add(ef)
    db.commit()
    patch_url = f"/api/documents/{doc.id}/fields/{ef.id}"
    r_ok = client.patch(patch_url, headers=headers, json={"value": "INC/2026/0012"})
    assert r_ok.status_code == 200
    assert client.patch(patch_url, headers=headers, json={"value": "!!"}).status_code == 422
