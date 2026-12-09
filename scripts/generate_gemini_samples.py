# ruff: noqa: E501  (HTML certificate templates are long data lines)
"""Realistic SYNTHETIC certificates for the real-Gemini document test.

    backend\\.venv\\Scripts\\python.exe scripts\\generate_gemini_samples.py   # 1. HTML + labels
    cd frontend; node scripts/render_samples.mjs                           # 2. PNG + PDF (Edge)
    backend\\.venv\\Scripts\\python.exe scripts\\generate_gemini_samples.py --variants  # 3. photos

Why HTML: Pillow on this machine cannot shape Devanagari (no libraqm), so Marathi text
would be drawn wrongly. The browser shapes it correctly, like a real printed certificate.

Every document is INVENTED (people, numbers, offices) and carries "नमुना / SYNTHETIC
SAMPLE". No genuine certificate is used or stored (CLAUDE.md rule 5). Layouts follow
the public structure of Maharashtra / central certificates: title, certificate number,
issuing office, body text, values (some in a table), round office stamp, signature.

Writes backend/eval/docs_gemini/: <id>.html, <id>.png, <id>.pdf, variants
<id>__<variant>.(jpg|pdf), and labels.json (the printed values, as normalised values).
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "backend" / "eval" / "docs_gemini"

CSS = """
body { margin: 0; background: #fff; }
.page { width: 820px; padding: 46px 56px; box-sizing: border-box; position: relative;
  font-family: 'Nirmala UI', 'Noto Sans Devanagari', Arial, sans-serif; color: #111;
  background: #fbfaf5; border: 1px solid #ccc; }
.gov { text-align: center; font-size: 15px; }
.office { text-align: center; font-weight: 700; font-size: 19px; margin-top: 2px; }
.title { text-align: center; font-weight: 700; font-size: 24px; margin: 16px 0 6px;
  text-decoration: underline; }
.meta { display: flex; justify-content: space-between; font-size: 15px; margin: 10px 0; }
p { font-size: 16.5px; line-height: 1.75; text-align: justify; margin: 8px 0; }
table { border-collapse: collapse; width: 100%; margin: 10px 0; font-size: 15.5px; }
td, th { border: 1px solid #333; padding: 5px 8px; text-align: left; }
.kv td { border: none; padding: 3px 4px; }
.sign { margin-top: 40px; display: flex; justify-content: space-between; align-items: flex-end; }
.sig { font-family: 'Segoe Script', cursive; font-size: 24px; color: #1a2a7a; }
.stamp { width: 150px; height: 150px; border-radius: 50%; border: 4px double rgba(70,40,160,.6);
  color: rgba(70,40,160,.65); display: flex; align-items: center; justify-content: center;
  text-align: center; font-size: 13px; font-weight: 700; transform: rotate(-14deg); padding: 14px;
  box-sizing: border-box; }
.qr { width: 92px; height: 92px; background:
  repeating-linear-gradient(90deg,#000 0 6px,#fff 6px 11px),
  repeating-linear-gradient(0deg,#000 0 5px,#fff 5px 9px); background-blend-mode: difference; }
.sample { position: absolute; top: 8px; right: 12px; font-size: 12px; color: #a00;
  border: 1px solid #a00; padding: 2px 6px; }
.wm { position: absolute; top: 45%; left: 8%; font-size: 64px; color: rgba(200,0,0,.07);
  transform: rotate(-28deg); font-weight: 700; }
"""

SAMPLE = '<div class="sample">नमुना / SYNTHETIC SAMPLE</div><div class="wm">SYNTHETIC SAMPLE</div>'


def page(body: str) -> str:
    return (
        f'<!doctype html><html><head><meta charset="utf-8"><style>{CSS}</style></head>'
        f'<body><div class="page">{SAMPLE}{body}</div></body></html>'
    )


def sign(officer: str, stamp: str) -> str:
    return (
        f'<div class="sign"><div class="qr"></div><div class="stamp">{stamp}</div>'
        f'<div style="text-align:center"><div class="sig">S. K. More</div>{officer}</div></div>'
    )


# id -> (doc_type, language, html, expected normalised values)
DOCS: dict[str, tuple[str, str, str, dict[str, object]]] = {}

DOCS["income_mr"] = (
    "income_certificate",
    "mr",
    page(
        '<div class="gov">महाराष्ट्र शासन</div><div class="office">तहसीलदार कार्यालय, हवेली, जिल्हा पुणे</div>'
        '<div class="title">उत्पन्नाचे प्रमाणपत्र</div>'
        '<div class="meta"><span>प्रमाणपत्र क्रमांक : HVL/उत्प/२०२६/०४८१७</span><span>दिनांक : १८/०५/२०२६</span></div>'
        "<p>प्रमाणित करण्यात येते की, श्री. रमेश दत्तात्रय जाधव, राहणार मु. पो. वाघोली, ता. हवेली, "
        "जि. पुणे यांची मुलगी <b>कु. सायली रमेश जाधव</b> हिच्या कुटुंबाचे सर्व मार्गांनी मिळणारे "
        "वार्षिक उत्पन्न खालीलप्रमाणे आहे.</p>"
        "<table><tr><th>अ. क्र.</th><th>आर्थिक वर्ष</th><th>वार्षिक उत्पन्न (रुपये)</th><th>अक्षरी</th></tr>"
        "<tr><td>१</td><td>२०२३-२४</td><td>१,४२,०००/-</td><td>एक लाख बेचाळीस हजार</td></tr>"
        "<tr><td>२</td><td>२०२४-२५</td><td>१,५६,५००/-</td><td>एक लाख छप्पन हजार पाचशे</td></tr>"
        "<tr><td>३</td><td>२०२५-२६</td><td>१,६८,०००/-</td><td>एक लाख अडुसष्ट हजार</td></tr></table>"
        "<p>सदर प्रमाणपत्र अर्जदाराने सादर केलेल्या तलाठी अहवाल व स्वयंघोषणापत्राच्या आधारे देण्यात येत आहे.</p>"
        + sign("तहसीलदार, हवेली", "तहसीलदार कार्यालय हवेली जि. पुणे")
    ),
    {
        "name": "कु. सायली रमेश जाधव",
        "father_name": "रमेश दत्तात्रय जाधव",
        "district": "पुणे",
        "annual_family_income": 168000,
        "financial_year": "2025-26",
        "issue_date": "2026-05-18",
        "certificate_number": "HVL/उत्प/२०२६/०४८१७",
    },
)

DOCS["income_en"] = (
    "income_certificate",
    "en",
    page(
        '<div class="gov">GOVERNMENT OF MAHARASHTRA</div><div class="office">OFFICE OF THE TAHSILDAR, NASHIK</div>'
        '<div class="title">INCOME CERTIFICATE</div>'
        '<div class="meta"><span>Certificate No.: NSK/INC/2026/112734</span><span>Date: 02/06/2026</span></div>'
        "<p>This is to certify that the annual income of the family of <b>Mr. Aniket Sunil Pawar</b>, "
        "son of Shri Sunil Baburao Pawar, resident of Satpur, Taluka and District Nashik, from all "
        "sources for the financial year <b>2025-26</b> is <b>Rs. 3,25,000/- (Rupees Three Lakh "
        "Twenty Five Thousand only)</b>.</p>"
        "<p>This certificate is issued on the basis of the report of the Talathi and the "
        "self-declaration of the applicant, for the purpose of scholarship.</p>"
        + sign("Tahsildar, Nashik", "TAHSILDAR OFFICE NASHIK")
    ),
    {
        "name": "Mr. Aniket Sunil Pawar",
        "father_name": "Sunil Baburao Pawar",
        "district": "Nashik",
        "annual_family_income": 325000,
        "financial_year": "2025-26",
        "issue_date": "2026-06-02",
        "certificate_number": "NSK/INC/2026/112734",
    },
)

DOCS["income_bi"] = (
    "income_certificate",
    "mixed",
    page(
        '<div class="gov">महाराष्ट्र शासन / Government of Maharashtra</div>'
        '<div class="office">तहसील कार्यालय, कराड / Tahsil Office, Karad</div>'
        '<div class="title">उत्पन्नाचा दाखला / Income Certificate</div>'
        '<table class="kv"><tr><td>दाखला क्र. / Certificate No.</td><td>: KRD-2026-INC-55301</td></tr>'
        "<tr><td>अर्जदाराचे नाव / Applicant</td><td>: Pooja Vijay Shinde</td></tr>"
        "<tr><td>वडिलांचे नाव / Father</td><td>: Vijay Maruti Shinde</td></tr>"
        "<tr><td>पत्ता / Address</td><td>: Malkapur, Tal. Karad, Dist. Satara</td></tr>"
        "<tr><td>आर्थिक वर्ष / Financial Year</td><td>: 2025-2026</td></tr>"
        "<tr><td>वार्षिक उत्पन्न / Annual Income</td><td>: रु. 7,80,000/- (सात लाख ऐंशी हजार)</td></tr>"
        "<tr><td>दिनांक / Date</td><td>: 11-04-2026</td></tr></table>"
        "<p>वरील माहिती अर्जदाराने सादर केलेल्या कागदपत्रांवरून प्रमाणित करण्यात येत आहे.</p>"
        + sign("नायब तहसीलदार, कराड", "तहसील कार्यालय कराड")
    ),
    {
        "name": "Pooja Vijay Shinde",
        "father_name": "Vijay Maruti Shinde",
        "district": "Satara",
        "annual_family_income": 780000,
        "financial_year": "2025-26",
        "issue_date": "2026-04-11",
        "certificate_number": "KRD-2026-INC-55301",
    },
)

DOCS["caste_mr"] = (
    "caste_certificate",
    "mr",
    page(
        '<div class="gov">महाराष्ट्र शासन</div><div class="office">उपविभागीय अधिकारी, मावळ उपविभाग, पुणे</div>'
        '<div class="title">जातीचे प्रमाणपत्र</div>'
        '<div class="meta"><span>क्रमांक : SDO/MVL/जात/२०२४/७७२१</span><span>दिनांक : ०९/०८/२०२४</span></div>'
        "<p>प्रमाणित करण्यात येते की, <b>कु. सायली रमेश जाधव</b>, श्री. रमेश दत्तात्रय जाधव यांची मुलगी, "
        "राहणार वाघोली, तालुका हवेली, जिल्हा पुणे, महाराष्ट्र राज्य, या <b>कुणबी</b> जातीच्या असून "
        "ही जात शासन निर्णयानुसार <b>इतर मागास वर्ग (OBC)</b> म्हणून मान्यताप्राप्त आहे.</p>"
        "<p>हे प्रमाणपत्र महाराष्ट्र अनुसूचित जाती, अनुसूचित जमाती, विमुक्त जाती, भटक्या जमाती, "
        "इतर मागासवर्ग व विशेष मागास प्रवर्ग (जातीचे प्रमाणपत्र देण्याचे व त्याच्या पडताळणीचे "
        "विनियमन) अधिनियम, २००० अन्वये देण्यात येत आहे.</p>"
        + sign("उपविभागीय अधिकारी, मावळ", "उपविभागीय अधिकारी कार्यालय मावळ")
    ),
    {
        "name": "कु. सायली रमेश जाधव",
        "father_name": "रमेश दत्तात्रय जाधव",
        "caste": "कुणबी",
        "category": "OBC",
        "district": "पुणे",
        "issue_date": "2024-08-09",
        "certificate_number": "SDO/MVL/जात/२०२४/७७२१",
    },
)

DOCS["caste_validity_en"] = (
    "caste_validity_certificate",
    "en",
    page(
        '<div class="gov">GOVERNMENT OF MAHARASHTRA</div>'
        '<div class="office">DISTRICT CASTE CERTIFICATE SCRUTINY COMMITTEE, PUNE</div>'
        '<div class="title">CASTE VALIDITY CERTIFICATE</div>'
        '<div class="meta"><span>No.: DCVC/PN/2025/OBC/19044</span><span>Date: 21/01/2025</span></div>'
        "<p>The Committee has verified the caste claim of <b>Kum. Sayali Ramesh Jadhav</b>, "
        "resident of Wagholi, Taluka Haveli, District Pune, and it is hereby certified that her "
        "claim of belonging to <b>Kunbi</b> caste, which is included in the <b>Other Backward "
        "Class (OBC)</b> category, is VALID.</p>"
        + sign("Member Secretary", "SCRUTINY COMMITTEE PUNE")
    ),
    {
        "name": "Kum. Sayali Ramesh Jadhav",
        "caste": "Kunbi",
        "category": "OBC",
        "issue_date": "2025-01-21",
        "certificate_number": "DCVC/PN/2025/OBC/19044",
    },
)

DOCS["domicile_mr"] = (
    "domicile_certificate",
    "mr",
    page(
        '<div class="gov">महाराष्ट्र शासन</div><div class="office">तहसीलदार कार्यालय, हवेली, जिल्हा पुणे</div>'
        '<div class="title">वय, राष्ट्रीयत्व व अधिवास प्रमाणपत्र</div>'
        '<div class="meta"><span>प्रमाणपत्र क्र. : HVL/अधि/२०२५/३३०९८</span><span>दिनांक : १४/०७/२०२५</span></div>'
        "<p>प्रमाणित करण्यात येते की, <b>कु. सायली रमेश जाधव</b>, जन्म दिनांक <b>२३/११/२००६</b>, "
        "राहणार वाघोली, तालुका हवेली, जिल्हा <b>पुणे</b>, या भारताच्या नागरिक असून "
        "<b>महाराष्ट्र राज्याच्या</b> अधिवासी आहेत. त्या दिनांक ०१/०६/२००६ पासून महाराष्ट्रात "
        "वास्तव्यास आहेत.</p>" + sign("तहसीलदार, हवेली", "तहसीलदार कार्यालय हवेली")
    ),
    {
        "name": "कु. सायली रमेश जाधव",
        "date_of_birth": "2006-11-23",
        "domicile_state": "MH",
        "district": "पुणे",
        "issue_date": "2025-07-14",
        "certificate_number": "HVL/अधि/२०२५/३३०९८",
    },
)

DOCS["ncl_mr"] = (
    "non_creamy_layer_certificate",
    "mr",
    page(
        '<div class="gov">महाराष्ट्र शासन</div><div class="office">उपविभागीय अधिकारी, पुणे शहर</div>'
        '<div class="title">नॉन-क्रिमीलेअर प्रमाणपत्र</div>'
        '<div class="meta"><span>क्रमांक : SDO/PNC/NCL/२०२६/१२०८४</span><span>दिनांक : ०५/०५/२०२६</span></div>'
        "<p>प्रमाणित करण्यात येते की, <b>कु. सायली रमेश जाधव</b>, राहणार वाघोली, ता. हवेली, जि. पुणे, "
        "या <b>कुणबी</b> जातीच्या असून ही जात <b>इतर मागास वर्ग</b> प्रवर्गात मोडते. "
        "अर्जदाराच्या कुटुंबाचे आर्थिक वर्ष <b>२०२५-२६</b> मधील एकूण वार्षिक उत्पन्न "
        "रु. ८ लाखापेक्षा कमी असल्याने अर्जदार उन्नत व प्रगत गटात (क्रिमीलेअर) मोडत नाही.</p>"
        "<p>सदर प्रमाणपत्र दिनांक <b>३१/०३/२०२९</b> पर्यंत वैध राहील.</p>"
        + sign("उपविभागीय अधिकारी, पुणे शहर", "उपविभागीय अधिकारी पुणे शहर")
    ),
    {
        "name": "कु. सायली रमेश जाधव",
        "caste": "कुणबी",
        "category": "OBC",
        "financial_year": "2025-26",
        "issue_date": "2026-05-05",
        "expiry_date": "2029-03-31",
        "certificate_number": "SDO/PNC/NCL/२०२६/१२०८४",
    },
)

DOCS["ews_en"] = (
    "ews_certificate",
    "en",
    page(
        '<div class="gov">GOVERNMENT OF MAHARASHTRA</div><div class="office">OFFICE OF THE TAHSILDAR, KOTHRUD, PUNE</div>'
        '<div class="title">INCOME &amp; ASSET CERTIFICATE TO BE PRODUCED BY<br>ECONOMICALLY WEAKER SECTIONS</div>'
        '<div class="meta"><span>Certificate No.: KTH/EWS/2026/04412</span><span>Date: 28/04/2026</span></div>'
        "<p>This is to certify that <b>Shri Rohan Anil Kulkarni</b>, son of Shri Anil Madhav "
        "Kulkarni, permanent resident of Kothrud, District Pune, State Maharashtra, belongs to the "
        "<b>Economically Weaker Sections</b>, since the gross annual income of his family is "
        "below Rs. 8 lakh (Rupees Eight Lakh only) for the financial year <b>2025-26</b>. "
        "His family's gross annual income is <b>Rs. 6,10,000/-</b>.</p>"
        "<p>This certificate is valid up to <b>31/03/2027</b>.</p>"
        + sign("Tahsildar, Kothrud", "TAHSILDAR KOTHRUD PUNE")
    ),
    {
        "name": "Shri Rohan Anil Kulkarni",
        "category": "EWS",
        "annual_family_income": 610000,
        "financial_year": "2025-26",
        "issue_date": "2026-04-28",
        "expiry_date": "2027-03-31",
        "certificate_number": "KTH/EWS/2026/04412",
    },
)

SUBJECTS_SSC = [
    ("मराठी (प्रथम भाषा)", 84),
    ("हिंदी", 79),
    ("इंग्रजी", 81),
    ("गणित", 92),
    ("विज्ञान व तंत्रज्ञान", 88),
    ("सामाजिक शास्त्रे", 86),
]
rows = "".join(f"<tr><td>{s}</td><td>100</td><td>{m}</td></tr>" for s, m in SUBJECTS_SSC)
DOCS["ssc_mr"] = (
    "marksheet",
    "mixed",
    page(
        '<div class="office">महाराष्ट्र राज्य माध्यमिक व उच्च माध्यमिक शिक्षण मंडळ, पुणे</div>'
        '<div class="gov">Maharashtra State Board of Secondary and Higher Secondary Education</div>'
        '<div class="title">माध्यमिक शालांत प्रमाणपत्र परीक्षा - गुणपत्रिका<br>SSC Examination Statement of Marks, March 2022</div>'
        '<table class="kv"><tr><td>बैठक क्रमांक / Seat No.</td><td>: M 214587</td></tr>'
        "<tr><td>उमेदवाराचे नाव / Candidate's Name</td><td>: JADHAV SAYALI RAMESH</td></tr>"
        "<tr><td>आईचे नाव / Mother's Name</td><td>: SUNITA</td></tr>"
        "<tr><td>जन्म तारीख / Date of Birth</td><td>: 23/11/2006</td></tr></table>"
        f"<table><tr><th>विषय / Subject</th><th>कमाल गुण</th><th>प्राप्त गुण</th></tr>{rows}"
        "<tr><th>एकूण / Total</th><th>600</th><th>510</th></tr></table>"
        "<p><b>टक्केवारी / Percentage : 85.00 %</b> &nbsp; निकाल / Result : PASS - DISTINCTION</p>"
        + sign("विभागीय सचिव, पुणे विभागीय मंडळ", "विभागीय मंडळ पुणे")
    ),
    {
        "name": "JADHAV SAYALI RAMESH",
        "date_of_birth": "2006-11-23",
        "previous_marks_percentage": 85.0,
    },
)

DOCS["hsc_en"] = (
    "marksheet",
    "en",
    page(
        '<div class="office">MAHARASHTRA STATE BOARD OF SECONDARY AND HIGHER SECONDARY EDUCATION, PUNE</div>'
        '<div class="title">HIGHER SECONDARY CERTIFICATE EXAMINATION<br>STATEMENT OF MARKS - FEBRUARY 2024</div>'
        '<table class="kv"><tr><td>Seat No.</td><td>: N 118204</td></tr>'
        "<tr><td>Candidate's Full Name</td><td>: PAWAR ANIKET SUNIL</td></tr>"
        "<tr><td>Stream</td><td>: SCIENCE</td></tr></table>"
        "<table><tr><th>Subject</th><th>Max</th><th>Obtained</th></tr>"
        "<tr><td>English</td><td>100</td><td>72</td></tr><tr><td>Marathi</td><td>100</td><td>80</td></tr>"
        "<tr><td>Mathematics &amp; Statistics</td><td>100</td><td>77</td></tr>"
        "<tr><td>Physics</td><td>100</td><td>69</td></tr><tr><td>Chemistry</td><td>100</td><td>74</td></tr>"
        "<tr><td>Biology</td><td>100</td><td>81</td></tr>"
        "<tr><th>Total</th><th>600</th><th>453</th></tr></table>"
        "<p><b>Percentage: 75.50</b> &nbsp; Result: PASS - FIRST CLASS</p>"
        + sign("Divisional Secretary", "DIVISIONAL BOARD NASHIK")
    ),
    {"name": "PAWAR ANIKET SUNIL", "previous_marks_percentage": 75.5},
)

DOCS["bonafide_en"] = (
    "bonafide_certificate",
    "en",
    page(
        '<div class="office">SHIVNERI COLLEGE OF ENGINEERING (SYNTHETIC), PUNE</div>'
        '<div class="gov">Approved by AICTE | Affiliated to Savitribai Phule Pune University | Govt. Aided</div>'
        '<div class="title">BONAFIDE CERTIFICATE</div>'
        '<div class="meta"><span>Ref. No.: SCOE/BF/2026/0917</span><span>Date: 15/07/2026</span></div>'
        "<p>This is to certify that <b>Miss Sayali Ramesh Jadhav</b> is a bonafide student of this "
        "college, studying in the <b>Second Year of B.E. (Computer Engineering)</b> for the "
        "academic year 2026-27. Her conduct is good.</p>"
        "<p>This certificate is issued on her request for the purpose of scholarship.</p>"
        + sign("Principal", "PRINCIPAL SCOE PUNE")
    ),
    {
        "name": "Miss Sayali Ramesh Jadhav",
        "course_level": "ug",
        "course_stream": "engineering",
        "course_year": 2,
        "institution_type": "aided",
        "issue_date": "2026-07-15",
    },
)

DOCS["admission_en"] = (
    "admission_letter",
    "en",
    page(
        '<div class="office">STATE COMMON ENTRANCE TEST CELL, MAHARASHTRA (SYNTHETIC)</div>'
        '<div class="title">PROVISIONAL ADMISSION LETTER - CAP ROUND II</div>'
        '<div class="meta"><span>Application ID: EN26104587</span><span>Date: 08/08/2025</span></div>'
        "<p>Candidate <b>Sayali Ramesh Jadhav</b> has been allotted a seat through the Centralised "
        "Admission Process (<b>CAP</b>) in <b>First Year B.E. (Computer Engineering)</b> at "
        "Shivneri College of Engineering, Pune, under the OBC category.</p>"
        "<p>The candidate must report to the institute with original documents before the last date.</p>"
        + sign("Joint Director", "CET CELL MUMBAI")
    ),
    {
        "name": "Sayali Ramesh Jadhav",
        "course_level": "ug",
        "course_stream": "engineering",
        "course_year": 1,
        "admission_type": "cap",
        "issue_date": "2025-08-08",
    },
)

# Variants made from each rendered page (step 3). Income certificates get all of them.
VARIANTS_ALL = ["scan", "photo", "rotated", "lowlight", "scan_pdf"]
VARIANTS_OTHER = ["photo", "scan_pdf"]


def write_html() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    labels = {}
    for doc_id, (doc_type, lang, html, expected) in DOCS.items():
        (OUT / f"{doc_id}.html").write_text(html, encoding="utf-8")
        variants = VARIANTS_ALL if doc_type == "income_certificate" else VARIANTS_OTHER
        labels[doc_id] = {
            "doc_type": doc_type,
            "language": lang,
            "synthetic": True,
            "variants": ["render_png", "render_pdf", *variants],
            "expected": expected,
        }
    (OUT / "labels.json").write_text(json.dumps(labels, ensure_ascii=False, indent=2), "utf-8")
    print(f"wrote {len(DOCS)} HTML documents to {OUT}")


def make_variants() -> None:
    """Phone photo / scan / rotation / low light / scanned (image-only) PDF from <id>.png."""
    import cv2
    import numpy as np
    from PIL import Image

    rng = np.random.default_rng(7)
    labels = json.loads((OUT / "labels.json").read_text("utf-8"))
    for doc_id, label in labels.items():
        src = cv2.imread(str(OUT / f"{doc_id}.png"))
        if src is None:
            raise SystemExit(f"{doc_id}.png missing: run the render step first")
        h, w = src.shape[:2]
        for variant in label["variants"]:
            if variant.startswith("render"):
                continue
            img = src.copy()
            if variant in ("scan", "scan_pdf"):
                # Flatbed scan: slight grey paper, 0.8 degree skew, mild noise.
                img = cv2.convertScaleAbs(img, alpha=0.93, beta=6)
                m = cv2.getRotationMatrix2D((w / 2, h / 2), 0.8, 1.0)
                img = cv2.warpAffine(img, m, (w, h), borderValue=(235, 235, 235))
                img = np.clip(img + rng.normal(0, 4, img.shape), 0, 255).astype(np.uint8)
            if variant in ("photo", "lowlight"):
                # Phone photo on a wooden table: perspective, uneven light, blur, JPEG.
                pad = int(0.08 * w)
                table = np.zeros((h + 2 * pad, w + 2 * pad, 3), np.uint8)
                table[:] = (60, 95, 140)
                table = np.clip(table + rng.normal(0, 10, table.shape), 0, 255).astype(np.uint8)
                corners = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
                jitter = np.float32(
                    [
                        [pad + 40, pad + 25],
                        [pad + w - 10, pad + 55],
                        [pad + w - 45, pad + h - 15],
                        [pad + 5, pad + h - 40],
                    ]
                )
                warp = cv2.getPerspectiveTransform(corners, jitter)
                mask = cv2.warpPerspective(np.full((h, w), 255, np.uint8), warp, table.shape[1::-1])
                paper = cv2.warpPerspective(img, warp, table.shape[1::-1])
                img = np.where(mask[..., None] > 0, paper, table)
                yy, xx = np.mgrid[0 : img.shape[0], 0 : img.shape[1]]
                light = 1.0 - 0.35 * (xx / img.shape[1]) * (yy / img.shape[0])  # shadow corner
                if variant == "lowlight":
                    light = light * 0.55
                img = np.clip(img * light[..., None], 0, 255).astype(np.uint8)
                img = cv2.GaussianBlur(img, (3, 3), 0.9)
            if variant == "rotated":
                img = cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)  # photo taken sideways
            if variant == "scan_pdf":
                rgb = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
                rgb.save(OUT / f"{doc_id}__scan_pdf.pdf", "PDF", resolution=150)
            else:
                quality = 70 if variant in ("photo", "lowlight") else 88
                cv2.imwrite(
                    str(OUT / f"{doc_id}__{variant}.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, quality]
                )
    print("variants written")


if __name__ == "__main__":
    if "--variants" in sys.argv:
        make_variants()
    else:
        write_html()
