"""Issued-document XML -> our Document + fields (SPEC F18).

DigiLocker documents are issued digitally by the authority, so they skip OCR and
get trust=high ("digilocker" method in the profile). Values still go through the
same normalisers as OCR text (dates -> ISO, "Maharashtra" -> MH, ...).
Only the fields our registry expects for that document type are kept.
"""

import hashlib
import xml.etree.ElementTree as ET  # noqa: S405 (DOCTYPE/entities are refused below)
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.documents.extract import DOC_FIELDS
from app.documents.normalize import normalise
from app.models import Document, ExtractedField

# DigiLocker doctype -> our document type
DOCTYPE_MAP = {
    "INCER": "income_certificate",
    "CASTE": "caste_certificate",
    "CVCER": "caste_validity_certificate",
    "DOMCER": "domicile_certificate",
}
GENDER = {"F": "female", "M": "male", "T": "transgender"}


class DigiLockerImportError(Exception):
    pass


def parse_certificate(data: bytes) -> tuple[str, dict[str, str]]:
    """Return (our doc type, raw field values) from one issued-document XML."""
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise DigiLockerImportError("xml_entities_not_allowed")  # no entity tricks (XXE / bombs)
    root = ET.fromstring(data)  # noqa: S314
    doc_type = DOCTYPE_MAP.get(root.get("type", ""))
    if doc_type is None:
        raise DigiLockerImportError("unsupported_document")
    person = root.find("IssuedTo/Person")
    raw: dict[str, str] = {}
    if person is not None:
        raw["name"] = person.get("name", "")
        raw["date_of_birth"] = person.get("dob", "")
        raw["gender"] = GENDER.get(person.get("gender", ""), "")
        address = person.find("Address")
        if address is not None:
            raw["district"] = address.get("district", "")
    raw["issue_date"] = root.get("issueDate", "")
    data_node = root.find("CertificateData")
    child = data_node[0] if data_node is not None and len(data_node) else None
    if child is not None:
        attrs = {
            "annualIncome": "annual_family_income",
            "financialYear": "financial_year",
            "fatherName": "father_name",
            "category": "category",
            "caste": "caste",
            "state": "domicile_state",
        }
        for attr, name in attrs.items():
            if child.get(attr):
                raw[name] = child.get(attr, "")
    allowed = set(DOC_FIELDS.get(doc_type, []))
    return doc_type, {k: v for k, v in raw.items() if v and k in allowed}


def import_xml(db: Session, user_id: int, data: bytes, description: str) -> Document | None:
    """Store one DigiLocker document. Returns None if the same file was imported before."""
    sha = hashlib.sha256(data).hexdigest()
    if db.scalar(select(Document.id).where(Document.user_id == user_id, Document.sha256 == sha)):
        return None
    doc_type, raw = parse_certificate(data)
    doc = Document(
        user_id=user_id,
        status="ready",
        doc_type=doc_type,
        type_confidence=1.0,
        type_method="digilocker",
        source="digilocker",
        trust="high",
        filename=f"{description} (DigiLocker).xml",
        mime="application/xml",
        size_bytes=len(data),
        sha256=sha,
        storage_path=None,  # nothing to keep: the values are below
        page_count=0,
        extract_method="xml",
        confirmed=True,
    )
    for name, text in raw.items():
        value: Any = normalise(name, text)
        doc.fields.append(
            ExtractedField(
                name=name,
                value=value if value is not None else text,
                raw_text=text,
                confidence=1.0,
                page=1,
                bbox=None,
                method="xml",
            )
        )
    db.add(doc)
    db.flush()
    return doc
