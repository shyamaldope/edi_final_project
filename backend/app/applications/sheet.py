"""Application pack (journey v2, Step 7): what always works, with or without autofill.

* `sheet_html` / `build_sheet`: a PDF application sheet in English or Marathi. Every
  field of the scheme's form map with the student's value and where it came from,
  split into "fields named on the scheme's official page" and "you enter this on the
  portal", plus the fields only the student may enter (never stored).
* `build_application_pack`: one ZIP with both sheets, the scheme's documents
  resized and clearly named, and a plain-text summary (the fallback).

Labels come from form_labels.json, a copy of the frontend i18n files
(scripts/sync_form_labels.py), so the PDF says what the screen says.
"""

import io
import json
import zipfile
from datetime import date
from functools import lru_cache
from html import escape
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.applications.service import ApplicationField, Workspace
from app.core.config import get_settings
from app.documents.pipeline import page_image
from app.models import Document
from app.results.pack import compress_jpeg
from app.results.report import render_pdf_bytes
from app.results.service import DISCLAIMER

LABELS_PATH = Path(__file__).parent / "form_labels.json"
SHEET_LANGS = ("en", "mr")


@lru_cache
def labels() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(LABELS_PATH.read_text(encoding="utf-8"))
    return data


def _t(lang: str, group: str, key: str, fallback: str | None = None) -> str:
    """Label in `lang`, else English, else the fallback (the key itself)."""
    for code in (lang, "en"):
        value = labels()[code].get(group, {})
        for part in key.split("."):
            value = value.get(part) if isinstance(value, dict) else None
        if isinstance(value, str):
            return value
    return fallback if fallback is not None else key


def field_label(lang: str, f: ApplicationField) -> str:
    return _t(lang, "formKeys", f.form_key or "", _t(lang, "fields", f.field, f.field))


def value_text(lang: str, f: ApplicationField) -> str:
    if f.value is None or f.value == "":
        return ""
    if isinstance(f.value, bool):
        return str(labels()[lang]["yes" if f.value else "no"])
    return _t(lang, "values", f"{f.field}.{f.value}", str(f.value))


def source_text(lang: str, f: ApplicationField) -> str:
    if not f.value_status:
        return ""
    text = _t(lang, "valueStatus", f.value_status)
    if f.document_type:
        text += f" ({_t(lang, 'docTypes', f.document_type, f.document_type)})"
    return text


def _rows(lang: str, fields: list[ApplicationField], with_basis: bool) -> str:
    missing = _t(lang, "sheet", "missing")
    out = []
    for f in fields:
        if f.value is None or f.value == "":
            shown = f"<i>{escape(missing)}</i>"
        else:
            shown = f"<b>{escape(value_text(lang, f))}</b>"
        basis = f"<td class='small'>{escape(f.basis or '')}</td>" if with_basis else ""
        out.append(
            f"<tr><td>{escape(field_label(lang, f))}</td><td>{shown}</td>"
            f"<td class='small'>{escape(source_text(lang, f))}</td>{basis}</tr>"
        )
    return "".join(out)


def _table(lang: str, fields: list[ApplicationField], with_basis: bool) -> str:
    head = (
        f"<tr><th>{escape(_t(lang, 'sheet', 'field'))}</th>"
        f"<th>{escape(_t(lang, 'sheet', 'value'))}</th>"
        f"<th>{escape(_t(lang, 'sheet', 'from'))}</th>"
        + (f"<th>{escape(_t(lang, 'sheet', 'basis'))}</th>" if with_basis else "")
        + "</tr>"
    )
    return f"<table>{head}{_rows(lang, fields, with_basis)}</table>"


def sheet_html(ws: Workspace, student_name: str, lang: str, today: date) -> str:
    def t(key: str) -> str:
        return escape(_t(lang, "sheet", key))

    name = getattr(ws.scheme_name, lang, None) or ws.scheme_name.en
    all_fields = [f for s in ws.sections for f in s.fields]
    official = [f for f in all_fields if not f.on_portal]
    parts = [
        f"<h1>{t('title')}: {escape(name)}</h1>",
        f"<p>{escape(student_name)} &middot; {t('checkedOn')} {today.isoformat()}"
        f" &middot; {t('portal')}: {escape(ws.portal or '-')}</p>",
        f"<p class='small'>{t('link')}: {escape(ws.official_link or '-')}</p>",
        f"<p class='small'>{t('maps')}: "
        + ", ".join(
            escape(_t(lang, "sheet", f"mapNames.{m}", _t(lang, "sheet", "mapNames.researched")))
            for m in ws.form_maps
        )
        + "</p>",
        f"<p class='disclaimer'>{DISCLAIMER}</p>",
        f"<p>{t('intro')}</p>",
    ]
    if official:
        parts += [
            f"<h2>{t('official')}</h2>",
            f"<p class='small'>{t('officialHint')}</p>",
            _table(lang, official, with_basis=True),
        ]
    parts += [f"<h2>{t('onPortal')}</h2>", f"<p class='small'>{t('onPortalHint')}</p>"]
    for section in ws.sections:
        rows = [f for f in section.fields if f.on_portal]
        if rows:
            parts.append(f"<h3>{escape(_t(lang, 'sections', section.key, section.key))}</h3>")
            parts.append(_table(lang, rows, with_basis=False))
    parts += [
        f"<h2>{t('onlyYou')}</h2>",
        f"<p class='small'>{t('onlyYouHint')}</p>",
        "<ul>"
        + "".join(
            f"<li>{escape(_t(lang, 'formKeys', p.form_key, p.form_key))}"
            + ("" if p.sensitive else f" <span class='small'>({t('notCollected')})</span>")
            + "</li>"
            for p in ws.portal_only
        )
        + "</ul>",
        f"<h2>{t('documents')}</h2>",
        "<ul>"
        + "".join(
            f"<li>{escape(_t(lang, 'docTypes', d.type, d.type))}: "
            f"{escape(_t(lang, 'docStatus', d.status, d.status))}</li>"
            for d in ws.documents
            if d.mandatory
        )
        + "</ul>",
        f"<p class='disclaimer'>{DISCLAIMER}</p>",
    ]
    return "".join(parts)


def build_sheet(ws: Workspace, student_name: str, lang: str, today: date) -> bytes:
    return render_pdf_bytes(sheet_html(ws, student_name, lang, today))


def summary_text(ws: Workspace, student_name: str, today: date) -> str:
    """The plain-text fallback (English)."""
    lines = [
        f"APPLICATION SHEET: {ws.scheme_name.en}",
        DISCLAIMER,
        f"{student_name} - prepared on {today.isoformat()} - portal: {ws.portal or '-'}",
        f"Official link: {ws.official_link or '-'}",
        "",
    ]
    for section in ws.sections:
        lines.append(f"[{_t('en', 'sections', section.key, section.key)}]")
        for f in section.fields:
            value = value_text("en", f) or "(missing)"
            where = "official page" if not f.on_portal else "you enter this on the portal"
            source = source_text("en", f) or "-"
            lines.append(f"  {field_label('en', f)}: {value} [{source}; {where}]")
    lines += ["", "Only you enter these on the portal (never stored, or not collected):"]
    lines += [f"  - {_t('en', 'formKeys', p.form_key, p.form_key)}" for p in ws.portal_only]
    lines += ["", DISCLAIMER]
    return "\n".join(lines)


def build_application_pack(
    db: Session, user_id: int, ws: Workspace, student_name: str, today: date
) -> bytes:
    settings = get_settings()
    wanted = {d.type for d in ws.documents}
    docs = db.scalars(
        select(Document)
        .where(Document.user_id == user_id, Document.status == "ready", Document.confirmed)
        .order_by(Document.id)
    ).all()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for lang in SHEET_LANGS:
            archive.writestr(
                f"application-sheet-{lang}.pdf", build_sheet(ws, student_name, lang, today)
            )
        archive.writestr("application-sheet.txt", summary_text(ws, student_name, today))
        number = 0
        for doc in docs:
            if doc.doc_type not in wanted or doc.storage_path is None:
                continue
            number += 1
            page, _ = page_image(doc, 1)
            jpeg = compress_jpeg(page, settings.pack_max_side, settings.pack_max_kb)
            archive.writestr(f"documents/{number:02d}_{doc.doc_type}.jpg", jpeg)
    return buffer.getvalue()
