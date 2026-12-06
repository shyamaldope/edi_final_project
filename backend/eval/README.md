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
