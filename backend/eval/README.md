# Evaluation datasets (SPEC §13)

All data here is **synthetic**. Real documents (`docs_real_optional/`) are gitignored
and must never be committed.

| File / folder | Size | Ground truth | Made by |
|---|---|---|---|
| `profiles.jsonl` | 100 profiles × 8 synthetic schemes | expected status per scheme | `scripts/generate_profiles.py` (hand-written oracle, not the engine) |

Each line of `profiles.jsonl`:
`{"id", "label", "as_of", "values": {...}, "documents": [...], "expected": {scheme_id: status}}`.
33 profiles are boundary cases (limit−1 / limit / limit+1 for every numeric rule, and
the age-35 birthday edge); 67 are random, with some fields left missing and some
documents with the wrong financial year, an expiry date, or a blocking issue.
