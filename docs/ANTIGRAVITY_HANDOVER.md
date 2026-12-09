# ANTIGRAVITY HANDOVER: ClearElig (Document-Verified Eligibility Assistant)

Written: 2026-12-07, by the Claude Code agent that built Phases 0–10 and the real-scheme
batches. It is for the next coding agent (Antigravity) and the student who owns the project.
Read it top to bottom before changing anything.

> **State at hand-over.**
> - The working tree is **uncommitted** (about 100 modified or new files since commit
>   `462498b`).
> - The local SQLite database `backend/data/local.db` is **not in git** (it is in
>   `.gitignore`). It holds the demo users, **55 published real schemes** (50 MahaDBT and 5 NSP)
>   with their versions, and all demo data.
> - A backup taken just before the NSP publish is `backend/data/local.db.bak-20261207-nsp`.
> - **Back it up before anything else** (command in §6.1).
> - Never run `.\scripts\local.ps1 reset` or `demo`: both **delete** `local.db`.

---

## 0. Ten rules the next agent must keep (from `CLAUDE.md`)

1. **The LLM never decides eligibility.** Only the deterministic rule engine
   (`backend/app/rules/engine.py`) does. The LLM may only extract and explain.
2. **Never invent official values** (income limits, amounts, dates, offices). If a value is
   unknown, write `TODO_VERIFY_FROM_GR` and report it.
3. Nothing AI-extracted reaches users without validation (7 layers) **and** human approval
   (reviewer queue).
4. Every user-facing claim traces to a document field and/or a GR quote with doc and page.
5. **Synthetic data only** in the repo. No real documents, Aadhaar numbers or secrets.
6. Mask Aadhaar (keep only the last 4 digits) before logging, storing or sending text to any
   LLM (`app/core/pii.py`).
7. Everything must run, and **all tests must pass, in mock mode** (no API keys, no network).
8. **Never scrape, log in to, or automate MahaDBT, myScheme or DigiLocker production.**
   Official pages were read manually, one page at a time. MahaDBT 2.0 needs a login and was
   never opened.
9. Show the disclaimer "Pre-check only. Final verification by the government authority." on
   every result and report.
10. The owner's standing instructions: **do not reset the database, do not delete existing
    work, do not commit or push** unless the owner says so. **Never call a mock or placeholder
    "complete".**

The full specification is `docs/SPEC.md`; it is the source of truth.

---

## 1. What the project is

This is a final-year project. A Maharashtra student uploads their certificates (caste,
income, domicile, marksheet and so on). The system then:
- reads them (offline OCR, then the LLM or mock extraction);
- has the student confirm the extracted values;
- checks the values for consistency;
- runs a **deterministic rule engine** over government scholarship schemes encoded as JSON
  rules. Each rule carries the official GR quote it came from.

The output is a **pre-check**: eligible, not eligible, or "cannot decide", with:
- a decision trace;
- a fix-it roadmap;
- what-if simulation;
- a PDF report;
- an upload pack.

The student then applies on the official portal themselves. **Nothing is ever submitted to
MahaDBT.**

There are five roles:
- student;
- institute_admin (college dashboard, shown only with the student's consent);
- operator (CSC walk-in sessions);
- reviewer (approves AI-extracted scheme rules);
- super_admin.

---

## 2. Stack

| Layer | Technology |
|---|---|
| Backend | Python 3.11+ (local venv uses 3.13), **FastAPI** 0.115, **Pydantic v2**, SQLAlchemy 2.0, Alembic, argon2, PyJWT, slowapi |
| DB | **SQLite** in local mode (`backend/data/local.db`); **PostgreSQL + pgvector** in Docker |
| Jobs | Celery + Redis in Docker; **eager / in-process** in local mode (`scripts/run_jobs.py`) |
| Documents | PyMuPDF, Pillow, OpenCV, **RapidOCR (ONNX, offline)**, qrcode, cryptography (Fernet at rest), fpdf2 (PDF report) |
| LLM | `app/llm/`: providers `mock` (default), `claude` and `gemini` (document reading, see §9; real API tested) |
| Frontend | React 18 + Vite + TypeScript (strict), TanStack Query 5, react-router 6, i18next (**en / mr / hi**), Tailwind with shadcn-style components, lucide icons |
| Tests | pytest (backend), vitest + Testing Library (frontend), Playwright (e2e, 2 specs) |
| Lint | ruff (check + format), mypy, eslint, tsc |
| Dev OS | **Windows 11**, PowerShell 5.1. Docker Desktop is *not* used on this machine; local mode is used instead. |

---

## 3. Folder structure (the parts that matter)

```
EDI_PROJECT_MY/
├─ CLAUDE.md                 working rules (read first)
├─ Makefile                  Docker commands (make up/test/lint/seed/eval/demo)
├─ docker-compose.yml, docker/   Postgres(+pgvector), Redis, Mailpit, api, web, worker
├─ .env.example              all env vars (dev values only). .env is git-ignored.
├─ mock_digilocker/          local MOCK DigiLocker (synthetic certificates)
├─ scripts/
│  ├─ local.ps1              ★ local-mode runner (setup/migrate/seed/real/api/web/test/lint/eval/jobs)
│  ├─ build_real_schemes.py  ★ source of truth for the 55 REAL schemes (rules + verbatim quotes)
│  ├─ build_research_reports.py  writes docs/research/{SCHEME_INVENTORY,ACCURACY_REPORT,GR_REVIEW}.md
│  ├─ load_real_schemes.py   publishes data/real_schemes/*.json into the DB (non-destructive)
│  ├─ seed_demo.py           demo users (one per role) + synthetic demo data
│  ├─ ingest_grs.py          GR ingestion pipeline (synthetic demo GRs)
│  ├─ evaluate.py            the 10 evaluations (docs/EVALUATION.md)
│  ├─ run_jobs.py            daily jobs once (purge, notifications, GR change check)
│  └─ generate_*.py          synthetic data generators (docs, GR PDFs, profiles, …)
├─ backend/
│  ├─ pyproject.toml         deps; extras: [dev], [ml] (RapidOCR), [claude] (anthropic SDK)
│  ├─ alembic/versions/      0001 … 0010 migrations (same on SQLite and Postgres)
│  ├─ app/
│  │  ├─ main.py             FastAPI app, routers
│  │  ├─ core/               config (env), db, auth/JWT, roles, rate limit, pii (Aadhaar masking)
│  │  ├─ api/                routers: auth, admin, admin_jobs, schemes, documents, results,
│  │  │                      review, ingest, assistant, institute, operator, digilocker,
│  │  │                      notifications, monitoring, applications, privacy, areas, health
│  │  ├─ rules/              ★ dsl.py (models), engine.py (3-valued engine + trace),
│  │  │                      field_registry.yaml (allowed profile fields), profile.py,
│  │  │                      registry.py, boundary.py, todo_check.py
│  │  ├─ schemes/            versioning.py (create/publish/rollback), real_catalogue.py, catalog.py
│  │  ├─ validation/         layers.py (7 validation layers incl. quote grounding)
│  │  ├─ review/             reviewer tasks, diff, per-rule decisions, publish
│  │  ├─ ingestion/          GR connectors, parsing/OCR, chunking, LLM rule extraction, change detection
│  │  ├─ documents/          upload, quality gate, OCR, classify.py (doc types), extract.py (fields)
│  │  ├─ consistency/        name matching, validity, Secure QR, verified Profile with trust levels
│  │  ├─ results/            run engine on published schemes, roadmap, what-if, PDF report, upload pack
│  │  ├─ profile/onboarding.py   guided profile form (sections; only fields that published rules use)
│  │  ├─ applications/       application workspace → hand-off to official portal (no submission)
│  │  ├─ llm/                client.py (LLMClient), providers.py (mock/claude), embeddings.py, prompts/*.vN.md
│  │  ├─ rag/, agent/        GR search (BM25+vector, RRF), assistant agent (tools only)
│  │  ├─ institutions/, operator/, notifications/, digilocker/ (MOCK), monitoring/, jobs/, evaluation/
│  │  └─ models/             SQLAlchemy models (see §5)
│  ├─ data/
│  │  ├─ local.db            ★ SQLite DB (git-ignored) — BACK IT UP
│  │  ├─ storage/            encrypted uploads (git-ignored)
│  │  ├─ real_schemes/*.json ★ 55 built real schemes (50 MahaDBT `mh_*` + 5 NSP `in_nsp_*`) (generated by build_real_schemes.py)
│  │  ├─ gr_review.yaml      ★ GR evidence: documents (url, sha256, pages), per-scheme review level,
│  │  │                        corrections (with GR page + verbatim quote), conflicts, not_verifiable
│  │  ├─ scheme_inventory.yaml  ★ every scheme found on MahaDBT 1.0 (55) + NSP (23) with status
│  │  ├─ real_scheme_cases.yaml ★ 114 reference personas, 157 expected outcomes (boundary/negative)
│  │  └─ gold/, synthetic data, test_keys/ (TEST Secure-QR keys only)
│  └─ tests/                 pytest files (876 tests)
├─ frontend/
│  ├─ src/pages/             one page per route (Student*, Schemes*, Admin, Institute, Operator, Review*, …)
│  ├─ src/features/          per-feature api.ts (TanStack Query hooks) + components
│  ├─ src/api/client.ts      fetch wrapper (JWT + refresh cookie)
│  ├─ src/i18n/{en,mr,hi}.json  ALL UI text (keys must exist in all three)
│  ├─ src/test/              vitest tests;  e2e/ Playwright specs (student-flow, roles)
│  └─ playwright.config.ts   starts api+web itself (reuseExistingServer)
└─ docs/
   ├─ SPEC.md, PROGRESS.md (phase-by-phase log), ARCHITECTURE.md, API.md (generated),
   ├─ RULE_DSL.md, VALIDATION.md, EVALUATION.md, SECURITY.md, BUSINESS_FLOW.md, DEMO_SCRIPT.md
   ├─ research/SCHEME_INVENTORY.md, ACCURACY_REPORT.md, GR_REVIEW.md (generated)
   └─ ANTIGRAVITY_HANDOVER.md (this file)
```

---

## 4. Architecture in one picture

`docs/ARCHITECTURE.md` has the full diagram and a module table. In short, there are two
pipelines that meet at the rule engine.

- **Pipeline A, scheme knowledge.** It runs in this order:
  1. GR PDF (upload or allow-listed URL);
  2. parse, with OCR if the PDF is scanned;
  3. chunk and embed for RAG;
  4. **LLM rule extraction, run twice**;
  5. **7 validation layers**;
  6. **review task, where a human approves**;
  7. **versioned publish** (`scheme_versions`).

  The **50 real schemes were not made by this pipeline.** They were hand-encoded in
  `scripts/build_real_schemes.py` from the official pages and GRs (§8) and loaded with
  `load_real_schemes.py` as new versions.
- **Pipeline B, citizen documents.** It runs in this order:
  1. upload, camera or mock DigiLocker;
  2. quality gate;
  3. OCR with word boxes;
  4. classify the document type;
  5. extract fields;
  6. **the student confirms or edits each value**;
  7. Secure QR check;
  8. cross-document consistency, giving a verified `Profile` with a trust level per value.
- **Rule engine.** It runs the `Profile` against **published** scheme versions only. The output
  is pass / fail / unknown per rule, a decision trace, missing questions, a roadmap, what-if
  results, a PDF report and an upload pack.
- **Assistant.** Guardrails, then a planner, then at most 4 tool calls over the engine and RAG,
  then an answer with sources. The LLM only plans and words; it never decides.

---

## 5. Database schema and current state

Migrations are in `backend/alembic/versions/0001…0010`. The head is **`0010`**
(`application_records`). The same migrations run on SQLite and PostgreSQL. Models are in
`backend/app/models/`.

| Table | Purpose | Rows in local.db (2026-12-07) |
|---|---|---|
| users | accounts; role ∈ student, institute_admin, operator, reviewer, super_admin | 221 (217 students, mostly throwaway e2e accounts `e2e-*@example.test`; 1 per other role) |
| refresh_tokens | rotating refresh tokens (httpOnly cookie) | 216 |
| consents | per-purpose consent records (documents, sharing with college, …) | 568 |
| audit_log | admin/sensitive actions | 236 |
| documents | uploaded docs: type, trust, sha256, encrypted storage path, OCR, quality, QR | 1043 |
| extracted_fields | value, raw text, confidence, page, bbox, method, user_edited | 3932 |
| profile_answers | typed answers from the guided profile form | 27 |
| roadmap_steps | fix-it steps marked done | 0 |
| readiness_snapshots | per-student readiness for the college dashboard | 216 |
| schemes | one row per scheme_id | 65 (50 real `mh_*` + 5 real `in_nsp_*` + 8 `syn_*` synthetic + 2 `gold_*`) |
| scheme_versions | DSL JSON + status (draft/needs_review/approved/published/archived) | 104 (63 published, 31 archived, 10 needs_review) |
| sources, source_chunks | ingested GR documents + RAG chunks (with embeddings) | 8 / 41 (synthetic demo GRs) |
| ingestion_jobs, review_tasks | pipeline jobs and reviewer tasks | 8 / 8 |
| llm_calls | every LLM call: prompt version, provider, model, tokens, latency | 72 (mock) |
| institutions, institution_members, institution_invites | colleges | 1 / 202 / 0 |
| operator_sessions | CSC walk-in sessions | 0 |
| notifications, notification_prefs | in-app/e-mail reminders | 0 / 121 |
| monitored_sources, source_events, scan_runs | official-source monitoring (hash change detection) | 96 / 96 / 1 |
| application_records | application workspace + hand-off status | 0 |

- **Synthetic schemes** (`syn_*`, `gold_*`) are hidden from students unless
  `INCLUDE_SYNTHETIC_SCHEMES=true`. Tests and the old demo set it.
- **Demo accounts:** one per role, created by `scripts/seed_demo.py`. The e-mails are in
  `docs/PROGRESS.md` (Phase 0 / Phase 10). The password is the `SEED_DEMO_PASSWORD` value in
  `.env.example`. It is synthetic and for localhost only; never reuse it anywhere real.

---

## 6. Commands on Windows (PowerShell, from the project root)

### 6.1 First: back up the database (no reset!)
```powershell
Copy-Item backend\data\local.db ("backend\data\local.db.bak-" + (Get-Date -Format yyyyMMdd-HHmm))
```

### 6.2 Local mode (no Docker), which is what this machine uses
```powershell
.\scripts\local.ps1 setup      # once: backend\.venv (pip install -e ".[dev,ml]") + npm ci
.\scripts\local.ps1 migrate    # alembic upgrade head (safe, non-destructive)
.\scripts\local.ps1 real       # publish real schemes from backend\data\real_schemes (non-destructive)
.\scripts\local.ps1 api        # FastAPI  http://localhost:8000  (docs: /docs)  — keep running
.\scripts\local.ps1 web        # Vite     http://localhost:5173  — second terminal
.\scripts\local.ps1 test       # backend pytest + frontend vitest
.\scripts\local.ps1 lint       # ruff + ruff format --check + mypy + eslint + tsc
.\scripts\local.ps1 eval       # scripts\evaluate.py --all
.\scripts\local.ps1 jobs       # daily jobs once
# DANGER — deletes local.db:  .\scripts\local.ps1 reset   /   .\scripts\local.ps1 demo
```
- In local mode the backend reads its settings from the process environment and from
  `backend\.env`, if that file exists. The root `.env` holds the **Docker** values.
- Without a `backend\.env`, the defaults are SQLite (`sqlite:///./data/local.db`), no Redis,
  and `LLM_PROVIDER=mock`.
- Do **not** copy the root `.env` into `backend\`: it points to the Docker Postgres host.

### 6.3 Exact commands the previous agent used (they bypass local.ps1)
```powershell
# backend tests (from backend\) — ~2.5 min, 876 tests
cd backend; $env:PYTHONIOENCODING="utf-8"; .\.venv\Scripts\python.exe -m pytest -o addopts="" -q -p no:cacheprovider; cd ..
# backend lint
cd backend; .\.venv\Scripts\ruff.exe check --config pyproject.toml . ..\scripts; .\.venv\Scripts\ruff.exe format --check --config pyproject.toml . ..\scripts; .\.venv\Scripts\mypy.exe app; cd ..
# frontend
cd frontend; npx tsc --noEmit -p .; npx eslint src e2e --max-warnings=0; npx vitest run; npx playwright test; cd ..
# production build of the frontend
cd frontend; npm run build; cd ..
```
- Do not run Prettier over the repo; it is not part of the toolchain.
- Playwright starts the API and web itself, or reuses running servers on 8000 and 5173. It
  registers a throwaway `e2e-<timestamp>@example.test` student, which is expected.

### 6.4 Real-scheme pipeline (after editing any scheme or evidence file)
```powershell
backend\.venv\Scripts\python.exe scripts\build_real_schemes.py      # → backend\data\real_schemes\*.json (applies gr_review.yaml)
backend\.venv\Scripts\ruff.exe format --config backend\pyproject.toml scripts\build_real_schemes.py
backend\.venv\Scripts\python.exe scripts\build_real_schemes.py      # rebuild after formatting
backend\.venv\Scripts\python.exe scripts\build_research_reports.py  # → docs\research\*.md
cd backend; $env:PYTHONIOENCODING="utf-8"; .\.venv\Scripts\python.exe -m pytest -o addopts="" -q -p no:cacheprovider tests\test_real_schemes.py tests\test_gr_review.py tests\test_dsl_and_catalog.py; cd ..
.\scripts\local.ps1 real                                             # publish changed schemes as NEW versions (old ones archived, never deleted)
# then restart the API so it serves the new versions
```

### 6.5 Docker (the main setup per SPEC; not used on this machine)
`make up`, `make test`, `make lint`, `make seed`, `make eval` and `make demo` (see `Makefile`).
On Windows, install `make` with `winget install ezwinports.make`.

---

## 7. Eligibility engine, rule DSL, versioning

### 7.1 Rule DSL (`backend/app/rules/dsl.py`, documented in `docs/RULE_DSL.md`)
A scheme is JSON (`SchemeDSL`). Its `criteria` is a tree:
```json
{"id":"root","all":[
  {"id":"income","field":"annual_family_income","op":"<=","value":800000,
   "source":{"doc_id":"mahadbt_mh_x","page":null,"quote":"…should not be more than 8 Lakhs."}},
  {"id":"g1","any":[ {...}, {...} ]},
  {"id":"g2","not":{...}}
]}
```
- **Operators:** `== != < <= > >= in not_in between exists`.
- **Fields:** a rule may only use fields in `rules/field_registry.yaml`. That file gives each
  field's type, unit, range, enum values and which documents provide it.
- **Unknown official values:** written as `"TODO_VERIFY_FROM_GR"`. They evaluate to *unknown*
  and cannot be published as verified.
- **Unmapped conditions:** conditions no field can express go in `unmapped_conditions`. They
  are shown to the student as "Check manually".
- **Other scheme blocks:** `benefit` (amount only if `amount_verified`), `required_documents`
  (with financial-year validity), `sources`, `verification` and `catalogue`.
  - `verification` holds `status`, `review_level`, `lifecycle`, `gr_refs`, `open_issues` and
    `human_reviewed=false`.
  - `catalogue` holds the level, the portal, target groups and education levels.

### 7.2 Engine (`backend/app/rules/engine.py`)
- **Three-valued logic:**
  - `all`: any fail gives fail, else any unknown gives unknown, else pass;
  - `any`: any pass gives pass, else unknown, else fail;
  - `not`: swaps pass and fail.
- **Outcome per scheme:** ELIGIBLE, NOT_ELIGIBLE, or CANNOT_DECIDE (with the missing fields).
- A type mismatch gives *unknown*; the engine never guesses.
- Every node produces a trace entry (value used, its source document and trust, rule quote).
- `boundary.py` generates boundary probes; `todo_check.py` lists unverified values.
- **No LLM is involved anywhere in this path.**

### 7.3 Versioning (`backend/app/schemes/versioning.py`)
- `schemes` has one row per `scheme_id`. `scheme_versions` holds the DSL and a status:
  `draft`, `needs_review`, `approved`, `published` or `archived`.
- `publish()` archives the previously published version. `rollback()` re-publishes an older
  one.
- Students and the engine only ever see **published** versions
  (`published_versions` / `published_schemes`).
- `real_catalogue.py` (via `load_real_schemes.py`) adds a **new** version only when a scheme's
  JSON changed. It never overwrites or deletes.

### 7.4 Validation (`backend/app/validation/layers.py`, `docs/VALIDATION.md`)
There are 7 layers:
1. schema;
2. field registry;
3. value ranges and types;
4. **grounding**:
   - the quote must be found in the source text;
   - a **numeric rule value must appear literally in its quote**, otherwise it is an error.
     Indian notation such as "8 Lakhs" or "2.5 lac" is understood;
5. logic: no duplicate or contradicting rules;
6. TODO check;
7. confidence.

Any error blocks publishing. This is why quotes must stay **verbatim**.

---

## 8. Real schemes and the GR evidence structure

Five files work together:

| File | Role |
|---|---|
| `backend/data/scheme_inventory.yaml` | Every scheme discovered on official portals: MahaDBT 1.0 (55 pages) and NSP (23). `status`: verified (encoded), awaiting_source, incomplete (read, not encodable; `notes` gives the reason), out_of_scope. |
| `scripts/build_real_schemes.py` | Hand-written rules per scheme. Each rule quotes the **MahaDBT page sentence verbatim**. Helpers: `r()`, `anyof()`, `allof()`, `doc()`, `scheme()`, `_ebc()`. The batches are marked with comments (batch 3, 4, 5). |
| `backend/data/gr_review.yaml` | **GR cross-check evidence.** See the structure below. |
| `backend/data/real_scheme_cases.yaml` | 104 reference personas with expected outcomes, written from the clauses, **not** by running the engine. `review_status: needs_human_review`. |
| `docs/research/*.md` | Generated reports: SCHEME_INVENTORY, ACCURACY_REPORT (personas 145/145) and GR_REVIEW. |

**Structure of `gr_review.yaml`:**
- `documents.gr_N` records the url, sha256, page count, readability (text / scanned /
  partly_scanned / legacy_font / unavailable) and `contains` (GR number, date, department,
  pages, note).
- `schemes.<id>` records:
  - `level`: portal_only / gr_partial / gr_checked / gr_unavailable;
  - `lifecycle`: active / review_due / cohort_closed;
  - `gr_refs`, `confirmed`, `not_verifiable` and `conflicts`;
  - `corrections`: `add_rule`, `replace_rule` (with `target`), `add_manual` or `set_benefit`,
    each with `doc`, `page`, a verbatim GR `quote` (an English gloss in brackets is allowed)
    and `why`.
- `build_real_schemes.py` applies the corrections:
  - the rule's source becomes `mahadbt_pdf_N` with that page;
  - the level, lifecycle, refs and open issues go into the scheme's `verification` block,
    which the UI shows.
- `human_reviewed` is **always false**: no human has signed off on any scheme yet.

The tests that tie it together are `tests/test_real_schemes.py`, `tests/test_gr_review.py` and
`tests/test_dsl_and_catalog.py`. They check:
- every scheme passes validation;
- the inventory matches the JSON;
- the persona expectations are met and persona ids are unique;
- every correction is applied with its GR source;
- the review level matches.

**Coverage (2026-12-07):**
- All 55 MahaDBT 1.0 pages have been read.
  - **50 encoded:** 25 gr_checked, 20 gr_partial, 5 gr_unavailable. Lifecycle: 10
    review_due, 1 cohort_closed.
  - **5 incomplete** (selection-only schemes): AMS junior and senior, Dakshina, Research
    Adhichatra, JNU.
- **NSP:** 5 encoded from official guideline PDFs, 15 awaiting, 3 out of scope (see §13).
- GR PDFs were downloaded only to a temporary scratch folder, which may be gone. The
  SHA-256, URL and page of each one are recorded in `gr_review.yaml`, so anyone can download
  them again and compare.

**MahaDBT 2.0** (`mahadbt2.maharashtra.gov.in`, for AY 2026-27 applications) sits behind a
login. It was **not** opened or compared (rule 8). The rules come from MahaDBT 1.0 pages and
their GRs.

---

## 9. Gemini integration (implemented and real-API tested 2026-12-07)

Gemini reads uploaded documents. It never decides eligibility (rule 1): its values are
grounded, normalised, shown to the student, and used only after the student confirms.
Full write-up: `docs/PROGRESS.md`, section "Gemini document reading".

- **Provider:** `GeminiProvider` in `backend/app/llm/providers.py`. It uses REST over httpx
  (no SDK, nothing new to install). The key goes in the `x-goog-api-key` header, never in
  the URL. Output is JSON plus `responseJsonSchema`, and it retries without the schema if
  the API rejects it. Errors become `ProviderUnavailableError(code)`:
  quota / timeout / auth / server / network / bad_request / blocked.
- **Prompt:** `backend/app/llm/prompts/doc_read_gemini.v1.md`.
- **When Gemini is used** (`backend/app/documents/ai_reader.py`): `DOC_AI_PROVIDER=gemini`
  and `GEMINI_API_KEY` set, **and** the student granted the `ai_cloud` consent. Otherwise
  the offline reader runs, as before.
- **Privacy:** an Aadhaar card image is never sent. Other pages are sent with the OCR lines
  holding a masked Aadhaar number blacked out.
- **Failure handling:** any failure falls back to the offline reader, and
  `documents.extract_info.fallback` records why. The UI explains it.
- **Rule 3:** only confirmed documents feed the profile and eligibility
  (`consistency/checker.py`).
- **Configuration** (`backend\.env`, git-ignored; never commit a key):
  ```powershell
  $env:DOC_AI_PROVIDER = "gemini"
  $env:GEMINI_API_KEY = "<paste your key>"   # optional: GEMINI_MODEL, GEMINI_TIMEOUT_S, DOC_AI_VISION
  ```
  `LLM_PROVIDER=gemini` also works for the other LLM features (GR drafts, assistant), but
  that path was not evaluated.
- **Real API tests** (cost a request each):
  `backend\.venv\Scripts\python.exe scripts\gemini_smoke.py`, or
  `$env:RUN_REAL_GEMINI="1"` then `pytest tests/test_gemini.py -k real` (3 tests, passed
  2026-12-07). Every other test is mocked; conftest forces `DOC_AI_PROVIDER=local`.
- **Model:** `gemini-2.5-flash` returns 404 for new keys. The default is
  `gemini-3.5-flash-lite` with `GEMINI_THINKING=low` (about 3 s per page; 3.5 Flash took
  47–115 s).
- **Migration 0011** adds `documents.extract_info`. It has been applied to `local.db`
  (backup: `backend/data/local.db.bak-20261207-gemini`).

---

## 10. Completed features (verified by tests unless marked)

| Area | Status |
|---|---|
| Auth: register (student), login (all roles), JWT with rotating httpOnly refresh cookie, rate limit, roles (server and client) | ✔ tests + e2e `roles.spec.ts` |
| Documents: upload, quality gate, offline OCR with boxes, classify, extract, confirm/edit, encrypted storage, 24 h purge, delete | ✔ tests + e2e |
| Consistency: names, DOB, gender, category, validity, Secure QR (TEST keys), trust levels | ✔ tests |
| Rule engine, trace, roadmap, what-if, PDF report, upload pack, disclaimer | ✔ tests + e2e |
| Guided profile (onboarding): only fields that published rules use | ✔ tests |
| Scheme browser (`/student/schemes`), with GR quotes and "open GR at page N" | ✔ tests |
| Pipeline A: ingestion, 7-layer validation, reviewer queue with diff, publish/rollback | ✔ tests (mock LLM) |
| RAG + assistant agent (6 tools, guardrails, citations) | ✔ tests (mock LLM) |
| Institutions (consent-gated dashboard, analytics, reminders, invites), super-admin college linking | ✔ tests |
| Operator (CSC) mode | ✔ tests |
| Monitoring: official-source registry, SHA-256 change detection, manual path for MahaDBT/myScheme/DigiLocker | ✔ tests |
| Application workspace: readiness → approval → hand-off to the official portal, with the reference entered by the student | ✔ tests (no submission, by design) |
| i18n en / mr / hi for all UI text | ✔ (Marathi and Hindi labels written by the agent; **not reviewed by a native speaker**) |
| 50 real MahaDBT schemes + 5 NSP schemes, GR / guideline evidence, 114 personas | ✔ tests; **human sign-off pending** |
| Evaluations (10) | ✔ `docs/EVALUATION.md`, `docs/eval_results/` |

---

## 11. Remaining tasks, known bugs and limitations

### 11.1 Mock or incomplete integrations (do NOT call these complete)
| Integration | Real state |
|---|---|
| **Gemini** | Implemented for document reading (§9). Mocked tests plus **3 real API tests passed** (synthetic Marathi certificate, PNG and PDF, `gemini-3.5-flash-lite`). Real scans are not yet tried. |
| **Claude provider** | Code and a fake-client test exist; **never run against the real API** here. |
| Embeddings | Mock only; no real embedding model. |
| **DigiLocker** | **Mock only** (`DIGILOCKER_MODE=mock`, local `mock_digilocker/`). Real mode needs partner onboarding through API Setu. |
| **MahaDBT / MahaDBT 2.0** | Not integrated: an official link only. No login, scraping or submission (rule 8). |
| myScheme | Not used. |
| E-mail | Console notifier verified; the SMTP path exists but is **untested** (Mailpit runs only in Docker). |
| Docker / PostgreSQL / Celery / Redis | **Not exercised on this machine.** All verification used SQLite with eager jobs. |
| Secure QR | Real signature logic, verified with **TEST keys only**. No UIDAI certificate. |
| OCR | Real (RapidOCR, offline). |

### 11.2 Data and accuracy limitations
- **No scheme is human-reviewed.** `human_reviewed=false` everywhere, and the persona set is
  `needs_human_review`. **Do not claim 100% accuracy.**
- **gr_partial (20) and gr_unavailable (5) schemes:** some rules come from the portal page
  only; see `open_issues` and `docs/research/GR_REVIEW.md`.
- **Conflicts recorded but not resolved** (a human must decide), for example:
  - VJNT/SBC maintenance income limit: page ₹1 lakh vs the GR's tie to the GOI post-matric
    limit;
  - Vidyaniketan amount: page ₹100/month vs GR ₹1,000 and ₹1,500 per year;
  - EBC junior merit "boys only" wording;
  - Eklavya part-time work;
  - DMER minority study outside Maharashtra.
- Many GRs are scanned 1960s–2000s orders read visually; some pages were not read (listed in
  `gr_review.yaml` notes). Lifecycle `review_due` marks schemes whose rates or limits are old.
- **"Pass" means the encoded conditions are met. It is not a sanction.** Selection-based
  schemes add a merit selection that is shown as a manual check.
- **MahaDBT 2.0 rules were never compared**, because of the login.
- The Marathi and Hindi UI text has not been reviewed by a native speaker.

### 11.3 Known bugs and technical debt
- The frontend bundle is about 500 kB in one chunk (no route code-splitting); Vite shows a
  warning.
- Accessibility was checked with a script, not axe or a screen reader; colour contrast was
  not re-measured.
- `users` holds about 210 throwaway e2e student accounts in the demo DB; harmless, but they
  clutter the admin list.
- `docs/BUSINESS_FLOW.md` has not been checked against the MahaDBT 2.0 user manual.
- `scripts/build_real_schemes.py` is about 3,700 lines. It works, but a future refactor could
  split it per department. **Keep the quotes verbatim** if you do.
- In local mode, `make` targets do not work: they are Docker-only. Use `scripts/local.ps1`.

### 11.4 Security limitations
- Dev secrets (`JWT_SECRET`, `STORAGE_KEY`) are dev values. The app refuses to start with
  `APP_ENV=production` and the dev JWT secret; set real values for any deployment.
- `COOKIE_SECURE=false` for local http; it must be `true` behind https.
- Demo passwords are synthetic and printed in `.env.example`; delete the demo accounts in
  any real deployment.
- There is no production deployment, hardening review, penetration test, backup policy or
  key rotation.
- Uploaded documents are encrypted at rest with Fernet, and originals are purged after 24 h.
  Extracted fields stay until the user deletes them.
- Ingesting URLs is off unless `INGEST_ALLOWED_HOSTS` is set; MahaDBT, myScheme and
  DigiLocker are always blocked.

---

## 12. Next steps, in priority order

1. **Back up `local.db` and commit the current work** after the owner reviews it. About 100
   files are uncommitted; use small commits by area (see `CLAUDE.md`).
2. **Human review of the 69 real schemes.** A second person checks each scheme against its
   GR, using `docs/research/GR_REVIEW.md` and the open issues, and resolves the recorded
   conflicts. Mark it in `gr_review.yaml`; adding a reviewer name and date field is an open
   design choice. Also review the 143 personas.
3. **NSP:** 19 of 20 are encoded. PMSS CAPF is left: its PDF is a scan, so it needs OCR and
   manual reading first (§13). The Shahu EBC caste question was checked against the GRs and is now
   a cited manual check plus an open issue (a reviewer decides). Also note the demo student's
   empty answers (see `docs/PROGRESS.md`, "NSP batch 2").
4. **Gemini:** try real (consented, non-sensitive) Marathi and Hindi scans of every
   document type and record accuracy. Only synthetic documents have been tested with the
   real API (§9).
5. Run the system once in **Docker** (`make up`, `make test`) to exercise PostgreSQL, Celery,
   Redis and Mailpit SMTP; fix any differences from SQLite.
6. Have a native speaker review the Marathi and Hindi text.
7. Frontend route code-splitting; an axe accessibility scan.
8. When the owner gets official access, compare the rules with MahaDBT 2.0 **manually**
   (no automation), and update `BUSINESS_FLOW.md`.
9. Optional: split `build_real_schemes.py` by department; add a reviewer sign-off field to
   `Verification`.

---

## 13. NSP batch: status at hand-over

**NSP schemes are encoded differently from MahaDBT schemes**, in `scripts/build_real_schemes.py`,
section "NSP central schemes":
- The helpers are `nsp_scheme()`, `g()` (a rule with a guideline page) and `_aicte()`.
- Rules quote the **official guideline PDF verbatim, with its page**; there is no portal-page
  step and no `gr_review.yaml` entry.
- `apply_gr_review()` skips schemes whose `catalogue.portal == "NSP"`.
- Each scheme has `state: "IN"`, `scheme_id` prefix `in_nsp_`, `source_kind: guidelines`, and
  the guideline URL and SHA-256 in `sources` / `gr_refs`.
- Tests: `test_nsp_schemes_quote_their_official_guideline` in `tests/test_gr_review.py`.

**Encoded (5):** `in_nsp_csss` (PM-USP CSSS), `in_nsp_aicte_pragati_degree`,
`in_nsp_aicte_pragati_diploma`, `in_nsp_aicte_saksham_degree` and
`in_nsp_aicte_saksham_diploma`. All are published, with personas 105–114.

**Known limits of these 5:**
- The AICTE guidelines on NSP are dated July 2020 (AY 2020-21); a newer one may exist.
- The AICTE first-year / lateral-entry rule covers fresh applications only, not renewals.
- These are manual checks: two girls per family, gap ≤ 2 years, and the CSSS 80th
  percentile.

**UPDATE (NSP batch 2):** 14 of the 15 below are now encoded and published:
- personas 115–143;
- all 148 quotes machine-checked against their cited page;
- 3 new family fields (`parent_listed_worker`, `ward_of_rpf_rpsf`,
  `swanath_hardship_category`).

Only **PMSS CAPF** remains (`incomplete`: the PDF is a scan). The list is kept for history.

**Originally remaining (15 `awaiting_source`, in the suggested order):**
1. NMMSS;
2. UGC PG;
3. PM YASASVI college and school;
4. Top Class SC and ST top class;
5. DEPwD pre-matric, post-matric and top class (one 61-page PDF);
6. ICAR NTS-UG;
7. Labour wards post-matric;
8. AICTE Swanath degree and diploma (one identical PDF);
9. PMSS Railways;
10. PMSS CAPF (scanned: needs OCR or visual reading).

The download URLs are in `backend/data/scheme_inventory.yaml` (the `url:` of each `nsp_*`
key), and the SHA-256 values are in `docs/PROGRESS.md` (NSP batch section).

**How to encode one** (about 20 minutes each):
1. Download the guideline PDF from its inventory URL to a temporary folder (not the repo).
   Record the SHA-256 and extract the text with PyMuPDF.
2. Add an `nsp_scheme(...)` entry. Copy the exact sentences as quotes with their PDF page,
   and turn non-encodable conditions into `unmapped` sentences, also verbatim, with a page.
   - Numeric values must appear literally in their quote ("Rs. 8 lakh" counts as 800000;
     "first" / "second" count as 1 / 2; the word "two" does **not** count).
   - A new profile field must be added to `app/rules/field_registry.yaml`,
     `app/profile/onboarding.py` (SECTIONS) and the i18n `fields` labels in en, mr and hi.
3. Set the inventory entry to `status: verified, scheme_id: in_nsp_<key>`.
4. Add personas (a positive case, each boundary, and negatives) to
   `backend/data/real_scheme_cases.yaml`.
5. Run the pipeline in §6.4, then the full test suite.

**Do not** encode a scheme whose eligibility depends only on selection (rank or committee).
Mark it `status: incomplete` with `notes:` instead, as was done for the MahaDBT AMS, Dakshina,
Research and JNU schemes.

---

## 14. Final verification at hand-over (2026-12-07, local mode)

- (Updated after NSP batch 2.) Backend `pytest`: **971 passed**; ruff check, ruff format
  --check and mypy: clean.
- Frontend: `tsc --noEmit` clean, eslint clean, vitest **59 passed**, Playwright **6
  passed**.
- Reference personas: **196/196 expectations met** (143 personas); see
  `docs/research/ACCURACY_REPORT.md`.
- `GET /api/schemes` lists **69 real schemes** (50 MahaDBT, 19 NSP).
- Nothing is committed or pushed. The database was not reset.

## 15. Student experience update (2026-12-07)
Details and test results: `docs/PROGRESS.md`, last section.
- **Profile by education level:** see `SHOW_FOR_LEVEL`, `REQUIRED_IF` and `stale_answers` in `app/profile/onboarding.py`.
  - Academic detail fields (`school_class`, `degree_name`, `current_semester`, `latest_cgpa`, ...) are in the registry but **used by no rule**.
- **Validation:** `app/profile/validation.py` and `frontend/src/features/profile/validate.ts`.
  - `PUT /api/profile/answers?section=<key>` also enforces conditionally required answers.
- **Checklist:** scheme filter (`?scheme=`), official wording (`DocumentCheck.note`), and "For you" hints (`levelHint`).
- **Documents:** `GET /api/documents` gives `duplicate_of` for a re-uploaded identical file.
- **Year reminder:** `GET /api/profile/form` gives `update_year_reminder`.
- Backend 1006 passed / 3 skipped; vitest 66 passed. Nothing committed.

## 16. Results redesign, official links & application preparation (2026-12-07)
- **Migration `0012`** (`0012_application_draft.py`) adds `application_records.draft_data` (applied non-destructively to `local.db`).
- **Results & Scheme Detail:** `SchemeResult` includes `department`, `portal`, `application_window`, `guideline_urls`, and `official_link_is_general`. `StudentResultsPage.tsx` places schemes at the top with 4 buckets (Eligible, Eligible — manual check, Need more info, Not eligible), search, and portal filter; `SchemeDetailPage.tsx` adds inline `TraceTree` breakdown, document readiness badges, and separated guideline vs. portal links.
- **Application Preparation (`ApplyPage.tsx`, `applications/service.py`):** Prefilled, section-grouped editable form (`save_draft` action), locked confirmed-document fields, `preparation_status` tracking, and `.txt` prepared summary download.
- **Checks:** Backend `1011 passed, 3 skipped`, `ruff` & `mypy` clean; Frontend `tsc`, `eslint`, and `vitest` `66 passed` clean. Nothing committed.

## 17. Student experience audit, validation & journey helpers (2026-12-07)
- **Profile & Guidance:** Added `institution_name` and `academic_year` (profile-only) to `field_registry.yaml` and `onboarding.py`; upgraded 5-part `hints.*` in `en`/`mr`/`hi`.
- **Validation:** Added `invalid_dob`, `invalid_academic_year`, client-side `before_birth`, fixed `above_scale` in `validate.ts`, parsed ISO dates in `PUT /api/profile/answers`, and added `certificate_number` sanity validation in `api/documents.py`.
- **Checklist:** Expanded `levelHint` across all core Maharashtra/NSP document types and added `MULTI_PAGE_DOC_TYPES` (`All pages / combined PDF` badge) in `DocumentChecklist.tsx`.
- **New Features:** `StudentNav.tsx` live step badges, `GradeScaleHelper.tsx` (guidance-only SGPA/CGPA helper), and `CertificateValidityHelper.tsx` (current Indian FY & validity pre-check).
- **Pending extraction limitations:** Rotated-photo extraction, genuine certificate samples, Hindi sample coverage, and full 60-file evaluation remain pending validation. Nothing committed.

## 18. Roadmap: Conversational Voice-to-Application Auto-Fill (Future Feature)
- **Status:** `NOT DONE` (assessed & documented in `docs/PROGRESS.md`; **do not implement** until official portal form schemas/integration possibilities are verified per supported scheme).
- **Reusable base:** `assistant.py` / `agent/orchestrator.py` (text chat + guardrails), `profile/onboarding.py` + `validation.py`, `documents/` (Gemini extraction + mandatory confirmation), `consistency/` (`user_report`), and `applications/service.py` (`draft_data`, `FIELD_SECTION`, `APP_ONLY_SPECS`, `.txt` export, official portal hand-off).
- **Portal boundary:** MahaDBT and NSP have no public submission API and use OTP/CAPTCHA/Aadhaar auth; future implementation must produce a scheme-specific prefilled draft and guided field-by-field transfer without automating external portals or using unconfirmed AI values.
- **Phase 2A Batch 1 Research (`docs/research/FORM_MAPPING_PHASE2A.md`, 2026-12-07):** Researched `in_nsp_pwd_pre_matric` (School), `mh_school_open_merit_junior` (11th/12th), `mh_dte_shahu_fee_ebc` (UG), and `mh_dhe_eklavya` (PG) against official `scholarships.gov.in`, `depwd.gov.in`, and `mahadbt.maharashtra.gov.in` sources. All 4 are **Partially verified** (official scheme/profile/OTR docs verified; live forms behind login). Recommended Batch 2: `mh_sjsa_goi_post_matric_sc`, `mh_obc_post_matric`, `in_nsp_csss`, `mh_dte_panjabrao_hostel`. Nothing committed.
- **Phase 2A Batch 2 Research (`docs/research/FORM_MAPPING_PHASE2A.md`, 2026-12-07):** Researched `mh_sjsa_goi_post_matric_sc`, `mh_obc_post_matric`, `in_nsp_csss` (guideline PDF verified), and `mh_dte_panjabrao_hostel`. All 4 are **Partially verified** (live submission screens behind MahaDBT 2.0 / NSP OTR login). Confirmed portal-base reuse (`mahadbt_base_profile` / `nsp_otr_base`) and identified scheme-specific conditional gaps (`hsc_roll_number`, `father_deceased`, `parent_registered_labour`, `parent_marginal_landholder`, `hostel_accommodation_type`, NCL & professional-course Caste Validity). Recommended Batch 3: `mh_tdd_goi_post_matric_st`, `mh_vjnt_post_matric`, `mh_dhe_shahu_fee_ebc`, `in_nsp_merit_cum_means_minority`. Nothing committed.
- **Phase 2A Batch 3 Research (`docs/research/FORM_MAPPING_PHASE2A.md`, 2026-12-07):** Researched `mh_tdd_goi_post_matric_st`, `mh_vjnt_post_matric`, `mh_dhe_shahu_fee_ebc`, and `in_nsp_merit_cum_means_minority` (noting it is not currently in the 69 published schemes). All 4 are **Partially verified** (live forms behind login). Confirmed `mahadbt_base_profile` / `nsp_otr_base` reuse and identified `previous_mahadbt_application_id` (DHE renewal) and `institution_verification_form` (NSP MCM). Recommended Batch 4: `mh_minority_professional_dte`, `mh_dhe_panjabrao_hostel`, `mh_sjsa_freeship_sc`, `mh_tdd_freeship_st`. Nothing committed.

## 19. Conversational Voice/Text-to-Application Auto-Fill (2026-12-07)
- **Implemented (`backend/app/intake/`, `backend/app/api/intake.py`, `frontend/src/features/intake/`):**
  - `GET /api/intake/next`, `POST /api/intake/parse` (en/mr/hi deterministic parser + validation + document conflict detection), and `POST /api/intake/confirm` (explicit confirmation -> `ProfileAnswer` + `ApplicationRecord.draft_data`).
  - `ConversationalIntakePanel.tsx` + `useSpeechInput.ts` (`en-IN`, `mr-IN`, `hi-IN` Web Speech API with editable transcript & text fallback), mounted on `StudentAssistantPage.tsx` and `ApplyPage.tsx`.
- **Reused without duplication:** `onboarding.py`, `validation.py`, `consistency/service.py`, `applications/service.py` (`FIELD_SECTION`, `APP_ONLY_SPECS`, `save_draft`), and existing DB schema (no migration needed). Deterministic eligibility and official-portal hand-off preserved. Nothing committed.

## 20. Registration, Institute Approval & Complete System Audit (2026-12-07)
- **Audit Report:** `docs/audits/COMPLETE_SYSTEM_AUDIT_2026-12-07.md`.
- **Migration `0014`** (`0014_institution_registration.py`, applied non-destructively to `local.db`) adds `status` (default `approved` for existing rows; `pending` for public registrations), `address`, `contact_email`, `contact_phone`, `registration_number`, and `review_note` to `institutions`.
- **Registration & RBAC:** `POST /api/auth/register` (`extra="forbid"`, `student`/`citizen` -> `Role.STUDENT`), `POST /api/auth/register-institute` (`pending` institution), `GET /api/institute/status` + `403` gating for `pending`/`rejected` institutes, `POST /api/admin/institutions/{id}/review` (`approved`/`rejected` + audit), and Admin-only Operator/Reviewer/Admin creation (`POST /api/admin/users`).
- **Verification:** Backend `1021 passed, 3 skipped` (`ruff`, `mypy` 138 files clean); Frontend `69 passed` (`tsc`, `eslint` clean); all 5 roles verified live on `http://localhost:5173`. Nothing committed.
