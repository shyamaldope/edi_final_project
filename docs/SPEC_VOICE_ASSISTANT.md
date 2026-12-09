# SPEC_VOICE_ASSISTANT.md: Student Journey v2 (approved)

> **Status: APPROVED by the owner on 2026-12-09** (decisions in section 0.1). Each phase still needs its own plan approved before any code is written.
> Written after inspecting the real project (`EDI_PROJECT_MY`): code, `docs/PROGRESS.md`, `docs/ANTIGRAVITY_HANDOVER.md`, `docs/audits/STUDENT_EXPERIENCE_SIMPLIFICATION.md` and `docs/research/FORM_MAPPING_PHASE2A.md`.
> Test numbers below are the ones those documents report (2026-12-09). They were not re-run when this spec was written.

---

## 0. Why we are building this

Students in Maharashtra miss scholarships and benefits they deserve, for four reasons:
1. They do not know which schemes exist for them.
2. They cannot tell whether they qualify.
3. They do not know which documents are needed, and their documents have mistakes.
4. Their applications fail because of document or form errors.

**This project exists to reduce those four failures.** Success means more eligible students apply, apply correctly, and no student is misled. A feature that does not serve this does not belong here, however advanced it looks.

**Priority order for every decision:** Real student problem → Correctness → Simplicity → Usability → Technology.

**The test for every screen:** *Would a tired first-generation student on a cheap Android phone, in Marathi, understand this and trust it?* If not, simplify it.

### What the student needs
- Plain words, Marathi first. No jargon, no blame.
- Few questions, never the same one twice, never an irrelevant one.
- To see results early, before every question is answered.
- To be told honestly when we do not know.
- Privacy for sensitive documents.
- A flow that works on a slow phone, can be stopped and resumed, and can be done with a family member or a CSC operator beside them.

### 0.1 Owner decisions (2026-12-09)

| # | Decision |
|---|---|
| 1 | The nine-step student journey and the simplified navigation are approved. |
| 2 | Browser autofill is approved. It may use **only** information that is (a) extracted from the student's documents **and confirmed by the student**, or (b) provided directly by the student **and confirmed by the student**. |
| 3 | Gemini is approved for **understanding** Marathi, Hindi and English. Eligibility decisions stay entirely deterministic. |
| 4 | Scope is **all existing schemes in the system that have rule-engine rules**, not a small first set. See section 2A for what that honestly means per step. |
| 5 | A second reviewer is **not required**. That requirement is removed. |
| 6 | **Gemini clarification (2026-12-09).** The existing **Gemini document extraction (model `gemini-3.5-flash-lite`) stays**: it is not disabled, removed or replaced. (Owner confirmed the model name `gemini-3.5-flash-lite` on 2026-12-09.) Gemini may also be used for Marathi, Hindi and English text understanding, with every eligibility decision still deterministic. Privacy, consent and age safeguards apply to **both** document extraction and text understanding. **No change to the Gemini model or to the existing extraction implementation without testing and the owner's approval.** |

Assumption on decision 4: "all schemes" means every **published real scheme with encoded rules** (69 today: 50 MahaDBT and 19 NSP) and any scheme published later. The synthetic test schemes (`syn_*`) and the gold skeletons (`gold_*`, which still contain `TODO_VERIFY_FROM_GR`) are test data and are excluded. Schemes that could not be encoded (selection-only, marked `incomplete`) have no rules, so they appear only as "Check this on the official page", never as a result.

---

## 1. Design principles (non-negotiable)

1. **Never ask the same question twice** if a confirmed answer or a confirmed document value exists.
2. **Never ask an irrelevant question** (education level, stream, gender, category and earlier answers decide relevance).
3. **Never force document upload before we know which documents matter.** Documents are asked only for schemes the student may still qualify for. Results are visible without documents.
4. **Eligibility is decided only by the deterministic rule engine.** AI helps with language and reading documents. Nothing else.
5. **Spoken or AI-extracted information is never "officially verified".** It is a suggestion until the student confirms it, and even then it is only "confirmed by you". See section 3.
6. **Never invent** official form fields, scheme rules, amounts, dates or portal selectors. Unknown stays `TODO_VERIFY_...` or "unknown", and is shown that way.
7. **Reuse working code.** No rebuilding. No new feature unless a student problem needs it.
8. **Always keep a fallback:** a PDF application pack and copy sheet if browser autofill is unavailable or breaks.
9. **Never automate OTP, CAPTCHA, declarations or the final submission.**
10. **Honest labels.** Every result says what it is based on and whether a person has reviewed the rules.

---

## 2. The student journey (9 steps)

Legend: **Exists** = built and tested already. **Adjust** = small change to existing code. **New** = needs building.

| # | Step | What the student does | What the system does | Status |
|---|---|---|---|---|
| 1 | Talk or type | Describes their situation and what help they need, in en/mr/hi | Understands it into *candidate* answers shown as chips | **Adjust** (exists as a side panel; becomes the front door; free-form understanding is limited today) |
| 2 | Collect only what is missing | Answers one relevant question at a time, or says "I don't know" | Reuses confirmed data, asks the most useful missing question | **Exists**, small ranking tweak and "I don't know" |
| 3 | Initial eligibility | Reads Eligible / Not eligible / Need more information | Rule engine on relevant schemes, with reasons | **Exists**, plain-language summary in the conversation |
| 4 | Collect documents | Uploads only the documents that matter for schemes still possible | Builds the list from still-possible schemes, most useful first | **Adjust** |
| 5 | Extract and confirm | Checks each extracted value against its source, fixes it, confirms it | Reads the document, shows source, flags conflicts | **Exists** |
| 6 | Re-check | Sees what changed | Re-runs the engine on confirmed data, asks more only if needed | **Adjust** (re-run exists; "what changed" is new) |
| 7 | Prepare application | Answers the few scheme-specific fields still missing | Builds a pre-filled draft with the source and status of every field | **Adjust/extend** |
| 8 | Review and autofill | Confirms every field, then fills the official portal form | Review gate, PDF pack always; browser extension fills supported fields | **New** (review gate partly exists) |
| 9 | Submit | Does OTP, CAPTCHA, declarations and final submit themselves | Records the reference number and status the student enters | **Exists** |

### 2A. What "all schemes" means, step by step (decision 4)

Everything in the app is driven by scheme **data** (the rule JSON and the field registry), not per-scheme code. That makes some steps automatic for every scheme and others limited by what we can honestly know about the portals.

| Tier | Steps | Coverage | Limit |
|---|---|---|---|
| **1. Understand, ask, decide, documents, re-check** | 1 to 6 | **Every published scheme with rules.** No per-scheme work | Correctness depends on the rules. See section 5 |
| **2. Application draft and pack** | 7 | **Every published scheme with rules.** Draft = the fields the scheme's rules use + common profile fields + application-only fields, each with source and status. PDF sheet, copy buttons and upload pack | Where an official form map exists (12 schemes researched so far) the draft follows the portal's order. Elsewhere the fields are labelled "Information this scheme asks for" and anything not in a verified map goes under **"You enter this on the portal"**. We never claim these are the portal's own field names |
| **3. Browser autofill** | 8 | **Every scheme of a portal, for the shared profile pages**, once those pages' fields are recorded. Two shared maps cover almost everything common: the **MahaDBT applicant profile** and the **NSP One Time Registration (OTR)** form. Scheme-specific pages are added only where researched and recorded | The live forms are behind login and have never been opened by this project. Field names and selectors must be recorded by the owner from their own account. Fields not recorded are not filled; the pack covers them |

So "all schemes" is real for Tiers 1 and 2, and for Tier 3 on the shared profile pages. It does **not** mean we know every scheme's live application form today, and we will not pretend we do.

### Step 1: Talk or type (the front door)
- A new student lands on **"Tell us about yourself"**: a mic button, a text box, and a plain link "I would rather fill a form" (the existing profile page). Both end in the same saved answers.
- The student can say several things at once: *"I am a girl, third year BTech, my father is a farmer."*
- The system turns this into **candidate chips** ("Girl · BTech · 3rd year · Father: farmer"). Nothing is saved until the student confirms or edits the chips. (This is the existing parse → confirm contract, `/api/intake/parse` and `/api/intake/confirm`.)
- **How it understands**
  - *Always available, offline:* the deterministic en/mr/hi parser that exists today, extended for the common phrasings that matter (course and year words, parent occupation, family income words).
  - *Gemini understanding (approved, decision 3):* through the existing `LLMClient` and `GeminiProvider`. Only the student's typed or transcribed **text** is sent (Aadhaar masked as today), never audio. Strict JSON schema, **registry fields only**, output = candidates only. It never returns, explains or influences an eligibility decision. In mock mode it returns the deterministic result, so every test still runs offline.
  - **Safeguards on using Gemini for a student's text** (needed because of Google's terms, see section 5, item 7). All must hold, otherwise the deterministic parser and the form are used:
    1. the student gave the `ai_cloud` consent, and its text now also says that typed or spoken text is sent;
    2. a Gemini key is configured;
    3. the owner has set the paid-tier flag (proposed `GEMINI_PAID_TIER=true`), meaning billing is enabled. On the free tier Google may use the content to improve products and human reviewers may read it, and Google says not to send personal information to it. So the free tier is for **synthetic demos only**;
    4. the student's confirmed date of birth or age shows 18 or over. If the age is not yet known, the first utterance is handled by the deterministic parser, and the system asks for age first.
  - The result is the same either way: chips, confirm, save. The student sees which mode was used.
- **Plausibility checks before anything is saved** (rules in code, not the LLM): age against course and year, income units, impossible dates. Example: *"13 years old, third-year BTech"* → the system asks "How old are you?" and saves nothing until it is clear. It never silently picks one value.
- **What help do you need?** Only four intents, not a general chatbot: find my schemes (default), check a named scheme, prepare an application for a scheme, ask a question (the existing assistant).
- The existing "Ask the assistant" (tools-only answers with citations) stays as the **question mode inside the same conversation**, not a separate step.

### Step 2: Collect only what is missing
- Reuse `intake_plan`, `profile_form`, `relevant_schemes`, `stale_answers`. These already hide irrelevant questions and never re-ask confirmed answers.
- **Change:** among questions of the same priority, ask first the one needed by the most schemes the student can still qualify for. (`needed_by` already exists on each field.)
- **Change:** an **"I don't know / later"** option. It skips the question and says where the answer will come from (usually a certificate) instead of blocking the student.
- Results update as answers arrive. The student can stop at any time.

### Step 3: Initial eligibility
- Reuse the engine and results service. Three groups in plain words:
  - **Eligible**
  - **Not eligible** (with the one rule that failed and its GR quote)
  - **Need more information** (and exactly what is missing)
- Keep the existing nuance: "Eligible, one thing to check yourself" for rules the engine cannot express.
- Show the top three first and "see all".
- Every result shows its basis (section 3) and the disclaimer.

### Step 4: Collect documents
- Reuse the checklist. It already lists only schemes that are relevant and not "not eligible".
- **Change:** order by **how many still-possible schemes a document unlocks**. Ask for the top one or two first, not twenty types at once.
- Each row says in one line why it is needed. No document is mandatory to see results.
- Reuse upload and camera, quality gate and the 24-hour purge.

### Step 5: Extract and confirm
- Reuse as is: offline OCR or Gemini reading (with `ai_cloud` consent), source box on the image, edit and confirm each value, name and date matching, Secure QR, conflicts between documents, and between documents and answers (documents win, the student decides).
- **Change (wording only):** audit every label. "Confirmed by you" and "from your document", never "verified" (section 3).

### Step 6: Re-check
- The engine already runs on confirmed data every time. **New, small:** a short **"What changed"** message after confirming a document ("2 schemes moved to Eligible. 1 still needs your income certificate").
- Ask new questions only if the engine reports missing fields for schemes still possible.

### Step 7: Prepare the application
- The student picks a scheme (from Eligible or Need-information). Reuse the application workspace (`applications/service.py`, `ApplyPage`): fields come from rule fields plus application-only fields, locked when they come from a confirmed document.
- **The draft is built only from values the student has confirmed:** confirmed document values (`from_document`, `issuer_signed`) and confirmed answers (`typed`). A `candidate` never enters a draft (decision 2).
- Missing scheme-specific fields are asked in the same conversation (`intake_plan` already supports `scheme_id`).
- **New: form maps with a verification level per field.** A form map lists the official application fields for a portal page or a scheme. Each field has `verification`: `official_source` (read from an official scheme page, guideline or manual) | `owner_confirmed_on_portal` (the owner checked it on their own logged-in account) | `unknown`. Fields marked `unknown` are never auto-filled and appear under **"You enter this on the portal"**.
- **Maps are layered so they scale to every scheme (section 2A):** two shared base maps (`mahadbt_base_profile`, `nsp_otr_base`) plus small per-scheme additions where researched. `FORM_MAPPING_PHASE2A.md` already covers 12 schemes and identifies the reuse of the base maps.
- **Never stored or filled for the student:** full Aadhaar number, bank account number, OTP, CAPTCHA, password, signature, declaration checkboxes.
- **Output (always works): the application pack.**
  - A PDF application sheet in English and Marathi (new, reusing the existing PDF report code).
  - A copy button per field.
  - The upload pack ZIP with resized, clearly named documents (exists).
  - The existing `.txt` summary can stay as a plain fallback.

### Step 8: Review and autofill
- **Review gate (mostly exists as "approve"):** every field is shown with its source and status. The student must fix every missing field, resolve every conflict, and tick "I have checked every field". Autofill and pack export stay disabled until then.
- **Browser autofill (new, built last, see section 6).** Fills only supported fields in the student's own logged-in browser, from the confirmed draft, then stops.
- If the extension is unavailable or the portal changed, the student uses the pack. The journey never depends on the extension.

### Step 9: Submit
- Exists: official-portal hand-off, the student types the reference number the portal gives, and records the status the portal shows. The app never invents either.
- OTP, CAPTCHA, declarations and the final submit are always the student's.

### Navigation (simplify)
Today the student sees four steps: Profile → Documents → Results → Assistant. New (same pages, fewer concepts): **About you** (conversation or form) → **Your schemes** (results) → **Your documents** → **Your applications**. The assistant becomes an always-available "Ask" panel, not a step. Routes and pages stay, so nothing is thrown away.

---

## 3. What each value means (trust and wording)

| Status | Meaning | Shown as | May feed the engine? | May feed the draft and autofill? |
|---|---|---|---|---|
| `candidate` | Heard or extracted, not yet confirmed | A chip to confirm | **No** | **No** |
| `typed` | The student confirmed or typed it | "You told us" | Yes (low trust, as today) | **Yes** |
| `from_document` | Read from an uploaded document, edited if needed and confirmed by the student | "From your document" | Yes (documents win over typed, as today) | **Yes** |
| `issuer_signed` | A Secure QR or issuer signature was checked | "Signature checked" | Yes (highest trust) | **Yes** |

- **No value is ever called "officially verified".** The system is a pre-check, and that is how it is worded.
- Spoken and AI-extracted values are always `candidate` first.
- Every result and report states: *Based on* (what you told us / your confirmed documents) and *Rules* (reviewed by a person on a date / not yet reviewed by a person). The disclaimer "Pre-check only. Final verification by the government authority." stays everywhere.

---

## 4. What exists and what we reuse (from the inspection)

| Existing piece | Where | Journey step | Plan |
|---|---|---|---|
| Rule engine: three-valued, trace, document checks | `rules/engine.py` | 3, 6 | **Keep unchanged** |
| Relevance filter (level, stream, gender, domicile, category) | `profile/relevance.py` | 2, 4 | **Keep** |
| Guided profile form with show/hide rules, gates, `needed_by` | `profile/onboarding.py`, `validation.py`, `ProfilePage` | 2 | **Keep** as the form fallback |
| Intake: `intake_plan`, `parse_utterance`, `confirm_answers` (deterministic en/mr/hi) | `intake/service.py`, `api/intake.py` | 1, 2, 7 | **Extend** (free-form, Gemini understanding, ranking, "I don't know", plausibility) |
| Voice panel with Web Speech `en-IN`/`mr-IN`/`hi-IN`, editable transcript, text fallback | `features/intake/*` | 1 | **Keep**, move to the front door |
| Assistant: tools-only, guardrails, citations, mock planner | `agent/*`, `api/assistant.py` | question mode | **Keep**, fold into the conversation |
| Upload, quality gate, OCR with boxes, classify, Gemini reading with `ai_cloud` consent, confirm/edit | `documents/*` | 4, 5 | **Keep** |
| Consistency, trust levels, Secure QR, conflicts | `consistency/*` | 5, 6 | **Keep** |
| Document checklist from relevant, not-ineligible schemes | `features/documents/checklist.ts` | 4 | **Adjust** (order, fewer at a time) |
| Results, roadmap, what-if, PDF report, upload pack | `results/*` | 3, 6, 7 | **Keep**; reuse report and pack code for the application pack |
| Application workspace: draft, approve, hand-off, reference, status (generic for any scheme) | `applications/service.py`, `ApplyPage`, `ApplicationsPage` | 7, 8, 9 | **Extend** (layered form maps, PDF sheet) |
| Form research for 12 schemes (3 batches), all "partially verified" because live forms are behind login | `docs/research/FORM_MAPPING_PHASE2A.md` | 7 | **Input** to the form maps |
| `LLMClient`, mock + Claude + Gemini providers, prompt files, `ai_cloud` consent | `llm/*`, `documents/ai_reader.py` | 1 | **Reuse** |
| Institute dashboard, operator mode, reviewer queue, ingestion, monitoring | various | not in this journey | **Untouched** |

**Not needed (dropped from the earlier draft):** a three-valued engine (already built), a new dialogue manager or agent, a new profile store, a mock-first rebuild of intake.

---

## 5. Correctness and trust gates before real students use it

These matter more than any new feature. They come first (phase J1).

1. **No scheme has been reviewed by a person** (`human_reviewed=false` for all 69). A second reviewer is **not required** (decision 5). Instead:
   - Add optional `reviewed_by` and `reviewed_on` to each scheme's verification block. The owner may sign off a scheme themselves after checking it against its source.
   - Every result and report shows "Rules reviewed by <name> on <date>" or **"Rules not yet reviewed by a person"**. We never claim more than is true.
   - Add an **automated audit over all published schemes** (a script and an admin view): rules without a quote, quotes not found in the source, schemes with recorded conflicts, `gr_partial` / `gr_unavailable` levels, schemes marked `review_due`, count of unmapped conditions, schemes missing a level condition. This is how the owner can see where the risk is across 69 schemes without a second person.
2. **Missing level conditions.** Many scheme rules have no `course_level` condition, so the engine can say Eligible to a school student for a college scheme. It is only hidden today. The audit lists every affected scheme. Fix each **from a quote in the scheme's page or GR**. Where the source does not state a level, leave the scheme as it is and keep it hidden by relevance. Never invent.
3. **MahaDBT 2.0 rules were never compared** (rules come from MahaDBT 1.0 pages and GRs; 2.0 is behind login). The owner compares schemes on their own account as time allows. Until then results say where the rules came from.
4. **Marathi and Hindi text** was written by AI and not reviewed by a native speaker. This does not block anything. The field test (J6) asks Marathi- and Hindi-speaking students about wording and fixes what they find.
5. **Real-scan accuracy** of document reading has only been tested on synthetic documents. Test with a few consented real scans and report the numbers.
6. **Speech recognition** has not been tested with a real microphone in Marathi or Hindi. Test on real Android phones.
7. **Gemini data use and age.** Google's Gemini API terms (checked 2026-12-09):
   - On the free ("unpaid") tier Google uses submitted content to improve its products, human reviewers may read inputs and outputs, and Google says not to submit sensitive or personal information.
   - On the paid tier Google does not use prompts or responses to improve its products.
   - An earlier version of the terms (September 2025) also says the services must not be used in an application directed to, or likely to be accessed by, people under 18. **Re-read the current terms before real students use Gemini.**
   - So: real students' text and documents go to Gemini only on the paid tier, only with consent, and (for understanding) only for students confirmed 18 or over. Everyone else gets the deterministic parser, the form and the offline document reader. These gates apply to **both** the new text understanding and the existing Gemini 3.5 Flash-Lite document extraction (decision 6). J1 adds the gates around the existing extraction (consent text, paid-tier flag, age check, fallback to the offline reader when a gate fails) **without changing the model or the extraction logic**. Any change to the model or the extraction code needs tests and the owner's approval first.
8. **Minors and DPDP.** Many students are under 18. Under India's DPDP Act 2023 a person under 18 is a child and needs verifiable parental or guardian consent. Confirm with the project guide what the demo and any pilot must do.

---

## 6. Browser autofill (Step 8): honest scope

**Reality:** MahaDBT 2.0 and NSP have no public API, require login with OTP, and have CAPTCHA. The live application forms are behind login and have never been opened by this project. So field names and page structure are **unknown** until the owner records them from their own account.

**What it fills from:** only the confirmed draft (section 3): document values the student confirmed and answers the student gave and confirmed (decision 2). Never a `candidate`.

**Rule 8 in `CLAUDE.md` is amended (approved, decision 2):**
> Never scrape MahaDBT, myScheme or NSP. Never log in to any portal for the user. Never handle OTP, CAPTCHA, passwords or declarations. Never press a final Submit. The only allowed portal automation is the user-initiated browser autofill assistant (docs/SPEC_VOICE_ASSISTANT.md, section 6): it runs in the user's own logged-in browser, fills only fields from a confirmed draft that have a verified form-map entry, and stops. No DigiLocker production calls without partner credentials.

**Design (kept as small as possible)**
- Chrome/Edge extension (Manifest V3). Only the official portal domains (the owner confirms the exact ones) and our API. No other permissions.
- Flow: the student logs in themselves → opens the application page → clicks **"Fill this page"** → the extension gets the confirmed draft with a short-lived token → shows a **dry run** (what it would fill) → fills on confirmation → highlights what it filled and lists what it skipped → **stops**. **Undo** restores previous values. One page at a time.
- Fills only fields with `verification != unknown` and a recorded selector. If a field cannot be matched with confidence, it skips and reports. It never guesses.
- **Hard exclusions (automated tests):** password, OTP, CAPTCHA, Aadhaar number, bank account, declaration checkboxes, Save, Submit, Final submit.
- Draft held in memory only and cleared after the fill. Nothing is sent to third parties. A local run log is shown to the student.
- **Built and tested against a local mock portal first** (labelled MOCK). The real portal is touched only for fields the owner has recorded from their own account, starting with the two shared profile maps, with the project guide's agreement, never in bulk and never for other people.

**Cut line:** if time runs short, ship Steps 1 to 7 and the application pack (always works), and show the extension only on the mock portal. A student is still fully helped.

---

## 7. Voice and accessibility

- Voice uses the browser's speech recognition (`useSpeechInput`). Its audio is processed by the browser vendor, accuracy in Marathi varies, and it needs a connection. Say this in the consent text. We never store audio. Today only confirmed values are saved, and that stays true.
- Text is always available, and every voice screen has a text fallback.
- Keep replies short. One question per turn. Offer tap options for choices.
- **Read aloud** (browser speech synthesis, best effort, no new infrastructure) for results and next steps. Marathi voices depend on the device, so test on real phones.
- A dedicated speech provider (for example Bhashini) is optional and later. Only add it if real-phone tests show the browser option is not good enough.
- Large tap targets, readable contrast, keyboard use, and icon plus text (never colour alone). An axe scan is still pending.

---

## 8. Implementation plan (phases)

Order follows the priority: correctness first, then the front door, then documents, then the application. Estimates assume one person plus Claude Code and are rough.

| Phase | Weeks | Deliverables | Acceptance criteria |
|---|---|---|---|
| **J0 Safety baseline** | 0.5 | Back up `local.db`. Owner decides and commits the current uncommitted work. Run the full test suite and record the result. Create a branch for this work | Tests match the audit numbers (backend 1031 passed, vitest 74, Playwright 6) or differences are explained. Backup file exists. Nothing committed without the owner's say-so |
| **J1 Correctness and trust gates** | 1.5 to 2 | `reviewed_by` / `reviewed_on` and the "reviewed / not yet reviewed" label. Automated audit over all published schemes. Level conditions added from quotes for the schemes the audit lists. Gemini data-use gates (`ai_cloud` text, paid-tier flag, age 18+) around **both** text understanding and the existing Gemini 3.5 Flash-Lite document extraction (model and extraction code unchanged). Updated consent text | The audit runs over all 69 schemes and lists every finding. Every scheme shows its review status. Reference personas still pass (196/196, or updated with reasons). No rule value without a quote. Gemini is never called when a gate fails (test) |
| **J2 Conversational front door (Steps 1 to 3)** | 1.5 | "Tell us about yourself" page. Free-form multi-field parser (deterministic) and Gemini understanding with the safeguards. Plausibility checks. Ranking by schemes needing the field. "I don't know". Plain summary of Eligible / Not eligible / Need info. Simplified navigation. Question mode folded in | "13-year-old, third-year BTech" is caught and nothing saved. 0 repeated questions in the persona set. Spoken and typed paths give the same saved answers. For **every** published scheme's personas, the conversation path ends with the same result as the engine on the full profile. Everything passes in mock mode. The form fallback still works |
| **J3 Documents and re-check (Steps 4 to 6)** | 1 | Documents ordered by what they unlock, asked a few at a time. "What changed" after confirmation. Wording audit ("confirmed by you", never "verified") | No document is requested for a scheme the student cannot qualify for. Results visible with zero documents. Every status label follows section 3 |
| **J4 Application preparation (Step 7)** | 2.5 | Layered form maps: `mahadbt_base_profile`, `nsp_otr_base`, plus deltas for the 12 researched schemes. Draft for every published scheme with source and status per field, built only from confirmed values. Scheme-specific missing fields asked in the conversation. PDF application sheet (en/mr), copy buttons, pack ZIP | **Every** published scheme reaches a draft and a PDF pack on the synthetic personas. No field is marked verified without a source. Fields outside a verified map are listed under "You enter this on the portal". For the 12 researched schemes the draft matches a hand-filled correct form. Sensitive fields never stored |
| **J5 Review gate and autofill (Step 8)** | 2.5 (optional, cut line) | Strict review gate. Mock portal. MV3 extension with dry run, undo, exclusions, for the two shared profile maps and the researched schemes. Rule 8 already amended | Exclusion tests pass. Fill works on the mock portal for both base maps and each researched scheme. It never fills a `candidate`. A real-portal trial only per section 6 |
| **J6 Field test and evaluation** | 1 | Evaluation scripts and a user study with 10 to 15 real students | Section 9 results written up honestly, including failures |

**Total about 9 to 10 weeks, 7 of them engineering.** If time is short, cut J5 first (keep the mock demo), then reduce J4's researched-scheme deltas. **Never cut J1 or J6.**

Each phase ends with: tests and linters green, acceptance criteria checked one by one, a short entry in `docs/PROGRESS.md`, and a stop for the owner's review. No phase starts on its own.

---

## 9. Evaluation (student-centred, hand-labelled ground truth, no model training)

| Question | Test | Pass means |
|---|---|---|
| Does it understand students? | 60+ typed and spoken personas in en/mr/hi, including mixed language, in both deterministic and Gemini modes | Wrong saved values = 0 (nothing saves without confirmation). Extraction accuracy per field reported for each mode |
| Does it catch impossible input? | 30 conflicting or impossible statements | Clarification asked every time |
| Does it ask less? | Questions per persona against the profile form | Fewer questions than the form, 0 repeated, 0 irrelevant |
| Is the decision correct? | The 143 reference personas (196 expectations) plus the same personas through the conversation, across all published schemes | Conversation path equals engine result on the full profile |
| Is the audit useful? | J1 audit run over all schemes | Every finding reproducible; level-condition fixes each carry a quote |
| Are documents asked sensibly? | Documents requested against documents truly needed | No document for a scheme the student cannot qualify for |
| Is the draft right? | Every published scheme on synthetic students; hand-filled correct forms for the 12 researched schemes | No unsourced "verified" field; field accuracy reported for the researched schemes |
| Is autofill safe? | Mock-portal tests | Exclusions never touched; skipped fields reported; no `candidate` ever filled |
| Does it help real students? | 10 to 15 students (some Marathi speakers) with consent; optionally a college staff member | Time to know eligibility, time to a prepared application, can the student say what to do next, trust and SUS score, wording problems in Marathi and Hindi, and the problems students actually hit |

Report limits openly: synthetic data is cleaner than real data, the sample is small, and unless the owner signs schemes off, no scheme has been reviewed by a person.

---

## 10. What we will not build

- A general-purpose chatbot or an autonomous agent.
- Server-side submission to any portal, or anything that handles login, OTP, CAPTCHA or declarations.
- Forgery detection claims.
- Reading inboxes.
- A custom speech model, or a speech provider before real-phone tests show the need.
- More dashboards or roles than this journey needs.
- Any claim of "100% accurate" or "officially verified".

---

## 11. Decisions made and what is still needed

**Made:** see section 0.1.

**Still needed from the owner**

| # | Needed | When |
|---|---|---|
| 1 | Commit the current work (about 100 uncommitted files) | Before J0 |
| 2 | **Gemini paid tier:** will billing be enabled? Without it, Gemini stays off for real students (the free tier is for synthetic demos only) | Before J1 closes |
| 3 | ~~Existing Gemini document reading: same gates?~~ **Decided (decision 6):** same safeguards apply; the model and implementation stay unchanged unless tested and approved | J1 |
| 4 | Ask the project guide: DPDP handling for minors, the Gemini under-18 wording, and agreement for an autofill trial on the real portals | Before J2 and before any real-portal trial |
| 5 | Record the field names of the MahaDBT 2.0 applicant profile and the NSP OTR form from your own logged-in accounts (no scraping, one page at a time) | Before J5 |
| 6 | Confirm the assumption in section 0.1: synthetic and gold-skeleton schemes are excluded from "all schemes" | Now |

---

## 12. Risks

| Risk | Effect on students | Mitigation |
|---|---|---|
| Rules not reviewed by a person | A student is told "Eligible" wrongly or misses a scheme | Automated audit over all schemes; honest label on every result; optional owner sign-off |
| Missing level conditions | Wrong verdict for a different education level | Audit lists them; fix from quotes; tests |
| Gemini free-tier data use, and under-18 wording | Students' personal data exposed, or terms breached | Paid tier, consent, age 18+ gate; deterministic fallback; re-read the terms |
| Portal changes or hidden fields | Autofill breaks or fills wrong | Fallback pack; verified fields only; dry run; mock portal |
| "All schemes" read as "all live forms known" | Over-promising to students and examiners | Tiers in section 2A; unknown fields listed as "You enter this on the portal" |
| Wrong value from speech or AI | A wrong application | Candidate chips, confirmation, review gate; only confirmed values reach the draft |
| Marathi speech accuracy | Student gives up | Text fallback; real-phone tests; short prompts |
| Under-18 users | Privacy and legal exposure | Guardian consent step; minimal data; confirm with the guide |
| Scope creep | Project does not finish | Cut line in section 8; "will not build" list |
| Uncommitted work and a single local database | Work or data lost | J0 backup and commit |
