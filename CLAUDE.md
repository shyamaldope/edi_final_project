# CLAUDE.md: Working rules for this repo

Project: AI-Assisted Document-Verified Eligibility Assistant for Government Schemes (final year project).
**Full specification: `docs/SPEC.md`. Read it before starting any phase.** It is the single source of truth.
**Student journey v2 (approved 2026-12-09): `docs/SPEC_VOICE_ASSISTANT.md`.** Read it before any work on the assistant, intake, documents flow, application draft or autofill. Where it differs from `docs/SPEC.md` on those topics, it wins. Priority order: Real student problem, Correctness, Simplicity, Usability, Technology.

## How to work
- Build **one phase at a time** (SPEC section 14). At the end of each phase:
  1. run all tests and linters,
  2. check the phase's acceptance criteria one by one,
  3. write a short summary in `docs/PROGRESS.md` (what was built, how to run/demo it, test results, known gaps),
  4. **stop and wait for my review.** Do not start the next phase on your own.
- Before coding a phase, show me a short plan (files, models, endpoints, tests) and wait for my OK.
- If something in the spec looks wrong, risky, or contradicts the code, **tell me before building it**. Don't silently pick one.
- Prefer simple, readable code with comments. I must explain every module in my viva. No clever abstractions without a reason.
- Keep commits small, with clear messages (one feature or fix per commit).

## Non-negotiable rules
1. **The LLM never decides eligibility.** Only the deterministic rule engine does. The LLM extracts and explains.
2. **Never invent official scheme values** (income limits, amounts, dates, office names). Use `TODO_VERIFY_FROM_GR` and tell me.
3. Nothing AI-extracted reaches users without passing validation and human approval.
4. Every user-facing claim must trace back to a document field and/or a GR quote.
5. **Synthetic data only** in the repo. Never commit real documents, Aadhaar numbers or secrets.
6. Mask Aadhaar (last 4 digits) before logging, storing, or sending text to any LLM.
7. Everything must run and all tests must pass in **mock mode** (no API keys, no network).
8. Never scrape MahaDBT, myScheme or NSP. Never log in to any portal for the user. Never handle OTP, CAPTCHA, passwords or declarations. Never press a final Submit. The only allowed portal automation is the user-initiated browser autofill assistant (docs/SPEC_VOICE_ASSISTANT.md, section 6): it runs in the user's own logged-in browser, fills only fields from a confirmed draft that have a verified form-map entry, and stops. No DigiLocker production calls without partner credentials. (Amended 2026-12-09 with the owner's approval.)
9. Show the disclaimer "Pre-check only. Final verification by the government authority." on every result and report.

## Commands (keep these working)
- `make up`: start all services (Docker Compose)
- `make test`: backend + frontend tests
- `make lint`: ruff + mypy + eslint
- `make seed`: load gold schemes + synthetic demo data
- `make eval`: run `scripts/evaluate.py --all`
- `make demo`: seed + start for the viva demo

## Code conventions
- Python: type hints everywhere, Pydantic v2 models, ruff formatting, pytest.
- TypeScript: strict mode, functional components, TanStack Query for API calls, all UI text through i18n keys (en/mr/hi).
- LLM prompts live in `backend/app/llm/prompts/` as versioned files, never inline strings.
- Config through environment variables only (`.env.example` kept up to date).
