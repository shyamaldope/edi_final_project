"""10th / 12th / diploma / degree values must land in their own fields (2026-12-10 audit).

Bugs these tests pin down:
* a finished-diploma marksheet's "Course: Diploma ...", "Third Year" and CGPA overwrote
  the B.E. student's current course, year and CGPA (the marksheet out-ranked the bonafide);
* the same documents raised false "course level / year mismatch" warnings;
* school_board could be the diploma board, and diploma_board came out as "other";
* a current B.E. semester percentage was called "graduation percentage";
* the NSP CSSS "Class 12 board / passing year / stream" fields took the latest values;
* numeric application-only draft fields (diploma passing year, percentage) were refused;
* the college name on a bonafide certificate was never read.
"""

from datetime import date

from app.applications import service as app_service
from app.applications.form_maps import load_form_maps
from app.consistency.checker import DocView, FieldView, check_documents
from app.documents.extract import regex_find
from app.documents.normalize import normalise, parse_course

TODAY = date(2026, 12, 10)


def _doc(doc_id: int, doc_type: str, filename: str, **printed: str) -> DocView:
    """A confirmed document whose fields were read from the printed text."""
    fields: dict[str, FieldView] = {}
    for name, raw in printed.items():
        if name == "course":
            level, stream = parse_course(raw)
            fields["course_level"] = FieldView("course_level", level, raw=raw)
            fields["course_stream"] = FieldView("course_stream", stream, raw=raw)
        else:
            fields[name] = FieldView(name, normalise(name, raw), raw=raw)
    return DocView(doc_id, doc_type, fields, filename=filename)


SSC = _doc(
    1,
    "marksheet",
    "ssc.jpg",
    name="Priya Patil",
    qualification_level="10th SSC",
    school_board="MSBSHSE",
    last_exam_passing_year="2019",
    previous_marks_percentage="85.00%",
)
HSC = _doc(
    5,
    "marksheet",
    "hsc.jpg",
    name="Priya Patil",
    qualification_level="12th HSC",
    school_board="CBSE",
    last_exam_passing_year="2021",
    previous_marks_percentage="79.20%",
    course="Science",
)
DIPLOMA = _doc(
    2,
    "marksheet",
    "diploma.jpg",
    name="Priya Patil",
    qualification_level="Diploma",
    course="Diploma in Mechanical Engineering",
    course_year="Third Year",
    school_board="MSBTE",
    last_exam_passing_year="2024",
    previous_marks_percentage="78.40%",
    latest_cgpa="8.1",
    institution_name="Government Polytechnic Pune",
)
UG_SEM3 = _doc(
    3,
    "marksheet",
    "sem3.jpg",
    name="Priya Patil",
    qualification_level="UG",
    course="B.E. Computer Engineering",
    university="SPPU",
    current_semester="3",
    latest_sgpa="8.9",
    latest_cgpa="8.5",
    last_exam_passing_year="2025",
    previous_marks_percentage="84.5%",
)
BONAFIDE_BE = _doc(
    4,
    "bonafide_certificate",
    "bonafide.jpg",
    name="Priya Patil",
    course="B.E. Computer Engineering",
    course_year="Second Year",
    institution_name="Demo College of Engineering",
)


def _values(*docs: DocView) -> dict[str, object]:
    report = check_documents(list(docs), TODAY)
    return {k: v.value for k, v in report.profile.values.items()}


def test_lateral_entry_degree_student_keeps_current_course_and_past_diploma_apart() -> None:
    values = _values(SSC, DIPLOMA, UG_SEM3, BONAFIDE_BE)
    # current course: from the bonafide and the B.E. semester marksheet only
    assert values["course_level"] == "ug"
    assert values["course_year"] == 2
    assert values["latest_cgpa"] == 8.5
    assert values["latest_sgpa"] == 8.9
    assert values["current_semester"] == 3
    assert values["university"] == "SPPU"
    assert values["institution_name"] == "Demo College of Engineering"
    # the finished diploma: its own fields, board as printed
    assert values["diploma_percentage"] == 78.4
    assert values["diploma_passing_year"] == 2024
    assert values["diploma_board"] == "MSBTE"
    # 10th: its own fields; the school board is never the diploma board
    assert values["ssc_percentage"] == 85.0
    assert values["ssc_board"] == "maharashtra_state_board"
    assert values["ssc_passing_year"] == 2019
    assert values["school_board"] == "maharashtra_state_board"
    # the newest exam is the B.E. semester; it is NOT a graduation percentage
    assert values["previous_marks_percentage"] == 84.5
    assert values["last_exam_passing_year"] == 2025
    assert "graduation_percentage" not in values
    assert "hsc_percentage" not in values


def test_a_past_diploma_marksheet_raises_no_course_mismatch_warning() -> None:
    report = check_documents([SSC, DIPLOMA, UG_SEM3, BONAFIDE_BE], TODAY)
    codes = {i.code for i in report.issues}
    assert "course_level_mismatch" not in codes
    assert "course_year_mismatch" not in codes
    # ...but two documents about the CURRENT course that disagree are still flagged
    other_year = _doc(
        6, "fee_receipt", "fees.jpg", name="Priya Patil", course="B.E. Computer", course_year="3"
    )
    report = check_documents([BONAFIDE_BE, other_year], TODAY)
    assert "course_year_mismatch" in {i.code for i in report.issues}


def test_12th_and_10th_fill_their_own_fields_and_the_board_is_the_12th_board() -> None:
    values = _values(HSC, SSC)
    assert values["ssc_percentage"] == 85.0 and values["hsc_percentage"] == 79.2
    assert values["ssc_board"] == "maharashtra_state_board" and values["hsc_board"] == "cbse"
    assert values["hsc_passing_year"] == 2021 and values["ssc_passing_year"] == 2019
    assert values["hsc_stream"] == "science"
    assert values["school_board"] == "cbse"  # "Class 12 board" wins over the 10th board
    assert values["previous_marks_percentage"] == 79.2  # the newest exam
    assert values["last_exam_passing_year"] == 2021


def test_upload_order_does_not_change_the_mapping() -> None:
    forward = _values(SSC, HSC, DIPLOMA, UG_SEM3, BONAFIDE_BE)
    backward = _values(BONAFIDE_BE, UG_SEM3, DIPLOMA, HSC, SSC)
    assert forward == backward


def test_current_diploma_student_semester_marks_are_not_a_finished_diploma() -> None:
    bonafide = _doc(
        7,
        "bonafide_certificate",
        "bonafide.jpg",
        name="Asha Jadhav",
        course="Diploma in Civil Engineering",
        course_year="Second Year",
    )
    sem = _doc(
        8,
        "marksheet",
        "diploma_sem2.jpg",
        name="Asha Jadhav",
        qualification_level="Diploma",
        course="Diploma in Civil Engineering",
        school_board="MSBTE",
        current_semester="2",
        latest_cgpa="7.6",
        previous_marks_percentage="71%",
        last_exam_passing_year="2026",
    )
    ssc = _doc(
        9,
        "marksheet",
        "ssc.jpg",
        name="Asha Jadhav",
        qualification_level="SSC",
        school_board="MSBSHSE",
        previous_marks_percentage="88%",
        last_exam_passing_year="2024",
    )
    values = _values(bonafide, sem, ssc)
    assert values["course_level"] == "diploma" and values["course_year"] == 2
    assert values["latest_cgpa"] == 7.6
    assert values["ssc_percentage"] == 88.0
    assert values["school_board"] == "maharashtra_state_board"
    for key in ("diploma_percentage", "diploma_board", "diploma_passing_year"):
        assert key not in values, key


def test_degree_percentage_is_graduation_only_once_the_student_is_in_pg() -> None:
    bonafide_pg = _doc(
        10, "bonafide_certificate", "bonafide.jpg", name="Priya Patil", course="M.Tech Computer"
    )
    ug_final = _doc(
        11,
        "marksheet",
        "be_final.jpg",
        name="Priya Patil",
        qualification_level="UG",
        course="B.E. Computer Engineering",
        latest_cgpa="8.2",
        previous_marks_percentage="76.5%",
        university="SPPU",
    )
    values = _values(bonafide_pg, ug_final)
    assert values["course_level"] == "pg"
    assert values["graduation_percentage"] == 76.5
    # the B.E. CGPA / university are the PAST degree's, not the M.Tech's
    assert "latest_cgpa" not in values
    assert "university" not in values


def test_an_unlabelled_school_marksheet_is_older_than_a_semester_marksheet() -> None:
    school = _doc(
        12,
        "marksheet",
        "scan1.jpg",
        name="Priya Patil",
        school_board="Maharashtra State Board",
        previous_marks_percentage="90%",
        last_exam_passing_year="2020",
    )
    semester = _doc(
        13,
        "marksheet",
        "scan2.jpg",
        name="Priya Patil",
        university="SPPU",
        latest_sgpa="8.0",
        previous_marks_percentage="80%",
        last_exam_passing_year="2025",
    )
    values = _values(semester, school)
    assert values["previous_marks_percentage"] == 80.0
    assert values["last_exam_passing_year"] == 2025
    assert values["school_board"] == "maharashtra_state_board"


def test_institution_name_is_read_and_kept_apart_from_type_and_board() -> None:
    rows = [
        "BONAFIDE CERTIFICATE",
        "Name: Priya Patil",
        "Institution: Demo College of Engineering, Pune",
        "Institution Type: Aided",
        "Course: B.E. Computer Engineering",
    ]
    found = {f.name: f.text for f in regex_find(list(enumerate(rows)), "bonafide_certificate")}
    assert found["institution_name"] == "Demo College of Engineering, Pune"
    assert found["institution_type"] == "Aided"
    assert found["name"] == "Priya Patil"

    marksheet = [
        "Name of Student: Priya Patil",
        "Name of the College: Govt Polytechnic Pune",
        "School Board: MSBSHSE",
        "College Code: 6271",
    ]
    found = {f.name: f.text for f in regex_find(list(enumerate(marksheet)), "marksheet")}
    assert found["institution_name"] == "Govt Polytechnic Pune"
    assert found["school_board"] == "MSBSHSE"
    assert found["name"] == "Priya Patil"

    marathi = ["महाविद्यालयाचे नाव: श्री शिवाजी महाविद्यालय", "Student Name: Asha"]
    found = {f.name: f.text for f in regex_find(list(enumerate(marathi)), "fee_receipt")}
    assert found["institution_name"] == "श्री शिवाजी महाविद्यालय"
    # a document type that has no college name never gets one
    assert "institution_name" not in {
        f.name for f in regex_find([(0, "Institution: X College")], "income_certificate")
    }


def test_numeric_application_only_fields_accept_numbers_in_range() -> None:
    check = app_service.check_app_only
    assert check("diploma_passing_year", 2024) is None
    assert check("diploma_percentage", 78.4) is None
    assert check("diploma_percentage", 101) == "bad_draft_value"
    assert check("diploma_passing_year", 2024.5) == "bad_draft_value"
    assert check("diploma_passing_year", True) == "bad_draft_value"
    assert check("diploma_passing_year", "2024") == "bad_draft_value"
    assert check("hsc_board", "cbse") is None
    assert check("hsc_board", "MSBTE") == "bad_draft_value"


def test_csss_class_12_fields_come_from_the_12th_marksheet() -> None:
    csss = {f.key: f.from_ for f in load_form_maps()["in_nsp_csss"].fields}
    assert csss["school_board"] == "hsc_board"
    assert csss["last_exam_passing_year"] == "hsc_passing_year"
    assert csss["course_stream"] == "hsc_stream"


def test_pragati_diploma_form_does_not_ask_for_a_finished_diploma() -> None:
    pragati = {f.key for f in load_form_maps()["in_nsp_aicte_pragati_diploma"].fields}
    assert "ssc_percentage" in pragati
    assert not {k for k in pragati if k.startswith("diploma_")}


def _read(rows: list[str], doc_type: str = "marksheet") -> dict[str, object]:
    found = regex_find(list(enumerate(rows)), doc_type)
    return {f.name: normalise(f.name, f.text) for f in found}


def test_real_board_marksheets_give_their_level_and_board_without_labels() -> None:
    """Real SSC / HSC / MSBTE marksheets print the exam and board as titles."""
    hsc = _read(
        [
            "MAHARASHTRA STATE BOARD OF SECONDARY AND HIGHER SECONDARY EDUCATION",
            "HIGHER SECONDARY CERTIFICATE EXAMINATION - STATEMENT OF MARKS",
            "Seat No.: A123456",
            "Name: Priya Patil",
            "Percentage: 78.40%",
        ]
    )
    assert hsc["qualification_level"] == "hsc"
    assert hsc["school_board"] == "maharashtra_state_board"

    ssc = _read(
        [
            "CENTRAL BOARD OF SECONDARY EDUCATION",
            "SECONDARY SCHOOL CERTIFICATE EXAMINATION",
            "Name: Priya Patil",
            "Percentage: 91%",
        ]
    )
    assert ssc["qualification_level"] == "ssc"
    assert ssc["school_board"] == "cbse"

    msbte = _read(
        [
            "MAHARASHTRA STATE BOARD OF TECHNICAL EDUCATION",
            "Name: Priya Patil",
            "Course: Diploma in Computer Engineering",
            "Percentage: 82%",
        ]
    )
    assert msbte["qualification_level"] == "diploma"
    assert msbte["school_board"] == "other"  # the profile keeps the printed text (MSBTE)

    labelled = _read(["Examination: HSC March 2026", "Name: Priya Patil"])
    assert labelled["qualification_level"] == "hsc"
    # a labelled value always wins over a title
    both = _read(["SECONDARY SCHOOL CERTIFICATE", "Qualification Level: 12th HSC"])
    assert both["qualification_level"] == "hsc"
    # titles are only used on marksheets
    assert "qualification_level" not in _read(
        ["HIGHER SECONDARY CERTIFICATE EXAMINATION"], "bonafide_certificate"
    )


def test_hsc_title_marksheet_fills_hsc_fields_end_to_end() -> None:
    rows = [
        "MAHARASHTRA STATE BOARD OF SECONDARY AND HIGHER SECONDARY EDUCATION",
        "HIGHER SECONDARY CERTIFICATE EXAMINATION",
        "Name: Priya Patil",
        "Percentage: 78.40%",
        "Year of Passing: 2023",
    ]
    found = regex_find(list(enumerate(rows)), "marksheet")
    doc = DocView(
        20,
        "marksheet",
        {f.name: FieldView(f.name, normalise(f.name, f.text), raw=f.text) for f in found},
        filename="IMG_2031.jpg",
    )
    values = _values(doc)
    assert values["hsc_percentage"] == 78.4
    assert values["hsc_board"] == "maharashtra_state_board"
    assert values["hsc_passing_year"] == 2023
    assert "ssc_percentage" not in values


def test_titles_are_read_when_ocr_joins_the_words() -> None:
    """RapidOCR often drops the spaces of an all-caps title (seen in the live E2E run)."""
    read = _read(
        [
            "MAHARASHTRASTATEBOARDOFSECONDARYANDHIGHERSECONDARYEDUCATION",
            "SECONDARYSCHOOLCERTIFICATEEXAMINATION",
            "Name: Kavya Shinde",
        ]
    )
    assert read["qualification_level"] == "ssc"
    assert read["school_board"] == "maharashtra_state_board"
    read = _read(["HIGHERSECONDARYCERTIFICATEEXAMINATION", "CENTRALBOARDOFSECONDARYEDUCATION"])
    assert read["qualification_level"] == "hsc" and read["school_board"] == "cbse"
    read = _read(["MAHARASHTRASTATEBOARDOFTECHNICALEDUCATION"])
    assert read["qualification_level"] == "diploma" and read["school_board"] == "other"


def test_result_status_is_normalised() -> None:
    assert normalise("result_status", "PAs S") == "PASS"
    assert normalise("result_status", "Passed") == "PASS"
    assert normalise("result_status", "FAIL") == "FAIL"
    assert normalise("result_status", "A.T.K.T.") == "ATKT"
    assert normalise("result_status", "उत्तीर्ण") == "PASS"
    assert normalise("result_status", "अनुत्तीर्ण") == "FAIL"
    assert normalise("result_status", "First Class") == "First Class"


def test_a_board_title_cut_at_the_image_edge_is_still_read() -> None:
    read = _read(["MAHARASHTRASTATEBOARDOFSECONDARYANDHIGHERSEC", "Name: Kavya Shinde"])
    assert read["school_board"] == "maharashtra_state_board"


def test_latest_exam_year_and_percentage_never_come_from_two_marksheets() -> None:
    """Seen in the live run: B.E. sheet prints only a CGPA, so the 'latest exam' row showed
    the diploma's 82.6% next to the B.E. semester's 2025."""
    cgpa_only = _doc(
        30,
        "marksheet",
        "sem4.jpg",
        name="Kavya Shinde",
        qualification_level="UG",
        course="B.E. Computer Engineering",
        university="SPPU",
        current_semester="4",
        latest_cgpa="8.55",
        last_exam_passing_year="2025",
    )
    values = _values(SSC, DIPLOMA, cgpa_only, BONAFIDE_BE)
    assert values["last_exam_passing_year"] == 2025
    assert "previous_marks_percentage" not in values  # asked, not borrowed from the diploma
    assert values["diploma_percentage"] == 78.4  # still in its own field


def test_two_semester_marksheets_newest_by_semester_not_upload_order() -> None:
    sem4 = _doc(
        40, "marksheet", "a.jpg", name="P", qualification_level="UG", university="SPPU",
        current_semester="4", previous_marks_percentage="81%", last_exam_passing_year="2025",
    )  # fmt: skip
    sem3 = _doc(
        41, "marksheet", "b.jpg", name="P", qualification_level="UG", university="SPPU",
        current_semester="3", previous_marks_percentage="77%", last_exam_passing_year="2025",
    )  # fmt: skip
    values = _values(sem4, sem3)  # sem 3 was uploaded after sem 4
    assert values["previous_marks_percentage"] == 81.0


def test_printed_course_names_fill_diploma_course_and_degree_name() -> None:
    values = _values(SSC, DIPLOMA, UG_SEM3, BONAFIDE_BE)
    assert values["diploma_course"] == "Diploma in Mechanical Engineering"
    assert values["degree_name"] == "B.E. Computer Engineering"  # from the bonafide
    joined = _doc(
        50, "marksheet", "d.jpg", name="P", qualification_level="Diploma",
        school_board="MAHARASHTRASTATEBOARDOFTECHNICALEDUCATION", previous_marks_percentage="80%",
    )  # fmt: skip
    assert _values(joined, BONAFIDE_BE)["diploma_board"] == "MSBTE"
