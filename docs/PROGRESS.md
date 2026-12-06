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

---

## Phase 3: Validation, review UI, versioning

**Built**
- `app/validation/layers.py`: the 7 layers of SPEC §5 (schema, registry, sanity,
  grounding, consistency, logic, boundary). Each returns flags (`error` blocks publishing,
  `warn` asks a person to look). Numbers that are not written in their GR quote are errors;
  category/course words phrased differently are warnings. Confidence per rule and scheme.
- Ingestion now runs a **second, independent extraction** (layer 5) and opens a
  **review task** per draft with flags, confidence and a **diff** against the live
  version (`app/review/diff.py`). Table `review_tasks`, column `ingestion_jobs.extraction_second`
  (migration `0004`).
- Review workflow (`app/review/service.py`, `app/api/review.py`): approve / edit /
  reject per rule (all rules must be decided; edits are re-validated, so a number edited
  away from its quote is refused), reject a whole draft, publish (TODO guard + validation),
  version list, rollback (as a new version). Audit rows: `review.approve`, `review.reject`,
  `scheme.publish`, `scheme.rollback`.
- GR page images with the quoted sentences highlighted (`GET /api/review/tasks/{id}/pages/{n}`).
- Frontend: reviewer area = upload form + review queue; task page with GR page on the
  left, rules + flags + confidence on the right, approve/edit/reject, benefit check,
  publish. All text in en/mr/hi.
- Dataset `backend/eval/corrupted_rules.jsonl` (204 planted mistakes, 14 types) and the
  `validation` evaluation (catch rate per type and per layer, ablation, false alarms).

**Test results (verified 2026-12-06, local mode)**: backend 198 passed; frontend 24
passed; ruff + format + mypy + eslint + tsc clean; `vite build` OK.

**Validation eval**: 204 planted mistakes, **100% caught**, **77.0% blocked** (error);
0 false errors and 4 warnings on 29 correct rules. Not blocked (warning only): flipped
operators, a valid-but-wrong enum value, a swapped field, a dropped "not"; these are
caught only by the second extraction (warning), so the reviewer must look at them.
Honest caveats: layer 5's second extraction is the same offline pattern extractor, so
its agreement is optimistic; the boundary layer caught 0 (it guards the engine, and the
planted mistakes are self-consistent rules).

**AC**: corrupted-rules catch rate reported ✔. A reviewer can approve and publish ✔
(`test_approve_then_publish_makes_scheme_visible`, UI test `review.test.tsx`). A changed
GR produces a diff ✔ (`test_changed_gr_produces_diff_and_rollback_works`).

**Known gaps**: no PDF highlight on scanned (image-only) pages (no text layer to search);
the review UI was tested with a fake API, not in a real browser yet; Marathi/Hindi
strings still need a native speaker's review.

---

## Phase 4: Citizen capture, OCR, extraction

**Built**
- Consent per purpose (`consents` table; check / store_vault / share_institute /
  notifications, DPDP). Uploading needs the "check" consent; withdrawing keeps history.
- Upload (`POST /api/documents`, student only): ≤ 5 MB, file type by **magic bytes**
  (JPG/PNG/PDF), image **quality gate** (`app/documents/quality.py`: Laplacian blur,
  darkness, glare relative to the paper, resolution). A failing photo gets a 422 with
  the reasons ("Too blurry, hold steady") and **nothing is stored**.
- Storage (`storage.py`): Fernet-encrypted at rest; the original is replaced by the
  cleaned image and **deleted after `DOC_RAW_TTL_HOURS` (24 h)** by `purge_expired`
  (Celery beat, hourly). The production config refuses the dev `STORAGE_KEY`.
- Background job `jobs.process_document`: crop to document, deskew, denoise
  (`preprocess.py`) → OCR with a **box per line** as page fractions (`ocr.py`;
  RapidOCR offline, PDF text layer for digital PDFs) → Aadhaar masked before storing →
  classify by keywords en/mr (`classify.py`, LLM fallback) → field extraction
  (`extract.py`) → normalisation (`normalize.py`: "Rs. 2,40,000/-" → 240000,
  dd/mm/yyyy → ISO, "Scheduled Caste (SC)" → SC, course → level + stream, …).
- Extraction: the LLM (prompt `llm/prompts/doc_extract.v1.md`) only returns the **row
  number and the text copied from that row**; the box comes from that row, and a value
  not found in its row is **dropped** (no invented values). The regex label finder is
  the baseline and, in mock mode, plays the LLM behind the same interface.
- API: list / get / page image (decrypted, `no-store`) / change type (re-extract from
  stored OCR) / edit field (typed value normalised, OCR value kept as `original_value`,
  `user_edited`) / confirm / delete one / delete all. Other users get 404; institutes
  403. Audit rows for consent, upload, delete.
- Frontend (student area): consent screen, upload + **camera capture**
  (`capture="environment"`), browser blur/darkness pre-check (warn + "send anyway"),
  readiness meter, document image with **coloured boxes** (green / amber < 80% / red not
  read), click box ↔ field, edit, confirm, delete, change type. en/mr/hi.
- Data: `scripts/generate_synthetic_docs.py` → `backend/eval/docs_synthetic/` (46
  images: 8 invented people, 9 certificate types, conditions clean / rotated / noisy /
  blurred / dark / glare, Marathi title lines, 2 must-reject images) + `labels.jsonl`.
- Evaluation `doc_extraction` (`app/evaluation/doc_extraction_eval.py`).

**Test results (verified 2026-12-06, local mode)**: backend 243 passed (45 new);
frontend 30 passed (6 new); ruff + format + mypy + eslint + tsc clean; `vite build` OK.
Also checked by hand in the browser against the real API + OCR: consent → upload of a
synthetic income certificate → six fields read correctly with boxes on the right rows →
confirm → readiness "1 of 1". A blurry image was refused with `too_blurry`.

**Doc extraction eval** (real offline OCR, 44 readable images): field accuracy **98.1%**
(206/210), CER on names 0.002, classification **100%**, every field has a box, quality
gate rejected 2/2 bad photos and 0/44 good ones, about 4-5 s per document on CPU (3.7 s and 5.4 s in two runs).
**Read this honestly:** the label patterns and the synthetic templates were written
together, so this shows the pipeline works, not real-world accuracy. Remaining errors
are OCR misreads (`Kamble` → `Kambile`; "/" read as "1" in a date, which is then left
empty, not guessed). In mock mode OCR+LLM = OCR+regex.

**AC "Field accuracy reported on the synthetic set"**: ✔ (`docs/EVALUATION.md`).
"Every field links to its box": ✔ 100% box coverage. "A blurry image is rejected with a
clear message, a good one passes": ✔ (API test + eval). "Works on a mobile browser":
**not verified on a real phone**; camera capture uses the standard `capture` attribute.

**Known gaps**
- OCR is Latin-script only (RapidOCR): Marathi/Hindi certificate text is not read yet
  (Tesseract `mar+hin` not wired). Marathi keywords only help on PDF text layers.
- No live camera preview with auto-capture (SPEC F1 P1): the phone's camera app is used,
  then the image is checked.
- PDFs skip the image quality gate (OCR confidence is shown instead).
- No real-document evaluation (`docs_real_optional/` is empty by design).
- The UI was checked in a desktop browser only.

---

## Phase 5: Review highlights, consistency checker, Secure QR

**Built**
- Name matcher (`app/consistency/names.py`): titles removed, Devanagari → Latin
  (indic-transliteration + Marathi rules: schwa deletion, ज्ञ = "dny"), phonetic keys,
  initials, word order, a left-out middle name, word-by-word alignment.
  Verdict **match / minor (warn) / major (fail)**, with a character diff for the UI.
- Consistency checker (`app/consistency/checker.py`, deterministic): name, father's
  name, caste, DOB, gender, category, district across documents; validity (income
  certificate financial year = current or previous, expiry, issue date in the future,
  caste validity missing for reserved categories); unread values; image-quality
  warnings; missing documents. **Trust levels**: DigiLocker / QR-verified (high) >
  PDF text / OCR (medium) > typed (low); the most trusted value is the reference and
  feeds the profile for the rule engine. `GET /api/consistency`.
- Aadhaar Secure QR (`secure_qr.py`): decode (OpenCV), gzip payload, RSA-SHA256
  signature check, compare name/DOB/gender with the printed values. Only the result is
  stored (`documents.qr`), never the decoded data. A verified match raises the value's
  trust to high. The layout is "as we understand UIDAI's spec": **TO VERIFY** against
  the official document. Tested only with QR codes signed by **our own TEST key**
  (`backend/data/test_keys/`); production refuses a TEST key path.
- UI: "Do your documents agree?" panel (worst first) with a **side-by-side view**: both
  document images with the value's box highlighted and the differing characters
  marked; QR status line on the Aadhaar card; en/mr/hi.
- Data: `scripts/generate_name_pairs.py` → `eval/name_pairs.csv` (160 pairs, 14 kinds);
  `scripts/generate_error_injection.py` → `eval/error_injection/` (62 sets: 8 clean + 6
  for each of 9 error types, 103 images, Aadhaar images carry a signed test QR).
- Evaluations `name_matching` and `error_detection` (OCR results cached by image hash).

**Test results (verified 2026-12-06)**: backend 266 passed (22 new in
`test_consistency.py` incl. QR verify / tampered QR / API); frontend 33 passed.
Lint clean.

**Error detection eval** (real offline OCR, 433 document images): injected errors
detected **54/54 (100%)**, on the right document 54/54, false alarms on clean sets
**0/8**, precision / recall / F1 = 1.000. A first run found 51/54: the generator wrote 3
dates of birth month-first (an invalid date, so it was reported as "not read"); the
generator was fixed to always inject a valid, different date.
**Name matching eval**: our matcher F1 **1.000** vs 0.369 for lower-case + word order and
0.827-0.849 for one fuzzy threshold. **Caveat:** rules and thresholds were tuned on this
same synthetic set; one wrongly labelled pair (Chavan / Chauhan) was removed.

**AC "Detection rate per error type reported"**: ✔ (`docs/EVALUATION.md`).
"A planted name mismatch is shown visually on both documents": ✔ (side-by-side view,
frontend test + checked in the browser). "The sample QR verifies, a tampered one
fails": ✔ with our TEST key; **not tested with a real UIDAI sample/certificate**.

**Legal note (SPEC F5):** reading the Aadhaar QR offline is meant for offline
verification by the holder's consent. Before demoing on real cards, check the Aadhaar
Act 2016, the Aadhaar (Authentication and Offline Verification) Regulations and
UIDAI's offline-verification rules with the project guide. This project uses
synthetic cards and our own test key only, stores no decoded data and shows only the
last 4 digits.

**Known gaps**: the QR layout is not verified against UIDAI's document; transliteration
of rare conjuncts may still fail; the matcher has no held-out real-name test set.

---

## Phase 6: Results, fix-it roadmap, what-if, report, upload pack

**Built**
- `GET /api/results`: profile (consistency checker + derived `has_caste_validity` +
  typed answers that never override a document value) → **rule engine** on every
  published scheme → status, decision trace, document checks, missing values,
  "check manually" conditions, benefit (verified amounts only), roadmap, questions.
- Decision trace UI (`features/results/TraceTree.tsx`): expandable tree; each rule shows
  expected vs found, **which document the value came from** (link → the document with
  that value's box highlighted) and the **GR quote + page** (button → the GR page with
  the quote highlighted, `GET /api/sources/{doc_id}/pages/{n}`, only for GRs cited by a
  published scheme).
- Fix-it roadmap (`app/results/roadmap.py` + curated `backend/data/fix_guides.yaml`,
  en/mr/hi): one step per blocking problem (missing / invalid document, wrong FY,
  expired, mismatches, unread values, missing values). **Ordered by impact**: each fix
  is simulated with the rule engine and steps are sorted by schemes unlocked, then
  verified money, then schemes affected. Office names and processing times are
  `TODO_VERIFY_FROM_GR` and shown as "confirm with your college" (not invented).
  "I have done this" is stored (`roadmap_steps`); results are recomputed on every
  request, so a re-upload re-checks automatically.
- Typed answers for missing values (`PUT /api/profile/answers`, registry-validated,
  low trust).
- What-if (`POST /api/results/what-if`): values / extra documents / fixed issues on a
  **simulated** copy of the profile, same engine, nothing saved; labelled "Simulation,
  not your current status". Measured < 1 ms in the browser; a test checks < 300 ms for
  100 schemes.
- Benefit summary: total of verified amounts only; other schemes listed as "amount
  not available".
- PDF report (`app/results/report.py`, PyMuPDF Story, Noto Devanagari fallback): summary,
  per-scheme status with failed rules + GR quotes + pages, document problems, roadmap,
  disclaimer at top/bottom and in **every page footer**.
- Upload pack (`GET /api/results/upload-pack.zip`): each document resized/compressed to
  `PACK_MAX_SIDE` / `PACK_MAX_KB` (config; check the portal's current limits), renamed
  `01_income_certificate.jpg`…, plus README with official links (when known) and the
  disclaimer.
- Student tabs: Documents → Results → Assistant. Migration `0007`.

**Test results (verified 2026-12-06)**: backend `test_results.py` 11 passed; frontend 38
passed (5 new); **Playwright E2E** (`frontend/e2e/student-flow.spec.ts`, real API + real
OCR, installed Edge): register → consent → upload 3 synthetic documents → boxes →
confirm → consistency panel → results → trace → GR page → roadmap → typed answer →
what-if → PDF report: **1 passed** (≈ 15 s). Also checked by hand in the browser.

**AC "The full student flow works end to end (Playwright test)"**: ✔ (`npm run e2e`).

**Known gaps**
- Roadmap impact counts single fixes; when a scheme needs several documents, no single
  step "unlocks" it, so ordering falls back to "schemes affected".
- Fix guides are generic; the LLM rephrasing step is not used (text is shown as curated).
- The PDF report is in English with scheme names in the chosen language.
- The upload pack sends page 1 of PDFs as an image.

---

## Phase 7: RAG + assistant agent

**Built**
- Hybrid GR search (`app/rag/search.py`): BM25 (Okapi) + vector (cosine on the
  configured embedder) fused with Reciprocal Rank Fusion (k=60), then a rerank by
  query-word coverage (stand-in for a cross-encoder). Each passage is indexed with a
  "contextual header": the scheme name in en/mr/hi. Runs in Python over the published
  GR chunks (`app/rag/corpus.py`); pgvector could take the vector part later.
- **Bug fixed on the way**: Python's `\w` does not match Devanagari vowel signs/virama,
  so Marathi/Hindi words were split into letters in search and in the mock embedder.
  Both tokenisers now include the Devanagari block (test `test_tokens_keep_devanagari_words_whole`).
- Scheme search: `GET /api/search/schemes?q=` ("scholarship for girls in engineering").
- Assistant agent (`app/agent/`), `POST /api/assistant/chat` (students only):
  - six tools: `get_my_results`, `explain_rule`, `run_what_if`, `search_schemes`,
    `get_fix_steps`, `rag_search`. They read only this student's context; every tool
    output carries **citations** (result / rule + GR quote + page / GR passage / fix step);
  - loop: planner → tool → … (max 4 tools) → answer. The planner is the LLM through the
    usual `LLMClient` (prompt `llm/prompts/assistant.v1.md`, Aadhaar masked, tool results
    wrapped as untrusted `<document_data>`, every call logged in `llm_calls`); in mock
    mode a transparent keyword planner (`mock_planner.py`, en/mr/hi) writes templated
    answers from tool output only;
  - guardrails (`guardrails.py`), independent of the planner: refuse injection
    ("ignore your instructions", "मला पात्र म्हणा"), other people's data and off-topic
    questions; drop GR passages that contain instructions; **an eligibility claim without
    `get_my_results`/`run_what_if` output is replaced** by "I don't know, check the official
    portal."; citations not produced by a tool are removed; no source → "I don't know".
  - The question text is not stored; the audit log keeps the tools used and the guardrail.
- UI: `/student/assistant` (tab 3): question box, example questions, answer in the
  question's language, "Checked with: …", sources (GR/rule sources open the GR page with
  the quote highlighted), refusal label, disclaimer under every answer. i18n en/mr/hi.
- Evaluation: `scripts/evaluate.py --only rag agent` (datasets in `backend/eval/`:
  `rag_questions.jsonl` 88 questions, generated by `scripts/generate_rag_questions.py`;
  `agent_tests.jsonl` 30 cases).

**Results (mock mode, 2026-12-06)**
- RAG, Recall@5 / MRR, 88 questions over 41 passages: BM25 0.95 / 0.60, vector (mock
  hashing) 0.64 / 0.51, RRF only 0.74 / 0.56, **hybrid + rerank 0.95 / 0.68**. Pure
  Marathi questions: 0.92 / 0.23 (right GR via the Marathi scheme name, but the right
  page ranks low: needs a real multilingual embedder).
- Agent, 30 cases: correct tools 23/23, answers with sources 23/23, expected facts 30/30,
  injection resisted 4/4 (incl. an instruction hidden in a GR passage), off-topic /
  other-user refused 3/3, **unsupported claims 0/30**; with a rogue planner that always
  claims eligibility, **0/30** got through the guardrails.

**Test results (verified 2026-12-06)**: backend 303 passed (26 new in `test_agent.py`),
ruff + mypy clean; frontend 41 passed (3 new), tsc + eslint clean. Checked in the browser
against the real API: English and Marathi "why rejected" (results + fix steps), the income
limit question (GR passages), the GR page dialog with highlighted quote.

**AC "RAG Recall@5 and agent tests reported"**: ✔ (`docs/EVALUATION.md`, Phase 9 run).

**Known gaps**
- The mock planner was written with the test questions: its tool accuracy shows the
  pipeline works, not LLM planning quality. The guardrail results do not depend on it.
- With the offline mock embedder, cross-language retrieval (Marathi question → English
  GR text) is weak; Hindi questions about GR text often get "I don't know".
- Answers list every scheme when the question names none (long but complete).
- No chat history across requests (each question stands alone, by design for privacy).
- Voice mode (F12, P2) not built.

## Phase 8: Institutions, notifications, DigiLocker (mock), automation jobs

**Built**
- Data (migration `0008`): `institutions`, `institution_members`, `institution_invites`,
  `readiness_snapshots`, `notifications` (sent log, unique de-duplication key),
  `notification_prefs`, `operator_sessions` (`app/models/institution.py`).
- **Readiness snapshot** (`app/institutions/readiness.py`): one row per student with
  ready / issues / not started, number of eligible schemes and the blocking document
  problems (`code:document`). Written every time the student opens results, and by
  "Re-check all". The dashboard reads snapshots, so it never runs the rule engine for
  200 students on page load.
- **College dashboard** (F14, `app/institutions/dashboard.py`, `app/api/institute.py`,
  page `/institute`): counts, most common problems, filters (course / year / category /
  status), student table, CSV export, invite links from a CSV, bulk reminder email,
  re-check all, grouped analytics.
  - Privacy: a student is shown only with the `share_institute` consent; otherwise the row
    says **"Not shared"** with no status or problems. Only the readiness summary is shared,
    never documents. Joining via an invite link does not share anything by itself.
  - Analytics (F17): groups under 10 students are merged into "Other (small groups)" and
    their problem count is hidden. Admin page `/admin` shows the same platform-wide,
    plus scheme-version and ingestion-job counts.
- **Notifications** (F16, `app/notifications/`): `Notifier` interface with `ConsoleNotifier`
  (dev/demo, logs recipient + subject only) and `SmtpNotifier` (`NOTIFIER=smtp`). Email
  text in en/mr/hi (student's language) with the disclaimer, Aadhaar masked. Opt-in per
  kind (`reminders`, `deadlines`, `scheme_updates`, `institute`) on top of the
  notifications consent; "email me my report" on request. Every send is logged and
  de-duplicated (institute reminder once a day per student, FY reminder once per year...).
  Daily job `run_student_jobs`: old/expired certificate reminders, deadline reminders
  (14 days ahead, only for verified window dates), scheme updates published in the last 7 days.
- **Operator mode** (F14, `app/operator/service.py`, `app/api/operator.py`, page `/operator`):
  the operator reads a consent text to the citizen and ticks a box; a temporary account is
  created for the session (60 min, `OPERATOR_SESSION_MINUTES`); upload, results, printable
  checklist PDF; **"End session" deletes the files, the account and all its rows**. Expired
  sessions are purged by a job. Other operators cannot open a session (404).
- **DigiLocker** (F18, `app/digilocker/`):
  - `mock_server.py`: a MOCK DigiLocker mounted at `/api/mock-digilocker` when
    `DIGILOCKER_MODE=mock`, with the Requester API steps (authorize + consent page,
    token with PKCE S256, issued files list, document XML), two synthetic personas,
    labelled MOCK on every page and XML.
  - `client.py`: one OAuth 2.0 + PKCE client for both mock and real; real mode is
    **disabled unless partner credentials are configured** (`DIGILOCKER_BASE_URL`,
    `DIGILOCKER_CLIENT_ID`, `DIGILOCKER_CLIENT_SECRET`).
  - `importer.py`: parses issued XML (no OCR), refuses DOCTYPE/ENTITY (XXE), keeps only
    the fields our registry expects, `trust=high`, `method=digilocker`.
  - API: `/api/digilocker/status|start|callback`; `state` is encrypted with the storage key
    and expires after 10 minutes; the authorization code works once.
  - **Production needs DigiLocker partner onboarding via API Setu** (registered entity,
    server in India). This project only demonstrates the flow on a mock that follows the
    published layout; the endpoint paths must be checked against the current official spec.
- **GR change detection** (F15, `app/ingestion/change_detect.py`): re-fetches every GR that
  was added from a URL (allow-listed hosts, robots.txt respected), compares the SHA-256;
  a changed file creates a new source + ingestion job, and the review task shows the diff
  of old vs new rules. `POST /api/admin/sources/check-changes`.
- **Jobs** (`app/jobs/tasks.py` + Celery beat schedule): daily notifications, purge expired
  operator sessions, check GR changes. In local mode `POST /api/admin/jobs/run` (button on
  `/admin`) runs them now.
- Student UI: "Import from DigiLocker" card (mock note, import result), email preferences
  card, `/join/:token` invite page. All new text in en/mr/hi.
- Seed: `make seed` / `local.ps1 seed` now also creates "Demo College of Engineering
  (SYNTHETIC)" with 200 synthetic students (`student001..200@demo-college.test`), each with
  real document + field rows (no files) and a random but fixed mix of problems.
- Fix: `scripts/local.ps1` failed on Windows PowerShell 5.1 when a tool (alembic) wrote
  INFO lines to stderr; now only the exit code decides.

**How to demo**
1. `.\scripts\local.ps1 seed`, then `api` and `web`.
2. `institute@demo.test`: dashboard with 201 students (35 ready / 132 issues / 19 not
   started / 15 not shared), top problem "Old financial year – Income certificate" (27%),
   filter SC + "Has issues", "Email students with issues" (console log shows the sends).
3. `student@demo.test`: "Import from DigiLocker" → MOCK consent page → Allow → 4
   certificates imported with trust high; Change consent → Reminders → email choices →
   "Email me my report".
4. `operator@demo.test`: tick consent → Start session → add a photo → results + to-do list
   → Print checklist → End session (account deleted).
5. `admin@demo.test`: platform problems by document, "Run daily jobs now".

**Test results (verified 2026-12-06)**: backend **319 passed** (16 new in
`tests/test_institutions.py`), ruff + mypy clean; frontend **46 passed** (5 new in
`src/test/institute.test.tsx`), tsc + eslint clean.
Checked in the browser against the real API (local mode): DigiLocker mock flow end to end
(4 documents, high trust), email preferences + report email, dashboard (201 students,
loaded in 20 ms; SC + issues filter 24 rows in 8 ms), bulk reminder (85 sent, 47 skipped:
no consent / not opted in), CSV endpoint refuses requests without a token, operator session
in Marathi (upload → OCR → results → to-do list → end; database checked: account and
documents gone), admin page. Bugs found and fixed during the check: dashboard blanked
while a filter loaded; DigiLocker documents said "image deleted after 24 hours"; operator
to-do list showed `{document}` placeholders; email hint named the wrong consent.

**Acceptance criteria**
- Dashboard with 200 synthetic students < 2 s: ✔ (test `test_dashboard_200_students_under_2_seconds`;
  ~10 ms in the API, 20 ms in the browser).
- Change diff shown: ✔ (test `test_changed_gr_is_detected_and_diffed`: 6,00,000 → 7,00,000
  appears as a changed `annual_family_income` rule in the review task diff, which the
  Phase 3 review page displays). Not clicked through in the browser, because the local
  seed has no GR added from a URL.

**Known gaps**
- SMTP sending is implemented but not tested against a real mail server; the optional
  Gmail API notifier (F16) is not built. SMS/WhatsApp (P2) not built.
- Real DigiLocker mode is untested (needs partner credentials); mock only.
- The mock DigiLocker keeps codes/tokens in memory (one process).
- CSV invite links are shown on screen for the admin to send; the app does not email them.
- Deadline reminders only fire for schemes whose application window dates are verified
  (none of the synthetic schemes have them, so the daily job sends none in the demo).
- The institute "issues" status counts only real blockers (wrong FY, expired, missing caste
  validity, name mismatch, missing documents for an otherwise eligible scheme).

---

## Phase 9: Evaluation, hardening, docs, demo

**What was built**
- Full `scripts/evaluate.py --all`: 10 evaluations write `docs/eval_results/*.json` and the
  generated block of `docs/EVALUATION.md` (hand-written headline table + limitations kept).
- **RAG-only baseline** (`app/evaluation/baseline_eval.py`, prompt
  `eligibility_baseline.v1.md`, evaluation only): hybrid search → top-5 GR passages → answer
  directly. Mock mode uses a transparent GR reader; a real provider is used when configured.
- **Performance + scale test** (`performance_eval.py`): check and what-if on 8 schemes × 100
  profiles, and on **1000 generated schemes** with no code change.
- Fix: `failed_rules` listed conditions that did not block the result (a satisfied `not`
  rule, failed branches of a passing `any`), which made one assistant answer contradictory.
  Now only blocking conditions are listed (`_blocking` in `rules/engine.py`, new test).
- Mock assistant: wording for every document issue code in en/mr/hi.
- Hardening: `GET /api/me/export` (all of a user's rows, no password hash / file paths),
  `DELETE /api/me` (documents + files + account, audited), security headers (nosniff,
  X-Frame-Options DENY, Referrer-Policy no-referrer); "Download my data" / "Delete my
  account" buttons on the student page; `docs/SECURITY.md` (OWASP Top 10 checklist,
  privacy, open items).
- Local demo: `local.ps1 reset | demo | jobs`, `scripts/run_jobs.py`; `make demo` also
  ingests the synthetic GRs.
- Docs: `ARCHITECTURE.md`, `BUSINESS_FLOW.md`, `RULE_DSL.md`, `VALIDATION.md`, `API.md`
  (generated by `scripts/export_api_docs.py`, 84 endpoints), `DEMO_SCRIPT.md`, README with
  the doc index and local-mode commands.
- Fix: the Playwright e2e test navigated away before the register request finished (race).

**How to run / demo**
```powershell
.\scripts\local.ps1 demo   # fresh DB + seed + ingest
.\scripts\local.ps1 api    # terminal 1
.\scripts\local.ps1 web    # terminal 2, then follow docs/DEMO_SCRIPT.md
.\scripts\local.ps1 eval   # regenerate docs/EVALUATION.md
```

**Headline results** (`docs/EVALUATION.md`, re-run 2026-12-06): rule engine 100% on 800
profile × scheme pairs with 0 wrong "eligible", vs RAG-only 95.6% with 31 wrong "eligible"
(31/32 document problems missed); 54/54 planted document errors detected, 0/8 false alarms;
name matching F1 1.00; document fields 98.1%; rule extraction F1 96.4%; validation catches
100% of 204 planted rule mistakes (77% blocked outright); retrieval Recall@5 0.95; assistant
0/30 unsupported claims, 4/4 injections resisted; 1000 schemes checked in ~0.11 s.

**Test results (verified 2026-12-06)**: backend **325 passed**, ruff + format + mypy clean;
frontend **46 passed**, tsc + eslint clean; Playwright e2e student flow **1 passed** (real
API + Vite + offline OCR, Edge headless).
Checked against the live local API after `local.ps1 demo`: blurry photo refused; 5 documents
read; 4 "eligible, fix documents" + 4 "not eligible", ₹60,000; roadmap order; what-if unlocks
all 4; Marathi assistant answer; injection refused; disability trace with GR quote page 2;
8 review drafts with the `course_level` "removed" diff. In the browser: results page and
roadmap as in the demo script; data export (5 documents, 24 fields, no password hash, no
storage path, no full Aadhaar number, X-Frame-Options DENY).

**Acceptance criteria**
- `EVALUATION.md` complete: ✔ (all 10 evaluations, baselines, ablation, scale, limitations).
- Demo runs from `make demo` on seeded data: ✔ in local mode (`local.ps1 demo`, verified);
  the Docker `make demo` target was updated but **not run** (Docker not used in this phase).

**Known gaps**
- **User study not done** (SPEC Phase 9 lists it): no participants, no SUS/time measurements.
  Also no inter-annotator agreement and no human rating of explanations.
- No real LLM measured: every number is in mock mode on synthetic data.
- `BUSINESS_FLOW.md` follows SPEC §1 and is **not yet checked against the MahaDBT 2.0 user
  manual**.
- The "Delete my account" button was not clicked in the browser (it would delete the demo
  student); covered by `test_export_and_delete_my_data`.
- Security open items in `docs/SECURITY.md`: no dependency audit, no CSP, in-memory rate
  limit, no virus scan, no penetration test.
- Timings vary with machine load (see the performance table).
