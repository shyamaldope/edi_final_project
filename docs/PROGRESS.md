# PROGRESS

One section per phase (SPEC §14): what was built, how to run/demo it, test results, known gaps.

**Run modes**
- **Docker (main):** `make up`, `make test`, … (PostgreSQL + pgvector, Redis, Celery, Mailpit).
- **Local mode (no Docker):** `.\scripts\local.ps1 <setup|migrate|seed|api|web|test|lint|eval>`.
  Uses SQLite (`backend/data/local.db`) and runs background jobs in-process. Same code,
  same tests. Code that needs PostgreSQL-only features (pgvector) has a plain-Python
  fallback, chosen by `app.core.db.is_postgres()`.

Demo logins (synthetic, after seeding): `student@demo.test`, `institute@demo.test`,
`operator@demo.test`, `reviewer@demo.test`, `admin@demo.test`, all with the
`SEED_DEMO_PASSWORD` from `.env.example`.

---

## Phase 0: Foundation

**Built**
- Backend: FastAPI app factory, Pydantic settings (env only), SQLAlchemy 2 models
  (`users`, `refresh_tokens`, `audit_log`, `llm_calls`), Alembic migration `0001`.
- Auth: argon2 passwords, 15-min JWT access token (in memory on the client) +
  7-day rotating refresh token in an httpOnly cookie, revocation table, login rate
  limit (slowapi), audit rows for register/login/failed login/logout/user creation.
- Roles: `student`, `institute_admin`, `operator`, `reviewer`, `super_admin`;
  `require_roles()` dependency; one placeholder area endpoint per role.
- PII: `mask_aadhaar()` + a logging filter installed on every handler.
- LLM: `LLMClient` (versioned prompt files, Aadhaar masking, `<document_data>`
  wrapping, JSON-schema output, validation + 2 retries, `llm_calls` logging);
  `MockProvider` only. Deterministic `MockEmbedder` (feature hashing).
- Jobs: Celery app (`jobs.ping`); eager in-process mode when `REDIS_URL` is empty.
- Frontend: React + Vite + TS strict, Tailwind with shadcn/ui-style components,
  TanStack Query, react-i18next (en/mr/hi), language switcher, login/register,
  role-protected area pages, status badge (icon + text), disclaimer footer on every page.
- Infra: `docker-compose.yml` (db, redis, api, worker, beat, web, mailpit,
  mock-digilocker), `Makefile`, GitHub Actions CI, `scripts/local.ps1`.

**Test results (local mode, verified 2026-12-06)**
- Backend: 84 passed (pytest, SQLite). ruff check + format: clean. mypy strict: clean.
- Frontend: 19 passed (vitest). eslint: clean. tsc: clean. `vite build`: OK.

**Acceptance criteria**
| AC | Status |
|---|---|
| `make up` runs everything | **Not verified.** Docker Desktop on this machine fails at start (stale AF_UNIX socket files it cannot rename; error "The file cannot be accessed by the system"). Compose file is written but has never been run. |
| CI green | **Not verified.** No GitHub remote yet. The same commands pass locally. |
| Login works for all roles | **Verified by tests** (API matrix for all 5 roles × 5 areas, and UI login → own area page). |

**Known gaps**
- Marathi/Hindi strings were written by Claude and need review by a native speaker.
- Real LLM providers are not wired (mock only).

---

## Phase 1: Rule DSL, engine, decision trace

**Built**
- `app/rules/dsl.py`: Pydantic DSL (condition / all / any / not; operators
  `== != < <= > >= in not_in between exists`), strict (`extra="forbid"`).
- `app/rules/field_registry.yaml` + `registry.py`: 18 allowed profile fields with
  type, unit, range, enum values and source document types.
- `app/rules/engine.py`: three-valued logic (pass/fail/unknown) → `ELIGIBLE`,
  `ELIGIBLE_BUT_DOCUMENT_ISSUES`, `NOT_ELIGIBLE`, `CANNOT_DECIDE`; document checks
  (missing, financial year, expiry, future issue date, blocking issues); trace JSON
  per node with expected/found, value source (document + field id + trust) and GR
  source (doc, page, quote). `age` derived from `date_of_birth`.
- `app/rules/boundary.py`: limit−1/limit/limit+1 probes with independently computed
  expectations. `app/rules/todo_check.py`: lists every `TODO_VERIFY_FROM_GR`.
- Versioned storage (`schemes`, `scheme_versions`, migration `0002`), publish guard
  (refuses TODOs), archive-on-publish, rollback as a new version.
- API: `GET /api/schemes`, `GET /api/schemes/{id}`, `POST /api/eligibility/preview`,
  `GET /api/admin/todo-verify`.
- Data: 8 **synthetic** schemes + synthetic GR texts (`scripts/generate_synthetic_schemes.py`);
  2 **gold** skeletons (all official values `TODO_VERIFY_FROM_GR`, see
  `backend/data/gold_schemes/README.md`). `backend/eval/profiles.jsonl` (100 profiles)
  with expected results from a hand-written oracle (`scripts/generate_profiles.py`).
- `scripts/evaluate.py` framework + first evaluation (`engine`).

**Test results (verified 2026-12-06, local mode)**: backend 145 passed; ruff + mypy clean.
Engine vs oracle: 800/800 correct (100.0%), 0 false ELIGIBLE. Boundary tests: all
probes of all 8 synthetic schemes pass.

**AC**: 100% on hand-written engine tests ✔. Trace links to the rule source ✔
(`test_trace_links_rule_source_and_value_source`).

**Known gaps**: gold schemes cannot be used until you fill them from real GRs.

---

## Phase 2: Scheme ingestion core

**Built**
- Connectors (`app/ingestion/connectors.py`): manual upload, URL fetch, bulk CSV.
  URL fetch is off unless the host is in `INGEST_ALLOWED_HOSTS`; MahaDBT, myScheme
  and DigiLocker hosts are **always** refused (rule 8); robots.txt respected; http(s)
  only; size limit; PDF or UTF-8 text only. CSV rows with local paths work only from
  the CLI, inside the given import folder (path traversal refused).
- Parsing (`parsing.py`): PyMuPDF text layer; pages without text are rendered and
  OCR'd with RapidOCR (offline, `[ml]` extra). Chunking (`chunking.py`) by section
  heading with `{page, section, lang}`; sentence splitter keeps "Rs. 2,50,000" whole.
- Embeddings: mock embedder per chunk, stored as JSON (pgvector column comes in Phase 7).
- Extraction (`extraction.py` + prompt `llm/prompts/rule_extract.v1.md`): structured
  JSON (flat list of conditions with `negated` and `any_group`, unmapped conditions,
  documents, benefit), every condition with page + exact quote, through `LLMClient`
  (Aadhaar masking, `<document_data>` wrapping, validation + retries, `llm_calls` log).
  `assemble_dsl()` builds a **`needs_review`** draft; the benefit amount is always
  `amount_verified: false`. Nothing is published by ingestion.
- Pipeline (`pipeline.py`) + Celery task `jobs.ingest_gr`; extraction cached by file
  hash + prompt version + model (same file again = no new LLM call).
- Tables `sources`, `source_chunks`, `ingestion_jobs` (migration `0003`).
- API (reviewer / super_admin): `POST /api/ingest/upload`, `/url`, `/csv`,
  `GET /api/ingest/jobs`, `/jobs/{id}`, `/sources/{id}`. Audit rows for start/refusal.
- Optional real provider `ClaudeProvider` (`LLM_PROVIDER=claude`, `pip install -e ".[claude]"`,
  model `claude-opus-5-5`, structured outputs, server-side refusal fallback enabled).
  Tested only with a fake client; **never called against the real API** here.
- Data: `scripts/generate_synthetic_gr_pdfs.py` → 8 digital synthetic GR PDFs + 2
  scanned (image-only, rotated, noisy) variants in `backend/data/synthetic_grs/pdf/`.
- CLI: `scripts/ingest_grs.py --synthetic-demo | --csv … --import-dir …`
  (`.\scripts\local.ps1 ingest`, `make ingest`).
- Evaluation `extraction` (`app/evaluation/extraction_eval.py`).

**Test results (verified 2026-12-06, local mode)**: backend 174 passed (30 new);
frontend 19 passed; ruff + format + mypy clean.

**Extraction eval** (`python scripts/evaluate.py --all`): digital PDFs P 100% / R 93.1% /
F1 96.4%, documents F1 100%, benefit 100%, quotes grounded 100%; scanned (OCR) F1 92.3%.
**Read this honestly:** in mock mode the "model" is `heuristic_responder`, a keyword/regex
extractor written alongside the synthetic GR templates, so these numbers show the
pipeline works end to end; they are a pattern baseline, not LLM quality. Misses are
real: "post-matriculation course" / "recognised course" (domain knowledge) and one OCR
line where spaces were lost.

**AC "Gold GRs ingest into a draft DSL with quotes"**: ✔ for the synthetic GRs
(test `test_upload_runs_pipeline_and_creates_review_draft`, CLI run of all 8).
**Not done for the real gold GRs**: there are no real GR PDFs in the repo (we must not
invent or scrape them). Drop the real PDFs in via upload/CLI once you have them.

**Known gaps**
- Marathi scanned GRs: RapidOCR reads Latin script only. Tesseract `mar` is not wired.
- The any-group structure is built but the eval scores rules, not tree shape.
- Gemini / Ollama providers not implemented (mock + Claude only).
- No ingestion UI yet: it comes with the reviewer UI in Phase 3.
- Change detection / diff (F15) is planned for Phase 3/8.
