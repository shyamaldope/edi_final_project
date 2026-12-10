# ruff: noqa: E501  (rule quotes are copied verbatim from the official pages)
"""Write the REAL Maharashtra student schemes to backend/data/real_schemes/*.json.

Every value below was copied by hand from the scheme's public page on the official
MahaDBT portal (https://mahadbt.maharashtra.gov.in, "All Schemes" -> scheme page) on the
date in VERIFIED_ON. Each condition carries the exact sentence it came from (`quote`).
Nothing here is invented (CLAUDE.md rule 2):
  * conditions the portal states clearly become rules;
  * conditions no profile field can express become `unmapped_conditions`
    ("check manually"), never guesses;
  * benefit amounts that depend on course group / fee structure stay `amount: null`.

The GR PDFs linked from each page were NOT cross-checked (verification.gr_cross_checked
= false). A reviewer should do that before treating a scheme as final.

Run:  python scripts/build_real_schemes.py      (re-writes the JSON files)
The JSON files are the reviewed artifacts; this script only keeps them consistent.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "backend" / "data" / "real_schemes"
VERIFIED_ON = "2026-12-06"
PORTAL = "https://mahadbt.maharashtra.gov.in"
PAGE = PORTAL + "/SchemeData/SchemeData?str="
NOTE = (
    "Copied from the scheme's page on the MahaDBT 1.0 portal (applications for AY 2025-26). "
    "The portal says AY 2026-27 applications are accepted only on MahaDBT 2.0 "
    "(https://mahadbt2.maharashtra.gov.in/); rules there were not compared. "
    "The linked GR PDF was not cross-checked."
)

SJSA = "Social Justice and Special Assistance Department"
TDD = "Tribal Development Department"
DHE = "Directorate of Higher Education (DHE)"
DTE = "Directorate of Technical Education (DTE)"
DMER = "Directorate of Medical Education and Research (DMER)"
OBCW = "VJNT, OBC and SBC Welfare Department"
MINORITY = "Minority Development Department"


def c(rid: str, field: str, op: str, value: Any, quote: str, doc: str) -> dict[str, Any]:
    """One rule with the exact source sentence."""
    return {
        "id": rid,
        "field": field,
        "op": op,
        "value": value,
        "source": {"doc_id": doc, "page": None, "quote": quote},
    }


def anyof(rid: str, *nodes: dict[str, Any]) -> dict[str, Any]:
    return {"id": rid, "any": list(nodes)}


def manual(
    text: str, doc: str, reason: str = "No profile field expresses this condition"
) -> dict[str, Any]:
    return {"text": text, "reason": reason, "source": {"doc_id": doc, "page": None, "quote": text}}


def doc(kind: str, mandatory: bool = True, note: str | None = None) -> dict[str, Any]:
    return {"type": kind, "mandatory": mandatory, "validity": None, "note": note}


def scheme(
    sid: str,
    page_key: str,
    gr_pdf: str | None,
    name: str,
    department: str,
    benefit: str,
    rules: list[dict[str, Any]],
    documents: list[dict[str, Any]],
    unmapped: list[str],
    groups: list[str],
    levels: list[str],
    level: str = "state",
) -> dict[str, Any]:
    doc_id = f"mahadbt_{sid}"
    sources = [{"doc_id": doc_id, "url": PAGE + page_key, "title": f"MahaDBT scheme page: {name}"}]
    if gr_pdf:
        number = gr_pdf.removeprefix("/PDF/").removesuffix(".pdf")
        sources.append(
            {
                "doc_id": f"mahadbt_pdf_{number}",
                "url": PORTAL + gr_pdf,
                "title": f"Government Resolution PDF {number} linked from the scheme page",
            }
        )
    for rule in rules:
        _set_doc(rule, doc_id)
    return {
        "scheme_id": sid,
        "version": 1,
        "status": "approved",
        "synthetic": False,
        "name": {"en": name, "mr": None, "hi": None},
        "department": department,
        "state": "MH",
        "beneficiary_type": ["student"],
        "benefit": {"description": {"en": benefit}, "amount": None, "amount_verified": False},
        "application_window": {"start": None, "end": None},
        "criteria": {"id": "root", "all": rules},
        "required_documents": documents,
        "unmapped_conditions": [manual(t, doc_id) for t in unmapped],
        "sources": sources,
        "extraction": {"method": "manual"},
        "reviewed_by": None,
        "reviewed_at": None,
        "official_link": PAGE + page_key,
        "verification": {
            "status": "verified",
            "last_verified": VERIFIED_ON,
            "source_kind": "official_portal",
            "gr_cross_checked": False,
            "notes": NOTE,
        },
        "catalogue": {
            "level": level,
            "portal": "MahaDBT",
            "target_groups": groups,
            "education_levels": levels,
        },
    }


def _set_doc(node: dict[str, Any], doc_id: str) -> None:
    if "source" in node and node["source"]["doc_id"] == "":
        node["source"]["doc_id"] = doc_id
    for child in node.get("all", []) + node.get("any", []):
        _set_doc(child, doc_id)


def r(rid: str, field: str, op: str, value: Any, quote: str) -> dict[str, Any]:
    """A rule whose doc_id is filled in by scheme()."""
    return c(rid, field, op, value, quote, "")


POST_MATRIC = ["hsc", "iti", "diploma", "ug", "pg", "phd"]

SCHEMES: list[dict[str, Any]] = [
    # 1 -------------------------------------------------------------------------
    scheme(
        "mh_sjsa_goi_post_matric_sc",
        "E9DDFA703C38E51ACE99921E698B1EE85995B38445F14746E1B0DD7E66FFF88B",
        "/PDF/1.pdf",
        "Government of India Post-Matric Scholarship",
        SJSA,
        "Maintenance allowance per month (by course group, day scholar or hosteller, max 10 months), "
        "additional allowances for students with disabilities, and all compulsory fees (tuition, exam "
        "and other fees) payable to the institute. Exact rates: see the official page.",
        [
            r(
                "income",
                "annual_family_income",
                "<=",
                250000,
                "The parents/Guardian annual income shall be less than or equal to Rs. 2,50,000.",
            ),
            r(
                "category",
                "category",
                "in",
                ["SC", "NB"],
                "Student category shall belong to Scheduled caste or Navbouddha",
            ),
            r(
                "domicile",
                "domicile_state",
                "==",
                "MH",
                "Student shall belong to resident of Maharashtra",
            ),
            r("ssc", "passed_ssc", "==", True, "Student should be passes SSC/equivalent Matric."),
        ],
        [
            doc("income_certificate", note="Income Certificate (Provided by Tahesildar)"),
            doc("caste_certificate"),
            doc(
                "marksheet",
                note="Mark sheet for last appeared examination; mark sheet for SSC or HSC",
            ),
            doc("gap_certificate", False, "Gap & Self Declaration (if required)"),
            doc("hostel_certificate", False, "Hostel Certificate (if required)"),
        ],
        [
            "Failure: if student fail first time then should avail Exam fees & maintenance allowance. If fails second time in same class then he/she will not get any allowance and after two drops he will pass and go to next class then he will be eligible.",
            "In case of student studying out of Maharashtra then same rules are applicable as per GOI.",
            "Only 2 professional Courses are allowed.",
        ],
        ["SC", "Neo-Buddhist"],
        POST_MATRIC,
        level="centrally_sponsored",
    ),
    # 2 -------------------------------------------------------------------------
    scheme(
        "mh_sjsa_freeship_sc",
        "E9DDFA703C38E51AE0CB048159E784170A4F3BD768B3A64E4772B0EF7B9990B2",
        "/PDF/2.pdf",
        "Post-Matric Tuition Fee and Examination Fee (Freeship)",
        SJSA,
        "Tuition fees, exam fees and other fees which are mandatory or compulsorily payable by the "
        "student to the institution.",
        [
            r(
                "income",
                "annual_family_income",
                ">",
                250000,
                "The parents / Guardian annual income above Rs. 250000.to unlimited.",
            ),
            r(
                "category",
                "category",
                "in",
                ["SC", "NB"],
                "Student category should be Scheduled caste or Neo bouddhist",
            ),
            r(
                "domicile",
                "domicile_state",
                "==",
                "MH",
                "Student should be resident of Maharashtra",
            ),
            r("ssc", "passed_ssc", "==", True, "Student should be passes SSC/equivalent Matric."),
            r(
                "inst_mh",
                "institution_in_maharashtra",
                "==",
                True,
                "Institute should be located in Maharashtra & shall be government recognized.",
            ),
            r(
                "inst_rec",
                "institution_recognised",
                "==",
                True,
                "Institute should be located in Maharashtra & shall be government recognized.",
            ),
            {
                "id": "cap_if_professional",
                "any": [
                    r(
                        "not_prof",
                        "is_professional_course",
                        "==",
                        False,
                        "For Professional Courses student should admit through CAP round only",
                    ),
                    r(
                        "cap",
                        "admission_type",
                        "==",
                        "cap",
                        "For Professional Courses student should admit through CAP round only",
                    ),
                ],
            },
            r(
                "failures",
                "failures_in_course",
                "<=",
                1,
                "Only 1 Failure is allowed in whole curriculum.",
            ),
        ],
        [
            doc("income_certificate", note="Income Certificate (Provided by Tahesildar)"),
            doc("caste_certificate"),
            doc("caste_validity_certificate"),
            doc(
                "marksheet",
                note="Mark sheet for last appeared examination; mark sheet for SSC or HSC",
            ),
            doc("hostel_certificate", False, "Hostel Certificate (if required)"),
            doc("cap_allotment_letter", note="CAP round allotment letter"),
        ],
        [],
        ["SC", "Neo-Buddhist"],
        POST_MATRIC,
    ),
    # 3 -------------------------------------------------------------------------
    scheme(
        "mh_sjsa_maintenance_professional_sc",
        "E9DDFA703C38E51A178A7905AEC2C82CFA6A7ADA9024B0C242EEB3AA7065D22A",
        "/PDF/3.pdf",
        "Maintenance Allowance for student Studying in professional courses",
        SJSA,
        "Maintenance allowance for professional-course students living in a hostel, from hostel joining "
        "to the exam (max 10 months): Rs 500-700 per month in Government hostels and Rs 500-1000 per month "
        "for students eligible for but not admitted to Government hostels, by course duration.",
        [
            r(
                "category",
                "category",
                "==",
                "SC",
                "Benefits of maintenance allowance are paid to SC Students studying in professional courses and living in hostel attached to professional colleges.",
            ),
            r(
                "professional",
                "is_professional_course",
                "==",
                True,
                "Student should be admitted in professional Course.",
            ),
            r(
                "goi",
                "goi_post_matric_scholarship_holder",
                "==",
                True,
                "Students should be the scholarship holder of Government of India",
            ),
            r(
                "income",
                "annual_family_income",
                "<=",
                250000,
                "The limit of income will be applicable as per the Government of India scholarship scheme i.e. annual income limit less than or equal to 2.5 lac",
            ),
            r(
                "hostel",
                "is_hosteller",
                "==",
                True,
                "Students who are studying in the professional curriculum and residing in Hostel (Government. or Institutes Hostel or outside).",
            ),
        ],
        [
            doc("caste_certificate"),
            doc("income_certificate", note="Parents Income Cert."),
            doc("fee_receipt", note="College Admission Receipt"),
            doc(
                "hostel_certificate",
                False,
                "Warden Letter (If student not getting admission in hostel)",
            ),
        ],
        [],
        ["SC", "professional courses", "hostel residents"],
        ["diploma", "ug", "pg"],
    ),
    # 4 -------------------------------------------------------------------------
    scheme(
        "mh_sjsa_shahu_merit_sc",
        "E9DDFA703C38E51ADF0B5B3136AAAD4C06BEFD7079D45EBAADC7F5BA9DCAA1F3",
        "/PDF/4.pdf",
        "Rajarshri Chhatrapati Shahu Maharaj Merit Scholarship",
        SJSA,
        "Rs. 300 per month for 10 months for two years (11th and 12th Std.), in addition to the GOI "
        "scholarship and Freeship.",
        [
            r("category", "category", "==", "SC", "Student should belong to SC."),
            r("level", "course_level", "==", "hsc", "Students must be Studying in 11th or 12th."),
            r("marks", "ssc_percentage", ">=", 75, "Students should secure 75% and above in 10th."),
            r(
                "domicile",
                "domicile_state",
                "==",
                "MH",
                "Student should be resident of Maharashtra",
            ),
        ],
        [
            doc("caste_certificate"),
            doc("marksheet", note="10th Mark sheet"),
            doc("school_leaving_certificate", note="TC/LC"),
            doc("fee_receipt", note="11th Admission Receipt"),
        ],
        ["There is no income limit for the Scholarship."],
        ["SC", "merit"],
        ["hsc"],
    ),
    # 5 -------------------------------------------------------------------------
    scheme(
        "mh_disability_post_matric",
        "E9DDFA703C38E51ABCC44582035F06CB9B6B2704869FE16E9E8F561A36261D4D",
        "/PDF/5.pdf",
        "Post-Matric Scholarship for persons with disability",
        "Department of Disability (listed under Social Justice and Special Assistance on MahaDBT)",
        "Maintenance allowance per month by course group (A-E), day scholar or hosteller (max 10 months); "
        "reader allowance for blind students; all compulsory fees; study-tour and project allowances "
        "where applicable. Exact rates: see the official page.",
        [
            r(
                "disability",
                "disability_percentage",
                ">=",
                40,
                "Student should be disable. (40% or above)",
            ),
            r(
                "domicile",
                "domicile_state",
                "==",
                "MH",
                "Student should be residential of Maharashtra.",
            ),
            r(
                "recognised",
                "institution_recognised",
                "==",
                True,
                "Student should be Studying in recognized University or Recognized institute.",
            ),
            r(
                "employment",
                "in_full_time_employment",
                "==",
                False,
                "If candidate is working full time employment then he/she is not eligible.",
            ),
        ],
        [
            doc("marksheet", note="Mark- Sheet for the last appeared examination"),
            doc("domicile_certificate"),
            doc("disability_certificate"),
            doc("guardian_certificate", note="Guardian Certificate"),
            doc(
                "gap_certificate",
                False,
                "(Only for Group A) If Gap in Education then Gap Certificate is must",
            ),
        ],
        [
            "The scholarship will not be applicable if the candidate fails or quit the same course in the applied course (incomplete course).",
            "For Group B, C, D, and E: If the student fails then he will not be eligible for this scheme.",
            "For Group A: If the student fails 1 time, he may be eligible for this scheme, but he will not be eligible if he fails Second time during the full time of education.",
            "Candidate only can apply Shahu Maharaj Merit Schol with this Scheme. cant apply for another scheme.",
        ],
        ["students with disabilities"],
        POST_MATRIC,
    ),
    # 12 ------------------------------------------------------------------------
    scheme(
        "mh_dhe_shahu_fee_ebc",
        "E9DDFA703C38E51AA86467549C6E0CFFDFD61E992C8610ED352EC9DEF886C9CD",
        None,
        "Rajarshi Chhatrapati Shahu Maharaj Shikshan Shulkh Shishyavrutti Scheme (DHE)",
        DHE,
        "Tuition fee: 50% or 100% depending on family income (up to Rs 2.50 lakh / Rs 2.50-8 lakh), "
        "professional or non-professional course, girl or boy and college type; exam fee 50% or 100%. "
        "Exact table: see the official page.",
        [
            anyof(
                "domicile",
                r(
                    "domicile_mh",
                    "domicile_state",
                    "==",
                    "MH",
                    "Applicant should be Domicile of Maharashtra and applicant belongs to Maharashtra State and Karnataka state border can apply for scheme.",
                ),
                r(
                    "border",
                    "karnataka_border_resident",
                    "==",
                    True,
                    "Applicant should be Domicile of Maharashtra and applicant belongs to Maharashtra State and Karnataka state border can apply for scheme.",
                ),
            ),
            r(
                "income",
                "annual_family_income",
                "<=",
                800000,
                "Family annual income limit is upto Rs. 8.00 lakh.",
            ),
            r(
                "children",
                "among_first_two_children",
                "==",
                True,
                "As per Government Resolution first two children are eligible for scheme.",
            ),
            r(
                "admission",
                "admission_category",
                "in",
                ["OPEN", "SEBC"],
                "Candidates are eligible those who have taken an admission under general category and SEBC Category.",
            ),
            r(
                "other",
                "availing_other_scholarship",
                "==",
                False,
                "Applicant should not avail any other scholarship or stipend.",
            ),
            r(
                "mode",
                "course_mode",
                "not_in",
                ["distance", "virtual", "part_time"],
                "Students are not eligible who has taken an admission in Distance Education, virtual learning and part time courses.",
            ),
            r(
                "recognised",
                "institution_recognised",
                "==",
                True,
                "The Courses approved by (Government /University/AICTE,PCI/COA/MCI/NCTE/ etc ) are eligible.",
            ),
            r(
                "gap",
                "gap_years",
                "<",
                2,
                "During course, candidate should not have a gap of 2 years.",
            ),
        ],
        [
            doc("domicile_certificate"),
            doc(
                "income_certificate",
                note="Previous year Annual income certificate issued by Authorized official",
            ),
            doc(
                "cap_allotment_letter",
                False,
                "CAP Related document (only for B.ed, Law, BPed, MPed)",
            ),
            doc("gap_certificate", False, "Gap Related Document (if Gap is there)"),
            doc("family_declaration", note="Family Declaration Certificate about two children"),
            doc("attendance_certificate"),
            doc("marksheet", note="Previous year Mark sheet"),
        ],
        [
            "Courses from GR 07/10/17 (DHE courses) can apply.",
            "Overview: colleges under DHE, Non-Agricultural Universities and Sub-Centers (Excluding Private Universities / Self-financed Private Universities).",
            "Applicant should attempt every semester or annual exam.",
        ],
        ["economically weaker (EBC)", "open category", "SEBC"],
        ["ug", "pg"],
    ),
    # 6 -------------------------------------------------------------------------
    scheme(
        "mh_sjsa_vocational_iti_sc",
        "E9DDFA703C38E51A018CC49F7EDF7669263658A643602B20E9A001B39A682B16",
        "/PDF/81.pdf",
        "Vocational Training Fee reimbursement for the students belonging to Scheduled Caste category Students",
        SJSA,
        "SSC pass and family income up to Rs 2,50,000: as per GOI scholarship. SSC pass and income above "
        "Rs 2,50,000 up to Rs 8,00,000: 100% reimbursement of course fee. SSC fail and income up to "
        "Rs 8,00,000: 100% reimbursement of course fee.",
        [
            r(
                "category",
                "category",
                "==",
                "SC",
                "Student should belong to Scheduled Caste Category (SC Category) and should provide caste certificate.",
            ),
            r(
                "income",
                "annual_family_income",
                "<=",
                800000,
                "Overall Family Income Limit should be Rs.8.00 lacs",
            ),
            r("domicile", "domicile_state", "==", "MH", "Domicile of Maharashtra."),
            r(
                "level",
                "course_level",
                "==",
                "iti",
                "Admission taken through PPP scheme in Government Skill Development Institute or Private Institute and admitted through central Online Admission Process.",
            ),
            r(
                "cap",
                "admission_type",
                "==",
                "cap",
                "Admission taken through PPP scheme in Government Skill Development Institute or Private Institute and admitted through central Online Admission Process.",
            ),
            r(
                "not_mgmt",
                "admission_type",
                "!=",
                "management",
                "No scholarship for Management Quota Admission",
            ),
        ],
        [
            doc("aadhaar"),
            doc("ration_card"),
            doc("marksheet", note="Mark sheet SSC /HSC; previous year mark sheet for renewal"),
            doc("domicile_certificate"),
            doc("income_certificate", note="Income certificate by competent authority"),
            doc("caste_certificate"),
        ],
        [
            "Orphan candidate requires Recommendation Letter.",
            "Candidate should not have taken any benefit for course previously from Government or Private ITI.",
            "Candidate should not have taken any benefit for training program sponsored by State / Central Government / Department / Local Body / Company or Corporation.",
            "Admission taken for DGT, New Delhi or MSCVT approved courses.",
            "Attendance criteria is mandatory.",
        ],
        ["SC", "ITI trainees"],
        ["iti"],
    ),
    # 7 -------------------------------------------------------------------------
    scheme(
        "mh_tdd_goi_post_matric_st",
        "E9DDFA703C38E51A668ED132B54E2162E54C475F826D85C79DA948301E5F7772",
        "/PDF/6.pdf",
        "Post Matric Scholarship Scheme (Government Of India) for Scheduled Tribe students",
        TDD,
        "Maintenance allowance per month by course group (hosteller / day scholar: Group 1 Rs 1200/550, "
        "Group 2 Rs 820/530, Group 3 Rs 570/300, Group 4 Rs 380/230), plus reader, escort, study-tour, "
        "thesis and book allowances where applicable.",
        [
            r("category", "category", "==", "ST", "Applicable for ST only"),
            r(
                "income",
                "annual_family_income",
                "<=",
                250000,
                "If Family Income <= 2,50,000, he will get the scholarship",
            ),
            r("ssc", "passed_ssc", "==", True, "Minimum 10th Pass"),
        ],
        [
            doc("caste_certificate"),
            doc("income_certificate"),
            doc("marksheet", note="Previous year's marksheet"),
            doc(
                "caste_validity_certificate",
                False,
                "Professional Course selected than caste validity certificate mandatory",
            ),
        ],
        [
            "Back to back drop for 2 years he/she will not be allowed to fill form.",
            "If student fails in any year then he is not paid the scholarship for that particular year",
        ],
        ["ST"],
        POST_MATRIC,
        level="centrally_sponsored",
    ),
    # 8 -------------------------------------------------------------------------
    scheme(
        "mh_tdd_freeship_st",
        "E9DDFA703C38E51AE7C10C1B9446574716EB93196C4CB29808753F77C61BEF29",
        "/PDF/7.pdf",
        "Tuition Fee & Exam Fee for Tribal Students (Freeship)",
        TDD,
        "Tuition fee and exam fees as per the approved college fee structure.",
        [
            r("category", "category", "==", "ST", "Applicable for ST only"),
            r(
                "income",
                "annual_family_income",
                ">",
                250000,
                "Family annual income limit is RS. > 2,50,000",
            ),
        ],
        [
            doc("caste_certificate"),
            doc("marksheet", note="Previous year's marksheet"),
            doc("caste_validity_certificate"),
        ],
        [
            "If student fails in any year then he is not paid the scholarship for that particular year"
        ],
        ["ST"],
        POST_MATRIC,
    ),
    # 25 ------------------------------------------------------------------------
    scheme(
        "mh_dte_shahu_fee_ebc",
        "E9DDFA703C38E51A7F4D327BDEB7125DE0BA4AE1C51180C272281017EBEF6F7C",
        "/PDF/24.pdf",
        "Rajarshi Chhatrapati Shahu Maharaj Shikshan Shulkh Shishyavrutti Yojna (EBC) - Technical Education",
        DTE,
        "Income up to 8 lakhs, professional course: male students 50% of tuition fee and 50% of exam fee; "
        "female students 100% of tuition fee and 100% of exam fee. Paid in two instalments to the "
        "Aadhaar-seeded bank account.",
        [
            r(
                "domicile",
                "domicile_state",
                "==",
                "MH",
                "Candidate should be Domicile of Maharashtra State.",
            ),
            r(
                "professional",
                "is_professional_course",
                "==",
                True,
                "Applicant should be ”Bonafide Student of Institute” and admitted for Professional and Technical course (Diploma / Graduation / Post Graduation Degree) as mentioned in GR.",
            ),
            r(
                "level",
                "course_level",
                "in",
                ["diploma", "ug", "pg"],
                "Applicant should be ”Bonafide Student of Institute” and admitted for Professional and Technical course (Diploma / Graduation / Post Graduation Degree) as mentioned in GR.",
            ),
            r(
                "cap",
                "admission_type",
                "==",
                "cap",
                "Candidate should be admitted through Centralized Admission Process (CAP).",
            ),
            r(
                "other",
                "availing_other_scholarship",
                "==",
                False,
                "Applicant should not avail any other scholarship/stipend.",
            ),
            r(
                "children",
                "among_first_two_children",
                "==",
                True,
                "For current Academic Year, Only 2 child from family are allowed for benefit of scheme.",
            ),
            r(
                "income",
                "annual_family_income",
                "<=",
                800000,
                "The Total Annual Income of Family / Guardian should not be more than 8 Lakhs.",
            ),
            r(
                "gap",
                "gap_years",
                "<",
                2,
                "During course duration, candidate should not have a gap of 2 or more than 2 years.",
            ),
        ],
        [
            doc("marksheet", note="Mark sheet of 10th (S.S.C) & Onwards"),
            doc("domicile_certificate"),
            doc("income_certificate", note="Previous Year Family Annual Income certificate"),
            doc(
                "family_declaration",
                note="Undertaking: In current year, not more than 2 beneficiary from family",
            ),
            doc("cap_allotment_letter", note="CAP Related document"),
        ],
        [
            "Applicant should have Nationality of India.",
            "Deemed University and Private university is not applicable.",
            "Minimum 50 % attendance in previous semester (Exception for first semester fresh admitted Student ).",
        ],
        ["economically weaker (EBC/EWS)", "engineering & technical courses"],
        ["diploma", "ug", "pg"],
    ),
    # 26 ------------------------------------------------------------------------
    scheme(
        "mh_dte_panjabrao_hostel",
        "E9DDFA703C38E51A3D30C2CB15631E4E31F4E2AFF5E4258B33E89887D583052E",
        "/PDF/25.pdf",
        "Dr Panjabrao Deshmukh Vastigruh Nirvah Bhatta Yojna (DTE)",
        DTE,
        "Hostel allowance per year (food + residence + subsistence): Rs 60,000 in Mumbai, Mumbai "
        "suburbs, Navi Mumbai, Thane, Pune, Pimpri Chinchwad and Nagpur; Rs 51,000 in other revenue "
        "divisional cities and remaining C class municipal areas; Rs 43,000 in other districts; "
        "Rs 38,000 in talukas.",
        [
            r(
                "domicile",
                "domicile_state",
                "==",
                "MH",
                "Candidate should be Domicile of Maharashtra State.",
            ),
            r(
                "professional",
                "is_professional_course",
                "==",
                True,
                'Applicant should be "Bonafide Student of Institute" and admitted for Professional and Technical courses (Diploma / Graduation / Post Graduation Degree) as mentioned in GR.',
            ),
            r(
                "level",
                "course_level",
                "in",
                ["diploma", "ug", "pg"],
                'Applicant should be "Bonafide Student of Institute" and admitted for Professional and Technical courses (Diploma / Graduation / Post Graduation Degree) as mentioned in GR.',
            ),
            r(
                "cap",
                "admission_type",
                "==",
                "cap",
                "Candidate should be admitted through Centralized Admission Process (CAP).",
            ),
            r(
                "children",
                "among_first_two_children",
                "==",
                True,
                "For current Academic Year, only 2 children from the family are allowed for the benefit of the scheme.",
            ),
            r(
                "income",
                "annual_family_income",
                "<=",
                800000,
                "The Total Annual Income of Family / Guardian should not be more than 8 Lakhs.",
            ),
            r(
                "gap",
                "gap_years",
                "<",
                2,
                "During the course duration, the candidate should not have a gap of 2 or more years.",
            ),
            r(
                "admission",
                "admission_category",
                "in",
                ["OPEN", "SEBC"],
                "Candidates are eligible if they have taken admission under the General category and SEBC Category.",
            ),
            r(
                "hostel",
                "is_hosteller",
                "==",
                True,
                "Hosteller documents (In case of private hostel or Paying Guest, an agreement with the owner will be required).",
            ),
        ],
        [
            doc("marksheet", note="Mark sheet of 10th (S.S.C) & onwards"),
            doc("domicile_certificate"),
            doc(
                "income_certificate",
                note="Register Labor Certificate / Alpabhudharak (Marginal Land Holder) Certificate; otherwise a Family Annual Income Certificate",
            ),
            doc(
                "family_declaration",
                note='Undertaking: "In current year, not more than 2 beneficiaries from the family"',
            ),
            doc("cap_allotment_letter", note="CAP-related document"),
            doc(
                "hostel_certificate",
                note="Hosteller documents (private hostel or PG: agreement with the owner)",
            ),
        ],
        [
            "Overview: for students whose parents are certified by the competent authority as marginal farmers or registered laborers (the page lists the labour / marginal land holder certificate as an alternative to the income certificate).",
            "Applicant should have Nationality of India.",
            "Deemed University and Private university are not applicable.",
            "Minimum 50% attendance in the previous semester (Exception for freshly admitted students in College).",
        ],
        [
            "hostel residents",
            "open category",
            "SEBC",
            "children of marginal farmers / registered labourers",
        ],
        ["diploma", "ug", "pg"],
    ),
    scheme(
        "mh_obc_post_matric",
        "E9DDFA703C38E51AB02E984835E89FEFDB316E301CE6A991F41C5D42B01A7D7E",
        "/PDF/29.pdf",
        "Post Matric Scholarship to OBC Students",
        OBCW,
        "Maintenance allowance per month by course group A-E (hostellers Rs 150-425, day scholars Rs 90-190), "
        "plus tuition fees and exam fees (100% or 50% depending on institution type and course; 100% for "
        "girls per the GR dated 8 July 2024 where stated). Exact rates: see the official page.",
        [
            r(
                "income",
                "annual_family_income",
                "<=",
                250000,
                "The parents/Guardians annual Income should be less than or equal to Rs.2.50 Lac.",
            ),
            r("category", "category", "==", "OBC", "Applicant should be belongs to OBC category."),
            r(
                "domicile",
                "domicile_state",
                "==",
                "MH",
                "Applicants must be residents of Maharashtra.",
            ),
            r(
                "level",
                "course_level",
                "in",
                POST_MATRIC,
                "Applicants must be pursuing the education course approved by the government from class Post-Matric.",
            ),
            {
                "id": "cap_if_professional",
                "any": [
                    r(
                        "not_prof",
                        "is_professional_course",
                        "==",
                        False,
                        "Applicant should be come through CAP round for only professional courses.",
                    ),
                    r(
                        "cap",
                        "admission_type",
                        "==",
                        "cap",
                        "Applicant should be come through CAP round for only professional courses.",
                    ),
                ],
            },
            r(
                "other",
                "availing_other_scholarship",
                "==",
                False,
                "No scholarship will be paid to the Applicants under this scheme from the date he /she accepts another Scholarship / stipend.",
            ),
        ],
        [
            doc(
                "caste_certificate",
                note="Issued by Govt. of Maharashtra; considered as proof of residence",
            ),
            doc(
                "income_certificate",
                note="Income certificate / Income Declaration issued by competent authority",
            ),
            doc(
                "caste_validity_certificate",
                False,
                "Mandatory for Professional Degree courses, Professional Post Graduate",
            ),
            doc("marksheet", note="HSC or SSC marksheet or last examination marksheet"),
            doc("gap_certificate", False, "In case of gap it is mandatory"),
            doc(
                "father_death_certificate",
                False,
                "If applicable father/Guardians death certificate",
            ),
            doc("ration_card", note="To identify number of children in family"),
            doc("school_leaving_certificate", note="Leaving Certificate"),
            doc(
                "family_declaration",
                note="Declaration of parents/guardians about number of children beneficiaries",
            ),
        ],
        [
            "Only two children (i)any number of girls applicants allowed. ii) boys applicants maximum 2 of the same parents will be eligible for the Scholarship.",
            "75 % attendance is mandatory for current year.",
            "If Applicant fails in particular year then he will get the Tuition Fees, Exam Fees and Maintenance allowance of that particular academic year but he/she will not get the benefit until he/she gets promoted to next higher class.",
            "Applicant will be eligible for scholarship if he / she changes the course Non – Professional to Professional but he will not be eligible if he / she changes the course from Professional to Non – Professional.",
        ],
        ["OBC"],
        POST_MATRIC,
    ),
    scheme(
        "mh_vjnt_post_matric",
        "E9DDFA703C38E51AFD83FFC8C5199983E26D3BE9645241F26E1947ED73B2823D",
        "/PDF/29.pdf",
        "Post Matric Scholarship to VJNT Students",
        OBCW,
        "Maintenance allowance per month by course group A-E (hostellers Rs 150-425, day scholars Rs 90-190), "
        "plus tuition fees and exam fees (100% or 50% depending on institution type and course; 100% for "
        "girls per the GR dated 8 July 2024 where stated). Exact rates: see the official page.",
        [
            r(
                "income",
                "annual_family_income",
                "<=",
                250000,
                "The parents/Guardians annual Income should be less than or equal to Rs.2.50 Lac.",
            ),
            r(
                "category",
                "category",
                "==",
                "VJNT",
                "Applicant should be belongs to VJNT category.",
            ),
            r(
                "domicile",
                "domicile_state",
                "==",
                "MH",
                "Applicants must be residents of Maharashtra.",
            ),
            r(
                "level",
                "course_level",
                "in",
                POST_MATRIC,
                "Applicants must be pursuing the education course approved by the government from class Post-Matric.",
            ),
            {
                "id": "cap_if_professional",
                "any": [
                    r(
                        "not_prof",
                        "is_professional_course",
                        "==",
                        False,
                        "Applicant should be come through CAP round for only professional courses.",
                    ),
                    r(
                        "cap",
                        "admission_type",
                        "==",
                        "cap",
                        "Applicant should be come through CAP round for only professional courses.",
                    ),
                ],
            },
            r(
                "other",
                "availing_other_scholarship",
                "==",
                False,
                "No scholarship will be paid to the Applicants under this scheme from the date he /she accepts another Scholarship / stipend.",
            ),
        ],
        [
            doc(
                "caste_certificate",
                note="Issued by Govt. of Maharashtra; considered as proof of residence",
            ),
            doc(
                "income_certificate",
                note="Income certificate / Income Declaration issued by competent authority",
            ),
            doc(
                "caste_validity_certificate",
                False,
                "Mandatory for Professional Degree courses, Professional Post Graduate",
            ),
            doc("marksheet", note="HSC or SSC marksheet or last examination marksheet"),
            doc("gap_certificate", False, "In case of gap it is mandatory"),
            doc(
                "father_death_certificate",
                False,
                "If applicable father/Guardians death certificate",
            ),
            doc("ration_card", note="To identify number of children in family"),
            doc("school_leaving_certificate", note="Leaving Certificate"),
            doc(
                "family_declaration",
                note="Declaration of parents/guardians about number of children beneficiaries",
            ),
        ],
        [
            "Only two children (i)any number of girls applicants allowed. ii) boys applicants maximum 2 of the same parents will be eligible for the Scholarship.",
            "75 % attendance is mandatory for current year.",
            "If Applicant fails in particular year then he will get the Tuition Fees, Exam Fees and Maintenance allowance of that particular academic year but he/she will not get the benefit until he/she gets promoted to next higher class.",
            "Applicant will be eligible for scholarship if he / she changes the course Non – Professional to Professional but he will not be eligible if he / she changes the course from Professional to Non – Professional.",
        ],
        ["VJNT"],
        POST_MATRIC,
    ),
    scheme(
        "mh_obc_fee_freeship",
        "E9DDFA703C38E51A19A7691F3B40AD4EE0F3DDA5DE324AC54819922BB3D36B63",
        "/PDF/30.pdf",
        "Tuition Fees and Examination Fees to OBC Students",
        OBCW,
        "Tuition fees and exam fees: 100% in government/aided institutions (professional courses) and for "
        "girls per the GR dated 8 July 2024; 50% in non-government/unaided institutions (professional "
        "courses). Deemed-university admissions get no benefit.",
        [
            r("category", "category", "==", "OBC", "Applicant should be belongs to OBC category."),
            r(
                "domicile",
                "domicile_state",
                "==",
                "MH",
                "Applicants must be residents of Maharashtra.",
            ),
            r(
                "level",
                "course_level",
                "in",
                POST_MATRIC,
                "Applicant must be taking post matric education.",
            ),
            {
                "id": "cap_if_professional",
                "any": [
                    r(
                        "not_prof",
                        "is_professional_course",
                        "==",
                        False,
                        "For professional courses Applicant should admitted through CAP round is must.",
                    ),
                    r(
                        "cap",
                        "admission_type",
                        "==",
                        "cap",
                        "For professional courses Applicant should admitted through CAP round is must.",
                    ),
                ],
            },
        ],
        [
            doc("caste_certificate"),
            doc("income_certificate", note="Income certificate / Non creamy layer certificate"),
            doc("marksheet", note="HSC or SSC marksheet or last examination marksheet"),
            doc("gap_certificate", False, "In case of gap it is mandatory"),
            doc(
                "family_declaration",
                note="Declaration of parents/guardians about number of children beneficiaries",
            ),
            doc("father_death_certificate", False, "If applicable father death certificate"),
            doc("cap_allotment_letter", False, "CAP Allotment Letter (For Professional Courses)"),
            doc(
                "caste_validity_certificate",
                False,
                "For Professional Courses As Per GR Dated 31st July 2008",
            ),
            doc("school_leaving_certificate", note="Leaving Certificate"),
            doc("ration_card", note="To identify number of children in family"),
        ],
        [
            "The page states no income limit in its eligibility list; it asks for an Income certificate / Non creamy layer certificate.",
            "Applicant must be taken admission in government government aided / Private Non-Aided / Privatepermanently non aided courses.",
            "Also those applicants are taken admission in Deemed University for professional courses won’t get benefit of scholarship / freeship.",
            "If an applicant pursuing professional course admitted in private un aided/permanently un aided institute for year 2015-16 onwards fails in the examination two or more times in particular academic course duration then he / she not eligible for the freeship.",
            "Applicant cannot take freeship for more than 2 professional courses.",
        ],
        ["OBC"],
        POST_MATRIC,
    ),
    scheme(
        "mh_dmer_shahu_fee",
        "E9DDFA703C38E51A85D4A975C5D5142BC657258E23D57FBDAD7167545F0B41EF",
        "/PDF/33.pdf",
        "Rajarshri Chhatrapati Shahu Maharaj Fee Reimbursement Scheme (DMER)",
        DMER,
        "50% fee reimbursement (tuition fee + exam fee).",
        [
            r(
                "stream",
                "course_stream",
                "in",
                ["medical", "dental", "nursing"],
                "Eligible Courses: MBBS, BDS, BAMS, BHMS, BPTH ,BOTH,B.SC Nursing, BUMS, BP & O, BASLP in government aided/Corporation/Private un-aided colleges.",
            ),
            r(
                "level",
                "course_level",
                "==",
                "ug",
                "Eligible Courses: MBBS, BDS, BAMS, BHMS, BPTH ,BOTH,B.SC Nursing, BUMS, BP & O, BASLP in government aided/Corporation/Private un-aided colleges.",
            ),
            r(
                "income",
                "annual_family_income",
                "<",
                800000,
                "For MBBS/BDS and other courses candidates who's Family's annual income < Rs.8,00,000.",
            ),
            r(
                "admission",
                "admission_category",
                "in",
                ["OPEN", "SEBC"],
                "Candidates are eligible those who have taken an admission under General category and SEBC Category",
            ),
        ],
        [
            doc("domicile_certificate"),
            doc(
                "marksheet", note="New applicants: HSC and SSC marksheet; previous year's marksheet"
            ),
            doc("income_certificate", note="Income certificate of Parents"),
            doc("affidavit", note="Affidavit"),
            doc("aadhaar"),
            doc("pan_card", note="Father's PAN card (student's and mother's PAN optional)"),
        ],
        [
            "Only these courses: MBBS, BDS, BAMS, BHMS, BPTH, BOTH, B.Sc Nursing, BUMS, BP & O, BASLP (the profile's course stream is broader than this list)."
        ],
        ["economically weaker (EBC)", "open category", "SEBC", "medical & health sciences"],
        ["ug"],
    ),
    scheme(
        "mh_dmer_girls_full_fee",
        "E9DDFA703C38E51A8813422C6527A70BC8F386DEBD6292C54D5D3E063C32F598",
        "/PDF/90.pdf",
        "Reimbursement of tuition fee and examination fee for girls under Rajarshri Chhatrapati Shahu Maharaj Tuition Fee Scholarship Scheme (100% Tuition Fee + Exam Fee)",
        DMER,
        "100% fee reimbursement (Tuition fee + Exam fee).",
        [
            r(
                "girls",
                "gender",
                "==",
                "female",
                "Reimbursement of tuition fee and examination fee for girls under Rajarshri Chhatrapati Shahu Maharaj Tuition Fee Scholarship Scheme (100% Tuition Fee + Exam Fee)",
            ),
            r(
                "stream",
                "course_stream",
                "in",
                ["medical", "dental", "nursing"],
                "Eligible Courses: MBBS, BDS, BAMS, BHMS, BPTH ,BOTH,B.SC Nursing, BUMS, BP & O, BASLP in government aided/Corporation/Private un-aided colleges.",
            ),
            r(
                "level",
                "course_level",
                "==",
                "ug",
                "Eligible Courses: MBBS, BDS, BAMS, BHMS, BPTH ,BOTH,B.SC Nursing, BUMS, BP & O, BASLP in government aided/Corporation/Private un-aided colleges.",
            ),
            r(
                "income",
                "annual_family_income",
                "<",
                800000,
                "For MBBS/BDS and other courses candidates who's Family's annual income < Rs.8,00,000.",
            ),
            r(
                "admission",
                "admission_category",
                "in",
                ["OPEN", "SEBC"],
                "Candidates are eligible those who have taken an admission under General category and SEBC Category",
            ),
        ],
        [
            doc("domicile_certificate"),
            doc(
                "marksheet", note="New applicants: HSC and SSC marksheet; previous year's marksheet"
            ),
            doc("income_certificate", note="Income certificate of Parents"),
            doc("affidavit", note="Affidavit"),
            doc("aadhaar"),
            doc("pan_card", note="Father's PAN card (student's and mother's PAN optional)"),
        ],
        [
            "Only these courses: MBBS, BDS, BAMS, BHMS, BPTH, BOTH, B.Sc Nursing, BUMS, BP & O, BASLP (the profile's course stream is broader than this list)."
        ],
        [
            "economically weaker (EBC)",
            "open category",
            "SEBC",
            "medical & health sciences",
            "girls",
        ],
        ["ug"],
    ),
    scheme(
        "mh_minority_professional_dte",
        "E9DDFA703C38E51A2C489D8FEE1DE79D3D179EC97AB141825125A9561892EF10",
        "/PDF/26.pdf",
        "Scholarship for students of minority communities pursuing Higher and Professional courses (DTE)",
        MINORITY,
        "Technical courses (Part-I of GR): maximum Rs. 50,000 per annum or actual tuition fees and exam "
        "fee, whichever is less (from AY 2022-23).",
        [
            r(
                "minority",
                "minority_community",
                "in",
                ["muslim", "buddhist", "christian", "sikh", "parsi", "jain", "jewish"],
                "The objective of the Scheme is to provide financial assistance to the meritorious students belonging to Minority Communities ( Muslim , Buddhist, Christian , Sikh , Parsi , Jain & Jews Community ) to enable them to pursue Professional and Technical Courses.",
            ),
            r(
                "domicile",
                "domicile_state",
                "==",
                "MH",
                "Candidate should be Domicile of Maharashtra State.",
            ),
            r(
                "ssc",
                "passed_ssc",
                "==",
                True,
                "Candidates should have pass SSC from Maharashtra State.",
            ),
            r(
                "professional",
                "is_professional_course",
                "==",
                True,
                "Applicant should be ”Bonafide Student of Institute” and admitted for Professional and Technical course (Diploma / Graduation / Post Graduation Degree) as mentioned in GR",
            ),
            r(
                "level",
                "course_level",
                "in",
                ["diploma", "ug", "pg"],
                "Applicant should be ”Bonafide Student of Institute” and admitted for Professional and Technical course (Diploma / Graduation / Post Graduation Degree) as mentioned in GR",
            ),
            r(
                "admission",
                "admission_type",
                "in",
                ["cap", "institute_level"],
                "Candidate should be admitted through Centralized Admission Process (CAP) / Institute Level.",
            ),
            r(
                "other",
                "availing_other_scholarship",
                "==",
                False,
                "Applicant should not avail any other scholarship/stipend.",
            ),
            r(
                "income",
                "annual_family_income",
                "<=",
                800000,
                "The Total Annual Income of Family / Guardian should not be more than 8 Lakhs.",
            ),
        ],
        [
            doc("marksheet", note="Educational Certificate - S.S.C.(10th) & onwards"),
            doc(
                "affidavit",
                note="Income and Minority declaration - affidavit on non-judicial stamp paper, or income certificate from employer, or self declaration; school leaving certificate can be proof of minority",
            ),
            doc(
                "domicile_certificate",
                note="Proof of permanent residence: Domicile Certificate / Election Card etc.",
            ),
        ],
        [
            "Applicant should have Nationality of India.",
            "The SSC must be passed from Maharashtra State (the profile does not record the board's state).",
        ],
        ["minority communities", "engineering & technical courses"],
        ["diploma", "ug", "pg"],
    ),
    scheme(
        "mh_sbc_post_matric",
        "E9DDFA703C38E51ABD801C85A5E1070827B2230746448BA9CCB9B577565F338F",
        "/PDF/29.pdf",
        "Post Matric Scholarship to SBC Students",
        OBCW,
        "Maintenance allowance per month by course group A-E (hostellers Rs 150-425, day scholars Rs 90-190), "
        "plus tuition fees and exam fees (100% or 50% depending on institution type and course; 100% for "
        "girls per the GR dated 8 July 2024 where stated). Exact rates: see the official page.",
        [
            r(
                "income",
                "annual_family_income",
                "<=",
                250000,
                "The parents/Guardians annual Income should be less than or equal to Rs.2.50 Lac.",
            ),
            r("category", "category", "==", "SBC", "Applicants must be belongs to SBC category."),
            r(
                "domicile",
                "domicile_state",
                "==",
                "MH",
                "Applicants should be residents of Maharashtra.",
            ),
            r(
                "level",
                "course_level",
                "in",
                POST_MATRIC,
                "Applicants must be pursuing the education course approved by the government from class Post-Matric.",
            ),
            {
                "id": "cap_if_professional",
                "any": [
                    r(
                        "not_prof",
                        "is_professional_course",
                        "==",
                        False,
                        "Applicant should be come through CAP round for only professional courses.",
                    ),
                    r(
                        "cap",
                        "admission_type",
                        "==",
                        "cap",
                        "Applicant should be come through CAP round for only professional courses.",
                    ),
                ],
            },
            r(
                "other",
                "availing_other_scholarship",
                "==",
                False,
                "No scholarship will be paid to the Applicants under this scheme from the date he /she accepts another Scholarship / stipend.",
            ),
        ],
        [
            doc(
                "caste_certificate",
                note="Issued by Govt. of Maharashtra; considered as proof of residence",
            ),
            doc(
                "income_certificate",
                note="Income certificate / Income Declaration issued by competent authority",
            ),
            doc(
                "caste_validity_certificate",
                False,
                "Mandatory for Professional Degree courses, Professional Post Graduate",
            ),
            doc("marksheet", note="HSC or SSC marksheet or last examination marksheet"),
            doc("gap_certificate", False, "In case of gap it is mandatory"),
            doc(
                "father_death_certificate",
                False,
                "If applicable father/Guardians death certificate",
            ),
            doc("ration_card", note="To identify number of children in family"),
            doc("school_leaving_certificate", note="Leaving Certificate"),
            doc(
                "family_declaration",
                note="Declaration of parents/guardians about number of children beneficiaries",
            ),
        ],
        [
            "Only two children (i)any number of girls applicants allowed. ii) boys applicants maximum 2 of the same parent will be eligible for the Scholarship.",
            "75 % attendance is mandatory for current year.",
            "If Applicant fails in particular year then he will get the Tuition Fees, Exam Fees and Maintenance allowance of that particular academic year but he/she will not get the benefit until he/she gets promoted to next higher class.",
            "Applicant will be eligible for scholarship if he / she changes the course Non – Professional to Professional but he will not be eligible if he / she changes the course from Professional to Non – Professional.",
        ],
        ["SBC"],
        POST_MATRIC,
    ),
    scheme(
        "mh_iti_stipend_govt",
        "E9DDFA703C38E51A8D6E1E4E8866EE600571B0A841AF768C93C24C5AEB049B3D",
        "/PDF/89.pdf",
        "Stipend of Rs. 500 per month for trainees in Craftsman Training Scheme in Govt ITI",
        "Skill Development, Employment and Entrepreneurship Department",
        "Stipend of Rs 500 per month, paid in two instalments (from the 2023-2024 session).",
        [
            r(
                "domicile",
                "domicile_state",
                "==",
                "MH",
                "The trainee should be domicile in Maharashtra.",
            ),
            r(
                "income",
                "annual_family_income",
                "<=",
                800000,
                "The annual income should not exceed Rs. 8 lac. Future amendments made by the Government of Maharashtra (GoM) for non-creamy layer criteria will be applicable.",
            ),
            r(
                "level",
                "course_level",
                "==",
                "iti",
                "Training under the Craftsmen Training Scheme is provided in 419 GITI and 575 PITI in Maharashtra.",
            ),
            r(
                "govt_iti",
                "institution_type",
                "==",
                "government",
                "Trainees in PITI are ineligible for this scheme.",
            ),
        ],
        [
            doc("income_certificate"),
            doc("marksheet", note="Mark sheet (as per course criteria)"),
            doc("aadhaar"),
            doc("domicile_certificate"),
            doc("non_creamy_layer_certificate"),
            doc("caste_certificate"),
        ],
        [
            "Only two siblings within a family are eligible for this benefit.",
            "Maintaining an average of 80% attendance is mandatory.",
            "For trainees enrolled in a 2-year duration trade, passing the first year is necessary.",
            "Having an Aadhar-seeded savings bank account in a nationalized bank is mandatory.",
        ],
        ["ITI trainees", "all categories"],
        ["iti"],
    ),
    scheme(
        "mh_obc_girls_post_matric_professional",
        "E9DDFA703C38E51A20E2AADEC5FCAFCAA9EF15C9E7BE6DA49EFF8397D1CB5063",
        "/PDF/91.pdf",
        "Post Matric Scholarship to the Girls Belonging to Other Backward Classes taking admission in Professional Courses",
        "OBC, SEBC, VJNT & SBC Welfare Department",
        "Maintenance allowance per month by course group A-E (hostellers Rs 150-425, day scholars Rs 90-190) "
        "and full reimbursement of tuition fees and exam fees in professional courses (100% per the GR "
        "dated 8 July 2024).",
        [
            r(
                "gender",
                "gender",
                "==",
                "female",
                "Scholarship benefits include Tuition Fees, Examination Fees, and Maintenance Allowance for eligible OBC girl students.",
            ),
            r(
                "income",
                "annual_family_income",
                "<=",
                250000,
                "The annual family income should be less than or equal to RS.2.5 lakh.",
            ),
            r("category", "category", "==", "OBC", "Applicant must belong to the OBC category."),
            r(
                "domicile",
                "domicile_state",
                "==",
                "MH",
                "Applicant must be a resident of Maharashtra.",
            ),
            r(
                "professional",
                "is_professional_course",
                "==",
                True,
                "Applicant must be pursuing a professional course approved by the government.",
            ),
            r(
                "cap",
                "admission_type",
                "==",
                "cap",
                "Admission must be taken through the Centralized Admission Process (CAP) for professional courses.",
            ),
            r(
                "other",
                "availing_other_scholarship",
                "==",
                False,
                "If the applicant accepts another scholarship or stipend, she will be ineligible under this scheme from that date.",
            ),
        ],
        [
            doc(
                "caste_certificate",
                note="Issued by a competent authority (Govt. of Maharashtra); also residence proof",
            ),
            doc(
                "income_certificate",
                note="Income Certificate / Declaration issued by a competent authority",
            ),
            doc(
                "caste_validity_certificate",
                note="Mandatory for Professional Degree and Postgraduate courses",
            ),
            doc("marksheet", note="HSC/SSC or last examination marksheet"),
            doc("gap_certificate", False, "Mandatory only in case of academic gap"),
            doc(
                "father_death_certificate",
                False,
                "Father's/Guardian's Death Certificate, if applicable",
            ),
            doc("ration_card", note="To determine the number of children in the family"),
            doc("school_leaving_certificate", note="Leaving Certificate"),
            doc(
                "family_declaration",
                note="Parent/Guardian declaration stating the number of children availing the scholarship",
            ),
        ],
        [
            "Minimum 75% attendance is mandatory for the current academic year.",
            "If the applicant fails in any academic year, she will receive benefits only for that year, but not for the subsequent year until she is promoted to the next class.",
        ],
        ["OBC", "girls", "professional courses"],
        ["diploma", "ug", "pg"],
    ),
]

# ---------------------------------------------------------------- batch 2 (read 2026-12-06)
DOA = "Directorate of Art"
MCAER = "Maharashtra Council of Agriculture Education and Research (MCAER)"
OBCW2 = "OBC, SEBC, VJNT & SBC Welfare Department"
CAP_RULE = "For professional courses Applicant should admitted through CAP round is must."


def _fee_freeship(sid: str, key: str, name: str, category: str, quote: str) -> dict[str, Any]:
    """VJNT / SBC tuition and exam fee schemes: the two pages list the same conditions."""
    return scheme(
        sid,
        key,
        "/PDF/30.pdf",
        name,
        OBCW,
        "Tuition fees and exam fees reimbursed; 100% for professional courses admitted through CAP in "
        "Govt., Govt. approved private, non-aided and permanently non granted colleges (GR dated "
        "12/3/2007). Deemed-university admissions get no benefit.",
        [
            r("category", "category", "==", category, quote),
            r(
                "domicile",
                "domicile_state",
                "==",
                "MH",
                "Applicants must be residents of Maharashtra.",
            ),
            r(
                "level",
                "course_level",
                "in",
                POST_MATRIC,
                "Applicant must be taking post matric education.",
            ),
            {
                "id": "cap_if_professional",
                "any": [
                    r("not_prof", "is_professional_course", "==", False, CAP_RULE),
                    r("cap", "admission_type", "==", "cap", CAP_RULE),
                ],
            },
        ],
        [
            doc("caste_certificate"),
            doc("income_certificate", note="Income certificate / Non Creamy layer Certificate"),
            doc("marksheet", note="HSC or SSC marksheet or last examination marksheet"),
            doc("gap_certificate", False, "In case of gap it is mandatory"),
            doc(
                "family_declaration",
                note="Declaration certificate of parents/guardians about number of children beneficiaries",
            ),
            doc("father_death_certificate", False, "If applicable father death certificate"),
            doc("cap_allotment_letter", False, "CAP Allotment Letter (For Professional Courses)"),
            doc(
                "caste_validity_certificate",
                False,
                "For Professional Courses As Per GR Dated 31st July 2008",
            ),
            doc("school_leaving_certificate", note="Leaving Certificate"),
            doc("ration_card", note="Ration card for identify number of children's in family"),
        ],
        [
            "The page states no income limit in its eligibility list; it asks for an Income certificate / Non Creamy layer Certificate.",
            "Applicants must be pursuing the education course approved by the government for Post Matric courses.",
            "Also those applicants are taken admission in Deemed University for professional courses won’t get benefit of scholarship / freeship.",
            "If an applicant pursuing professional course admitted for year 2015-16 onwards fails in the examination two or more times in particular academic course duration then he / she not eligible for the freeship.",
            "Applicant cannot take freeship for more than 2 professional courses.",
        ],
        [category],
        POST_MATRIC,
    )


def _ebc(
    sid: str,
    key: str,
    name: str,
    department: str,
    extra: list[dict[str, Any]],
    docs: list[dict[str, Any]],
    unmapped: list[str],
    levels: list[str],
    income_quote: str,
    gr_pdf: str = "/PDF/24.pdf",
) -> dict[str, Any]:
    return scheme(
        sid,
        key,
        gr_pdf,
        name,
        department,
        "Tuition fee and exam fee reimbursement for economically weaker students (share depends on "
        "income band, gender, course type and institution type; see the official page).",
        [r("income", "annual_family_income", "<=", 800000, income_quote), *extra],
        docs,
        unmapped,
        ["EBC", "open category", "SEBC"],
        levels,
    )


SCHEMES += [
    _fee_freeship(
        "mh_vjnt_fee_freeship",
        "E9DDFA703C38E51AAC3D52BF09BB773555F3C82D946AC992C39B99CA73982F62",
        "Tuition Fees and Examination Fees to VJNT Students",
        "VJNT",
        "Applicant should be belongs to VJNT category.",
    ),
    _fee_freeship(
        "mh_sbc_fee_freeship",
        "E9DDFA703C38E51A1D7F9196D9D63BED796B8715593324631CD0734AB93952ED",
        "Tuition Fees and Examination Fees to SBC Students",
        "SBC",
        "Applicant should be belongs to SBC Category.",
    ),
    scheme(
        "mh_obc_girls_fee_professional",
        "E9DDFA703C38E51A861D18FEEFAC4F5F6568CABC51F37B2D8E783259DE953673",
        "/PDF/92.pdf",
        "Payment of Tuition Fees and Examination Fees to OBC Girls Pursuing Professional Courses",
        OBCW2,
        "As per the GR dated 8th July 2024, 100% Tuition and Examination Fees reimbursed to girl "
        "applicants in government/aided/non-government/unaided institutions offering professional "
        "courses.",
        [
            r(
                "gender",
                "gender",
                "==",
                "female",
                "Reimbursement of all compulsory fees, such as Tuition Fees and Examination Fees, to eligible OBC girls.",
            ),
            r(
                "category",
                "category",
                "==",
                "OBC",
                "The applicant must belong to the OBC category.",
            ),
            r(
                "professional",
                "is_professional_course",
                "==",
                True,
                "The applicant must be enrolled in a professional education course.",
            ),
            r(
                "domicile",
                "domicile_state",
                "==",
                "MH",
                "The applicant must be a resident of Maharashtra.",
            ),
            r(
                "cap",
                "admission_type",
                "==",
                "cap",
                "For professional courses, admission through the CAP round is mandatory.",
            ),
        ],
        [
            doc("caste_certificate"),
            doc("income_certificate", note="Income Certificate / Non-Creamy Layer Certificate"),
            doc("marksheet", note="HSC or SSC Marksheet or the last examination marksheet"),
            doc("gap_certificate", False, "Required in case of an education gap"),
            doc(
                "family_declaration",
                note="Declaration by Parents/Guardians regarding the number of beneficiary children",
            ),
            doc("cap_allotment_letter", note="For professional course admissions"),
            doc(
                "caste_validity_certificate",
                False,
                "As per GR dated 31st July 2008 (specific professional courses)",
            ),
            doc("school_leaving_certificate", note="Leaving Certificate"),
            doc("ration_card", note="To identify the number of children in the family"),
        ],
        [
            "The professional course must be approved by the government.",
            "Admission must be taken in Government/Government Aided/Private Non-Aided/Permanently Non-Aided institutions.",
            "If the applicant fails in a particular academic year, she will receive the benefit for that year, but will not be eligible again until she is promoted to the next academic year.",
            "If the applicant changes the course from professional to non-professional, she will become ineligible for the scheme.",
        ],
        ["OBC", "girls", "professional courses"],
        ["diploma", "ug", "pg"],
    ),
    scheme(
        "mh_dhe_ex_servicemen_concession",
        "E9DDFA703C38E51A7909EC2FB46546FC0ADC6852AEB8D3556C79D437D47E3A55",
        "/PDF/15.pdf",
        "Education Concession to the Children of Ex-Servicemen",
        DHE,
        "Admission fee, semester fee, library fee and laboratory fee: 100% each.",
        [
            r(
                "ex_serviceman",
                "parent_ex_serviceman",
                "==",
                True,
                "Students should be Son/Daughter/Wife/Widow of an EX-SERVICEMAN",
            ),
            r(
                "institution",
                "institution_type",
                "in",
                ["government", "aided"],
                "Only government and aided college.",
            ),
            r(
                "in_mh",
                "institution_in_maharashtra",
                "==",
                True,
                "Maharashtrian Students studying Out of Maharashtra cannot apply for this scheme.",
            ),
        ],
        [
            doc(
                "ex_serviceman_certificate",
                note="Eligiblity Certificate issued by collector and President of DSSA board.",
            ),
            doc("fee_receipt", note="Admission receipt"),
            doc("domicile_certificate"),
        ],
        [
            "The wife or widow of an ex-serviceman can also apply; this app only asks whether a parent is an ex-serviceman, so a wife/widow applicant must check the official page.",
        ],
        ["children of ex-servicemen"],
        ["ug", "pg"],
    ),
    scheme(
        "mh_dhe_freedom_fighter_concession",
        "E9DDFA703C38E51A0C88CA9F14E2BAB30E38CD07F22F76EE9DCCA97D78964A4C",
        "/PDF/22.pdf",
        "Education Concession to the Children of Freedom Fighters",
        DHE,
        "Scholarship for degree/PG Rs 50 per month and for Engineering students Rs 60 per month; books "
        "allowance for degree/PG Rs 200 per annum and for Engineering students Rs 400 per annum (as "
        "stated on the official page, GR dated 13.09.1994).",
        [
            r(
                "freedom_fighter",
                "parent_freedom_fighter",
                "==",
                True,
                "Students should be Son/Daughter/Wife/Widow of freedom fighter",
            ),
            r("domicile", "domicile_state", "==", "MH", "Domicile of Maharashtra."),
            r(
                "in_mh",
                "institution_in_maharashtra",
                "==",
                True,
                "Maharashtrian Students studying Out of Maharashtra cannot apply for this scheme",
            ),
            r(
                "level",
                "course_level",
                "in",
                ["ug", "pg"],
                "Scholarship:- for degree/Pg- Rs 50 per month and for Engineering students, rs 60 per month",
            ),
        ],
        [
            doc("freedom_fighter_certificate", note="Freedom fighter Certificate."),
            doc("fee_receipt", note="Current year fee receipt"),
            doc("domicile_certificate"),
            doc("bonafide_certificate"),
        ],
        [
            "The wife or widow of a freedom fighter can also apply; this app only asks whether a parent is a freedom fighter, so a wife/widow applicant must check the official page.",
            "Beneficiary Category: All categories can apply Benefit only after 12th courses.",
        ],
        ["children of freedom fighters"],
        ["ug", "pg"],
    ),
    scheme(
        "mh_dmer_open_sebc_ews_affected",
        "E9DDFA703C38E51A4B35AA6BF0E14F175519B3FFB55DBFB0420845CFD04D6FA5",
        "/PDF/85.pdf",
        "Education Fee reimbursement for open category students affected due to SEBC and EWS reservation in medical and Dental colleges",
        DMER,
        "Benefit Amount = Institute FRA approved fee (Private) – Government Institute approved fee.",
        [
            r("category", "category", "==", "OPEN", "Applicant should belong to Open category."),
            r(
                "cap",
                "admission_type",
                "==",
                "cap",
                "Applicant should have taken admission through CAP.",
            ),
            r(
                "domicile",
                "domicile_state",
                "==",
                "MH",
                "Applicant should be domicile of Maharashtra.",
            ),
            r(
                "gap",
                "gap_years",
                "<",
                2,
                "Applicant should not have gap of 2 or more than 2 year in course duration.",
            ),
            r(
                "stream",
                "course_stream",
                "in",
                ["medical", "dental"],
                "Eligible Courses: MBBS, BDS, Post Graduate Medical (MD/MS) in Private un-aided colleges.",
            ),
            r(
                "level",
                "course_level",
                "in",
                ["ug", "pg"],
                "Eligible Courses: MBBS, BDS, Post Graduate Medical (MD/MS) in Private un-aided colleges.",
            ),
            r(
                "institution",
                "institution_type",
                "in",
                ["unaided", "private"],
                "Eligible Courses: MBBS, BDS, Post Graduate Medical (MD/MS) in Private un-aided colleges.",
            ),
        ],
        [
            doc("domicile_certificate"),
            doc(
                "marksheet", note="New applicants: HSC and SSC marksheet; previous year's marksheet"
            ),
            doc("aadhaar"),
            doc("pan_card", note="Father's PAN card (student's and mother's PAN optional)"),
        ],
        [
            "No Income criteria check for this scheme.",
            "Total 112 applicants are going to take benefit of this scheme.",
            "Deemed university students are not applicable for this scheme.",
            "Failure in academic year, misconduct, not fulfilling attendance criteria if found then candidate will not be eligible.",
        ],
        ["open category"],
        ["ug", "pg"],
    ),
    scheme(
        "mh_dmer_panjabrao_hostel",
        "E9DDFA703C38E51A154AF155ACB2A8B2FDDAB7A49A24E2B13EFE22C60B340852",
        "/PDF/34.pdf",
        "Dr. Panjabrao Deshmukh Hostel Maintenance Allowance (DMER)",
        DMER,
        "Hostel maintenance allowance: Rs.3000 per year in Mumbai, Pune, Nagpur, Aurangabad and Rs.2000 "
        "elsewhere; Rs.30,000 / Rs.20,000 per year for children of Alpabhudharak shetkari / registered "
        "labourers (for 10 months in an academic year).",
        [
            r(
                "income",
                "annual_family_income",
                "<=",
                800000,
                "Family's Annual income is less than equal to Rs.8,00,000 .",
            ),
            r(
                "stream",
                "course_stream",
                "in",
                ["medical", "dental", "nursing"],
                "For Students who had taken admission for MBBS,BDS,BAMS,BHMS,BPTH,BOTH,B.SC Nursing ,BUMS, BP & O, BASLP in government aided/Corporation/Private un-aided colleges.",
            ),
            r(
                "level",
                "course_level",
                "==",
                "ug",
                "For Students who had taken admission for MBBS,BDS,BAMS,BHMS,BPTH,BOTH,B.SC Nursing ,BUMS, BP & O, BASLP in government aided/Corporation/Private un-aided colleges.",
            ),
            r(
                "admission",
                "admission_type",
                "not_in",
                ["management", "institute_level"],
                "Not applicable for students pursuing admission through management quota/Institute level.",
            ),
            r(
                "admission_category",
                "admission_category",
                "in",
                ["OPEN", "SEBC"],
                "Candidates are eligible those who have taken an admission under General category and SEBC Category",
            ),
            r(
                "hostel",
                "is_hosteller",
                "==",
                True,
                "Students who have taken hostel admission in Mumbai ,Pune ,Aurangabad ,Nagpur or other locations in Maharashtra.",
            ),
        ],
        [
            doc("domicile_certificate"),
            doc(
                "marksheet", note="New applicants: HSC and SSC marksheet; previous year's marksheet"
            ),
            doc("income_certificate", note="Income certificate of Parents"),
            doc("affidavit"),
            doc("aadhaar"),
            doc("pan_card", note="Father's PAN card (student's and mother's PAN optional)"),
        ],
        [
            "For students whose parents are Alpabhudharak Shetkari/registered labourers (higher allowance): proof letter approved from tahsildar.",
            "Students who have taken hostel admission in Mumbai ,Pune ,Aurangabad ,Nagpur or other locations in Maharashtra.",
        ],
        ["open category", "SEBC", "hostel students"],
        ["ug"],
    ),
    _ebc(
        "mh_doa_shahu_fee_ebc",
        "E9DDFA703C38E51AF1EB6E005AF00CE987BDFC9C0AF5E19F88A435E8941B1D64",
        "Rajarshi Chhatrapati Shahu Maharaj Shikshan Shulkh Shishyavrutti Scheme (Directorate of Art)",
        DOA,
        [
            {
                "id": "residence",
                "any": [
                    r(
                        "domicile",
                        "domicile_state",
                        "==",
                        "MH",
                        "Applicant should be Domicile of Maharashtra and applicant belongs to Maharashtra State and Karnataka state border can apply for scheme.",
                    ),
                    r(
                        "border",
                        "karnataka_border_resident",
                        "==",
                        True,
                        "Applicant should be Domicile of Maharashtra and applicant belongs to Maharashtra State and Karnataka state border can apply for scheme.",
                    ),
                ],
            },
            r(
                "two_children",
                "among_first_two_children",
                "==",
                True,
                "As per Government Resolution first two children are eligible for scheme.",
            ),
            r(
                "admission_category",
                "admission_category",
                "==",
                "OPEN",
                "Candidate those who take admission under general category is eligible.",
            ),
            r(
                "no_other",
                "availing_other_scholarship",
                "==",
                False,
                "Applicant should not avail any other scholarship or stipend.",
            ),
            r(
                "mode",
                "course_mode",
                "not_in",
                ["distance", "virtual", "part_time"],
                "Students are not eligible who has taken an admission in Distance Education, virtual learning and part time courses.",
            ),
            r(
                "gap",
                "gap_years",
                "<",
                2,
                "During course, candidate should not have a gap of 2 years.",
            ),
        ],
        [
            doc("domicile_certificate"),
            doc(
                "income_certificate",
                note="Previous year Annual income certificate issued by Authorized official",
            ),
            doc("cap_allotment_letter", False, "CAP Related document"),
            doc("gap_certificate", False, "Gap Related Document (if Gap is there)"),
            doc("family_declaration", note="Family Declaration Certificate about two children"),
            doc("attendance_certificate"),
            doc("marksheet", note="Previous year Mark sheet"),
        ],
        [
            "Professional courses which come Under Directorate of Art in Government / Non- government aided/ Partially Aided – Unaided/Permanent Unaided College and Non-Agricultural Universities and Sub-Centers (Excluding Private Universities / Self-financed Private Universities).",
            "Applicant should attempt every semester or annual exam.",
        ],
        ["ug", "pg", "diploma"],
        "Family annual income limit is upto Rs. 8.00 lakh.",
    ),
    _ebc(
        "mh_mcaer_shahu_fee_ebc",
        "E9DDFA703C38E51AF93663E6569EFD2493B74079C9D4BC045DDEC4D398AED1BA",
        "Rajarshi Chhatrapati Shahu Maharaj Shikshan Shulkh Shishyavrutti Yojna (EBC) - MCAER",
        MCAER,
        [
            r(
                "domicile",
                "domicile_state",
                "==",
                "MH",
                "Candidate should be Domicile of Maharashtra State.",
            ),
            r(
                "cap",
                "admission_type",
                "==",
                "cap",
                "Candidate should be admitted through Centralized Admission Process (CAP).",
            ),
            r(
                "no_other",
                "availing_other_scholarship",
                "==",
                False,
                "Applicant should not avail any other scholarship/stipend.",
            ),
            r(
                "two_children",
                "among_first_two_children",
                "==",
                True,
                "For current Academic Year, Only 2 child from family are allowed for benefit of scheme.",
            ),
            r(
                "gap",
                "gap_years",
                "<",
                2,
                "During course duration, candidate should not have a gap of 2 or more than 2 years.",
            ),
            r(
                "admission_category",
                "admission_category",
                "in",
                ["OPEN", "SEBC"],
                "Candidates are eligible those who have taken an admission under General category and SEBC Category",
            ),
            r(
                "level",
                "course_level",
                "in",
                ["diploma", "ug", "pg"],
                "Applicant should be ”Bonafide Student of Institute” and admitted for Professional & Non Professional and Technical course (Diploma / Graduation / Post Graduation Degree) as mentioned in GR 14th January 2019",
            ),
        ],
        [
            doc("marksheet", note="Mark sheet of 10th (S.S.C) & Onwards"),
            doc("domicile_certificate"),
            doc("income_certificate", note="Family Annual Income certificate"),
            doc(
                "family_declaration",
                note="Undertaking: in current year, not more than 2 beneficiary from family",
            ),
            doc("cap_allotment_letter", note="CAP related document"),
        ],
        [
            "Applicant should have Nationality of India.",
            "Deemed University and Private university is not applicable",
            "Minimum 50 % attendance in previous semester (Exception for fresh admitted in College).",
            "Courses as mentioned in GR 14th January 2019 (agriculture and allied courses under MCAER).",
        ],
        ["diploma", "ug", "pg"],
        "The Total Annual Income of Family / Guardian should not be more than 8 Lakhs.",
    ),
]


# ------------------------------------------------------- batch 3 (pages read 2026-12-07)
# Seven more MahaDBT 1.0 scheme pages, read one by one in a browser (no automation), and
# their linked GR PDFs (25, 48, 80, 82, 86) read for the GR review in gr_review.yaml.
MAFSU = "Maharashtra Animal and Fishery Sciences University (MAFSU)"
SDEED = "Skill Development, Employment and Entrepreneurship Department"

PANJABRAO_RATES = (
    "Hostel allowance per year (food + residence + subsistence): Rs 60,000 in Mumbai, Mumbai "
    "suburbs, Navi Mumbai, Thane, Pune, Pimpri Chinchwad and Nagpur; Rs 51,000 in other revenue "
    "divisional cities and remaining C class municipal areas; Rs 43,000 in other districts; "
    "Rs 38,000 in talukas. Children of registered labourers / marginal land holders and students "
    "with family income up to Rs 1 lakh: all eligible students; income Rs 1-8 lakh: 500 students "
    "per district (33% for girls, course-wise merit)."
)
ITI_RULES_UNMAPPED = [
    "Candidate should not have taken any benefit for course previously from Government or Private ITI.",
    "Candidate should not have taken any benefit for training program sponsored by State / Central Government / Department / Local Body / Company or Corporation.",
    "Admission taken for DGT, New Delhi or MSCVT approved courses.",
    "Attendance criteria is mandatory.",
    "Candidate need to attend each semester /annual exam.",
]


def _iti_admission() -> dict[str, Any]:
    return r(
        "cap",
        "admission_type",
        "==",
        "cap",
        "Admission taken through PPP scheme in Government Skill Development Institute or Private Institute and admitted through central Online Admission Process.",
    )


SCHEMES += [
    _ebc(
        "mh_mafsu_shahu_fee_ebc",
        "E9DDFA703C38E51AEA9BC48B6A7FC6028D83FB435163D2E3D6296333C81E963D",
        "Rajarshi Chhatrapati Shahu Maharaj Shikshan Shulkh Shishyavrutti Yojna (EBC) - MAFSU",
        MAFSU,
        [
            r(
                "domicile",
                "domicile_state",
                "==",
                "MH",
                "Candidate should be Domicile of Maharashtra State.",
            ),
            r(
                "professional",
                "is_professional_course",
                "==",
                True,
                "Applicant should be \u201dBonafide Studentof Institute\u201d and admitted for Professional and Technical course (Graduation / Post Graduation Degree) as mentioned in GR.",
            ),
            r(
                "cap",
                "admission_type",
                "==",
                "cap",
                "Candidate should be admitted through Centralized Admission Process (CAP).",
            ),
            r(
                "no_other",
                "availing_other_scholarship",
                "==",
                False,
                "Applicant should not avail any other scholarship/stipend.",
            ),
            r(
                "two_children",
                "among_first_two_children",
                "==",
                True,
                "For current Academic Year, Only 2 child from family are allowed for benefit of scheme.",
            ),
            r(
                "gap",
                "gap_years",
                "<",
                2,
                "During course duration, candidate should not have a gap of 2 years.",
            ),
            r(
                "admission_category",
                "admission_category",
                "==",
                "OPEN",
                "Candidates are eligible those who have taken an admission under general category.",
            ),
        ],
        [
            doc("marksheet", note="Mark sheet of 12th (H.S.C) & onwards; previous year mark sheet"),
            doc("domicile_certificate"),
            doc(
                "income_certificate",
                note="Family Annual Income certificate issued by authorized official",
            ),
            doc(
                "family_declaration",
                note='Undertaking "In current year, not more than 2 beneficiary from family"',
            ),
            doc("cap_allotment_letter", note="CAP related document"),
            doc("attendance_certificate"),
            doc("gap_certificate", False, "Gap related documents (if gap is there)"),
        ],
        [
            "Applicant should have Nationality of India.",
            "Deemed University and Private university is not applicable.",
            "Minimum 50 % attendance in previous semester (Exception for fresh admitted in College).",
            "Applicant should attempt every semester or annual exam.",
            "Course must be one of the MAFSU courses listed in the GR (diploma: dairy / animal husbandry management; degree: veterinary science and animal husbandry, dairy technology, fishery science; PG: veterinary science).",
        ],
        ["ug", "pg", "diploma"],
        "The Total Annual Income of Family / Guardian should not be more than 8 Lakhs.",
        gr_pdf="/PDF/48.pdf",
    ),
    scheme(
        "mh_mafsu_panjabrao_hostel",
        "E9DDFA703C38E51AEB31D461DD8183B67F07C60D4AAAA2026FB7F4DCFD673D35",
        "/PDF/25.pdf",
        "Dr. Panjabrao Deshmukh Vasatigruh Nirvah Bhatta Yojna (MAFSU)",
        MAFSU,
        PANJABRAO_RATES,
        [
            r(
                "domicile",
                "domicile_state",
                "==",
                "MH",
                "Candidate should be Domicile of Maharashtra State.",
            ),
            r(
                "professional",
                "is_professional_course",
                "==",
                True,
                "Applicant should be \u201dBonafide Student of Institute\u201d and admitted for Professional and Technical course (Graduation / Post Graduation Degree) as mentioned in GR.",
            ),
            r(
                "cap",
                "admission_type",
                "==",
                "cap",
                "Candidate should be admitted through Centralized Admission Process (CAP).",
            ),
            r(
                "two_children",
                "among_first_two_children",
                "==",
                True,
                "For current Academic Year, Only 2 child from family are allowed for benefit of scheme.",
            ),
            r(
                "income",
                "annual_family_income",
                "<=",
                800000,
                "Economically Backward Class Student (Annual Family Income - More than 1 Lakh to 8 Lakhs): 500 Students for Each District",
            ),
            r(
                "gap",
                "gap_years",
                "<",
                2,
                "During course duration, candidate should not have a gap of 2 years.",
            ),
            r("hostel", "is_hosteller", "==", True, "Applicant should be Hosteller."),
            r(
                "admission_category",
                "admission_category",
                "==",
                "OPEN",
                "Candidates are eligible those who have taken an admission under general category.",
            ),
        ],
        [
            doc("marksheet", note="Mark sheet of 10th (S.S.C) & onwards; previous year mark sheet"),
            doc("domicile_certificate"),
            doc(
                "income_certificate",
                note="Registered Labour / Alpabhudharak (marginal land holder) certificate; otherwise family annual income certificate",
            ),
            doc(
                "family_declaration",
                note='Undertaking "In current year, not more than 2 beneficiaries from family"',
            ),
            doc("cap_allotment_letter", note="CAP related document"),
            doc(
                "hostel_certificate",
                note="Hosteller documents (private hostel or paying guest: agreement with owner)",
            ),
            doc("attendance_certificate"),
            doc("gap_certificate", False, "Gap related documents (if gap is there)"),
        ],
        [
            "Applicant should have Nationality of India.",
            "Deemed University and Private university is not applicable.",
            "Applicant should not avail any other Maintenance Allowance Scheme.",
            "Minimum 50 % attendance in previous semester (Exception for fresh admitted in College).",
            "Applicant should attempt every semester or annual exam.",
            "Applicant should be child of Registered Labour or Child of Alpabhudharak or Both / Total Annual Income of Family / Guardian should not be more than 6 Lakhs. (The page's quota table says up to 8 lakhs; see open issues.)",
        ],
        [
            "hostel residents",
            "open category",
            "children of marginal farmers / registered labourers",
        ],
        ["diploma", "ug", "pg"],
    ),
    scheme(
        "mh_mcaer_panjabrao_hostel",
        "E9DDFA703C38E51ADC627964D50030272270A16502AD36F854C3ED3BCB559D6B",
        "/PDF/25.pdf",
        "Dr. Panjabrao Deshmukh Vasatigruh Nirvah Bhatta Yojna (MCAER)",
        MCAER,
        PANJABRAO_RATES,
        [
            r(
                "domicile",
                "domicile_state",
                "==",
                "MH",
                "Candidate should be Domicile of Maharashtra State.",
            ),
            r(
                "professional",
                "is_professional_course",
                "==",
                True,
                "Applicant should be \u201dBonafide Student of Institute\u201d and admitted for Professional and Technical course (Diploma / Graduation / Post Graduation Degree) as mentioned in GR",
            ),
            r(
                "level",
                "course_level",
                "in",
                ["diploma", "ug", "pg"],
                "Applicant should be \u201dBonafide Student of Institute\u201d and admitted for Professional and Technical course (Diploma / Graduation / Post Graduation Degree) as mentioned in GR",
            ),
            r(
                "cap",
                "admission_type",
                "==",
                "cap",
                "Candidate should be admitted through Centralized Admission Process (CAP).",
            ),
            r(
                "no_other",
                "availing_other_scholarship",
                "==",
                False,
                "Applicant should not avail any other scholarship/stipend.",
            ),
            r(
                "two_children",
                "among_first_two_children",
                "==",
                True,
                "For current Academic Year, Only 2 child from family are allowed for benefit of scheme.",
            ),
            r(
                "income",
                "annual_family_income",
                "<=",
                800000,
                "The Total Annual Income of Family / Guardian should not be more than 8 Lakhs.",
            ),
            r(
                "gap",
                "gap_years",
                "<",
                2,
                "During course duration, candidate should not have a gap of 2 or more than 2 years.",
            ),
            r(
                "admission_category",
                "admission_category",
                "in",
                ["OPEN", "SEBC"],
                "Candidates are eligible those who have taken an admission under General category and SEBC Category",
            ),
            r(
                "hostel",
                "is_hosteller",
                "==",
                True,
                "Hosteller documents ( In case of private hostel or Paying Guest, Agreement with owner will be required.",
            ),
        ],
        [
            doc("marksheet", note="Mark sheet of 10th (S.S.C) & onwards"),
            doc("domicile_certificate"),
            doc(
                "income_certificate",
                note="Registered Labour / Alpabhudharak (marginal land holder) certificate; otherwise family annual income certificate",
            ),
            doc(
                "family_declaration",
                note='Undertaking "In current year, not more than 2 beneficiary from family"',
            ),
            doc("cap_allotment_letter", note="CAP related document"),
            doc(
                "hostel_certificate",
                note="Hosteller documents (private hostel or paying guest: agreement with owner)",
            ),
        ],
        [
            "Applicant should have Nationality of India.",
            "Deemed University and Private university is not applicable",
            "Minimum 50 % attendance in previous semester (Exception for fresh admitted in College).",
            "Overview: for students whose parents are certified by the competent authority as marginal farmers or registered labourers (the page lists the labour / marginal land holder certificate as an alternative to the income certificate).",
        ],
        [
            "hostel residents",
            "open category",
            "SEBC",
            "children of marginal farmers / registered labourers",
        ],
        ["diploma", "ug", "pg"],
    ),
    scheme(
        "mh_doa_panjabrao_hostel",
        "E9DDFA703C38E51A78ED7CE6EFC1BA66278D9242EB6BD70623E4341DD9200A3E",
        "/PDF/25.pdf",
        "Dr. Punjabrao Deshmukh Vasatigruh Nirvah Bhatta Yojna (Directorate of Art)",
        DOA,
        PANJABRAO_RATES,
        [
            r(
                "domicile",
                "domicile_state",
                "==",
                "MH",
                "Applicant should be Domicile of Maharashtra.",
            ),
            r(
                "professional",
                "is_professional_course",
                "==",
                True,
                "The student\u2019s those who have taken an admission for Professional courses which come Under Directorate of Art",
            ),
            r(
                "income",
                "annual_family_income",
                "<=",
                800000,
                "For professional courses, Applicant should be a child of registered labor , child of Alpabhudarak or both as total annual income of family/ Guardian should not be more than 8 lakh.",
            ),
            r(
                "two_children",
                "among_first_two_children",
                "==",
                True,
                "As per Government Resolution first two children eligible for scheme.",
            ),
            r(
                "admission_category",
                "admission_category",
                "==",
                "OPEN",
                "Candidates are eligible those who have taken an admission under general category.",
            ),
            r(
                "hostel",
                "is_hosteller",
                "==",
                True,
                "Applicant should be hosteller.(Govt/Private hostel/ Paying Guest/ Tenant.)",
            ),
            r(
                "gap",
                "gap_years",
                "<",
                2,
                "During course, candidate should not have a gap of 2 years.",
            ),
        ],
        [
            doc("domicile_certificate"),
            doc(
                "income_certificate",
                note="Registered labour / Alpabhudharak certificate / previous year family annual income certificate",
            ),
            doc("hostel_certificate", note="Hosteller document"),
            doc("cap_allotment_letter", note="CAP related document"),
            doc("gap_certificate", False, "Gap related document (if gap is there)"),
            doc("family_declaration", note="Family declaration certificate about two children"),
            doc("attendance_certificate"),
            doc("marksheet", note="Previous year mark sheet"),
        ],
        [
            "Applicant should not avail any other Nirvah Bhatta benefit.",
            "Applicant should attempt every semester or annual exam.",
            "Professional courses under the Directorate of Art in Government / aided / partially aided / unaided colleges and non-agricultural universities (excluding private / self-financed private universities).",
        ],
        [
            "hostel residents",
            "open category",
            "children of marginal farmers / registered labourers",
        ],
        ["diploma", "ug", "pg"],
    ),
    scheme(
        "mh_tdd_vocational_iti_st",
        "E9DDFA703C38E51A1CE86EBA1BA63DA13D68304CE1D46C55A5B53B49580C2589",
        "/PDF/82.pdf",
        "Vocational Training Fee reimbursement for the students belonging to Scheduled Tribe category",
        TDD,
        "SSC pass and family income up to Rs 2,50,000: as per GOI scholarship (not this scheme). SSC "
        "pass and income above Rs 2,50,000 up to Rs 8,00,000: 100% reimbursement of course fee. SSC "
        "fail and income up to Rs 8,00,000: 100% reimbursement of course fee.",
        [
            r(
                "category",
                "category",
                "==",
                "ST",
                "Student should belong to ST Category and also provide Caste Validity Certificate.",
            ),
            r(
                "income",
                "annual_family_income",
                "<=",
                800000,
                "SSc Fail and Family income up to 8,00,000 Lakh then 100 % reimbursement of Course Fee.",
            ),
            r("domicile", "domicile_state", "==", "MH", "Domicile of Maharashtra"),
            r(
                "level",
                "course_level",
                "==",
                "iti",
                "Admission taken through PPP scheme in Government Skill Development Institute or Private Institute and admitted through central Online Admission Process.",
            ),
            _iti_admission(),
            r(
                "two_children",
                "among_first_two_children",
                "==",
                True,
                "Benefit applicable to only 2 children.",
            ),
        ],
        [
            doc("aadhaar"),
            doc("ration_card"),
            doc("marksheet", note="Mark sheet SSC / HSC; previous year mark sheet for renewal"),
            doc("domicile_certificate"),
            doc("income_certificate", note="Income certificate by competent authority"),
            doc("caste_certificate"),
            doc("caste_validity_certificate"),
            doc(
                "school_leaving_certificate",
                note="Original Leaving Certificate / Transfer Certificate is Mandatory",
            ),
        ],
        [
            "Student should provide Caste Validity Certificate.",
            "Original Leaving Certificate / Transfer Certificate is Mandatory.",
            *ITI_RULES_UNMAPPED,
        ],
        ["ST", "ITI trainees"],
        ["iti"],
    ),
    scheme(
        "mh_obc_vocational_iti",
        "E9DDFA703C38E51A6BF9C803E998CF7698D365C08C21682615495BBF3667A9D0",
        "/PDF/86.pdf",
        "Vocational Training Fee reimbursement for the OBC, SEBC, VJNT & SBC Welfare Department students",
        OBCW2,
        "80% of (private institute course fee minus government institute course fee), for both SSC "
        "pass and SSC fail students.",
        [
            r(
                "category",
                "category",
                "in",
                ["OBC", "SEBC", "VJNT", "SBC"],
                "Student should belong to OBC, SEBC, VJNT & SBC Category and should provide caste certificate.",
            ),
            r(
                "income",
                "annual_family_income",
                "<=",
                800000,
                "Overall Family Income should be Rs.8.00 lacs. Non Cremy layer certificate is required.",
            ),
            r("domicile", "domicile_state", "==", "MH", "Domicile of Maharashtra."),
            r(
                "level",
                "course_level",
                "==",
                "iti",
                "Admission taken through PPP scheme in Government Skill Development Institute or Private Institute and admitted through central Online Admission Process.",
            ),
            _iti_admission(),
            r(
                "two_children",
                "among_first_two_children",
                "==",
                True,
                "Benefit applicable to only 2 children",
            ),
        ],
        [
            doc("aadhaar"),
            doc("ration_card"),
            doc("marksheet", note="Mark sheet SSC / HSC; previous year mark sheet for renewal"),
            doc("domicile_certificate"),
            doc("income_certificate", note="Income certificate / declaration for business person"),
            doc("non_creamy_layer_certificate"),
            doc("caste_certificate"),
        ],
        ["Orphan candidate requires Recommendation Letter.", *ITI_RULES_UNMAPPED],
        ["OBC", "SEBC", "VJNT", "SBC", "ITI trainees"],
        ["iti"],
    ),
    scheme(
        "mh_sdeed_vocational_iti_sebc_ews",
        "E9DDFA703C38E51A6CA0A2358C3CEC1D64ECE777FC5CDB517A5E9878CFC6ACBD",
        "/PDF/80.pdf",
        "Vocational Training Fee reimbursement for SEBC and Open Category (EWS) students",
        SDEED,
        "Family income up to Rs 2,50,000: 100% of (private institute course fee minus government "
        "institute course fee). Income above Rs 2,50,000 up to Rs 8,00,000: 80% of that difference.",
        [
            r(
                "category",
                "category",
                "in",
                ["SEBC", "OPEN", "EWS"],
                "Vocational Training Fee reimbursement for the students belonging to Socially and Educationally backward class and Open Category (Economically Weaker Section) students",
            ),
            r(
                "income",
                "annual_family_income",
                "<=",
                800000,
                "Family income above 2,50,000 to Less than or up to 8,00,000 Lakh then 80 % of (Private Institute Course Fee - Government Institute Course fee).",
            ),
            r("domicile", "domicile_state", "==", "MH", "Domicile of Maharashtra."),
            r(
                "level",
                "course_level",
                "==",
                "iti",
                "Admission taken through PPP scheme in Government Industrial Training Institute or Private Industrial Training Institute and admitted through central Online Admission Process.",
            ),
            r(
                "cap",
                "admission_type",
                "==",
                "cap",
                "Admission taken through PPP scheme in Government Industrial Training Institute or Private Industrial Training Institute and admitted through central Online Admission Process.",
            ),
            r(
                "two_children",
                "among_first_two_children",
                "==",
                True,
                "Benefit applicable to only 2 children.",
            ),
        ],
        [
            doc("aadhaar"),
            doc("ration_card"),
            doc("marksheet", note="Mark sheet SSC / HSC; previous year mark sheet for renewal"),
            doc("domicile_certificate"),
            doc("income_certificate", note="Income certificate by competent authority"),
        ],
        ["Orphan candidate requires Recommendation Letter.", *ITI_RULES_UNMAPPED],
        ["SEBC", "EWS", "open category", "ITI trainees"],
        ["iti"],
    ),
]

# ------------------------------------------------------- batch 4 (pages read 2026-12-07)
# Seven more MahaDBT 1.0 pages read one by one in a browser; linked GRs 8, 9, 14, 31, 32,
# 35 (= 88) read for the review in gr_review.yaml (8, 9, 31 are scans, read visually).
MINORITY_COMMUNITIES = ["muslim", "buddhist", "christian", "sikh", "parsi", "jain", "jewish"]

SCHEMES += [
    scheme(
        "mh_tdd_vocational_fee_st",
        "E9DDFA703C38E51A903EC510F2DCBF009D17A0AB763F0C2343B13AF0AB323366",
        "/PDF/8.pdf",
        "Vocational Education Fee Reimbursement (Scheduled Tribe students)",
        TDD,
        "Tuition Fee and Exam Fees as per approved college fee structure (professional courses in "
        "private unaided and permanently unaided institutions).",
        [
            r("category", "category", "==", "ST", "Applicable for ST only"),
            r(
                "income",
                "annual_family_income",
                ">",
                250000,
                "Family annual income limit is RS. > 2,50,000",
            ),
            r(
                "professional",
                "is_professional_course",
                "==",
                True,
                "Under this scheme students who are enrolled for vocational education courses like, Engineering, Pharmacy , Animal Husbandry, Dairy Development, Vaastu Shastra, MBA, MCA can take benefit.",
            ),
        ],
        [
            doc("caste_certificate", note="Caste certificate issued by competent authority"),
            doc("domicile_certificate", note="Domicile certificate of Maharashtra"),
            doc("fee_receipt", note="College admission receipt"),
            doc("caste_validity_certificate"),
        ],
        [
            "Renewal: the student has to pass the previous year examination; if the student fails in any year, the scholarship is not paid for that year.",
        ],
        ["ST", "professional courses"],
        ["diploma", "ug", "pg"],
    ),
    scheme(
        "mh_tdd_vocational_maintenance_st",
        "E9DDFA703C38E51A150D8D3BD5BBF9E579F0BA8D2D926043D82C17776CB73469",
        "/PDF/9.pdf",
        "Vocational Education Maintenance Allowance (Scheduled Tribe students)",
        TDD,
        "Maintenance allowance per year (hostellers / day scholars): 4-5 year courses Rs 7,000 / "
        "10,000; 2-3 year courses Rs 5,000 / 7,000; 2 years or less Rs 5,000 / 5,000. Paid in "
        "addition to the GOI post-matric maintenance allowance.",
        [
            r("category", "category", "==", "ST", "Applicable for ST caste only."),
            r(
                "income",
                "annual_family_income",
                "<=",
                250000,
                "If Family Income <= 2,50,000, he will get the scholarship. If income is >2,50,000 then he will get a freeship",
            ),
            r(
                "professional",
                "is_professional_course",
                "==",
                True,
                "Applicant who are enrolled for vocational education courses can apply for this scholarship.",
            ),
        ],
        [
            doc("caste_certificate"),
            doc("income_certificate"),
            doc("marksheet", note="Previous year's marksheet"),
            doc("caste_validity_certificate"),
            doc(
                "hostel_certificate",
                note="Declaration of Rector/Superintendent of the college",
            ),
        ],
        [
            "Renewal: the student has to pass the previous year examination; if the student fails in any year, the scholarship is not paid for that year.",
        ],
        ["ST", "professional courses"],
        ["diploma", "ug", "pg"],
    ),
    scheme(
        "mh_vjnt_sbc_maintenance_professional",
        "E9DDFA703C38E51ADF6AE1F1FBCD6E5590683EDAFF0DF60958CB2C07261F364B",
        "/PDF/31.pdf",
        "Maintenance Allowance to VJNT and SBC Students in Professional Courses living in hostels attached to professional colleges",
        OBCW,
        "Maintenance allowance for 10 months: college-attached hostel Rs 700 / 500 / 500 per month "
        "(4-5 year / 2-3 year / 2 years or less courses); not staying in a government hostel Rs "
        "1,000 / 700 / 500 per month.",
        [
            r(
                "category",
                "category",
                "in",
                ["VJNT", "SBC"],
                "Applicant must be belongs to VJNT and SBC category.",
            ),
            r(
                "professional",
                "is_professional_course",
                "==",
                True,
                "Applicant should be studying in professional course Engineering, Medical, Veterinary, Architecture, and Agriculture.",
            ),
            r(
                "income",
                "annual_family_income",
                "<=",
                100000,
                "Applicants parents annual income should be less than or equal to Rs. 1 Lac.",
            ),
        ],
        [
            doc("caste_certificate"),
            doc("income_certificate"),
            doc("fee_receipt", note="College admission receipt"),
            doc(
                "hostel_certificate",
                note="Warden letter / principal letter, or rent agreement and affidavit if staying outside the hostel",
            ),
            doc("caste_validity_certificate", False, "For professional courses"),
            doc("school_leaving_certificate", note="Leaving certificate"),
        ],
        [
            "Applicant should be eligible for Post Matric Scholarship (registration / application ID with the post-matric scheme).",
            "Applicant should submit Application form for admission in Govt. Hostel; not eligible if admitted in a government hostel.",
            "Applicant should have admitted in the hostels attached to Professional Colleges or should produce the certificate of non-availability of the rooms.",
            "Applicant cannot take scholarship for more than 2 professional courses.",
        ],
        ["VJNT", "SBC", "professional courses"],
        ["diploma", "ug", "pg"],
    ),
    scheme(
        "mh_vjnt_sbc_shahu_merit",
        "E9DDFA703C38E51A91E82A5FCFBAAB0483ADB704B47ED161F43EE2545EC67678",
        "/PDF/32.pdf",
        "Rajarshi Chhatrapati Shahu Maharaj Merit Scholarship for VJNT & SBC students in 11th & 12th",
        OBCW,
        "Rs. 300 per month for 10 months (Rs. 3,000 per year) in 11th and 12th; can be taken in "
        "addition to the post-matric scholarship / freeship.",
        [
            r(
                "category",
                "category",
                "in",
                ["VJNT", "SBC"],
                "Only VJNT and SBC category students can avail this merit wise scholarship.",
            ),
            r(
                "level",
                "course_level",
                "==",
                "hsc",
                "Applicant must be studying in 11th and 12th standard in Jr. College.",
            ),
            r(
                "marks",
                "ssc_percentage",
                ">=",
                75,
                "Applicant should have to secure 75% and above marks in 10th standard Examination.",
            ),
            r(
                "domicile",
                "domicile_state",
                "==",
                "MH",
                "Applicant must be residents of Maharashtra.",
            ),
        ],
        [
            doc(
                "caste_certificate",
                note="Issued by a competent authority of the Government of Maharashtra",
            ),
            doc("marksheet", note="SSC marksheet or last examination marksheet"),
            doc("school_leaving_certificate", note="Leaving certificate"),
        ],
        [
            "There will be no income limit for this Scholarship.",
            "Education gap is not allowed for this scholarship.",
        ],
        ["VJNT", "SBC", "merit"],
        ["hsc"],
    ),
    scheme(
        "mh_minority_dhe_part2",
        "E9DDFA703C38E51A0D73B666D1DADFB476AD7228CCFCCECE862BCF76CF63E6DB",
        "/PDF/14.pdf",
        "State Minority Scholarship Part II (DHE: arts, commerce, science, law, education)",
        MINORITY,
        "Total annual course fee or Rs 5,000, whichever is less.",
        [
            r(
                "minority",
                "minority_community",
                "in",
                MINORITY_COMMUNITIES,
                "Post Matric- State Government scholarship for minority students studying in Arts, Commerce, Science, Law, Education Courses (part-2)",
            ),
            r(
                "level",
                "course_level",
                "in",
                ["ug", "pg"],
                "Graduation and post-graduation can apply (arts/commerce/science/Law/Education)",
            ),
            r(
                "stream",
                "course_stream",
                "in",
                ["arts", "commerce", "science", "law", "education"],
                "Graduation and post-graduation can apply (arts/commerce/science/Law/Education)",
            ),
            r("domicile", "domicile_state", "==", "MH", "Domicile of Maharashtra."),
            r(
                "income",
                "annual_family_income",
                "<=",
                800000,
                "Income should be upto Rs.8 lakhs",
            ),
            r(
                "in_mh",
                "institution_in_maharashtra",
                "==",
                True,
                "Maharashtrian Students studying Out of Maharashtra cannot apply for this scheme.",
            ),
        ],
        [
            doc("marksheet", note="Previous year marksheet and 12th marksheet"),
            doc("domicile_certificate"),
            doc("income_certificate"),
            doc("fee_receipt", note="Current year fee receipt"),
            doc("affidavit", note="Minority certificate (self-declared)"),
            doc("bonafide_certificate", note="College bonafide certificate"),
        ],
        ["Only 2000 applicants will be provided quota (freshers)."],
        ["minority communities"],
        ["ug", "pg"],
    ),
    scheme(
        "mh_minority_professional_dmer",
        "E9DDFA703C38E51A3DED9E25855FB26766A86AA048E5C167661433728284252E",
        "/PDF/35.pdf",
        "Scholarship for students of minority communities pursuing Higher and Professional courses (DMER)",
        MINORITY,
        "Total annual course fee or Rs. 50,000, whichever is less.",
        [
            r(
                "minority",
                "minority_community",
                "in",
                MINORITY_COMMUNITIES,
                "This scheme is belongs to Muslim, Buddha, Christian, Jain ,Sikh , Parsi , Jews religion.",
            ),
            r(
                "stream",
                "course_stream",
                "in",
                ["medical", "dental", "nursing"],
                "For students who had taken admission from MBBS ,BDS ,BAMS ,BHMS ,BUMS, BPTH ,BOTH ,BASLP ,BP&O ,BSc Nursing ,MSc Nursing ,BPMT,OPTHALMIC ASST.,OPTOMETRY,PB BSc Nursing and courses affiliated to Maharashtra university of health science, Nashik.",
            ),
            r(
                "income",
                "annual_family_income",
                "<=",
                800000,
                "Family\u2019s Annual Income less than equal to 8,00,000.",
            ),
            r(
                "domicile",
                "domicile_state",
                "==",
                "MH",
                "The person should be Domicile of Maharashtra.",
            ),
        ],
        [
            doc("school_leaving_certificate"),
            doc(
                "marksheet", note="New applicants: HSC and SSC marksheet; previous year's marksheet"
            ),
            doc(
                "income_certificate",
                note="Income certificate of parents / Form 16; it (or an affidavit) must state the minority community",
            ),
            doc("domicile_certificate"),
            doc("pan_card", note="Father's PAN card (student's and mother's optional)"),
            doc("aadhaar"),
        ],
        [
            "Admission to the course should be through CET/competitive exam/HSC marks obtained.",
            "30%scholarship is reserved for girls (selection list), and community-wise targets apply.",
            "Also applicable for candidate studying outside Maharashtra, but he/she must be a domicile of Maharashtra/resident of Maharashtra since 15years (with council recognition letter, FRA copy and bonafide).",
        ],
        ["minority communities", "medical & health science courses"],
        ["diploma", "ug", "pg"],
    ),
    scheme(
        "mh_minority_professional_mcaer",
        "E9DDFA703C38E51A14D02B3B9D1B4C86EFDF20E447AB42D8B9E7FDA684F6DF59",
        "/PDF/88.pdf",
        "Scholarship for students of minority communities pursuing Higher and Professional courses (MCAER)",
        MINORITY,
        "Total annual course fee or Rs. 50,000, whichever is less.",
        [
            r(
                "minority",
                "minority_community",
                "in",
                MINORITY_COMMUNITIES,
                "This scheme belongs to Muslim, Buddha, Christian, Jain, Sikh, Parsi, Jews religions.",
            ),
            r(
                "domicile",
                "domicile_state",
                "==",
                "MH",
                "Candidate should be Domicile of Maharashtra State.",
            ),
            r(
                "ssc",
                "passed_ssc",
                "==",
                True,
                "Candidates should have pass SSC from Maharashtra State.",
            ),
            r(
                "professional",
                "is_professional_course",
                "==",
                True,
                "Applicant should be \u201dBonafide Student of Institute\u201d and admitted for Professional and Technical course (Graduation / Post Graduation Degree) as mentioned in GR.",
            ),
            r(
                "admission",
                "admission_type",
                "in",
                ["cap", "institute_level"],
                "Candidate should be admitted through Centralized Admission Process (CAP) / Institute Level.",
            ),
            r(
                "other",
                "availing_other_scholarship",
                "==",
                False,
                "Applicant should not avail any other scholarship/stipend.",
            ),
            r(
                "income",
                "annual_family_income",
                "<=",
                800000,
                "The Total Annual Income of Family / Guardian should not be more than 8 Lakhs.",
            ),
        ],
        [
            doc(
                "marksheet",
                note="S.S.C. (10th) / H.S.C. (12th) & onwards; previous year's marksheet",
            ),
            doc(
                "income_certificate",
                note="Income certificate of parents / Form 16; it (or an affidavit) must state the minority community",
            ),
            doc(
                "domicile_certificate",
                note="Proof of permanent residence: domicile certificate / election card",
            ),
            doc("aadhaar"),
            doc("fee_receipt", note="Copy of FRA"),
        ],
        [
            "Applicant should have Nationality of India.",
            "The SSC must be passed from Maharashtra State (the profile does not record the board's state).",
            "Any two chilldrens from family will be alotted for a scheme.",
            "Courses: agriculture and allied degree / PG courses under MCAER (the profile cannot list them).",
        ],
        ["minority communities", "agriculture courses"],
        ["ug", "pg"],
    ),
]

# ------------------------------------------------------- batch 5 (pages read 2026-12-07)
# DHE merit scholarships and School Education junior-college scholarships, read one page
# at a time in a browser (no automation); linked GR PDFs 13, 16-19, 27, 28 read for the GR
# review. AMS junior/senior, Dakshina, Research Adhichatra and JNU were read but NOT
# encoded: selection is by board rank, a list of named colleges or by JNU itself, which no
# profile field can express (inventory status `incomplete`).
SCHOOL_EDU = "School Education and Sports Department"
MERIT_SELECTION = "Selection of Candidates Is on Merit basis"


def allof(rid: str, *nodes: dict[str, Any]) -> dict[str, Any]:
    return {"id": rid, "all": list(nodes)}


def _dhe_resident() -> list[dict[str, Any]]:
    """Two conditions every DHE merit page repeats."""
    return [
        r(
            "domicile",
            "domicile_state",
            "==",
            "MH",
            "The applicant must be a resident of the Maharashtra State.",
        ),
        r(
            "in_mh",
            "institution_in_maharashtra",
            "==",
            True,
            "Maharashtrian Students studying Out of Maharashtra cannot apply for this scheme.",
        ),
    ]


SCHEMES += [
    scheme(
        "mh_dhe_eklavya",
        "E9DDFA703C38E51A1655B141877065672B6A562E1EC5891E6D5A884AC6702F5D",
        "/PDF/16.pdf",
        "Eklavya Scholarship",
        DHE,
        "Rs 5,000 for all sanctioned students (GR 07.02.1996). Selection of candidates is on merit basis.",
        [
            r(
                "level",
                "course_level",
                "==",
                "pg",
                "Those students who admitted for Post Graduate and obtained 60 percent marks in arts commerce and law graduation and 70 % marks in Science graduation are eligible to apply for this scolarship.",
            ),
            anyof(
                "marks",
                allof(
                    "marks_acl",
                    r(
                        "stream_acl",
                        "course_stream",
                        "in",
                        ["arts", "commerce", "law"],
                        "Students must graduate from Law, Commerce & Arts having 60% marks and for Science students must have 70%.",
                    ),
                    r(
                        "grad_60",
                        "graduation_percentage",
                        ">=",
                        60,
                        "Students must graduate from Law, Commerce & Arts having 60% marks and for Science students must have 70%.",
                    ),
                ),
                allof(
                    "marks_sci",
                    r(
                        "stream_sci",
                        "course_stream",
                        "==",
                        "science",
                        "Students must graduate from Law, Commerce & Arts having 60% marks and for Science students must have 70%.",
                    ),
                    r(
                        "grad_70",
                        "graduation_percentage",
                        ">=",
                        70,
                        "Students must graduate from Law, Commerce & Arts having 60% marks and for Science students must have 70%.",
                    ),
                ),
            ),
            r(
                "income",
                "annual_family_income",
                "<=",
                75000,
                "Annual income of the applicant's parents should be less than/equal to Rs. 75,000/- limit.",
            ),
            r(
                "job",
                "in_full_time_employment",
                "==",
                False,
                "The beneficiary should not do a part-time or full-time job anywhere.",
            ),
            *_dhe_resident(),
        ],
        [
            doc("income_certificate", note="Annual Income Certificate issued by Tahsildar"),
            doc("marksheet", note="Previous year mark sheet (graduation)"),
            doc("domicile_certificate"),
        ],
        [MERIT_SELECTION + "."],
        ["merit", "post-graduate"],
        ["pg"],
    ),
    scheme(
        "mh_dhe_open_merit",
        "E9DDFA703C38E51AED33CA69606C0CC2EF25388FB8EC7046E5E9B1E993657CEB",
        "/PDF/17.pdf",
        "State Government Open Merit Scholarship",
        DHE,
        "Rs 100 per month to the student's bank account (GR 05.02.2004); 1,208 awards, selection faculty-wise on merit.",
        [
            r(
                "level",
                "course_level",
                "==",
                "ug",
                "Sanction Set - 1208 Students Admited in Arts Commerce Science Law Graduation are eligible for application",
            ),
            r(
                "stream",
                "course_stream",
                "in",
                ["arts", "commerce", "science", "law"],
                "Only applicable for stream Arts, commerce, science and law.",
            ),
            r(
                "hsc",
                "hsc_percentage",
                ">=",
                60,
                "Need to get at least 60 percent in 12th standard.",
            ),
            *_dhe_resident(),
        ],
        [
            doc("marksheet", note="Previous year marksheet"),
            doc("domicile_certificate"),
            doc("bonafide_certificate"),
        ],
        [
            "Selection of Candidates Is on Faculty wise (Arts/ Commerce/science etc.) Merit basis",
            "New sanction process done through DHE office and Renewal sanction process done through joint director office of concern colleges.",
        ],
        ["merit"],
        ["ug"],
    ),
    scheme(
        "mh_dhe_maths_physics_merit",
        "E9DDFA703C38E51AE50D4D8851DF49C43E0ED43F316413C64DC359D08045E4DB",
        "/PDF/18.pdf",
        "Scholarship to Meritorious students possessing Mathematics / Physics",
        DHE,
        "Rs 100 per month (GR 05.02.2004); 100 awards (50 mathematics, 50 physics), selection on merit.",
        [
            r(
                "level",
                "course_level",
                "==",
                "ug",
                "Students admited for science graduation and having maths or physics as a main subject are eligible to apply this schoalrship.",
            ),
            r(
                "stream",
                "course_stream",
                "==",
                "science",
                "Students admited for science graduation and having maths or physics as a main subject are eligible to apply this schoalrship.",
            ),
            r(
                "hsc",
                "hsc_percentage",
                ">=",
                60,
                "Need to get in 12th std with atleast 60% in science exam and more than 60% in Maths & Physics.",
            ),
            r(
                "other",
                "availing_other_scholarship",
                "==",
                False,
                "He is not awarded any other scholarshiop of State & Central Governement.",
            ),
            *_dhe_resident(),
        ],
        [
            doc("marksheet", note="Previous year mark sheet"),
            doc("domicile_certificate"),
            doc("bonafide_certificate", note="College bonafide certificate"),
        ],
        [
            "Students admited for science graduation and having maths or physics as a main subject are eligible to apply this schoalrship.",
            "Need to get in 12th std with atleast 60% in science exam and more than 60% in Maths & Physics.",
            MERIT_SELECTION,
        ],
        ["merit", "science"],
        ["ug"],
    ),
    scheme(
        "mh_dhe_vidyaniketan",
        "E9DDFA703C38E51A63C8EB5C6B8591A03ACAAA73B08A2E9A0140E826A54AE104",
        "/PDF/19.pdf",
        "Government Vidyaniketan Scholarship",
        DHE,
        "11th-12th: Rs 100 per month; after 12th: Rs 100 per month (page, GR 02.09.1986). 80 awards (20 from each Government Vidyaniketan), selection on merit.",
        [
            r(
                "vidyaniketan",
                "ssc_from_govt_vidyaniketan",
                "==",
                True,
                "Need to passed by 10th standard exam from The State Government Vidyanikethan only.",
            ),
            r("ssc", "ssc_percentage", ">=", 60, "Need to get 60% marks in 10th standard."),
            r(
                "level",
                "course_level",
                "in",
                ["hsc", "ug"],
                "11-12th Rs. 100 per month. After 12th Rs.100 per month. Selection of Candidates Is on Merit basis",
            ),
            *_dhe_resident(),
        ],
        [
            doc("marksheet", note="Previous year marksheet"),
            doc("vidyaniketan_entitlement_card", note="Entitlement Card from Vidhyaniketan"),
            doc("bonafide_certificate", note="Bonafide certificate of the admitted college"),
            doc("domicile_certificate"),
        ],
        [MERIT_SELECTION],
        ["merit", "Government Vidyaniketan alumni"],
        ["hsc", "ug"],
    ),
    scheme(
        "mh_dhe_panjabrao_hostel",
        "E9DDFA703C38E51A1FA3AA7E67D54CF402FD88D88C64949C41EC3238C8545A71",
        "/PDF/13.pdf",
        "Dr. Panjabrao Deshmukh Vasatigruh Nirvah Bhatta Yojna (DHE)",
        DHE,
        "Professional courses: "
        + PANJABRAO_RATES
        + " Non-professional courses (income up to Rs 1 lakh): Rs 2,000 per year for 10 months.",
        [
            r(
                "domicile",
                "domicile_state",
                "==",
                "MH",
                "1. Applicant should be Domicile of Maharashtra.",
            ),
            anyof(
                "income_by_course",
                allof(
                    "professional_band",
                    r(
                        "professional",
                        "is_professional_course",
                        "==",
                        True,
                        "Economically Backward Class Student (Annual Family Income - More than 1 Lakh to 8 Lakhs)",
                    ),
                    r(
                        "income_prof",
                        "annual_family_income",
                        "<=",
                        800000,
                        "Economically Backward Class Student (Annual Family Income - More than 1 Lakh to 8 Lakhs)",
                    ),
                ),
                allof(
                    "non_professional_band",
                    r(
                        "non_professional",
                        "is_professional_course",
                        "==",
                        False,
                        "3. For Non Professional Courses, applicant should have upto 1 lakh family Annual Income.",
                    ),
                    r(
                        "income_nonprof",
                        "annual_family_income",
                        "<=",
                        100000,
                        "3. For Non Professional Courses, applicant should have upto 1 lakh family Annual Income.",
                    ),
                ),
            ),
            r(
                "two_children",
                "among_first_two_children",
                "==",
                True,
                "5. As per Government Resolution first two children eligible for scheme.",
            ),
            r(
                "admission_category",
                "admission_category",
                "in",
                ["OPEN", "SEBC"],
                "6. Candidates are eligible those who have taken an admission under general category and SEBC Category.",
            ),
            r(
                "hosteller",
                "is_hosteller",
                "==",
                True,
                "8. Applicant should be hosteller.(Govt/Private hostel/ Paying Guest/ Tenant.)",
            ),
            r(
                "gap",
                "gap_years",
                "<",
                2,
                "11. During course, candidate should not have a gap of 2 years.",
            ),
        ],
        [
            doc("domicile_certificate"),
            doc(
                "income_certificate",
                note="Registered labour certificate / Alpabhudharak certificate / family annual income certificate",
            ),
            doc("hostel_certificate", note="Hosteller document"),
            doc(
                "cap_allotment_letter",
                False,
                "CAP related document (only for B.Ed, Law, BPEd, MPEd)",
            ),
            doc("gap_certificate", False, "Gap related document (if gap is there)"),
            doc("family_declaration", note="Family declaration certificate about two children"),
            doc("attendance_certificate"),
            doc("marksheet", note="Previous year mark sheet"),
        ],
        [
            "2. For professional courses, Applicant should be a child of registered labor , child of Alpabhudarak or both as total annual income of family/ Guardian should not be more than 8.lakh.",
            "7. Courses by GR 07/10/17 (DHE courses) can apply.",
            "9. Applicant should not avail any other Nirvah Bhatta benefit.",
            "10. Courses approved by (Govt/AICTE,PCI/COA/MCI/NCTE/University etc ) are eligible.",
            "12. Applicant should attempt every semester or annual exam.",
            "Excluding Private Universities / Self-financed Private Universities",
        ],
        ["OPEN", "SEBC", "hostel"],
        ["ug", "pg"],
    ),
    scheme(
        "mh_school_open_merit_junior",
        "E9DDFA703C38E51AD2BE9F3A5300828BE4EFF8979CAC37F89BF462A7353CD060",
        "/PDF/27.pdf",
        "Open Merit Scholarships in Junior College",
        SCHOOL_EDU,
        "For students in class 11th and 12th: INR 50 per month for ten months (Rs. 500 per Year).",
        [
            r(
                "level",
                "course_level",
                "==",
                "hsc",
                "Applicant must be studying in Class 11 or 12.",
            ),
            r(
                "ssc",
                "ssc_percentage",
                ">=",
                60,
                "Applicant must have secured a minimum of 60 percent marks in the SSC examination in First Attempt.",
            ),
        ],
        [doc("marksheet", note="SSC mark sheet; for renewal the 11th standard mark sheet")],
        [
            "Applicant must have secured a minimum of 60 percent marks in the SSC examination in First Attempt.",
            "The continuance of scholarships is subject to satisfactory progress and securing at least 50 % marks at the end of the first year of Junior College",
        ],
        ["merit"],
        ["hsc"],
    ),
    scheme(
        "mh_school_ebc_merit_junior",
        "E9DDFA703C38E51A28BFA30CC1E4590B8F718E4CDE619112BB546E172DF7EFEA",
        "/PDF/28.pdf",
        "Merit Scholarships for Economically Backward Class Students (11th-12th)",
        SCHOOL_EDU,
        "Per month for 10 months: hosteller boys Rs 140, non-hosteller boys Rs 80, hosteller girls Rs 160, non-hosteller girls Rs 100.",
        [
            r(
                "level",
                "course_level",
                "==",
                "hsc",
                "The School Education Department, Government of Maharashtra invites applications from students for boys - only students of Class 11 and 12 for Open Merit Scholarships for EBC students.",
            ),
            r(
                "ssc",
                "ssc_percentage",
                ">=",
                50,
                "Applicant must secure a minimum of 50 % marks in SSC examination.",
            ),
        ],
        [
            doc("income_certificate", note="Income certificate (approved by Tahasildar)"),
            doc("marksheet", note="SSC marksheet; previous year mark sheet for renewal"),
        ],
        ["Students who cleared examination in first attempt."],
        ["EBC", "merit"],
        ["hsc"],
    ),
]

# ------------------------------------------------- NSP central schemes (read 2026-12-07)
# Central schemes listed on the National Scholarship Portal. Unlike the MahaDBT schemes,
# the rules are quoted directly from the scheme's OFFICIAL GUIDELINE PDF (linked from
# scholarships.gov.in), with its page number, so no separate GR cross-check entry is
# needed (gr_review.yaml covers MahaDBT only). PDFs downloaded once by hand to a scratch
# folder; SHA-256 recorded below so a reviewer can re-download and compare.
NSP_GUIDE = "https://scholarships.gov.in/public/schemeGuidelines/"
AICTE = "All India Council for Technical Education (AICTE)"
NSP_NOTE = (
    "Rules quoted from the scheme's official guideline PDF on the National Scholarship Portal "
    "(scholarships.gov.in), with page numbers. Selection is on merit within the slots; a "
    "'pass' here means only that the encoded conditions are met. Not human-reviewed yet."
)


def g(rid: str, field: str, op: str, value: Any, quote: str, page: int) -> dict[str, Any]:
    """A rule quoted from an NSP guideline page (doc_id is filled in by nsp_scheme())."""
    rule = c(rid, field, op, value, quote, "")
    rule["source"]["page"] = page
    return rule


def nsp_scheme(
    sid: str,
    path: str,
    sha256: str,
    pages: str,
    name: str,
    department: str,
    benefit: str,
    rules: list[dict[str, Any]],
    documents: list[dict[str, Any]],
    unmapped: list[tuple[str, int]],
    groups: list[str],
    levels: list[str],
    open_issues: list[str],
) -> dict[str, Any]:
    doc_id = "nsp_" + sid.removeprefix("in_nsp_")
    url = NSP_GUIDE + path
    for rule in rules:
        _set_doc(rule, doc_id)
    manual_items = []
    for text, page in unmapped:
        item = manual(text, doc_id)
        item["source"]["page"] = page
        manual_items.append(item)
    return {
        "scheme_id": sid,
        "version": 1,
        "status": "approved",
        "synthetic": False,
        "name": {"en": name, "mr": None, "hi": None},
        "department": department,
        "state": "IN",
        "beneficiary_type": ["student"],
        "benefit": {"description": {"en": benefit}, "amount": None, "amount_verified": False},
        "application_window": {"start": None, "end": None},
        "criteria": {"id": "root", "all": rules},
        "required_documents": documents,
        "unmapped_conditions": manual_items,
        "sources": [
            {
                "doc_id": doc_id,
                "url": url,
                "title": f"Official NSP guideline: {name}",
                "sha256": sha256,
            }
        ],
        "extraction": {"method": "manual"},
        "reviewed_by": None,
        "reviewed_at": None,
        "official_link": "https://scholarships.gov.in/",
        "verification": {
            "status": "verified",
            "last_verified": "2026-12-07",
            "source_kind": "guidelines",
            "gr_cross_checked": True,
            "notes": NSP_NOTE,
            "review_level": "gr_checked",
            "lifecycle": "active",
            "human_reviewed": False,
            "gr_refs": [{"doc_id": doc_id, "url": url, "pages": pages, "readability": "text"}],
            "open_issues": open_issues,
        },
        "catalogue": {
            "level": "central",
            "portal": "NSP",
            "target_groups": groups,
            "education_levels": levels,
        },
    }


def _aicte(kind: str, level: str, path: str, sha256: str, girls: bool) -> dict[str, Any]:
    """AICTE Pragati (girls) and Saksham (disability) share one guideline layout."""
    cap = level.capitalize()
    admitted = (
        f"admitted to First year of {cap} level course OR Second year of {cap} level "
        "course through lateral entry in any of the AICTE approved Institution"
    )
    rules = [
        g(
            "level",
            "course_level",
            "==",
            "ug" if level == "degree" else "diploma",
            admitted,
            2,
        ),
        g("year", "course_year", "in", [1, 2], admitted, 2),
        g("aicte", "institution_recognised", "==", True, admitted, 2),
        g(
            "income",
            "annual_family_income",
            "<=",
            800000,
            "Family income from all sources should not be more than Rs. 8 lakh per annum",
            2,
        ),
    ]
    if girls:
        rules.insert(
            0, g("girl", "gender", "==", "female", f"The girl candidate should be {admitted}", 2)
        )
        other_page, gap_page = 4, 4
        two = "girl" if level == "degree" else "girls"  # wording differs per PDF
        unmapped = [
            (f"Maximum two {two} child per family are eligible.", 2),
            (
                "The selection of candidate will be carried out solely on the basis of merit of qualifying examination",
                3,
            ),
            (
                "Student failing to get promoted to the next class/ level would forfeit the scholarship.",
                4,
            ),
        ]
        sid = f"in_nsp_aicte_pragati_{level}"
        name = f"AICTE - Pragati Scholarship Scheme for Girl Students (Technical {cap})"
        groups = ["girls", "technical"]
        years = "4" if level == "degree" else "3"
    else:
        rules.insert(
            0,
            g(
                "disability",
                "disability_percentage",
                ">=",
                40,
                "Specially-abled student, having disability of not less than 40%.",
                2,
            ),
        )
        other_page, gap_page = 3, 3
        unmapped = [
            (
                "If a candidate failed/ drop out in subsequent year, she/ he will not be eligible for further scholarship.",
                3,
            ),
        ]
        sid = f"in_nsp_aicte_saksham_{level}"
        name = f"AICTE - Saksham Scholarship Scheme for Specially Abled Students (Technical {cap})"
        groups = ["persons with disability", "technical"]
        years = "4" if level == "degree" else "3"
    rules.append(
        g(
            "other",
            "availing_other_scholarship",
            "==",
            False,
            "The grant of scholarship is subject to the condition that the student does not receive any financial assistance in shape of scholarship/any emoluments, salary, stipend etc.",
            other_page,
        )
    )
    unmapped += [
        (
            f"The gap period between the year of passing the qualifying examination and the session of admission in {level} course should not be more than two years.",
            gap_page,
        ),
    ]
    benefit = (
        f"Rs. 50,000 per annum for every year of study (maximum {years} years for first-year "
        "admissions, one year less for lateral entry), lump sum towards college fee, computer, "
        "books, equipment etc."
    )
    documents = [
        doc(
            "income_certificate",
            note="Valid income certificate issued by the State / UT Government",
        ),
        doc("marksheet", note="Qualifying examination mark sheet"),
        doc("bonafide_certificate", note="Admission in an AICTE-approved institution"),
    ]
    if not girls:
        documents.append(doc("disability_certificate", note="Disability of not less than 40%"))
    return nsp_scheme(
        sid,
        path,
        sha256,
        "2-4",
        name,
        AICTE,
        benefit,
        rules,
        documents,
        unmapped,
        groups,
        [("ug" if level == "degree" else "diploma")],
        [
            "The guideline on NSP is dated July 2020 (AY 2020-21); a newer AICTE guideline may exist. Check before relying on it.",
            "First-year (or lateral second-year) admission rule: renewal students in later years are not covered by this pre-check.",
        ],
    )


SCHEMES += [
    nsp_scheme(
        "in_nsp_csss",
        "CSSS_GUIDLINES_07022024_updated.pdf",
        "0c9e2041dd1b66b4ae0104fdb963c477acae517f183775f0880749ce4812c31b",
        "1-3",
        "PM-USP Central Sector Scheme of Scholarship for College and University Students (CSSS)",
        "Ministry of Education, Department of Higher Education",
        "Rs 12,000 per annum at graduation level (first three years) and Rs 20,000 per annum at post-graduation level; 4th/5th year of professional courses Rs 20,000 (from FY 2022-23).",
        [
            g(
                "level",
                "course_level",
                "in",
                ["ug", "pg"],
                "Pursuing regular degree courses and not correspondence or distance mode or pursuing Diploma courses;",
                2,
            ),
            g(
                "mode",
                "course_mode",
                "==",
                "regular",
                "Pursuing regular degree courses and not correspondence or distance mode or pursuing Diploma courses;",
                2,
            ),
            g(
                "recognised",
                "institution_recognised",
                "==",
                True,
                "Pursuing courses at colleges/institutions recognized by All India Council for Technical Education and respective Regulatory Bodies concerned;",
                2,
            ),
            g(
                "other",
                "availing_other_scholarship",
                "==",
                False,
                "Not availing benefit of any other merit scholarship schemes, State run scholarship schemes, fee waiver, reimbursement scheme.",
                2,
            ),
            g(
                "income",
                "annual_family_income",
                "<=",
                450000,
                "Students with gross parental/family income upto ₹ 4.5 lakh per annum are eligible for scholarship under the scheme.",
                2,
            ),
        ],
        [
            doc("income_certificate", note="Required only for fresh applicants"),
            doc("marksheet", note="Class XII marksheet (fresh); annual exam marks for renewal"),
        ],
        [
            (
                "Students who are above 80th percentile of successful candidates in the relevant stream from the respective Board of Examination in Class XII of 10+2 pattern or equivalent;",
                1,
            ),
            (
                "For renewal of scholarship in each year of study, besides getting at least 50% marks in the Annual Examination, maintenance of adequate attendance of at least 75%, will also be the criteria.",
                2,
            ),
        ],
        ["merit", "all categories"],
        ["ug", "pg"],
        [
            "The 80th-percentile condition (Class XII board result) cannot be checked from the profile: manual check.",
            "Maharashtra slots: the state's share is fixed by the board-wise allocation (guideline para 3); not modelled.",
        ],
    ),
    _aicte(
        "pragati",
        "degree",
        "AICTE/AICTE_2010_G.pdf",
        "1e493333bc25f9adf9192624a0f92104845f5c5e3b3a00e1ec52af5302a4b10f",
        True,
    ),
    _aicte(
        "pragati",
        "diploma",
        "AICTE/AICTE_2011_G.pdf",
        "b08078fff7f6f35f67422ebe5314e13ac2fcdaba3d3b5b5ad68f6d618eb57dd2",
        True,
    ),
    _aicte(
        "saksham",
        "degree",
        "AICTE/AICTE_2012_G.pdf",
        "06ebed9e50a47ae76cba985ddde78cd65f19f2193b0e4c9c164fff529580474c",
        False,
    ),
    _aicte(
        "saksham",
        "diploma",
        "AICTE/AICTE_2013_G.pdf",
        "8f9178c2c2a6b3dcc45dd30fd296bcf9c5e6316bbae8745a7b4323ad4b4d8b2a",
        False,
    ),
]


# ---- NSP batch 2 (2026-12-07): the remaining NSP guidelines. Quotes are verbatim from the
# ---- PDF text layer (OCR noise such as "Govemment" kept as printed), with page numbers.
DEPWD = "Department of Empowerment of Persons with Disabilities (DEPwD)"
SJE = "Department of Social Justice & Empowerment"
# OBC/EBC/DNT is a central list; SC, ST and NB are clearly outside it.
NOT_CENTRAL_OBC = ["SC", "ST", "NB"]
DEPWD_PATH = "DEPDGuidelines_1.pdf"
DEPWD_SHA = "2f4a1e8a7d453cf049092960d0f5df950cccbc382f224db0a1503cf714ca6171"
BENCHMARK = (
    "All the components of scholarships are open to students with benchmark disability "
    "i.e. 40% or more disability"
)
DEPWD_ONE = "A scholarship holder under this scheme will not avail any other scholarship/stipend."
DEPWD_MANUAL = [
    (
        "Not more than two children with disabilities of the same parents will be entitled to receive benefits of the scheme.",
        5,
    ),
    ("UDID/UDID enrollment", 5),
    (
        "Scholarship for studying in any class will be available for only one year. If a student has to repeat a class, she/he would not get scholarship for that class for a second (or a subsequent) year.",
        5,
    ),
]
DEPWD_DOCS = [
    doc("disability_certificate", note="Valid certificate of benchmark disability (40% or more)"),
    doc("income_certificate"),
    doc("bonafide_certificate"),
    doc("marksheet", note="Previous class / qualifying examination"),
]
DEPWD_ISSUES = [
    "One guideline covers all DEPwD scholarship components; slots are fixed and selection is on merit."
]
NOTIFIED = (
    "having secured admission in a full-time prescribed course in any of the notified institutions"
)


def _swanath(level: str, path: str) -> dict[str, Any]:
    """AICTE Swanath: one guideline for degree and diploma (the two NSP PDFs are identical)."""
    studying = (
        "The candidate should be currently studying in the AICTE Approved institutions and "
        "courses at Degree/ Diploma level in regular mode (in 1st /2nd / 3rd /4th year)."
    )
    return nsp_scheme(
        f"in_nsp_aicte_swanath_{level}",
        path,
        "d9986d39167b660b814f871feca5b0accbc8ce08b6a7f95f7c5a07e4c8f6ee04",
        "2",
        f"AICTE - Swanath Scholarship Scheme (Technical {level.capitalize()})",
        AICTE,
        "Rs. 50,000 per annum for every year of study (maximum 4 years for degree, 3 years for "
        "diploma; reduced for students already in a later year), lump sum towards college fee, "
        "computer, books, equipment etc.",
        [
            g(
                "hardship",
                "swanath_hardship_category",
                "==",
                True,
                "The candidate should be from any one of the following categories:",
                2,
            ),
            g("level", "course_level", "==", "ug" if level == "degree" else "diploma", studying, 2),
            g("aicte", "institution_recognised", "==", True, studying, 2),
            g("mode", "course_mode", "==", "regular", studying, 2),
            g("year", "course_year", "in", [1, 2, 3, 4], studying, 2),
            g(
                "income",
                "annual_family_income",
                "<=",
                800000,
                "Family income from all sources should not be more than Rs. 8 lakh per annum during the financial year of the application.",
                2,
            ),
            g(
                "other",
                "availing_other_scholarship",
                "==",
                False,
                "The candidate should NOT be Recipient of any of the Central Govt. / State Govt. / AICTE Sponsored scholarships.",
                2,
            ),
        ],
        [
            doc(
                "income_certificate",
                note="Valid income certificate issued by the State / UT Government",
            ),
            doc(
                "bonafide_certificate", note="Studying in an AICTE-approved institution and course"
            ),
            doc(
                "father_death_certificate",
                mandatory=False,
                note="Orphan / parent died due to Covid-19 (as applicable)",
            ),
        ],
        [
            ("Orphan", 2),
            ("Either or both parents died due to Covid 19", 2),
            (
                "Wards of Armed Forces and Central Paramilitary Forces martyred in action (Shaheed)",
                2,
            ),
            (
                "Parent is suffering from critical life threatening disease (Like Cancer etc.)/ Died or severely disabled (above 80%) in accident (as per RPwD Act 2016)",
                2,
            ),
        ],
        ["orphans", "wards of martyrs", "technical"],
        ["ug" if level == "degree" else "diploma"],
        [
            "The candidate must be in ONE of the four listed categories (orphan; parent died of Covid-19; ward of a martyred soldier; parent with a critical illness or severe disability). The profile asks one yes/no question (swanath_hardship_category); which category applies is checked with the documents.",
            "The NSP lists degree and diploma separately, but both PDFs are the same combined guideline.",
        ],
    )


SCHEMES += [
    nsp_scheme(
        "in_nsp_nmmss",
        "NMMSSGuidelines.pdf",
        "dd3f648c52bf7971dbab71953f4818a43fefb199fd2922bc0320ed185b10e61c",
        "1, 4-7",
        "National Means-cum-Merit Scholarship (NMMSS)",
        "Ministry of Education, Department of School Education & Literacy",
        "Rs. 12,000 per annum (Rs. 1,000 per month) from class IX, continued up to class XII subject to the renewal conditions.",
        [
            g(
                "income",
                "annual_family_income",
                "<=",
                350000,
                "meritorious students whose parental income is not more than { 3,50,000/- per annum from all sources",
                4,
            ),
            g(
                "school",
                "institution_type",
                "in",
                ["government", "aided"],
                "This scholarship will be provided on yearly basis to the students studying as regular students and entering in class IX in a Govemment, Govemment-aided, local body schools.",
                4,
            ),
            g(
                "mode",
                "course_mode",
                "==",
                "regular",
                "This scholarship will be provided on yearly basis to the students studying as regular students and entering in class IX in a Govemment, Govemment-aided, local body schools.",
                4,
            ),
            g(
                "level",
                "course_level",
                "in",
                ["pre_matric", "ssc", "hsc"],
                "The scholarship at the Secondary and Higher Secondary stage or equivalent classes IX to XII is payable for a maximum period of four years for studies in India only.",
                7,
            ),
        ],
        [
            doc("income_certificate"),
            doc("marksheet", note="Class VIII result (fresh); class X result for renewal at XI"),
            doc(
                "bonafide_certificate",
                note="Regular student of a government / aided / local body school",
            ),
            doc("caste_certificate", mandatory=False, note="Only for the SC/ST relaxation"),
        ],
        [
            (
                "A separate examination shall be conducted by the State GovemmentsAjT Administrations for selection of students for the award of the National Means-cum-Merit Scholarships in the States/UTs.",
                4,
            ),
            (
                "The students must pass both the tests i.e. MAT and sAT with at least 40 % marks in aqgregate taken together for these two tests. For the SC/ST students, this cut offw l be 32% marks.",
                5,
            ),
            (
                "At the time of selection for the award of scholarship the student must have scored at least 55% mark or equivalent grade in class vIII examination. There will be 5 oZ relaxation for SC/ST students.",
                5,
            ),
            (
                'The students studying in "Kendriya vidyalayas and Jawahar Navodaya vidyalayas,, are not entitled to get scholarship under this scheme.',
                4,
            ),
            (
                "A student can avail only one Scholarship under any Central Govemment Scholarship scheme.",
                5,
            ),
            (
                "The awardees should get minimum of 60% marks in class X for continuation of scholarship (relaxable by 5% for SC/sr candidates) in next higher classes.",
                6,
            ),
        ],
        ["merit", "school students", "all categories"],
        ["pre_matric", "ssc", "hsc"],
        [
            "Award depends on the state NMMSS selection exam (MAT + SAT) taken in class VIII; the result is not a profile field.",
            "course_level 'pre_matric' also covers classes below IX; the guideline is for classes IX to XII only.",
            "Local body schools are treated as 'government' in the institution_type field.",
        ],
    ),
    nsp_scheme(
        "in_nsp_ugc_pg",
        "Guidelines_NATIONAL_SCHOLARSHIP_FOR_POSTGRADUATE_STUDIES_UGC_2324.pdf",
        "f27d78ed021e88d910ae2aca039092aacf9e054769e8140f8e8a4b39ec206a47",
        "2-3",
        "National Scholarship for Post Graduate Studies (UGC)",
        "University Grants Commission (UGC)",
        "Rs. 15,000 per month for 10 months a year, for two years of a postgraduate degree in India.",
        [
            g(
                "level",
                "course_level",
                "==",
                "pg",
                "Only the students, who are already admitted in the first year of PG degree programme in an eligible university/college/institution",
                2,
            ),
            g(
                "year",
                "course_year",
                "==",
                1,
                "Only the students, who are already admitted in the first year of PG degree programme in an eligible university/college/institution",
                2,
            ),
            g(
                "age",
                "age",
                "<",
                30,
                "Only students who are below the age of 30 years of age as on the date of admission in the first semester/year of a PG programme are eligible to apply",
                2,
            ),
            g(
                "mode",
                "course_mode",
                "==",
                "regular",
                "The scholarship is available only for students who are admitted to PG degree programme through ‘Regular/Full Time’ mode.",
                3,
            ),
            g(
                "other",
                "availing_other_scholarship",
                "==",
                False,
                "A student is eligible to receive only one scholarship at a time.",
                3,
            ),
        ],
        [
            doc("admission_letter", note="Admission to the first year of a PG degree programme"),
            doc("marksheet", note="Undergraduate degree marks (selection is on all-India merit)"),
            doc("birth_certificate", mandatory=False, note="Proof of age (below 30 at admission)"),
        ],
        [
            (
                "The scholarship is available to the students for the first PG Degree programme only. Students, who have already acquired any postgraduate degree, are not eligible to apply.",
                2,
            ),
            (
                "Universities/Colleges/Institutions included under Section 2(f) of UGC Act, 1956 and having valid accreditation from NAAC.",
                3,
            ),
        ],
        ["merit", "all categories"],
        ["pg"],
        [
            "Age is checked on the evaluation date; the guideline counts it on the date of first-semester admission. Students close to 30 should check manually.",
            "Selection is on all-India merit of the UG result (30% slots for women, filled first by single/twin girl children).",
            "The guideline PDF on NSP is the 2023-24 edition.",
        ],
    ),
    nsp_scheme(
        "in_nsp_yasasvi_school",
        "3061_G.pdf",
        "5c87b27f37145d62e944157609e82d4dfc4c0422e57788dcf3e1b3132831869f",
        "1-2",
        "PM YASASVI Top Class Education in Schools for OBC, EBC and DNT Students",
        SJE + " (Backward Classes)",
        "Tuition fee, hostel fee and other school charges up to Rs. 75,000 per annum (classes 9-10) and Rs. 1,25,000 per annum (classes 11-12).",
        [
            g(
                "category",
                "category",
                "not_in",
                NOT_CENTRAL_OBC,
                "A1l the OBC, EBC and DNT students studying in the Top Class Schools identified as per the modalities of the scheme",
                1,
            ),
            g(
                "income",
                "annual_family_income",
                "<",
                250000,
                "with household annual income of less than Rs. 2.5 lakhs would be eligible for the scheme.",
                1,
            ),
            g(
                "level",
                "course_level",
                "in",
                ["pre_matric", "ssc", "hsc"],
                "by funding their education from Class 9 onwards till they complete Class 12.",
                1,
            ),
        ],
        [
            doc("caste_certificate", note="OBC / EBC / DNT"),
            doc("income_certificate"),
            doc("marksheet", note="Final exam of the previous class (merit list)"),
        ],
        [
            (
                "A1l the OBC, EBC and DNT students studying in the Top Class Schools identified as per the modalities of the scheme",
                1,
            ),
            (
                "There shall be a State-wise merit list for each class for boys and girls separately prepared on the basis of the marks obtained in the final exam of the previous class,",
                1,
            ),
        ],
        ["OBC", "EBC", "DNT"],
        ["pre_matric", "ssc", "hsc"],
        [
            "OBC/EBC/DNT is the central list; the profile's Maharashtra categories do not map one-to-one. The rule only excludes SC, ST and NB; the category itself is a manual check.",
            "The student must already study in a notified 'Top Class School': manual check.",
        ],
    ),
    nsp_scheme(
        "in_nsp_yasasvi_college",
        "ApprovedmodifieddraftofTopClassCollege.pdf",
        "ebf728c2fffb0cf6dfd3a3548b7d0e86951d2491c74602976c484ee03cc9d196",
        "1-2",
        "PM YASASVI Top Class Education in College for OBC, EBC and DNT Students",
        SJE + " (Backward Classes)",
        "Full tuition fee and non-refundable charges (ceiling Rs. 2.00 lakh per annum for private institutions), plus living expenses and books/computer allowance as per the guideline.",
        [
            g(
                "category",
                "category",
                "not_in",
                NOT_CENTRAL_OBC,
                "Those OBC/EBC/DNT students having total annual family income from all sources up to Rs. 2.50 lakh",
                1,
            ),
            g(
                "income",
                "annual_family_income",
                "<=",
                250000,
                "Those OBC/EBC/DNT students having total annual family income from all sources up to Rs. 2.50 lakh",
                1,
            ),
            g("mode", "course_mode", "==", "regular", NOTIFIED, 1),
        ],
        [
            doc("caste_certificate", note="OBC / EBC / DNT"),
            doc("income_certificate"),
            doc("admission_letter", note="Admission in a notified 'Top Class' institution"),
        ],
        [
            (NOTIFIED, 1),
            (
                "The scholarship will be terminated if the student fails to get promoted to the next semester/class.",
                2,
            ),
        ],
        ["OBC", "EBC", "DNT"],
        ["ug", "pg"],
        [
            "OBC/EBC/DNT is the central list; the rule only excludes SC, ST and NB; the category itself is a manual check.",
            "Admission must be in an institution on the notified 'Top Class' list: manual check.",
        ],
    ),
    nsp_scheme(
        "in_nsp_topclass_sc",
        "Top_Class_Education_Scheme_2018.pdf",
        "8b547faa5e8978aeccf07759641d00d2c2214712c277bef95927417479fa9344",
        "1",
        "Top Class Education Scholarship for SC Students",
        SJE,
        "Full tuition fee and non-refundable charges (ceiling Rs. 2.00 lakh per annum for private institutions), plus living expenses and books/computer allowance as per the guideline.",
        [
            g(
                "category",
                "category",
                "==",
                "SC",
                "Those SC students having total annual family income from all sources up to Rs. 8.00 lakh",
                1,
            ),
            g(
                "income",
                "annual_family_income",
                "<=",
                800000,
                "Those SC students having total annual family income from all sources up to Rs. 8.00 lakh",
                1,
            ),
            g("mode", "course_mode", "==", "regular", NOTIFIED, 1),
            g(
                "level",
                "course_level",
                "not_in",
                ["pre_matric", "ssc", "hsc"],
                "The Scheme will cover SC students for pursuing studies beyond 12th class.",
                1,
            ),
        ],
        [
            doc("caste_certificate", note="Scheduled Caste"),
            doc(
                "income_certificate",
                note="Issued by a revenue officer not below the rank of Tehsildar",
            ),
            doc("admission_letter", note="Admission in a notified institution"),
        ],
        [
            (NOTIFIED, 1),
            (
                "Fresh scholarship will be awarded only to 1st year students. Students of 2nd/3rd/4th year will not be eligible for selection for fresh scholarship.",
                1,
            ),
        ],
        ["SC"],
        ["diploma", "ug", "pg", "phd"],
        [
            "Admission must be in an institution on the notified list (Annexure-2): manual check.",
            "The PDF file name says 2018 but the text is headed 'Applicable from 2025-26'.",
        ],
    ),
    nsp_scheme(
        "in_nsp_st_topclass",
        "tribalfellowshipguideline.pdf",
        "038496d08d76dafd333cb553449229b3c69e9a09aed45a36258c7cba0fb58856",
        "4",
        "National Scholarship for Higher Education of ST Students (Top Class)",
        "Ministry of Tribal Affairs",
        "Tuition fee and other charges as per the guideline, for the full duration of the course subject to satisfactory performance.",
        [
            g(
                "category",
                "category",
                "==",
                "ST",
                "ST students who have secured admission in the notified Institutions and courses approved by the Ministry will be eligible for the scholarship under the scheme.",
                4,
            ),
            g(
                "income",
                "annual_family_income",
                "<=",
                600000,
                "The total family income of the student to be eligible for this scholarship from all sources should not exceed Rs.6.0 lakh per annum.",
                4,
            ),
            g(
                "other",
                "availing_other_scholarship",
                "==",
                False,
                "Students availing this scholarship are not eligible to claim benefit of any other scholarship scheme of the Centre/ State Govt. for the same study.",
                4,
            ),
        ],
        [
            doc("caste_certificate", note="Scheduled Tribe"),
            doc("income_certificate"),
            doc("admission_letter", note="Admission in a notified institution and course"),
        ],
        [
            (
                "ST students who have secured admission in the notified Institutions and courses approved by the Ministry will be eligible for the scholarship under the scheme.",
                4,
            ),
        ],
        ["ST"],
        ["ug", "pg"],
        ["Admission must be in a notified institution and course: manual check."],
    ),
    nsp_scheme(
        "in_nsp_pwd_pre_matric",
        DEPWD_PATH,
        DEPWD_SHA,
        "5-7",
        "Pre-Matric Scholarship for Students with Disabilities",
        DEPWD,
        "Maintenance allowance Rs. 800 per month (hostellers) / Rs. 500 per month (day scholars), disability allowance Rs. 2,000-4,000 per annum and book allowance Rs. 1,000 per annum.",
        [
            g("disability", "disability_percentage", ">=", 40, BENCHMARK, 5),
            g(
                "level",
                "course_level",
                "in",
                ["pre_matric", "ssc"],
                "The candidate should be a regular, full time student studying in classes IX or X",
                7,
            ),
            g(
                "mode",
                "course_mode",
                "==",
                "regular",
                "The candidate should be a regular, full time student studying in classes IX or X",
                7,
            ),
            g(
                "income",
                "annual_family_income",
                "<=",
                250000,
                "Pre-Matric IX and X 25,000 (including renewal cases) Rs. 2.5 lakh",
                6,
            ),
            g("other", "availing_other_scholarship", "==", False, DEPWD_ONE, 5),
        ],
        DEPWD_DOCS,
        DEPWD_MANUAL,
        ["persons with disability", "school students"],
        ["pre_matric", "ssc"],
        DEPWD_ISSUES
        + [
            "course_level 'pre_matric' also covers classes below IX; the scheme is for classes IX and X only."
        ],
    ),
    nsp_scheme(
        "in_nsp_pwd_post_matric",
        DEPWD_PATH,
        DEPWD_SHA,
        "5-8",
        "Post-Matric Scholarship for Students with Disabilities",
        DEPWD,
        "Maintenance allowance, disability allowance, book allowance and reimbursement of fees as per the guideline rates.",
        [
            g("disability", "disability_percentage", ">=", 40, BENCHMARK, 5),
            g(
                "level",
                "course_level",
                "in",
                ["hsc", "iti", "diploma", "ug", "pg"],
                "XI, XII, Post- matriculation Diploma/ Certificates, Bachelor’s Degree or Diploma in India, Master’s Degree/ Diploma from any University recognized by UGC/AICTE.",
                6,
            ),
            g(
                "recognised",
                "institution_recognised",
                "==",
                True,
                "Post- Matric Scholarship will be given for study of all recognized post- matriculation or post-secondary courses (upto Master degree level) pursued in recognized institutions/Universities",
                7,
            ),
            g(
                "income",
                "annual_family_income",
                "<=",
                250000,
                "17,000 (including renewal cases) Rs. 2.5 lakh",
                6,
            ),
            g("other", "availing_other_scholarship", "==", False, DEPWD_ONE, 5),
        ],
        DEPWD_DOCS,
        DEPWD_MANUAL
        + [
            (
                "Candidates who after passing one stage of education are studying in the same stage of education in different subject (e.g. B.Com. after B.A. in other subject) will not be eligible.",
                8,
            )
        ],
        ["persons with disability"],
        ["hsc", "iti", "diploma", "ug", "pg"],
        DEPWD_ISSUES,
    ),
    nsp_scheme(
        "in_nsp_pwd_topclass",
        DEPWD_PATH,
        DEPWD_SHA,
        "5-6, 9",
        "Top Class Education Scholarship for Students with Disabilities",
        DEPWD,
        "Reimbursement of admission and tuition fee up to Rs. 1.90 lakh per annum plus allowances as per the guideline.",
        [
            g("disability", "disability_percentage", ">=", 40, BENCHMARK, 5),
            g(
                "level",
                "course_level",
                "in",
                ["ug", "pg"],
                "Graduate and Post- graduate Degree/ Diploma in institutes notified by DEPwD",
                6,
            ),
            g(
                "mode",
                "course_mode",
                "==",
                "regular",
                "Scholarship under this scheme shall not be admissible for pursuing distance- learning/part-time/week-end courses under any stream.",
                9,
            ),
            g(
                "income",
                "annual_family_income",
                "<=",
                800000,
                "300 (including renewal cases) Rs. 8 lakh",
                6,
            ),
            g("other", "availing_other_scholarship", "==", False, DEPWD_ONE, 5),
        ],
        DEPWD_DOCS,
        DEPWD_MANUAL
        + [
            (
                "This is admissible only for pursuing Graduate and Post graduate Degree/Diploma courses in Institutes of Excellence in Education as notified by the Department.",
                9,
            ),
            ("the individual can be awarded only once.", 9),
        ],
        ["persons with disability"],
        ["ug", "pg"],
        DEPWD_ISSUES
        + ["Admission must be in a notified Institute of Excellence (Annexure-I): manual check."],
    ),
    nsp_scheme(
        "in_nsp_icar_nts_ug",
        "GuidelinesforICAR_NTS_Scholarship_3103_3104.pdf",
        "b194bd76f0c9156b300922af888bec2d83b7455059c006c9119a16419d221726",
        "1",
        "ICAR National Talent Scholarship (NTS-UG)",
        "Department of Agricultural Research and Education (ICAR)",
        "Rs. 2,000 per month for Bachelor's and Rs. 3,000 per month for Master's degree students.",
        [
            g(
                "level",
                "course_level",
                "==",
                "ug",
                "Bachelor or Master degre-e programme admined through All India Ent~e Ex.amination (AlEE)",
                1,
            ),
            g(
                "stream",
                "course_stream",
                "==",
                "agriculture",
                "agricultUl't and rel.ted disciplines",
                1,
            ),
            anyof(
                "outside_home_state",
                g(
                    "domicile_other",
                    "domicile_state",
                    "==",
                    "OTHER",
                    "takes IIdmission in the Agricultural Univcnil) located outside their State of domicile.",
                    1,
                ),
                g(
                    "college_outside_mh",
                    "institution_in_maharashtra",
                    "==",
                    False,
                    "takes IIdmission in the Agricultural Univcnil) located outside their State of domicile.",
                    1,
                ),
            ),
            g(
                "other",
                "availing_other_scholarship",
                "==",
                False,
                "Docs not accept any other scholarship during the course of undergraduate study.",
                1,
            ),
        ],
        [
            doc(
                "admission_letter", note="Admission through the ICAR All India Entrance Examination"
            ),
            doc("domicile_certificate"),
        ],
        [
            (
                "Bachelor or Master degre-e programme admined through All India Ent~e Ex.amination (AlEE)",
                1,
            ),
            (
                "Takes up studies on a whole time basis and docs nO( lake up any job even on pan time basis.",
                1,
            ),
        ],
        ["merit", "agriculture"],
        ["ug"],
        [
            "The guideline PDF (2016) is a poor scan; quotes keep the OCR text as printed. Re-read the PDF before relying on it.",
            "NTS-UG is the Bachelor's part of the scheme; the same guideline also covers Master's students.",
            "'Agriculture and related disciplines' (horticulture, fisheries, forestry etc.) is recorded as course_stream 'agriculture'.",
            "Outside-home-state check: a non-Maharashtra domicile passes this rule without checking the college's state.",
        ],
    ),
    nsp_scheme(
        "in_nsp_labour_post_matric",
        "Labour_Ministry_Guidelines_of_scholarhsips%20schemes.pdf",
        "fca84422cc4faf84e6227479d81f4a8e25ffe653552e8c29f146cc52500c0e52",
        "4-6",
        "Financial Assistance for Education to the Wards of Beedi/Cine/IOMC/LSDM Workers - Post Matric",
        "Ministry of Labour & Employment",
        "Rs. 1,000 to Rs. 25,000 per student per year depending on the class/course (DBT).",
        [
            g(
                "worker",
                "parent_listed_worker",
                "==",
                True,
                "माता-पिता में से कोई भी एक, कम से कम छह माह की सेवा के साथ बीड़ी, सिने, आईओएमसी, एलएसडीएम, या अभ्रक कामगार होना चाहिए।",
                4,
            ),
            g(
                "income",
                "annual_family_income",
                "<=",
                252000,
                "पारिवारिक आय की सीमा 21,000 रुपए प्रति माह या 2,52,000 रुपए प्रति वर्ष होगी।",
                4,
            ),
            g(
                "institution",
                "institution_type",
                "in",
                ["government", "aided"],
                "छात्र ने भारत में किसी मान्यता प्राप्त सरकारी/सरकारी-सहायता प्राप्त संस्थान में नियमित प्रवेश लिया होना चाहिए।",
                4,
            ),
            g(
                "mode",
                "course_mode",
                "!=",
                "distance",
                "पत्राचार के माध्यम से अध्ययन करने वाले छात्र इसके पात्र नहीं हैं।",
                4,
            ),
        ],
        [
            doc("income_certificate", note="Issued by the competent district / tehsil authority"),
            doc(
                "bonafide_certificate", note="Regular admission in a government / aided institution"
            ),
        ],
        [
            ("आवेदक द्वारा पिछली अर्हता परीक्षा पहले ही प्रयास में उत्तीर्ण की होनी चाहिए।", 4),
        ],
        ["wards of workers"],
        ["hsc", "iti", "diploma", "ug", "pg"],
        [
            "The guideline text (pages 4-6) is in Hindi; pages 1-3 are images without a text layer and were not read.",
            "The parent's occupation is a yes/no profile answer (parent_listed_worker); the worker identity card is checked with the documents.",
            "One guideline covers pre- and post-matric; the class limits of the post-matric part were not found in the text pages, so course level is not checked.",
        ],
    ),
    nsp_scheme(
        "in_nsp_pmss_railways",
        "MORB_GL.pdf",
        "eadd826d8c734394ab2af4a161fb221b9f3594dde4017490e897c3b760e13f16",
        "2-3",
        "Prime Minister's Scholarship Scheme for the wards of RPF/RPSF (Ministry of Railways)",
        "Ministry of Railways (Railway Board)",
        "Rs. 2,500 per month for male and Rs. 3,000 per month for female students.",
        [
            g(
                "ward",
                "ward_of_rpf_rpsf",
                "==",
                True,
                "It was introduced to encourage higher technical and professional education for the dependent wards of Ex/Serving RPF/RPSF personnel and widows",
                2,
            ),
            g(
                "professional",
                "is_professional_course",
                "==",
                True,
                "Professional Degree Courses like BE, B.Tech, BDS, MBBS, BEd, BBS, BCA, MCA B. Pharma, etc. duly recognized by the respective Government Regulatory Bodies",
                3,
            ),
            g(
                "level",
                "course_level",
                "in",
                ["ug", "pg"],
                "Professional Degree Courses like BE, B.Tech, BDS, MBBS, BEd, BBS, BCA, MCA B. Pharma, etc. duly recognized by the respective Government Regulatory Bodies",
                3,
            ),
            g(
                "mode",
                "course_mode",
                "==",
                "regular",
                "No distance learning course is permitted under this scheme.",
                3,
            ),
            g(
                "meq",
                "previous_marks_percentage",
                ">=",
                60,
                "Students should have secured 60% and above in Minimum Entry Qualification (MEQ) i.e. 12th Std., Diploma/Graduation.",
                3,
            ),
        ],
        [
            doc("marksheet", note="Minimum Entry Qualification (12th / diploma / graduation)"),
            doc("admission_letter"),
        ],
        [
            (
                "The scholarship is admissible for only two wards per family and should be ensured by the beneficiaries as well as by the concerned zonal Railways/RPSF.",
                3,
            ),
            ("Master Degree Courses are not eligible for PMSS except MBA, MCA", 3),
        ],
        ["wards of RPF/RPSF"],
        ["ug", "pg"],
        [
            "Ward/widow of serving or ex-RPF/RPSF personnel is a yes/no profile answer (ward_of_rpf_rpsf); the service record is checked by the Railways.",
            "Only fresh admissions in the application year are eligible; the 2022-23 guideline is the latest on NSP.",
        ],
    ),
    _swanath("degree", "AICTE/AICTE_3039_G.pdf"),
    _swanath("diploma", "AICTE/AICTE_3038_G.pdf"),
]


# ---------------------------------------------------------------------------------------
# GR cross-check (backend/data/gr_review.yaml). The rules above were copied from the
# MahaDBT scheme PAGES. The review read the Government Resolutions themselves; where a GR
# adds or changes a condition, the correction is applied here, citing the GR page and the
# exact clause. Nothing is applied that is not written in the review file.
# ---------------------------------------------------------------------------------------
REVIEW_PATH = ROOT / "backend" / "data" / "gr_review.yaml"
GR_DOC_PREFIX = "mahadbt_pdf_"  # source doc_id of a GR PDF, e.g. mahadbt_pdf_24


def _gr_doc_id(doc: str) -> str:
    """'gr_24' (review file) -> 'mahadbt_pdf_24' (scheme source id)."""
    return GR_DOC_PREFIX + doc.removeprefix("gr_")


def _gr_rule(spec: dict[str, Any], doc_id: str, page: int, quote: str) -> dict[str, Any]:
    """A rule (or an any/all group) from the review file, every leaf citing the GR.

    A leaf may cite its own clause (doc/page/quote); otherwise it uses the correction's.
    """
    for key in ("any", "all"):
        if key in spec:
            return {"id": spec["id"], key: [_gr_rule(n, doc_id, page, quote) for n in spec[key]]}
    leaf_doc = _gr_doc_id(spec["doc"]) if "doc" in spec else doc_id
    rule = c(
        spec["id"], spec["field"], spec["op"], spec["value"], spec.get("quote", quote), leaf_doc
    )
    rule["source"]["page"] = spec.get("page", page)
    return rule


def _leaf_docs(spec: dict[str, Any]) -> set[str]:
    """Documents cited by individual leaves of a correction's rule."""
    found = {spec["doc"]} if "doc" in spec else set()
    for child in spec.get("any", []) + spec.get("all", []):
        found |= _leaf_docs(child)
    return found


def _replace(node: dict[str, Any], target: str, new: dict[str, Any]) -> bool:
    """Replace the child with id `target` anywhere in the criteria tree."""
    for key in ("all", "any"):
        children = node.get(key, [])
        for i, child in enumerate(children):
            if child.get("id") == target:
                children[i] = new
                return True
            if _replace(child, target, new):
                return True
    return False


def apply_gr_review(schemes: list[dict[str, Any]], review: dict[str, Any]) -> None:
    documents = review["documents"]
    for s in schemes:
        if s["catalogue"]["portal"] == "NSP":
            continue  # quoted from the official guideline itself (see nsp_scheme)
        entry = review["schemes"].get(s["scheme_id"])
        if entry is None:
            raise SystemExit(f"{s['scheme_id']}: no entry in {REVIEW_PATH.name}")
        # Every GR the review used becomes a listed source of the scheme.
        used = {ref["doc"] for ref in entry["gr_refs"]} | {
            fix["doc"] for fix in entry["corrections"]
        }
        used |= {d for fix in entry["corrections"] for d in _leaf_docs(fix.get("rule", {}))}
        known = {src["doc_id"] for src in s["sources"]}
        for doc_key in sorted(used):
            doc_id = _gr_doc_id(doc_key)
            if doc_id not in known:
                s["sources"].append(
                    {
                        "doc_id": doc_id,
                        "url": documents[doc_key]["url"],
                        "title": f"Government Resolution PDF {doc_key.removeprefix('gr_')} (MahaDBT)",
                        "sha256": documents[doc_key]["sha256"],
                    }
                )
        for fix in entry["corrections"]:
            doc_id, page = _gr_doc_id(fix["doc"]), fix["page"]
            if fix["action"] == "add_rule":
                s["criteria"]["all"].append(_gr_rule(fix["rule"], doc_id, page, fix["quote"]))
            elif fix["action"] == "replace_rule":
                new = _gr_rule(fix["rule"], doc_id, page, fix["quote"])
                if not _replace(s["criteria"], fix["target"], new):
                    raise SystemExit(f"{s['scheme_id']}: rule {fix['target']} not found")
                # The GR wins over the portal page (owner decision, 2026-12-09): when a GR
                # correction changes which education levels the rule allows, the catalogue's
                # levels (used to decide which questions to ask) follow it. Otherwise an
                # eligible student is hidden as "for another level" (Vidyaniketan: PG).
                if new.get("field") == "course_level" and new.get("op") == "in":
                    s["catalogue"]["education_levels"] = list(new["value"])
            elif fix["action"] == "add_manual":
                item = manual(
                    fix["text"], doc_id, "Stated in the GR; no profile field expresses it"
                )
                item["source"]["page"] = page
                s["unmapped_conditions"].append(item)
            elif fix["action"] == "set_benefit":
                s["benefit"]["description"]["en"] = fix["text"]
            else:
                raise SystemExit(f"{s['scheme_id']}: unknown action {fix['action']}")
        v = s["verification"]
        v["review_level"] = entry["level"]
        v["lifecycle"] = entry["lifecycle"]
        v["human_reviewed"] = review["human_review"] == "signed_off"
        # gr_cross_checked stays the simple yes/no the UI already shows.
        v["gr_cross_checked"] = entry["level"] == "gr_checked"
        v["last_verified"] = str(review["reviewed_on"])
        v["gr_refs"] = [
            {
                "doc_id": _gr_doc_id(ref["doc"]),
                "url": documents[ref["doc"]]["url"],
                "pages": ref["pages"],
                "effective_from": ref.get("effective_from"),
                "readability": documents[ref["doc"]]["readability"],
            }
            for ref in entry["gr_refs"]
        ]
        v["open_issues"] = [*entry["not_verifiable"], *entry["conflicts"]] + (
            [entry["note"]] if entry.get("note") else []
        )
        v["notes"] = (
            "Rules copied from the scheme's MahaDBT 1.0 page, then cross-checked against the "
            f"linked Government Resolution(s) on {review['reviewed_on']} (review level: "
            f"{entry['level']}). Human sign-off: {review['human_review']}. MahaDBT 2.0 "
            "(AY 2026-27 applications) was not compared."
        )


# ---------------------------------------------------------------------------------------
# Education-level rules (journey v2 J1, SPEC_VOICE_ASSISTANT 5.2). The scheme audit lists
# schemes without a course_level rule. A level rule is added ONLY where a quote already
# recorded for that scheme states the level; the new rule reuses that exact quote, page
# and document (copied from the rule named in `from_rule`). Nothing is added from a
# scheme's title or from the catalogue. Schemes not listed here keep no level rule and stay
# hidden from other levels by the relevance filter only (see docs/audits/SCHEME_AUDIT.md).
# ---------------------------------------------------------------------------------------
SCHOOL_LEVELS = ["pre_matric", "ssc"]  # still at school: SSC (10th) not yet passed

LEVEL_RULES: dict[str, dict[str, Any]] = {
    # "admitted for Professional and Technical course (Graduation / Post Graduation Degree)"
    "mh_minority_professional_mcaer": {
        "from_rule": "professional",
        "op": "in",
        "value": ["ug", "pg"],
    },
    # "Student should be passes SSC/equivalent Matric." -> not still at school level
    "mh_sjsa_freeship_sc": {"from_rule": "ssc", "op": "not_in", "value": SCHOOL_LEVELS},
    "mh_sjsa_goi_post_matric_sc": {"from_rule": "ssc", "op": "not_in", "value": SCHOOL_LEVELS},
    # "Minimum 10th Pass" -> not still at school level
    "mh_tdd_goi_post_matric_st": {"from_rule": "ssc", "op": "not_in", "value": SCHOOL_LEVELS},
}


def _find_leaf(node: dict[str, Any], rule_id: str) -> dict[str, Any] | None:
    if node.get("id") == rule_id and "field" in node:
        return node
    for key in ("all", "any"):
        for child in node.get(key, []):
            found = _find_leaf(child, rule_id)
            if found is not None:
                return found
    return None


def apply_level_rules(schemes: list[dict[str, Any]]) -> None:
    by_id = {s["scheme_id"]: s for s in schemes}
    for scheme_id, spec in LEVEL_RULES.items():
        scheme = by_id[scheme_id]
        source_rule = _find_leaf(scheme["criteria"], spec["from_rule"])
        if source_rule is None or not source_rule.get("source", {}).get("quote"):
            raise SystemExit(f"{scheme_id}: rule {spec['from_rule']} with a quote not found")
        if _find_leaf(scheme["criteria"], "level") is not None:
            raise SystemExit(f"{scheme_id}: already has a 'level' rule")
        scheme["criteria"]["all"].append(
            {
                "id": "level",
                "field": "course_level",
                "op": spec["op"],
                "value": spec["value"],
                "source": dict(source_rule["source"]),
            }
        )


# ---------------------------------------------------------------------------------------
# Owner sign-off (backend/data/scheme_signoff.yaml, journey v2 J1). Only schemes the owner
# actually checked are listed; everything else stays "not yet reviewed by a person".
# ---------------------------------------------------------------------------------------
SIGNOFF_PATH = ROOT / "backend" / "data" / "scheme_signoff.yaml"


def apply_signoffs(schemes: list[dict[str, Any]], signoff: dict[str, Any]) -> None:
    by_id = {s["scheme_id"]: s for s in schemes}
    for entry in signoff.get("signoffs") or []:
        scheme = by_id.get(entry["scheme_id"])
        if scheme is None:
            raise SystemExit(f"{SIGNOFF_PATH.name}: unknown scheme {entry['scheme_id']}")
        if not str(entry.get("reviewed_by", "")).strip() or not entry.get("reviewed_on"):
            raise SystemExit(f"{SIGNOFF_PATH.name}: {entry['scheme_id']} needs a name and date")
        v = scheme["verification"]
        v["human_reviewed"] = True
        v["reviewed_by"] = str(entry["reviewed_by"]).strip()
        v["reviewed_on"] = str(entry["reviewed_on"])


def main() -> None:
    import yaml  # only needed here; the backend venv has PyYAML

    apply_gr_review(SCHEMES, yaml.safe_load(REVIEW_PATH.read_text(encoding="utf-8")))
    apply_level_rules(SCHEMES)
    apply_signoffs(SCHEMES, yaml.safe_load(SIGNOFF_PATH.read_text(encoding="utf-8")))
    OUT.mkdir(parents=True, exist_ok=True)
    for s in SCHEMES:
        path = OUT / f"{s['scheme_id']}.json"
        path.write_text(
            json.dumps(s, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
    print(f"Wrote {len(SCHEMES)} real schemes to {OUT}")


if __name__ == "__main__":
    main()
