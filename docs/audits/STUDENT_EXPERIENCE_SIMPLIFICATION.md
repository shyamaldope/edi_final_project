# Student Experience Simplification (2026-12-09)

Goal: a student sees only the questions and documents that apply to them, in short and plain language. Scheme rules and the rule engine's verdicts are unchanged. The LLM still never decides eligibility.

Safety notes:
- No database reset. `backend/data/local.db` was backed up first (`local.db.bak-<date>-studentux`).
- No migrations. Nothing committed.

## 1. Root cause

Many real scheme rules have no `course_level` condition. For a Class 6 student, college schemes therefore stayed **CANNOT_DECIDE**, and every field they used was asked. The result:
- about 25 profile questions,
- about 20 document types,
- CAP allotment letters and engineering fields.

The fix adds a **relevance filter**. It is separate from eligibility and decides only what is *shown*.

## 2. What changed

### Relevance (new: `backend/app/profile/relevance.py`)
- A scheme is relevant when its catalogue `education_levels` include the student's level, or the level is still unknown.
- Its rule must also not *fail* on the scope fields: course level, stream, gender, domicile and category.
- The filter uses the engine's own three-valued `evaluate_condition`. Any field outside the scope counts as unknown, so it never hides a scheme.
- The filter is used for profile questions, the results roadmap, the document checklist and the assistant's default answer.
- Full engine results are still returned. Schemes for another level are hidden behind a "Show schemes for other levels" checkbox.

### Profile (`app/profile/onboarding.py`, `app/results/service.py`, `ProfilePage.tsx`)
- **Section order.** Education comes first, so the course level is asked first and drives everything after it.
- **Gate questions.** `passed_hsc` and `has_disability` (both profile-only, added to `field_registry.yaml`). Their follow-ups (`hsc_percentage`, `disability_percentage`) appear only after a "Yes". This works on the server (`GATES`, `is_visible`) and in the browser (`depends_on` / `depends_values`), so a hidden follow-up is never required.
- **Level-based fields:**
  - `passed_ssc` only for ITI.
  - `passed_hsc` only for UG/PG.
  - Direct-diploma students are never asked for 12th details.
  - `last_exam_passing_year`, `course_mode` and `institution_type` are not asked of Class 6.
- **Implied answers** (method `derived`, never overriding a stored value):
  - Course level HSC, diploma, UG, PG or PhD implies `passed_ssc = true`.
  - `has_disability = false` implies `disability_percentage = 0`.
  - Unknown values stay unknown. Nothing is assumed from a blank.
- **Counters removed.** The 44/46 counter, the "(a/b)" section counts and the "Used by N schemes" / "typed" lines are gone. A finished section shows a tick, and the nav badge says "In progress".
- **Section flow.** After saving, the page stays on the section only if new questions appeared.

### Documents (`checklist.ts`, `DocumentChecklist.tsx`, `StudentDocumentsPage.tsx`, `CertificateValidityHelper.tsx`)
- **0/0 bug fixed.** The progress line shows only when at least one document is required. With no relevant schemes, the page shows an empty state with a link to the profile.
- **Scope.** The checklist is built only from relevant, same-level schemes.
- **Removed generic hints:** the income, caste, caste validity, NCL, domicile, CAP and admission-letter "for you" hints. Every row now comes from a scheme's own document list.
- **Each row shows:**
  - a simple name,
  - a one-line purpose,
  - status,
  - a folded "Needed for N scheme(s)" detail with the official wording.
- **Shortened text.** The long format paragraph and the generic certificate-validity claims were removed. The helper now shows only the current financial year.

### Voice / text intake (`useSpeechInput.ts`, `ConversationalIntakePanel.tsx`, `app/intake/service.py`)
- **Duplicate transcripts fixed.** The transcript is rebuilt from the whole `results` list on each event, not appended per event. Interim text is shown separately, and cumulative Android results and late events from old sessions are ignored. Text typed before speaking is kept.
- **One question at a time.** There is no counter and no reason line. Choice and yes/no questions have tap chips that save at once. Questions are ordered: required first, then fields used by a rule, then optional detail.
- **Confirmed answers are never asked again.** The intake and profile queries refresh after every save.
- **Languages.** Marathi and Hindi yes/no words (Devanagari and romanised) and Marathi/Hindi synonyms for institution type and course mode were added. Choice matching uses whole words.

### Assistant (`mock_planner.py`, `prompts/assistant.v2.md`, `agent/tools.py`)
- Answers list at most 3 items, followed by "…and N more on the page", with 1 RAG passage and at most 3 missing fields.
- Citations are trimmed to the items shown.
- The default results answer skips schemes that are not relevant.
- The new prompt version `assistant.v2.md` asks for 2–5 short sentences. v1 is kept.

## 3. Persona results

Each persona was checked with backend tests and in the browser at `localhost:5180`.

| Persona | Profile questions | What no longer appears | Documents |
|---|---|---|---|
| Class 6 (school) | about 11 | Engineering, CAP, HSC, diploma, admission-type, course-mode fields | 4 docs for 2 schemes (was about 20 types); 66 schemes hidden behind the other-level toggle |
| Direct diploma (after 10th) | about 33 | `passed_hsc`, `hsc_percentage`, `passed_ssc` (implied) | Diploma and post-matric schemes only |
| UG engineering | about 39 | DMER/medical fields; `hsc_percentage` while `passed_hsc` = No | UG schemes only |

Other browser checks:
- **Saving and validation.** Choosing "No" for disability hides the percentage field and moves to the next section.
- **Refresh.** Answers survive a page refresh.
- **Intake.** A chip saves at once and moves to the next question. Marathi typed text "आमची शाळा शासकीय आहे" became "Government", was confirmed, and cleared the input.
- **Assistant.** A Marathi question got a short answer (2 schemes, "…and 1 more", 2 fix steps, sources and the disclaimer).

## 4. Test results (2026-12-09)

| Suite | Result |
|---|---|
| Backend pytest (`NOTIFIER=console`) | **1031 passed, 3 skipped** |
| ruff check / ruff format --check / mypy (139 files) | clean |
| Frontend tsc / eslint (`--max-warnings=0`) | clean |
| Frontend vitest | **74 passed** (15 files) |
| Playwright e2e (against the dev servers on 8010 and 5180) | **6 passed** |

New tests:
- `backend/tests/test_student_personas.py`
- new cases in `test_intake.py` and `test_agent.py`
- `frontend/src/test/speech.test.ts`
- updated `profile.test.ts` and `applications.test.tsx`

## 5. Remaining issues

1. **Scheme rules lack level conditions.** Many real scheme rules have no `course_level` condition, so the engine can still return e.g. ELIGIBLE for a school student on a college scheme. That verdict is now only *hidden* behind the other-level toggle. A reviewer should add level conditions **from GR quotes** (not invented).
2. **`education_levels` is browse metadata.** If it is wrong for a scheme, that scheme's questions and documents are hidden from students it does apply to. It is worth a reviewer pass.
3. **Local `.env` breaks some tests.** `NOTIFIER=smtp` in the local `.env` makes 5 `test_institutions` tests error. Run the tests with `NOTIFIER=console`. The test fixture could force this.
4. **Hardcoded e2e ports.** `e2e/roles.spec.ts` hardcodes `http://localhost:8000`. It fails when the API is on another port.
5. **Speech recognition was not tested with a real microphone.** Real-microphone results on Android and desktop Chrome in mr/hi still need a manual check. Duplicate and interim handling is covered by unit tests with simulated events.
6. **`has_caste_validity` unknown.** When this is unknown, documents still show the caste validity certificate as "may be needed". This is correct (unknown is not no), but it can look noisy.

## 6. Local state left behind
- Test accounts `e2e-ux-class6-*@example.test` (synthetic) were added to `local.db`.
- The dev servers `api-dev` (8010) and `web-dev` (5180) from `.claude/launch.json` are still running. The original 8000 and 5173 configurations are unchanged.
