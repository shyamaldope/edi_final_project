# Business flow

> **Status of this description.** The official flow below is taken from SPEC §1. It has
> **not yet been confirmed against the MahaDBT 2.0 user manual** (SPEC asks for that check).
> Before the viva, read the current manual on the official portal and correct any step here.
> We never log in to, scrape or automate MahaDBT (CLAUDE.md rule 8).

## Where we fit

```
Get certificates           OUR PRE-CHECK                       Official process (unchanged)
(Aaple Sarkar / office /   ┌────────────────────────────┐
 DigiLocker)          ───► │ documents read + checked   │ ──► register on MahaDBT 2.0
                           │ eligibility per scheme     │     (Aadhaar OTP)
                           │ what to fix, in what order │ ──► apply + upload documents
                           └────────────────────────────┘ ──► college verifies
                                                          ──► department approves
                                                          ──► DBT payment
```

Today a wrong document (old financial year income certificate, missing caste validity, name
spelt differently on two certificates) is found at the **college or department** step, and the
application is sent back, often after the deadline. We move that check to the **start**, before
the student applies. The output is a pre-check, not a decision:
"Pre-check only. Final verification by the government authority."

## Who uses it and for what

| Role | Problem today | What they do here | Screens |
|---|---|---|---|
| **Student / citizen** | Doesn't know which schemes fit or which document will be rejected | Give consent → upload/photograph documents → confirm the values read → answer a few questions → see per scheme: eligible / eligible but fix documents / not eligible / cannot decide, with the reason and the GR quote → follow the fix-it roadmap → download report + upload pack → apply on the official portal | Documents, Results, Assistant |
| **College scholarship cell** (institute admin) | Must verify hundreds of applications; returns many | Invite students (link), see readiness of students **who consented to share**, filter by problem/category, export CSV, send reminders, see which problems are most common | Institute dashboard |
| **CSC / Aaple Sarkar Seva Kendra operator** | Serves walk-ins with paper and no guidance | Start a session after reading consent aloud, add the citizen's photos, show results, print the checklist, end the session (all data deleted) | Operator mode |
| **Scheme reviewer** | Rules live in long GR PDFs that change | Check AI-extracted drafts against the highlighted GR, approve/edit/reject each rule, publish a version, see changes when a GR changes | Review queue, task |
| **Super admin** | — | Users and roles, platform analytics, run daily jobs | Admin |

## Student journey in detail

1. **Consent** (per purpose: check — required; vault, share with college, reminders — optional).
2. **Capture.** Bad photos are refused before storage with a reason ("too blurry, retake").
3. **Reading.** OCR + classification + field extraction; each value has a confidence and a box
   on the image. Aadhaar is masked to the last 4 digits everywhere.
4. **Confirm.** The student confirms or corrects each value (corrections are marked
   `user_edited`, low trust).
5. **Consistency.** Name/DOB/category/district compared across documents; validity checked
   (financial year, expiry); missing documents listed.
6. **Questions.** Only what documents cannot tell (e.g. admission type, hosteller).
7. **Results** from the rule engine on published schemes, each with the decision trace.
8. **Fix-it roadmap** ordered by how many schemes each step unlocks; **what-if** to try it.
9. **Report / upload pack** (compressed images within portal size limits), then apply on the
   official portal through the scheme's official link.
10. Raw images are deleted after 24 h; the student can export or delete all their data.

## What we deliberately do not do

- Submit applications or talk to MahaDBT / myScheme / DigiLocker production.
- Decide eligibility with an LLM, or show unreviewed AI-extracted rules.
- Invent official values: unknown ones stay `TODO_VERIFY_FROM_GR` and block publishing.
- Share a student's data with their college without that student's consent.
