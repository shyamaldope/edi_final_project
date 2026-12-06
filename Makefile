# Project commands (CLAUDE.md "Commands"). Everything runs inside Docker, so the
# only things you need installed are Docker and make.
#   Windows: winget install ezwinports.make

COMPOSE = docker compose
API = $(COMPOSE) run --rm api
API_NODEPS = $(COMPOSE) run --rm --no-deps api
WEB_NODEPS = $(COMPOSE) run --rm --no-deps web

.PHONY: up down logs test test-backend test-frontend lint seed eval demo ingest

## Start all services and wait until every healthcheck passes.
up:
	$(COMPOSE) up -d --build --wait
	@echo "Web:     http://localhost:5173"
	@echo "API:     http://localhost:8000/docs"
	@echo "Mailpit: http://localhost:8025"

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f --tail=100

## Backend + frontend tests (mock mode: no API keys, no network calls from the app).
test: test-backend test-frontend

test-backend:
	$(API) pytest --cov=app --cov-report=term-missing

test-frontend:
	$(WEB_NODEPS) npm test

## ruff + mypy + eslint + TypeScript type check.
lint:
	$(API_NODEPS) sh -c "ruff check --config pyproject.toml . /scripts && ruff format --check --config pyproject.toml . /scripts && mypy app"
	$(WEB_NODEPS) sh -c "npm run lint && npm run typecheck"

## Load synthetic demo data (Phase 0: one demo user per role).
seed:
	$(API) sh -c "alembic upgrade head && PYTHONPATH=/app python /scripts/seed_demo.py"

ingest:
	$(API) sh -c "alembic upgrade head && PYTHONPATH=/app python /scripts/ingest_grs.py --synthetic-demo"

eval:
	$(API_NODEPS) python /scripts/evaluate.py --all

## Everything needed for the viva demo.
demo: up seed ingest
	@echo "Demo ready at http://localhost:5173 (demo logins are listed in docs/PROGRESS.md)"
