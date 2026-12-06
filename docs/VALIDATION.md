# Validating AI-extracted rules (7 layers + a human)

When a GR is ingested, an extractor (the LLM, or the offline pattern extractor in mock mode)
turns its text into a **draft** scheme in the Rule DSL. A draft is never shown to students.
It goes through seven automatic layers and then a reviewer (CLAUDE.md rule 3).

Code: `backend/app/validation/layers.py` (layers + confidence), `backend/app/rules/boundary.py`
(layer 7), `backend/app/review/` (review task, diff, publish), `backend/app/ingestion/pipeline.py`
(two independent extractions).

## The layers

Each layer returns flags `(layer, rule_id, severity, message)`. `error` = the rule cannot be
published as it is; `warn` = the reviewer should look closely.

| # | Layer | What it checks | Typical catch |
|---|---|---|---|
| 1 | schema | the JSON parses into the strict Pydantic DSL (`extra="forbid"`); the LLM is retried at most 2 times | missing key, `between` with one value |
| 2 | registry | the field exists in `field_registry.yaml`; operator and value type fit the field; enum values allowed | `family_wealth`, category `"GENERAL"` |
| 3 | sanity | numbers inside the field's `min`/`max`; `between` low ≤ high | income `25000000000`, age `between [25, 18]` |
| 4 | grounding | the rule's quote is found in the GR text (fuzzy ≥ 90) **and** the rule's value appears in that quote (numbers literally, enum values through word lists, e.g. SC ↔ "Scheduled Caste") | invented quote, 2,50,000 written as 2,50,001 |
| 5 | consistency | a second, independent extraction of the same GR must produce the same rule (field, op, value, negation) | `<=` flipped to `>=`, wrong field |
| 6 | logic | contradictions (e.g. income ≤ X and income > X), duplicate rules, empty criteria | two rules that can never both hold |
| 7 | boundary | auto-generated profiles at limit−1 / limit / limit+1 run through the real engine and must flip as the rule says | an off-by-one between `<` and `<=` |

A value still marked `TODO_VERIFY_FROM_GR` is not an error in a draft, but the version can
never be published until a human fills it in from the GR.

## Confidence

Per rule: 1.0, minus 0.25 per warning (floor 0.1), **0 if it has an error**.
Per scheme: mean of the rules (minus 0.1 per scheme-level warning), **0 if anything has an
error**. The review queue shows each draft's score and flag counts.

## Human review

1. The ingestion job creates a `needs_review` draft and a review task.
2. The reviewer sees, side by side, the GR PDF with each rule's quote highlighted and the
   extracted rules with their flags, plus a **diff against the currently published version**
   (rules added / removed / changed, e.g. income limit 6,00,000 → 7,00,000).
3. For every rule: **approve**, **edit** (only an approved rule) or **reject**. All rules must
   be decided. The result is re-validated; if approved rules still have errors it is refused.
4. **Publish** creates a new published version and archives the old one; refused if there
   are validation errors or any `TODO_VERIFY_FROM_GR`. Rollback re-publishes an old version.
5. Every step is written to the audit log with the reviewer's id.

## Change detection

A scheduled job (`check_gr_changes`, also "Run daily jobs now" on the admin page) re-fetches
URL-sourced GRs from allow-listed hosts (`INGEST_ALLOWED_HOSTS`). A new SHA-256 → new ingestion
→ new draft → review task with the diff. Published rules do not change until a reviewer
publishes. MahaDBT / myScheme / DigiLocker production are never fetched (CLAUDE.md rule 8).

## How well it works

`python scripts/evaluate.py validation` plants 204 rule mistakes of 14 kinds into
correct schemes (`backend/eval/corrupted_rules.jsonl`). Result (`docs/EVALUATION.md`):
**100% caught by at least one layer, 77% blocked outright** (the rest are flagged as warnings
for the reviewer, mainly by consistency). Correct schemes: 0 false errors. Removing grounding
drops the catch rate to 86.8%, removing consistency to 84.3%: these two layers carry the most
weight. The boundary layer found nothing *alone* in this set because every mistake it would
catch is caught earlier; it is kept as a last line of defence for hand-edited rules.

In mock mode the second extraction is a second run of the offline pattern extractor; with a
real LLM it would be a second LLM call.
