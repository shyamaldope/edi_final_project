"""Student personas: the profile asks only what fits the student, the "missing answers"
list follows the same rules, and the rule engine still evaluates every published scheme.

Personas: Class 6 school student, direct diploma student (joined after 10th), engineering
student after 12th, engineering student who joined after a diploma (direct second year).
"""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import Role
from app.profile.relevance import is_relevant
from app.results.service import complete_profile
from app.rules.profile import Profile
from app.schemes.real_catalogue import load_real_schemes
from app.schemes.versioning import published_schemes
from tests.conftest import auth_header, login, make_user

URL = "/api/profile/answers"
COLLEGE = {
    "admission_type",
    "admission_category",
    "is_professional_course",
    "is_hosteller",
    "gap_years",
    "failures_in_course",
    "course_stream",
    "degree_name",
    "branch",
    "current_semester",
    "latest_cgpa",
    "grade_system",
    "passed_ssc",
    "hsc_percentage",
    "passed_hsc",
    "dmer_2019_affected_list",
    "goi_post_matric_scholarship_holder",
}


def _student(client: TestClient, db: Session, email: str) -> dict[str, str]:
    make_user(db, Role.STUDENT, email)
    return auth_header(login(client, email))


def _form_fields(client: TestClient, headers: dict[str, str]) -> dict[str, dict]:
    form = client.get("/api/profile/form", headers=headers).json()
    return {f["field"]: f for s in form["sections"] for f in s["fields"]}


def _results(client: TestClient, headers: dict[str, str]) -> dict:
    return client.get("/api/results", headers=headers).json()


def test_class6_student_sees_only_school_questions(client: TestClient, db: Session) -> None:
    load_real_schemes(db)
    h = _student(client, db, "class6@example.test")
    body = {"course_level": "pre_matric", "school_class": 6}
    assert client.put(URL + "?section=education", json=body, headers=h).status_code == 200
    fields = _form_fields(client, h)
    assert not COLLEGE & fields.keys()
    assert {"school_class", "school_board", "category"} <= fields.keys()
    assert fields["school_class"]["values"] == [str(c) for c in range(1, 9)]

    res = _results(client, h)
    asked = {q["field"] for q in res["questions"]}
    assert not COLLEGE & asked
    # Every published scheme is still evaluated by the engine (nothing hidden from it).
    assert len(res["results"]) == len(published_schemes(db))
    # Degree-college schemes are listed as "for other education levels".
    assert "mh_dhe_panjabrao_hostel" in res["other_level"]
    assert "in_nsp_yasasvi_school" not in res["not_relevant"]


def test_direct_diploma_student_is_not_asked_12th(client: TestClient, db: Session) -> None:
    load_real_schemes(db)
    h = _student(client, db, "diploma@example.test")
    body = {"course_level": "diploma", "course_year": 1, "degree_name": "Diploma in Civil Engg"}
    assert client.put(URL + "?section=education", json=body, headers=h).status_code == 200
    fields = _form_fields(client, h)
    assert not {"hsc_percentage", "passed_hsc", "passed_ssc", "school_class"} & fields.keys()
    assert fields["course_year"]["values"] == ["1", "2", "3"]
    asked = {q["field"] for q in _results(client, h)["questions"]}
    assert not {"hsc_percentage", "passed_hsc", "passed_ssc"} & asked


def test_engineering_students_after_12th_and_after_diploma(client: TestClient, db: Session) -> None:
    load_real_schemes(db)
    h = _student(client, db, "be@example.test")
    body = {
        "course_level": "ug",
        "course_year": 2,
        "degree_name": "B.E.",
        "course_stream": "engineering",
    }
    assert client.put(URL + "?section=education", json=body, headers=h).status_code == 200
    fields = _form_fields(client, h)
    assert {"branch", "current_semester", "grade_system", "admission_type"} <= fields.keys()
    assert not {"school_class", "school_board", "pg_course", "passed_ssc"} & fields.keys()
    # Medical-only question (DMER list) is not asked of an engineering student.
    assert "dmer_2019_affected_list" not in fields

    # A diploma-holder in direct second year answers "no" to 12th: never asked for 12th %.
    assert client.put(URL, json={"passed_hsc": False}, headers=h).status_code == 200
    fields = _form_fields(client, h)
    assert "hsc_percentage" not in fields
    asked = {q["field"] for q in _results(client, h)["questions"]}
    assert "hsc_percentage" not in asked


def test_implied_answers_follow_only_from_the_students_own_answers() -> None:
    from app.consistency.checker import ConsistencyReport

    def profile(answers: dict) -> Profile:
        return complete_profile(ConsistencyReport(issues=[], profile=Profile()), answers)

    # Nothing answered: nothing implied (unknown stays unknown).
    empty = profile({})
    assert empty.get("passed_ssc") is None and empty.get("disability_percentage") is None
    # A degree student has passed SSC; an ITI student is still asked.
    assert profile({"course_level": "ug"}).get("passed_ssc").value is True  # type: ignore[union-attr]
    assert profile({"course_level": "iti"}).get("passed_ssc") is None
    assert profile({"course_level": "ssc"}).get("passed_ssc") is None
    # "No disability" means 0 %; "yes" asks for the certificate's percentage.
    no = profile({"has_disability": False}).get("disability_percentage")
    assert no is not None and no.value == 0 and no.source.method == "derived"
    assert profile({"has_disability": True}).get("disability_percentage") is None
    # A typed percentage is never replaced.
    typed = profile({"has_disability": False, "disability_percentage": 45})
    assert typed.get("disability_percentage").value == 45  # type: ignore[union-attr]


def test_relevance_never_hides_a_scheme_while_the_level_is_unknown(db: Session) -> None:
    load_real_schemes(db)
    unknown = Profile()
    assert all(is_relevant(s, unknown) for s in published_schemes(db))
