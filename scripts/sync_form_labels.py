"""Copy the labels the application sheet PDF needs from the frontend i18n files.

The frontend i18n files (frontend/src/i18n/{en,mr,hi}.json) are the one place where
labels are written. The backend renders the application sheet PDF in English and
Marathi, so it needs the same labels; this script copies just those parts into
backend/app/applications/form_labels.json. A backend test fails if the copy is stale.

Run: python scripts/sync_form_labels.py
"""

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
I18N = ROOT / "frontend" / "src" / "i18n"
OUT = ROOT / "backend" / "app" / "applications" / "form_labels.json"
LANGS = ("en", "mr", "hi")


def labels() -> dict[str, Any]:
    out: dict[str, Any] = {}
    for lang in LANGS:
        src = json.loads((I18N / f"{lang}.json").read_text(encoding="utf-8"))
        out[lang] = {
            "fields": src["fields"],
            "values": src["values"],
            "formKeys": src["formKeys"],
            "sections": src["apply"]["sections"],
            "sheet": src["apply"]["sheet"],
            "valueStatus": src["valueStatus"],
            "docTypes": src["docTypes"],
            "docStatus": src["apply"]["docStatus"],
            "yes": src["common"]["yes"],
            "no": src["common"]["no"],
        }
    return out


def render() -> str:
    return json.dumps(labels(), ensure_ascii=False, indent=1, sort_keys=True) + "\n"


if __name__ == "__main__":
    OUT.write_text(render(), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")
