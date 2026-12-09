"""What each value means, and what a result is based on (journey v2, section 3).

The same four words everywhere (the frontend has the same mapping in
features/results/valueStatus.ts):
  candidate      heard or read, not yet confirmed   (never fed to the engine)
  typed          the student told us                 "You told us"
  from_document  read from a document they confirmed "From your document"
  issuer_signed  Secure QR or DigiLocker signature   "Signature checked"
No value is ever called "verified": this is a pre-check.
"""

from typing import Literal

from app.rules.engine import SchemeResult, TraceNode

ValueStatus = Literal[
    "candidate", "typed", "from_document", "issuer_signed", "derived", "simulated"
]

VALUE_STATUS: dict[str, ValueStatus] = {
    "digilocker": "issuer_signed",
    "qr": "issuer_signed",
    "pdf_text": "from_document",
    "ocr": "from_document",
    "typed": "typed",
    "derived": "derived",
    "simulated": "simulated",
}

BASED_ON_TEXT = {
    "documents": "Based on: your confirmed documents and what you told us",
    "typed": "Based on: what you told us (no confirmed document used yet)",
    "none": "Based on: no answers yet",
}


def value_status(method: str) -> ValueStatus:
    """Unknown methods are never shown as more than "to confirm"."""
    return VALUE_STATUS.get(method, "candidate")


def _leaves(node: TraceNode) -> list[TraceNode]:
    return [node] if node.kind == "condition" else [x for c in node.children for x in _leaves(c)]


def based_on(result: SchemeResult) -> Literal["documents", "typed", "none"]:
    kinds = {value_status(n.value_source.method) for n in _leaves(result.trace) if n.value_source}
    if kinds & {"from_document", "issuer_signed"}:
        return "documents"
    if kinds & {"typed", "derived"}:
        return "typed"
    return "none"
