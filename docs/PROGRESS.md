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

---

## Phase 10: Multi-role entry, UI/UX redesign, workflow audit (2026-12-06)

**Problems found and fixed**
- **No public entry point.** `/` sent every visitor straight to the login page, so the app
  looked student-only. Now `/` is a landing page (purpose, how it works, the 5 roles and how
  each gets access, trust principles, a "not a government service" note). Signed-in users
  still go straight to their own area.
- **Login gave no sense of roles.** It is now one login for every role, with a panel saying
  where each role lands. In development builds only (`import.meta.env.DEV`), demo-account
  buttons fill in the email; the password is never shown. Client-side email/password
  validation added. The register page says self-registration is for students only (the
  backend already refuses other roles).
- **Bug: the super admin's "College dashboard" failed with 404** (`institution_not_found`):
  the API needs `institution_id` from a super admin and the UI never sent it. New endpoint
  `GET /api/institute/institutions` (super admin: all; college admin: only their own; other
  roles 403), an institution picker, and an empty state for a college admin with no
  college. New test `test_institution_list_is_scoped_by_role`.
- **Admin had no user or scheme management UI** (the APIs existed). The admin page now has
  tabs: Overview (stat cards, problem bars, maintenance), Users & roles (search, role filter,
  create-account form with validation; audited by the existing API), Schemes & versions
  (published schemes, version history, re-publish an older version with confirmation,
  open `TODO_VERIFY_FROM_GR` values).
- **The student did not know which documents to upload.** New "Documents you need"
  checklist built only from the rule engine's `document_checks` for each published scheme
  (`GET /api/results`) plus the student's uploads:
  - each row shows required/optional, which schemes need the document, issues, and the
    next action;
  - statuses: problem / expired / could not read / not uploaded / reading / confirm values
    / please check / no problems found;
  - progress counts the ready required documents; filters: All / To do / Done, plus
    "include schemes I am not eligible for";
  - it re-runs the rule engine whenever an upload changes;
  - "No problems found" is labelled as a pre-check, not an official verification;
  - there is no "verified by authority" or "under review" status, because the workflow
    has none.
- The documents page now has a two-column layout: checklist, upload, DigiLocker (mock) and
  documents on the left; before-upload tips (formats, the 5 MB limit, Aadhaar masking, 24 h
  retention), notifications and privacy on the right.
- `local.ps1 demo/reset` showed a raw PowerShell error when the API held `local.db`; it now
  says to stop the API first.
- E2E race (from earlier in Phase 9) stays fixed.

**Design system**
- Tokens in `src/index.css`: navy primary, saffron accent, soft page background,
  status colours (unchanged, WCAG AA).
- Components: `PageHeader`, `StatCard`, `LinkButton` (no `<button>` inside `<a>`), button
  variants `danger`/`accent`, `.data-table`, `.eyebrow`.
- App shell (`Layout.tsx`): a sidebar with the links of the user's role (`features/auth/nav.ts`,
  same role → area rules as the API), user card with role badge and logout, and a
  drop-down menu on mobile.
- Pages restyled:
  - Student: stepper; results stat cards (ready / fix documents / need info / not eligible).
  - Reviewer queue: stat cards, search, status filter.
  - Operator: stepper (consent → documents → results & end).
  - Institute: stat cards with share bars.
- All new text is in en/mr/hi (the i18n test checks every key exists in all three).

**Business flows verified (live local API + browser, 2026-12-06)**

| Flow | Role | Pages → API | Result |
|---|---|---|---|
| Visit `/` signed out → landing → Sign in / Create student account | public | LandingPage → – | ✔ |
| Login → own workspace by role; logout | all 5 | LoginPage → `/api/auth/*` | ✔ (student, admin in browser; others via API) |
| Wrong role / no token | all | API `require_roles` | ✔ 403 / 401 checked with curl for 7 cross-role calls |
| Documents checklist from published rules | student | StudentDocumentsPage → `/api/results`, `/api/documents` | ✔ 4/7 required ready for the demo student |
| Upload → read → confirm → results → report | student | e2e test (Playwright) | ✔ |
| Results, roadmap, what-if, assistant | student | unchanged pages, restyled | ✔ (tests + earlier browser checks) |
| College dashboard as super admin and college admin | institute / admin | InstitutePage → `/api/institute/*` | ✔ (was broken for the super admin) |
| Users: list, search, filter, validation | admin | Admin → `/api/admin/users` | ✔ (no account created in the demo DB) |
| Scheme versions + TODO list | admin / reviewer | Admin → `/api/schemes`, `/api/admin/schemes/*/versions`, `/api/admin/todo-verify` | ✔ (re-publish not clicked, to keep the demo DB unchanged; covered by `test_review.py`) |
| Review queue search/filter | reviewer | ReviewQueuePage → `/api/review/tasks` | ✔ |
| Operator walk-in start screen | operator | OperatorPage | ✔ view; full flow covered by tests |
| Mobile (375 px): menu, admin page | all | – | ✔ |

**Test results (2026-12-06)**
- Backend **326 passed**; ruff, format and mypy clean.
- Frontend **48 passed** (new `checklist.test.ts`); tsc and eslint clean; `npm run build` OK
  (the bundle-size warning only).
- Playwright e2e **1 passed**.

**Not done / known gaps**
- No account was created and no rollback was clicked against the demo DB (on purpose).
- Linking a college admin to a college has no UI; it is done by the seed/invite flow.
- Students cannot browse scheme details outside their results (`GET /api/schemes` exists
  but has no student page).
- The bundle is one chunk of about 500 kB+; route-level code-splitting is not done.
- Visual design was checked on desktop 1366 px and mobile 375 px; no tablet pass and no
  formal accessibility audit (axe).
- Docker still not used (unavailable on this machine).

**Continuation checkpoint (next steps, in order)**
1. Optional scheme browser for students (`GET /api/schemes` + `/api/schemes/{id}`:
   criteria in plain words with GR quotes).
2. Route-level `React.lazy` code-splitting for staff pages.
3. Tablet pass and an axe accessibility scan of every page.
4. Commit this phase (nothing committed yet; changed files are listed by `git status`).

## Final completion audit (2026-12-06)

Nothing was redesigned; the existing UI, data and code were kept. Nothing was committed, and
the demo database was not reset. The only data the checks added is the throwaway account
that the student e2e test registers (`e2e-<timestamp>@example.test`, as in earlier phases).

**Completed in this audit**
- **College-admin ↔ college linking (super admin).** API:
  - `GET /api/admin/institutions` lists colleges with their linked admins and student counts.
  - `POST /api/admin/institutions` creates a college. The code must match `^[A-Z0-9_-]{2,40}$`;
    a duplicate gives 409 `code_taken`.
  - `POST /api/admin/institutions/{id}/admins` links an account. Only an `institute_admin` can
    be linked (else 422 `not_institute_admin`), and each one to a single college (else 409
    `admin_of_other_institution`).
  - `DELETE /api/admin/institutions/{id}/admins/{user_id}` unlinks.
  - All of them are super-admin only and written to the audit log.
  - UI: the new **Colleges** tab on the admin page, with college cards, linked admins
    (unlink asks first), a picker of unlinked college-admin accounts, and a create form with
    validation.
  - Test: `test_admin_institutions.py`. It covers the full chain: an unlinked admin gets 404 on
    the dashboard → create the college → link → dashboard 200 → unlink → 404 again.
- **Student scheme browser.**
  - `/student/schemes`: every *published* scheme, with search and a status filter. Each card
    shows the student's own rule-engine status. The benefit amount appears only when it was
    verified from the GR; otherwise the card says "Amount not verified".
  - `/student/schemes/:id`:
    - the benefit, the application window and the student's status with a link to "why";
    - the published criteria in plain words, each with its GR quote and an "Open the GR at
      page N" button;
    - `TODO_VERIFY_FROM_GR` values are shown as "value not verified yet";
    - conditions that need a manual check, the required documents with their
      financial-year validity, a link to the checklist, and the source GRs.
  - The data comes from `GET /api/schemes` and `/api/schemes/{id}`, which serve the published
    version only. "Schemes" was added to the student sidebar.
- **Tablet pass (768 px)** on the scheme list and details, the documents page, results,
  assistant, the admin Colleges tab, the reviewer queue, the institute dashboard and operator
  mode. None of them scrolls sideways (checked with `scrollWidth`) and the cards reflow to 2
  columns. Nothing needed fixing.
- **Accessibility audit.** It was a scripted DOM check on the same pages, not axe; axe would
  need a new dependency.
  - Found clean: every input, select and textarea has a label; every button and link has a
    name; there are no images without alt; there is one `<main>`, a skip link and `lang`;
    the mobile menu sets `aria-expanded`; `:focus-visible` styling exists.
  - **Fixed:** `CardTitle` rendered an `<h1>`, so the results page had 4 `<h1>` and the
    documents page had 2. It is now an `<h2>`. A `pageTitle` prop keeps the `<h1>` where the
    card *is* the page (login, register, join, not found, home, review task). Now every page
    has exactly one `<h1>`.

**Security checks (evidence)**

| Check | How verified |
|---|---|
| Role permissions, server side | New e2e `roles.spec.ts`: for each of the 5 demo accounts, allowed endpoints return 200, other roles' endpoints return 403 and calls without a token return 401. Backend `require_roles` tests. |
| Role permissions, client side | `roles.spec.ts`: opening another role's page sends the user back to their own area. |
| Student ↔ student isolation | `test_documents.py::test_other_users_cannot_see_documents` |
| Student → college sharing only with consent | `test_institutions.py::test_dashboard_access_rules`, `test_bulk_reminders_respect_consent_and_run_once_a_day` |
| College ↔ college isolation | `test_institution_list_is_scoped_by_role`, `test_admin_institutions.py` (one college per admin; an unlinked admin gets 404) |
| Upload restrictions | `test_upload_refusals`: 415 for an unsupported type (magic bytes), 413 when too large, 422 from the quality gate; nothing is stored for refused uploads. `test_upload_needs_consent`. |
| Aadhaar masking | `test_pii.py` (formats, logging filter), `test_llm.py`, `test_agent.py`, `test_ingestion.py`, `test_documents.py`, `test_institutions.py::test_emails_mask_aadhaar` |
| Auth/session | `test_auth.py`: httpOnly refresh cookie, expired token rejected, refresh rotation, a refresh token is not usable as an access token, logout revokes, login rate limit |
| Data deletion | `test_export_and_delete_my_data`, `test_delete_all_my_documents`, operator session end/purge tests |

**End-to-end workflow per role**

| Step | Status | Evidence |
|---|---|---|
| Registration (student only) / login (all 5) | ✔ verified | e2e `student-flow` + `roles` (live servers) |
| Profile completion | ✔ as designed | The profile is built from confirmed document values plus typed answers ("A few questions"); there is no separate profile form. e2e saves an answer and the results recompute. |
| Scheme discovery / eligibility | ✔ verified | New scheme browser (browser + tests); results from the rule engine (e2e) |
| Document checklist / upload | ✔ verified | Checklist in the browser (4/7 for the demo student); upload of 3 documents in the e2e |
| OCR pre-check | ✔ verified | e2e uses the real offline OCR: values with boxes, confirm, consistency check |
| **Application submission** | ✘ **not built, by design** | The project never submits to MahaDBT (CLAUDE.md rule 8). The student gets the official link, the PDF report (e2e checks `%PDF`) and the upload pack, and applies on the portal themselves. |
| Institute processing | ✔ verified | Dashboard, filters, CSV, analytics, reminders, invites: tests + browser. The college sees readiness, not applications, and only for students who shared. It does not approve anything. |
| Operator processing | ✔ verified by tests | `test_operator_session_lifecycle` (start → documents → results → end deletes everything); in the browser only the start screen was opened, to avoid adding walk-in data to the demo DB |
| Reviewer decision | ✔ verified (tests, browser queue) | The reviewer approves **AI-extracted scheme rules** before publishing, **not student applications**. Nothing in the system approves an application. |
| Admin | ✔ verified | Users, colleges (linking, new), scheme versions/rollback, TODO list, jobs |
| Final status / student visibility | ✔ verified | Results, trace, roadmap, what-if, PDF report (e2e). The status is a **pre-check** status, never an official sanction. |
| Notifications / reports | ◐ partial | In-app + console e-mail notifier verified by tests; **real SMTP not tested** (Mailpit is in Docker only). PDF report verified by e2e. |

**Real vs mock integrations**

| Integration | Status |
|---|---|
| MahaDBT | **Not integrated.** An official link only; no login, submission or scraping. |
| DigiLocker | **Mock only** (`/api/digilocker/status` reports `mode: mock`). Real mode is disabled; no partner credentials. |
| myScheme | Not integrated. |
| LLM (Anthropic) | Code path exists. Everything runs and is tested in **mock** mode; the real provider was not exercised in this audit (no API key). |
| OCR | **Real**, offline (RapidOCR), used in the e2e. |
| E-mail | Console notifier locally; SMTP code exists but is untested here. |
| Secure QR | Real signature check, verified with test keys only (no official UIDAI key material). |
| Scheme data | **Synthetic** demo schemes and GRs. Official values that are not verified stay `TODO_VERIFY_FROM_GR`. |

**Tests executed (2026-12-06, local mode, no Docker)**
- Backend: `pytest` → **327 passed** (2 min 19 s); `ruff check` clean; `ruff format --check` clean (152 files); `mypy app` clean (122 files).
- Frontend: `vitest run` → **52 passed** (11 files; new `schemes.test.tsx`: scheme list,
  scheme details, college linking, college form validation); `tsc --noEmit` clean;
  `eslint .` clean; `npm run build` OK (only the bundle-size warning).
- Playwright (Edge, live servers): `student-flow.spec.ts` **1 passed**;
  new `roles.spec.ts` **5 passed** (one per role).
- `docs/API.md` regenerated: 89 endpoints.

**Remaining limitations**
- No application submission or official decision tracking; this is out of scope by design.
- DigiLocker is mock; MahaDBT is not integrated; SMTP is untested; the real LLM provider is
  untested in this audit.
- The scheme data is synthetic. `BUSINESS_FLOW.md` is still not checked against the current
  MahaDBT 2.0 manual.
- Docker is not used on this machine; PostgreSQL, Celery and Redis are not exercised (SQLite
  and eager jobs instead).
- The accessibility check was a script, not axe or a screen reader; colour contrast was not
  re-measured in this audit.
- The bundle is about 500 kB+ in one chunk (no code-splitting).
- Every page was checked at 768 px; on 1024 px only the admin Colleges tab and the scheme
  pages were looked at.

**Workflows not verified live (and why)**
- A full operator walk-in, college creation and linking, scheme re-publish and bulk reminders
  were not clicked against the demo DB. That keeps the demo data unchanged; each one is
  covered by a backend test on a test database.
- Real e-mail delivery, real DigiLocker, the real LLM provider and Docker/PostgreSQL: not
  available here.

**Continuation checkpoint**
1. Review and commit this work. Nothing is committed: Phase 10 and this audit are both in
   the working tree (`git status`).
2. Before the viva: run `.\scripts\local.ps1 demo` only if a fresh DB is wanted (it
   **replaces** `local.db`); otherwise the current DB is ready.
3. Optional: route-level code-splitting, an axe scan, and an SMTP test with Mailpit when
   Docker is available.

## Master prompt: real Maharashtra schemes, monitoring, onboarding, applications (2026-12-06)

Nothing was committed or pushed. The database was **not** reset: two additive migrations
(0009, 0010) were applied to `backend/data/local.db` after a copy was saved as
`backend/data/local.db.bak-before-0009` (now git-ignored). All earlier users, documents and
results are kept.

### Completed implementation
- **Real schemes only for students.** 20 Maharashtra student schemes were encoded from their
  official MahaDBT scheme pages (`backend/data/real_schemes/*.json`, built by
  `scripts/build_real_schemes.py`). Every rule carries the exact sentence it came from and the
  page URL; clauses that cannot be automated are "check on the official page" items. Amounts
  are left unverified (none invented). Synthetic schemes stay in the repo as test fixtures but
  are hidden from students (`INCLUDE_SYNTHETIC_SCHEMES=false` by default; tests switch it on).
  `publish()` refuses a non-synthetic scheme that is not `verification.status = verified`.
  Loading is idempotent; a changed scheme becomes a new version and the old one is archived
  (`app/schemes/real_catalogue.py`, `.\scripts\local.ps1 real`, also called by `seed`).
- **Scheme inventory + coverage report**: `backend/data/scheme_inventory.yaml` (78 entries) →
  `docs/research/SCHEME_INVENTORY.md`. Students see the 55 not-yet-verified real schemes in a
  separate "rules not verified yet" list with the official link only (`GET /api/schemes-pending`).
- **DSL/registry**: `verification` (status, last_verified, source_kind, gr_cross_checked) and
  `catalogue` (state/central, portal, target groups, education levels) on every scheme;
  registry v2 with 34 fields (SSC, professional course, course mode, minority community,
  first-two-children, border area, admission category, failures, parent ex-serviceman / freedom
  fighter, marital status …). Validation now reads "8.00 lakh" / "2.5 lac" amounts.
- **Official-source monitoring** (`app/monitoring/`, `/api/admin/monitoring`, admin tab
  "Source monitoring", daily Celery beat `monitor-sources`): 96 sources (2 list pages, 75
  inventory pages/guidelines, 19 GR PDFs). A scan compares SHA-256; a list page diff raises
  "new scheme listed"; a changed scheme page/GR is stored and re-extracted into a **review
  task** (live rules untouched until a reviewer approves); fetch errors and overdue manual
  checks are recorded once; admins are e-mailed. MahaDBT/myScheme/DigiLocker are never fetched
  (rule 8): the admin saves the page and uploads it, and the same detection runs. With
  `INGEST_ALLOWED_HOSTS` empty (default) nothing is fetched at all. Students see an "official
  source changed, rules being re-checked" warning on the scheme page.
- **Guided profile** (`/student/profile`, `GET /api/profile/form`): 5 sections, only fields a
  published rule uses, follow-up questions appear only when relevant, document values locked,
  typed answers labelled low-trust, progress bar, saved per section. The family/household part
  is the "Family and income" section (income, first two children, parent ex-serviceman /
  freedom fighter): only what rules need, no separate household-member model.
- **Discovery**: search, filters (status, state/central, course level, saved only), save on this
  device, compare up to 3 side by side, verification badge (date + source kind) on every card;
  detail page shows source and verification, rule version and "GR not cross-checked".
- **Application journey** (`/student/apply/:id`, `/student/applications`,
  `GET/POST /api/applications/{id}`, table `application_records`): eligibility → documents →
  every rule field with its value and source → manual checks → explicit approval (checkbox +
  no blockers: not verified, not eligible, missing fields, document problems, window
  closed/not open) → hand-off opens the official portal → the student types the application
  ID → the student records the portal status. Local progress and the government-reported
  status are separate fields and shown apart. If details change after approval the approval is
  marked stale and the hand-off is refused. The app never submits, never stores portal
  passwords, never invents a reference number or status; everything is audit-logged.
- **i18n**: all new UI text in en/mr/hi, labels for the new fields, values and 10 new document
  types.

### Exact tests (all run in mock mode, no network)
- Backend: 455 passed (`pytest`), ruff check + format check on `backend` and `scripts`
  clean, `mypy app` clean. New: `test_real_schemes.py` (sources/quotes, validation, boundary
  probes, 43 reference-persona expectations, empty profile never eligible, inventory ↔ JSON,
  idempotent loading, publish refuses unverified, synthetic hidden), `test_monitoring.py`
  (rule-8 policy, registry, mock mode fetches nothing, new-scheme detection, unchanged =
  silent, change → review job with live rules untouched, errors once, manual upload, API roles,
  pending list/alerts), `test_applications.py` (progressive form, full journey, re-approval,
  missing documents block approval, student-only).
- Frontend: 56/56 Vitest (new `applications.test.tsx`; `schemes.test.tsx` extended: save,
  compare, pending list, alert, prepare link), `tsc` and ESLint clean.
- E2E (Playwright, Edge): 6/6. `student-flow.spec.ts` was updated to the real schemes ("out of
  20 schemes", DHE income rule with its official quote) and now also walks the guided profile
  and the application workspace; `roles.spec.ts` unchanged.

### Scheme source inventory and verification status
| Source | Status |
|---|---|
| MahaDBT 1.0 scheme pages (55 student schemes) | 20 verified + published, 35 awaiting source |
| MahaDBT 2.0 | not compared yet (named by MahaDBT 1.0 for AY 2026-27) |
| National Scholarship Portal | 20 awaiting source (guideline PDFs not read), 3 out of scope |
| myScheme | not used (rule 8) |
Details: `docs/research/SCHEME_INVENTORY.md`.

### Rule accuracy evidence
`docs/research/ACCURACY_REPORT.md` (generated by running the engine): 23 personas, 43/43
expectations met, all boundary probes pass, every scheme covered with pass/fail/unknown. This
proves the engine applies the encoded rules exactly. It does **not** prove the rules match the
government's intent: the reference set is `needs_human_review` and the GR PDFs are not
cross-checked yet (`gr_cross_checked: false`, shown to students). No 100% claim is made.

### Automatic monitoring status
Implemented and tested with a fake fetcher. In local/mock mode every source is manual (no
host allow-listed), so a scan only raises "manual check due" items; a real scan was run once
from the admin tab (96 manual-check items now open in the local DB). Automatic fetching works
only for hosts an admin adds to `INGEST_ALLOWED_HOSTS` (robots.txt respected) and never for
MahaDBT/myScheme/DigiLocker.

### Real versus mock
Real: the 20 scheme rule sets and their official links; inventory names/URLs; rule engine,
monitoring logic, application workspace. Mock/local: LLM (mock provider), DigiLocker (mock
consent flow), OCR is real offline OCR on synthetic documents, e-mail goes to the console,
no portal submission API exists (hand-off only), monitoring fetches nothing by default.

### Remaining limitations
- 35 MahaDBT and 20 NSP schemes are listed but not encoded; GR PDFs of the 20 encoded schemes
  not cross-checked; MahaDBT 2.0 not compared; benefit amounts not verified.
- One NSP guideline PDF link opened a browser download prompt during research; it was not
  downloaded and not retried.
- The 12 personas of the brief are covered by 23 engine-level reference personas plus the
  browser e2e for one full student; there are not 12 separate browser e2e runs.
- Saved schemes are per device (localStorage), not synced to the account.
- Change notifications to students reuse the existing opt-in "scheme updates" e-mails; there
  is no per-application push when a rule version changes.
- `prettier` (not configured in this repo) was run once over `frontend/src/pages`, which
  re-wrapped lines in pages that were not otherwise changed (formatting only; types, lint and
  all tests pass).

### Continuation checkpoint
1. Human review of `backend/data/real_scheme_cases.yaml`, then set `review_status: reviewed`.
2. Cross-check each scheme against its GR PDF (upload it in Source monitoring → review task),
   then set `gr_cross_checked: true` and fill verified amounts.
3. Encode the next `awaiting_source` schemes with `scripts/build_real_schemes.py`, update the
   inventory, run `python scripts/build_research_reports.py` and the tests.
4. Commit in small steps (nothing is committed yet).

## Master prompt, round 2: more real schemes, supporting documents, onboarding first (2026-12-06)

### Gap found when inspecting the existing work
- Only 20 of the 55 MahaDBT schemes in the inventory had encoded rules.
- Several real schemes ask for supporting documents (CAP allotment letter, fee receipt,
  family declaration, etc.) that the app could not classify. A student could therefore never
  upload them and could never reach "ready" for those schemes.
- The document checklist appeared before the student had said who they are, so it was not
  personalised.
- DigiLocker labelling: checked. The UI, `/api/digilocker/status` (`mode: mock`) and this
  file already say "mock". Nothing changed.

### Completed
1. **9 more real MahaDBT schemes, now 29 verified and published.** Each rule carries its
   quote from the official MahaDBT scheme page (read manually, one page at a time; the app
   fetches nothing). They are built by `scripts/build_real_schemes.py` (batch 2) and loaded
   without a DB reset:
   - `mh_vjnt_fee_freeship` and `mh_sbc_fee_freeship`;
   - `mh_obc_girls_fee_professional`;
   - `mh_dhe_ex_servicemen_concession` and `mh_dhe_freedom_fighter_concession`;
   - `mh_dmer_open_sebc_ews_affected` and `mh_dmer_panjabrao_hostel`;
   - `mh_doa_shahu_fee_ebc` and `mh_mcaer_shahu_fee_ebc`.

   Clauses that cannot be checked automatically are kept as manual checks, never guessed.
2. **Inventory fix.** Keys 48 and 50 in `backend/data/scheme_inventory.yaml` had their
   department labels swapped. Key 48 is now DOA (Directorate of Art) and key 50 is MCAER, as
   their official pages show.
3. **13 new reference personas** (`backend/data/real_scheme_cases.yaml`, now 36), covering
   every new scheme with pass, fail and unknown outcomes.
4. **12 supporting document types** can now be classified and extracted (name and issue
   date). The code is in `app/documents/classify.py` and `extract.py`, and the frontend type
   list and en/mr/hi labels are updated. The types are: cap_allotment_letter,
   family_declaration, attendance_certificate, fee_receipt, ration_card,
   father_death_certificate, guardian_certificate, affidavit, pan_card,
   non_creamy_layer_certificate, ex_serviceman_certificate and freedom_fighter_certificate.
5. **Onboarding first.**
   - The student menu is now "1. Your profile, 2. Documents, 3. Results, 4. Ask the
     assistant".
   - The Documents page shows the personalised checklist only once category and course level
     are known, whether typed or read from a document. Until then it shows a "Start with your
     profile" card. Uploading stays possible, because values read from documents fill the
     profile.
   - Finishing the profile goes to the documents page.

### Test evidence (mock mode, no network)
| Check | Result |
|---|---|
| Backend pytest (full) | 504 passed (503 in the full run; 1 monitoring test hard-coded ≥50 pending schemes, now counts from the inventory, re-run: 13/13 passed) |
| ruff check / ruff format --check / mypy | all clean (133 source files type-checked) |
| `test_real_schemes.py` (29 schemes, 36 personas, boundary probes) | 158 passed |
| Research report (`scripts/build_research_reports.py`, engine run) | 64/64 persona expectations met; 0 boundary-probe failures |
| Frontend tsc / eslint | clean |
| Vitest | 58 passed (2 new: onboarding card shown / checklist shown once onboarded) |
| Playwright e2e (msedge) | 6 passed (scheme count assertion updated 20 → 29) |

### Remaining work (honest status)
- **MahaDBT:** 26 schemes are still `awaiting_source`, listed with name and official link
  only, never with an eligibility result.
- **NSP:** 20 schemes are `awaiting_source`; 3 are out of scope.
- **GR cross-check:** the GR PDFs have not been cross-checked for any of the 29 schemes
  (`gr_cross_checked: false`), and benefit amounts are not verified.
- **Persona review:** the personas are `review_status` pending until a human signs them off.
- **MahaDBT 2.0:** not compared.
- **Mock services:** DigiLocker is still a mock; the LLM provider is the mock one; there is
  no portal submission API (hand-off only).
- The NSP guideline PDF download prompt (see above) was not retried.
- `prettier` churn in `frontend/src/pages` (formatting only) remains.

### Continuation checkpoint (resume here)
1. Encode the next `awaiting_source` MahaDBT keys:
   - add them to batch 2 or 3 in `scripts/build_real_schemes.py` and run it;
   - set `status: verified` and `scheme_id` in the inventory;
   - add personas;
   - run `python scripts/load_real_schemes.py`, `python scripts/build_research_reports.py`
     and the tests.
2. GR cross-check per scheme (Source monitoring → upload copy → review task).
3. Human sign-off of the personas.
4. Nothing is committed. Commit in small steps when asked.

## GR cross-check of the 29 encoded real schemes (2026-12-06)

**Goal:** make the 29 encoded schemes accurate and defensible against the Government
Resolutions (GRs), not only the MahaDBT scheme pages. No new UI features except showing the
review result.

### What was done
- **Sources.** The GR PDFs linked from each scheme's MahaDBT 1.0 page were downloaded once by
  hand for research, not by the app: 21 files, plus PDF 90, which returns a 404. They were read
  page by page. Scanned or legacy-font pages were rendered and read visually.
  - The PDFs are not committed (they are kept only in the session scratch folder).
  - `backend/data/gr_review.yaml` records each document's URL, SHA-256, page count and
    readability, and the GRs inside it (number, date, department, PDF pages).
- **Per-scheme evidence** in `gr_review.yaml`:
  - review level (`portal_only` / `gr_partial` / `gr_checked` / `gr_unavailable`);
  - lifecycle (`active` / `review_due` / `cohort_closed`);
  - the GR pages read and their effective dates;
  - what was confirmed, the corrections, what is NOT verifiable, and conflicts between the
    portal page and the GR.
- **Corrections in the deterministic rule engine.** 32 corrections were applied by
  `scripts/build_real_schemes.py` (`apply_gr_review`). Each added or replaced rule cites the
  GR document, the PDF page and the exact clause. Main ones:
  - **Rajarshi Shahu EBC (DTE/DOA/MCAER/DHE):** added "failed completely 2 or more times =
    permanently ineligible" (GR 07.10.2017, condition 26).
    - DOA: added the CAP-only admission rule (management quota and institute-level admissions
      excluded), plus a manual check for 50% attendance.
  - **DMER Shahu fee:** the income limit is now `<= 8,00,000`. The GR says "within Rs 8.00
    lakh"; the portal says "<". The conflict is recorded and the GR is applied. A CAP rule was
    added.
  - **DMER girls full fee:** the income limit is now `<= 8,00,000` (GR 08.07.2024) and a CAP
    rule was added. It stays partial because PDF 90 is a 404.
  - **DMER OPEN/SEBC/EWS affected:** this is a one-time measure for the 2019-20 cohort only.
    - Lifecycle is now `cohort_closed`.
    - Added the rule `dmer_2019_affected_list == true`, a new registry field.
    - Added manual checks.
  - **OBC/VJNT/SBC fee freeship:** professional courses now need CAP admission and income up
    to Rs 8 lakh.
  - **OBC girls professional fee:** added the income limit of Rs 8 lakh. It was missing on the
    portal page.
  - **OBC/VJNT/SBC post-matric:** now under the PM-YASASVI GR of 20.06.2025.
    - Added the two-children limit, which does not apply to girls.
    - Added the exclusion of management-quota admissions.
    - The benefit wording was updated.
    - Lifecycle is `review_due`.
  - **SC freeship:** applied the corrigendum of 18.06.2025. Approved institute-level
    admissions on vacant CAP seats are eligible.
  - **GOI SC post-matric:** maintenance-allowance rates added from the GR annexure.
    `review_due` because the guidelines end in 2025-26.
  - **ITI stipend:** added the two-children rule. The benefit is paid quarterly with 80%
    attendance.
  - **Minority professional (DTE):** added a manual check for "SSC passed from Maharashtra".
- **Result by review level:**

  | Review level | Schemes |
  |---|---|
  | gr_checked | 14 |
  | gr_partial | 11 |
  | gr_unavailable | 4 |

  The 4 `gr_unavailable` schemes are:
  - DMER Panjabrao: hostel rates not found;
  - OBC girls post-matric: PDF 91 scan illegible;
  - ex-servicemen: the linked PDF is mostly an unrelated GR;
  - freedom fighter.

  Lifecycle: 23 active, 5 review_due, 1 cohort_closed.
- **Nothing is "fully verified".** `human_reviewed` is false for all 29, and the UI says
  "Human sign-off pending". Reading the web page alone never raises a scheme above
  `portal_only`.
- **The UI shows the review.** The scheme detail page now shows:
  - the review level;
  - a warning for `review_due` and `cohort_closed`;
  - the GR pages read, with links;
  - the open issues (en/mr/hi labels).
- **Reports:**
  - new `docs/research/GR_REVIEW.md`: a per-scheme human-review sheet with sign-off boxes;
  - `ACCURACY_REPORT.md`: now has GR-review, lifecycle and open-issue columns;
  - `SCHEME_INVENTORY.md`: now has the MahaDBT 2.0 note.
- **Tests:**
  - **Boundary and negative personas from GR clauses** (in `backend/data/real_scheme_cases.yaml`; now 48 personas and 76 expectations):
    - EBC student who failed twice → fail;
    - DOA management-quota admission → fail;
    - OBC B.E. at 9 lakh → fail;
    - third child: a girl passes the post-matric scheme, a boy fails;
    - VJNT management-quota admission → fail;
    - SC institute-level admission → pass;
    - OBC girl at exactly 8 lakh → pass;
    - ITI third child → fail;
    - DMER girl at exactly 8 lakh → pass;
    - MBBS student not on the 2019 list → fail.
  - **Fixed a test gap.** Two personas shared the id `obc_girl_engineering`, so persona 27 was
    never really checked.
    - `test_persona_ids_are_unique` now guards against this.
    - Persona 27's expectation now follows the GR income limit.
  - **New `backend/tests/test_gr_review.py`** (105 tests). It checks that:
    - every scheme has a review entry;
    - documents have hashes;
    - `verification` matches the review;
    - every GR correction is in the criteria with a GR doc and page;
    - replaced rules are gone;
    - nobody is marked as human-reviewed.
  - **New frontend test** for the GR review panel.

### NOT done / cannot be verified (stated plainly)
- **MahaDBT 2.0 was NOT compared.** AY 2026-27 applications go through MahaDBT 2.0, and it
  requires a login. CLAUDE.md rule 8 forbids logging in to it or automating it, so it was not
  opened. Rules or workflow there may differ from MahaDBT 1.0 and the GRs used here.
- **Unavailable or illegible sources:**
  - PDF 90: 404;
  - PDF 91: illegible scan;
  - PDF 3: annexure rates illegible;
  - the MCAER course-list GR of 14.01.2019: not among the linked PDFs;
  - the DMER Panjabrao hostel rates;
  - the ex-servicemen and freedom-fighter GRs.
- **Values the GR states but that are not encoded as numbers:** benefit amounts stay
  `amount_verified: false` unless a GR table was read. Application windows are not
  GR-verified.
- **Remaining schemes not encoded in this round:** the 26 MahaDBT and 20 NSP schemes are
  still `awaiting_source`. Students see only their names and official links.
- **No human expert has signed off yet.** A reviewer should work through
  `docs/research/GR_REVIEW.md`.

### Evidence (this round)
- Backend `pytest`: **622 passed**.
- `ruff check` and `ruff format --check`: clean.
- `mypy app`: no issues in 133 files.
- Frontend: `tsc` clean, `eslint` clean, `vitest` **59 passed**, Playwright **6 passed**.
- Reference personas: **76/76 expectations met**.
- `scripts/load_real_schemes.py` published new versions of all 29 schemes. It is
  non-destructive: older versions are kept.
- Checked live at `/student/schemes/mh_dmer_open_sebc_ews_affected`: the closed-cohort
  warning is shown.

### Continuation checkpoint
1. A human reviewer signs off `docs/research/GR_REVIEW.md` scheme by scheme. Then set
   `human_review` and per-scheme `human_reviewed` in `gr_review.yaml` (the builder must be
   taught to read it).
2. Fill the gaps: find the replacement for PDF 90, a legible copy of PDF 91, the Panjabrao
   rates, the MCAER course-list GR, and the ex-servicemen and freedom-fighter GRs. Upgrade
   levels only with page evidence.
3. Compare with MahaDBT 2.0 only from public notices or with the user doing the login (never
   automated).
4. Encode the next awaiting schemes from their official GR or guideline PDFs, using the same
   `gr_review.yaml` method.
5. After any YAML change, run in this order:
   1. `python scripts/build_real_schemes.py`
   2. `python scripts/build_research_reports.py`
   3. `.\scripts\local.ps1 real`
   4. restart the API
   5. the tests

Nothing was committed.

## Batch 3: 7 more MahaDBT schemes encoded from official sources (2026-12-07)

**What was done**
- Read 7 MahaDBT 1.0 scheme pages one at a time in a browser. No automation; the same
  method as before.
- Downloaded their linked GR PDFs once for research: 48, 80, 82 and 86 (new), plus 25
  (already read). They are kept in the session scratch folder only, with their SHA-256
  recorded in `backend/data/gr_review.yaml`. PDF 86 is a scan and was read visually.
- Encoded the 7 schemes in `scripts/build_real_schemes.py`:

  | Scheme id | GR | Level |
  |---|---|---|
  | `mh_mafsu_shahu_fee_ebc` | 48 | gr_checked |
  | `mh_mafsu_panjabrao_hostel` | 48, 25 | gr_partial |
  | `mh_mcaer_panjabrao_hostel` | 48, 25 | gr_partial |
  | `mh_doa_panjabrao_hostel` | 25 | gr_checked |
  | `mh_tdd_vocational_iti_st` | 82 | gr_checked |
  | `mh_obc_vocational_iti` | 86 | gr_partial |
  | `mh_sdeed_vocational_iti_sebc_ews` | 80 | gr_checked |

**Changes made from the GRs**
- **SEBC added.** GR CBC-2019/108 (11.07.2019) extends both the Shahu fee scholarship and
  the Panjabrao hostel allowance to SEBC students. The pages for MAFSU EBC, MAFSU Panjabrao
  and DOA Panjabrao still say "general category" only. **The existing scheme
  `mh_doa_shahu_fee_ebc` had the same gap and was corrected** (now OPEN + SEBC).
- **DOA Panjabrao:** CAP-only admission added. Management-quota and institute-level seats
  are excluded (GR 05.01.2024, p.3).
- **ST vocational ITI:** SSC-passed ST trainees with income up to ₹2.50 lakh are NOT
  eligible, because they get the GOI post-matric scholarship instead (GR 29.07.2019,
  condition 7). A caste validity certificate is required (condition 1).
- **MAFSU EBC:** added the rule "failed completely 2+ times = ineligible" (GR condition 26).

**Flagged, not resolved**
- **MAFSU Panjabrao income limit:** the eligibility text says 6 lakh, but the same page's
  quota table says 8 lakh. 8 lakh is encoded, and the conflict is shown to students.
- **Panjabrao allowance rates for MAFSU and MCAER:** the 2024 rates GR covers DTE, DHE and
  DOA only. The 1–8 lakh band for the hostel allowance was not found in any GR read.
- **OBC vocational:** the page includes SEBC, but the 2021 GR names only VJNT, OBC and SBC.

**Tests and evidence**
- 16 new reference personas: positive cases, boundaries at exactly ₹8,00,000, ₹8,00,001
  and ₹2,50,001, and negatives (management quota, day scholar, no validity certificate,
  wrong category).
- The E2E test no longer hard-codes the scheme count.
- Results:
  - Backend `pytest`: **689 passed**.
  - ruff, ruff format and mypy: clean.
  - `tsc` and `eslint`: clean.
  - `vitest`: **59 passed**.
  - Playwright: **6 passed**.
  - Reference personas: **96/96 expectations met** (64 personas).
- Published: 7 new schemes plus a new version of `mh_doa_shahu_fee_ebc`. This is
  non-destructive; the other 28 are unchanged.
- Checked live on `/student/schemes/mh_mafsu_panjabrao_hostel`: the conflict is shown.

**Coverage now**
- 36 schemes encoded: 18 gr_checked, 14 gr_partial, 4 gr_unavailable.
- Human sign-off is still pending for all of them.
- Still awaiting: 19 MahaDBT and 20 NSP schemes (plus 3 out of scope).

**Next checkpoint**
- Remaining MahaDBT schemes:
  - TDD vocational fee and maintenance (keys 9, 10);
  - the DHE merit and fellowship family (13, 15–20, 22–24, 27, 28);
  - OBC welfare (31, 32);
  - minority DHE / DMER / MCAER (44, 46, 47).
- NSP schemes need their guideline PDFs from scholarships.gov.in.

Nothing was committed.

## Batch 4: 7 more MahaDBT schemes encoded from official sources (2026-12-07)

**What was encoded.** Each scheme was encoded from its MahaDBT 1.0 public page, read one
page at a time by hand, and its linked GR PDF. The GRs are stored in scratch only and listed
with their SHA-256 in `backend/data/gr_review.yaml`.

| Key | Scheme | GR read | Level | Lifecycle |
|---|---|---|---|---|
| 9 | `mh_tdd_vocational_fee_st` (ST, unaided professional, fee) | व्यअप्र-2021/94, 17.01.2022 (p.1–5) | gr_checked | active |
| 10 | `mh_tdd_vocational_maintenance_st` | आवगृ-1204/18, 24.08.2004 (p.1–5) | gr_partial | review_due |
| 31 | `mh_vjnt_sbc_maintenance_professional` | इमाव-2003/203, 18.06.2003 (p.1–3) | gr_partial, with a conflict | review_due |
| 32 | `mh_vjnt_sbc_shahu_merit` | इमाव-2003/204, 25.07.2003 (p.1–2) | gr_checked | active |
| 44 | `mh_minority_dhe_part2` | अविवि-2020/50, 04.10.2022 + 03.11.2018 (₹8 lakh) | gr_checked | active |
| 46 | `mh_minority_professional_dmer` | अविवि-2020/50, 04.10.2022 | gr_checked | active |
| 47 | `mh_minority_professional_mcaer` | same GR (PDF 88 is byte-identical to PDF 35) | gr_checked | active |

**Changes from the GRs.** These are recorded as GR corrections, each with its doc, page and
verbatim quote.
- **ST fee reimbursement:** added the following rules from GR p.3–4:
  - unaided or private institution only;
  - Maharashtra domicile;
  - no other scholarship;
  - caste validity required.
- **ST and VJNT/SBC maintenance:** the student must *hold* the GOI post-matric scholarship
  (GR annex A condition 2). Students living at home are not eligible; this is a manual check.
- **Minority DHE, DMER and MCAER:** added the following rules from the 04.10.2022 GR:
  - two or more complete failures make the student permanently ineligible (para 11);
  - distance, correspondence and part-time courses are excluded (para 5(घ));
  - for DHE and DMER: SSC passed from Maharashtra, and no other scholarship.
- **Existing `mh_minority_professional_dte` raised to gr_checked.** The main 2022 GR had been
  scanned in PDF 26 and not read; its text copy (PDF 35) has now been read, and the same two
  rules were added.
- **VJNT/SBC Shahu merit: "no education gap" is now a manual check, not a rule.** The page
  gives no number of years, so a value of 0 would be invented. The validator flagged it.

**Conflicts and gaps, reported rather than resolved.**
- **VJNT/SBC maintenance income limit.**
  - The page says ₹1 lakh.
  - The 2003 GR ties the limit to the GOI post-matric limit, which was ₹65,290 then "as
    revised". That scheme is now PM-YASASVI.
  - Encoded: the page value. Marked `review_due` for a human to check.
- **DMER minority.** The page allows students studying outside Maharashtra; the GR requires
  SSC passed from Maharashtra. Both are shown.
- **Minority DHE.** The page lists law and education courses; the GR names only arts,
  commerce and science for the ₹5,000 band. This is an open issue.
- **Two-children condition.** The 2022 GR says "two children of a family", while the 2023
  corrigendum says "any two". It stays a manual check.
- **Not read:**
  - GR 9, pages 6–14;
  - GR 14, pages 1–14 (scanned 2011 GRs);
  - GR 8, pages 7–13.
- **TDD maintenance:** rates have not changed since 2004.

**Tests and evidence**
- 19 new reference personas (ids 65–83), including these boundaries:
  - income exactly ₹2,50,000 and ₹2,50,001 (ST fee and ST maintenance give opposite results);
  - income ₹1,00,000 and ₹1,00,001 (VJNT maintenance);
  - SSC marks 75% and 74.9% (merit);
  - income ₹8,00,000 and ₹8,00,001 (minority).
- Negative personas: aided institution, no caste validity, not a GOI scholarship holder,
  studying outside Maharashtra, distance learning, non-minority student, failed twice, and
  already holding another scholarship.
- Results:
  - Backend `pytest`: **771 passed**.
  - ruff, ruff format and mypy: clean.
  - `tsc` and `eslint`: clean.
  - `vitest`: **59 passed**.
  - Playwright: **6 passed**.
  - Reference personas: **118/118 expectations met** (83 personas).
- Published to SQLite without deleting anything: 7 new schemes, plus a new version of
  `mh_minority_professional_dte`. The other 35 are unchanged.
- Live API check: `/api/schemes` lists 43 real schemes. The VJNT maintenance scheme shows
  gr_partial / review_due with 2 open issues.

**Coverage now**
- 43 schemes encoded: 24 gr_checked, 15 gr_partial, 4 gr_unavailable.
- Lifecycle: 7 review_due, 1 cohort_closed.
- Human sign-off is still pending for all of them.
- Still awaiting: 12 MahaDBT schemes (the DHE merit and fellowship family, keys 13, 15–20,
  22–24, 27, 28) and 20 NSP schemes. 3 schemes are out of scope.

Nothing was committed.

## Batch 5: DHE merit family and junior-college scholarships (2026-12-07)

This batch covered 12 MahaDBT 1.0 pages, read one at a time by hand in the browser, and
their linked GR PDFs (13, 16–21, 23, 27, 28). The PDFs are stored in scratch only, with
SHA-256 values in `backend/data/gr_review.yaml`. Most of these GRs are scanned 1964–1996
orders, which I read from rendered page images.

### Encoded (7 schemes)

| Key | Scheme | GR evidence | Level | Lifecycle |
|---|---|---|---|---|
| 15 | `mh_dhe_eklavya` | GR 07.02.1996 (p.6–7); income revised to ₹75,000 by GR 05.02.2004 (p.10–11) | gr_checked | active |
| 16 | `mh_dhe_open_merit` | GR 16.11.1964 (payment); rate ₹100/month in GR 05.02.2004 | gr_partial | review_due |
| 17 | `mh_dhe_maths_physics_merit` | GR 07.10.1985 (100 awards); rate in GR 05.02.2004 | gr_partial | review_due |
| 18 | `mh_dhe_vidyaniketan` | GR 02.09.1986 (p.6–7) | gr_partial, with a conflict | review_due |
| 24 | `mh_dhe_panjabrao_hostel` | SEBC extension GR 11.07.2019 (p.1–4) | gr_partial | active |
| 27 | `mh_school_open_merit_junior` | Linked PDF is the wrong scheme's GR | gr_unavailable | active |
| 28 | `mh_school_ebc_merit_junior` | GR 09.01.2019 (income ₹8 lakh) | gr_partial, with a conflict | active |

### Read but not encoded (inventory status `incomplete`, reason recorded)

These schemes have no eligibility rule a student profile can test, so encoding them would
produce false "eligible" results.
- **AMS junior and senior (keys 13, 23):** awarded to board-exam top rankers by DHE sanction.
- **Dakshina Adhichatra (19):** limited to PG students of 10 named colleges and 5 universities.
- **Government Research Adhichatra (20):** limited to Ph.D. scholars at named institutes,
  chosen by committee.
- **JNU scholarship (22):** one student, chosen by JNU.

The rates for 19, 20 and 22 match the 2004 rates GR.

### Changes from the GRs

Each change is recorded with its doc, page and quote.
- **Eklavya:**
  - added a rule: no other central or state scholarship (condition 7);
  - added a rule: part-time course students are not eligible (condition 4);
  - added a manual check: B.Ed., M.Phil. and Ph.D. are excluded, and renewal needs 75%
    attendance and 50% marks.
- **Vidyaniketan:** the level rule now covers 11th–12th, degree *and* PG study. The page says
  "only UG".
- **EBC junior-college merit:** added an income limit of ₹8 lakh or less (GR 09.01.2019).
  The page states no income limit.

### New profile fields

Each new field exists because an official page uses it.
- `hsc_percentage` and `graduation_percentage`: added to the registry and the onboarding
  "education" section.
- `ssc_from_govt_vidyaniketan`: added to the registry and the "other" section.
- New supporting document type `vidyaniketan_entitlement_card`: added to the classifier,
  the extractor and the frontend document list.
- Labels were added in en, mr and hi.

### Conflicts and gaps (reported, not resolved)

- **Eklavya:** the page forbids any part-time job; the GR allows part-time work such as
  tuition if the earnings stay below the scholarship amount. A full-time job is encoded as a
  rule; part-time work is a manual check.
- **Vidyaniketan amount:** the page says ₹100 per month; the 1986 GR says ₹1,000 per year
  (junior college) and ₹1,500 per year (college).
- **EBC merit:** the page overview says "boys only", but the page lists girls' rates and the
  1996 GR covers girls. No gender rule is encoded.
- **Key 27:** the linked PDF 27 is the GR of the EBC scheme, so no GR exists for the open
  merit junior-college scheme. Marked gr_unavailable.
- **Panjabrao (DHE):** PDF 13 does not contain the base 2017 GR or the current rate GR. The
  rates are the same ones confirmed for the DTE scheme (gr_25).
- **Not read:** PDF 13 pages 12–28 and PDF 17 pages 7–10.
- **"First attempt" in SSC** (open and EBC junior-college merit) is a manual check.

### Tests and evidence

- 21 new personas (ids 84–104), including these boundaries:
  - Eklavya: graduation marks 60% (arts) and 69.9% (science); income ₹75,000 and ₹75,001;
  - Open merit: HSC 60% and 59.9%;
  - Vidyaniketan: SSC 59%;
  - Panjabrao: income ₹8,00,000 for professional courses, and ₹1,00,000 / ₹1,00,001 for
    non-professional courses;
  - Junior college: SSC 60% / 59.9% and 50% / 49.9%; income ₹8,00,000 / ₹8,00,001.
- Negative cases: engineering stream, another scholarship already held, part-time course,
  not a Vidyaniketan alumnus, OBC admission (Panjabrao), and a day scholar.
- Results:
  - Backend `pytest`: **844 passed**.
  - ruff, ruff format and mypy: clean.
  - `tsc` and `eslint`: clean.
  - `vitest`: **59 passed**.
  - Playwright: **6 passed**.
  - Reference personas: **145/145 expectations met** (104 personas).
- Published to SQLite without deleting anything: 7 new schemes; the other 43 are unchanged.
  `/api/schemes` lists 50 real schemes.

### Coverage now

- **MahaDBT: all 55 pages have been read.**
  - 50 schemes encoded: 25 gr_checked, 20 gr_partial, 5 gr_unavailable.
  - 5 are `incomplete` (selection-only schemes).
  - Lifecycle: 10 review_due, 1 cohort_closed.
- Human sign-off is still pending for every scheme.
- **NSP:** 20 schemes still awaiting their guideline PDFs from scholarships.gov.in; 3 out of
  scope.

Nothing was committed.

## NSP batch: 5 central schemes encoded from official guideline PDFs; hand-over (2026-12-07)

**Sources.** I downloaded 18 guideline PDFs from the public `scholarships.gov.in/public/schemeGuidelines/`
links recorded in the inventory, once each, by hand, into a scratch folder.
- I extracted their text with PyMuPDF; 17 have a text layer.
- The PMSS-CAPF guideline is scanned (18 image pages) and was **not read**.
- The two Swanath PDFs are byte-identical.

**Encoded: 5 schemes, using a new `nsp_scheme()` builder.** Every rule quotes the guideline
**verbatim with its PDF page**. A script confirmed each quote appears on the cited page.

| Inventory key | scheme_id | Guideline (pages read) | Rules |
|---|---|---|---|
| nsp_csss | `in_nsp_csss` | CSSS guidelines, updated 07.02.2024 (p.1–3) | ug/pg; regular mode; recognised institution; no other scholarship / fee waiver; income ≤ ₹4.5 lakh. 80th percentile in Class XII is a manual check |
| nsp_aicte_pragati_degree | `in_nsp_aicte_pragati_degree` | AICTE_2010_G (p.2–4) | girl; ug; 1st year or lateral 2nd year; AICTE-approved institution; income ≤ ₹8 lakh; no other scholarship |
| nsp_aicte_pragati_diploma | `in_nsp_aicte_pragati_diploma` | AICTE_2011_G (p.2–4) | same rules, diploma level |
| nsp_aicte_saksham_degree | `in_nsp_aicte_saksham_degree` | AICTE_2012_G (p.2–3) | disability ≥ 40%; ug; 1st or lateral 2nd year; AICTE; income ≤ ₹8 lakh; no other scholarship |
| nsp_aicte_saksham_diploma | `in_nsp_aicte_saksham_diploma` | AICTE_2013_G (p.2–3) | same rules, diploma level |

**Structure.**
- NSP schemes have `state: IN`, `catalogue.portal: NSP`, `level: central` and
  `verification.source_kind: guidelines`.
- The guideline is recorded as the source and `gr_ref`, with its SHA-256.
- `gr_review.yaml` stays MahaDBT-only, and `apply_gr_review` skips NSP schemes.
- `tests/test_gr_review.py` now covers MahaDBT schemes, plus a new NSP test: the guideline
  URL and SHA-256 are present, every rule and manual check cites the guideline and a page,
  and `human_reviewed` is false.

**Honest limits.**
- The AICTE guidelines hosted on NSP are dated **July 2020 (AY 2020-21)**; a newer version
  may exist. This is recorded as an open issue on each AICTE scheme.
- The AICTE "1st year or lateral 2nd year" rule describes a *fresh* application, so renewal
  students in later years are not covered by the pre-check.
- The "two girls per family" (Pragati) and "gap ≤ 2 years" conditions are manual checks.
  The validator cannot ground the word "two" as a number, and no profile field matches
  "girls per family".
- All selection is merit- or slot-based; "pass" means only that the encoded conditions are
  met.

**Not encoded: 15 NSP schemes, all still `awaiting_source`.** Their guideline PDFs were
downloaded and hashed but not encoded, because usage ran short. The next agent should
continue in this order:
1. NMMSS (`NMMSSGuidelines.pdf`, 8 pages, text);
2. UGC PG scholarship (8 pages);
3. PM YASASVI top-class college (7 pages) and school (3 pages);
4. Top Class SC (44 pages) and ST top class (31 pages);
5. DEPwD pre-matric, post-matric and top-class (`DEPDGuidelines_1.pdf`, 61 pages, one file
   for 3 schemes);
6. ICAR NTS-UG (3 pages);
7. Labour wards post-matric (6 pages; 3 pages image-only);
8. AICTE Swanath degree and diploma (one identical 8-page file);
9. PMSS Railways (25 pages);
10. PMSS CAPF (**scanned**: needs OCR or visual reading).

SHA-256 values for re-checking the downloads:

| PDF | SHA-256 |
|---|---|
| NMMSS | dd3f648c52bf7971dbab71953f4818a43fefb199fd2922bc0320ed185b10e61c |
| UGC PG | f27d78ed021e88d910ae2aca039092aacf9e054769e8140f8e8a4b39ec206a47 |
| YASASVI college | ebf728c2fffb0cf6dfd3a3548b7d0e86951d2491c74602976c484ee03cc9d196 |
| YASASVI school | 5c87b27f37145d62e944157609e82d4dfc4c0422e57788dcf3e1b3132831869f |
| Top Class SC | 8b547faa5e8978aeccf07759641d00d2c2214712c277bef95927417479fa9344 |
| ST | 038496d08d76dafd333cb553449229b3c69e9a09aed45a36258c7cba0fb58856 |
| DEPwD | 2f4a1e8a7d453cf049092960d0f5df950cccbc382f224db0a1503cf714ca6171 |
| ICAR | b194bd76f0c9156b300922af888bec2d83b7455059c006c9119a16419d221726 |
| Labour | fca84422cc4faf84e6227479d81f4a8e25ffe653552e8c29f146cc52500c0e52 |
| Swanath | d9986d39167b660b814f871feca5b0accbc8ce08b6a7f95f7c5a07e4c8f6ee04 |
| Railways | eadd826d8c734394ab2af4a161fb221b9f3594dde4017490e897c3b760e13f16 |
| CAPF | 61d3a64cc4df73a33128233df8538e08bd855bfbef71385849ebd1a9c32d2320 |

**Tests and evidence**
- 10 new personas (ids 105–114), including these boundaries:
  - income ₹4,50,000 and ₹4,50,001 (CSSS);
  - income ₹8,00,000 and ₹8,00,001 (Pragati);
  - disability 40% and 39% (Saksham).
- Negative personas: distance mode, diploma with a fee reimbursement, a boy (Pragati), and
  3rd-year fresh applicants.
- Results:
  - Backend `pytest`: **876 passed**.
  - ruff, ruff format and mypy: clean.
  - `tsc` and `eslint`: clean.
  - `vitest`: **59 passed**.
  - Playwright: **6 passed**.
  - Reference personas: **157/157 expectations met** (114 personas).
- Database: backed up to `backend/data/local.db.bak-20261207-nsp`, then published 5 new
  schemes without deleting anything. The other 50 are unchanged. `/api/schemes` lists 55
  real schemes.

**Coverage now**
- 55 real schemes published: 50 MahaDBT and 5 NSP.
- MahaDBT: all 55 pages read; 50 encoded, 5 incomplete.
- NSP: 5 encoded, 15 awaiting encoding, 3 out of scope.
- No scheme is human-reviewed.

**Hand-over.** `docs/ANTIGRAVITY_HANDOVER.md` covers the following:
- architecture and stack;
- folder structure;
- database schema and current state;
- Windows commands;
- the engine, DSL, versioning and evidence structure;
- the Gemini integration plan and key handling;
- known bugs, mocks and limits;
- next steps in priority order.

Nothing was committed.

---

## NSP batch 2 + workflow / security audit (2026-12-07)

**What was built**
- **14 more NSP schemes encoded** from their official guideline PDFs (verbatim quotes, with
  pages, in `scripts/build_real_schemes.py`, section "NSP batch 2"):
  - NMMSS;
  - UGC PG;
  - PM YASASVI school and college;
  - Top Class SC;
  - ST Top Class;
  - DEPwD pre-matric, post-matric and top class;
  - ICAR NTS-UG;
  - Labour wards;
  - AICTE Swanath degree and diploma;
  - PMSS Railways.
- **PMSS CAPF is marked `incomplete`.** Its PDF is a scan with no text layer, so nothing
  can be quoted verbatim. It needs OCR plus manual reading.
- **All 148 NSP quotes were machine-checked** against the text of the page they cite: none
  is missing. OCR noise is kept as printed (e.g. "Govemment"), and those schemes say so in
  `open_issues`.
- **Accuracy fix found in the audit: 3 new yes/no profile fields**, `parent_listed_worker`,
  `ward_of_rpf_rpsf` and `swanath_hardship_category`.
  - They are in the registry, the guided form ("family" section) and the en/mr/hi labels.
  - Before, the Labour, Railways and Swanath schemes showed **eligible to every student**,
    because their core condition was only a manual note.
  - Now they are rules. An unanswered question gives CANNOT_DECIDE ("answer this"), and
    "no" gives NOT_ELIGIBLE.
- **29 new personas (ids 115–143)** cover:
  - income boundaries: ₹3,50,000/₹3,50,001, ₹2,49,999/₹2,50,000 (YASASVI "less than"),
    ₹6,00,000, ₹8,00,000/₹8,00,001 and ₹2,52,000;
  - age 29/30 for UGC PG, and a missing date of birth giving unknown;
  - disability 39%/45%;
  - 60%/59.9% MEQ for Railways;
  - home-state vs out-of-state for ICAR;
  - unanswered family fields.
- **`test_monitoring` updated.** It assumed some inventory entry is still
  `awaiting_source`; none is now. It checks that every `awaiting_source` or `incomplete`
  entry is listed.

**Audit results (live API on localhost, all five roles)**
- **Student:**
  - home, results, guided form, applications, report PDF, upload pack, documents,
    consistency, notifications, scheme detail, search, what-if and data export all return
    200;
  - the disclaimer is present;
  - an empty profile gives CANNOT_DECIDE for all 69 schemes (never eligible);
  - a full profile gives ELIGIBLE_BUT_DOCUMENT_ISSUES where documents are missing.
- **Institute, operator, reviewer and admin:** every home page and list endpoint returns 200.
  The super-admin institute dashboard returns 404 until an institution is chosen; this is by
  design.
- **Security (read-only probe):**
  - anonymous requests get 401;
  - a student gets 403 or 404 on admin, review, institute, operator, monitoring and
    ingestion;
  - a reviewer cannot open admin users, and an operator cannot open review tasks;
  - a student cannot read another user's document or page image;
  - no unmasked 12-digit Aadhaar-like number is stored in `extracted_fields`, `llm_calls`,
    `audit_log` or `profile_answers`.
- **Data integrity:**
  - exactly one published version per scheme;
  - all 69 real scheme files equal their published DSL (after Pydantic normalisation);
  - no orphan documents.
- **Scheme-version statuses:** the 10 `needs_review` versions are expected, and none is a
  real scheme:
  - 2 gold seed skeletons;
  - 8 synthetic ingestion drafts waiting in the reviewer queue (8 open review tasks).

**Found but NOT changed (needs a human decision)**
- **Demo student shows no eligible scheme.** The seed stored only 4 typed answers, so most
  schemes are CANNOT_DECIDE with the missing questions listed. That is correct behaviour;
  for the viva, answer the guided form first (user data was not modified).
- **Shahu Maharaj EBC fee schemes (`mh_*_shahu_fee_ebc`): GR checked on 2026-12-07.** An SC
  student with no other scholarship passes the encoded rules.
  - **Scheme GR (07.10.2017, gr_24 p.11-19):** defines the beneficiaries only as
    "economically weaker" students. It has no caste clause.
  - **SEBC extension GR (11.07.2019, gr_24 p.1-2):** extends the scheme to SEBC "without any
    change" to the existing eligibility conditions.
  - **Circular of 19.07.2024 (gr_24 / gr_48 p.75):** names EBC, EWS, SEBC and OBC students as
    the categories whose fee is reimbursed. It is a fee-collection circular, not an
    eligibility rule.
  - **Result:** there is no verbatim SC/ST exclusion, so **no category rule was encoded**.
    All five schemes now carry a cited manual check (p.75) and an open issue saying the
    category needs reviewer confirmation. A reviewer with the department's instructions
    should decide whether to add a hard rule.
- **Notified-institution lists are manual checks.** This covers Top Class SC/ST, YASASVI,
  DEPwD top class and NMMSS's selection exam. A student is shown "eligible + manual checks"
  until the institution list is checked by hand.

**Results**
- Backend `pytest`: **971 passed**.
- ruff, ruff format and mypy: clean.
- `tsc` and `eslint`: clean.
- `vitest`: **59 passed**.
- Playwright: **6 passed**.
- Reference personas: **196/196 expectations met** (143 personas).

**Coverage now**
- **69 real schemes published**: 50 MahaDBT and 19 NSP.
- MahaDBT: 50 encoded, 5 incomplete.
- NSP: 19 encoded, 1 incomplete (CAPF), 3 out of scope.
- No scheme is human-reviewed.

**Database.** Backed up to `backend/data/local.db.bak-20261207-nsp2`, then published
non-destructively. Nothing was reset or deleted. One throwaway audit account was created and
removed through `DELETE /api/me`.

Nothing was committed.

Update (Shahu EBC category check): 5 schemes republished (backup `local.db.bak-20261207-shahu`); backend `pytest` **971 passed**. Nothing was committed.

## Gemini document reading (2026-12-07)

**Request:** read the student's documents with Google Gemini through the backend
(Marathi, Hindi and English; PDFs and images), show the values for the student to check
and confirm, check them across documents, save them and recompute eligibility. Gemini only
reads. The deterministic rule engine still decides every status.

> **Status:** everything is tested with a **mocked** Gemini (no network, `make test`). After
> the key was added to `backend/.env`, **3 REAL API tests passed** (see "Real API results"
> below). Real tests use synthetic documents only.

### Root cause of the "income certificate extraction issue"
- The synthetic English income certificates already extracted 8/8 fields.
- The real failures were:
  1. The offline OCR (RapidOCR) is **Latin-only**: a Marathi certificate comes out as
     garbage (shown by the smoke document: "वार्षिक उत्पन्न : रुपये १,८५,०००/-" was read
     as `aR4f a- : 3 2,4,000/-`).
  2. The money parser read "रुपये 1.5 लाख" as 1 and "2025-26 : Rs 2,40,000" as 2025.
  3. Devanagari digits were not parsed for typed fields ("२०२५-२६" became None).
  4. Marathi labels, category words and gender words were missing.
  5. **Any certificate that prints the holder's Aadhaar number was classified as an
     Aadhaar card.** "Aadhaar" was a strong keyword, so a tie went to Aadhaar. This also
     affected the offline reader.
- Fixes:
  - (1) Gemini vision.
  - (2) and (3) Rewritten `parse_money` (lakh/लाख, currency-first, financial years and
    dates ignored); typed fields are parsed on ASCII digits.
  - (4) Marathi/Hindi words added to `normalize.py` and `classify.py` (plus the
    `ews_certificate` type).
  - (5) A bare Aadhaar mention no longer wins against another document's title.
- The document eval is unchanged: 44 documents, field accuracy 0.981, classification 1.0.

### What was built
| Part | Where |
|---|---|
| Gemini provider: REST over httpx, key in the `x-goog-api-key` header (never in the URL), JSON schema output, one retry for 5xx and timeouts, no retry for 429, error codes | `backend/app/llm/providers.py` (`GeminiProvider`, `ProviderUnavailableError`, `inline_refs`) |
| Settings `GEMINI_API_KEY` (SecretStr, never printed), `GEMINI_MODEL`, `GEMINI_TIMEOUT_S`, `DOC_AI_PROVIDER` (default `local`), `DOC_AI_VISION` | `app/core/config.py`, `.env.example` |
| Versioned prompt: copy values as printed, in their own script; OCR row or -1; Aadhaar last 4 only; `readable` / `language` | `app/llm/prompts/doc_read_gemini.v1.md` |
| Privacy gate: server configured **and** the student's new `ai_cloud` consent. An Aadhaar card image is never sent. Lines with a masked Aadhaar number are blacked out on other pages. At most 3 pages; PDFs rendered at 150 dpi | `app/documents/ai_reader.py` |
| Extraction: a value in its OCR row keeps the box. A value read from the image only becomes `gemini_image` (no box, confidence capped at 0.7, never above "ocr" trust). Every failure (quota, timeout, auth, network, server, blocked, invalid output, no fields) falls back to the offline reader, and `extract_info.fallback` says why | `app/documents/extract.py`, `pipeline.py`, `consistency/service.py` |
| `documents.extract_info` (JSON) | migration `0011_doc_ai.py`, **applied to `local.db`** (backup `local.db.bak-20261207-gemini`; 1049 documents and 79 schemes intact) |
| More fields: marksheet DOB; ration card, fee receipt and NCL fields; new `ews_certificate` | `DOC_FIELDS` in `extract.py` |
| Student types a value the reader missed: `POST /api/documents/{id}/fields`, checked against the field registry, marked "typed" (low trust). Also `missing_fields` on every document and `GET /api/doc-ai` (available / vision / consented, never the key) | `app/api/documents.py`, `docs/API.md` (regenerated) |
| **Rule 3 enforced:** only **confirmed** documents feed the profile and eligibility. Unconfirmed ones get a `not_confirmed` warning. Results are recomputed on every request, so confirming a document recalculates eligibility | `consistency/checker.py` |
| Cross-document checks added: income, course level, stream and year (warn). District compared across scripts (पुणे = Pune) | `consistency/checker.py` |
| UI: AI notice ("not an official verification"), AI consent (shown only if the server has Gemini), reader and fallback messages, "read by AI from the image, check carefully" marker, missing-field inputs, page buttons for multi-page PDFs, "values count only after you confirm"; results refresh after any document change. en/mr/hi texts | `frontend/src/features/documents/*`, `pages/StudentDocumentsPage.tsx`, `i18n/*.json` |

**Statuses:** the engine's existing statuses are unchanged. Notably `CANNOT_DECIDE` is
what the request calls "needs more information". No status was renamed and no rule was
touched.

### Tests: mocked vs real
| Kind | Tests | Result |
|---|---|---|
| **Mocked** Gemini HTTP (`httpx.MockTransport`): success, key header, schema inlining, 429 not retried, 401/403/404, 5xx and timeout retried, network, schema-rejected retry, safety block, empty answer, thought parts skipped, token counts | `backend/tests/test_gemini.py` | pass |
| **Mocked** extraction: Marathi image-only values (₹1.5 lakh → 150000, २०२५-२६ → 2025-26), grounding and dropping, garbled OCR row, Aadhaar masked in the answer, fallback on quota / invalid / unreadable, Aadhaar image never sent, redaction pixels, vision off | same | pass |
| **Mocked** API journey: upload → fake Gemini → unconfirmed values ignored → student types the missing district and corrects the income → confirm → DB saved → results go from `CANNOT_DECIDE` to `ELIGIBLE_BUT_DOCUMENT_ISSUES` (caste documents missing); also no consent → offline reader; quota on upload → fallback shown | same | pass |
| **REAL** Gemini API: synthetic Marathi income certificate, through the reader; and the full API journey (upload → real Gemini → confirm → profile) for a **PNG** and a **PDF** | `scripts/gemini_smoke.py`, `test_real_gemini_*` (skipped unless `RUN_REAL_GEMINI=1` and a key) | **3/3 passed** |
| Backend suite (mocked) | 999 passed, 3 skipped (the real tests); ruff, format and mypy clean | |
| Frontend | tsc and eslint clean; vitest 62 passed (4 new document tests) | |
| Playwright e2e and a browser check of the new UI | **not run this round**: the e2e flow registers users, and logging in as the demo student was blocked by the session's safety classifier. The UI is covered by the vitest tests only | |

To run the real test once a key exists (PowerShell, repo root):
```powershell
$env:GEMINI_API_KEY = "<your key>"; $env:DOC_AI_PROVIDER = "gemini"
backend\.venv\Scripts\python.exe scripts\gemini_smoke.py
```
To use Gemini in the app: put `DOC_AI_PROVIDER=gemini` and `GEMINI_API_KEY=...` in
`backend\.env` (git-ignored), restart the API, and grant the AI consent on the Documents
page.

### Real API results (2026-12-07, key in `backend/.env`)
- `gemini-2.5-flash` (the first default) is **closed to new API keys**: HTTP 404. The app
  fell back to the offline reader with `fallback: bad_request`, which showed that the
  fallback works.
- The models available to the key were listed and compared on the synthetic Marathi
  certificate (one request each):

  | Model | Thinking | Time | Values |
  |---|---|---|---|
  | gemini-3.5-flash | default | 115 s (a 60 s timeout, then a retry) | 5/5 correct |
  | gemini-3.5-flash | low | 47 s | 5/5 |
  | gemini-3.5-flash | minimal | 90 s | 5/5 |
  | **gemini-3.5-flash-lite** | **low** | **2.5–4.5 s** | **5/5** |

- New default: `GEMINI_MODEL=gemini-3.5-flash-lite`, plus a new setting
  `GEMINI_THINKING=low`. It is sent as `thinkingConfig.thinkingLevel` and dropped
  automatically if a model rejects it (mocked test added).
- Values read: name प्रिया सुनील पाटील, district पुणे, financial year २०२५-२६ → 2025-26,
  income "रुपये १,८५,०००/-" → 185000, issue date १५/०४/२०२६ → 2026-04-15. They were
  copied in their original script, as the prompt asks. The garbled OCR rows did not match,
  so all were marked image-only (70%, no box).
- `make test` stays offline: `tests/conftest.py` now forces `DOC_AI_PROVIDER=local`, so
  the key in `backend/.env` is never used by mocked tests.

### Limitations (open)
1. **Real API coverage is small:** one synthetic Marathi income certificate, as PNG and as
   PDF, 2.5–5 s per page. Real scanned certificates (photos, stamps, tables, Hindi, other
   document types), rate limits and cost are still unmeasured. Model names change: if
   Google retires the model, set `GEMINI_MODEL` (the app falls back safely meanwhile).
2. **Aadhaar numbers printed only in Devanagari digits** on a non-Aadhaar document are not
   found by the Latin-only OCR, so they cannot be blacked out before the image is sent. The
   prompt asks for the last 4 digits only, and every answer is masked again. This is
   documented in `ai_reader.py`.
3. Image-only values have **no highlight box** (no OCR row). The student checks them
   against the preview; they are capped at 70% and marked.
4. The original image is deleted after `DOC_RAW_TTL_HOURS`. After that, changing the type
   re-reads only the stored OCR text (Gemini text-only).
5. The smoke document is drawn with PIL without text shaping, so some Devanagari conjuncts
   look unshaped. Real scans will differ.
6. **AI reading is not official verification.** The UI says so. Only DigiLocker or the
   issuing office can verify a certificate.
7. 32 older documents in `local.db` are ready but **unconfirmed**. They now count only after
   the student confirms them. The demo student's 5 documents are all confirmed, so the demo
   is unaffected.
8. Not committed (as instructed).

## Real document and browser validation with Gemini (2026-12-07)

**Every sample is SYNTHETIC.** No genuine certificate was available, and none may go in the repo
(CLAUDE.md rule 5). Each sample was written as HTML that copies the layout of the real document
(Maharashtra letterhead, stamp, QR placeholder, signature, Marathi, Devanagari digits or English),
rendered by Chromium (which shapes Devanagari correctly, unlike PIL), and watermarked
"नमुना / SYNTHETIC SAMPLE". OpenCV then made the degraded versions: scan, phone photo
(perspective and glare), 90° rotated, low light and scanned PDF.
- Generator: `scripts/generate_gemini_samples.py` plus `frontend/scripts/render_samples.mjs`.
- Files: `backend/eval/docs_gemini/` (labels in `labels.json`).
- REAL API test: `scripts/gemini_doc_eval.py [id prefixes]`. It takes the same path as an upload
  and is not part of `make test`.

### Results (model `gemini-3.5-flash-lite`, thinking low)
| Run | Files | Gemini answered | Type | Fields |
|---|---|---|---|---|
| 1st full run, prompt v1, before the fixes below | 60 (21 income, 39 other) | 60/60 | income 100%, other 98.3% | other 93.8% |
| Representative re-run after the fixes (prompt v2) | 27 | 27/27 | 100% | 98.9% (164/166) |

The re-run covered income_mr (all 7 variants), domicile_mr, ncl_mr, ews_en, bonafide_en and
admission_en (PNG, digital PDF, phone photo and scanned PDF each). Results are in
`docs/eval_results/gemini_real_docs.json`, which now holds only this 27-file re-run; the full
60-file v2 run was stopped to save time.
- 100% fields in the 1st run (not re-run, untouched by the fixes): caste_mr, caste_validity_en,
  ssc_mr, hsc_en, aadhaar, disability and hostel.
- income_en and income_bi were 7/7 on every variant.
- Each file took 2–5 s, about 2–9 s in the first run.

### Extraction errors found and fixed
1. `parse_money` read "3.25.000/-" (dotted lakh grouping) as 3. Fixed (`normalize.py`, tests added).
2. "Government Aided" was parsed as government. Fixed: aided is checked first.
3. A digital NCL PDF was classified as income by keywords. Fixed with new NCL keywords. A weak
   keyword guess (≤ 0.7) now also yields to Gemini's type (`extract.py`).
4. Gemini skipped category, caste, course_year, admission_type and institution_type. Fixed in
   prompt `doc_read_gemini.v2.md`, which adds per-field hints.
5. Certificate numbers were not read. `certificate_number` is now a document-only field: it is
   shown for review but never fed to the profile or rules.
6. Phone photos were refused (422) by a false glare warning on grey paper. Fixed in `quality.py`:
   glare is measured against the paper brightness.
7. Scorer fixes (not app fixes): names are compared with the app's own `compare_names`, so a
   title like कु. is ignored. The bonafide label was corrected to `aided`.

### Browser journey (real UI, real Gemini, http://localhost:5173, test account e2e-gemini)
Register → login → consent (including AI) → profile answers → scheme list and Shahu EBC detail
(rules with GR quotes) → checklist → upload `income_mr__photo.jpg` → Gemini read all 7 fields
correctly ("AI read, 70%", with preview) → edited the name (shown as "Typed by you") → confirm →
profile shows "Annual family income (₹) 168000, From your Income certificate" → results: Shahu
EBC no longer lists Annual family income as missing (it did before confirming). The counts are
unchanged (0 ready, 33 need information, 36 not eligible), because the scheme still needs answers
the student has not given.
- DB check: document 1050 has `confirmed=1`, `extract_method=gemini`, and
  `extract_info = {reader: gemini, vision: true, fallback: null}`.
- The built-in browser has no file picker, so the file was set on the input with a JS
  DataTransfer. The staged copy in `frontend/public/` was deleted afterwards.

### Checks
pytest: all passed (exit 0); ruff, ruff format and mypy (134 files): clean; vitest: 62 passed.

### Failures and limitations (open)
1. **Rotated (90°) photo:** in the re-run Gemini misread the income (184000 instead of 168000)
   and a certificate-number digit. In the 1st run only the digit was wrong. There is no
   auto-rotation: a prototype based on OCR scores could not tell orientations apart and cost
   about 15 s. The student review and confirm step (rule 3) is the safeguard.
2. **No genuine documents were tested.** Real stamps, handwriting, faded prints and other
   tahsil layouts are unmeasured.
3. Hindi documents were not generated; the samples cover Marathi, English and bilingual.
4. The full v2 run of all 60 files is pending. Caste, caste validity, SSC, HSC, the bilingual
   and English income certificates, Aadhaar, disability and hostel were last measured with
   prompt v1.
5. The eval pauses 4.5 s per file for free-tier rate limits. Cost and quotas at scale are
   unmeasured.
6. Not committed (as instructed).

## Student experience: personalised profile, guidance, validation, checklist (2026-12-07)

### What was built
1. **Profile by education level** (`backend/app/profile/onboarding.py`):
   - `SHOW_FOR_LEVEL` decides which questions each `course_level` sees:
     - School (Class 1–8, Class 9–10): class, board, percentage, passing year.
     - Junior college (`hsc`): stream limited to arts / commerce / science / vocational / other; year shown as 11th / 12th; board.
     - ITI / diploma / UG: degree, branch, university (UG), year, semester, grade system → CGPA scale, SGPA, CGPA.
     - PG / PhD: PG course, previous degree, graduation and HSC percentage.
   - College and admission questions are in their own section, shown only after 10th.
   - A Class 5 student never sees stream, semester, CGPA, admission or institution questions.
   - 13 new academic fields are in `field_registry.yaml`. **No scheme rule uses them**: they tailor the form and the checklist only.
   - **Stale answers are removed:** when the level changes (for example UG → school), typed answers that no longer fit, such as stream or course year, are deleted on save, so a hidden question can never reach the rule engine.
2. **Field guidance:** a short hint under 22 confusing questions (`hints.*` in en/mr/hi), covering:
   - CGPA vs SGPA vs percentage ("do not convert it yourself");
   - year vs semester;
   - passing year;
   - annual family income (Tahsildar certificate, no commas);
   - CAP vs institute-level admission;
   - institution type, professional course, gap years and failures.
3. **Validation**, in the frontend `features/profile/validate.ts` and the backend `app/profile/validation.py`, with the same error codes and messages in 3 languages:
   - **Range:** from the registry (percentage 0–100, income ≥ 0, ...).
   - **Logic:** CGPA/SGPA must not exceed the chosen scale (10 / 7 / 4); the semester must belong to the course year (year 2 = semester 3 or 4); course year ≤ the maximum for the level; passing year not in the future.
   - **Conditionally required:** passed SSC → SSC percentage; school → class; after 10th → course year; UG/diploma → degree; PG → PG course; grade points → scale and CGPA.
     - Checked only for the form section being saved (`PUT /api/profile/answers?section=...`), and only for questions the student was shown. A question revealed by this save is asked next; the page stays on the section and says so.
     - Other callers (what-if, scripts) may still send partial answers.
4. **Smart checklist** (`DocumentChecklist.tsx`, `checklist.ts`):
   - a scheme selector (also `?scheme=<id>`, linked from every result card as "Prepare documents for this scheme");
   - per document, the **scheme's own official wording** (`required_documents[].note`, now passed through the engine's `DocumentCheck.note`) and the financial-year validity rule;
   - a "For you" line from the student's answers (for example "your latest marksheet is the Semester 3 marksheet", 12th → 11th standard marksheet, PG year 1 → final-year degree marksheet, gap years);
   - the accepted format (PDF/JPG/PNG, 5 MB, one certificate per file, all pages of one certificate in one PDF).
   - No requirement is invented: the "For you" line only names which marksheet is the latest; the official wording stays the rule.
5. **Three improvements:**
   - (a) **Duplicate upload warning:** the same file (SHA-256) uploaded twice is marked `duplicate_of` on `GET /api/documents`, and the card links to the earlier upload.
   - (b) **No lost answers:** drafts survive switching sections, sections show "unsaved", and the browser warns before leaving. Stale answers are pruned (item 1).
   - (c) **New academic year reminder:** if course year, semester or class was typed before 1 June of the current academic year, the profile asks the student to update it. This is a reminder only; it decides nothing.

### Unchanged
- Eligibility is decided only by the rule engine.
- Gemini only reads documents.
- Unconfirmed values are not used, and confirmation is still required.
- No scheme, rule, GR evidence or database row was changed.
- The only rows removed are typed answers that a student's own level change made stale. During testing, that was the e2e test student only.

### Tests
- **Backend:** 1006 passed, 3 skipped (the opt-in real-Gemini tests).
  - New: `tests/test_profile_personalised.py` (6 tests: school, junior college, UG/PG, validation, stale pruning, year reminder) and a duplicate-upload test.
  - `test_applications` was updated: a form-section save must now include the required answers.
  - ruff and mypy (135 files) are clean.
- **Frontend:** vitest 66 passed (new `src/test/profile.test.ts`: validation, level hints, scheme filter with official notes). tsc and eslint are clean.
- **Browser** (real UI, e2e test student):
  - UG: required errors, semester/year mismatch and percentage over 100 caught in the UI; "grade points" revealed required CGPA questions; CGPA 8.4 on a 4-point scale refused.
  - Switch to Class 5: only class (1–8), board, percentage and passing year shown; the College section disappeared; stale UG answers deleted in the database.
  - Back to UG year 2, semester 4: the Shahu EBC checklist showed 5 documents with official wording and "latest marksheet = Semester 3".
  - Results were recalculated by the engine (33 → 27 schemes need more information); "Prepare documents" links work.

### Limitations
- The duplicate warning and the year reminder are covered by API tests, not by a browser upload.
- The "For you" marksheet line is generic: it names the latest marksheet; the scheme wording says which others (SSC, HSC) it wants.
- CGPA scales offered are 10 / 7 / 4. A university with another scale needs a new option.
- Official portal file-size limits are not shown (not in our sources). The format line describes this app's upload only.
- Not committed (as instructed).

---

## Document extraction pipeline fix (2026-12-07)

### Root causes found
1. **Bare Aadhaar mention suppressed Gemini page images and locked `doc_type`:** On Marathi/Hindi certificates where Latin-only RapidOCR garbled the Devanagari title but read an English `"Aadhaar No."` line, `classify()` scored `aadhaar` with `confidence = 1.0`. `ai_reader.page_images()` then suppressed the page image (returning `[]`), and `extract_document()` refused Gemini's visual classification because `type_confidence > 0.7`, resulting in empty or wrong fields.
2. **Single-keyword classification locked out Gemini's visual type:** A single strong keyword match (score 3, runner-up 0) gave `confidence = 1.0`, so `extract_document()` ignored Gemini's `read.doc_type` and dropped fields belonging to the actual document type.
3. **Multilingual normalisation gaps (silent `value = None`):** Valid values extracted by Gemini or OCR became `None` ("Not read" in the review screen) for Marathi/Hindi `course_year` (`द्वितीय वर्ष`), `institution_type` (`शासकीय`, `विनाअनुदानित`), `admission_type` (`केंद्रीभूत`), `is_hosteller` (`Hostel Resident`, `हाँ`), `category` (`NT(B)`, `अराखीव`, `इ.मा.व.`), `course` (`बी.टेक अभियांत्रिकी`, `B.Arch`), `date` (`YYYY-MM-DD`, `dd Month yyyy`, Devanagari month names), and `previous_marks_percentage` (`512 / 600 (85.33%)`).
4. **Missing Hindi classification & brittle local/fallback regexes:** `classify.py` lacked Hindi keywords, and `regex_find` in `extract.py` failed on numbered rows (`1. Student Name: ...`), Hindi labels, and common English label prefixes.
5. **EXIF orientation & JSON fence handling:** `decode_image()` ignored EXIF orientation on phone photos, and `LLMClient.generate()` did not strip markdown code fences when a provider returned fenced JSON.

### Fixes implemented
- `backend/app/documents/classify.py`: Added Hindi keywords and English/Marathi variants across document types; capped `aadhaar` confidence at `0.6` when no Aadhaar-card-specific indicators (UIDAI, Govt of India, enrolment no, etc.) are present.
- `backend/app/documents/pipeline.py`: Suppress page images for `aadhaar` only when user-selected or `classify().confidence > 0.7`.
- `backend/app/documents/extract.py`: Allow Gemini's visual `doc_type` to override single-keyword (`best_keyword_score < 6`) classifications; broadened `LABELS` and `_LABEL_RES` for Hindi and numbered/prefixed English rows.
- `backend/app/documents/normalize.py`: Added ISO/named-month/Devanagari date parsing, `%`-first percentage parsing, Marathi/Hindi `course_year`/`institution_type`/`admission_type`/`is_hosteller`/`category`/`course` mappings, and `NT(B)`-style bracketed category handling.
- `backend/app/documents/quality.py`: Applied EXIF orientation transpose in `decode_image()`.
- `backend/app/llm/client.py`: Added `_strip_json_fence()` before `json.loads()`.
- `backend/app/llm/prompts/doc_read_gemini.v2.md`: Added `is_hosteller`, `previous_marks_percentage`, and Hindi examples.
- `backend/tests/test_documents.py` & `backend/tests/test_gemini.py`: Added regression tests for Hindi/multilingual classification, normalisation, regex extraction, bare Aadhaar mention handling, and JSON fence stripping.

### Verification (2026-12-07)
- **Representative real Gemini API evaluation (17 documents, `gemini-3.5-flash-lite`):**
  - 15 Chromium/synthetic samples across 12 types (`income_certificate` mr/en/bi, `caste_certificate`, `caste_validity_certificate`, `domicile_certificate`, `non_creamy_layer_certificate`, `ews_certificate`, `marksheet` SSC & HSC, `bonafide_certificate`, `admission_letter`, `aadhaar`, `disability_certificate`, `hostel_certificate`) covering digital PDFs, scanned PDFs, PNGs, JPGs, and phone photos: **15/15 type accuracy, 81/81 (100%) fields**.
  - 2 PIL-rendered Hindi samples (`income_hi` PNG, `caste_hi` PDF): **2/2 type accuracy, 9/12 fields** (the 3 misses were PIL's unshaped Devanagari matras on synthetic names: `अमित`→`अमति`, `शर्मा`→`शर्मी`; all income/category/caste/district/date fields passed).
- **Browser E2E journey (`http://localhost:5173`, real API + real Gemini):**
  - Registered `e2e-extract-fix@example.test` → saved profile → opened Shahu EBC scheme → granted `check` + `ai_cloud` consent → uploaded `income_mr__photo.jpg` → DocumentCard showed `Read with AI (Google Gemini)` and all 7 extracted fields (`name`, `father_name`, `district`, `annual_family_income: ₹1,68,000`, `financial_year: 2025-26`, `issue_date: 18/05/2026`, `certificate_number`) → edited name (`Typed by you`) → confirmed (`1 / 21 required documents ready`) → Profile updated (`168000, From your Income certificate`) → Results recalculated (Shahu EBC and OBC Post-Matric no longer list `Annual family income` as missing).
- **Automated suites:**
  - Backend `pytest`: **1009 passed, 3 skipped** (opt-in real-Gemini tests).
  - Backend `ruff check`, `ruff format --check`, `mypy` (135 files): clean.
  - Frontend `tsc --noEmit`, `eslint --max-warnings=0`, `vitest`: **66 passed** (13 files).
- **Note:** Genuine real-world student documents (handwriting, stamps, varied tahsil layouts) remain untested; if `ai_cloud` consent is not granted, the local Latin-only OCR + regex fallback still cannot read Devanagari images. Not committed (as instructed).

---

## Results Redesign, Official Links Audit & Application Preparation (2026-12-07)

### What was built
1. **Marksheet aggregate percentage fix:**
   - Updated `doc_read_gemini.v2.md`, `normalize.py` (`parse_percent`), and `extract.py` (`LABELS`, `regex_find`, `build_fields`) to prioritize explicit aggregate/overall/final marks percentages over semester/credit percentages, fix 4-digit marks splitting (e.g. `1502 / 1600`), and flag ambiguous multi-percentage marksheets (`confidence < 0.8`) for student confirmation.
2. **Official scheme links & metadata audit:**
   - Verified all 19 NSP guideline PDF URLs (`scholarships.gov.in/public/schemeGuidelines/*.pdf`, all HTTP 200) and MahaDBT scheme pages (`SchemeData?str=...`, HTTP 200).
   - Extended `SchemeResult` (`backend/app/rules/engine.py`) with `department`, `portal`, `application_window`, `guideline_urls`, and `official_link_is_general` so guidelines PDFs and general portal URLs (`scholarships.gov.in/`) are surfaced separately with clear portal navigation guidance.
3. **Results page & Scheme detail redesign (`StudentResultsPage.tsx`, `SchemeCard.tsx`, `SchemeDetailPage.tsx`):**
   - Moved eligible schemes to the top of `/student/results` above the roadmap, questions, and what-if panel.
   - Added 4 clear clickable buckets (**Eligible**, **Eligible — manual check**, **Need more info**, **Not eligible**), search by name/department, and portal filter (`MahaDBT` / `NSP`).
   - Added `View details` and `Prepare application` actions, verified benefit/window display, and separate guideline vs. portal links.
   - Enhanced `SchemeDetailPage.tsx` with the student's inline `TraceTree` eligibility breakdown, per-document readiness badges, and separated guidelines/portal sections.
4. **Prefilled, editable Application Preparation workflow (`backend/alembic/versions/0012_application_draft.py`, `backend/app/applications/service.py`, `backend/app/api/applications.py`, `ApplyPage.tsx`):**
   - Added `application_records.draft_data` (migration `0012`, applied non-destructively to `local.db`).
   - Built scheme-specific application sections (`personal`, `category_income`, `academic`, `family_special`, `portal_readiness`) prefilled from confirmed documents (locked, never using unconfirmed Gemini values), profile answers, draft data, and account name.
   - Added `POST /api/applications/{scheme_id}` `save_draft` action (persisting drafts and syncing non-locked registry answers to `ProfileAnswer`), meaningful `preparation_status` tracking, and a client-side **Download prepared summary** (`.txt`) export.
   - Preserved all deterministic engine rules, mandatory confirmation, and official-portal hand-off boundaries (never submits to MahaDBT or NSP).

### Verification (2026-12-07)
- **Backend:** `pytest` **1011 passed, 3 skipped**; `ruff check`, `ruff format --check` (194 files), and `mypy` (135 files) all clean.
- **Frontend:** `tsc --noEmit`, `eslint --max-warnings=0`, and `vitest` (**66 passed**, 13 files) all clean.
- **Browser E2E (`http://localhost:5173`, `e2e-extract-fix@example.test`):** Verified login, `/student/results` buckets/filters/search, NSP `in_nsp_csss` detail view with separate guideline PDF + general portal note, MahaDBT `mh_obc_post_matric` prefilled application form (`annual_family_income = 168000` locked from Income certificate, profile fields prefilled), `Save draft` persistence across `page.reload()`, and export/hand-off controls.
- Not committed (as instructed).

---

## Student Experience Audit, 5-Persona Validation & Journey Features (2026-12-07)

### Implementation Checklist
- **Personalized student profile across School (Class 5 & 10), Junior College (Class 12), UG Engineering, and PG:** `COMPLETE`
  - Added `institution_name` and `academic_year` (profile-only fields in `field_registry.yaml` and `onboarding.py`).
  - Preserved `SHOW_FOR_LEVEL`, `SHOW_IF`, `STREAMS_FOR_LEVEL`, `YEARS_FOR_LEVEL`, `SCHOOL_CLASSES`, `REQUIRED_IF`, and `stale_answers` isolation.
- **Clear 5-part field guidance (`en` / `mr` / `hi`):** `COMPLETE`
  - Upgraded `hints.*` across `en.json`, `mr.json`, and `hi.json` for `institution_name`, `academic_year`, `previous_marks_percentage`, `latest_sgpa`, `latest_cgpa`, `course_year`, `current_semester`, `last_exam_passing_year`, `annual_family_income`, `admission_type`, `institution_type`, `ssc_percentage`, `hsc_percentage`, and `graduation_percentage`.
- **Frontend & backend validation:** `COMPLETE`
  - Fixed `above_scale` (`n > scale`) and added client-side `before_birth`, `invalid_dob`, and `invalid_academic_year` in `frontend/src/features/profile/validate.ts`.
  - Added backend `invalid_dob`, `invalid_academic_year`, ISO date string parsing in `PUT /api/profile/answers` (`backend/app/api/results.py`), and non-restrictive `certificate_number` sanity validation in `backend/app/api/documents.py`.
- **Personalized scheme-wise document checklist:** `COMPLETE`
  - Expanded `levelHint` in `frontend/src/features/documents/checklist.ts` (`income_certificate`, `caste_certificate`, `caste_validity_certificate`, `non_creamy_layer_certificate`, `domicile_certificate`, `cap_allotment_letter`, `admission_letter`, `fee_receipt`, `bonafide_certificate`, `marksheet`, `gap_certificate`) and added `All pages / combined PDF` badge (`MULTI_PAGE_DOC_TYPES`) in `DocumentChecklist.tsx`.
- **Three genuinely useful new features (non-duplicate):** `COMPLETE`
  1. **Live Student Journey Progress Stepper (`StudentNav.tsx`):** Shows live completion badges across Profile, Documents, Results, and Assistant.
  2. **Interactive SGPA/CGPA & Percentage Reference Guide (`GradeScaleHelper.tsx`):** Collapsible informational guide inside `ProfilePage.tsx` Education section (never auto-saves or overrides rule values).
  3. **Pre-Upload Certificate Financial-Year & Validity Checker (`CertificateValidityHelper.tsx`):** Computes the current Indian Financial Year (`1 Apr – 31 Mar`) and surfaces actionable warnings on `StudentDocumentsPage.tsx` before upload/application.
- **5-Persona automated & browser verification:** `COMPLETE`
  - Added `test_five_personas_tailored_questions` in `backend/tests/test_profile_personalised.py` and validation/checklist tests in `frontend/src/test/profile.test.ts`.
  - Verified all 5 personas (`pre_matric` Class 5, `ssc` Class 10, `hsc` Class 12, `ug` Engineering, `pg`), inline validation, live badges, `GradeScaleHelper`, `CertificateValidityHelper`, and `DocumentChecklist` in live browser (`http://localhost:5173`).
- **Pending real-world extraction limitations (unchanged, pending validation):** `PARTIAL`
  - Rotated-photo extraction, genuine tahsil/university certificate samples, Hindi real-sample coverage, and full 60-file evaluation remain pending real-world sample collection.
- Not committed (as instructed).

---

## Roadmap: Conversational Voice-to-Application Auto-Fill (Planned Future Feature)

### 1. Architecture Assessment (What Exists vs. What Is Needed)
- **Existing reusable modules:**
  - **Assistant & RAG (`backend/app/api/assistant.py`, `app/agent/orchestrator.py`, `app/agent/context.py`, `frontend/src/pages/StudentAssistantPage.tsx`):** Stateless `POST /api/assistant/chat` answering questions from the student's results and GR passages with citations and guardrails. Currently text-only and single-turn (no voice input/STT, no multi-turn slot-filling state, and does not write to `ProfileAnswer`).
  - **Profile & Validation (`app/profile/onboarding.py`, `app/profile/validation.py`, `PUT /api/profile/answers`):** Level-aware field visibility (`SHOW_FOR_LEVEL`, `SHOW_IF`), `REQUIRED_IF`, range/logic validation, and `ProfileAnswer` persistence (LOW trust, never overriding confirmed document values).
  - **Document Extraction & Consistency (`app/documents/extract.py`, `app/consistency/checker.py`, `app/consistency/service.py`):** Gemini-assisted extraction with mandatory student confirmation (`confirmed = True`) and cross-document conflict detection (`user_report`).
  - **Application Preparation (`backend/app/applications/service.py`, `backend/app/api/applications.py`, `frontend/src/pages/ApplyPage.tsx`):** Scheme-specific prefilled sections (`FIELD_SECTION`, `APP_ONLY_SPECS`), `application_records.draft_data` (`0012_application_draft.py`), source attribution, missing-field listing, student approval, `.txt` summary export, and official portal hand-off.
  - **Multilingual UI (`frontend/src/i18n/{en,mr,hi}.json`):** English, Marathi, and Hindi UI support.
- **Missing components required for Voice-to-Application Auto-Fill:**
  1. **Voice Input / Speech-to-Text (`en` / `mr` / `hi`)** on frontend (Web Speech API / audio capture) with transcript review before sending.
  2. **Stateful Conversational Intake & Slot-Filling Session** (`conversation_sessions` / draft intake state) that asks missing profile + scheme-specific questions progressively and requires explicit student confirmation before writing to `ProfileAnswer`.
  3. **Three-Way Reconciliation View** comparing (a) conversational answers, (b) confirmed profile answers, and (c) confirmed document-extracted fields — surfacing conflicts/gaps without silently overwriting document values.
  4. **Reusable Scheme-Specific Form Mapping Registry** (`scheme_form_mappings` YAML/JSON per scheme or portal group) mapping ClearElig canonical fields + document attachments to the target portal's exact form sections, field labels, and upload slots.

### 2. Official Form Structure & Integration Verification (Required Before Implementation)
- **MahaDBT (`mahadbt.maharashtra.gov.in`) & National Scholarship Portal (`scholarships.gov.in`):**
  - **No public write/submission API:** Neither portal exposes an authorized third-party API to create, auto-fill, or submit student applications.
  - **Authenticated & protected:** Both portals require Aadhaar/OTR login, OTP verification, and CAPTCHA checks.
  - **Required safe boundary (`applications/service.py`):** ClearElig must **never** automate external portal login/submission, bypass CAPTCHA/OTP, or claim an external portal was auto-filled or submitted. Instead, once official form field mappings for each supported scheme are verified against the live portal/guidelines, ClearElig should generate a **scheme-specific prefilled draft** + **guided field-by-field transfer view** (copy-ready values, exact portal section/label mapping, source badges, and missing/unverified flags) and hand off to the official portal for student-completed submission.
- **Status:** `NOT DONE` (documented in roadmap; implementation gated on verifying official portal form schemas per supported scheme).

---

## Phase 2A: Official Scheme Application Form Research — Batch 1 (2026-12-07)
- Created [FORM_MAPPING_PHASE2A.md](docs/research/FORM_MAPPING_PHASE2A.md) covering 4 representative published schemes across all education levels and both portals (69 published schemes verified in `local.db`):
  1. School: `in_nsp_pwd_pre_matric` (NSP, DEPwD) — **Partially verified**
  2. 11th/12th: `mh_school_open_merit_junior` (MahaDBT, School Education) — **Partially verified**
  3. UG: `mh_dte_shahu_fee_ebc` (MahaDBT, DTE) — **Partially verified**
  4. PG: `mh_dhe_eklavya` (MahaDBT, DHE) — **Partially verified**
- **Integration finding:** Neither MahaDBT nor NSP offers a public write/auto-fill/submission API (both enforce Aadhaar/OTR, OTP, and CAPTCHA). Only a **prefilled draft + guided manual transfer** is feasible and permitted.
- **Mapping finding:** Core academic/eligibility/document fields already map to `field_registry.yaml` and `APP_ONLY_SPECS`; small portal-only transfer gaps (`taluka`, `pincode`, `parent_occupation`, `udid_number`, `udise_code`) were identified for future `APP_ONLY_SPECS`, while full Aadhaar and bank account numbers should remain manual student entries on the official portal.
- **Next batch recommended:** `mh_sjsa_goi_post_matric_sc`, `mh_obc_post_matric`, `in_nsp_csss`, `mh_dte_panjabrao_hostel`. Not implemented yet; nothing committed.

## Phase 2A: Official Scheme Application Form Research — Batch 2 (2026-12-07)
- Extended [FORM_MAPPING_PHASE2A.md](docs/research/FORM_MAPPING_PHASE2A.md) with 4 additional schemes:
  1. `mh_sjsa_goi_post_matric_sc` (MahaDBT SJSA) — **Partially verified**
  2. `mh_obc_post_matric` (MahaDBT OBC Welfare) — **Partially verified**
  3. `in_nsp_csss` (NSP Ministry of Education, guideline PDF verified) — **Partially verified**
  4. `mh_dte_panjabrao_hostel` (MahaDBT DTE) — **Partially verified**
- **Distinction enforced:** Explicitly separated scheme-page/guideline-verified requirements from general MahaDBT/NSP base-profile fields and login-protected (`MahaDBT 2.0` / `NSP OTR`) screens.
- **New conditional/portal-only gaps identified:** `hsc_roll_number` (`in_nsp_csss`), `father_deceased` (`mh_obc_post_matric`), `non_creamy_layer_certificate` guidance (`mh_obc_post_matric`), `parent_registered_labour`, `parent_marginal_landholder`, and `hostel_accommodation_type` (`mh_dte_panjabrao_hostel`), plus conditional `caste_validity_certificate` prompt when `is_professional_course = true`.
- **Portal reuse confirmed:** `mahadbt_base_profile` + DTE/SJSA/OBC overrides and `nsp_otr_base` + scheme overrides cover all 8 researched schemes cleanly.
- **Next batch recommended (Batch 3):** `mh_tdd_goi_post_matric_st`, `mh_vjnt_post_matric`, `mh_dhe_shahu_fee_ebc`, `in_nsp_merit_cum_means_minority`. Research/docs only; nothing committed.

## Phase 2A: Official Scheme Application Form Research — Batch 3 (2026-12-07)
- Extended [FORM_MAPPING_PHASE2A.md](docs/research/FORM_MAPPING_PHASE2A.md) with Batch 3 (`mh_tdd_goi_post_matric_st`, `mh_vjnt_post_matric`, `mh_dhe_shahu_fee_ebc`, `in_nsp_merit_cum_means_minority`). All 4 are **Partially verified** (official scheme pages, GR PDFs `6.pdf`/`29.pdf`/`24.pdf`, and MOMA/NSP guidelines verified on `2026-12-07`; live authenticated forms remain behind MahaDBT 2.0 / NSP OTR login).
- Noted that `in_nsp_merit_cum_means_minority` is not currently among ClearElig's 69 published schemes (ClearElig currently publishes MahaDBT minority schemes such as `mh_minority_professional_dte` and `mh_minority_dhe_part2`).
- Confirmed portal-base reuse (`mahadbt_base_profile` / `nsp_otr_base`), identified `previous_mahadbt_application_id` (DHE renewal) and `institution_verification_form` (NSP MCM) gaps, and documented conditional Caste Validity, NCL advisory (VJNT), and DHE CAP allotment logic.
- **Next batch recommended (Batch 4):** `mh_minority_professional_dte`, `mh_dhe_panjabrao_hostel`, `mh_sjsa_freeship_sc`, `mh_tdd_freeship_st`. Research/docs only; nothing committed.

---

## Conversational Voice/Text-to-Application Auto-Fill (2026-12-07)

### What was reused
- **Profile & Validation:** `profile_form`, `stale_answers` (`app/profile/onboarding.py`), `check_answers` (`app/profile/validation.py`), `load_registry()` (`app/rules/registry.py`), `ProfileAnswer`.
- **Document Extraction & Consistency:** `user_report()` (`app/consistency/service.py`), `complete_profile()` (`app/results/service.py`), `Document` / `ExtractedField` confirmation lock (`confirmed = True`).
- **Application Preparation:** `workspace()`, `save_draft()`, `FIELD_SECTION`, `APP_ONLY_SPECS` (`app/applications/service.py`), `ApplyPage.tsx`, and `.txt` export / official portal hand-off workflow.

### What was implemented
- **Backend Intake & Reconciliation (`backend/app/intake/service.py`, `backend/app/api/intake.py`, registered in `backend/app/main.py`):**
  - `GET /api/intake/next`: Computes only unanswered relevant profile + scheme-specific questions, surfaces `unconfirmed_documents` (never auto-saving AI values), and surfaces cross-document `conflicts`.
  - `POST /api/intake/parse`: Parses English, Marathi, and Hindi voice/text answers (Indian units like lakhs/thousands, percentages, booleans, enums, dates, free text), validates candidates, and flags `conflicts_with_document` if a spoken/typed value disagrees with a confirmed document.
  - `POST /api/intake/confirm`: Requires explicit student confirmation; validates via `check_answers`, skips locked document values, persists to `ProfileAnswer` (pruning `stale_answers`), syncs scheme fields to `ApplicationRecord.draft_data` via `save_draft()`, and logs `intake.confirm` in `audit_log`.
- **Frontend Voice/Text Intake (`frontend/src/features/intake/api.ts`, `useSpeechInput.ts`, `ConversationalIntakePanel.tsx`):**
  - Web Speech API (`en-IN`, `mr-IN`, `hi-IN`) with graceful text fallback, editable transcript, candidate review/edit form, conflict alerts, and direct confirmation.
  - Mounted via collapsible toggles on `StudentAssistantPage.tsx` (`/student/assistant`) and `ApplyPage.tsx` (`/student/apply/:schemeId`), with full `en` / `mr` / `hi` translations.
- **Database changes:** None (reuses existing `profile_answers`, `documents`, `extracted_fields`, `application_records.draft_data`, and `audit_log`; `local.db` preserved).
- **Tests:** Added `backend/tests/test_intake.py` and `frontend/src/test/intake.test.tsx`. Nothing committed.

---

## Complete Authentication, Scholarship Coverage & Role-Wise Audit (2026-12-07)
- Created [COMPLETE_SYSTEM_AUDIT_2026-12-07.md](docs/audits/COMPLETE_SYSTEM_AUDIT_2026-12-07.md).
- **Workstream 1 (Coverage Audit):** Verified `79` `Scheme` rows (`77` published = `69` real [`50` MahaDBT + `19` NSP] + `8` synthetic; `2` unpublished `needs_review`; `0` duplicates; `0` MH schemes outside MahaDBT; `9` researched-not-encoded in `scheme_inventory.yaml`).
- **Workstream 2 (Registration & Approval):**
  - Added Alembic migration `0014_institution_registration.py` (`status`, `address`, `contact_email`, `contact_phone`, `registration_number`, `review_note` on `institutions`, applied non-destructively to `local.db`).
  - Added `extra="forbid"` + `account_type` (`student` | `citizen`) on `RegisterRequest`, `POST /api/auth/register-institute` (creates `pending` institution), `GET /api/institute/status` + `403` enforcement in `my_institution()`, `POST /api/admin/institutions/{id}/review`, and frontend UI in `RegisterPage.tsx`, `InstitutePage.tsx`, and `CollegesPanel.tsx`.
  - Added `backend/tests/test_registration_roles.py`.
- **Workstream 3 (5-Role Live UI & Security Audit):** Verified Student, Pending/Approved Institute, Operator, Reviewer, and Admin login, dashboards, main workflows, and cross-role route/API blocks on `http://localhost:5173`.
- **Final suites:** Backend `ruff`, `mypy` (138 files), `pytest` (**1021 passed, 3 skipped**); Frontend `tsc`, `eslint`, `vitest` (**69 passed**). Nothing committed.

---

## Student Experience Simplification (2026-12-09)
- Report: [STUDENT_EXPERIENCE_SIMPLIFICATION.md](audits/STUDENT_EXPERIENCE_SIMPLIFICATION.md).
- New relevance filter (`app/profile/relevance.py`) limits questions, documents and the default assistant answer to schemes for the student's level. Engine verdicts are unchanged.
- Profile:
  - Education is asked first.
  - Gate questions (`passed_hsc`, `has_disability`).
  - Implied `passed_ssc`.
  - No counters.
- Documents:
  - 0/0 fixed.
  - Scheme-sourced rows only, with a purpose line and folded details.
- Intake:
  - Duplicate speech fixed.
  - Tap chips.
  - mr/hi yes/no words and synonyms.
- Assistant: at most 3 items per answer; prompt `assistant.v2.md`.
- Suites:
  - Backend: 1031 passed, 3 skipped; ruff and mypy clean.
  - Frontend: vitest 74 passed; tsc and eslint clean.
  - e2e: 6 passed.
- Nothing committed.

---

## Phase J0: Safety baseline (2026-12-09)

Scope: J0 only (SPEC_VOICE_ASSISTANT.md §8). No feature code. Nothing committed, pushed, reset or deleted.

### 1. Database backup
- Copy: `C:\Users\hp\Desktop\EDI_PROJECT_MY_backups\local.db.20261209-095003`. It is outside the repo, so it can never be committed.
- Made with SQLite's online backup API. No server was running at the time.
- Checks:
  - `PRAGMA integrity_check` = `ok`.
  - Size 2,764,800 bytes, the same as `backend/data/local.db`.
  - Row counts match in all 27 tables (users 239, schemes 79, documents 1061, profile_answers 144, application_records 4).

### 2. Test baseline (mock mode)
`backend/.env` sets `DOC_AI_PROVIDER=gemini`, a real `GEMINI_API_KEY` and `NOTIFIER=smtp`. Every run therefore overrode them with environment variables: `DOC_AI_PROVIDER=local GEMINI_API_KEY= LLM_PROVIDER=mock NOTIFIER=console`. `.env` was not edited.

For Playwright, the API ran on port 8000 through the new `api-mock` entry in `.claude/launch.json`, which sets the same overrides.
- The documents uploaded in the run were read with `"reader": "local"`.
- The newest Gemini-read document in the database is from 2026-12-07.
- No real Gemini call was made.

| Check | Result | Audit | Difference |
|---|---|---|---|
| Backend pytest | 1031 passed, 3 skipped | 1031 passed | none. The 3 skips are the opt-in real-Gemini tests (`RUN_REAL_GEMINI=1`) |
| ruff check / ruff format --check | clean (184 files) | clean | none |
| mypy app | clean (139 files) | clean | none |
| tsc --noEmit / eslint src e2e --max-warnings=0 | clean | clean | none |
| vitest | 74 passed (15 files) | 74 | none |
| Playwright | 6 passed | 6 | none |
| Reference personas (`test_real_schemes.py::test_reference_personas`) | 196 passed (143 personas, 196 expectations) | 196/196 | none |

No failures, so there is nothing to list for J1.

Environment notes:
- Without `NOTIFIER=console`, the `NOTIFIER=smtp` value in `backend/.env` makes 5 `test_institutions` tests error.
- `config.py` defaults to `gemini-3.5-flash-lite`, but the J0 prompt says "Gemini 3.5 Flash". This is left unchanged and noted for J1.

### 3. Uncommitted work: 330 files (95 modified, 235 new, 0 deleted)
Compiled-Python folders (`__pycache__`), `.env`, `local.db` and `local.db.bak*` are git-ignored and do not appear.

Flags:
- **`=` (root, 0 bytes, untracked):** accidental. Never commit it. It is waiting for the owner's decision on removal.
- **Secrets: none found.** I scanned every changed text file for key, token and password patterns. `.env.example` has only empty placeholders (`GEMINI_API_KEY=`, `SMTP_PASSWORD=`).
- **Aadhaar-like numbers:** only the synthetic `2345 6789 0123`, used in masking tests (`test_agent.py`, `test_documents.py`, `test_institutions.py`, `test_gemini.py`).
- **Generated binaries:** `backend/eval/docs_gemini/` holds 70 files, about 7 MB of jpg, png, pdf and html. They are synthetic (`"synthetic": true`) and regenerable with `scripts/generate_gemini_samples.py` + `frontend/scripts/render_samples.mjs`. They follow the same pattern as the already-tracked `backend/eval/docs_synthetic/` (46 jpg). The largest file is 283 KB. The owner decides whether to commit them.
- **`docs/eval_results/gemini_real_docs.json`:** results of the real-Gemini run on synthetic files (`"synthetic_only": true`). There is no real document data in it.
- **Line endings:** git warns that CRLF will become LF in about 35 files when they are staged. This only normalises line endings, not content.
- **`.claude/launch.json`:** local dev-server entries (`api-mock`, `api-dev`, `web-dev`) were added in this session.

### 4. Proposed commit plan (awaiting owner approval; branch `journey-v2`)
Each message ends with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.

| # | Files | Count | Message |
|---|---|---|---|
| 1 | `.gitignore`, `.env.example`, `CLAUDE.md`, `.claude/launch.json` | 4 | `Config: ignore DB backups, document Gemini/SMTP settings, amend rule 8, add dev launch entries` |
| 2 | `backend/alembic/**`, `backend/app/**`, `backend/tests/**` | 81 | `Backend: applications, intake, monitoring, Gemini doc reader, profile relevance, institution registration (migrations 0009-0014) with tests` |
| 3 | `backend/data/**` (69 `real_schemes/*.json`, `gr_review.yaml`, `real_scheme_cases.yaml`, `scheme_inventory.yaml`) | 72 | `Data: 69 real MahaDBT/NSP schemes with GR quotes, reference personas and inventory` |
| 4 | `backend/eval/docs_gemini/**` | 70 | `Eval: synthetic certificate samples for the Gemini document test` (optional; skip it if the owner prefers to regenerate the files) |
| 5 | `frontend/**` (`src` 71, `e2e` 2, `public` 2, `scripts` 4, `tailwind.config.js`) | 80 | `Frontend: student journey UI (profile, documents, intake, applications), i18n, stale service-worker cleanup` |
| 6 | `scripts/**` | 9 | `Scripts: real-scheme build/load, research reports, Gemini eval helpers, local.ps1 updates` |
| 7 | `docs/**` | 13 | `Docs: journey v2 spec, handover, audits, research reports, PROGRESS (incl. J0)` |
| — | `=` | 1 | not committed |

Total: 4 + 81 + 72 + 70 + 80 + 9 + 13 = 329 files, plus `=` = 330.

Note: commits 2 and 3 depend on each other, because backend tests load the real scheme data. Only the final state, after all of them, is tested. Each commit on its own is not guaranteed to pass.

### Acceptance criteria
- [x] The backup exists, opens (integrity ok) and its path is recorded.
- [x] Test counts are recorded and all match the audit numbers.
- [x] The commit plan covers all 330 files. No secrets found. `=` is excluded, and the generated samples are flagged.
- [x] Branch `journey-v2` exists, with the uncommitted work carried over unchanged.
- [x] Nothing was committed, pushed, reset or deleted.

**Stopped for owner review.** J1 has not been started.

---

## Phase J1: Correctness and trust gates (2026-12-09)

Scope: J1 only (SPEC_VOICE_ASSISTANT.md §5 and §8). The rule engine, the Gemini model (`gemini-3.5-flash-lite`) and the extraction logic are unchanged. Nothing committed.

### Gemini model (owner clarification)
- The owner confirmed the document-extraction model is **`gemini-3.5-flash-lite`**.
- Uncommitted edits left from a discarded session (switching to `gemini-3.5-flash`, timeout 120 s) were reverted to the committed state.
- `SPEC_VOICE_ASSISTANT.md` decision 6, §5.7 and the J1 row now say Flash-Lite.
- New guard test `test_default_model_is_gemini_3_5_flash_lite`.

### 1. Honest rules-review label
- `Verification` (`rules/dsl.py`) has optional `reviewed_by` and `reviewed_on`.
- The owner signs off in **`backend/data/scheme_signoff.yaml`**. `scripts/build_real_schemes.py` (`apply_signoffs`) writes the sign-off into the scheme JSON (`human_reviewed=true`). The file is empty today, so every scheme says "not yet reviewed".
- The label "Rules reviewed by <name> on <date>" or **"Rules not yet reviewed by a person"** appears on:
  - every result (`StudentResults.rules_review`, `SchemeCard`),
  - the scheme detail page (it replaces the old "sign-off pending" line),
  - the PDF report, one line per scheme,
  - the upload-pack README.
- It is translated (en/mr/hi). A name without a date is not a sign-off.
- `real_catalogue.comparable` ignores the new fields while they are empty, so they did not create new versions of the 69 stored schemes.

### 2. Automated scheme audit
- Code:
  - `app/schemes/audit.py` (read-only),
  - `scripts/audit_schemes.py`, which writes **`docs/audits/SCHEME_AUDIT.md`**,
  - `GET /api/admin/scheme-audit` (super admin),
  - the admin tab **Scheme audit** (`AuditPanel.tsx`), which filters schemes by finding.
- Checks:
  - rule without a quote,
  - a quote citing an unlisted source,
  - `TODO_VERIFY` placeholders,
  - quote not found in the source text,
  - no `course_level` rule,
  - GR review level, lifecycle, portal-vs-GR conflicts, open issues and manual checks,
  - sign-off status,
  - MahaDBT 2.0 not compared.
- Results over **69 schemes**:

| Finding | Schemes |
|---|---|
| Rule without a quote / unknown source / TODO_VERIFY | **0** |
| No education-level rule | 19 (was 23) |
| GR partly checked / unavailable | 20 / 5 |
| Due for review / closed cohort | 10 / 1 |
| Portal and GR disagree (GR applied) | 21 |
| Open issues recorded | 66 |
| Conditions needing a manual check | 68 |
| Not yet reviewed by a person | 69 |
| MahaDBT 2.0 not compared | 50 |

- **Limitation:** "quote not found in the source" cannot be checked yet. The repo stores only each source's SHA-256, not its text, so the audit reports "source text not stored" for all 69. To turn the check on, save the official PDFs as `backend/data/sources/<doc_id>.pdf` (git-ignored). The audit then compares every quote, allowing for spacing, case and an English gloss in brackets.

### 3. Education-level rules (from recorded quotes only)
- A level rule is added only where a quote **already recorded for that scheme** states the level. The new rule copies that rule's document, page and quote exactly (`LEVEL_RULES` in `scripts/build_real_schemes.py`). Nothing comes from scheme titles or the catalogue.

| Scheme | Rule | Quote reused |
|---|---|---|
| `mh_minority_professional_mcaer` | `course_level in [ug, pg]` | "admitted for Professional and Technical course (Graduation / Post Graduation Degree)" |
| `mh_sjsa_freeship_sc` | `course_level not_in [pre_matric, ssc]` | "Student should be passes SSC/equivalent Matric." |
| `mh_sjsa_goi_post_matric_sc` | same | same |
| `mh_tdd_goi_post_matric_st` | same | "Minimum 10th Pass" |

- The 19 schemes left unchanged:
  - **The level appears only in the scheme title ("Post Matric")**, with no recorded quote: `in_nsp_labour_post_matric`, `mh_disability_post_matric`.
  - **No level stated in any recorded quote:** `mh_tdd_freeship_st`, `in_nsp_st_topclass`, `in_nsp_yasasvi_college`, `mh_dhe_ex_servicemen_concession`.
    - **Highest risk:** `mh_tdd_freeship_st` has only income and category rules, so the engine can say Eligible to an ST school student. Today only the relevance filter hides it.
  - **Course lists or "professional course" only**, with no level stated: `mh_dhe_panjabrao_hostel`, `mh_dhe_shahu_fee_ebc`, `mh_doa_panjabrao_hostel`, `mh_doa_shahu_fee_ebc`, `mh_obc_girls_fee_professional`, `mh_obc_girls_post_matric_professional`, `mh_sjsa_maintenance_professional_sc`, `mh_tdd_vocational_fee_st`, `mh_tdd_vocational_maintenance_st`, `mh_vjnt_sbc_maintenance_professional`, `mh_minority_professional_dmer`.
    - Most of these already require `is_professional_course` or CAP admission, which a school student does not have.
  - **Recorded quotes conflict:** `mh_mafsu_panjabrao_hostel`, `mh_mafsu_shahu_fee_ebc`. The portal page says "Graduation / Post Graduation Degree", but the GR course list includes diplomas.
- **Owner action:** for the first two groups, read the source and add a quote in `gr_review.yaml` (or tell me the page and quote). I will then add the rule the same way.
- **Local DB:** `scripts/load_real_schemes.py` published the 4 changed schemes as **new versions**. The old versions are kept, and the other 65 were unchanged. Backup taken first: `C:\Users\hp\Desktop\EDI_PROJECT_MY_backups\local.db.20261209-103828-pre-j1`.

### 4. Gemini data-use gates (`app/llm/gemini_gate.py`)
- One gate for the existing document reading, reused by J2 text understanding. Gemini is called only when **all** checks pass:
  1. the server is configured (`DOC_AI_PROVIDER=gemini` and a key);
  2. **`GEMINI_TIER`** (new): `off` (default) | `free_demo` (only `@demo.test` / `@example.test` accounts) | `paid`;
  3. an active `ai_cloud` consent on the **current text, v2**;
  4. a **confirmed date of birth showing 18 or older**, from a confirmed document or the student's own answer. Unknown age is never assumed.
- When a check fails, the local reader is used. `extract_info.ai_skipped` records the reason, and the audit log gets a `gemini.skipped` row with the reason only (no personal data).
- `pipeline.py` only swapped its old two-line check for the gate. The now-duplicate `ai_consented` was removed. The model and the extraction code are unchanged.
- `/api/doc-ai` now returns `allowed` and `reason`. The consent card explains why AI reading stays off: switched off, demo accounts only, add your date of birth, or under 18.
- **Behaviour change:** with the default `GEMINI_TIER=off`, nobody's documents go to Gemini, even though `backend/.env` sets `DOC_AI_PROVIDER=gemini`. For a viva demo with synthetic accounts, set `GEMINI_TIER=free_demo`. Use `paid` only after billing is enabled (§11 item 2, still open).

### 5. Consent text v2 (en/mr/hi)
- It now states:
  - what is sent: the image and the text read from it, Aadhaar numbers hidden, Aadhaar card images never sent;
  - the recipient: Google Gemini;
  - **18 or older only**;
  - paid tier only, where Google does not use the data to improve its products;
  - the student confirms every value, and AI never decides eligibility;
  - withdrawing means server-only reading.
- `ai_cloud` is stored as `text_version=v2`. Earlier v1 consents show as not given and are asked again. The other purposes keep v1.

### How to run / demo
- `backend\.venv\Scripts\python.exe scripts\audit_schemes.py` regenerates `docs/audits/SCHEME_AUDIT.md`.
- Admin: log in as `admin@demo.test`, then **Administration → Scheme audit**.
- Student: **Eligibility results** shows "Rules not yet reviewed by a person" on every scheme.
- Sign off a scheme:
  1. Add an entry to `backend/data/scheme_signoff.yaml`.
  2. Run `scripts/build_real_schemes.py`, then `scripts/load_real_schemes.py` (from `backend/`).

### Test results (mock mode: `DOC_AI_PROVIDER=local GEMINI_API_KEY= LLM_PROVIDER=mock NOTIFIER=console`)

| Check | Result | J0 | Why it changed |
|---|---|---|---|
| Backend pytest | **1053 passed**, 3 skipped | 1031 | +12 `test_scheme_audit.py`, +9 gate tests, +1 model guard |
| ruff / ruff format / mypy | clean (141 files) | clean | |
| tsc / eslint | clean | clean | |
| vitest | **78 passed** (16 files) | 74 | +4 `trust.test.tsx`. One assertion in `schemes.test.tsx` was updated: the "sign-off pending" line is replaced by the review label |
| Playwright (API on 8000 via `api-mock`) | **6 passed** | 6 | |
| Reference personas | **196/196** (143 personas) | 196/196 | unchanged: no persona expectation was affected by the 4 level rules |

Existing Gemini tests now set `GEMINI_TIER=paid` and an adult date of birth (the new gates). The opt-in real-API journey uses `free_demo`.

### Acceptance criteria
- [x] **Audit over all 69 schemes, listing every finding:** see the table above and `SCHEME_AUDIT.md`.
- [x] **Every scheme shows its review status:** on results, the detail page, the PDF report and the upload pack.
- [x] **Reference personas still pass:** 196/196, unchanged.
- [x] **No rule value without a quote:** the audit finds 0 rules without a quote and 0 unknown sources. The 4 new level rules reuse exact recorded quotes.
- [x] **Gemini is never called when a gate fails:** tested for tier off, demo-only, no consent, outdated consent, unknown age and under 18.

### Known gaps / owner decisions
1. **Paid tier (§11 item 2):** still open. Until billing is enabled, keep `GEMINI_TIER=off`, or `free_demo` for synthetic demos.
2. **Quote-in-source check** needs the source PDFs stored locally (see 2).
3. **19 schemes without a level rule** (see 3). `mh_tdd_freeship_st` is the most important to check.
4. **Minors and DPDP (§5.8):** the 18+ gate keeps minors' data away from Gemini. Guardian consent for the rest of the app is not built. Confirm with the project guide.
5. **Gemini API terms:** re-read the current terms before real students use Gemini (§5.7).
6. **Consent text** describes the paid tier. Under `free_demo` only synthetic demo accounts are allowed, so no real student sees the text in that mode.

---

## Phase J2: Conversational front door, Steps 1 to 3 (2026-12-09)

Scope: J2 only (SPEC_VOICE_ASSISTANT.md §2 Steps 1 to 3, §8). The owner asked to implement without a plan review ("I trust you"); this entry is the review point. The rule engine, the Gemini model (`gemini-3.5-flash-lite`) and the document extraction are unchanged. Nothing committed.

**Status: complete except real-phone speech (J6).** The owner accepted this on 2026-12-09.
- Every J2 acceptance criterion is PASS with a test.
- Real speech recognition on a phone (Marathi and Hindi especially) cannot be automated and moves to the J6 field test.
- History of this review:
  - the first verification reported a FAIL for irrelevant questions; it was a measurement error, now corrected and tested;
  - closing the testable gaps found a Vidyaniketan level conflict; the owner decided the GR wins, and it is fixed and guarded.

### What the student sees now
- **New landing page:** a brand-new student (no answers, no documents) lands on **"Tell us about yourself"** (`/student/about`). It has:
  - a text box and a **Speak** button (browser speech, en/mr/hi);
  - **"I would rather fill a form"**, which opens the existing profile form. Both paths save the same answers.
- **Chips:** "I am a girl, third year BTech, SC, my father is a farmer, family income 2 lakh" becomes chips: *Gender: Female · Course level: Undergraduate · B.Tech · Engineering · Year 3 · SC · ₹2,00,000*.
  - The student taps a chip to edit it, or × to remove it, then confirms. **Nothing is saved before Confirm.**
  - The page says which reader understood the text: "on our server" or "with Google Gemini".
  - Words that no rule uses are shown as "noted, not used" and never saved. Example: "farmer"; no registry field covers parent occupation.
- **Questions:** then one missing question at a time, with tap options, voice or text, and **"I don't know / later"**.
  - Skipping a question shows which document will answer it ("will come from your Income certificate").
  - Skips are remembered on the device; profile questions only.
  - Each question shows how many still-possible schemes use it.
- **Plain summary:** Eligible / Eligible, one thing to check yourself / Need more information / Not eligible.
  - It shows the top three possible schemes, each with its reason (the missing answers, or the failed rule with its GR quote).
  - "See all" opens the results page. The disclaimer is shown.
- **Ask a question:** a tab on the same page, with the existing tools-only assistant and citations. The old `/student/assistant` route still works.
- **Navigation:** **1. About you → 2. Your schemes → 3. Your documents → 4. Your applications**, plus an always-visible **Ask a question** link. All routes and pages are kept.

### How it works (backend)
| Module | What it does |
|---|---|
| `app/intake/understand.py` (new) | Deterministic, offline free-form parser for en/mr/hi (Devanagari digits too).<br>Degrees (B.Tech, B.Sc., FY/SY/TY BCom, diploma…) give level, stream and degree name. It also reads:<br>• school class (class 7, इयत्ता ७, 12th = HSC year 2) and course year (third year, तिसरे वर्ष, तीसरा साल);<br>• gender, category, minority, income (lakh / thousand / rupees; monthly × 12 is shown as such);<br>• stated age, date of birth, disability (and its %), hostel, domicile, ex-serviceman / freedom-fighter parent, CAP.<br>It never guesses:<br>• "passed 12th" is not the current level;<br>• two current levels, or an income with no unit, are reported as **unclear** and asked;<br>• "b.sc" is never read as category SC, "handicap" never as CAP, "post matric" never as SSC, "4th year" never as class 4. |
| `app/intake/plausibility.py` (new) | Rules in code, never the LLM:<br>• **age vs course and year**: lenient minimum ages, about 2 years below usual, e.g. UG year 1 = 16, year 3 = 18;<br>• several levels;<br>• income without a unit;<br>• impossible or future dates.<br>Any clarification blocks the **whole sentence**. |
| `app/profile/validation.py` | The same age/course check runs on every save of course or date of birth, including the **form fallback** (`PUT /api/profile/answers`) and `/api/intake/confirm`, which also gets the `stated_age`. So "13 years old, third-year BTech" can never be saved on any path. |
| `app/intake/ai_understand.py` + prompt `intake_understand.v1.md` (new) | Gemini understanding behind the J1 gate (`gemini_gate`):<br>• only for free-form text (a one-question answer is never sent);<br>• only the text is sent, never audio; Aadhaar is masked; the text is wrapped as untrusted data;<br>• strict JSON, **registry fields only** (19 allowed); every value is converted to the registry type and checked; anything else is dropped;<br>• any failure falls back to the offline parser (`ai_reason=ai_failed`).<br>In mock mode the fake Gemini answers with the deterministic result, so everything runs offline. |
| `app/intake/service.py` | Wiring:<br>• `parse_utterance` adds `mode`, `ai_reason`, `clarifications`, `notes`, `stated_age` and `dont_know` ("I don't know", "माहित नाही", "पता नहीं", "later");<br>• `intake_plan` ranks equal-priority questions by **schemes still possible** (not NOT_ELIGIBLE) that use the field, returns `skipped` questions with `from_documents` (from the registry's `provided_by`), and accepts `?skip=`. |
| `app/intake/summary.py` (new) + `GET /api/intake/summary` | The plain summary. It only regroups `student_results` (relevant schemes only) and decides nothing. |
| `app/llm/gemini_gate.py` | `ai_cloud` consent text **v3**. It now also says that typed or spoken text is sent (never audio), as §5.7 requires. v2 consents are asked again. |

### Test results (mock mode; re-run for verification on 2026-12-09)
Mock mode everywhere: `DOC_AI_PROVIDER=local GEMINI_API_KEY= LLM_PROVIDER=mock NOTIFIER=console`. No real Gemini call: the 3 skipped tests are the opt-in real-API tests.

| Check | J2 result | J1 | J0 baseline |
|---|---|---|---|
| Backend pytest | **1081 passed, 0 failed, 3 skipped** (4 min 40 s) | 1053 / 0 / 3 | 1031 / 0 / 3 |
| ruff check / ruff format | 0 errors / 192 files formatted | clean | clean |
| mypy | 0 issues (145 files) | clean | clean |
| tsc / eslint | 0 errors / 0 errors, 0 warnings | clean | clean |
| vitest | **85 passed, 0 failed** (17 files) | 78 | 74 |
| Playwright | **6 passed, 0 failed** | 6 | 6 |
| Reference personas (engine) | **196/196** | 196/196 | 196/196 |

Where the new tests came from:
- Backend +28:
  - `test_conversation.py`, +27 (24 in the first pass, plus 3 that close the gaps);
  - `test_real_schemes.py`, +1 (the levels guard).
- vitest +7: `aboutYou.test.tsx`.
- Updated on purpose:
  - `test_gemini.py`: the consent-version constant, now v3;
  - `documents.test.tsx`: marks "About you" as seen, and uses the new consent title;
  - `student-flow.spec.ts`: starts at the front door and uses the new nav labels.

Persona walk: all 143 reference personas go through the conversation. They cover every published real scheme.
- **Questions:** 4,431 in total; 8 / 31.0 / 37 per persona (min / average / max).
- **Repeated questions:** 0.
- **Irrelevant questions:** 0.
- **Academic-detail questions: 1,099** (institution, branch, semester…). No eligibility rule uses them; they are asked by design to fill the form and the document checklist (`ACADEMIC_DETAILS`). The owner chose not to change this for J2.
- **Engine comparison:** every scheme shown to each persona is compared with the engine on the full profile, not only the expected ones. **3,189 comparisons, 0 mismatches.**
- **Not compared:** 23 of the 196 reference expectations, because those schemes are hidden from that student as "for another education level".

The counts above, except the academic-detail and question-count figures, are now asserted by `test_every_persona_through_the_conversation_matches_the_engine`. Earlier they came from a scratch script.

#### Irrelevant questions: the FAIL, corrected
- **What I first reported:** 51 irrelevant `course_stream` questions.
- **The mistake:** my script judged each question against the persona's *finished* profile. Its question was: "does any scheme relevant to the full profile use the stream?" For all 51, the stream answer is exactly what sets the stream-specific schemes aside:
  - with the stream unknown, 1 to 9 schemes that need it are still possible for that student, among them DMER medical schemes, ICAR agriculture and DHE maths-physics merit;
  - answering "engineering" or "pharmacy" removes them.
  Without the question, the student would be told those schemes "need more information". So the question was needed.
- **Correct definition (now a test, `_is_needed`):** a question is irrelevant if, with **every other answer already known** and only that one missing, no still-relevant scheme uses the field. Relevance only shrinks as more is known, so this is the strictest fair test.
- **Result:** 0 irrelevant in 143 personas. The check is not vacuous: in a spot check of 40 personas, it rejects 449 of 1,680 field and persona pairs. For example, an SC engineering student is never asked their date of birth or district, because no scheme still possible for them uses either.
- **What changed:** no product code (a trial reorder of the questions changed nothing and was reverted). Only the test was added.

#### Gaps closed in the second pass (all in `test_conversation.py`)
1. **Text gate, the two remaining reasons.** `test_gemini_is_never_called_for_text_on_the_other_gate_reasons` covers:
   - `not_demo_account`: free tier, with a non-demo `example.com` address;
   - `consent_outdated`: an `ai_cloud` consent on text v2.
   For both, the mode is deterministic, the reason is reported, and the fake Gemini is never created. All six gate reasons are now tested for text as well as documents.
2. **The 23 hidden-scheme expectations.** The persona test now checks every expectation for a scheme the student is not shown: hiding must never hide a scheme whose rules the student passes. Result: 22 of 23 are schemes the engine itself fails (wrong category, girls only, other level).
   **1 is a real conflict, pinned in the test as a known data issue:**
   - persona `vidyaniketan_msc` (an MSc student) passes `mh_dhe_vidyaniketan`'s rules;
   - the rule `course_level in [hsc, ug, pg]` quotes GR 02.09.1986 ("further degree / post-graduate education");
   - the scheme's catalogue `education_levels` is `[hsc, ug]`, from the MahaDBT page;
   - so relevance hides it as "for another level", and the student is never asked the scheme's questions (Vidyaniketan SSC, SSC %).
   **Fixed (owner decision: the GR wins over the portal page):**
   - **Where:** the JSON is generated, so the fix is in `scripts/build_real_schemes.py`. When a GR correction in `backend/data/gr_review.yaml` replaces a `course_level` rule, the catalogue's `education_levels` now follow it.
   - **Source:** the GR quote ("further degree / post-graduate education", GR 02.09.1986, PDF 19 p. 6) was already recorded there. No value was invented.
   - **Effect:** the build re-ran offline and changed exactly one file, adding `"pg"` to `mh_dhe_vidyaniketan.json`; the other 68 schemes are byte-identical.
   - **Tests:**
     - the persona test now asserts 22 hidden expectations and **0 hidden-but-passing**;
     - new guard `test_real_schemes.py::test_catalogue_levels_cover_the_levels_each_rule_allows`: for all 69 schemes, the catalogue levels cover every level the scheme's own rules allow. It fails on the old JSON and passes on the new one; it was the only scheme affected.
   - **Evidence for PG:** the rule's source is GR 02.09.1986 (एससीएच-1084/15374/(74/85)/विशि-4), MahaDBT PDF 19 (`https://mahadbt.maharashtra.gov.in/PDF/19.pdf`, sha256 `b872f6f2…`), page 6, para 1. Recorded quote: "शासकीय विद्यानिकेतनातून माध्यमिक शालांत परीक्षा उत्तीर्ण होणाऱ्या विद्यार्थ्यांना पुढील पदवी/पदव्युत्तर शिक्षणासाठी शिष्यवृत्ती देण्याची योजना", meaning a scholarship for further degree / **post-graduate** education.
     - It was recorded in the J0 GR review (commit `6f43fd0`, `backend/data/gr_review.yaml`) and has been in the rule since then. This change only made the catalogue levels agree with it.
     - The PDF itself is not stored in the repo, and the portal must not be fetched, so the quote was not re-read against the PDF in J2.
     - The scheme is still `gr_partial`, with human sign-off pending (`docs/research/GR_REVIEW.md`). The reviewer should tick it against p. 6.
   - **Local demo DB (owner approved, 2026-12-09):**
     - backed up to `EDI_PROJECT_MY_backups/local.db.20261209-pre-vidyaniketan-pg`;
     - `scripts/load_real_schemes.py` was run from `backend/`: 1 published (`mh_dhe_vidyaniketan` v2: hsc, ug, pg), 68 unchanged; v1 is archived, so history is kept.
     - The DB has 77 published scheme versions: the 69 real schemes plus the 8 synthetic schemes from the earlier demo seed, one published version each. Students never see the synthetic ones (`INCLUDE_SYNTHETIC_SCHEMES` is unset, default `False`).
3. **The 100 synthetic eval profiles** (`backend/eval/profiles.jsonl`, 8 synthetic schemes, 800 pairs). `test_every_synthetic_eval_profile_through_the_conversation_matches_the_engine` publishes only the synthetic schemes and walks each profile through the conversation, using the profile's own `as_of` date.
   - Every one of the 800 pairs is accounted for:
     - **431 shown: conversation = engine, 0 mismatches**;
     - **369 hidden: all fail the rules**.
   - **No repeated questions.**
   - **20 profiles hold answers the app refuses as impossible.** They were generated before the J1 level rules and the J2 age check:
     - 100.5 % marks, the "limit + 0.5" boundary case;
     - diploma in year 4;
     - HSC with an engineering stream;
     - PhD year 4 at age 21.
     The test asserts that saving them is refused, naming exactly those fields, with nothing saved. It then continues without them.
   - The engine-vs-oracle accuracy on these profiles (`test_evaluations.py`) is unchanged at 100 %. It runs the engine directly and does not go through the app's validation.

### Acceptance criteria (SPEC_VOICE_ASSISTANT.md §8, J2)
| Criterion | Result | Evidence |
|---|---|---|
| "13-year-old, third-year BTech" is caught and nothing saved | **PASS** | `test_thirteen_year_old_third_year_btech_is_caught_and_nothing_saved`:<br>• parse gives `age_course_mismatch` (13 vs 18) and every chip is blocked;<br>• confirm with `stated_age` gives 422;<br>• a 13-year-old date of birth followed by UG year 3 gives 422;<br>• the form fallback `PUT /api/profile/answers` gives 422;<br>• the saved answers are checked empty each time.<br>vitest: confirm is disabled. Also seen in the browser. |
| 0 repeated questions (persona set) | **PASS** | `test_every_persona_through_the_conversation_matches_the_engine` asserts no repeat for each of the 143 personas. |
| 0 irrelevant questions (persona set) | **PASS** | The same test asserts 0 irrelevant questions for all 143 personas (`_is_needed`). The first report of 51 was a measurement error (see above). Academic details are excluded by design; the owner decided this. |
| Spoken and typed paths save the same answers | **PASS at text level; real speech NOT TESTED** (cannot be automated; J6 field test) | `test_typed_and_spoken_text_give_the_same_candidates`: 3 sentence pairs (en/mr/hi), typed vs speech-style text, same candidates. Browser speech recognition cannot run in tests; a real-phone test is still needed. |
| For every published scheme's personas, the conversation path equals the engine on the full profile | **PASS** | Reference personas (they cover all 69 real schemes):<br>• shown schemes: every one compared with the engine, **0 mismatches**;<br>• hidden expectations: **22, all failing the rules; 0 hidden but passing**. The Vidyaniketan level conflict was fixed (the GR wins) and is guarded for all schemes.<br>Synthetic eval profiles: 431 shown pairs = engine; 369 hidden, all failing the rules. |
| The old profile form still works as the fallback | **PASS** | "I would rather fill a form" links to `/student/profile`. Profile backend tests, vitest `profile.test.ts` and the Playwright "Guided profile" step pass. The new age check also runs there. |
| Everything passes in mock mode, no real Gemini call | **PASS** | All suites above were run without a key. Gemini paths use `MockProvider`. The real-API tests are skipped. |

**J2 status: complete except real-phone speech (J6).** Every criterion is PASS with a test. Real speech on a phone cannot be automated; the owner accepted moving it to the J6 field test.

### Gemini safety evidence
- **Gemini is never called when a gate fails:**
  - documents: `test_gemini.py::test_gemini_is_never_called_when_a_gate_fails` covers tier off (the default "no paid-tier flag"), no consent, unknown age and under 18. The fake Gemini is never created, the local reader is used, and the audit records `gemini.skipped`;
  - documents, other cases: `test_free_demo_tier_allows_only_synthetic_demo_accounts` and `test_old_consent_text_no_longer_counts`;
  - text: `test_conversation.py::test_gemini_is_never_called_for_text_when_a_gate_fails` covers the same four reasons;
  - **NOT TESTED for text:** `not_demo_account` and `consent_outdated` (it is the same `gemini_gate` function as for documents, but the text path has no test of its own for these two).
- **Document extraction unchanged:**
  - J2 changes nothing under `backend/app/documents/`, the provider, the config or the document prompts (`git diff HEAD` is empty for them);
  - J1 (`e170173` vs `bbab6c3`) changed only the gate: `ai_reader.py` lost `ai_consented`; `pipeline._read` calls `gemini_gate` and records why it was skipped; `config.py` gained `gemini_tier`;
  - the model is still `gemini-3.5-flash-lite`, and the extraction logic is unchanged.
- **No eligibility decision uses Gemini output:**
  - `rules/engine.py`, `results/service.py` and `profile/relevance.py` import nothing from `llm`, `intake` or `documents`;
  - the engine's profile is built only from confirmed documents (`consistency/checker.py`: "only student-confirmed values") and confirmed answers;
  - Gemini text output is only candidates; they are saved only by the student's confirm, after validation and the plausibility checks.

### Decisions I made (please confirm or change)
1. **Consent text v3** (spec §5.7, item 1, requires it).
   - Any consent on an older text (v1 or v2) no longer counts:
     - `/api/consents` shows `ai_cloud` as not given;
     - the consent card asks again;
     - until the student agrees to v3, documents are read on the server only and text is understood by the offline parser.
   - Nothing else changes for them.
   - In `local.db` no one has a v2 consent. The 9 users with `ai_cloud` rows all have v1, which already stopped counting in J1. Five of them are active "granted", including one `@gmail.com` and one `@vit.edu` account; these will be asked again.
   - This is intended (my decision; the owner should confirm it).
2. **Any clarification blocks the whole sentence**, not just the clashing values (spec: "saves nothing until it is clear"). The student fixes the sentence or answers the asked question.
3. **Minimum ages** are my lenient sanity bounds, not official values (documented in `plausibility.py`):
   - HSC 15, ITI 14, diploma 15, UG 16, PG 20, PhD 21, plus one year per later year;
   - school: class + 3.
   They never affect eligibility. Older students are never questioned.
4. **Parent occupation** ("farmer", "labourer") is recognised but not saved: no registry field or rule uses it. If a scheme needs it later, it must be added to the registry with a quote first.
5. **"I don't know" skips** are stored in the browser's localStorage. No DB change or migration.
6. **The redirect to the front door** happens only for a brand-new student, once per browser session. A returning student keeps landing on documents. The `/student` URL and role tests are unchanged.

### Known gaps
- Voice was tested with text only; the browser speech API cannot be driven in tests. A real-phone check of Marathi and Hindi recognition is still needed (§7). It belongs in the J6 field test.
- The conversation tests (143 personas, then 100 synthetic profiles) take about 3.5 minutes. The whole backend suite takes about 5 to 6.5 minutes (J1: about 3).
- Gemini understanding has not been tried against the real API. It needs the paid-tier decision (§11 item 2) and `GEMINI_TIER`. A real-API check is a manual, opt-in step.
- The deterministic parser covers the common phrasings in the spec and the persona set, not every way a student might say something. Unrecognised text is shown as "could not understand", and the student answers the questions instead.

---

## Phase J3: Documents and re-check, Steps 4 to 6 (2026-12-09)

Scope: J3 only (SPEC_VOICE_ASSISTANT.md §2 Steps 4 to 6, §3, §8). The rule engine, the Gemini model and the document extraction are unchanged. Nothing committed.

### What the student sees now
- **Documents, most useful first, a few at a time.** The checklist is ordered by how many schemes the student *may still get* need each document (relevant and not "not eligible").
  - It starts with **"Start with these"**: the top 2 documents to upload, with the note "You can see your results without any document."
  - The rest are behind **"Show N more documents"**.
  - Each row has one line saying why: "Needed by 3 schemes you may still get".
  - Uploaded documents that need the student's action (a problem, or confirming values) stay at the top. Done documents come after.
- **Never a document for a scheme the student cannot get.**
  - By default only still-possible schemes are counted.
  - If the student ticks "Also show schemes I do not qualify for", documents needed only by those schemes are labelled **"Not needed: only for schemes you do not qualify for"**. They are listed last and never counted as required or in the progress bar.
- **"What changed" after confirming a document.** The card shows:
  - which schemes moved (e.g. "Scheme A: Information missing → Not eligible");
  - which documents the schemes the student can still get still need ("2 schemes you may still get need your Caste certificate");
  - how many questions are still open;
  - a link to the results.
  If nothing moved it says "No result changed yet."
- **Section 3 wording everywhere.**
  - A value's status is one of: **You told us** / **From your document** / **Signature checked** / **To confirm**. Before J3 the decision trace showed raw words like "ocr" or "pdf_text", and trust labels said "verified QR".
  - Every result card and the PDF report now say what the result is **based on**: "Based on: your confirmed documents and what you told us", or "…what you told us (no confirmed document used yet)". This sits next to J1's "Rules reviewed / not yet reviewed".
  - "Eligible (manual verification required)" became **"Eligible, one thing to check yourself"** (spec Step 3).
  - "Verified benefit" became **"Benefit … (amounts from the GR)"**.
  - The assistant says "your confirmed documents" instead of "your verified documents" (en/mr/hi).

### How it works
| Module | What it does |
|---|---|
| `backend/app/results/changes.py` (new) | `take_snapshot` runs the same profile and engine as the results page. `what_changed(before, after)` compares two runs and decides nothing.<br>`POST /api/documents/{id}/confirm` takes a snapshot before and after setting `confirmed`, and returns `what_changed` in its response; other document answers carry `null`. |
| `backend/app/results/basis.py` (new) | `value_status(method)` maps every `SourceMethod` to the section 3 status; an unknown method becomes "candidate". `based_on(result)` gives "documents", "typed" or "none". Used by the PDF report. |
| `frontend/src/features/results/valueStatus.ts` (new) | The same mapping for the UI. Used by the decision trace and the "Based on" line on each result card. |
| `frontend/src/features/documents/checklist.ts` | Each row has `stillPossibleFor` and `onlyNotEligible`. `checklistGroup` sorts rows: action needed, then to upload (by still-possible count), then done, then not needed. `NEXT_COUNT = 2`. |
| `DocumentChecklist.tsx`, `WhatChangedNote.tsx` (new), `DocumentCard.tsx` | The screens. |
| i18n en/mr/hi | Reworded labels, plus new keys `valueStatus.*`, `results.basedOn.*`, `checklist.*`, `whatChanged.*`. |

### Test results (mock mode)
| Check | J3 | J2 |
|---|---|---|
| Backend pytest | **1089 passed, 0 failed, 3 skipped** (6 min 40 s) | 1081 / 0 / 3 |
| Reference personas (engine) | **196/196** | 196/196 |
| ruff / ruff format / mypy | clean (147 files) | clean |
| tsc / eslint | 0 errors / 0 errors, 0 warnings | clean |
| vitest | **100 passed** (18 files) | 85 |
| Playwright | **6 passed** | 6 |

New tests:
- `backend/tests/test_documents_journey.py`, 8 tests:
  - results with zero documents (the student has none, results and disclaimer are shown, and the summary counts every shown scheme);
  - "What changed": each move equals the engine's own before and after, no move is missed, "still needs" names only still-possible schemes, and confirming twice changes nothing;
  - the no-move case says so and counts open questions;
  - only the confirm answer carries `what_changed`;
  - **all 143 reference personas: every document the results request belongs to a relevant, not-not-eligible scheme**;
  - every `SourceMethod` has a section 3 status;
  - the PDF report has a "Based on" line for every scheme and none of the old wording;
  - the assistant texts (en/mr/hi) never say "verified documents".
- `frontend/src/test/documentsJourney.test.tsx`, 15 tests:
  - the checklist never lists a document needed only by not-eligible schemes, ranks by still-possible count, marks "not needed" rows, and treats not-relevant schemes as not possible;
  - the value-status mapping and "Based on";
  - **an i18n audit for en/mr/hi**: no string says "verified" (verif / पडताळ / सत्यापि) unless it is on an explicit allow-list (disclaimers, and statements about scheme rules, amounts, offices or sources); every value-status label exists and never says "verified";
  - the checklist screen (2 at a time, "Show 3 more documents", progress counts only still-possible schemes);
  - the "What changed" note.
- Updated on purpose: `consistency.test.tsx` now expects the new label, "Signature checked (DigiLocker or Secure QR)".

Browser check (demo student, mock API, nothing confirmed or saved):
- **Checklist:** "Start with these" shows 2 documents to upload, the domicile certificate ("Needed by 15 schemes you may still get") and the family declaration (10), then the 5 ready documents; the other 11 are behind "Show 11 more documents".
- **Results:** all 52 cards show "Based on". The only "verified" words left on the page are the disclaimer and "(not verified by us)" about which office to visit.

### Acceptance criteria (SPEC_VOICE_ASSISTANT.md §8, J3)
| Criterion | Result | Evidence |
|---|---|---|
| No document is requested for a scheme the student cannot qualify for | **PASS** | Backend: `test_no_document_is_requested_for_a_scheme_the_student_cannot_get`, over all 143 personas, more than 100 document requests, each for a relevant scheme that is not "not eligible".<br>Frontend: `buildChecklist` tests. Even with "Also show schemes I do not qualify for" ticked, such documents are labelled "Not needed" and never counted as required. |
| Results visible with zero documents | **PASS** | `test_results_are_visible_with_zero_documents`: a student with no document gets results, the disclaimer and the plain summary. The checklist says "You can see your results without any document." |
| Every status label follows section 3 | **PASS** | One mapping per side (`basis.py`, `valueStatus.ts`), tested against every `SourceMethod`.<br>The i18n audit test fails on any new "verified" wording for a student value, in any of the three languages.<br>The report and assistant wording are tested too. |

**J3 status: complete**, waiting for the owner's review.

### Decisions I made (please confirm or change)
1. **"Verified" stays only for scheme data.** Rules "not verified from an official source", "amount not verified", window or office "not verified" and the admin screens are about the scheme's sources, not the student's values. Section 3 governs values. Each such key is on the test's allow-list, so a new use has to be added there on purpose.
2. **"Benefit you may get (amounts from the GR)"** replaces "Verified benefit". It is the same number; only the label changed.
3. **2 documents at a time** (`NEXT_COUNT`), as the spec says ("the top one or two first"). Documents already uploaded that need action are always shown.
4. **"What changed" lives on the document card** right after Confirm, rather than as a page-wide banner. It disappears when the page reloads; the results page has the full picture.
5. **Confirming now runs the engine twice** (before and after) on the server. On the 69 real schemes this is fast enough that the tests take no visibly longer.

### Known gaps
- "What changed" was not clicked in the browser, so the demo account's data is unchanged. It is covered by 4 backend tests and 2 vitest tests.
- The left sidebar menu still shows the older labels ("My documents", "My profile"…), and the results page still says "Step 2 of 3". Only the step navigation was renamed in J2. A wording tidy-up for J4 or J6.
- While formatting one file I ran `npx prettier`. It is not a project dependency, so npx downloaded it from the npm registry. I reverted its whole-file reformat and reapplied only my edits; nothing from it remains.

## Phase J4: Application preparation, Step 7 (2026-12-09)

Scope: SPEC_VOICE_ASSISTANT.md §2 Step 7, §2A and §8 (J4). Owner decisions taken for this phase (2026-12-09):
- the hand-filled correct forms are filled in by the owner, not by me;
- the MahaDBT and NSP base-map fields stay `unknown` until the owner records them from the live forms.

### What the student sees now
- On each scheme's application page, a new step, **"Your application sheet"**. Every field of that scheme's application form is listed with:
  - the student's value;
  - where it came from ("You told us", "From your document (Income certificate)", "Signature checked");
  - a **Copy** button, which copies the value as it should be typed (for example "Female", "No").
- The fields are in three groups:
  - **"Fields named on the scheme's official page"**: fields the scheme's official page or guideline asks for, each with what that page says.
  - **"You enter this on the portal"**: fields whose place on the live form we have never seen. They are never filled for the student.
  - **"Only you enter these (we never store them)"**: full Aadhaar number, bank account number, password/OTP/CAPTCHA, declarations and signature, and NSP face authentication. These are names only, with no value and no copy button. Mobile number and IFSC code are listed here too, marked "We do not collect this".
- Downloads:
  - **Application sheet (PDF)** in English and in Marathi;
  - **Application pack (ZIP)**: both PDFs, the scheme's confirmed documents resized and clearly named, and a plain-text version.
- Missing scheme-specific fields (for example the Class 12 board roll number for PM-USP CSSS) are asked in the same conversation ("Fill with the assistant" on the application page).

### How it works
- `backend/app/applications/form_maps.yaml` (data) and `form_maps.py` (code): **layered form maps**.
  - A scheme's form is built from three layers:
    - its portal's base map (`mahadbt_base_profile` or `nsp_otr_base`);
    - its researched additions (11 schemes, from `docs/research/FORM_MAPPING_PHASE2A.md`);
    - any field its eligibility rules check that is not already there.
  - So all 69 published schemes have a form without 69 hand-written maps.
  - Each field has `verification`:
    - `official_source` needs a `source_url` and a `basis`; the model refuses it otherwise;
    - `owner_confirmed_on_portal` is unused so far;
    - `unknown` is the default.
  - A `sensitive` field may not have a value source.
- `applications/service.py`:
  - The draft is built only from confirmed values:
    - the profile (documents the student confirmed, answers they gave);
    - what they typed on the application page;
    - their account name and email.
  - A value whose status would be `candidate` is dropped.
  - New application-only fields: taluka, PIN code, parent's occupation, UDID number, disability type, UDISE code, Class 12 roll number, father deceased, registered labourer, marginal landholder, hostel type, previous MahaDBT application ID, father's name. Each is validated (PIN 6 digits, UDISE 11 digits, choices, yes/no).
  - Any text that looks like a full Aadhaar number is refused (`sensitive_value`) in every text field.
- `applications/sheet.py`:
  - the PDF sheet reuses the PDF report renderer (PyMuPDF; Devanagari through its built-in Noto font);
  - the pack reuses the upload-pack image compression.
  - Labels come from `form_labels.json`, a copy of the frontend i18n written by `scripts/sync_form_labels.py`. A test fails if the copy is stale.
- API:
  - `GET /api/applications/{scheme}/sheet.pdf?lang=en|mr`
  - `GET /api/applications/{scheme}/pack.zip`
  - Both are audited (`application.sheet`, `application.pack`).
- Frontend: `features/applications/ApplicationSheet.tsx`, `sheetText.ts`, and i18n in en/mr/hi (`formKeys.*`, `apply.sheet.*`, new fields and sections).
- **Hand-filled correct forms:**
  - `scripts/make_hand_fill_sheets.py` wrote one blank sheet per researched scheme to `backend/tests/hand_filled/`. Each sheet holds a synthetic persona's facts, every form field with an empty expected value, and the fields that must never have a value.
  - The owner fills them in by hand. `test_the_draft_matches_the_hand_filled_correct_form` then compares them field by field.
  - The script never overwrites a sheet that has `filled_by` set.

### Test results (mock mode)
| Check | J4 | J3 |
|---|---|---|
| Backend pytest | **1110 passed, 0 failed, 14 skipped** (10 min) | 1089 / 0 / 3 |
| Reference personas (engine) | **196/196** | 196/196 |
| ruff / ruff format / mypy | clean (149 files) | clean |
| tsc / eslint | 0 errors / 0 errors, 0 warnings | clean |
| vitest | **106 passed** (19 files) | 100 |
| Playwright | **6 passed** | 6 |

Skips:
- 11 are the hand-filled form comparisons, which are NOT TESTED until the owner fills the sheets.
- 3 are the real-Gemini tests, as before.

New tests:
- `backend/tests/test_application_draft.py`, 21 tests plus 11 hand-fill comparisons:
  - every map field has a known value source;
  - the base maps are all `unknown` and list the sensitive fields;
  - an `official_source` without a URL and basis is refused (49 fields carry one);
  - all 69 schemes have a layered form that covers every rule field;
  - **every published scheme reaches a draft, both PDF sheets and the ZIP pack** (69 of 69: the first reference persona for whom the scheme is still possible, plus one synthetic female diploma student for AICTE Pragati Diploma, which no reference persona reaches);
  - draft values are only "typed" or "derived" for students with no documents;
  - the Marathi sheet is in Marathi and embeds a Devanagari font;
  - a document value enters the draft only after Confirm;
  - sensitive fields are refused (Aadhaar number, bank account, OTP, password, declaration);
  - a full Aadhaar number typed into any text field is refused and never stored;
  - application-only fields are validated;
  - the conversation asks the CSSS roll number and the OTR ID, and never a sensitive, uncollected or account field;
  - backend labels match the frontend;
  - every form field has an English and a Marathi label.
- `frontend/src/test/applicationSheet.test.tsx`, 6 tests:
  - the three groups;
  - copy (the value as it should be typed);
  - sensitive fields have no value and no button;
  - the download URLs;
  - Marathi;
  - all sheet labels exist in en/mr/hi.

Browser check (demo student, mock API, read only, nothing saved or downloaded): on "Post Matric Scholarship to OBC Students", the sheet shows:
- "Form built from: MahaDBT applicant profile, researched fields for this scheme, this scheme's eligibility rules";
- under official-page fields: Category "SEBC" (From your document (Caste certificate)) and income 240000 (From your document (Income certificate)), each with what the official page says;
- under "You enter this on the portal": the applicant's name ("You told us") and date of birth (From your document (Aadhaar card));
- the sensitive list, names only.

The Marathi PDF was checked by eye on a rendered page; the conjuncts are correct.

### Acceptance criteria (SPEC_VOICE_ASSISTANT.md §8, J4)
| Criterion | Result | Evidence |
|---|---|---|
| Every published scheme reaches a draft and a PDF pack on the synthetic personas | **PASS** | `test_every_published_scheme_reaches_a_draft_and_a_pdf_pack`: 69/69, through the real API.<br>Smoke run: all 143 personas × every still-possible scheme = 1,156 drafts, each built only from confirmed values. |
| No field is marked verified without a source | **PASS** | The `FormField` model refuses it; a test covers both levels; all 49 `official_source` fields have an https source and a basis. |
| Fields outside a verified map are listed under "You enter this on the portal" | **PASS** | `on_portal` is true for every `unknown` field; tested in the sheet HTML order and on screen. |
| For the researched schemes the draft matches a hand-filled correct form | **NOT TESTED** | 11 blank sheets are in `backend/tests/hand_filled/` (the 12th researched scheme, NSP minority MCM, is not published). The comparison test is ready and skips until you fill them in. |
| Sensitive fields never stored | **PASS** | They are not in any accepted field list (save refused); the Aadhaar-like value guard covers every text field; the DB is checked after the attempts; sensitive fields never appear in a draft section. |

**J4 status: complete except the hand-filled comparison**, which waits for the owner. Waiting for review.

### Decisions I made (please confirm or change)
1. **What counts as `official_source`:**
   - Only rows the research labels "Verified (Scheme Page)" or "Verified (Guideline PDF)" (batches 2 and 3), with that page as the source and the row's text as the basis.
   - Batch 1 rows (schemes 1 to 4) have no per-row basis in the research, so they stay `unknown`.
   - An official page asking for something does not prove the live form's field name; that is what `owner_confirmed_on_portal` (J5) is for.
2. **Mobile number and IFSC code are not collected.** They are listed for the student to enter, like the sensitive fields but marked "We do not collect this". No pattern is enforced for the NSP OTR ID: the research's "14 digits" is not from an official quote.
3. **The applicant's name comes from the account** ("You told us"), not from the Aadhaar card. The name is not a registry field, so documents do not feed it today.
4. **The pack contains only confirmed documents** of the scheme's document types. The older results-page upload pack (all ready documents) is unchanged.
5. **PDF sheets in English and Marathi only**, as the spec says. Hindi is on screen only.

### Known gaps
- The hand-filled comparison (above) waits for the owner.
- The demo student's sheet shows income as "240000". The copy value is the raw number, which is what a portal form expects, but there is no Indian grouping on screen.
- Draft values from the application page that are also registry fields still sync to the profile (behaviour from before J4).
- The Playwright suite does not yet open the sheet; it is covered by vitest and the backend API tests.

## Phase J5: Review gate and autofill, Step 8 (2026-12-09)

Scope: SPEC_VOICE_ASSISTANT.md §2 Step 8, §6 and §8 (J5, the optional cut-line phase).

Owner decision (2026-12-09):
- each portal page has its own recording;
- the local MOCK portal is recorded by us, because we built it;
- real MahaDBT and NSP pages have no recording, so the assistant fills nothing there until the owner records fields from their own account.

### What the student sees now
- **Stricter review gate.** "Approve my details" stays closed until:
  - nothing in the documents or answers disagrees;
  - every document this scheme needs that was read has been confirmed;
  - every required field of the form is filled;
  - the student ticks "I have checked every field above and it is correct".

  These come on top of the earlier blockers: missing answers, document problems, the application window. Any later change to the draft, an answer or a document makes the approval stale, and the student must approve again.
- **"Autofill assistant (optional)" step.**
  - Locked until the details are approved; it says plainly that for now it works only on the MOCK portal.
  - After approval: "Get a one-time code" (8 characters, valid for 5 minutes, works once), the three steps to follow, and links to the mock pages.
- **Browser extension** (`extension/`, Manifest V3, loaded unpacked in Chrome or Edge):
  - The student types the code and presses **Check this page**, then sees a **dry run**: what it will fill and what it will skip, with reasons.
  - **Fill** fills those fields, highlights them in green, lists what was skipped, and **stops**. **Undo** restores the previous values.
- **MOCK portal** (`http://localhost:5173/mock-portal/`): a MahaDBT-like applicant profile, an NSP-like One Time Registration, and one page per researched scheme.
  - Each page has a red "MOCK PORTAL" banner and title, and sends nothing anywhere.
  - Each page also carries the fields the assistant must never touch: password, OTP, CAPTCHA, Aadhaar number, bank account, mobile, IFSC, the declaration checkbox, Save, Submit, Final Submit.

### How it works
- `applications/service.py` (review gate):
  - new blockers `conflicts`, `unconfirmed_documents` and `draft_missing`;
  - the approval snapshot now includes every draft value;
  - `fill_ready` = approved and not stale.
- `applications/autofill.py` + `portal_recordings.yaml`:
  - A recording says which field is which on one exact page (host + path).
  - A recording can never contain a sensitive field (the model refuses it).
  - The one-time codes are kept in this server's memory only.
  - `fill_plan` returns only:
    - recorded fields of that page,
    - for the right portal and scheme,
    - after the review gate,
    - with confirmed values (typed, from_document, issuer_signed or derived);
  - every other form field is listed as skipped, with a reason.
- API:
  - `POST /api/applications/{scheme}/fill-code` (student; 409 `review_needed` before the gate);
  - `POST /api/fill` with `{code, url}` (for the extension; the one-time code is the permission; rate-limited like login; code not in the URL);
  - both are audited.
- `extension/fill.js`:
  - The in-page code (dry run, fill, undo). One plain script is used by the extension, vitest and Playwright alike.
  - It refuses again, on its own: password/hidden/file/checkbox/radio inputs, every button, and any field whose id, name or label mentions password, OTP, CAPTCHA, Aadhaar, UID, account number, bank account, IFSC, mobile, phone, declaration, signature, consent or submit.
  - It skips, never guesses: a selector that is missing, a selector that matches twice, or a choice that matches no option or two options.
  - It never clicks and never submits.
- `extension/popup.js`: code → plan for the open tab → dry run → Fill on click → report → Undo. The plan is held in the popup's memory only and dropped after the fill.
  - Permissions: `activeTab`, `scripting`, and only `localhost:5173` and `localhost:8000`.
  - The real portal domains are not in the manifest. They are added only after you confirm them.
- `scripts/build_mock_portal.py` writes:
  - the mock pages;
  - the recording;
  - a JSON copy of the recording for the in-page tests.

  The ids imitate a typical ASP.NET form (`ctl00_...`) rather than our own field names.

### Test results (mock mode)
| Check | J5 | J4 |
|---|---|---|
| Backend pytest | **1135 passed, 0 failed, 14 skipped** (10 min) | 1110 / 0 / 14 |
| Reference personas (engine) | **196/196** | 196/196 |
| ruff / ruff format / mypy | clean (150 files) | clean |
| tsc / eslint | 0 errors / 0 errors, 0 warnings | clean |
| vitest | **125 passed** (21 files) | 106 |
| Playwright | **9 passed** (6 + 3 new) | 6 |

The skips are unchanged: 11 hand-filled comparisons (owner) and 3 real-Gemini tests.

New tests:
- `backend/tests/test_autofill.py`, 25 tests:
  - recordings cover both base maps and all 11 researched schemes, and the mock only;
  - each sensitive field (7) is refused in a recording;
  - every recorded selector is on its mock page exactly once;
  - review gate: draft_missing, the tick, no code before approval, stale after any change;
  - unconfirmed documents of this scheme block approval, other types do not;
  - a code works once, is case-insensitive and expires; a bad code is refused;
  - **for each researched scheme (11)**, the plans for its portal's profile page and its own page contain only recorded fields with confirmed values, and report every other field as skipped; another portal's page, another scheme's page and the real MahaDBT/NSP addresses fill nothing;
  - an unconfirmed document value never reaches a plan.
- `frontend/src/test/autofill.test.ts`, 16 tests:
  - **all 13 mock pages**: the dry run changes nothing, fill sets exactly the planned fields and highlights them, the 11 traps stay untouched and no button is clicked, undo restores everything;
  - every trap is refused even when a plan points at it;
  - a missing, ambiguous or unmatched field is skipped, never guessed.
- `frontend/src/test/autofillStep.test.tsx`, 3 tests: locked before approval and says mock-only; the code after approval; the mock links.
- `frontend/e2e/autofill.spec.ts`, 3 tests: the same fill, undo and traps in a real browser (Edge) on the MahaDBT-like, NSP-like and CSSS mock pages.
- Updated on purpose: `test_applications.py` now answers the required "bank account Aadhaar-seeded" field before approving (stricter gate) and expects the `draft_saved` event; `applications.test.tsx` uses the new tick wording.

Browser check: the mock MahaDBT-like profile page renders with its MOCK banner. The signed-in autofill step was not checked in the browser: restarting the API ended the session, and I did not type the demo password. The step is covered by the vitest tests above.

### Acceptance criteria (SPEC_VOICE_ASSISTANT.md §8, J5)
| Criterion | Result | Evidence |
|---|---|---|
| Exclusion tests pass | **PASS** | Server: a recording may never hold a sensitive field (7 tests); sensitive fields never enter a draft or a plan.<br>Page: every trap is refused by type or word, no button is clicked, checkboxes are never ticked; in jsdom and in a real browser. |
| Fill works on the mock portal for both base maps and each researched scheme | **PASS** | Plans for all 11 researched schemes on their profile page (MahaDBT or NSP) and their own page; fill + undo on all 13 mock pages (vitest) and 3 in Playwright.<br>Two yes/no MahaDBT readiness fields are deliberately refused by the in-page word check (see decisions). |
| It never fills a `candidate` | **PASS** | Plans carry only typed / from_document / issuer_signed / derived values (asserted for every plan); an unconfirmed document value stays out. |
| A real-portal trial only per section 6 | **PASS (none done)** | No real host is recorded or in the extension's permissions; real MahaDBT/NSP addresses return `page_not_recorded`. |

**J5 status: complete on the MOCK portal**, as the spec's cut line allows. A real-portal trial waits for your recordings and the project guide's agreement. Waiting for review.

### Decisions I made (please confirm or change)
1. **The application pack ZIP stays available before approval.**
   - The spec says "autofill and pack export stay disabled" until the review gate. J4 promised the pack "always works", and it only helps the student copy values themselves.
   - Only autofill is gated. Gating the pack too is a one-line change.
2. **"Missing field" in the gate** means the engine's missing answers plus the form's required fields (applicant's name, bank account Aadhaar-seeded). Optional form fields that are still empty are listed as skipped by the fill and marked "Missing" on the sheet; they do not block approval.
3. **The in-page word check is conservative.** It also refuses "Bank account Aadhaar-seeded" and "MahaDBT account / Aadhaar login ready" (yes/no questions whose label mentions Aadhaar or a bank account), and reports them as skipped. A wrongly refused field costs the student one click; a wrongly filled sensitive field is not acceptable.
4. **The code is typed by hand** into the extension (8 characters, no 0/O/1/I), instead of linking the app and the extension. There is no extension ID to configure, and nothing passes automatically between the two.
5. **Codes are held in the server's memory.** They are lost on restart, which is fine for one local server; a shared database table would be needed for several servers.

### Known gaps
- **Engine quirk (found in J5, not changed):**
  - For Rajarshi Shahu (DHE), a Maharashtra student is ELIGIBLE through the "domicile MH" branch, yet "Karnataka border resident" is still listed as missing, and the conversation does not ask it for MH students. Approval waits until the student answers it on the application page.
  - The test answers it explicitly.
  - The engine (rule 1) is untouched; the fix belongs in the engine's missing-field logic, with your approval.
- The packed extension itself is not loaded in automation (msedge does not allow it in Playwright). The page code it injects is tested in a real browser, and the popup is small and untested.
- Changing the stricter approval snapshot makes approvals saved before J5 stale: those students must approve again.
- No real portal fields are recorded yet (spec §11 item 5).

## Phase J6: Field test and evaluation (2026-12-09)

Scope: SPEC_VOICE_ASSISTANT.md §8 (J6) and §9.
- **Engineering part:** the evaluation scripts. Done.
- **Field part:** a user study with 10 to 15 real students. Prepared, **not run**. It needs you, the project guide's agreement, and the students.

### What was built
- **Three new evaluations** in `scripts/evaluate.py` (`make eval`). They are offline: the runner now forces mock providers, even if `backend/.env` turns Gemini on. Each runs on a throwaway in-memory database and never touches `local.db`.
  - `understanding`: section 9 rows 1-2.
    - 66 hand-labelled statements (22 English, 18 Marathi, 16 Hindi, 10 mixed), each typed and as speech recognition returns it.
    - 30 impossible or conflicting statements.
    - Results per language, per field, and every failure.
  - `conversation`: rows 3-4. All 143 reference personas walk the conversation. It counts questions against the profile form for the same student, repeated and irrelevant questions, and whether every result shown equals the engine.
  - `journey_checks`: rows 5-8.
    - the audit, run twice (reproducible?), and the quotes on level rules;
    - documents asked against schemes still possible;
    - drafts for every published scheme;
    - the autofill recordings.
- **Datasets:** `backend/eval/journey/understanding.jsonl` and `impossible.jsonl`. They are SYNTHETIC, and labelled by what the student meant, not by what the parser returns.
- **User study kit** (`docs/user_study/`):
  - `PROTOCOL.md`: adults only, synthetic persona cards instead of real data, 4 timed tasks, voice on the participant's own phone, wording notes.
  - `CONSENT.md` (en/mr/hi) and `SUS.md` (SUS + 3 trust items, en/mr/hi).
  - `PERSONA_CARDS.md` (6 cards). I checked that the scheme each card's task 3 names is possible for that card.
  - `record_sheet.csv`.
  - `scripts/user_study_report.py`: SUS scoring, times, next step, voice by language, problems and wording → `RESULTS.md`.
  - Raw sheets go in `docs/user_study/results/`, which git ignores.
- `docs/EVALUATION.md`: a J6 table (hand-written) plus the generated tables. All evaluations were re-run.

### Results (section 9), written up honestly
| Question | Result | Verdict |
|---|---|---|
| Does it understand students? | Typed 301/312 said fields right (**96.5%**), spoken (simulated) 292/312 (**93.6%**). Per language typed: en 98.2%, mr 93.8%, hi 94.2%, mixed 100%. **0** values saved before confirmation, so wrong *saved* values = 0 | Meets "wrong saved values = 0". Gemini mode **NOT MEASURED** |
| Does it catch impossible input? | **28/30** | **FAIL** against "every time" (see below) |
| Does it ask less? | 0 repeated, 0 irrelevant; fewer questions than the form for 141/143 personas, but only by about 2 (mean 32.1 against 34.1, opening sentence included) | PASS, but the gain is small |
| Is the decision correct? | 3200 scheme results through the conversation, **0** differ from the engine | PASS |
| Is the audit useful? | 399 findings over 69 schemes, identical on a second run; 50 education-level rules, 0 without a quote | PASS |
| Are documents asked sensibly? | 1518 requests over 143 personas, **0** for a scheme the student cannot get | PASS |
| Is the draft right? | 68/69 schemes reach a draft on the reference personas (Pragati diploma needs the dedicated persona in the J4 test); 725 of 1431 fields filled, **0** unconfirmed, **0** verified without a source | PASS; field accuracy against hand-filled forms **NOT MEASURED** (0/11 sheets filled) |
| Is autofill safe? | 13 MOCK pages, 0 real; 0 sensitive fields recorded; 0 outside the scheme's map; in-page exclusion tests (J5) pass | PASS (mock only) |
| Does it help real students? | Not run | **NOT TESTED** |

**Failures found (not fixed: improving the parser against the test set would only tune it to these sentences; decide which to fix):**
- **Wrong values on a chip.** The student sees and can correct them; nothing is saved.
  - "उत्पन्न दरमहा ८ हजार" (8,000 a month) → 8,000 a year. The Marathi "per month" is not recognised.
  - "मी अपंग नाही" and "मैं विकलांग नहीं हूँ" ("I am not disabled") → disabled. A negation after the word is missed.
  - A spoken "एम एससी" (M.Sc) → category SC.
  - "M.A." gives course_stream arts.
- **Missed** (the conversation asks these later):
  - "डेढ़ लाख" (1.5 lakh);
  - "बारावी" / "अकरावी" (12th / 11th in Marathi words) give no course year;
  - "पदविका" (diploma in Marathi) and "agriculture degree" give no level;
  - spoken "b a", "b e", "m a" (degree initials without dots).
- **Impossible input not caught:**
  - "मेरी उम्र 11 साल है, मैं एम.ए. पहले साल में हूँ": the Hindi age and "एम.ए." are not read, so nothing is checked;
  - "9th year of BTech": no year above 5 is read, so no out-of-range check happens.

**Other evaluations, re-run:** all headline numbers are unchanged **except document field accuracy: 98.1% → 94.3%**.
- All of the drop is `institution_type` on bonafide certificates, now never read (0/8).
- It came with commit `2cc406b` (before the journey work), after the last evaluation run, and no test caught it.
- Not fixed: the document-reading code changes only with tests and your approval.

### Test results (mock mode)
| Check | J6 | J5 |
|---|---|---|
| Backend pytest | **1142 passed, 0 failed, 14 skipped** (11 min) | 1135 / 0 / 14 |
| Reference personas | 196/196 | 196/196 |
| ruff / ruff format / mypy | clean (154 files) | clean |
| tsc / eslint | 0 / 0 errors, 0 warnings | clean |
| vitest | 125 passed | 125 |
| Playwright | 9 passed | 9 |

New tests:
- `test_evaluations.py`, 4 tests: floors at the J6 understanding numbers (nothing saved, ≥ 28/30 caught, ≥ 301/312 typed); spoken text keeps decimals; one persona's conversation walk; the audit is reproducible and the recordings are safe.
- `test_user_study_report.py`, 3 tests: standard SUS scoring; the summary and failures on a synthetic sheet; the blank sheet has every column.

### Acceptance criterion (§8, J6)
| Criterion | Result |
|---|---|
| Section 9 results written up honestly, including failures | **PARTLY.** Rows 1 to 8 are measured and written up with their failures. Row 9 (real students) is **NOT TESTED**: the kit is ready. Gemini-mode understanding and the hand-filled comparison are **NOT MEASURED**. |

**J6 status: the engineering part is complete; the field test waits for you.** Waiting for review.

### Decisions I made (please confirm or change)
1. **Study participants use synthetic persona cards, not their own details or documents.** No real Aadhaar, income or document enters the app, and Gemini stays off. It still measures real students' understanding, speed, trust and wording problems. Using their own data would need consent, DPDP handling and your guide's approval.
2. **Adults (18+) only**, unless your guide approves a parental-consent path (§5 item 8).
3. **"Spoken" is simulated** (lower case, no punctuation). Real-phone speech recognition is task 4 of the study.
4. The parser failures above are **reported, not fixed**.
5. The conversation saves only about 2 questions against the form. I report it as it is: its real gains are one question at a time, 0 irrelevant questions, and the plausibility checks, not fewer questions.

### Known gaps
- **The user study has not been run.** Needed from you:
  - the guide's agreement;
  - 10 to 15 students (some Marathi and Hindi speakers);
  - a native speaker to check the Marathi and Hindi kit texts;
  - real Android phones for voice.
- **Gemini-mode understanding is not measured.** It needs real Gemini calls (paid tier, §11 item 2), which `make eval` never makes. Say if you want an opt-in script like `scripts/gemini_doc_eval.py`.
- **"Read aloud" (§7) is not built.** No phase was assigned to it. It is small: browser speech for results and next steps.
- **The axe accessibility scan (§7) is still pending.**
- **The document-reading regression** (`institution_type`) and the parser failures need your decision.
- **The J4 hand-fill sheets are still unfilled.**

### Follow-up after the J6 review (2026-12-09): document-reading regression fixed
With your approval ("Yes, fix it"):
- **Cause.** Commit `2cc406b` loosened the bonafide `institution_type` label so the word "type" became optional. The certificate's "Institution: <college name>" row then matched first, and a college name is not a type, so the field came back empty on every bonafide certificate.
- **Fix** (`backend/app/documents/extract.py`). The label must say "Institution Type" or "Type of Institution" again, as before that commit. The Marathi label "संस्थेचा प्रकार" is kept. The Gemini model and the rest of the extraction are unchanged.
- **Test.** `tests/test_documents.py::test_institution_name_row_is_not_read_as_the_institution_type` covers both rows together, plus the "Type of Institution" and Marathi forms. It failed before the fix and passes after it.
- **Result.** Document field accuracy is back from 94.3% to **98.1%**; `institution_type` is read right on 8/8 samples. All evaluations were re-run, and `EVALUATION.md` is updated.


---

## CSC Operator / Helper Flow Alignment (2026-12-09)

### Step A: Gap table (target flow vs. existing code)
| Flow step | Status | File(s) | Gap |
|---|---|---|---|
| 1. Student consent before anything starts (helper sees data on screen) | Exists | `OperatorPage.tsx`, `api/operator.py`, `operator/service.py` | Wording updated to explicitly state helper sees data on screen and student owns every answer. |
| 2. Student tells situation -> candidate chips | Missing in Operator (Exists in Student) | `TellUsPanel.tsx`, `api/intake.py` | Operator mode lacks conversational/voice intake (`TellUsPanel` + `/api/intake/parse`). |
| 3. Confirm/edit chips; only relevant missing questions | Partly | `OperatorSessionWorkflow.tsx`, `profile/onboarding.py` | Uses `profile_form`; lacks `/api/intake/confirm` chips and single-question ranking. |
| 4. Eligibility results FIRST (before documents) | Exists | `OperatorSessionWorkflow.tsx`, `api/operator.py` | Grouped into Eligible / Need more info / Not eligible before Documents. |
| 5. Documents only for schemes still possible, most useful first, a few at a time | Partly | `checklist.ts`, `DocumentChecklist.tsx`, `OperatorSessionWorkflow.tsx` | Reuses `buildChecklist`; shows full list instead of `NEXT_COUNT` batching. |
| 6. Scan/photo -> extract -> STUDENT reviews & confirms each value | Missing in Operator (Exists in Student) | `DocumentCard.tsx`, `api/documents.py`, `OperatorSessionWorkflow.tsx` | No per-field value confirm/edit UI or conflict panel in Operator mode yet (unconfirmed values never enter results). |
| 7. Re-check eligibility and show "What changed" | Missing in Operator (Exists in Student) | `WhatChangedNote.tsx`, `results/changes.py` | No "What changed" diff banner yet. |
| 8. Prepare application + review gate ("I have checked every field") | Missing in Operator (Exists in Student) | `ApplyPage.tsx`, `api/applications.py` | No application workspace or review gate in Operator mode yet. |
| 9. Print PDF pack and/or autofill; STUDENT does OTP/CAPTCHA/submit | Partly | `api/operator.py`, `AutofillStep.tsx` | Has PDF report (`checklist.pdf`) and print; no upload-pack ZIP or autofill hand-off yet. |
| 10. End of session: screen & local data cleared | Exists | `api/operator.py`, `operator/service.py`, `OperatorSessionWorkflow.tsx` | Backend deletes files & temporary user; frontend clears React Query cache & state on end/timeout. |

### Step B: Small gaps implemented
- **Consent wording** (`en.json`, `mr.json`, `hi.json`): explicitly states the helper sitting beside the student sees their answers/documents on screen and the student owns every answer.
- **Audit log `steps_done`** (`backend/app/api/operator.py`): `DELETE /api/operator/sessions/{id}` accepts allowlisted `steps_done` query params (no personal values) and records them in `audit_log` under `operator.session_end`.
- **Client-side timeout & cache clear** (`OperatorSessionWorkflow.tsx`, `OperatorPage.tsx`, `features/operator/api.ts`): clears React Query cache (`removeQueries`) and resets local state on session expiry or manual end.
- **Student-must-confirm reminder** (`OperatorSessionWorkflow.tsx`): banner on Documents and Summary Report screens reminding that the student—not the helper—must confirm every value and final submission.
- **Clearer Eligible / Need more info / Not eligible grouping** (`OperatorSessionWorkflow.tsx`): 3-bucket summary counts and ordered results before Documents.
- **Verified**: unconfirmed documents (`confirmed=False`) never enter `consistency/checker.py`'s `build_profile`, so unconfirmed extracted values never reach eligibility results or drafts. `jobs.purge_operator_sessions` runs every 600 s in Celery Beat (`jobs/celery_app.py`) and deletes expired sessions' files and temporary user records.

---

## End-to-end test pass and fixes: Student, Institute, CSC, Admin (2026-12-10)

### What was tested
- **Automated suites:** the full backend suite (pytest), the frontend suite (vitest), ruff, ruff format, mypy, tsc and eslint.
- **Live run against a real server** in mock mode, on a scratch SQLite database. It used no API keys and no SMTP, and `backend/.env` was not used. The run had 118 checks across four modules:
  - **Student:** sign-up and sign-in, plus negative cases (bad password, duplicate email, bad token). Also the consent gate, real image uploads through RapidOCR, extraction, confirming values, profile mapping, results with the disclaimer, official https government links, application workspace locks, draft validation (pincode, Aadhaar-like numbers), approve and hand-off gating, the PDF, export, cross-user isolation and delete.
  - **College / institute:** dashboard, CSV preview, sending invites, the invite list, join with a send-code, a wrong code, a bogus token, export and analytics.
  - **CSC operator:** consent, session, upload, confirm, results, checklist PDF, dashboard, and end of session (files and the temporary user are deleted).
  - **Admin:** the retired reviewer is refused, creating an operator, the review queue and detail, publish before approve (refused), the admin pages, GR upload, the bulk GR zip, a corrupt zip, and a MahaDBT URL (refused).
- **Browser UI checks:** the login page, the redirect from `/reviewer` to `/admin/review`, the review task page, the role pickers and the application page.

### Change requested: separate Scheme Reviewer login removed
- Rule review now happens in Admin, at `/admin/review`. Every staff-only API needs `super_admin`.
- `reviewer` stays in the `Role` enum, marked RETIRED, so old database rows still load. A reviewer cannot sign in or use an old token (403 `role_retired`), and refresh gives 401. A new reviewer cannot be created (422). Monitoring alerts go only to super admins. The demo seed no longer creates `reviewer@demo.test`.
- Frontend: the reviewer area, login hint and role option are gone. Old `/reviewer` links redirect to the Admin review queue. A translated `role_retired` error was added (en/mr/hi).

### Bugs found and fixed
1. **Education values mixed between levels** (`consistency/checker.py`). Every marksheet fed the same generic fields, so 10th, 12th, diploma and degree values overwrote each other, and the result depended on upload order. Now:
   - 10th fills `ssc_*` and 12th fills `hsc_*` (`hsc_stream` included).
   - A finished diploma fills `diploma_*`, with the course name and board as printed (for example "MSBTE").
   - A degree percentage fills `graduation_percentage` only when it is a past level.
   - `previous_marks_percentage` and `last_exam_passing_year` always come from the same newest exam, ordered by level, year and semester.
   - Current-course fields (course, year, semester, SGPA/CGPA, university, institute name and type, admission type) prefer the bonafide, admission letter or fee receipt over old marksheets.
   - Past marksheets no longer raise false mismatches. For example, a lateral-entry student's diploma institute no longer clashes with their degree college.
2. **Institute name not read** (`documents/extract.py`). `institution_name` is now read from marksheets, bonafide certificates, admission letters and fee receipts.
3. **Exam level and board not read from marksheet titles.** OCR often joins title words ("SECONDARYSCHOOL") or cuts long titles short. Title patterns now ignore spaces, and "EDUCATION" is optional. MSBTE / technical-education boards are recognised, and so are CBSE and ICSE by their full names (`normalize.py`).
4. **Result status like "PAs S" left raw.** A new `parse_result_status` handles PASS, FAIL and ATKT, plus the Marathi forms.
5. **Numbers refused in application-only fields** (`applications/service.py`). The frontend sends numbers, and the check accepted only strings. Number fields now have ranges, and new 10th/12th fields were added (board, passing year, stream).
6. **Application checklist never knew the course.** `_detailed_checklist` compared a `ProfileValue` object with strings. Found by mypy.
7. **NSP Central Sector (CSSS) map used generic fields.** It now takes the 12th board, year and stream.
8. **AICTE Pragati (diploma) map asked for diploma marks**, but its applicants are diploma students admitted after 10th. The map now asks for 10th percentage, course, year, institute recognition and other scholarships. Its source is the AICTE guideline PDF on scholarships.gov.in. The mock portal page, the hand-fill sheet and a test persona were regenerated or added.
9. **Institute invites refused when no SMTP server was set up** in development and demo mode. Real SMTP is now required only when `APP_ENV=production` (`smtp_required()`).
10. **Application page showed raw keys** for account fields. It now shows "Applicant's name" and "Email".
11. **Baseline failures:** 3 frontend tests ("verified" wording) and 7 backend tests from the last Pragati commit (labels, sheets, counts).

### How to run
- `make test`, `make lint`.
- The new tests are in `backend/tests/test_qualification_mapping.py` (19 tests).
- `.claude/launch.json` has two extra mock-mode configs, `api-e2e` (port 8020, scratch database) and `web-e2e` (port 5190), for the live run.

### Results
- **Backend:** 1163 passed, 15 skipped, 0 failed. One older expectation in `test_institutions.py` was updated to match fix 1: `diploma_course` now holds the course name as printed.
- **Frontend:** 128/128 passed. tsc and eslint are clean.
- **Lint:** ruff, ruff format and mypy are clean (155 files).
- **Live E2E:** 118/118 checks passed.
- **Document field accuracy on real OCR:** 98.1% (206/210), unchanged.

### Known gaps
- Gemini-mode extraction is not measured. It needs paid API calls.
- Most base form-map entries are still marked verification "unknown". The J4 hand-fill sheets are still unfilled, so real portal field matching is not confirmed.
- The Playwright e2e specs were updated but not run, and Docker was not running, so `make up` was not checked.
- Official requirements were checked only where a source is already recorded, such as the AICTE Pragati guideline. No new official values were invented.
