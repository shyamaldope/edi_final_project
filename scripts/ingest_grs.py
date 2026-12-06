"""Ingest GR files from the command line (SPEC F15 bulk import).

    python scripts/ingest_grs.py --synthetic-demo          # the 8 synthetic GR PDFs
    python scripts/ingest_grs.py --csv grs.csv --import-dir path/to/folder

CSV columns: doc_id, scheme_id, title, location, synthetic. `location` is a URL
(allow-listed hosts only) or a file name inside --import-dir.
Every GR becomes a `needs_review` draft version. Nothing is published.
"""

import argparse
import sys
from pathlib import Path

from app.core.db import get_sessionmaker
from app.ingestion import connectors
from app.ingestion.connectors import CsvRow, IngestError
from app.ingestion.pipeline import create_job, create_source, run_ingestion
from app.schemes.catalog import DATA_DIR

PDF_DIR = DATA_DIR / "synthetic_grs" / "pdf"


def synthetic_rows() -> list[CsvRow]:
    return [
        CsvRow(doc_id=p.stem, scheme_id=p.stem.removeprefix("gr_"), title=None,
               location=p.name, synthetic=True)
        for p in sorted(PDF_DIR.glob("gr_*.pdf")) if not p.stem.endswith("_scanned")
    ]  # fmt: skip


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--synthetic-demo", action="store_true")
    parser.add_argument("--csv", type=Path)
    parser.add_argument("--import-dir", type=Path)
    args = parser.parse_args()
    if args.synthetic_demo:
        rows, import_dir = synthetic_rows(), PDF_DIR
    elif args.csv:
        rows, import_dir = connectors.parse_csv(args.csv.read_text("utf-8-sig")), args.import_dir
    else:
        parser.error("give --synthetic-demo or --csv")

    failures = 0
    with get_sessionmaker()() as db:
        for row in rows:
            try:
                raw = connectors.load_csv_row(row, import_dir)
            except IngestError as exc:
                print(f"[skip] {row.doc_id}: {exc}")
                failures += 1
                continue
            source = create_source(db, raw, origin="csv", doc_id=row.doc_id,
                                   scheme_id=row.scheme_id, title=row.title,
                                   synthetic=row.synthetic)  # fmt: skip
            job = create_job(db, source)
            db.commit()
            job = run_ingestion(db, job.id)
            note = (
                f"draft scheme_version {job.scheme_version_id}"
                if job.status == "done"
                else job.error
            )
            print(f"[{job.status}] {row.doc_id}: {note}{' (cached)' if job.from_cache else ''}")
            failures += job.status != "done"
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
