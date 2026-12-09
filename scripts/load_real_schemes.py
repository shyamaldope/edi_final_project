"""Publish the real, source-verified Maharashtra schemes into the database.

Non-destructive: unchanged schemes are skipped, changed ones become a new version
(history kept). Run:  backend/.venv/Scripts/python.exe scripts/load_real_schemes.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.core.db import get_sessionmaker  # noqa: E402
from app.schemes.real_catalogue import load_real_schemes  # noqa: E402


def main() -> int:
    session = get_sessionmaker()()
    try:
        report = load_real_schemes(session)
        session.commit()
    finally:
        session.close()
    print(f"Published (new or changed): {len(report.published)} {report.published}")
    print(f"Unchanged: {len(report.unchanged)}; drafts for review: {report.drafts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
