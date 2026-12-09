"""Browser autofill assistant, server side (journey v2 section 6, CLAUDE.md rule 8).

What the extension may fill on a page, and nothing more:
  * only after the student approved the draft and nothing changed since (review gate);
  * only fields recorded for that exact page (portal_recordings.yaml): a recording is
    per host and page. The MOCK portal is recorded by us (we built it); the real
    MahaDBT and NSP pages have no recording yet, so nothing is ever filled there
    until the owner records fields from their own account;
  * only confirmed values (typed / from_document / issuer_signed / derived), never a
    candidate; never a sensitive field (they have no value and are not sent at all).

The student gets a one-time code (8 characters, 5 minutes) in the app and types it
into the extension. The extension exchanges it once for the plan of the page it is on.
Codes live in this process's memory only (one local server).
"""

import secrets
import threading
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, model_validator

from app.applications.service import ApplicationField, Workspace

RECORDINGS_PATH = Path(__file__).parent / "portal_recordings.yaml"
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I
CODE_LENGTH = 8
CODE_MINUTES = 5
FILLABLE_STATUSES = ("typed", "from_document", "issuer_signed", "derived")

# Never recorded, never filled: also enforced again in the extension (fill.js).
NEVER_RECORDED = {
    "aadhaar_number",
    "bank_account_number",
    "password_otp_captcha",
    "declaration",
    "face_authentication",
    "mobile",
    "ifsc_code",
}

Control = Literal["text", "number", "date", "select"]


class RecordedField(BaseModel):
    form_key: str
    selector: str
    control: Control = "text"


class RecordedPage(BaseModel):
    page_id: str
    host: str  # e.g. "localhost:5173"
    path: str  # e.g. "/mock-portal/mahadbt-profile.html"
    portal: str  # MahaDBT | NSP
    scheme_id: str | None = None  # a scheme's own page; None = a shared profile page
    recorded_by: Literal["mock_portal", "owner_confirmed_on_portal"]
    mock: bool
    fields: list[RecordedField]

    @model_validator(mode="after")
    def _never_sensitive(self) -> "RecordedPage":
        # A recording may never point at a field we must not fill (section 6).
        bad = {f.form_key for f in self.fields} & NEVER_RECORDED
        if bad:
            raise ValueError(f"{self.page_id}: sensitive field recorded: {sorted(bad)}")
        return self


class FillItem(BaseModel):
    form_key: str
    selector: str
    control: Control
    value: Any  # the raw value (ISO date, number, choice code, true/false)
    text: str  # how it is shown / typed, e.g. "Female", "Yes"
    value_status: str


class SkippedItem(BaseModel):
    form_key: str
    reason: Literal["no_value", "not_in_this_form", "not_on_this_page"]


class FillPlan(BaseModel):
    scheme_id: str
    page_id: str | None
    mock: bool
    fill: list[FillItem]
    skipped: list[SkippedItem]
    # why nothing can be filled on this page (unknown page, other portal, ...)
    reason: str | None = None


@lru_cache
def load_recordings(path: Path = RECORDINGS_PATH) -> list[RecordedPage]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return [RecordedPage(page_id=pid, **body) for pid, body in (raw.get("pages") or {}).items()]


def find_page(url: str) -> RecordedPage | None:
    parts = urlsplit(url)
    for page in load_recordings():
        if parts.netloc == page.host and parts.path == page.path:
            return page
    return None


# ------------------------------------------------------------------ one-time codes

_codes: dict[str, tuple[int, str, datetime]] = {}
_lock = threading.Lock()


def issue_code(user_id: int, scheme_id: str) -> tuple[str, datetime]:
    code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
    expires = datetime.now(UTC) + timedelta(minutes=CODE_MINUTES)
    with _lock:
        now = datetime.now(UTC)
        for old in [c for c, (_, _, exp) in _codes.items() if exp < now]:
            del _codes[old]
        _codes[code] = (user_id, scheme_id, expires)
    return code, expires


def redeem_code(code: str) -> tuple[int, str] | None:
    """The (user, scheme) of a valid code, which is used up. None if unknown/expired."""
    with _lock:
        entry = _codes.pop(code.strip().upper(), None)
    if entry is None or entry[2] < datetime.now(UTC):
        return None
    return entry[0], entry[1]


# ------------------------------------------------------------------ the plan


def _text(f: ApplicationField, labels: dict[str, Any]) -> str:
    if isinstance(f.value, bool):
        return str(labels["yes"] if f.value else labels["no"])
    by_field = labels["values"].get(f.field, {})
    return str(by_field.get(str(f.value), f.value)) if isinstance(by_field, dict) else str(f.value)


def fill_plan(ws: Workspace, url: str) -> FillPlan:
    from app.applications.sheet import labels  # the same words as the sheet

    page = find_page(url)
    if page is None:
        return FillPlan(
            scheme_id=ws.scheme_id,
            page_id=None,
            mock=False,
            fill=[],
            skipped=[],
            reason="page_not_recorded",
        )
    base = FillPlan(
        scheme_id=ws.scheme_id, page_id=page.page_id, mock=page.mock, fill=[], skipped=[]
    )
    if page.portal != ws.portal:
        return base.model_copy(update={"reason": "other_portal"})
    if page.scheme_id and page.scheme_id != ws.scheme_id:
        return base.model_copy(update={"reason": "other_scheme"})
    if not ws.fill_ready:
        return base.model_copy(update={"reason": "review_needed"})

    recorded = {r.form_key: r for r in page.fields}
    en = labels()["en"]
    fill: list[FillItem] = []
    skipped: list[SkippedItem] = []
    for f in (f for s in ws.sections for f in s.fields):
        key = f.form_key or f.field
        rec = recorded.get(key)
        if rec is None:
            skipped.append(SkippedItem(form_key=key, reason="not_on_this_page"))
            continue
        if f.value in (None, "") or f.value_status not in FILLABLE_STATUSES:
            skipped.append(SkippedItem(form_key=key, reason="no_value"))
            continue
        fill.append(
            FillItem(
                form_key=key,
                selector=rec.selector,
                control=rec.control,
                value=f.value,
                text=_text(f, en),
                value_status=str(f.value_status),
            )
        )
    # recorded on the page but not part of this scheme's form: left alone
    in_form = {f.form_key or f.field for s in ws.sections for f in s.fields}
    skipped += [
        SkippedItem(form_key=k, reason="not_in_this_form") for k in recorded if k not in in_form
    ]
    return base.model_copy(update={"fill": fill, "skipped": skipped})
