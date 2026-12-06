# Security and privacy checklist

SPEC §9. Status as of Phase 9 (2026-12-06). ✔ = built and covered by a test,
◐ = partly, ✘ = not built (listed under "Open items").

## OWASP Top 10 (2021)

| # | Risk | What we do | Where | Status |
|---|---|---|---|---|
| A01 | Broken access control | Every endpoint checks the role (`require_roles`, 403 for a wrong role). Students only see their own documents/results (queries filter by `user_id`). Institutes see readiness **only** with the student's `share_institute` consent, never documents. Operators see only their own sessions (404 otherwise). Super admin must name an institute. | `core/deps.py`, `api/*.py` | ✔ `test_auth`, `test_documents`, `test_institutions` |
| A02 | Cryptographic failures | Passwords: argon2. Uploaded files encrypted at rest (Fernet = AES-128-CBC + HMAC, `STORAGE_KEY`). DigiLocker `state` encrypted + 10 min expiry. The app refuses to start in production with the dev JWT secret, dev storage key or non-secure cookies. | `core/security.py`, `documents/storage.py`, `core/config.py` | ✔ |
| A03 | Injection | SQLAlchemy ORM / bound parameters only. DigiLocker XML: `DOCTYPE`/`ENTITY` refused before parsing (XXE, billion laughs). LLM prompt injection: document/GR text is wrapped as untrusted data, Aadhaar masked, outputs validated against a schema; assistant guardrails refuse injection and drop injected GR passages. | `digilocker/importer.py`, `llm/client.py`, `agent/guardrails.py` | ✔ `test_certificate_xml_parsing`, `test_agent` |
| A04 | Insecure design | The LLM never decides eligibility (deterministic rule engine). AI-extracted rules go through 7 validation layers + human approval before publishing. Consent per purpose. Disclaimer on every result/report/email. | `rules/engine.py`, `validation/`, `review/` | ✔ |
| A05 | Security misconfiguration | Config only via environment; `.env` gitignored; production guards (A02). Headers on every response: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`. CORS limited to `CORS_ORIGINS`. Mock DigiLocker only mounted when `DIGILOCKER_MODE=mock`. | `main.py` | ✔ `test_security_headers` |
| A06 | Vulnerable components | Pinned dependencies (`pyproject.toml`, `package-lock.json`); CI runs tests + lint. | `.github/workflows/ci.yml` | ◐ no automatic dependency audit |
| A07 | Identification & authentication failures | Access token 15 min, in memory only (not localStorage). Refresh token 7 days in an `httpOnly`, `SameSite=Strict` cookie scoped to `/api/auth`, rotated and revocable (`refresh_tokens`). Login rate limit (`LOGIN_RATE_LIMIT`, default 10/min per IP). | `api/auth.py`, `core/rate_limit.py` | ✔ `test_auth` |
| A08 | Software & data integrity failures | Scheme rules are versioned; publishing needs a reviewer; rollback keeps history. Aadhaar Secure QR signature checked (test key in the repo, never UIDAI's). DigiLocker token exchange uses PKCE S256. | `review/`, `documents/qr.py`, `digilocker/` | ✔ |
| A09 | Logging & monitoring failures | Audit log for admin/reviewer/institute actions and data access (`audit_log`). A logging filter masks Aadhaar-like numbers in every log line. Emails are logged as recipient + subject only. LLM calls logged (prompt, model, tokens), not their text. | `core/audit.py`, `core/pii.py` | ✔ |
| A10 | Server-side request forgery | GR URL fetch only for hosts in `INGEST_ALLOWED_HOSTS` (empty = off), http(s) only, robots.txt respected, size limit, PDF/text only. MahaDBT, myScheme and DigiLocker hosts are always refused (CLAUDE.md rule 8). DigiLocker server calls only go to the configured base URL. | `ingestion/connectors.py` | ✔ `test_ingestion` |

## Privacy (DPDP Act 2023 principles)

| Item | Status |
|---|---|
| Consent per purpose (check, store in vault, share with institute, notifications); revocable; required "check" consent before upload | ✔ |
| Purpose limitation: institutes see only a readiness summary; emails only with consent + opt-in per kind | ✔ |
| Aadhaar: only the last 4 digits are stored; masked in logs, LLM input, emails and audit targets | ✔ |
| Raw uploads deleted after `DOC_RAW_TTL_HOURS` (default 24 h); only extracted values kept | ✔ |
| "Delete all my documents" and **"Delete my account"** (`DELETE /api/me`: files, account and every row, by `ON DELETE CASCADE`) | ✔ `test_export_and_delete_my_data` |
| **Data export** (`GET /api/me/export`: every table with my `user_id`, no secrets) | ✔ |
| Operator (walk-in) sessions: temporary account, deleted at "End session" or after 60 min | ✔ |
| Analytics: groups under 10 students merged and hidden | ✔ |
| Synthetic data only in the repo; real-document folder gitignored | ✔ |

## Uploads

- Size limit (`DOC_MAX_MB`), type by **magic bytes** (not the file name), image quality gate,
  PDFs parsed with PyMuPDF; files never served back without auth.
- ✘ No virus scan (the SPEC lists ClamAV as optional). Files are never executed or served to
  other users, which limits the risk.

## Open items (not done, by design or time)

- No dependency vulnerability scan in CI (`pip-audit`, `npm audit`) — add before any real use.
- No Content-Security-Policy yet: the SPA is served by Vite in development; a production web
  server (nginx) should add a strict CSP.
- Rate limiting is in-process memory (one API process). Several processes need Redis-backed limits.
- JWT uses one shared secret (HS256). Fine for one API; key rotation is not automated.
- OTP login (SPEC alternative to passwords) not built.
- Real DigiLocker needs partner onboarding via API Setu; only the mock was tested.
- No penetration test was done. This is a student project with synthetic data and must not
  hold real documents without a proper security review.
