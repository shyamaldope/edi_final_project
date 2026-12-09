# Evaluation datasets (SPEC §13)

All data here is **synthetic**. Real documents (`docs_real_optional/`) are gitignored
and must never be committed.

| File / folder | Size | Ground truth | Made by |
|---|---|---|---|
| `profiles.jsonl` | 100 profiles × 8 synthetic schemes | expected status per scheme | `scripts/generate_profiles.py` (hand-written oracle, not the engine) |
| `corrupted_rules.jsonl` | 204 schemes, one planted mistake each (14 types) | bad rule id + mistake type | `scripts/generate_corrupted_rules.py` |
| `docs_synthetic/` | 46 certificate images (44 readable + 2 that must be rejected) | true field values in `labels.jsonl` | `scripts/generate_synthetic_docs.py` |

Each line of `profiles.jsonl`:
`{"id", "label", "as_of", "values": {...}, "documents": [...], "expected": {scheme_id: status}}`.
33 profiles are boundary cases (limit−1 / limit / limit+1 for every numeric rule, and
the age-35 birthday edge); 67 are random, with some fields left missing and some
documents with the wrong financial year, an expiry date, or a blocking issue.

The synthetic GR PDFs used by the extraction evaluation live in
`backend/data/synthetic_grs/pdf/` (`scripts/generate_synthetic_gr_pdfs.py`); their ground
truth is the matching file in `backend/data/synthetic_schemes/`.

`docs_synthetic/labels.jsonl`, one line per image:
`{"id", "file", "doc_type", "condition", "marathi_title", "person", "expect_reject", "fields": {...}}`.
8 invented people × 5 common certificates (+4 extra types), conditions round-robin over
clean / rotated / noisy / blurred / dark / glare; every third document has a Marathi title
line. Every image is stamped SYNTHETIC SAMPLE; the Aadhaar-like card says NOT A REAL
AADHAAR and uses a random number. Fixed seed: re-running the script gives the same files.

## Journey v2, J6 (`journey/`)

Written by hand, SYNTHETIC, and labelled by what the student **meant**, not by what the parser returns. Used by `app/evaluation/understanding_eval.py`.

- `journey/understanding.jsonl`, one statement per line: `{"id", "lang", "text", "expect": {field: value}}`.
  - 66 statements: 22 English, 18 Marathi, 16 Hindi and 10 mixed (Marathi or Hindi with English words, or Hindi in Latin letters).
  - Labels use the app's own codes (`course_level: "ug"`, `category: "VJNT"`, ...).
  - A field is labelled only when the student said it. `degree_name` is not scored.
  - Each statement is also run as speech recognition would return it (lower case, no punctuation, decimals kept). This is simulated, not a real microphone.
- `journey/impossible.jsonl`: 30 impossible or conflicting statements `{"id", "kind", "text"}`.
  - The kinds: an age too low for the course, two current levels, an income without a unit, a date that cannot exist, a value out of range.
