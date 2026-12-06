# Rule DSL

A scheme's eligibility rules are **JSON data, not code**. Adding a scheme means adding a JSON
file (or publishing a reviewed draft). The engine never changes, so 1000 schemes run on the
same code (scale test in `docs/EVALUATION.md`).

Code: `backend/app/rules/dsl.py` (the Pydantic models), `backend/app/rules/engine.py` (the
evaluator), `backend/app/rules/field_registry.yaml` (allowed fields).

## A scheme file

```json
{
  "scheme_id": "syn_example",
  "version": 1,
  "status": "published",
  "synthetic": true,
  "name": {"en": "Example Scheme", "mr": "…", "hi": "…"},
  "benefit": {"description": {"en": "…"}, "amount": "TODO_VERIFY_FROM_GR", "amount_verified": false},
  "criteria": {"id": "root", "all": [
    {"id": "r1", "field": "category", "op": "in", "value": ["SC", "ST"],
     "source": {"doc_id": "gr_syn_example", "page": 2, "quote": "exact sentence from the GR"}},
    {"id": "r2", "field": "annual_family_income", "op": "<=", "value": "TODO_VERIFY_FROM_GR",
     "source": {"doc_id": "gr_syn_example", "page": 2, "quote": "…"}},
    {"id": "g1", "not": {"id": "r3", "field": "admission_type", "op": "==", "value": "management"}}
  ]},
  "required_documents": [
    {"type": "income_certificate", "validity": {"financial_year": "current_or_previous"}},
    {"type": "caste_validity_certificate", "mandatory": true}
  ],
  "unmapped_conditions": [{"text": "Attendance must be 75%", "reason": "no registry field"}],
  "sources": [{"doc_id": "gr_syn_example", "url": null, "sha256": "…"}],
  "extraction": {"method": "manual"}
}
```

Values above show the **format only**. Real official values are never invented: an unknown
value is written `TODO_VERIFY_FROM_GR` (CLAUDE.md rule 2).

All models use `extra="forbid"`: a misspelt key is an error, not silently ignored.

## Criteria tree

| Node | Shape | Meaning |
|---|---|---|
| condition | `{"id", "field", "op", "value", "source"}` | one test on one profile field |
| all | `{"id", "all": [nodes]}` | every child must pass |
| any | `{"id", "any": [nodes]}` | at least one child must pass |
| not | `{"id", "not": node}` | the child must fail (e.g. "not management quota") |

### Operators

`== != < <= > >= in not_in between exists`

- `in` / `not_in` need a list; `between` needs `[low, high]`; `exists` needs `true/false`.
- Numeric operators on a non-number give **unknown** (`type_mismatch`), never a guess.

### Three-valued result

Each node is `pass`, `fail` or `unknown` (value missing, or the rule's value is still
`TODO_VERIFY_FROM_GR`).

| Group | Rule |
|---|---|
| all | any fail → fail; else any unknown → unknown; else pass |
| any | any pass → pass; else any unknown → unknown; else fail |
| not | pass ↔ fail; unknown stays unknown |

### Scheme status

| Criteria | Documents | Status |
|---|---|---|
| fail | – | `NOT_ELIGIBLE` (with the blocking rules and their GR quotes) |
| unknown | – | `CANNOT_DECIDE` (lists the missing fields to ask the student) |
| pass | a mandatory document missing / invalid | `ELIGIBLE_BUT_DOCUMENT_ISSUES` |
| pass | fine | `ELIGIBLE` |

Document validity: `financial_year` = `current` / `current_or_previous` / `any`,
`must_not_be_expired` (default true); an issue date in the future is always a problem.
If a student uploaded several documents of one type, the best one is judged.

The result carries the full **decision trace**: every node with the value found, the
document it came from (`value_source`) and the GR quote + page (`rule_source`). This is
what the "Why?" panel shows (CLAUDE.md rule 4).

## Field registry

`field_registry.yaml` lists the **only** fields a rule may use (17 today): category,
annual_family_income, gender, date_of_birth, age (derived from date_of_birth), domicile_state,
district, course_level, course_stream, course_year, institution_type, admission_type,
previous_marks_percentage, disability_percentage, has_caste_validity, is_hosteller, gap_years.

Each entry has a `type` (integer / number / boolean / enum / string / date), an optional
`unit`, a sane `min`/`max` (used by validation layer 3), the enum `values`, and
`provided_by`: which document types can supply it. A GR condition that no field can express
goes to `unmapped_conditions` and is shown to the student as "check manually"; it is never
dropped silently.

## Lifecycle

`draft → needs_review → approved → published → archived` (`app/schemes/versioning.py`).

- Students only ever see `published` versions.
- Every change is a new version; the old one is archived; rollback re-publishes an old version.
- A version containing any `TODO_VERIFY_FROM_GR` **cannot be published**
  (`app/rules/todo_check.py`); `GET /api/admin/todo-verify` lists every open TODO for reviewers.
- AI-extracted drafts must pass validation and a reviewer first: see `docs/VALIDATION.md`.

## Where the schemes are

| Folder | What |
|---|---|
| `backend/data/synthetic_schemes/` | 8 made-up schemes (`synthetic: true`) used for the demo and evaluation |
| `backend/data/gold_schemes/` | hand-entered real schemes; official values stay `TODO_VERIFY_FROM_GR` until checked against the GR (see its README) |
| `backend/data/synthetic_grs/` | the made-up GR PDFs the ingestion pipeline reads |
