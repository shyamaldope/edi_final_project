# Architecture

**Golden rules** (CLAUDE.md): the LLM extracts and explains, **the rule engine decides**;
nothing AI-extracted reaches users without validation and human approval; every claim traces
back to a document field and/or a GR quote.

```
                 ┌────────────── Frontend: React + Vite + TanStack Query (en/mr/hi) ─────────────┐
                 │ Student: documents · results/trace/roadmap/what-if · assistant                 │
                 │ Institute dashboard · Operator mode · Reviewer queue · Admin                   │
                 └───────────────────────────────────┬───────────────────────────────────────────┘
                                                     │ REST (JWT access token + refresh cookie)
┌──────────────────────────────────────────── FastAPI backend (app/) ─────────────────────────────────────┐
│ Pipeline B: citizen documents                   │ Pipeline A: scheme knowledge                           │
│ upload / camera / DigiLocker (mock)             │ upload or allow-listed URL (ingestion/connectors)      │
│ → quality gate (documents/quality)              │ → parse PDF text, OCR if scanned (ingestion/parsing)   │
│ → preprocess → OCR with word boxes (ocr)        │ → chunk by heading/page → embed (rag/, llm/embeddings) │
│ → classify (classify) → extract fields (extract)│ → LLM rule extraction ×2 (ingestion/extraction)        │
│ → student confirms / edits values               │ → 7 validation layers (validation/)                    │
│ → Secure QR check (consistency/secure_qr)       │ → review task + diff (review/) → human approves        │
│ → cross-document consistency + trust levels     │ → versioned publish / rollback (schemes/versioning)    │
│   → verified Profile (consistency/checker)      │ → change detection by hash (ingestion/change_detect)   │
│ → RULE ENGINE (rules/engine) ◄──────────────────┼── published scheme versions only                       │
│ → results, trace, roadmap, what-if, PDF report, upload pack (results/)                                   │
│ Assistant agent, tools only (agent/) · RAG search (rag/) · Notifications (notifications/)               │
│ Institutions + analytics (institutions/) · Operator sessions (operator/) · Privacy/audit (api/privacy)  │
└───────────────┬────────────────────────────────┬────────────────────────────────┬──────────────────────┘
    PostgreSQL (Docker) / SQLite (local)   Celery + Redis / eager (local)   Encrypted files (Fernet), 24 h TTL
```

## Backend modules (`backend/app/`)

| Module | Responsibility | Uses an LLM? |
|---|---|---|
| `core/` | settings from env vars, DB session, JWT auth, roles, rate limit, Aadhaar masking | no |
| `documents/` | upload checks, quality gate (blur, darkness, glare, size), preprocessing, OCR with boxes (RapidOCR; PDF text layer first), type classification, field extraction, encrypted storage, 24 h purge | extraction (mock: deterministic parser) |
| `consistency/` | name matching (variants, initials, order), DOB/gender/category equality, validity (financial year, expiry, future dates), Secure QR signature check, the verified `Profile` with a trust level per value | no |
| `rules/` | DSL models, field registry, three-valued engine + decision trace, boundary probes, TODO check | **no** |
| `results/` | runs the engine on all published schemes, asks the missing questions, fix-it roadmap, what-if simulation, PDF report, upload pack | no |
| `ingestion/` | GR connectors (upload, allow-listed URL), parsing, chunking, rule extraction, pipeline jobs, change detection | extraction (mock: sentence patterns) |
| `validation/` | the 7 layers + confidence (see `VALIDATION.md`) | no |
| `review/` | review tasks, per-rule decisions, diff against the published version, publish | no |
| `schemes/` | loading scheme JSON, versions, publish/rollback; `real_catalogue.py` loads the verified real schemes (`data/real_schemes/`) as new versions, never overwriting; synthetic schemes are hidden from students unless `INCLUDE_SYNTHETIC_SCHEMES=true` | no |
| `monitoring/` | official-source registry (from `data/scheme_inventory.yaml` + the GR links of real schemes), scheduled scan, SHA-256 change detection, new-scheme detection on list pages, manual-upload path for MahaDBT/myScheme/DigiLocker (never fetched), changes re-extracted into review tasks (never auto-published), admin alerts | no |
| `profile/` | guided, progressive profile form: only fields a published rule uses, sections, show-if, document values locked | no |
| `applications/` | application workspace: eligibility → documents → field mapping with sources → manual checks → explicit approval → hand-off to the official portal → student-entered reference and portal status (kept apart from local progress) | no |
| `rag/` | GR passage corpus, hybrid BM25 + vector search with RRF, citations | embeddings only |
| `agent/` | assistant: guardrails → planner → max 4 tool calls → answer with sources; 6 tools (`get_my_results`, `explain_rule`, `run_what_if`, `search_schemes`, `get_fix_steps`, `rag_search`) | planning + wording (mock: rule-based planner) |
| `llm/` | one `LLMClient` (prompt files, injection wrapping, JSON-schema validation, retries, call log), providers (mock / Anthropic), embeddings | — |
| `institutions/` | colleges, invites, consent-gated dashboard, readiness snapshots, analytics with small-group hiding, reminders | no |
| `operator/` | CSC walk-in sessions with a temporary account deleted at the end | no |
| `digilocker/` | **mock** consent flow + XML certificate parsing; real mode disabled | no |
| `notifications/` | preferences, deadline/readiness reminders, report e-mail (console or SMTP) | no |
| `jobs/` | Celery app + daily jobs (purge, notifications, operator cleanup, GR change check) | no |
| `evaluation/` | the 10 evaluations behind `docs/EVALUATION.md` | baseline only |
| `api/` | FastAPI routers (see `docs/API.md`) | — |

**Where the LLM is allowed:** reading document text into fields, reading GR text into draft
rules, planning the assistant's tool calls and phrasing its answer. Every one of these has a
mock provider so the whole system and all tests run offline (CLAUDE.md rule 7). Prompts are
versioned files in `app/llm/prompts/*.vN.md`; document/GR text is wrapped as untrusted data;
Aadhaar numbers are masked before any text reaches a provider; each call is logged with the
prompt version, model, latency and tokens (`llm_calls` table).

**Where it is not:** eligibility, document validity, consistency, publishing. Those are plain
deterministic Python with unit tests.

## Data model (main tables, `app/models/`)

`users`, `refresh_tokens`, `consents` · `documents`, `extracted_fields` (value, confidence, box,
source method, user_edited) · `profile_answers`, `roadmap_steps` · `schemes`, `scheme_versions`
(DSL JSON, status) · `sources`, `source_chunks`, `ingestion_jobs` · `review_tasks` ·
`institutions`, `institution_members`, `institution_invites`, `readiness_snapshots` ·
`notifications`, `notification_prefs` · `operator_sessions` · `llm_calls` · `audit_log` ·
`monitored_sources`, `source_events`, `scan_runs` (0009) · `application_records` (0010).
Migrations: Alembic (`backend/alembic/`), the same on PostgreSQL and SQLite.

## Two ways to run

| | Docker (`make up`) | Local, no Docker (`scripts/local.ps1`) |
|---|---|---|
| Database | PostgreSQL 16 | SQLite `backend/data/local.db` |
| Background jobs | Celery worker + beat on Redis | Celery in eager mode (runs inline); `local.ps1 jobs` runs the daily jobs |
| E-mail | Mailpit | console log |
| Everything else | identical code | identical code |

The application code does not branch on the mode except in `jobs/celery_app.py` (eager when
`REDIS_URL` is empty) and the database URL.

## Frontend (`frontend/src/`)

`features/<area>/` holds the API hooks (TanStack Query) and components per area: `auth`,
`documents`, `results`, `assistant`, `review`, `institute`, `operator`, `notifications`.
`pages/` are the routed screens, guarded by role. All text goes through i18n keys
(`src/i18n/` en/mr/hi). Every result view and the PDF report show the disclaimer
"Pre-check only. Final verification by the government authority."

## Key design decisions

- **Rules as data.** A new scheme is a JSON file / reviewed draft, never code (1000-scheme
  scale test in `EVALUATION.md`).
- **Three-valued logic.** "We don't know" is a first-class result (`CANNOT_DECIDE`) that asks
  the student a question instead of guessing.
- **Trust levels.** A value from DigiLocker or a verified QR beats OCR, which beats a typed
  answer; the trace shows which one was used.
- **Search runs in Python.** The GR corpus is small; the vector part can move to pgvector
  without changing callers.
- **No integration with MahaDBT.** We link to the official portal; we never log in, submit or
  scrape (CLAUDE.md rule 8).
