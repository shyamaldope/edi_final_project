# AI-Assisted Document-Verified Eligibility Assistant for Government Schemes

Final year project. Pre-submission document readiness checks for Maharashtra scholarship
schemes. **Pre-check only. Final verification by the government authority.**

The LLM reads documents and GRs and explains results; a deterministic rule engine alone
decides eligibility. All data in this repository is synthetic.

## Documentation

| Doc | What |
|---|---|
| [`docs/SPEC.md`](docs/SPEC.md) | Full specification (source of truth) |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Modules, pipelines, data model, design decisions |
| [`docs/BUSINESS_FLOW.md`](docs/BUSINESS_FLOW.md) | Roles and where the pre-check fits in the official process |
| [`docs/RULE_DSL.md`](docs/RULE_DSL.md) | Scheme rules as JSON, engine semantics, field registry |
| [`docs/VALIDATION.md`](docs/VALIDATION.md) | 7 validation layers + human review for AI-extracted rules |
| [`docs/API.md`](docs/API.md) | Endpoint list (generated) |
| [`docs/SECURITY.md`](docs/SECURITY.md) | OWASP checklist, privacy, open items |
| [`docs/EVALUATION.md`](docs/EVALUATION.md) | Results of all evaluations + limitations |
| [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) | 15-minute viva demo |
| [`docs/PROGRESS.md`](docs/PROGRESS.md) | What was built per phase, test results, known gaps |
| [`CLAUDE.md`](CLAUDE.md) | Working rules |

## Run locally without Docker (Windows PowerShell)

Needs Python 3.11+ and Node 20+ (tested with 3.13 and Node 24). Uses SQLite and runs background jobs inline.

```powershell
.\scripts\local.ps1 setup    # venv + pip install + npm install (once)
.\scripts\local.ps1 demo     # fresh DB: migrate, seed users/schemes/demo college, ingest GRs
.\scripts\local.ps1 api      # terminal 1: API on http://localhost:8000
.\scripts\local.ps1 web      # terminal 2: web app on http://localhost:5173
```

Other commands: `test` (backend + frontend tests), `lint` (ruff, mypy, eslint, tsc), `eval`
(all evaluations → `docs/EVALUATION.md`), `jobs` (daily jobs once), `reset` (empty DB),
`migrate`, `seed`, `ingest`.

Demo logins: `student@demo.test`, `institute@demo.test`, `operator@demo.test`,
`reviewer@demo.test`, `admin@demo.test`; password = `SEED_DEMO_PASSWORD` in `.env.example`.

## Run with Docker

Needs Docker Desktop and `make` (Windows: `winget install ezwinports.make`).

```sh
cp .env.example .env     # dev values only
make up                  # start everything (waits for healthchecks)
make demo                # seed + ingest synthetic GRs for the viva
make test                # backend + frontend tests (mock mode, no API keys)
make lint                # ruff + mypy + eslint + tsc
make eval                # scripts/evaluate.py --all
```

| URL | What |
|---|---|
| http://localhost:5173 | Web app |
| http://localhost:8000/docs | API docs (OpenAPI) |
| http://localhost:8025 | Mailpit (dev email inbox, Docker only) |

Everything runs in **mock mode** by default (`LLM_PROVIDER=mock`, no API keys, no network).
