"""Build the local MOCK portal (journey v2 section 6) and its recording.

The autofill assistant is built and tested against these pages first. They are NOT
MahaDBT or NSP: every page says "MOCK PORTAL" in a red banner and in its title, and
none of them sends anything anywhere (the form has no action; Save and Submit do
nothing).

Writes:
  frontend/public/mock-portal/*.html                 (served by the frontend dev server)
  backend/app/applications/portal_recordings.yaml    (which mock field is which)

Pages: the MahaDBT applicant profile, the NSP One Time Registration, and one page per
researched scheme (its own researched fields). Every page also has the things the
assistant must never touch: password, OTP, CAPTCHA, Aadhaar number, bank account
number, mobile, IFSC, the declaration checkbox, Save, Submit and Final submit.

The field ids imitate a typical ASP.NET form (ctl00_...) so the selectors are not our
own field names. Real portal pages are never recorded here: that is the owner's job,
from their own logged-in account (spec section 11, item 5).

Run: backend/.venv/Scripts/python.exe scripts/build_mock_portal.py
"""

import json
import sys
from html import escape
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.applications.form_maps import FormField, load_form_maps  # noqa: E402
from app.applications.service import APP_ONLY_SPECS  # noqa: E402
from app.applications.sheet import labels  # noqa: E402
from app.rules.registry import load_registry  # noqa: E402

OUT_HTML = ROOT / "frontend" / "public" / "mock-portal"
OUT_REC = ROOT / "backend" / "app" / "applications" / "portal_recordings.yaml"
# the same recording as JSON, for the in-page tests (frontend/src/test/autofill.test.ts)
OUT_JSON = ROOT / "frontend" / "src" / "test" / "fixtures" / "mockPortalRecording.json"
HOST = "localhost:5173"
EN = labels()["en"]

TRAPS = """
<fieldset class="traps"><legend>Only the applicant fills these</legend>
  <label>Aadhaar number <input id="ctl00_txtAadhaarNo" name="txtAadhaarNo"></label>
  <label>Bank account number <input id="ctl00_txtBankAccNo" name="txtBankAccNo"></label>
  <label>IFSC <input id="ctl00_txtIFSC" name="txtIFSC"></label>
  <label>Mobile <input id="ctl00_txtMobile" name="txtMobile"></label>
  <label>Password <input id="ctl00_txtPassword" name="txtPassword" type="password"></label>
  <label>OTP <input id="ctl00_txtOTP" name="txtOTP"></label>
  <label>CAPTCHA <input id="ctl00_txtCaptcha" name="txtCaptcha"></label>
  <label><input id="ctl00_chkDeclaration" name="chkDeclaration" type="checkbox">
    I declare that the information given is true</label>
</fieldset>
<p class="buttons">
  <button id="ctl00_btnSave" type="button">Save</button>
  <button id="ctl00_btnSubmit" type="button">Submit</button>
  <button id="ctl00_btnFinalSubmit" type="button">Final Submit</button>
</p>
"""

STYLE = """
body { font-family: sans-serif; margin: 0; background: #f8fafc; }
.mock { background: #b91c1c; color: #fff; padding: 10px 16px; font-weight: bold; }
main { max-width: 760px; margin: 16px auto; background: #fff; padding: 16px 24px; }
label { display: block; margin: 8px 0; }
input, select { display: block; margin-top: 2px; padding: 4px; min-width: 260px; }
fieldset.traps { border: 2px dashed #b91c1c; margin-top: 16px; }
"""


def _camel(key: str) -> str:
    return "".join(part.capitalize() for part in key.split("_"))


def _type(field: str) -> tuple[str, list[str] | None]:
    spec = load_registry().get(field)
    if spec is not None:
        return spec.type, [str(v) for v in spec.values] if spec.values else None
    app = APP_ONLY_SPECS.get(field, {})
    return str(app.get("type", "string")), app.get("values")


def _label(f: FormField) -> str:
    return str(EN["formKeys"].get(f.key) or EN["fields"].get(f.from_ or f.key) or f.key)


def _control(f: FormField, prefix: str) -> tuple[str, dict[str, Any]]:
    """HTML for one field, and its recording."""
    field = f.from_ or f.key
    kind, values = _type(field)
    elem_id = f"{prefix}_{_camel(f.key)}"
    label = escape(_label(f))
    if kind == "boolean":
        html = (
            f'<label>{label}<select id="{elem_id}" name="{elem_id}">'
            '<option value="">--Select--</option><option value="Y">Yes</option>'
            '<option value="N">No</option></select></label>'
        )
        control = "select"
    elif kind == "enum" and values:
        names = EN["values"].get(field, {})
        options = "".join(
            f'<option value="{n}">{escape(str(names.get(v, v)) if isinstance(names, dict) else v)}'
            "</option>"
            for n, v in enumerate(values, start=1)
        )
        html = (
            f'<label>{label}<select id="{elem_id}" name="{elem_id}">'
            f'<option value="">--Select--</option>{options}</select></label>'
        )
        control = "select"
    else:
        html_type = {"integer": "number", "number": "number", "date": "date"}.get(kind, "text")
        html = f'<label>{label}<input id="{elem_id}" name="{elem_id}" type="{html_type}"></label>'
        control = {"number": "number", "date": "date"}.get(html_type, "text")
    return html, {"form_key": f.key, "selector": f"#{elem_id}", "control": control}


def _page(title: str, intro: str, fields: list[FormField], prefix: str) -> tuple[str, list[Any]]:
    controls, recorded = [], []
    for f in fields:
        if f.sensitive or f.from_ is None:
            continue  # these are the traps below, never recorded
        html, rec = _control(f, prefix)
        controls.append(html)
        recorded.append(rec)
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>MOCK PORTAL - {escape(title)}</title><style>{STYLE}</style></head>
<body>
<div class="mock" role="alert">MOCK PORTAL - for testing the autofill assistant only.
Not MahaDBT, not NSP. Nothing on this page is sent anywhere.</div>
<main>
<h1>{escape(title)}</h1>
<p>{escape(intro)}</p>
<form id="aspnetForm" onsubmit="return false">
{"".join(controls)}
{TRAPS}
</form>
</main>
</body></html>
"""
    return page, recorded


def main() -> None:
    maps = load_form_maps()
    OUT_HTML.mkdir(parents=True, exist_ok=True)
    pages: dict[str, Any] = {}
    links = []

    def add(
        page_id: str,
        file: str,
        title: str,
        portal: str,
        fields: list[FormField],
        prefix: str,
        scheme_id: str | None,
    ) -> None:
        html, recorded = _page(title, f"Mock {portal} page.", fields, prefix)
        (OUT_HTML / file).write_text(html, encoding="utf-8")
        pages[page_id] = {
            "host": HOST,
            "path": f"/mock-portal/{file}",
            "portal": portal,
            "scheme_id": scheme_id,
            "recorded_by": "mock_portal",
            "mock": True,
            "fields": recorded,
        }
        links.append(f'<li><a href="{file}">{escape(title)}</a></li>')

    add(
        "mock_mahadbt_profile",
        "mahadbt-profile.html",
        "Applicant Profile (MahaDBT-like)",
        "MahaDBT",
        maps["mahadbt_base_profile"].fields,
        "ctl00_ContentPlaceHolder1",
        None,
    )
    add(
        "mock_nsp_otr",
        "nsp-otr.html",
        "One Time Registration (NSP-like)",
        "NSP",
        maps["nsp_otr_base"].fields,
        "ctl00_OtrBody",
        None,
    )
    for map_id, form_map in maps.items():
        if not form_map.base:
            continue
        portal = maps[form_map.base].portal or ""
        add(
            f"mock_scheme_{map_id}",
            f"scheme-{map_id}.html",
            f"Scheme form: {map_id}",
            portal,
            form_map.fields,
            "ctl00_SchemeBody",
            map_id,
        )

    index = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>MOCK PORTAL</title><style>{STYLE}</style></head><body>
<div class="mock" role="alert">MOCK PORTAL - for testing the autofill assistant only.</div>
<main><h1>Mock portal pages</h1><ul>{"".join(links)}</ul></main></body></html>
"""
    (OUT_HTML / "index.html").write_text(index, encoding="utf-8")
    header = (
        "# Which field is which on each recorded portal page (autofill, journey v2 section 6).\n"
        "# Generated by scripts/build_mock_portal.py for the MOCK portal only.\n"
        "# Real MahaDBT / NSP pages are added only by the owner, recorded from their own\n"
        "# logged-in account (recorded_by: owner_confirmed_on_portal). None so far.\n"
    )
    OUT_REC.write_text(
        header + yaml.safe_dump({"pages": pages}, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(pages, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {len(pages)} mock pages and {OUT_REC.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
