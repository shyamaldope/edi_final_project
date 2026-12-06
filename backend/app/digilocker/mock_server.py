"""MOCK DigiLocker (SPEC F18): same steps as the real Requester API, synthetic data.

    GET  /api/mock-digilocker/public/oauth2/1/authorize   consent page (pick a MOCK account)
    POST /api/mock-digilocker/public/oauth2/1/authorize   Allow/Deny -> redirect with ?code
    POST /api/mock-digilocker/public/oauth2/1/token       code + PKCE verifier -> access token
    GET  /api/mock-digilocker/public/oauth2/2/files/issued  list of issued documents
    GET  /api/mock-digilocker/public/oauth2/1/xml/{uri}     one document as XML

The paths follow the layout of the published Requester API; check them against the
current official specification before any real onboarding. Codes and tokens live in
memory (one process, demo only). Only mounted when DIGILOCKER_MODE=mock.
"""

import base64
import hashlib
import html
import secrets
from dataclasses import dataclass
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Form, Header, HTTPException, Query
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from app.rules.profile import financial_year_of

router = APIRouter(prefix="/api/mock-digilocker", tags=["mock-digilocker"])
MOCK_CLIENT_ID = "MOCK_CLIENT"  # the mock accepts only this client id


@dataclass(frozen=True)
class Persona:
    """A synthetic DigiLocker account holder (no real person)."""

    key: str
    name: str
    father: str
    dob: str  # dd-mm-yyyy, as DigiLocker XML prints dates
    gender: str  # M | F
    district: str
    category: str
    caste: str
    income: int


PERSONAS = {
    p.key: p
    for p in [
        Persona("priya", "Priya Sunil Patil", "Sunil Patil", "12-08-2005", "F", "Pune",
                "OBC", "Kunbi", 240000),
        Persona("rahul", "Rahul Ganesh Jadhav", "Ganesh Jadhav", "03-01-2004", "M", "Nashik",
                "SC", "Mahar", 180000),
    ]
}  # fmt: skip
# doctype -> (description, issuer)
DOCTYPES = {
    "INCER": ("Income Certificate", "Demo Tahsil Office (MOCK)"),
    "CASTE": ("Caste Certificate", "Demo Sub-Divisional Office (MOCK)"),
    "CVCER": ("Caste Validity Certificate", "Demo Caste Scrutiny Committee (MOCK)"),
    "DOMCER": ("Domicile Certificate", "Demo Tahsil Office (MOCK)"),
}

_codes: dict[str, tuple[str, str, str]] = {}  # code -> (persona, code_challenge, redirect_uri)
_tokens: dict[str, str] = {}  # access token -> persona


def s256(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


@router.get("/public/oauth2/1/authorize", response_class=HTMLResponse)
def authorize_page(
    response_type: str,
    client_id: str,
    redirect_uri: str,
    state: str,
    code_challenge: str,
    code_challenge_method: str = "S256",
) -> HTMLResponse:
    if client_id != MOCK_CLIENT_ID or response_type != "code" or code_challenge_method != "S256":
        raise HTTPException(400, "invalid_request")
    hidden = "".join(
        f'<input type="hidden" name="{k}" value="{html.escape(v)}">'
        for k, v in {
            "redirect_uri": redirect_uri,
            "state": state,
            "code_challenge": code_challenge,
        }.items()
    )
    options = "".join(
        f'<option value="{p.key}">{html.escape(p.name)} (synthetic)</option>'
        for p in PERSONAS.values()
    )
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>MOCK DigiLocker consent</title>
<style>body{{font-family:sans-serif;max-width:32rem;margin:2rem auto;padding:0 1rem}}
.mock{{background:#fef3c7;border:2px solid #92400e;padding:.75rem;font-weight:bold}}
button,select{{font-size:1rem;min-height:44px;margin:.25rem 0;padding:0 1rem}}</style></head>
<body><p class="mock">MOCK DigiLocker for a student project. Synthetic documents only.
This is NOT the real DigiLocker.</p>
<h1>Share documents?</h1>
<p>"Scheme Document Pre-Check" asks to read your issued documents: income, caste,
caste validity and domicile certificates.</p>
<form method="post">{hidden}
<label for="persona">Mock account</label><br>
<select id="persona" name="persona">{options}</select><br>
<button type="submit" name="decision" value="allow">Allow</button>
<button type="submit" name="decision" value="deny">Deny</button>
</form></body></html>"""
    return HTMLResponse(page)


@router.post("/public/oauth2/1/authorize")
def authorize_decision(
    redirect_uri: Annotated[str, Form()],
    state: Annotated[str, Form()],
    code_challenge: Annotated[str, Form()],
    decision: Annotated[str, Form()],
    persona: Annotated[str, Form()] = "priya",
) -> RedirectResponse:
    sep = "&" if "?" in redirect_uri else "?"
    if decision != "allow" or persona not in PERSONAS:
        return RedirectResponse(f"{redirect_uri}{sep}error=access_denied&state={state}", 303)
    code = secrets.token_urlsafe(16)
    _codes[code] = (persona, code_challenge, redirect_uri)
    return RedirectResponse(f"{redirect_uri}{sep}code={code}&state={state}", 303)


@router.post("/public/oauth2/1/token")
def token(
    grant_type: Annotated[str, Form()],
    code: Annotated[str, Form()],
    client_id: Annotated[str, Form()],
    redirect_uri: Annotated[str, Form()],
    code_verifier: Annotated[str, Form()],
    client_secret: Annotated[str, Form()] = "",
) -> dict[str, object]:
    entry = _codes.pop(code, None)  # a code works once
    if grant_type != "authorization_code" or client_id != MOCK_CLIENT_ID or entry is None:
        raise HTTPException(400, "invalid_grant")
    persona, challenge, expected_redirect = entry
    if redirect_uri != expected_redirect or s256(code_verifier) != challenge:
        raise HTTPException(400, "invalid_grant")  # PKCE check failed
    access = secrets.token_urlsafe(24)
    _tokens[access] = persona
    return {
        "access_token": access,
        "token_type": "Bearer",
        "expires_in": 3600,
        "name": PERSONAS[persona].name,
        "mock": True,
    }


def _persona(authorization: str | None) -> Persona:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "invalid_token")
    key = _tokens.get(authorization.removeprefix("Bearer "))
    if key is None:
        raise HTTPException(401, "invalid_token")
    return PERSONAS[key]


@router.get("/public/oauth2/2/files/issued")
def issued(authorization: Annotated[str | None, Header()] = None) -> dict[str, object]:
    p = _persona(authorization)
    items = [
        {
            "name": f"{desc} (MOCK)",
            "type": "file",
            "mime": "application/xml",
            "uri": f"in.gov.mock-{doctype}-{p.key}",
            "doctype": doctype,
            "description": desc,
            "issuer": issuer,
        }
        for doctype, (desc, issuer) in DOCTYPES.items()
    ]
    return {"items": items, "mock": True}


def certificate_xml(p: Persona, doctype: str, today: date) -> str:
    """Synthetic issued-document XML, modelled on the general layout of DigiLocker
    certificates (Certificate / IssuedBy / IssuedTo / CertificateData)."""
    desc, issuer = DOCTYPES[doctype]
    issue = f"15-04-{today.year if today.month >= 4 else today.year - 1}"
    data = {
        "INCER": f'<IncomeCertificate annualIncome="{p.income}" '
        f'financialYear="{financial_year_of(today)}" fatherName="{p.father}"/>',
        "CASTE": f'<CasteCertificate category="{p.category}" caste="{p.caste}" '
        f'fatherName="{p.father}"/>',
        "CVCER": f'<CasteValidity category="{p.category}" caste="{p.caste}"/>',
        "DOMCER": '<DomicileCertificate state="Maharashtra"/>',
    }[doctype]
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!-- MOCK DigiLocker document: SYNTHETIC data for a student project, not issued by any authority -->
<Certificate name="{desc}" type="{doctype}" number="MOCK-{doctype}-{p.key.upper()}-0001"
             issueDate="{issue}" status="A" mock="true">
  <IssuedBy><Organization name="{issuer}"><Address district="{p.district}" state="Maharashtra"/></Organization></IssuedBy>
  <IssuedTo><Person name="{p.name}" dob="{p.dob}" gender="{p.gender}"><Address district="{p.district}" state="Maharashtra"/></Person></IssuedTo>
  <CertificateData>{data}</CertificateData>
</Certificate>
"""  # noqa: E501


@router.get("/public/oauth2/1/xml/{uri}")
def xml(
    uri: str,
    authorization: Annotated[str | None, Header()] = None,
    today: Annotated[date | None, Query()] = None,
) -> Response:
    p = _persona(authorization)
    doctype = uri.removeprefix("in.gov.mock-").rsplit("-", 1)[0]
    if doctype not in DOCTYPES or not uri.endswith(f"-{p.key}"):
        raise HTTPException(404, "not_found")  # only the account's own documents
    return Response(
        certificate_xml(p, doctype, today or date.today()), media_type="application/xml"
    )
