# SPEC.md: Full project specification (v3)

> **AI-Assisted Document-Verified Eligibility Assistant for Government Schemes**
> Final year engineering project. Focus: Maharashtra, student scholarships on MahaDBT 2.0 first. Designed to scale to 1000+ schemes.
> This file is the single source of truth. `CLAUDE.md` holds the working rules. Read both before every phase.

---

## 0. One-paragraph summary

Students lose scholarships not because they are ineligible, but because their **documents** fail at college/department verification: name spelling differs across certificates, the income certificate is from the wrong financial year, the caste validity certificate is missing, and so on. Existing platforms either check eligibility from **typed answers** (myScheme) or check documents **after submission** (MahaDBT). We build a **pre-submission document readiness system**. It reads the student's actual documents (upload, camera, or DigiLocker), builds a verified profile, runs deterministic scheme rules, shows exactly what will fail and how to fix it, and gives colleges and CSC operators a batch dashboard so problems are fixed **before** applications reach the government. Scheme rules are extracted automatically from official GRs with AI, validated in 7 layers, and approved by a human. RAG is used for retrieval, citations and the assistant, never for the decision.

**Pitch:** "myScheme tells you what you might get. We check whether your documents will actually pass, before you apply."

---

## 1. Users and roles (business flow)

| Role | Why they use us | Main screens |
|---|---|---|
| **Student / citizen** | Avoid rejection, know what to fix, know which schemes they qualify for | Wizard, document vault, results, fix-it roadmap, assistant |
| **College scholarship cell** (institute admin) | Colleges must verify MahaDBT applications. Pre-checking all students in bulk cuts their workload and the number of applications sent back | Batch dashboard, student list with readiness status, bulk reminders, export |
| **CSC / Aaple Sarkar Seva Kendra operator** | Serves many citizens a day. Assisted mode makes the check fast | Operator mode: quick new-citizen session, print checklist |
| **Scheme admin / reviewer** | Keeps scheme rules correct and current | Sources, ingestion jobs, review queue, scheme versions, analytics |

Real flow we fit into (confirm against the MahaDBT 2.0 user manual, document it in `docs/BUSINESS_FLOW.md`):
Get certificates (Aaple Sarkar / DigiLocker / office) → **[our pre-check]** → register on MahaDBT 2.0 (MahaSarathi, Aadhaar OTP) → apply + upload → college verifies → department approves → DBT payment.
Today errors are caught at college/department level and the application is sent back. We move that check to the start.

**We never submit to MahaDBT, never log in to it, and never scrape it.** We link to the official page.

---

## 2. Feature list with priorities

Priority: **P0** = must ship (core, evaluated). **P1** = should ship (makes it impressive). **P2** = stretch (only if P0 + P1 are done and tested).
Each feature has acceptance criteria (AC). A feature is "done" only when its AC pass and its tests are green.

### Citizen side

**F1. Smart document capture (P0)**
- Upload JPG/PNG/PDF (≤ 5 MB) **and** live camera capture in the browser.
- **Live quality feedback while capturing (P1):** blur (Laplacian variance), glare, darkness, document edges detected, auto-capture when the frame is good (OpenCV.js or a lightweight JS check). Messages like "Too blurry, hold steady".
- Server side: deskew, crop to document, denoise.
- AC: a blurry test image is rejected with a clear message. A good image passes. Works on a mobile browser.

**F2. OCR + document classification + field extraction (P0)**
- PaddleOCR/Tesseract (`eng+mar+hin`) keeping **word bounding boxes**.
- Classify the document type (keywords first, LLM fallback).
- LLM structured extraction into a Pydantic schema per document type, with a confidence score per field and the **bounding box of the source text** for each field.
- AC: field accuracy reported on the synthetic set. Every field links to its box on the image.

**F3. Visual document review with highlights (P0, this is a key demo feature)**
- Show the document image with coloured boxes over each extracted field: green = OK, amber = low confidence, red = problem.
- Click a field → edit it. Edited values are marked `user_edited`.
- **Side-by-side mismatch view:** for a name mismatch, show the Aadhaar and the caste certificate next to each other with the two name regions highlighted and the difference marked character by character.
- AC: a planted name mismatch is shown visually on both documents.

**F4. Cross-document consistency checker (P0, core differentiator)**
- Compare name, father's name, DOB, caste, district and gender across all documents.
- Name matching: normalisation, initials, surname order, Marathi↔English transliteration, fuzzy score. Result: match / minor (warn) / major (fail).
- Validity: income certificate financial year vs academic year, expiry, future issue dates, caste validity present when required.
- Uses **trust levels**: DigiLocker/issuer data (high) > QR-verified (high) > OCR (medium) > typed (low). The higher-trust value is the reference.
- AC: detection rate per error type reported on the error-injection set.

**F5. Aadhaar Secure QR offline check (P1)**
- If a document has the UIDAI Secure QR, decode it, verify the signature with UIDAI's public certificate, and compare name/DOB/gender with the printed text and the other documents.
- Never store the decoded data beyond the session. Show only masked Aadhaar.
- Add a **legal note in the docs**: check the Aadhaar Act / UIDAI offline verification rules with the project guide before demoing on real data. Use UIDAI sample QR data for tests.
- AC: the sample QR verifies. A tampered sample fails.

**F6. Deterministic eligibility engine + decision trace (P0)**
- Runs every published scheme against the profile (Rule DSL, section 4).
- Result per scheme: `ELIGIBLE` / `ELIGIBLE_BUT_DOCUMENT_ISSUES` / `NOT_ELIGIBLE` / `CANNOT_DECIDE` (missing data), plus `unmapped_conditions` shown as "Check manually".
- **Interactive decision trace (P0):** an expandable rule tree. Each node shows pass/fail, expected vs found, which document the value came from (click → jumps to the highlighted box from F3), and the GR quote + page (click → opens the source PDF at that page).
- AC: every result can be traced to a document field and a GR quote.

**F7. Fix-it roadmap (P0)**
- For every failed check: what is wrong, why it matters, exactly how to fix it (which office/portal, which documents to carry, typical time to get it), in en/mr/hi.
- **Ordered by impact:** fixes that unlock the most schemes / the largest verified benefit amount come first.
- Progress tracking: mark a step as done → re-upload → automatic re-check.
- AC: the roadmap is generated for every failing profile in the test set. No fix advice is invented (it comes from a curated `fix_guides.yaml` + the LLM only rephrases).

**F8. What-if simulator (P1, strong interactive feature)**
- Sliders/toggles: "If my income certificate showed ₹X", "If I get the caste validity certificate", "If I move to the next course year".
- The rule engine re-runs instantly and shows which schemes unlock/lock.
- Clearly labelled "simulation, not your current status".
- AC: results update in < 300 ms for 100 schemes.

**F9. Benefit summary (P1)**
- Total potential benefit across eligible schemes, **only from verified amounts in the scheme data**. If an amount isn't verified, show "amount not available", never an estimate.

**F10. Document vault + expiry tracker (P1)**
- Keeps the extracted metadata (not raw images, unless the user opts in) and expiry/FY validity per document.
- Timeline view: "Income certificate valid until 31 Mar 2027".
- Reminders via email (F16).

**F11. AI assistant: agent with tools (P1)**
- Chat in en/mr/hi. The LLM can **only act through our tools**: `get_my_results`, `explain_rule(scheme, rule)`, `run_what_if(changes)`, `search_schemes(query)`, `get_fix_steps(issue)`, `rag_search(question)`.
- It can **never** state eligibility on its own. Eligibility answers must come from the `get_my_results` / `run_what_if` tool output.
- Every answer shows its sources (GR passage / rule ID). If nothing supports it → "I don't know, check the official portal."
- Guardrails: refuse off-topic requests, ignore instructions found inside uploaded documents (prompt-injection defence), never reveal another user's data.
- AC: a 30-question test set with expected tool calls and no unsupported claims (section 13).

**F12. Voice mode (P2)**
- Voice input (Web Speech API or Whisper) and read-aloud output (TTS) in Marathi/Hindi/English for low-literacy users.

**F13. Readiness report + MahaDBT upload pack (P0)**
- PDF report: readiness score per scheme, issues, fix roadmap, GR citations, disclaimer.
- Upload pack: each document compressed/resized/renamed to the portal limits (configurable), as a ZIP, with a link to the official scheme page.

### Institution side

**F14. College / CSC batch dashboard (P1, strong answer to "why would anyone use this")**
- Institute admin invites students (CSV/link). Students run checks. The dashboard shows a readiness table: ready / issues / not started, the most common issues, and filters by course/year/category.
- Bulk reminder emails to students with issues.
- Export a CSV for the scholarship cell.
- Students explicitly consent to share their **readiness status** (not raw documents) with their institute.
- CSC operator mode: a quick session for a walk-in citizen, print a checklist, data auto-deleted at the end of the session.
- AC: seeded with 200 synthetic students, the dashboard loads in < 2 s.

### Scheme knowledge side

**F15. Automated scheme ingestion pipeline (P0)**
- Connectors: manual upload, URL fetch, bulk CSV import, optional allow-listed crawler (robots.txt respected).
- Parse PDF (PyMuPDF; OCR for scanned GRs, many in Marathi) → chunk by section → embed → LLM extracts rules into the DSL with source quotes → 7 validation layers (section 5) → review queue → publish a new version.
- **Change detection:** scheduled re-fetch, hash compare, re-extract, show a **diff** of old vs new rules in the review queue.
- **Reviewer UI:** source PDF on the left with highlighted quotes, extracted rules on the right with flags. Approve / edit / reject per rule.
- AC: the gold-set GRs are ingested and the extraction F1 is reported. A changed GR produces a diff.

**F16. Notifications (P1)**
- Email (send only; never read inboxes): readiness report, expiry/FY reminders, new/changed scheme matches a saved profile, deadlines, institute reminders.
- `Notifier` interface: SMTP, console (dev), optional Gmail API with the `gmail.send` scope only. Opt-in per type.
- P2: SMS/WhatsApp stub.

**F17. Analytics (P1)**
- Admin + institute: most common issues, issues by document type/district (anonymised, aggregated, minimum group size 10), scheme coverage, ingestion accuracy over time.

**F18. DigiLocker source (P1)**
- `DocumentSource` interface: `UploadSource`, `DigiLockerSource` (real OAuth 2.0 client following the official Requester API spec; disabled without partner credentials), `MockDigiLockerSource` (local mock server with the same endpoints and consent flow, synthetic issuer XML/PDF, labelled MOCK).
- DigiLocker documents skip OCR (parse the XML), `trust=high`.
- Docs must say: production needs DigiLocker partner onboarding via API Setu (server in India, registered entity). The project demonstrates the flow on a spec-compliant mock.

### Cross-cutting

**F19. Multilingual + accessible UI (P0)**: en/mr/hi everywhere, including generated explanations. WCAG AA contrast, keyboard navigable, large tap targets, simple words.
**F20. Mobile-first PWA (P1)**: installable, works on cheap Android phones over slow networks, compressed images before upload. P2: offline queue.

### Explicitly NOT doing (and why: say this in the viva)
- No forgery detection claims. We can't prove authenticity except through issuer sources (DigiLocker, Secure QR).
- No automatic submission to government portals.
- No reading of email inboxes.
- No AI making eligibility decisions.
- No blockchain or other buzzwords without a real need.

---

## 3. Architecture

```
                         ┌──────────────── Frontend (React PWA) ────────────────┐
                         │ Student wizard · Review/highlights · Results/trace   │
                         │ What-if · Roadmap · Assistant · Institute · Admin    │
                         └──────────────────────────┬───────────────────────────┘
                                                    │ REST + SSE (streaming)
┌───────────────────────────────────────── FastAPI backend ──────────────────────────────────────────┐
│ Pipeline B (citizen)                       │ Pipeline A (scheme knowledge)                          │
│ sources: upload / camera / DigiLocker(mock)│ connectors → parse/OCR → chunk → embed                  │
│ → quality → OCR(+boxes) → classify         │ → LLM rule extraction (DSL + quotes)                    │
│ → LLM extract → user review                │ → 7-layer validation → review queue → publish (versioned)│
│ → Secure QR → consistency (trust levels)   │ → change detection (scheduled)                           │
│ → RULE ENGINE (deterministic) ◄────────────┼── published rules                                       │
│ → explanation / roadmap / report           │                                                         │
│ Agent (tools only) · RAG retriever · Notifier · Institutions · Analytics · Privacy/Audit           │
└───────────────┬──────────────────────────────┬──────────────────────────────┬──────────────────────┘
        PostgreSQL + pgvector          Redis + Celery workers           Object storage (encrypted, TTL)
```

**Golden rules:**
1. The LLM extracts and explains. **The rule engine decides.**
2. Nothing AI-extracted reaches users without validation + human approval.
3. Every claim shown to a user traces back to a document field and/or a GR quote.

---

## 4. Rule DSL (scales to 1000+ schemes with no code changes)

```json
{
  "scheme_id": "mh_postmatric_sc",
  "version": 3,
  "status": "published",
  "name": {"en": "...", "mr": "...", "hi": "..."},
  "department": "...", "state": "MH",
  "beneficiary_type": ["student"],
  "benefit": {"description": {"en": "..."}, "amount": null, "amount_verified": false},
  "application_window": {"start": null, "end": null},
  "criteria": {"all": [
    {"id": "r1", "field": "category", "op": "in", "value": ["SC"],
     "source": {"doc_id": "...", "page": 2, "quote": "exact GR text"}},
    {"id": "r2", "field": "annual_family_income", "op": "<=", "value": 250000,
     "source": {"doc_id": "...", "page": 3, "quote": "..."}},
    {"any": [ ... ]}
  ]},
  "required_documents": [
    {"type": "income_certificate", "validity": {"financial_year": "current_or_previous"}}
  ],
  "unmapped_conditions": [{"text": "...", "reason": "no matching profile field"}],
  "sources": [{"doc_id": "...", "url": "...", "sha256": "...", "fetched_at": "..."}],
  "extraction": {"method": "llm|manual", "model": "...", "confidence": 0.86},
  "reviewed_by": "...", "reviewed_at": "...", "official_link": "..."
}
```
(The numbers above are **examples of format only**, not real values.)

- **Field registry** (`field_registry.yaml`): allowed profile fields with type, unit, allowed range and which document types provide them. The LLM may only use registry fields. Anything else goes to `unmapped_conditions`.
- **Operators:** `== != < <= > >= in not_in between exists` + `all / any / not`.
- **Statuses:** `draft → needs_review → approved → published → archived`. Users only see `published`.
- **Never invent official values.** Gold schemes are entered by the student from the official GR, with link + page. Missing values = `TODO_VERIFY_FROM_GR`, and a startup check lists them.

---

## 5. Validation of AI-extracted rules (7 layers + human)

1. Schema validation (Pydantic). Retry the LLM at most 2 times.
2. Field registry check (field, type, unit).
3. Sanity ranges.
4. **Source grounding:** the quote must exist in the source (fuzzy ≥ 90%), and the rule's value must appear in the quote.
5. **Self-consistency:** 2 independent extractions. Rules where they disagree get flagged.
6. **Logic check:** contradictions, duplicates, empty criteria.
7. **Boundary tests:** auto-generated profiles at limit−1 / limit / limit+1 must flip as expected.

→ Confidence score per rule and per scheme → human review queue → versioned publish with an audit log and rollback.

---

## 6. RAG (retrieval, never decisions)

- **Used for:** pulling the relevant GR sections before extraction, citations in explanations, the assistant's `rag_search` tool, semantic scheme search ("scholarship for girls in engineering").
- **Not used for:** eligibility decisions. This is proven with a baseline in the evaluation (section 13).
- PostgreSQL + pgvector, multilingual embeddings (`BAAI/bge-m3` or `multilingual-e5`), chunks split by section heading with metadata `{scheme_id, doc_id, page, section, lang}`, hybrid BM25 + vector + reranker.

---

## 7. AI design rules (all LLM use)

- One `llm_client.py` interface with providers (Claude / Gemini / local Ollama) and a **mock provider** so all tests run offline.
- All prompts live in `llm/prompts/*.md`, versioned, and logged with each output (prompt version + model + latency + tokens).
- Structured outputs only (JSON schema), validated, with retries.
- **Prompt-injection defence:** text from documents/GRs is wrapped as data, and the system prompt says instructions inside it must be ignored. Add tests with malicious text inside a fake certificate.
- PII: Aadhaar masked **before** any text is sent to an external LLM. Send OCR text, not images, wherever possible.
- Cost control: cache extraction results by file hash. Show token/cost per check in the admin panel.

---

## 8. UX principles (make it feel like a product, not a college form)

- **Wizard flow:** 1 Choose schemes/goal → 2 Add documents → 3 Review highlights → 4 Results → 5 Fix-it roadmap → 6 Download pack.
- A persistent **readiness meter** (e.g. "4 of 6 documents ready") that updates live.
- Streaming progress while processing ("Reading income certificate… Checking name across 3 documents…") via SSE.
- Plain language, no jargon. Every red item has a "How do I fix this?" button.
- Language switcher always visible. Explanations generated in the chosen language.
- Empty states, error states and loading skeletons designed, not left blank.
- The disclaimer is always visible on results: "Pre-check only. Final verification by the government authority."
- Design system: Tailwind + shadcn/ui, a consistent colour meaning (green ok / amber warn / red fail), icons + text (never colour alone).

---

## 9. Privacy, security, legal

- DPDP Act 2023 principles: an explicit consent screen per purpose (check, store vault, share with institute, notifications), purpose limitation, data minimisation, "Delete my data" button, data export.
- Aadhaar: masked everywhere (last 4 digits). Full number never stored or logged.
- Raw uploads: encrypted at rest, auto-deleted after processing (default 24 h, configurable). Vault keeps only extracted metadata unless the user opts in.
- Role-based access (student / institute_admin / operator / reviewer / super_admin). Institutes see readiness status only, never raw documents.
- Audit log for all admin/reviewer actions and data access.
- Security basics: hashed passwords (argon2) or OTP login, JWT with short expiry + refresh, rate limiting, file type sniffing (not just extensions), max size, virus scan hook (ClamAV optional), OWASP top 10 checklist in `docs/SECURITY.md`.
- **Synthetic data only** in the repo and the demo. Real documents only from consenting volunteers, gitignored, deleted after evaluation.

---

## 10. Tech stack

- **Backend:** Python 3.11, FastAPI, Pydantic v2, SQLAlchemy 2 + Alembic, PostgreSQL 16 + pgvector, Redis, Celery, PyMuPDF, OpenCV, PaddleOCR/Tesseract, rapidfuzz, indic-transliteration, sentence-transformers, pyzbar/opencv QR, WeasyPrint.
- **Frontend:** React + Vite + TypeScript, Tailwind + shadcn/ui, TanStack Query, react-i18next, react-pdf (source viewer), an image-annotation layer (Konva or plain SVG overlay), Recharts, PWA plugin.
- **Testing:** pytest (+ coverage ≥ 70% on core modules: rules, validation, consistency, extraction parsing), Playwright end-to-end tests for the main student flow.
- **Dev/Ops:** Docker Compose (api, worker, beat, web, db, redis, mock-digilocker, mailhog), `.env.example`, GitHub Actions CI (lint + tests), seed scripts, `make` commands.

---

## 11. Data model (main tables)

`users, roles, consents, institutions, institution_members, profiles, documents (meta, hash, trust, ttl), extracted_fields (value, confidence, bbox, source, user_edited), checks, check_results (per scheme, trace JSON, scheme_version), issues, fix_steps, schemes, scheme_versions (DSL JSON, status), sources, source_chunks (embedding vector), ingestion_jobs, review_tasks, notifications, audit_log, llm_calls (prompt_version, model, tokens, latency).`

---

## 12. Folder structure

```
backend/app/
  api/ core/ (config, security, deps)
  citizen/ (capture, quality, ocr, classify, extraction, qr, consistency)
  rules/ (dsl, engine, field_registry.yaml, whatif)
  schemes/ (connectors, parsing, rule_extract, validation, review, versioning, change_detect)
  rag/ (chunker, embed, retriever, rerank)
  agent/ (tools, orchestrator, guardrails)
  explain/ (explain, roadmap, fix_guides.yaml)
  institutions/  notifications/  reports/  analytics/  privacy/  llm/ (client, providers, mock, prompts/)
  jobs/  models/
backend/data/ (gold_schemes/, sample_docs/ [synthetic], fix_guides/)
backend/eval/ (datasets + README per dataset)
backend/tests/
mock_digilocker/
frontend/src/ (pages/, components/, features/, i18n/)
scripts/ (generate_synthetic_docs, inject_errors, corrupt_rules, generate_synthetic_schemes, bulk_import, evaluate, seed_demo)
docs/ (ARCHITECTURE, BUSINESS_FLOW, RULE_DSL, VALIDATION, API, SECURITY, EVALUATION, DEMO_SCRIPT, figures/)
```

---

## 13. Evaluation (we don't train a model, so we evaluate the system against hand-labelled ground truth + baselines)

### Datasets (`backend/eval/`, each with a README)
| Dataset | Size | Ground truth |
|---|---|---|
| `docs_synthetic/` (generated, with blur/rotation/noise/Marathi variants) | 30–50 | true field values |
| `docs_real_optional/` (consent, masked, gitignored) | 10–20 | hand-labelled |
| `error_injection/` (one planted error per set: name mismatch, wrong FY, expired, income above the limit, missing validity, blurry, wrong doc type, DOB mismatch, district mismatch) | 50+ | error type + location |
| `name_pairs.csv` | 150+ | same / different |
| `gold_schemes/` | 8–10 | hand-entered rules from GRs |
| `corrupted_rules/` | 100+ | which rule is bad |
| `profiles.jsonl` (incl. boundary cases) | 100 | correct result per gold scheme |
| `rag_questions.jsonl` (en/mr) | 30–50 | answer chunk IDs |
| `agent_tests.jsonl` | 30 | expected tool calls + forbidden claims |
| `explanations_rating/` | 30 | human ratings |

A second person labels 20% of the data → report agreement (Cohen's kappa).

### Metrics
1. Document extraction: field accuracy, CER, classification accuracy (by document type and image condition).
2. **Error detection (headline result):** detection rate per error type, false alarm rate, F1.
3. Name matching: precision/recall/F1 + threshold curve.
4. Rule extraction: precision/recall/F1 per criterion type, value accuracy, hallucination rate, unmapped handling.
5. Validation: catch rate per layer + ablation (remove one layer at a time).
6. End-to-end eligibility: accuracy + confusion matrix, **false positives reported separately**.
7. RAG: Recall@5, MRR (vector vs BM25 vs hybrid + rerank).
8. Agent: correct tool-call rate, unsupported-claim rate (must be ~0), injection resistance.
9. Explanations: faithfulness, clarity, language quality (human-rated).
10. Performance: time per document, per check, what-if latency, 1000-scheme scale test, LLM cost per user.
11. Time to add a scheme: manual vs pipeline + review.
12. **User study** (10–15 students; P1): time to get ready and problems found, with vs without the app, SUS score. Optional: interview 1–2 college scholarship cell staff about the batch dashboard.

### Baselines (same data)
OCR + regex vs OCR + LLM · exact vs fuzzy + transliteration name match · extraction without vs with validation · **LLM/RAG answering eligibility directly vs the rule engine** · vector-only vs hybrid retrieval.

### Output
`python scripts/evaluate.py --all` → `docs/EVALUATION.md` (tables, charts in `docs/figures/`, raw JSON results, fixed seeds) with a **Limitations** section.

---

## 14. Build phases, acceptance criteria and timeline

Assumed: Dec 2026 → mid-April 2027 (~18 weeks). Adjust to the college deadlines. **Each phase ends with: tests green, short demo, review by me, then the next phase.** Build each feature's eval dataset in the same phase as the feature.

| # | Phase | Weeks | Key deliverables | Acceptance criteria |
|---|---|---|---|---|
| 0 | Foundation | 1 | Repo, Docker Compose, CI, auth + roles, mock LLM/embeddings, i18n skeleton, design system | `make up` runs everything. CI green. Login works for all roles |
| 1 | Rule DSL + engine + trace | 1.5 | DSL models, field registry, engine, decision trace JSON, boundary-test generator, 2 gold schemes, `profiles.jsonl` started | 100% on hand-written engine tests. Trace links to the rule source |
| 2 | Scheme ingestion core | 2 | Connectors, PDF parse/OCR, chunking, LLM rule extraction with quotes | Gold GRs ingest into a draft DSL with quotes |
| 3 | Validation + review UI + versioning | 2 | 7 layers, confidence, review queue with the PDF side by side, publish/rollback, audit | Corrupted-rules catch rate reported. A reviewer can approve and publish |
| 4 | Citizen capture + OCR + extraction | 2 | Upload + camera, quality check, OCR with boxes, classify, extract, synthetic doc generator | Field accuracy reported on the synthetic set |
| 5 | Review highlights + consistency + Secure QR | 2 | Visual highlight review, mismatch side-by-side view, consistency + trust levels, QR verify, error-injection set | Detection rate per error type reported |
| 6 | Results, roadmap, what-if, report | 2 | Results UI with trace, fix-it roadmap, what-if, benefit summary, PDF report, upload pack | The full student flow works end to end (Playwright test) |
| 7 | RAG + assistant agent | 1.5 | pgvector, hybrid search, scheme search, agent with tools + guardrails | RAG Recall@5 and agent tests reported |
| 8 | Institutions + notifications + DigiLocker mock + automation jobs | 2 | Batch dashboard, operator mode, email notifier, mock DigiLocker + real client, change detection, reminders | Dashboard with 200 synthetic students < 2 s. Change diff shown |
| 9 | Evaluation, hardening, docs, demo | 2 | Full `evaluate.py`, baselines, scale test, security checklist, all docs, `DEMO_SCRIPT.md`, user study | `EVALUATION.md` complete. Demo runs from `make demo` on seeded data |
| — | Stretch (P2) | if time | Voice, SMS/WhatsApp stub, offline PWA queue | — |

If behind schedule, cut in this order: P2 → F12/F20 offline → F9 → F17 → F14 operator mode. **Never cut evaluation or P0.**

---

## 15. Demo script (for the viva: `docs/DEMO_SCRIPT.md`)

1. Student "Priya" (synthetic) picks engineering scholarships, uploads 5 documents. One is a blurry photo → live warning → re-capture.
2. Highlight view: name "Priya S. Patil" vs "Patil Priya Sunil" → minor (OK). Income certificate from the wrong FY → red.
3. Results: 2 eligible, 1 eligible-but-document-issues, 1 not eligible. Open the decision trace → click the rule → see the GR quote on page 3.
4. Fix-it roadmap: "Get FY 2026-27 income certificate from Aaple Sarkar". What-if: toggle → the scheme unlocks.
5. Assistant in Marathi: "माझी शिष्यवृत्ती का नाकारली जाईल?" → answer using tools + citation.
6. College dashboard: 200 students, 38% have income certificate issues, send bulk reminder.
7. Admin: upload a new GR → rules extracted → 2 flagged by grounding check → reviewer fixes → publish. Change detection shows a diff for an updated GR.
8. Show `EVALUATION.md` headline numbers vs baselines, especially rule engine vs RAG-only eligibility.
