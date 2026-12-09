# ClearElig — Complete Authentication, Scholarship Coverage & Role-Wise System Audit

**Date:** 2026-12-07  
**Scope:** Workstream 1 (Database & Scholarship Coverage Audit), Workstream 2 (Public Registration & Role-Based Account Creation), Workstream 3 (5-Role Live UI & API Workflow Audit).  
**Database Integrity:** `backend/data/local.db` was preserved (no reset, no deletion of existing users or schemes). Forward-compatible Alembic migration `0014_institution_registration.py` was applied cleanly (`0013 -> 0014`).

---

## A. Scholarship Coverage Audit (Workstream 1 — Read-Only)

### Exact Counts (Verified Against `local.db` & `backend/data/scheme_inventory.yaml`)
1. **Total `Scheme` rows in `schemes` table:** `79` (`127` `SchemeVersion` rows: `77 published`, `40 archived`, `10 needs_review`).
2. **Active / published schemes:** `77` published `SchemeVersion` rows = **`69` real published schemes** + **`8` synthetic fixture schemes** (`syn_*`). Additionally, `2` gold-fixture schemes (`gold_postmatric_sc`, `gold_shahu_maharaj_fee`) exist only as `needs_review` (`0` published versions).
3. **Maharashtra MahaDBT schemes (real published):** `50` (`official_link` on `mahadbt.maharashtra.gov.in`, `state="MH"`).
4. **NSP schemes (real published):** `19` (`official_link` on `scholarships.gov.in`, `state="IN"`).
5. **Central Government schemes (real published):** `19` (all 19 NSP schemes, `scheme_id` prefix `in_`). *(Note: some MahaDBT schemes like `mh_sjsa_goi_post_matric_sc` are centrally sponsored but administered/applied via MahaDBT, so they are counted once under MahaDBT to avoid double-counting.)*
6. **Maharashtra Government schemes outside MahaDBT:** `0` encoded/published in ClearElig.
7. **Education-level breakdown across the 69 real published schemes** *(non-exclusive; derived from `course_level` criteria in `dsl.criteria` — a scheme accepting both UG and PG is counted in each applicable level)*:
   - **School (`pre_matric`, `ssc`):** `4`
   - **Junior College (`hsc`, 11th/12th):** `15`
   - **Undergraduate / Diploma / ITI (`ug`, `diploma`, `iti`):** `36`
   - **Postgraduate / PhD (`pg`, `phd`):** `21`
   - **Unspecified / Any Post-Matric (no `course_level` filter in criteria):** `23`
8. **Verification status:**
   - **Eligibility rules (`dsl.verification.status`):** `69 / 69` real published schemes are `verified` against MahaDBT 1.0 scheme pages / linked GRs / NSP guideline PDFs.
   - **Live application form schemas (`docs/research/FORM_MAPPING_PHASE2A.md`):** `11` published + `1` unpublished (`in_nsp_merit_cum_means_minority`) = `12` **Partially verified** (live MahaDBT 2.0 & NSP OTR submission screens are behind Aadhaar/OTP/CAPTCHA login); `58` published schemes have **Not verified** live form schemas.
9. **Researched in `scheme_inventory.yaml` (`78` total) but NOT encoded (`9`):**
   - `6` `incomplete`: 5 MahaDBT DHE (*Assistance to Meritorious Students - Junior Level*, *Daxshina Adhichatra*, *Research Adhichatra*, *JNU Scholarship*, *Assistance to Meritorious Students - Senior Level*) + 1 NSP (*PM Scholarship for CAPF & Assam Rifles*).
   - `3` `out_of_scope` for Maharashtra: *Ishan Uday NER*, *PM USP J&K/Ladakh*, *NEC Merit NER*.
   - Plus `in_nsp_merit_cum_means_minority` (researched in Phase 2A Batch 3, not currently published in `local.db`).
10. **Duplicate `scheme_id`s:** `0`.
11. **Honest coverage conclusion:** **ClearElig covers a subset**, not all Maharashtra student scholarships (50/55 MahaDBT 1.0 schemes, 19 Central NSP schemes, and 0 schemes outside MahaDBT/NSP such as municipal/university/Zilla Parishad portals).

---

## B. Registration & Role-Based Account Creation (Workstream 2)

- **Student & Citizen Public Registration (`POST /api/auth/register`, `RegisterPage.tsx`):**
  - `RegisterRequest` uses `ConfigDict(extra="forbid")` and `account_type: Literal["student", "citizen"] = "student"`. Backend always assigns `Role.STUDENT`; any `"role"` field in API payloads is rejected with `422`.
- **Public Institute Registration (`POST /api/auth/register-institute`, `0014_institution_registration.py`):**
  - Collects authorized contact person, email, password, institute name, uppercase code, district, address, contact phone (`PhoneStr`), and optional registration/AISHE/UDISE number.
  - Rejects `"role"`/`"status"` manipulation (`extra="forbid"` -> `422`).
  - Creates `User(role=Role.INSTITUTE_ADMIN)` + `Institution(status="pending")` + `InstitutionMember(member_role="admin")` and logs `auth.register_institute`.
- **Pending / Rejected Institute Access Control (`backend/app/api/institute.py`, `InstitutePage.tsx`):**
  - Added `GET /api/institute/status`. `my_institution()` returns `403` (`institution_pending` / `institution_rejected`) on all institute dashboard, CSV export, analytics, invite, reminder, and refresh endpoints when `inst.status != "approved"`.
  - `InstitutePage.tsx` renders a clear Pending/Rejected card without fetching student data.
- **Admin Review & Staff Creation (`backend/app/api/admin.py`, `CollegesPanel.tsx`, `UsersPanel.tsx`):**
  - Added `POST /api/admin/institutions/{id}/review` (`approved` / `rejected`, `super_admin_only`, audited as `admin.institution_approved` / `admin.institution_rejected`).
  - Operator, Reviewer, and Admin accounts are created exclusively by `SUPER_ADMIN` via `POST /api/admin/users` (`UsersPanel.tsx`).

---

## C. Role-Wise Live UI & Security Matrix (Workstream 3)

| Role | Registration / Account Creation | Login | Dashboard | Main Workflows | Permissions | Overall Result |
|---|---|---|---|---|---|---|
| **Student** | **WORKING** (Public Student/Citizen on `/register`, `Role.STUDENT` enforced) | **WORKING** | **WORKING** (`/student`) | **WORKING** (Consent, Profile, Docs, Gemini Extract + Confirm, Results, Schemes, Voice/Text Intake, Apply Draft, Export; Email SMTP verified earlier) | **WORKING** (Blocked from `/admin`, `/institute`, `/operator`, `/reviewer` & APIs) | **WORKING** |
| **Institute** | **WORKING** (Public "Register as Institute" -> `PENDING`) | **WORKING** | **WORKING** (Status card when `pending`/`rejected`; full dashboard after Admin approval) | **WORKING** (Readiness counts, filterable student table, CSV export, analytics, invites, refresh, reminders) | **WORKING** (`pending`/`rejected` blocked with `403`; `/admin` blocked) | **WORKING** |
| **Operator** | **WORKING** (Admin-only via `UsersPanel` / `POST /api/admin/users`) | **WORKING** | **WORKING** (`/operator`) | **WORKING** (Consent-gated CSC walk-in session UI & API) | **WORKING** (Blocked from `/admin`, `/reviewer` & APIs) | **WORKING** |
| **Reviewer** | **WORKING** (Admin-only via `UsersPanel` / `POST /api/admin/users`) | **WORKING** | **WORKING** (`/reviewer`) | **WORKING** (Review queue, rule-level review tasks, GR upload) | **WORKING** (Blocked from `/admin`, `/operator` & APIs) | **WORKING** |
| **Admin** | **WORKING** (Admin-only via `POST /api/admin/users`) | **WORKING** | **WORKING** (`/admin`) | **WORKING** (Overview analytics, Users & Roles creation, Institute Approve/Reject + linking, Monitoring, Schemes & versions) | **WORKING** (`super_admin_only` enforced on all admin endpoints) | **WORKING** |

---

## D. Automated & Live Verification Results
- **Backend:** `ruff check app tests` clean; `mypy app` (138 files) clean; `pytest -q` (`NOTIFIER=console`) **1021 passed, 3 skipped**, including `tests/test_registration_roles.py` and `tests/test_auth.py` (20 passed).
- **Frontend:** `tsc --noEmit` clean; `eslint .` clean; `vitest run` **69 passed** across 14 files.
- **Live Browser (`http://localhost:5173`):** Verified full Student, Pending Institute -> Admin Approve -> Approved Institute, Operator, Reviewer, and Admin workflows and cross-role route protections.
