"""Cross-document consistency checker (SPEC F4) and the verified profile.

Input: the student's documents with their extracted fields. Output:
* issues: name/DOB/... differences between documents, validity problems (wrong
  financial year, expired, issue date in the future, caste validity missing),
  unreadable values and image-quality warnings. Each issue points at the exact
  document fields (with their boxes) so the UI can show them side by side (F3).
* profile: one value per field for the rule engine, taken from the most trusted
  document: DigiLocker / QR-verified (high) > PDF text / OCR (medium) > typed (low).

Deterministic code only. No LLM is involved in any decision here.
"""

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel
from rapidfuzz import fuzz

from app.consistency.names import compare_names, to_latin
from app.documents.extract import DOCUMENT_ONLY_FIELDS
from app.rules.profile import (
    TRUST_BY_METHOD,
    DocumentIssue,
    DocumentState,
    Profile,
    ProfileValue,
    SourceMethod,
    Trust,
    ValueSource,
    financial_year_of,
    previous_financial_year,
)

Severity = Literal["warn", "fail"]
TRUST_RANK = {Trust.HIGH: 3, Trust.MEDIUM: 2, Trust.LOW: 1}
# When trust is equal, the document that is normally the reference for identity.
TYPE_PRIORITY = [
    "aadhaar",
    "birth_certificate",
    "school_leaving_certificate",
    "domicile_certificate",
    "caste_certificate",
    "caste_validity_certificate",
    "income_certificate",
    "marksheet",
    "bonafide_certificate",
    "admission_letter",
    "disability_certificate",
    "hostel_certificate",
]
NAME_FIELDS = ["name", "father_name"]
EXACT_FIELDS = {
    "date_of_birth": "fail",
    "gender": "fail",
    "category": "fail",
    # Can legitimately differ (another financial year; a course changed), so only a warning:
    "annual_family_income": "warn",
    "course_level": "warn",
    "course_stream": "warn",
    "course_year": "warn",
}
RESERVED_CATEGORIES = {"SC", "ST", "OBC", "VJNT", "SBC", "SEBC"}
# Documents about the course the student studies in NOW.
CURRENT_COURSE_DOCS = ("bonafide_certificate", "admission_letter", "fee_receipt")
# Values that describe the CURRENT course only. A marksheet of an earlier qualification
# (10th, 12th, a finished diploma before a degree) must never fill them: a diploma
# marksheet's "Third Year" or CGPA is not the B.E. student's year or CGPA.
CURRENT_COURSE_FIELDS = {
    "course_level",
    "course_stream",
    "course_year",
    "current_semester",
    "latest_sgpa",
    "latest_cgpa",
    "university",
    "institution_name",
    "institution_type",
    "admission_type",
}
# Marksheet values that are mapped per qualification level in build_profile instead of
# "first document wins" (so 10th, 12th and diploma values never overwrite each other).
PER_LEVEL_FIELDS = {
    "qualification_level",
    "marks_obtained",
    "total_marks",
    "result_status",
    "school_board",
    "last_exam_passing_year",
    "previous_marks_percentage",
}


@dataclass
class FieldView:
    name: str
    value: Any
    field_id: int | None = None
    page: int = 1
    bbox: list[float] | None = None
    method: SourceMethod = "ocr"  # how this value was obtained (sets its trust)
    raw: str | None = None  # the text as printed (masked), e.g. "MSBTE" for a board

    @property
    def trust(self) -> Trust:
        return TRUST_BY_METHOD[self.method]


@dataclass
class DocView:
    id: int
    doc_type: str | None
    fields: dict[str, FieldView] = field(default_factory=dict)
    quality_warnings: list[str] = field(default_factory=list)
    filename: str | None = None
    # The student checked the read values (CLAUDE.md rule 3). Unconfirmed documents are
    # still checked for problems, but their values never reach the eligibility profile.
    confirmed: bool = True


class IssueRef(BaseModel):
    """One document field involved in an issue (for the side-by-side view)."""

    document_id: int
    doc_type: str | None
    field: str | None = None
    field_id: int | None = None
    value: Any = None
    page: int = 1
    bbox: list[float] | None = None
    trust: Trust | None = None


class Issue(BaseModel):
    code: str  # i18n key: consistency.codes.<code>
    severity: Severity
    field: str | None = None
    reference: IssueRef | None = None  # the trusted value it was compared with
    documents: list[IssueRef] = []  # the document(s) with the problem
    detail: dict[str, Any] = {}


class QualificationRecord(BaseModel):
    document_id: int
    filename: str | None = None
    qualification_level: str  # ssc | hsc | diploma | ug | pg | latest
    board_or_university: str | None = None
    course: str | None = None
    passing_year: int | None = None
    percentage: float | None = None
    sgpa: float | None = None
    cgpa: float | None = None
    marks_obtained: int | float | None = None
    total_marks: int | float | None = None
    result_status: str | None = None
    confirmed: bool = False


class ConsistencyReport(BaseModel):
    issues: list[Issue]
    profile: Profile
    qualifications: list[QualificationRecord] = []

    @property
    def fails(self) -> int:
        return sum(i.severity == "fail" for i in self.issues)


def _ref(doc: DocView, f: FieldView | None = None) -> IssueRef:
    if f is None:
        return IssueRef(document_id=doc.id, doc_type=doc.doc_type)
    return IssueRef(
        document_id=doc.id,
        doc_type=doc.doc_type,
        field=f.name,
        field_id=f.field_id,
        value=f.value,
        page=f.page,
        bbox=f.bbox,
        trust=f.trust,
    )


def _rank(doc: DocView, f: FieldView) -> tuple[int, int, int]:
    """Higher = better reference: trust first, then (for the current course's fields) a
    bonafide / admission letter / fee receipt over a marksheet, then the usual identity
    document."""
    priority = TYPE_PRIORITY.index(doc.doc_type) if doc.doc_type in TYPE_PRIORITY else 99
    course_doc = int(f.name in CURRENT_COURSE_FIELDS and doc.doc_type in CURRENT_COURSE_DOCS)
    return TRUST_RANK[f.trust], course_doc, -priority


def _holders(docs: list[DocView], name: str) -> list[tuple[DocView, FieldView]]:
    """Documents that have a READ value for this field, most trusted first."""
    found = [
        (d, d.fields[name]) for d in docs if d.fields.get(name) and d.fields[name].value is not None
    ]
    return sorted(found, key=lambda pair: _rank(*pair), reverse=True)


# ------------------------------------------------------------------ comparisons


def compare_text_fields(docs: list[DocView]) -> list[Issue]:
    """Names, father's names and caste: compared with the name matcher."""
    issues: list[Issue] = []
    for name in [*NAME_FIELDS, "caste"]:
        holders = _holders(docs, name)
        if len(holders) < 2:
            continue
        ref_doc, ref_field = holders[0]
        for doc, f in holders[1:]:
            match = compare_names(str(ref_field.value), str(f.value))
            if match.verdict == "match":
                continue
            issues.append(
                Issue(
                    code=f"{name}_mismatch",
                    severity="warn" if match.verdict == "minor" else "fail",
                    field=name,
                    reference=_ref(ref_doc, ref_field),
                    documents=[_ref(doc, f)],
                    detail={
                        "verdict": match.verdict,
                        "reason": match.reason,
                        "score": match.score,
                        "diff_reference": match.diff_a,
                        "diff_document": match.diff_b,
                    },
                )
            )
    return issues


def compare_exact_fields(docs: list[DocView]) -> list[Issue]:
    issues: list[Issue] = []
    current = current_course_level(docs)
    for name, severity in EXACT_FIELDS.items():
        holders = _holders(docs, name)
        if name in CURRENT_COURSE_FIELDS:
            # A 10th / 12th / finished-diploma marksheet describes an EARLIER course, so
            # "Diploma" there vs "B.E." on the bonafide is not a mismatch.
            holders = [(d, f) for d, f in holders if not is_past_marksheet(d, current)]
        for doc, f in holders[1:]:
            ref_doc, ref_field = holders[0]
            if f.value != ref_field.value:
                issues.append(
                    Issue(
                        code=f"{name}_mismatch",
                        severity=severity,
                        field=name,
                        reference=_ref(ref_doc, ref_field),
                        documents=[_ref(doc, f)],
                    )
                )
    # District: spelling may vary ("Ahmednagar" / "Ahmadnagar"); a real difference
    # can be legitimate (a student who moved), so it is a warning.
    holders = _holders(docs, "district")
    for doc, f in holders[1:]:
        ref_doc, ref_field = holders[0]
        # Marathi "पुणे" vs English "Pune": compare both in Latin letters.
        score = fuzz.ratio(to_latin(str(f.value)).lower(), to_latin(str(ref_field.value)).lower())
        if score < 85:
            issues.append(
                Issue(
                    code="district_mismatch",
                    severity="warn",
                    field="district",
                    reference=_ref(ref_doc, ref_field),
                    documents=[_ref(doc, f)],
                    detail={"score": score},
                )
            )
    return issues


# ------------------------------------------------------------------ validity


def _date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)) if value else None
    except ValueError:
        return None


def validity(docs: list[DocView], as_of: date) -> list[Issue]:
    issues: list[Issue] = []
    current = financial_year_of(as_of)
    allowed = [current, previous_financial_year(current)]
    for doc in docs:
        fy = doc.fields.get("financial_year")
        if doc.doc_type == "income_certificate" and fy and fy.value and fy.value not in allowed:
            issues.append(
                Issue(
                    code="wrong_financial_year",
                    severity="fail",
                    field="financial_year",
                    documents=[_ref(doc, fy)],
                    detail={"found": fy.value, "allowed": allowed},
                )
            )
        expiry = doc.fields.get("expiry_date")
        if expiry and (day := _date(expiry.value)) and day < as_of:
            issues.append(
                Issue(
                    code="expired",
                    severity="fail",
                    field="expiry_date",
                    documents=[_ref(doc, expiry)],
                    detail={"expired_on": str(day)},
                )
            )
        issued = doc.fields.get("issue_date")
        if issued and (day := _date(issued.value)) and day > as_of:
            issues.append(
                Issue(
                    code="future_issue_date",
                    severity="fail",
                    field="issue_date",
                    documents=[_ref(doc, issued)],
                    detail={"issue_date": str(day)},
                )
            )
    types = {d.doc_type for d in docs}
    for doc in docs:
        category = doc.fields.get("category")
        if (
            doc.doc_type == "caste_certificate"
            and category
            and category.value in RESERVED_CATEGORIES
            and "caste_validity_certificate" not in types
        ):
            # Many schemes for reserved categories also ask for the validity
            # certificate; the scheme rules decide whether it is required.
            issues.append(
                Issue(
                    code="caste_validity_missing",
                    severity="warn",
                    field="category",
                    documents=[_ref(doc, category)],
                )
            )
    return issues


def readability(docs: list[DocView]) -> list[Issue]:
    issues: list[Issue] = []
    for doc in docs:
        if doc.doc_type is None:
            issues.append(Issue(code="unknown_type", severity="warn", documents=[_ref(doc)]))
        for f in doc.fields.values():
            if f.value is None:
                issues.append(
                    Issue(
                        code="field_not_read",
                        severity="warn",
                        field=f.name,
                        documents=[_ref(doc, f)],
                    )
                )
        if doc.quality_warnings:
            issues.append(
                Issue(
                    code="image_quality",
                    severity="warn",
                    documents=[_ref(doc)],
                    detail={"quality": doc.quality_warnings},
                )
            )
    return issues


def missing_documents(docs: list[DocView], expected: list[str]) -> list[Issue]:
    have = {d.doc_type for d in docs}
    return [
        Issue(code="missing_document", severity="fail", detail={"doc_type": t})
        for t in expected
        if t not in have
    ]


# ------------------------------------------------------------------ profile


def unconfirmed(docs: list[DocView]) -> list[Issue]:
    """A read document the student has not confirmed yet: its values are not used."""
    return [
        Issue(code="not_confirmed", severity="warn", documents=[_ref(doc)])
        for doc in docs
        if doc.doc_type and not doc.confirmed
    ]


QUAL_ORDER = {"latest": 0, "ssc": 1, "hsc": 2, "diploma": 3, "ug": 4, "pg": 5}
# Course levels (field registry) in the same order, to compare with a marksheet's level.
COURSE_ORDER = {
    "pre_matric": 0,
    "ssc": 1,
    "hsc": 2,
    "iti": 2,
    "diploma": 3,
    "ug": 4,
    "pg": 5,
    "phd": 6,
}
# A marksheet with no level printed but with these values is from the current course
# (a semester / year marksheet); without them it is most likely a school marksheet.
_COURSE_MARKSHEET_FIELDS = ("university", "current_semester", "latest_sgpa", "latest_cgpa")


def _infer_qualification_level(doc: DocView) -> str:
    explicit = doc.fields.get("qualification_level")
    if explicit and explicit.value in ("ssc", "hsc", "diploma", "ug", "pg"):
        return str(explicit.value)
    hint_parts = [
        doc.filename or "",
        str(doc.fields["course"].value)
        if "course" in doc.fields and doc.fields["course"].value
        else "",
        str(doc.fields["school_board"].value)
        if "school_board" in doc.fields and doc.fields["school_board"].value
        else "",
        # The level read from a printed "Course:" row (e.g. "Diploma in ..." -> diploma).
        str(doc.fields["course_level"].value)
        if "course_level" in doc.fields and doc.fields["course_level"].value
        else "",
    ]
    hint = " ".join(hint_parts).lower().replace("_", " ")
    if any(k in hint for k in ("10th", "ssc", "s.s.c", "matric")):
        return "ssc"
    if any(k in hint for k in ("12th", "hsc", "h.s.c", "higher secondary")):
        return "hsc"
    if any(k in hint for k in ("diploma", "polytechnic", "msbte")):
        return "diploma"
    if any(k in hint for k in ("m.e", "m.tech", "m.sc", "post graduat")) or re.search(
        r"\bpg\b", hint
    ):
        return "pg"
    if any(k in hint for k in ("b.e", "b.tech", "b.sc", "degree", "graduation")) or re.search(
        r"\bug\b", hint
    ):
        return "ug"
    return "latest"


def _marksheet_order(doc: DocView) -> int:
    """Oldest qualification first. A marksheet with no level but with semester / SGPA /
    CGPA / university is the newest (current course); without them it sorts first."""
    level = _infer_qualification_level(doc)
    if level == "latest":
        has_course_values = any(_fv(doc, n) is not None for n in _COURSE_MARKSHEET_FIELDS)
        return 6 if has_course_values else 0
    return QUAL_ORDER[level]


def current_course_level(docs: list[DocView]) -> str | None:
    """The level of the course the student studies in now: from a bonafide / admission
    letter / fee receipt if one has it, else the highest marksheet level. None = unknown."""
    course_docs = [
        (d, d.fields["course_level"])
        for d in docs
        if d.doc_type in CURRENT_COURSE_DOCS
        and d.fields.get("course_level") is not None
        and d.fields["course_level"].value is not None
    ]
    if course_docs:
        best = max(course_docs, key=lambda pair: _rank(*pair))
        return str(best[1].value)
    levels = [
        _infer_qualification_level(d)
        for d in docs
        if d.doc_type == "marksheet" and _infer_qualification_level(d) != "latest"
    ]
    return max(levels, key=lambda lv: QUAL_ORDER[lv]) if levels else None


def is_past_marksheet(doc: DocView, current_level: str | None) -> bool:
    """True for a marksheet of an EARLIER qualification than the current course."""
    if doc.doc_type != "marksheet" or current_level is None:
        return False
    level = _infer_qualification_level(doc)
    if level == "latest":
        return False  # no level printed: treated as the current course's marksheet
    return COURSE_ORDER.get(level, 0) < COURSE_ORDER.get(current_level, 0)


def _fv(doc: DocView, name: str) -> Any:
    f = doc.fields.get(name)
    return f.value if f is not None else None


def extract_qualifications(docs: list[DocView]) -> list[QualificationRecord]:
    out: list[QualificationRecord] = []
    for doc in docs:
        if doc.doc_type != "marksheet":
            continue
        level = _infer_qualification_level(doc)
        board = _fv(doc, "university") or _fv(doc, "school_board")
        out.append(
            QualificationRecord(
                document_id=doc.id,
                filename=doc.filename,
                qualification_level=level,
                board_or_university=str(board) if board is not None else None,
                course=str(_fv(doc, "course") or _fv(doc, "course_stream"))
                if (_fv(doc, "course") or _fv(doc, "course_stream")) is not None
                else None,
                passing_year=_fv(doc, "last_exam_passing_year"),
                percentage=_fv(doc, "previous_marks_percentage"),
                sgpa=_fv(doc, "latest_sgpa"),
                cgpa=_fv(doc, "latest_cgpa"),
                marks_obtained=_fv(doc, "marks_obtained"),
                total_marks=_fv(doc, "total_marks"),
                result_status=str(_fv(doc, "result_status"))
                if _fv(doc, "result_status") is not None
                else None,
                confirmed=doc.confirmed,
            )
        )
    return out


def _set_pv(
    values: dict[str, ProfileValue], key: str, value: Any, doc: DocView, f: FieldView
) -> None:
    if value is None:
        return
    values[key] = ProfileValue(
        value=value,
        source=ValueSource(
            method=f.method,
            trust=f.trust,
            document_id=str(doc.id),
            document_type=doc.doc_type,
            field_id=str(f.field_id) if f.field_id else None,
        ),
    )


def _board_text(f: FieldView) -> str:
    """A diploma board as printed ("MSBTE"), not the school-board category ("other").
    The Maharashtra technical board is written as "MSBTE" however the OCR joined it."""
    if f.value == "other" and f.raw:
        joined = re.sub(r"[^a-z]", "", f.raw.lower())
        if "msbte" in joined or "maharashtrastateboardoftechnicaleducation" in joined:
            return "MSBTE"
        return f.raw.strip()
    return str(f.value)


def _course_text(doc: DocView) -> str | None:
    """The course name as printed ("Diploma in Computer Engineering"): the raw text of
    the course row (course_level / course_stream were both read from it)."""
    for name in ("course_level", "course_stream"):
        f = doc.fields.get(name)
        if f is not None and f.raw and f.raw.strip():
            return f.raw.strip()
    stream = _fv(doc, "course_stream")
    return str(stream) if stream is not None else None


def _exam_key(doc: DocView) -> tuple[int, int, int, int]:
    """Oldest exam first: qualification level, then passing year, then semester."""
    year = _fv(doc, "last_exam_passing_year")
    sem = _fv(doc, "current_semester")
    return (
        _marksheet_order(doc),
        year if isinstance(year, int) else 0,
        sem if isinstance(sem, int) else 0,
        doc.id,
    )


def _map_marksheets(
    values: dict[str, ProfileValue], usable: list[DocView], current: str | None
) -> None:
    """Each confirmed marksheet fills the fields of ITS OWN qualification level, so the
    10th, 12th, diploma and degree values never overwrite each other:
      10th    -> ssc_percentage, ssc_board, ssc_passing_year
      12th    -> hsc_percentage, hsc_board, hsc_passing_year, hsc_stream
      diploma -> diploma_percentage, diploma_board, diploma_passing_year, diploma_course
      degree  -> graduation_percentage (only when the student is now past that degree)
    previous_marks_percentage and last_exam_passing_year both come from the SAME, most
    recent marksheet (never the year of one exam with the percentage of another; when
    that marksheet prints only a CGPA, the percentage stays empty and is asked).
    school_board = the 12th board, else the 10th board (never a diploma / university board).
    """
    marksheets = [d for d in usable if d.doc_type == "marksheet"]
    marksheets.sort(key=_exam_key)  # oldest exam first
    # diploma_* = a FINISHED diploma (lateral entry to a degree). A bonafide / admission
    # letter / fee receipt saying the student is in a diploma now means its marksheets are
    # semester marksheets of the current course, not a qualifying diploma.
    studying_diploma_now = current == "diploma" and any(
        d.doc_type in CURRENT_COURSE_DOCS and _fv(d, "course_level") == "diploma" for d in usable
    )
    for doc in marksheets:
        level = _infer_qualification_level(doc)
        pct = doc.fields.get("previous_marks_percentage")
        board = doc.fields.get("school_board")
        univ = doc.fields.get("university")
        year = doc.fields.get("last_exam_passing_year")
        stream = doc.fields.get("course_stream")
        course = doc.fields.get("course") or stream
        has_pct = pct is not None and pct.value is not None
        has_board = board is not None and board.value is not None
        has_year = year is not None and year.value is not None
        if level in ("ssc", "hsc"):
            if pct is not None and has_pct:
                _set_pv(values, f"{level}_percentage", pct.value, doc, pct)
            if board is not None and has_board:
                _set_pv(values, f"{level}_board", board.value, doc, board)
            if year is not None and has_year:
                _set_pv(values, f"{level}_passing_year", year.value, doc, year)
            if level == "hsc" and stream is not None and stream.value is not None:
                _set_pv(values, "hsc_stream", stream.value, doc, stream)
        elif level == "diploma" and not studying_diploma_now:
            if pct is not None and has_pct:
                _set_pv(values, "diploma_percentage", pct.value, doc, pct)
            if board is not None and has_board:
                _set_pv(values, "diploma_board", _board_text(board), doc, board)
            elif univ is not None and univ.value is not None:
                _set_pv(values, "diploma_board", univ.value, doc, univ)
            if year is not None and has_year:
                _set_pv(values, "diploma_passing_year", year.value, doc, year)
            course_name = _course_text(doc)
            if course is not None and course_name:
                _set_pv(values, "diploma_course", course_name, doc, course)
        elif level in ("ug", "pg") and pct is not None and has_pct:
            # A degree's percentage is "graduation percentage" only once the student has
            # moved past it (e.g. now in PG); a current B.E. semester is not graduation.
            if level == "pg" or COURSE_ORDER.get(current or "", 0) > COURSE_ORDER["ug"]:
                _set_pv(values, "graduation_percentage", pct.value, doc, pct)
    if marksheets:  # the latest exam: percentage and year from the same marksheet
        newest = marksheets[-1]
        for key, name in (
            ("previous_marks_percentage", "previous_marks_percentage"),
            ("last_exam_passing_year", "last_exam_passing_year"),
        ):
            f = newest.fields.get(name)
            if f is not None and f.value is not None:
                _set_pv(values, key, f.value, newest, f)
    # school_board: the 12th board, else the 10th board, else an unlabelled school marksheet.
    for key in ("hsc_board", "ssc_board"):
        if key in values:
            values["school_board"] = values[key].model_copy()
            break
    else:
        for doc in marksheets:
            board = doc.fields.get("school_board")
            if (
                board is not None
                and board.value is not None
                and _infer_qualification_level(doc) == "latest"
            ):
                _set_pv(values, "school_board", board.value, doc, board)
                break


def build_profile(docs: list[DocView], issues: list[Issue]) -> Profile:
    values: dict[str, ProfileValue] = {}
    usable = [d for d in docs if d.confirmed]  # rule 3: only student-confirmed values
    current = current_course_level(usable)
    names = {name for d in usable for name in d.fields} - DOCUMENT_ONLY_FIELDS - PER_LEVEL_FIELDS
    for name in sorted(names):
        holders = _holders(usable, name)
        if name in CURRENT_COURSE_FIELDS:
            holders = [(d, f) for d, f in holders if not is_past_marksheet(d, current)]
        if not holders:
            continue
        doc, f = holders[0]
        _set_pv(values, name, f.value, doc, f)
    _map_marksheets(values, usable, current)
    # "Degree or diploma name" = the current course as printed on the document that gave
    # the course level (bonafide first), e.g. "B.E. Computer Engineering".
    level_holders = [
        (d, f) for d, f in _holders(usable, "course_level") if not is_past_marksheet(d, current)
    ]
    if "degree_name" not in values and level_holders:
        doc, f = level_holders[0]
        printed = _course_text(doc)
        if printed:
            _set_pv(values, "degree_name", printed, doc, f)
    states = []
    for doc in docs:
        if doc.doc_type is None:
            continue
        mine = [i for i in issues if any(r.document_id == doc.id for r in i.documents)]
        fy = doc.fields.get("financial_year")
        states.append(
            DocumentState(
                document_id=str(doc.id),
                type=doc.doc_type,
                financial_year=fy.value if fy else None,
                issue_date=_date(doc.fields["issue_date"].value)
                if "issue_date" in doc.fields
                else None,
                expiry_date=_date(doc.fields["expiry_date"].value)
                if "expiry_date" in doc.fields
                else None,
                issues=[
                    DocumentIssue(code=i.code, severity=i.severity, field=i.field) for i in mine
                ],
            )
        )
    return Profile(values=values, documents=states)


def check_documents(
    docs: list[DocView], as_of: date, expected_types: list[str] | None = None
) -> ConsistencyReport:
    issues = (
        compare_text_fields(docs)
        + compare_exact_fields(docs)
        + validity(docs, as_of)
        + readability(docs)
        + missing_documents(docs, expected_types or [])
        + unconfirmed(docs)
    )
    issues.sort(key=lambda i: (i.severity != "fail", i.code))
    return ConsistencyReport(
        issues=issues,
        profile=build_profile(docs, issues),
        qualifications=extract_qualifications(docs),
    )
