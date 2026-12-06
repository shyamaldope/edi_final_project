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
