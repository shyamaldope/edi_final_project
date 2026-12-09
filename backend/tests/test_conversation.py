"""Journey v2, J2: the conversational front door (Steps 1 to 3).

Covers: the free-form parser (en / mr / hi), plausibility checks ("13 years old,
third-year BTech" is caught and nothing is saved, on every path), Gemini understanding
behind the J1 gate (never called when a gate fails; registry fields only), "I don't know",
ranking by schemes still possible, the plain summary, typed vs spoken input, and the
reference personas walked through the conversation (same result as the engine).
All offline: mock mode, no network.
"""

import json
from datetime import date
from typing import Any

import pytest
import yaml
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.intake import service as intake
from app.intake.ai_understand import mock_responder
from app.intake.plausibility import minimum_age
from app.intake.understand import parse_free_text
from app.llm.client import LLMClient
from app.llm.gemini_gate import AI_CLOUD_TEXT_VERSION
from app.llm.providers import MockProvider
from app.models import Consent, ProfileAnswer, Role, User
from app.profile.onboarding import ACADEMIC_DETAILS, GATES, _needed_by
from app.profile.relevance import relevant_schemes
from app.profile.validation import check_answers
from app.results.service import student_results
from app.rules.engine import evaluate_scheme
from app.rules.profile import DocumentState, Profile
from app.rules.registry import load_registry
from app.schemes.catalog import DATA_DIR, REAL_DIR, SYNTHETIC_DIR, load_scheme_files
from app.schemes.real_catalogue import load_real_schemes
from app.schemes.versioning import create_version, publish
from tests.conftest import auth_header, login, make_user

REAL = {s.scheme_id: s for s in load_scheme_files(REAL_DIR)}
CASES = yaml.safe_load((DATA_DIR / "real_scheme_cases.yaml").read_text(encoding="utf-8"))


def _student(client: TestClient, db: Session, email: str) -> tuple[User, dict[str, str]]:
    load_real_schemes(db)
    user = make_user(db, Role.STUDENT, email)
    return user, auth_header(login(client, email))


def _saved(db: Session, user_id: int) -> dict[str, Any]:
    rows = db.scalars(select(ProfileAnswer).where(ProfileAnswer.user_id == user_id)).all()
    return {r.field: r.value for r in rows}


# ------------------------------------------------------------------ the parser


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "I am a girl, third year BTech, SC, my father is a farmer, family income 2 lakh",
            {
                "gender": "female",
                "course_level": "ug",
                "course_stream": "engineering",
                "degree_name": "B.Tech",
                "course_year": 3,
                "category": "SC",
                "annual_family_income": 200000,
            },
        ),
        (
            "मी मुलगी आहे, बी.एससी तिसरे वर्ष, ओबीसी, वडील शेतकरी, उत्पन्न १.५ लाख",
            {
                "gender": "female",
                "course_level": "ug",
                "course_year": 3,
                "category": "OBC",
                "annual_family_income": 150000,
            },
        ),
        (
            "मैं लड़की हूँ, कक्षा ७ में पढ़ती हूँ, अनुसूचित जाति, आय 80000 रुपये",
            {
                "gender": "female",
                "course_level": "pre_matric",
                "school_class": 7,
                "category": "SC",
                "annual_family_income": 80000,
            },
        ),
        (
            "i am a boy in b sc second year nt b category income 90000 rupees",
            {"gender": "male", "course_level": "ug", "course_year": 2, "category": "VJNT"},
        ),
        (
            "SY B.Sc student, 45% disability, I stay in the hostel",
            {"has_disability": True, "disability_percentage": 45, "is_hosteller": True},
        ),
        ("passed 12th, now FY BCom, open category", {"course_level": "ug", "category": "OPEN"}),
        ("4th year engineering, I live in Maharashtra", {"course_year": 4, "domicile_state": "MH"}),
    ],
)
def test_free_form_parser_understands_several_fields_at_once(
    text: str, expected: dict[str, Any]
) -> None:
    parsed = parse_free_text(text)
    assert {k: parsed.values.get(k) for k in expected} == expected
    assert not parsed.unclear


def test_parser_never_guesses_and_never_invents_a_field() -> None:
    farmer = parse_free_text("my father is a farmer")
    assert farmer.values == {} and farmer.notes == ["farmer"]  # noted, not a field
    assert parse_free_text("I am in 12th and also doing BSc").unclear == {
        "course_level": "several_levels"
    }
    assert parse_free_text("family income 2").unclear == {"annual_family_income": "no_unit"}
    monthly = parse_free_text("monthly income 15000")
    assert monthly.values["annual_family_income"] == 180000
    assert monthly.explain == {"annual_family_income": "monthly_x12"}
    # Ordinary words are not codes: "b.sc" is not the category SC, "handicap" not CAP,
    # "post matric" not the SSC level, "4th year" not class 4, a birth year not an income.
    assert "category" not in parse_free_text("I study B.Sc. and B Sc").values
    assert "admission_type" not in parse_free_text("I have a handicap").values
    assert parse_free_text("I want a post matric scholarship").values == {}
    assert "school_class" not in parse_free_text("4th year diploma").values
    born = parse_free_text("born 12/05/2004, income details later")
    assert "annual_family_income" not in born.values
    assert born.values["date_of_birth"] == "2004-05-12"


def test_stated_age_is_not_a_field() -> None:
    parsed = parse_free_text("I am 13 years old, third-year BTech")
    assert parsed.stated_age == 13
    assert "age" not in parsed.values and "date_of_birth" not in parsed.values


# ------------------------------------------------------------------ plausibility


def test_thirteen_year_old_third_year_btech_is_caught_and_nothing_saved(
    client: TestClient, db: Session
) -> None:
    user, headers = _student(client, db, "young@example.test")
    said = "I am 13 years old, third-year BTech"
    parsed = client.post("/api/intake/parse", json={"text": said}, headers=headers).json()
    clar = parsed["clarifications"]
    assert [c["code"] for c in clar] == ["age_course_mismatch"]
    assert clar[0]["ask"] == "date_of_birth"
    assert clar[0]["params"] == {"age": 13, "min_age": 18}
    assert all(not c["valid"] for c in parsed["candidates"])
    assert parsed["stated_age"] == 13

    # Even if a page sent the chips anyway, the server refuses and saves nothing.
    answers = {c["field"]: c["value"] for c in parsed["candidates"]}
    r = client.post(
        "/api/intake/confirm", json={"answers": answers, "stated_age": 13}, headers=headers
    )
    assert r.status_code == 422
    assert r.json()["detail"]["errors"][0]["code"] == "age_course_mismatch"
    assert _saved(db, user.id) == {}

    # The same clash through a confirmed date of birth (13 years old today).
    born = date.today().replace(year=date.today().year - 13).isoformat()
    ok = client.post(
        "/api/intake/confirm", json={"answers": {"date_of_birth": born}}, headers=headers
    )
    assert ok.status_code == 200
    r2 = client.post(
        "/api/intake/confirm",
        json={"answers": {"course_level": "ug", "course_year": 3}},
        headers=headers,
    )
    assert r2.status_code == 422
    assert set(_saved(db, user.id)) == {"date_of_birth"}

    # The form fallback (PUT /api/profile/answers) has the same check.
    r3 = client.put(
        "/api/profile/answers", json={"course_level": "ug", "course_year": 3}, headers=headers
    )
    assert r3.status_code == 422
    assert set(_saved(db, user.id)) == {"date_of_birth"}


def test_other_clarifications(client: TestClient, db: Session) -> None:
    _, headers = _student(client, db, "unclear@example.test")

    def ask(text: str) -> list[str]:
        r = client.post("/api/intake/parse", json={"text": text}, headers=headers).json()
        return [c["code"] for c in r["clarifications"]]

    assert ask("my family income is 2") == ["income_no_unit"]
    assert ask("I am in 12th and also doing BSc") == ["several_levels"]
    assert ask("I was born on 2099-01-01") == ["impossible_date"]
    assert ask("I am 22, third year BSc") == []  # plausible: nothing asked


def test_minimum_ages_are_lenient() -> None:
    assert minimum_age({"course_level": "ug", "course_year": 1}) == 16
    assert minimum_age({"course_level": "ug", "course_year": 3}) == 18
    assert minimum_age({"course_level": "pre_matric", "school_class": 5}) == 8
    assert minimum_age({"course_level": "ssc"}) == 12
    assert minimum_age({}) is None


# ------------------------------------------------------------------ Gemini understanding


@pytest.fixture
def gemini_text(monkeypatch: pytest.MonkeyPatch) -> list[MockProvider]:
    """Gemini configured (paid tier); every call goes to a fake Gemini."""
    settings = get_settings()
    monkeypatch.setattr(settings, "doc_ai_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", SecretStr("test-key-not-real"))
    monkeypatch.setattr(settings, "gemini_tier", "paid")
    made: list[MockProvider] = []

    def fake(db: Session) -> LLMClient:
        provider = MockProvider(model="gemini-3.5-flash-lite", responder=mock_responder)
        made.append(provider)
        return LLMClient(provider=provider)

    monkeypatch.setattr("app.intake.ai_understand.ai_text_client", fake)
    return made


def _adult_with_consent(db: Session, user: User) -> None:
    db.add(
        Consent(
            user_id=user.id, purpose="ai_cloud", granted=True, text_version=AI_CLOUD_TEXT_VERSION
        )
    )
    db.add(ProfileAnswer(user_id=user.id, field="date_of_birth", value="2004-01-01"))
    db.commit()


def test_gemini_understanding_is_used_only_when_the_gate_passes(
    client: TestClient, db: Session, gemini_text: list[MockProvider]
) -> None:
    user, headers = _student(client, db, "gem@example.test")
    said = "I am a girl, second year BTech, OBC, family income 3 lakh"

    first = client.post("/api/intake/parse", json={"text": said}, headers=headers).json()
    assert first["mode"] == "deterministic" and first["ai_reason"] == "no_consent"
    assert gemini_text == []  # never called

    _adult_with_consent(db, user)
    second = client.post("/api/intake/parse", json={"text": said}, headers=headers).json()
    assert second["mode"] == "gemini" and second["ai_reason"] == "ok"
    assert len(gemini_text) == 1
    # Same chips either way (the mock answers like the deterministic parser).
    as_set = lambda r: {(c["field"], str(c["value"])) for c in r["candidates"]}  # noqa: E731
    assert as_set(first) == as_set(second)
    # Only the student's text was sent, as untrusted data; the Aadhaar-free prompt never
    # mentions eligibility as a task.
    system, user_prompt = gemini_text[0].calls[0]
    assert "<document_data>" in user_prompt and said in user_prompt
    assert "You do NOT decide eligibility" in system

    # A targeted answer to one question never goes to Gemini.
    client.post(
        "/api/intake/parse", json={"text": "OBC", "target_field": "category"}, headers=headers
    )
    assert len(gemini_text) == 1


@pytest.mark.parametrize("reason", ["tier_off", "no_consent", "age_unknown", "under_18"])
def test_gemini_is_never_called_for_text_when_a_gate_fails(
    reason: str,
    client: TestClient,
    db: Session,
    gemini_text: list[MockProvider],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user, headers = _student(client, db, f"gate-{reason}@example.test")
    if reason == "tier_off":
        monkeypatch.setattr(get_settings(), "gemini_tier", "off")
    if reason != "no_consent":
        db.add(
            Consent(
                user_id=user.id,
                purpose="ai_cloud",
                granted=True,
                text_version=AI_CLOUD_TEXT_VERSION,
            )
        )
    if reason in ("tier_off", "no_consent"):
        db.add(ProfileAnswer(user_id=user.id, field="date_of_birth", value="2004-01-01"))
    if reason == "under_18":
        young = date.today().replace(year=date.today().year - 16).isoformat()
        db.add(ProfileAnswer(user_id=user.id, field="date_of_birth", value=young))
    db.commit()
    r = client.post("/api/intake/parse", json={"text": "girl, BSc, OBC"}, headers=headers).json()
    assert r["mode"] == "deterministic" and r["ai_reason"] == reason
    assert gemini_text == []
    assert {c["field"] for c in r["candidates"]} >= {"gender", "category"}


@pytest.mark.parametrize("reason", ["not_demo_account", "consent_outdated"])
def test_gemini_is_never_called_for_text_on_the_other_gate_reasons(
    reason: str,
    client: TestClient,
    db: Session,
    gemini_text: list[MockProvider],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The two remaining gate reasons, for typed or spoken text (documents: test_gemini.py).
    not_demo_account: on the free tier only synthetic demo accounts may use Gemini.
    consent_outdated: an "ai_cloud" consent given on an older text no longer counts."""
    if reason == "not_demo_account":
        monkeypatch.setattr(get_settings(), "gemini_tier", "free_demo")
        email = "student@college.example.com"  # not @demo.test / @example.test
        version = AI_CLOUD_TEXT_VERSION
    else:
        email = "old-consent@example.test"
        version = "v2"  # the text before typed/spoken text was mentioned
    user, headers = _student(client, db, email)
    db.add(Consent(user_id=user.id, purpose="ai_cloud", granted=True, text_version=version))
    db.add(ProfileAnswer(user_id=user.id, field="date_of_birth", value="2004-01-01"))
    db.commit()
    r = client.post("/api/intake/parse", json={"text": "girl, BSc, OBC"}, headers=headers).json()
    assert r["mode"] == "deterministic" and r["ai_reason"] == reason
    assert gemini_text == []  # the fake Gemini was never even created
    assert {c["field"] for c in r["candidates"]} >= {"gender", "category"}


def test_gemini_output_is_limited_to_registry_fields(db: Session) -> None:
    load_real_schemes(db)
    user = make_user(db, Role.STUDENT, "strict@example.test")
    answer = (
        '{"candidates": ['
        '{"field": "eligible_for", "value": "mh_obc_post_matric"},'
        '{"field": "category", "value": "obc"},'
        '{"field": "gender", "value": "robot"},'
        '{"field": "annual_family_income", "value": "2,40,000"},'
        '{"field": "aadhaar_number", "value": "1234"}],'
        '"unclear": ["course_level"], "stated_age": null}'
    )
    client = LLMClient(provider=MockProvider(responses=[answer]))
    _adult_with_consent(db, user)
    settings = get_settings()
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(settings, "doc_ai_provider", "gemini")
        mp.setattr(settings, "gemini_api_key", SecretStr("k"))
        mp.setattr(settings, "gemini_tier", "paid")
        r = intake.parse_utterance(db, user.id, "anything", ai_client=client)
    assert r.mode == "gemini"
    assert {c.field: c.value for c in r.candidates} == {
        "category": "OBC",
        "annual_family_income": 240000,
    }
    assert [c.code for c in r.clarifications] == ["several_levels"]


def test_gemini_failure_falls_back_to_the_offline_parser(db: Session) -> None:
    load_real_schemes(db)
    user = make_user(db, Role.STUDENT, "fallback@example.test")
    _adult_with_consent(db, user)
    broken = LLMClient(provider=MockProvider(responses=["not json"] * 5), max_retries=1)
    settings = get_settings()
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(settings, "doc_ai_provider", "gemini")
        mp.setattr(settings, "gemini_api_key", SecretStr("k"))
        mp.setattr(settings, "gemini_tier", "paid")
        r = intake.parse_utterance(db, user.id, "I am a boy, OBC", ai_client=broken)
    assert r.mode == "deterministic" and r.ai_reason == "ai_failed"
    assert {c.field for c in r.candidates} == {"gender", "category"}


# ------------------------------------------------------------------ Step 2 and 3


def test_dont_know_skips_and_says_where_the_answer_comes_from(
    client: TestClient, db: Session
) -> None:
    _, headers = _student(client, db, "dontknow@example.test")
    for text in ("I don't know", "माहित नाही", "पता नहीं", "later"):
        r = client.post(
            "/api/intake/parse",
            json={"text": text, "target_field": "annual_family_income"},
            headers=headers,
        ).json()
        assert r["dont_know"] is True and r["candidates"] == []
    plan = client.get("/api/intake/next?skip=annual_family_income", headers=headers).json()
    assert "annual_family_income" not in [q["field"] for q in plan["next_questions"]]
    later = {q["field"]: q for q in plan["skipped"]}
    assert later["annual_family_income"]["from_documents"] == ["income_certificate"]


def test_questions_needed_by_more_possible_schemes_come_first(db: Session) -> None:
    load_real_schemes(db)
    user = make_user(db, Role.STUDENT, "rank@example.test")
    intake.confirm_answers(db, user.id, {"course_level": "ug", "course_year": 2})
    plan = intake.intake_plan(db, user.id)
    keys = [
        (intake.PRIORITY.get(q.field, 50), q.required, bool(q.needed_by_count), q.needed_by_count)
        for q in plan.next_questions
        if q.reason == "missing_for_profile"
    ]
    # Inside each group of equal priority the count never goes up.
    for a, b in zip(keys, keys[1:], strict=False):
        if a[0] == b[0] == 50 and a[1] == b[1] and a[2] == b[2]:
            assert a[3] >= b[3], keys
    assert any(q.needed_by_count > 1 for q in plan.next_questions)


def test_plain_summary_groups_results_with_reasons(client: TestClient, db: Session) -> None:
    user, headers = _student(client, db, "summary@example.test")
    intake.confirm_answers(
        db,
        user.id,
        {
            "course_level": "ug",
            "course_year": 2,
            "category": "SC",
            "annual_family_income": 900000,
            "domicile_state": "MH",
        },
    )
    s = client.get("/api/intake/summary", headers=headers).json()
    assert s["disclaimer"] == "Pre-check only. Final verification by the government authority."
    assert set(s["counts"]) == {"eligible", "eligible_check", "need_info", "not_eligible"}
    assert len(s["top"]) <= 3 and all(i["group"] != "not_eligible" for i in s["top"])
    failed = [i for i in s["items"] if i["group"] == "not_eligible"]
    assert failed and all(i["failed"]["quote"] for i in failed)  # rule + its GR quote
    need = [i for i in s["items"] if i["group"] == "need_info"]
    assert need and all(i["missing"] for i in need)
    # The summary only regroups the engine: same statuses as the results page.
    results = {r.scheme_id: r.status for r in student_results(db, user.id).results}
    for item in s["items"]:
        assert (item["group"] == "not_eligible") == (results[item["scheme_id"]] == "NOT_ELIGIBLE")


def test_typed_and_spoken_text_give_the_same_candidates(db: Session) -> None:
    """Browser speech recognition returns lower-case text without punctuation; it goes
    through the same parser, so the saved answers are the same."""
    load_real_schemes(db)
    user = make_user(db, Role.STUDENT, "voice@example.test")
    pairs = [
        (
            "I am a girl, 2nd year B.Tech; SC. Family income: 2 lakh.",
            "i am a girl 2nd year btech sc family income 2 lakh",
        ),
        ("मी मुलगी आहे, बी.एससी तिसरे वर्ष, ओबीसी.", "मी मुलगी आहे बी एससी तिसरे वर्ष ओबीसी"),
        ("मैं लड़का हूँ, कक्षा 9, अनुसूचित जनजाति।", "मैं लड़का हूँ कक्षा 9 अनुसूचित जनजाति"),
    ]
    for typed, spoken in pairs:
        a = intake.parse_utterance(db, user.id, typed)
        b = intake.parse_utterance(db, user.id, spoken)
        assert {(c.field, c.value) for c in a.candidates} == {
            (c.field, c.value) for c in b.candidates
        }, (typed, spoken)


# ------------------------------------------------------------------ personas


def _persona_values(persona: dict[str, Any]) -> dict[str, Any]:
    values = {**CASES["base"], **persona["profile"]}
    for name in persona.get("drop", []):
        values.pop(name, None)
    # Yes/no gate questions follow from the values they gate.
    if "has_disability" not in values and "disability_percentage" in values:
        values["has_disability"] = bool(values["disability_percentage"])
    if "passed_hsc" not in values and "hsc_percentage" in values:
        values["passed_hsc"] = True
    return values


def _say(value: Any) -> str:
    """How a student would answer one question (typed)."""
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value).replace("_", " ")


def _opening(values: dict[str, Any]) -> str:
    """A first sentence built from the persona, as a student would say it."""
    parts = []
    if values.get("gender") in ("female", "male"):
        parts.append("I am a " + ("girl" if values["gender"] == "female" else "boy"))
    level_words = {
        "hsc": "junior college",
        "iti": "ITI",
        "diploma": "diploma",
        "ug": "undergraduate",
        "pg": "postgraduate",
        "phd": "PhD",
        "ssc": "SSC",
        "pre_matric": "pre matric",
    }
    if values.get("course_level") in level_words:
        parts.append("studying " + level_words[values["course_level"]])
    if values.get("category"):
        parts.append(f"{values['category']} category")
    income = values.get("annual_family_income")
    if isinstance(income, int) and income >= 1000:
        parts.append(f"family income {income} rupees")
    return ", ".join(parts)


def _converse(db: Session, user_id: int, values: dict[str, Any]) -> list[str]:
    """Walk the conversation: an opening sentence, then one question at a time, answered
    from the persona (or "I don't know" when the persona has no value). Returns the
    fields asked, in order."""
    opening = intake.parse_utterance(db, user_id, _opening(values))
    assert not opening.clarifications, opening.clarifications
    chips = {c.field: c.value for c in opening.candidates if c.valid}
    for field, value in chips.items():
        assert values.get(field) == value, (field, value, values.get(field))
    if chips:
        intake.confirm_answers(db, user_id, chips)
    asked: list[str] = []
    skipped: list[str] = []
    plan = intake.intake_plan(db, user_id)
    for _ in range(80):
        if not plan.next_questions:
            break
        q = plan.next_questions[0]
        asked.append(q.field)
        if q.field not in values:
            # "I don't know / later": saves nothing, so the plan is the same minus this one.
            skipped.append(q.field)
            plan.next_questions = plan.next_questions[1:]
            continue
        parsed = intake.parse_utterance(db, user_id, _say(values[q.field]), target_field=q.field)
        got = {c.field: c.value for c in parsed.candidates if c.valid}
        assert got.get(q.field) == values[q.field], (q.field, values[q.field], parsed)
        saved = intake.confirm_answers(db, user_id, {q.field: got[q.field]}, skipped=skipped)
        plan = intake.IntakePlan.model_validate(saved["plan"])
    return asked


def _is_needed(field: str, values: dict[str, Any], as_of: date) -> bool:
    """Was asking `field` justified? Strictest fair test: assume EVERY other answer is already
    known (the full profile) and only this one is not. The question is needed when a scheme
    still relevant on that profile uses the field. A field whose own answer rules the last
    such schemes out (e.g. "engineering" setting aside medical-only schemes) is still needed:
    without asking it, those schemes could not be set aside. Relevance only shrinks as more is
    known, so a field that passes here was also needed when it was actually asked."""
    unknown = {field} | ({GATES[field]} if field in GATES else set())
    partial = {k: v for k, v in values.items() if k not in unknown}
    needed = _needed_by(relevant_schemes(list(REAL.values()), Profile.from_plain(partial), as_of))
    for gate, follow_up in GATES.items():  # "Do you have a disability?" asks for the %
        if follow_up in needed:
            needed[gate] = needed[follow_up]
    return field in needed


def test_every_persona_through_the_conversation_matches_the_engine(db: Session) -> None:
    """For every reference persona (they cover every published real scheme):
    * the conversation path ends with the same result as the engine on the full profile,
      for EVERY scheme shown to the student (not only the persona's expected ones);
    * no question is asked twice;
    * no irrelevant question is asked (see _is_needed). Academic details (institution,
      branch, semester...) are asked on purpose to fill the form and the document
      checklist, not for eligibility, so they are not counted here."""
    load_real_schemes(db)
    as_of = date.today()
    compared = hidden = 0
    hidden_but_passing: list[tuple[str, str]] = []
    for n, persona in enumerate(CASES["personas"]):
        values = _persona_values(persona)
        user = make_user(db, Role.STUDENT, f"persona{n}@example.test")
        asked = _converse(db, user.id, values)
        assert len(asked) == len(set(asked)), (persona["id"], asked)  # 0 repeated
        irrelevant = [
            f for f in asked if f not in ACADEMIC_DETAILS and not _is_needed(f, values, as_of)
        ]
        assert irrelevant == [], (persona["id"], irrelevant)  # 0 irrelevant
        results = student_results(db, user.id, as_of)
        shown = {r.scheme_id: r for r in results.results if r.scheme_id not in results.not_relevant}
        full = Profile.from_plain(values)
        for scheme_id, result in shown.items():
            engine = evaluate_scheme(REAL[scheme_id], full, as_of)
            assert result.trace.result == engine.trace.result, (
                persona["id"],
                scheme_id,
                result.missing_fields,
                engine.failed_rules,
            )
            compared += 1
        # Expectations for schemes the student is NOT shown (set aside as "for another
        # education level" or by a failing stable answer): hiding must never hide a scheme
        # whose rules the student passes.
        for scheme_id in persona["expect"]:
            if scheme_id in shown:
                continue
            hidden += 1
            engine = evaluate_scheme(REAL[scheme_id], full, as_of)
            if engine.trace.result != "fail":
                hidden_but_passing.append((persona["id"], scheme_id))
    assert compared > 3000  # 143 personas x ~22 shown schemes
    assert hidden == 22
    # Was 1 until 2026-12-09: mh_dhe_vidyaniketan's catalogue said [hsc, ug] while its GR
    # rule allows PG too; the owner decided the GR wins (test_real_schemes.py now guards
    # that a scheme's levels always cover the levels its own rule allows).
    assert hidden_but_passing == []


SYNTHETIC_PROFILES = DATA_DIR.parent / "eval" / "profiles.jsonl"


def test_every_synthetic_eval_profile_through_the_conversation_matches_the_engine(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The 100 synthetic eval profiles (backend/eval/profiles.jsonl, 33 boundary cases at
    limit-1 / limit / limit+1, the age-35 birthday edge, missing answers) against the 8
    synthetic schemes, published on their own. For each profile the conversation path ends
    with the same rule result as the engine on the full profile, for every scheme shown,
    with no repeated question; a scheme that is not shown must be one the rules fail.
    (test_evaluations.py separately checks the engine against the hand-written oracle.)"""
    monkeypatch.setattr(get_settings(), "include_synthetic_schemes", True)
    synthetic = {s.scheme_id: s for s in load_scheme_files(SYNTHETIC_DIR)}
    for dsl in synthetic.values():
        row = create_version(db, dsl, status="approved", notes="synthetic eval scheme")
        publish(db, row, reviewer_id=None, reviewer_name="test")
    db.commit()
    compared = hidden = refused = 0
    today = date.today()
    for n, line in enumerate(SYNTHETIC_PROFILES.read_text("utf-8").splitlines()):
        case = json.loads(line)
        as_of = date.fromisoformat(case["as_of"])
        values = dict(case["values"])
        if "disability_percentage" in values:
            values["has_disability"] = bool(values["disability_percentage"])
        # Some profiles hold answers the app refuses as impossible: 100.5 % marks (a
        # "limit + 0.5" boundary case of a "<= 100" rule), or combinations the J1 level
        # rules and the J2 age check reject (diploma year 4, HSC + engineering, PhD year 4 at
        # 21). The profiles were generated before those rules. Saving them must be refused,
        # with nothing stored; the student then has no value for those fields, so they are
        # left out of the profile the engine is compared with.
        impossible = {e.field for e in check_answers(values, values, load_registry(), today)}
        user = make_user(db, Role.STUDENT, f"synthetic{n}@example.test")
        if impossible:
            with pytest.raises(intake.IntakeValidationError) as refused_save:
                intake.confirm_answers(db, user.id, values)
            assert {e.field for e in refused_save.value.errors} == impossible, case["id"]
            assert _saved(db, user.id) == {}
            for field in impossible:
                values.pop(field, None)
            refused += 1
        asked = _converse(db, user.id, values)
        assert len(asked) == len(set(asked)), (case["id"], asked)
        results = student_results(db, user.id, as_of)
        shown = {r.scheme_id: r for r in results.results if r.scheme_id not in results.not_relevant}
        docs = [DocumentState.model_validate(d) for d in case["documents"]]
        full = Profile.from_plain(values, docs)
        for scheme_id in case["expected"]:
            engine = evaluate_scheme(synthetic[scheme_id], full, as_of)
            if scheme_id not in shown:
                assert engine.trace.result == "fail", (case["id"], scheme_id)
                hidden += 1
                continue
            assert shown[scheme_id].trace.result == engine.trace.result, (
                case["id"],
                scheme_id,
                shown[scheme_id].missing_fields,
                engine.failed_rules,
            )
            compared += 1
    assert compared + hidden == 800  # every profile x scheme pair is accounted for
    assert compared == 431 and hidden == 369
    assert refused == 20  # profiles whose impossible answers were tried and refused
