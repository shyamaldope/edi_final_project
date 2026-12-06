"""Where the passages come from.

* `published_passages(db)`: chunks of GRs that a PUBLISHED scheme cites (users never
  see drafts), with the embeddings stored at ingestion time.
* `synthetic_passages()`: the 8 synthetic GR PDFs parsed and chunked with the same
  ingestion code, without a database (used by the evaluation).
* `scheme_passages(schemes)`: one passage per published scheme (name, benefit,
  rule quotes) for "find me a scheme" search.
"""

from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ingestion.chunking import chunk_pages
from app.ingestion.parsing import parse_pdf
from app.models import Source
from app.rag.search import Passage
from app.rules.dsl import SchemeDSL
from app.schemes.catalog import DATA_DIR, SYNTHETIC_DIR, load_scheme_files

GR_PDF_DIR = DATA_DIR / "synthetic_grs" / "pdf"


def published_passages(db: Session, schemes: list[SchemeDSL]) -> list[Passage]:
    cited = {s.doc_id: scheme.scheme_id for scheme in schemes for s in scheme.sources}
    titles = {scheme.scheme_id: _title(scheme) for scheme in schemes}
    passages: list[Passage] = []
    seen: set[str] = set()
    sources = db.scalars(
        select(Source).where(Source.doc_id.in_(list(cited))).order_by(Source.id.desc())
    ).all()
    for source in sources:
        if source.doc_id in seen:
            continue  # newest copy of each GR only
        seen.add(source.doc_id)
        for chunk in source.chunks:
            passages.append(
                Passage(
                    id=f"{source.doc_id}#{chunk.page}#{chunk.idx}",
                    doc_id=source.doc_id,
                    scheme_id=cited[source.doc_id],
                    page=chunk.page,
                    section=chunk.section,
                    text=chunk.text,
                    title=titles[cited[source.doc_id]],
                )
            )
    return passages


def _title(scheme: SchemeDSL) -> str:
    return " / ".join(x for x in (scheme.name.en, scheme.name.mr, scheme.name.hi) if x)


def synthetic_passages(pdf_dir: Path = GR_PDF_DIR) -> list[Passage]:
    titles = {s.scheme_id: _title(s) for s in load_scheme_files(SYNTHETIC_DIR)}
    passages: list[Passage] = []
    for path in sorted(pdf_dir.glob("gr_*.pdf")):
        if path.stem.endswith("_scanned"):
            continue
        for chunk in chunk_pages(parse_pdf(path.read_bytes())):
            passages.append(
                Passage(
                    id=f"{path.stem}#{chunk.page}#{chunk.idx}",
                    doc_id=path.stem,
                    scheme_id=path.stem.removeprefix("gr_"),
                    page=chunk.page,
                    section=chunk.section,
                    text=chunk.text,
                    title=titles.get(path.stem.removeprefix("gr_"), ""),
                )
            )
    return passages


def _quotes(node: object) -> list[str]:
    """Every GR quote in a criteria tree."""
    source = getattr(node, "source", None)
    out = [source.quote] if source is not None else []
    for attr in ("all", "any"):
        for child in getattr(node, attr, None) or []:
            out += _quotes(child)
    negated = getattr(node, "not_", None)
    if negated is not None:
        out += _quotes(negated)
    return out


def scheme_passages(schemes: list[SchemeDSL]) -> list[Passage]:
    passages = []
    for s in schemes:
        quotes = _quotes(s.criteria)
        names = " ".join(x for x in (s.name.en, s.name.mr, s.name.hi) if x)
        text = f"{names}. {s.benefit.description.en}. " + " ".join(quotes)
        passages.append(
            Passage(
                id=s.scheme_id,
                doc_id=s.sources[0].doc_id if s.sources else s.scheme_id,
                scheme_id=s.scheme_id,
                page=0,
                section=None,
                text=text,
            )
        )
    return passages
