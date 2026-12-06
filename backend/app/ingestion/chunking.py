"""Split GR text into chunks by section heading (SPEC §6).

A heading is a short line that ends with ":" (e.g. "Eligibility conditions:") or a
numbered/upper-case title line. Each chunk keeps {page, section, lang} metadata so a
quote can always be traced back to its page. A chunk never spans two pages; a section
that continues on the next page simply keeps its section name.
"""

import re
from dataclasses import dataclass

from app.ingestion.parsing import PageText

MAX_HEADING_CHARS = 70
MAX_CHUNK_CHARS = 1500

_NUMBERED = re.compile(r"^(\d+(\.\d+)*[.)]|[A-Z][.)])\s+\S")
_DEVANAGARI = re.compile(r"[\u0900-\u097F]")
_LATIN = re.compile(r"[A-Za-z]")
# Sentence end: . ? ! or the Devanagari danda, followed by space. Not after common
# abbreviations ("Rs. 8,00,000", "No. 12", "Dr. X") so amounts stay in one sentence.
_SENTENCE_END = re.compile(r"(?<!\bRs\.)(?<!\bNo\.)(?<!\bDr\.)(?<!\bSr\.)(?<=[.?!\u0964])\s+")


@dataclass
class Chunk:
    idx: int
    page: int
    section: str | None
    lang: str
    text: str
    method: str


def is_heading(line: str) -> bool:
    if len(line) > MAX_HEADING_CHARS:
        return False
    if line.endswith(":"):
        return True
    return bool(_NUMBERED.match(line)) and len(line.split()) <= 8


def detect_lang(text: str) -> str:
    """Rough script check. Devanagari GRs from Maharashtra are almost always
    Marathi, so Devanagari is tagged "mr" (Hindi text would need a closer look)."""
    deva, latin = len(_DEVANAGARI.findall(text)), len(_LATIN.findall(text))
    return "mr" if deva > latin else "en"


def split_sentences(text: str) -> list[str]:
    flat = " ".join(text.split())
    return [s.strip() for s in _SENTENCE_END.split(flat) if s.strip()]


def chunk_pages(pages: list[PageText]) -> list[Chunk]:
    chunks: list[Chunk] = []
    section: str | None = None
    buffer: list[str] = []

    def flush(page: PageText) -> None:
        text = "\n".join(buffer).strip()
        if text:
            chunks.append(Chunk(len(chunks), page.page, section, detect_lang(text), text,
                                page.method))  # fmt: skip
        buffer.clear()

    for page in pages:
        for line in page.lines:
            if is_heading(line):
                flush(page)
                section = line.rstrip(":").strip()
                continue
            if sum(len(b) for b in buffer) + len(line) > MAX_CHUNK_CHARS:
                flush(page)
            buffer.append(line)
        flush(page)  # chunks never cross a page boundary
    return chunks
