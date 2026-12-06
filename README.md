# AI-Assisted Document-Verified Eligibility Assistant for Government Schemes

Final year project. Pre-submission document readiness checks for Maharashtra scholarship
schemes. **Pre-check only. Final verification by the government authority.**

- Specification: [`docs/SPEC.md`](docs/SPEC.md)
- Working rules: [`CLAUDE.md`](CLAUDE.md)
- Build progress per phase: [`docs/PROGRESS.md`](docs/PROGRESS.md)

## Quick start

Needs Docker Desktop and `make` (Windows: `winget install ezwinports.make`).

```sh
cp .env.example .env     # dev values only
make up                  # start everything (waits for healthchecks)
make seed                # demo users, one per role
make test                # backend + frontend tests (mock mode, no API keys)
make lint                # ruff + mypy + eslint + tsc
```

| URL | What |
|---|---|
| http://localhost:5173 | Web app |
| http://localhost:8000/docs | API docs (OpenAPI) |
| http://localhost:8025 | Mailpit (dev email inbox) |

All data in this repository is synthetic.
