"""Load scheme JSON files from backend/data/ (gold and synthetic schemes)."""

import json
from pathlib import Path

from app.rules.dsl import SchemeDSL

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
GOLD_DIR = DATA_DIR / "gold_schemes"
SYNTHETIC_DIR = DATA_DIR / "synthetic_schemes"


def load_scheme_files(directory: Path) -> list[SchemeDSL]:
    return [
        SchemeDSL.model_validate(json.loads(path.read_text(encoding="utf-8")))
        for path in sorted(directory.glob("*.json"))
    ]
