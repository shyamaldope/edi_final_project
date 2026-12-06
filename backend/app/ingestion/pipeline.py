"""The ingestion pipeline (SPEC F15): store -> parse/OCR -> chunk -> embed ->
select relevant chunks -> LLM extraction -> needs_review draft.

It never publishes. The draft waits for validation + human review (Phase 3).
"""

import logging
import re
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.ingestion.chunking import Chunk, chunk_pages, detect_lang
from app.ingestion.connectors import RawDocument
from app.ingestion.extraction import (
    PROMPT_VERSION,
    RuleExtraction,
    assemble_dsl,
    default_client,
    extract_rules,
)
from app.ingestion.parsing import parse_document
from app.llm.client import LLMClient, db_call_logger
from app.llm.embeddings import cosine, get_embedder
from app.models import IngestionJob, Source, SourceChunk
from app.models.base import utcnow
from app.review.service import open_task
from app.schemes.versioning import create_version
from app.validation.keys import rule_key

logger = logging.getLogger(__name__)

MAX_PROMPT_CHARS = 12000  # above this, only the most relevant chunks are sent
RELEVANCE_QUERY = (
    "eligibility conditions criteria income limit category caste marks age domicile "
    "course admission documents required certificate benefit amount"
)


# ------------------------------------------------------------------ sources


def store_file(raw: RawDocument) -> str:
    """Save the file under STORAGE_DIR/sources/<sha256>.<ext> (same file = same path)."""
    ext = "pdf" if raw.mime == "application/pdf" else "txt"
    folder = Path(get_settings().storage_dir) / "sources"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{raw.sha256}.{ext}"
    if not path.exists():
        path.write_bytes(raw.data)
    return str(path)


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:80] or "gr"


def create_source(
    db: Session,
    raw: RawDocument,
    *,
    origin: str,
    doc_id: str | None = None,
    scheme_id: str | None = None,
    title: str | None = None,
    synthetic: bool = False,
    user_id: int | None = None,
) -> Source:
    source = Source(
        doc_id=doc_id or slug(Path(raw.filename or "gr").stem),
        scheme_id=scheme_id,
        title=title,
        origin=origin,
        url=raw.url,
        filename=raw.filename,
        sha256=raw.sha256,
        mime=raw.mime,
        size_bytes=len(raw.data),
        storage_path=store_file(raw),
        page_count=0,
        synthetic=synthetic,
        created_by_id=user_id,
    )
    db.add(source)
    db.flush()
    return source


def create_job(db: Session, source: Source, user_id: int | None = None) -> IngestionJob:
    job = IngestionJob(source_id=source.id, status="queued", from_cache=False,
                       created_by_id=user_id)  # fmt: skip
    db.add(job)
    db.flush()
    return job


# ------------------------------------------------------------------ steps


def select_chunks(chunks: list[Chunk], embeddings: list[list[float]]) -> list[Chunk]:
    """Send everything for short GRs. For long ones, keep the chunks most similar
    to the eligibility query, plus every chunk whose heading mentions eligibility
    or documents, in their original order."""
    if sum(len(c.text) for c in chunks) <= MAX_PROMPT_CHARS:
        return chunks
    query = get_embedder(get_settings()).embed([RELEVANCE_QUERY])[0]
    ranked = sorted(range(len(chunks)), key=lambda i: -cosine(query, embeddings[i]))
    keep: set[int] = {
        i for i, c in enumerate(chunks)
        if c.section and re.search(r"eligib|document|benefit|पात्र|कागदपत्र", c.section.lower())
    }  # fmt: skip
    total = sum(len(chunks[i].text) for i in keep)
    for i in ranked:
        if total + len(chunks[i].text) > MAX_PROMPT_CHARS:
            break
        keep.add(i)
        total += len(chunks[i].text)
    return [chunks[i] for i in sorted(keep)]


def _cached_extraction(db: Session, source: Source, model: str) -> IngestionJob | None:
    """Same file + same prompt version + same model already extracted -> reuse."""
    row = db.scalar(
        select(IngestionJob)
        .join(Source, IngestionJob.source_id == Source.id)
        .where(
            Source.sha256 == source.sha256,
            IngestionJob.status == "done",
            IngestionJob.prompt_version == PROMPT_VERSION,
            IngestionJob.model == model,
            IngestionJob.extraction.is_not(None),
        )
        .order_by(IngestionJob.id.desc())
    )
    return row


def run_ingestion(db: Session, job_id: int, client: LLMClient | None = None) -> IngestionJob:
    job = db.get(IngestionJob, job_id)
    if job is None:
        raise ValueError(f"ingestion job {job_id} not found")
    source = job.source
    job.status = "running"
    db.commit()
    try:
        job.step = "parse"
        pages = parse_document(Path(source.storage_path).read_bytes(), source.mime)
        source.page_count = len(pages)
        source.lang = detect_lang(" ".join(p.text for p in pages))

        job.step = "chunk"
        chunks = chunk_pages(pages)
        if not chunks:
            raise ValueError("No text found (scanned GR without OCR?)")

        job.step = "embed"
        embeddings = get_embedder(get_settings()).embed([c.text for c in chunks])
        source.chunks.clear()
        for chunk, vector in zip(chunks, embeddings, strict=True):
            source.chunks.append(
                SourceChunk(idx=chunk.idx, page=chunk.page, section=chunk.section,
                            lang=chunk.lang, text=chunk.text, text_method=chunk.method,
                            embedding=vector)
            )  # fmt: skip
        db.flush()

        job.step = "extract"
        client = client or default_client(db_call_logger(db))
        model = client.provider.model
        job.model, job.prompt_version = model, PROMPT_VERSION
        cached = _cached_extraction(db, source, model)
        if cached is not None and cached.extraction is not None:
            extraction = RuleExtraction.model_validate(cached.extraction)
            second = RuleExtraction.model_validate(cached.extraction_second or cached.extraction)
            job.from_cache = True
        else:
            hint = source.title or source.scheme_id or source.doc_id
            selected = select_chunks(chunks, embeddings)
            extraction = extract_rules(selected, hint, client)
            # Second, independent run for validation layer 5 (self-consistency).
            second = extract_rules(selected, hint, client)
        job.extraction = extraction.model_dump(mode="json")
        job.extraction_second = second.model_dump(mode="json")

        job.step = "draft"
        scheme_id = source.scheme_id or slug(source.doc_id)
        dsl = assemble_dsl(
            extraction,
            scheme_id=scheme_id,
            name=source.title or scheme_id,
            doc_id=source.doc_id,
            source_meta={"doc_id": source.doc_id, "url": source.url, "title": source.title,
                         "sha256": source.sha256,
                         "fetched_at": source.created_at.isoformat() if source.created_at
                         else None},
            synthetic=source.synthetic,
            model=model,
        )  # fmt: skip
        version = create_version(
            db, dsl, status="needs_review", created_by_id=job.created_by_id,
            notes=f"Extracted from {source.doc_id} by ingestion job {job.id}",
        )  # fmt: skip
        job.scheme_version_id = version.id

        job.step = "validate"
        open_task(
            db,
            version,
            source_id=source.id,
            source_text="\n".join(p.text for p in pages),
            second=[rule_key(c.field, c.op, c.value, c.negated) for c in second.conditions],
        )
        job.status, job.step = "done", None
    except Exception as exc:  # noqa: BLE001 (any failure is recorded on the job)
        logger.exception("Ingestion job %s failed", job_id)
        db.rollback()
        failed = db.get(IngestionJob, job_id)
        if failed is None:  # the job row itself vanished; nothing left to record
            raise
        job = failed
        job.status = "failed"
        job.error = f"{type(exc).__name__}: {str(exc)[:500]}"
    job.finished_at = utcnow()
    db.commit()
    return job
