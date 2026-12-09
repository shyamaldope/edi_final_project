# Phase 2A: Official Scheme Application Form Research (Batch 1)

**Verification date:** 2026-12-07  
**Scope:** Research and documentation only for the planned **Conversational Voice-to-Application Auto-Fill** feature. No rules, scheme data, workflows, or database records were modified.

---

## 1. Portal Integration & Verification Summary

| Portal | Official URL | Integration / API Status | Verification Classification |
|---|---|---|---|
| **National Scholarship Portal (NSP)** | `https://scholarships.gov.in/` | No public application auto-fill or submission API. Requires **One Time Registration (OTR)**, mobile OTP, Aadhaar/EID, and biometric face authentication via NSP OTR App + Aadhaar Face RD. Only prefilled draft + guided manual transfer is possible. | **Partially verified** (official guidelines/OTR documentation verified; live application form behind OTR login) |
| **MahaDBT (`1.0` / `2.0`)** | `https://mahadbt.maharashtra.gov.in/` (`mahadbt2.maharashtra.gov.in`) | No public application auto-fill or submission API. Requires Aadhaar-linked registration, mobile/email OTP, CAPTCHA, and 100% Applicant Profile completion before scheme application. Only prefilled draft + guided manual transfer is possible. | **Partially verified** (official scheme pages and MahaDBT Applicant Profile tabs verified; live scheme submission screens behind login) |

---

## 2. Batch 1 Scheme-Wise Research & Field Mapping

### Scheme 1 (School-level): `in_nsp_pwd_pre_matric`
- **Scheme Name:** Pre-Matric Scholarship for Students with Disabilities
- **Department / Portal:** Department of Empowerment of Persons with Disabilities (DEPwD) / NSP (`https://scholarships.gov.in/`)
- **Verification Status:** **Partially verified** (official DEPwD guidelines & NSP OTR/application docs verified on 2026-12-07; live authenticated OTR form not accessed)
- **Official Sources:**
  - `https://scholarships.gov.in/` (NSP portal & OTR guidelines)
  - `https://depwd.gov.in/` (DEPwD Pre-Matric Scholarship for Students with Disabilities guidelines)

| Official Form Section & Field | ClearElig Existing Field | Status | Proposed Handling |
|---|---|---|---|
| OTR ID / Registration | `otr_number` (`APP_ONLY_SPECS`) | Available | Keep in `portal_readiness` section |
| Full Name (as per Aadhaar/UDID) | `User.full_name` / doc `name` | Available | Prefer confirmed document `name` |
| Date of Birth, Gender, Category | `date_of_birth`, `gender`, `category` | Available | Profile / confirmed Aadhaar & Caste cert |
| Aadhaar / EID Number | `aadhaar_last4` (masked) | Partial (masked) | **Do not store full Aadhaar**; guide student to enter on NSP |
| Parent/Guardian Name & Annual Family Income | `father_name`, `annual_family_income` | Available | Profile / confirmed Income certificate |
| UDID Card / Enrollment No., Disability Type & % | `disability_percentage` | Partial | Add optional `udid_number` & `disability_type` (`APP_ONLY_SPECS`) + UDID consent reminder |
| Current Class (9 or 10), School Name, State/District, UDISE Code | `course_level`, `school_class`, `institution_name`, `district` | Partial | Add optional `udise_code` (`APP_ONLY_SPECS`) |
| Previous Year Marks | `previous_marks_percentage` | Available | Profile / confirmed Marksheet |
| Bank Account No., IFSC, Aadhaar Seeding | `bank_aadhaar_seeded` | Partial | **Do not store bank account numbers** unless explicitly needed; guide manual entry |
| Mandatory Documents: Photo, UDID/Disability Cert, Income Cert, Marksheet, Bank Passbook | `disability_certificate`, `income_certificate`, `bonafide_certificate`, `marksheet` | Partial | Add optional photo/bank passbook readiness checklist item |

---

### Scheme 2 (11th/12th-level): `mh_school_open_merit_junior`
- **Scheme Name:** Open Merit Scholarships in Junior College
- **Department / Portal:** School Education and Sports Department / MahaDBT (`https://mahadbt.maharashtra.gov.in/SchemeData/SchemeData?str=E9DDFA703C38E51AD2BE9F3A5300828BE4EFF8979CAC37F89BF462A7353CD060`)
- **Verification Status:** **Partially verified** (official MahaDBT scheme page & MahaDBT Applicant Profile tabs verified on 2026-12-07; live MahaDBT 2.0 submission form behind login)
- **Official Sources:**
  - `https://mahadbt.maharashtra.gov.in/SchemeData/SchemeData?str=E9DDFA703C38E51AD2BE9F3A5300828BE4EFF8979CAC37F89BF462A7353CD060`
  - `https://mahadbt.maharashtra.gov.in/` (MahaDBT Applicant Profile workflow)

| Official Form Section & Field | ClearElig Existing Field | Status | Proposed Handling |
|---|---|---|---|
| Personal Info: Name, DOB, Age, Gender, Email, Mobile, Marital Status | `name`, `date_of_birth`, `age`, `gender`, `User.email`, `marital_status` | Partial | `mobile` not collected in ClearElig; guide student on Aadhaar-linked mobile |
| Caste / Domicile / Income Tabs (Yes/No + Aaple Sarkar Barcode / Cert No.) | `category`, `domicile_state`, `annual_family_income`, `certificate_number` | Partial | Reuse confirmed `certificate_number`; guide barcode entry if applicable |
| Address Info (Permanent & Current District/Taluka/Village/Pin) | `district` | Partial | Add optional `taluka` and `pincode` (`APP_ONLY_SPECS`) |
| Parent/Guardian Name & Occupation | `father_name` | Partial | Add optional `parent_occupation` (`APP_ONLY_SPECS`) |
| Academic Info: SSC (10th) Board, Passing Year, % (first attempt >= 60%), Current Class (11th/12th), Stream, Junior College Name | `school_board`, `last_exam_passing_year`, `ssc_percentage`, `course_level`, `course_year`, `course_stream`, `institution_name` | Available | All covered in ClearElig personalized profile |
| Bank Details (Account No., IFSC, Aadhaar-seeded) | `bank_aadhaar_seeded` | Partial | Guide manual entry on MahaDBT (avoid storing raw bank account numbers) |
| Mandatory Document: SSC Marksheet | `marksheet` | Available | Confirmed SSC marksheet |

---

### Scheme 3 (Undergraduate): `mh_dte_shahu_fee_ebc`
- **Scheme Name:** Rajarshi Chhatrapati Shahu Maharaj Shikshan Shulkh Shishyavrutti Yojna (EBC) - Technical Education
- **Department / Portal:** Directorate of Technical Education (DTE) / MahaDBT (`https://mahadbt.maharashtra.gov.in/SchemeData/SchemeData?str=E9DDFA703C38E51A7F4D327BDEB7125DE0BA4AE1C51180C272281017EBEF6F7C`)
- **Verification Status:** **Partially verified** (official MahaDBT scheme page & DTE document list verified on 2026-12-07; live MahaDBT 2.0 submission form behind login)
- **Official Sources:**
  - `https://mahadbt.maharashtra.gov.in/SchemeData/SchemeData?str=E9DDFA703C38E51A7F4D327BDEB7125DE0BA4AE1C51180C272281017EBEF6F7C`

| Official Form Section & Field | ClearElig Existing Field | Status | Proposed Handling |
|---|---|---|---|
| MahaDBT Applicant Profile (Personal, Address, Bank, Domicile, Income <= ₹8L) | `name`, `date_of_birth`, `gender`, `district`, `domicile_state`, `annual_family_income`, `bank_aadhaar_seeded` | Partial | Same MahaDBT base profile mapping + `taluka`/`pincode` (`APP_ONLY_SPECS`) |
| Technical Course & Admission Details (Degree, Stream, Year, Sem, Institute, CAP vs Management, Professional) | `degree_name`, `course_stream`, `course_year`, `current_semester`, `institution_name`, `institution_type`, `admission_type`, `is_professional_course` | Available | Fully covered in ClearElig UG Engineering profile |
| Family Child-Count Undertaking (<= 2 beneficiaries in family) | `among_first_two_children` | Available | Covered in ClearElig profile |
| Academic Continuity (Gap years, Failures/ATKT, Previous Marks) | `gap_years`, `failures_in_course`, `previous_marks_percentage` | Available | Covered in ClearElig profile |
| Mandatory Documents: Marksheet (10th/12th/prev), Domicile, Income Cert, Family Declaration, CAP Allotment Letter | `marksheet`, `domicile_certificate`, `income_certificate`, `family_declaration`, `cap_allotment_letter` | Available | All 5 mapped in ClearElig `required_documents` |
| Additional Portal Proofs: Fee Receipt / Bonafide, Attendance Cert (for renewals) | `bonafide_certificate`, `fee_receipt` | Partial | Highlight in guided transfer checklist for renewal/college verification |

---

### Scheme 4 (Postgraduate): `mh_dhe_eklavya`
- **Scheme Name:** Eklavya Scholarship
- **Department / Portal:** Directorate of Higher Education (DHE) / MahaDBT (`https://mahadbt.maharashtra.gov.in/SchemeData/SchemeData?str=E9DDFA703C38E51A1655B141877065672B6A562E1EC5891E6D5A884AC6702F5D`)
- **Verification Status:** **Partially verified** (official MahaDBT scheme page & DHE document/eligibility rules verified on 2026-12-07; live MahaDBT 2.0 submission form behind login)
- **Official Sources:**
  - `https://mahadbt.maharashtra.gov.in/SchemeData/SchemeData?str=E9DDFA703C38E51A1655B141877065672B6A562E1EC5891E6D5A884AC6702F5D`

| Official Form Section & Field | ClearElig Existing Field | Status | Proposed Handling |
|---|---|---|---|
| MahaDBT Applicant Profile (Personal, Address, Bank, Domicile in MH, Income <= ₹75,000) | `name`, `date_of_birth`, `gender`, `district`, `domicile_state`, `annual_family_income`, `bank_aadhaar_seeded` | Partial | Same MahaDBT base profile mapping |
| PG Course & University in Maharashtra (`course_mode = regular`, `institution_in_maharashtra = true`) | `pg_course`, `course_stream`, `course_mode`, `institution_name`, `university`, `institution_in_maharashtra` | Available | Covered in ClearElig PG profile |
| Qualifying Graduation Details (`previous_degree`, `graduation_percentage` >= 60% Arts/Com/Law/Edu or >= 70% Science) | `previous_degree`, `graduation_percentage` | Available | Covered in ClearElig PG profile |
| Employment & Other Scholarship Status | `in_full_time_employment`, `availing_other_scholarship` | Available | Covered in ClearElig profile |
| Mandatory Documents: Income Cert, Graduation Marksheet, Domicile Cert (+ PG Bonafide/Admission Receipt, Declaration) | `income_certificate`, `marksheet`, `domicile_certificate` | Available | Core 3 in `required_documents`; note PG bonafide/fee receipt in guided transfer |

---

## 3. Key Architectural Takeaways for Conversational Voice-to-Application Auto-Fill
1. **Portal-level profile reuse:** MahaDBT schemes share a common 5-tab Applicant Profile (`Personal`, `Address`, `Other`, `Academic`, `Bank`) plus scheme-specific questions/documents; NSP schemes share `OTR` + scheme-specific sections. A reusable `portal_base_mapping` + `scheme_overrides` architecture avoids duplicating 69 separate forms.
2. **Sensitive field boundary:** ClearElig should **not** store full Aadhaar numbers or raw bank account numbers; those remain manual student entries during guided portal hand-off.
3. **Recommended Next Batch (Batch 2):**
   - `mh_sjsa_goi_post_matric_sc` (MahaDBT SJSA — SC Post-Matric, Caste Validity & Freeship vs. Scholarship)
   - `mh_obc_post_matric` (MahaDBT OBC Welfare — Non-Creamy Layer Certificate + Caste Validity)
   - `in_nsp_csss` (NSP Ministry of Education — PM-USP CSSS, Class 12 Board Roll No & Merit list)
   - `mh_dte_panjabrao_hostel` (MahaDBT DTE — Hostel Maintenance Allowance, hostel/rent & marginal landholder/labour proofs)

---

## 4. Batch 2 Scheme-Wise Research & Field Mapping (Verified `2026-12-07`)

> **Verification boundary:** All 4 Batch 2 schemes are classified as **Partially verified**. Official scheme pages, eligibility criteria, conditional document rules, and general portal profile/OTR structures were verified from `mahadbt.maharashtra.gov.in`, `scholarships.gov.in`, and `education.gov.in`, whereas live scheme-specific submission screens on **MahaDBT 2.0** and **NSP OTR** remain behind Aadhaar/OTP/CAPTCHA login and were **not** accessed.

---

### Scheme 5: `mh_sjsa_goi_post_matric_sc`
- **Scheme Name:** Government of India Post-Matric Scholarship (SC / Neo-Buddhist)
- **Department / Portal:** Social Justice and Special Assistance (SJSA) / MahaDBT
- **Official Source URL:** `https://mahadbt.maharashtra.gov.in/SchemeData/SchemeData?str=E9DDFA703C38E51ACE99921E698B1EE85995B38445F14746E1B0DD7E66FFF88B`
- **Verification Status:** **Partially verified** (official MahaDBT SJSA scheme page verified on 2026-12-07; live submission form behind MahaDBT login)
- **Portal Reuse:** Reuses `mahadbt_base_profile` (5-tab Applicant Profile: Personal, Address, Other, Academic, Bank).

| Source Basis | Form Section / Requirement | ClearElig Existing Field / Doc | Status | Proposed Handling |
|---|---|---|---|---|
| **Inferred (MahaDBT Base Profile)** | Personal, Address, Aadhaar-seeded Bank (NPCI), Mobile, Email | `name`, `date_of_birth`, `gender`, `district`, `User.email`, `bank_aadhaar_seeded` | Partial | Reuse MahaDBT base mapping; add `taluka`, `pincode`; Aadhaar/Bank entered manually on portal |
| **Verified (Scheme Page)** | SC / Neo-Buddhist Caste Category + Maharashtra SDO/Dy. Collector Caste Certificate | `category`, `domicile_state`, `caste_certificate` | Available | Covered in ClearElig profile & docs |
| **Verified (Scheme Page, Conditional)** | **Caste Validity Certificate** — mandatory **only for Professional Courses** (`is_professional_course = true`) | `is_professional_course`, `has_caste_validity`, `caste_validity_certificate` | Partial | Currently optional in `required_documents`; enforce conditional prompt when `is_professional_course = true` |
| **Verified (Scheme Page)** | Tahsildar Family Income Certificate (<= ₹2.5L), Passed SSC, Previous Marksheet | `annual_family_income`, `passed_ssc`, `income_certificate`, `marksheet` | Available | Covered in ClearElig |
| **Verified (Scheme Page)** | College Admission Receipt / Bonafide, CAP Allotment (if applicable), Leaving Cert (TC) | `cap_allotment_letter`, `bonafide_certificate`, `school_leaving_certificate` | Partial | Include TC, Bonafide & CAP in scheme-specific guided checklist |
| **Verified (Scheme Page, Conditional)** | Gap Certificate / Self-Declaration (if gap), Hostel Certificate (if hosteller) | `gap_years`, `is_hosteller`, `gap_certificate`, `hostel_certificate` | Available | Conditional prompts already supported via `gap_years` & `is_hosteller` |
| **Login-Protected (Unverified)** | Live MahaDBT 2.0 SJSA scheme-specific form questions (e.g., Freeship vs GOI radio/hostel dates) | — | Unverified | Mark for post-login schema check when authorized test access is available |

---

### Scheme 6: `mh_obc_post_matric`
- **Scheme Name:** Post Matric Scholarship to OBC Students
- **Department / Portal:** VJNT, OBC and SBC Welfare Department / MahaDBT
- **Official Source URL:** `https://mahadbt.maharashtra.gov.in/SchemeData/SchemeData?str=E9DDFA703C38E51AB02E984835E89FEFDB316E301CE6A991F41C5D42B01A7D7E`
- **Verification Status:** **Partially verified** (official MahaDBT OBC Welfare scheme page verified on 2026-12-07; live submission form behind MahaDBT login)
- **Portal Reuse:** Reuses `mahadbt_base_profile` (Personal, Address, Other, Academic, Bank).

| Source Basis | Form Section / Requirement | ClearElig Existing Field / Doc | Status | Proposed Handling |
|---|---|---|---|---|
| **Inferred (MahaDBT Base Profile)** | Personal, Address, Aadhaar-seeded Nationalized Bank (NPCI), Mobile, Email | `name`, `date_of_birth`, `gender`, `district`, `User.email`, `bank_aadhaar_seeded` | Partial | Reuse MahaDBT base mapping; keep bank/Aadhaar manual on portal |
| **Verified (Scheme Page)** | OBC Caste Certificate + **Valid Non-Creamy Layer (NCL) Certificate** | `category`, `caste_certificate`, `non_creamy_layer_certificate` | Partial | **Gap in `required_documents`:** `mh_obc_post_matric` currently checks `caste_certificate` & `caste_validity_certificate` (optional) — add `non_creamy_layer_certificate` to future guided checklist! |
| **Verified (Scheme Page, Conditional)** | **Caste Validity Certificate** — mandatory for Professional Degree / PG courses | `is_professional_course`, `caste_validity_certificate` | Available | Conditional prompt when `is_professional_course = true` |
| **Verified (Scheme Page)** | Family Income Cert, **Ration Card** (child count), **Parents' Declaration**, Leaving Cert (TC), Marksheets | `annual_family_income`, `among_first_two_children`, `income_certificate`, `ration_card`, `family_declaration`, `school_leaving_certificate`, `marksheet` | Available | All mapped in ClearElig |
| **Verified (Scheme Page, Conditional)** | CAP Letter / Fee Receipt / Bonafide; **Gap Cert** (if gap); **Father's Death Cert** (if father deceased) | `admission_type`, `gap_years`, `gap_certificate`, `father_death_certificate` | Partial | Add optional conditional question `father_deceased` (`APP_ONLY_SPECS`) to avoid unnecessary prompts |
| **Login-Protected (Unverified)** | Live MahaDBT 2.0 OBC Welfare scheme-specific fields | — | Unverified | Behind MahaDBT login |

---

### Scheme 7: `in_nsp_csss`
- **Scheme Name:** PM-USP Central Sector Scheme of Scholarship for College and University Students (CSSS)
- **Department / Portal:** Ministry of Education, Dept. of Higher Education / NSP
- **Official Source URLs:**
  - `https://scholarships.gov.in/`
  - `https://scholarships.gov.in/public/schemeGuidelines/CSSS_GUIDLINES_07022024_updated.pdf`
  - `https://www.education.gov.in`
- **Verification Status:** **Partially verified** (official NSP guideline PDF & OTR process verified on 2026-12-07; live authenticated NSP OTR application screens behind login)
- **Portal Reuse:** Reuses `nsp_otr_base` (14-digit OTR ID, Aadhaar/EID, Face RD auth, Bank DBT).

| Source Basis | Form Section / Requirement | ClearElig Existing Field / Doc | Status | Proposed Handling |
|---|---|---|---|---|
| **Inferred (NSP OTR Base)** | 14-digit OTR Number, Aadhaar/EID, Aadhaar-seeded Bank Passbook, Mobile | `otr_number`, `aadhaar_last4`, `bank_aadhaar_seeded` | Partial | Reuse `nsp_otr_base`; Aadhaar/bank remain manual on NSP |
| **Verified (Guideline PDF)** | Class 12 Board Name, **Board Roll No.**, Passing Year, Stream, **>=80th Percentile** | `school_board`, `hsc_percentage`, `course_stream`, `last_exam_passing_year` | Partial | **Missing:** `hsc_roll_number` (`APP_ONLY_SPECS`) needed on NSP to match state board merit list; add note on >=80th percentile |
| **Verified (Guideline PDF)** | Regular UG/PG Enrollment (no gap/drop after 12th, no distance/diploma), Recognised College | `course_level`, `course_mode`, `institution_recognised`, `gap_years` | Available | Covered in ClearElig |
| **Verified (Guideline PDF)** | Family Income <= ₹4.5L, Not availing other scholarship/fee waiver, Income Cert, Class 12 Marksheet | `annual_family_income`, `availing_other_scholarship`, `income_certificate`, `marksheet` | Available | Covered in ClearElig |
| **Verified (Guideline PDF, Conditional)** | Caste/Category Cert (if SC/ST/OBC), Disability Cert (if PwD >=40%), Renewal: >=50% marks & 75% attendance | `category`, `disability_percentage` | Partial | Surface renewal conditions in guided checklist |
| **Login-Protected (Unverified)** | Live NSP OTR CSSS form fields (e.g., exact Board Roll No format & institute AISHE lookup) | — | Unverified | Behind NSP OTR login |

---

### Scheme 8: `mh_dte_panjabrao_hostel`
- **Scheme Name:** Dr Panjabrao Deshmukh Vastigruh Nirvah Bhatta Yojna (DTE)
- **Department / Portal:** Directorate of Technical Education (DTE) / MahaDBT
- **Official Source URL:** `https://mahadbt.maharashtra.gov.in/SchemeData/SchemeData?str=E9DDFA703C38E51A3D30C2CB15631E4E31F4E2AFF5E4258B33E89887D583052E`
- **Verification Status:** **Partially verified** (official MahaDBT DTE scheme page verified on 2026-12-07; live MahaDBT 2.0 submission form behind login)
- **Portal Reuse:** Reuses `mahadbt_base_profile` + shares DTE technical-course fields with `mh_dte_shahu_fee_ebc`.

| Source Basis | Form Section / Requirement | ClearElig Existing Field / Doc | Status | Proposed Handling |
|---|---|---|---|---|
| **Inferred (MahaDBT Base + DTE)** | Personal, Address, Bank (NPCI), Domicile, Technical Course, CAP Allotment, Marksheets, Attendance (>=50%), <=2 Children Undertaking | `domicile_state`, `course_level`, `admission_type`, `among_first_two_children`, `gap_years`, `marksheet`, `domicile_certificate`, `cap_allotment_letter`, `family_declaration` | Available | Shared directly with `mh_dte_shahu_fee_ebc` |
| **Verified (Scheme Page, Conditional)** | **Parent Category:** Registered Labourer (*Kamgar*) **OR** Marginal Landholder (*Alpabhudharak* Farmer) **OR** General Income <= ₹8L | `annual_family_income`, `income_certificate` | Partial | **Missing:** `parent_registered_labour` & `parent_marginal_landholder` booleans (`APP_ONLY_SPECS`) + conditional document prompts (Labour Cert / Alpabhudharak Cert vs Income Cert) |
| **Verified (Scheme Page, Conditional)** | **Hostel / Accommodation Type:** Govt/Institute Hostel Receipt **OR** Private Hostel / PG **Rent / Leave & License Agreement** | `is_hosteller`, `hostel_certificate` | Partial | **Missing:** `hostel_accommodation_type` (`govt_institute` vs `private_rented`) so guided checklist asks for Rent Agreement when private/PG |
| **Login-Protected (Unverified)** | Live MahaDBT 2.0 DTE Hostel scheme-specific screen (hostel address, warden/owner details, allowance tier) | — | Unverified | Behind MahaDBT login |

---

### 5. Recommended Next Batch (Batch 3)
1. `mh_tdd_goi_post_matric_st` (MahaDBT TDD — Tribal Development ST Post-Matric)
2. `mh_vjnt_post_matric` (MahaDBT OBC/VJNT Welfare — VJNT Post-Matric)
3. `mh_dhe_shahu_fee_ebc` (MahaDBT DTE/DHE comparison — DHE Shahu EBC non-technical courses)
4. `in_nsp_merit_cum_means_minority` (NSP Ministry of Minority Affairs — Merit-cum-Means Professional/Technical)

---

## 6. Batch 3 Scheme-Wise Research & Field Mapping (Verified `2026-12-07`)

> **Verification boundary:** All 4 Batch 3 schemes are classified as **Partially verified**. Official scheme pages, GR PDFs (`6.pdf`, `29.pdf`, `24.pdf`), Ministry of Minority Affairs / NSP guidelines, and general portal profile/OTR structures were verified on `2026-12-07`, while live authenticated submission screens on **MahaDBT 2.0** and **NSP OTR** remain behind Aadhaar/OTP/CAPTCHA login and were **not** inspected. Note: `in_nsp_merit_cum_means_minority` is **not** currently among ClearElig's 69 published schemes (ClearElig currently publishes MahaDBT minority schemes such as `mh_minority_professional_dte` and `mh_minority_dhe_part2`).

---

### Scheme 9: `mh_tdd_goi_post_matric_st`
- **Scheme Name:** Post Matric Scholarship Scheme (Government Of India) for Scheduled Tribe students
- **Department / Portal:** Tribal Development Department (TDD) / MahaDBT
- **Official Source URLs:**
  - `https://mahadbt.maharashtra.gov.in/SchemeData/SchemeData?str=E9DDFA703C38E51A668ED132B54E2162E54C475F826D85C79DA948301E5F7772`
  - `https://mahadbt.maharashtra.gov.in/PDF/6.pdf`
- **Verification Status:** **Partially verified** (official MahaDBT TDD page & GR `6.pdf` verified on 2026-12-07; live MahaDBT 2.0 form behind login)
- **Portal Reuse:** Reuses `mahadbt_base_profile` (5-tab Applicant Profile) and mirrors `mh_sjsa_goi_post_matric_sc` structure.

| Source Basis | Form Section / Requirement | ClearElig Existing Field / Doc | Status | Proposed Handling |
|---|---|---|---|---|
| **Inferred (MahaDBT Base Profile)** | Personal, Address, Aadhaar-seeded Bank (NPCI), Mobile, Email, Current Admission/Bonafide & Fee Receipt | `name`, `date_of_birth`, `gender`, `district`, `User.email`, `bank_aadhaar_seeded`, `bonafide_certificate`, `fee_receipt` | Partial | Reuse `mahadbt_base_profile`; keep Aadhaar/bank manual on portal |
| **Verified (Scheme Page & GR 6.pdf)** | ST Caste Category + Maharashtra Competent Authority Caste Certificate (acts as domicile proof) | `category`, `caste_certificate` | Available | Covered in ClearElig |
| **Verified (Scheme Page)** | Tahsildar Income Certificate (<= ₹2,50,000), Passed SSC, Previous Year's Marksheet | `annual_family_income`, `passed_ssc`, `income_certificate`, `marksheet` | Available | Covered in ClearElig |
| **Verified (Scheme Page, Conditional)** | **Caste Validity Certificate** — mandatory **only if Professional Course is selected** (`is_professional_course = true`) | `is_professional_course`, `has_caste_validity`, `caste_validity_certificate` | Partial | Enforce conditional mandatory prompt when `is_professional_course = true` |
| **Login-Protected (Unverified)** | Live MahaDBT 2.0 TDD scheme-specific questions | — | Unverified | Behind MahaDBT login |

---

### Scheme 10: `mh_vjnt_post_matric`
- **Scheme Name:** Post Matric Scholarship to VJNT Students
- **Department / Portal:** VJNT, OBC and SBC Welfare Department / MahaDBT
- **Official Source URLs:**
  - `https://mahadbt.maharashtra.gov.in/SchemeData/SchemeData?str=E9DDFA703C38E51AFD83FFC8C5199983E26D3BE9645241F26E1947ED73B2823D`
  - `https://mahadbt.maharashtra.gov.in/PDF/29.pdf`
- **Verification Status:** **Partially verified** (official MahaDBT VJNT page & GR `29.pdf` verified on 2026-12-07; live MahaDBT 2.0 form behind login)
- **Portal Reuse:** Reuses `mahadbt_base_profile` and shares the exact VJNT/OBC/SBC Welfare structure of `mh_obc_post_matric`.

| Source Basis | Form Section / Requirement | ClearElig Existing Field / Doc | Status | Proposed Handling |
|---|---|---|---|---|
| **Inferred (MahaDBT Base Profile)** | Personal, Address, Aadhaar-seeded Bank, CAP Letter & Fee Receipt | `name`, `date_of_birth`, `gender`, `district`, `bank_aadhaar_seeded`, `cap_allotment_letter`, `fee_receipt` | Partial | Reuse `mahadbt_base_profile` |
| **Verified (Scheme Page & GR 29.pdf)** | VJNT Caste Certificate (SDO/Dy. Collector, also acts as domicile), Income Cert, Marksheets, TC (`school_leaving_certificate`), Ration Card, Parents' Declaration | `category`, `caste_certificate`, `income_certificate`, `marksheet`, `school_leaving_certificate`, `ration_card`, `family_declaration`, `among_first_two_children` | Available | Fully covered in ClearElig |
| **Verified (Scheme Page, Conditional)** | **Caste Validity Certificate** (mandatory for Professional Degree/PG); **Gap Cert** (if gap); **Death Cert** (if father/guardian deceased) | `is_professional_course`, `caste_validity_certificate`, `gap_years`, `gap_certificate`, `father_death_certificate` | Partial | Reuse `father_deceased` conditional question identified in Batch 2 |
| **Note (Institutional Scrutiny)** | **Non-Creamy Layer (NCL) Certificate** is routinely requested during college-level VJNT scrutiny even where MahaDBT scheme page emphasises Caste + Caste Validity | `non_creamy_layer_certificate` | Advisory | Surface as an advisory college-verification reminder for VJNT |
| **Login-Protected (Unverified)** | Live MahaDBT 2.0 VJNT scheme-specific screen | — | Unverified | Behind MahaDBT login |

---

### Scheme 11: `mh_dhe_shahu_fee_ebc`
- **Scheme Name:** Rajarshi Chhatrapati Shahu Maharaj Shikshan Shulkh Shishyavrutti Scheme (DHE)
- **Department / Portal:** Directorate of Higher Education (DHE) / MahaDBT
- **Official Source URLs:**
  - `https://mahadbt.maharashtra.gov.in/SchemeData/SchemeData?str=E9DDFA703C38E51AA86467549C6E0CFFDFD61E992C8610ED352EC9DEF886C9CD`
  - `https://mahadbt.maharashtra.gov.in/PDF/24.pdf`
- **Verification Status:** **Partially verified** (official MahaDBT DHE page & GR `24.pdf` verified on 2026-12-07; live MahaDBT 2.0 form behind login)
- **Portal Reuse:** Reuses `mahadbt_base_profile` and contrasts cleanly with `mh_dte_shahu_fee_ebc` (DHE covers non-technical Arts/Commerce/Science + DHE-regulated Law/B.Ed/B.P.Ed CAP courses; DTE covers technical/engineering).

| Source Basis | Form Section / Requirement | ClearElig Existing Field / Doc | Status | Proposed Handling |
|---|---|---|---|---|
| **Inferred (MahaDBT Base Profile)** | Personal, Address, Aadhaar-seeded Bank, Ration Card, College Fee Receipt / Bonafide | `name`, `date_of_birth`, `district`, `bank_aadhaar_seeded`, `ration_card`, `fee_receipt`, `bonafide_certificate` | Partial | Reuse `mahadbt_base_profile` |
| **Verified (Scheme Page & GR 24.pdf)** | MH Domicile (or Karnataka border resident), Income <= ₹8L, <=2 children undertaking, Regular/Recognised course, Failures/Gap rules | `domicile_state`, `karnataka_border_resident`, `annual_family_income`, `among_first_two_children`, `course_mode`, `institution_recognised`, `failures_in_course`, `gap_years` | Available | All covered in ClearElig |
| **Verified (Scheme Page)** | Mandatory Docs: 10th onwards Marksheets, Domicile Cert, Income Cert, Two-Children Family Declaration, Attendance Cert | `marksheet`, `domicile_certificate`, `income_certificate`, `family_declaration`, `attendance_certificate` | Available | All mapped in ClearElig |
| **Verified (Scheme Page, Conditional)** | **CAP Allotment Letter** — required **only for DHE professional courses** (e.g., Law, B.Ed, B.P.Ed), not general BA/BSc/BCom; **Gap Cert** (if gap); **Previous Application ID** (for renewals) | `cap_allotment_letter`, `gap_certificate` | Partial | Add optional `previous_mahadbt_application_id` (`APP_ONLY_SPECS`) for renewals; gate CAP letter prompt on professional/CAP courses |
| **Login-Protected (Unverified)** | Live MahaDBT 2.0 DHE scheme-specific screen | — | Unverified | Behind MahaDBT login |

---

### Scheme 12: `in_nsp_merit_cum_means_minority`
- **Scheme Name:** Merit-cum-Means (MCM) Scholarship for Professional and Technical Courses CS (Minorities)
- **Department / Portal:** Ministry of Minority Affairs / NSP
- **ClearElig Catalogue Status:** **Not currently published** in `local.db` (ClearElig currently publishes MahaDBT minority schemes: `mh_minority_professional_dte`, `mh_minority_dhe_part2`, `mh_minority_professional_dmer`, `mh_minority_professional_mcaer`).
- **Official Source URLs:**
  - `https://www.scholarships.gov.in`
  - `https://www.minorityaffairs.gov.in`
- **Verification Status:** **Partially verified** (official Ministry of Minority Affairs / NSP eligibility & document guidelines verified on 2026-12-07; live authenticated NSP OTR form behind login)
- **Portal Reuse:** Reuses `nsp_otr_base` (14-digit OTR ID, Aadhaar/EID, Face RD auth, Aadhaar-seeded Bank DBT).

| Source Basis | Form Section / Requirement | ClearElig Existing Field / Doc | Status | Proposed Handling |
|---|---|---|---|---|
| **Inferred (NSP OTR Base)** | 14-digit OTR ID, Aadhaar/EID, Aadhaar-seeded Bank Passbook/Cancelled Cheque | `otr_number`, `aadhaar_last4`, `bank_aadhaar_seeded` | Partial | Reuse `nsp_otr_base`; Aadhaar/bank remain manual on NSP |
| **Verified (MOMA / NSP Guidelines)** | Notified Minority Community (Muslim, Christian, Sikh, Buddhist, Jain, Parsi), Self-declaration if >=18 else parent-certified | `minority_community`, `age` | Available | ClearElig already has `minority_community` |
| **Verified (MOMA / NSP Guidelines)** | Technical/Professional UG or PG course, >=50% marks in previous final exam, Income <= ₹2.5L | `is_professional_course`, `course_level`, `previous_marks_percentage`, `annual_family_income` | Available | All covered in ClearElig |
| **Verified (MOMA / NSP Guidelines)** | Docs: Photo, **Institution Verification Form** (signed/stamped by Head), Income Cert, Minority Declaration, Marksheet (>=50%), Admission/Allotment Letter, Current Fee Receipt | `income_certificate`, `marksheet`, `admission_letter`, `fee_receipt`, `bonafide_certificate` | Partial | Add `institution_verification_form` checklist note for NSP portal downloads |
| **Login-Protected (Unverified)** | Live NSP OTR MCM form screen & hostel/day-scholar maintenance tier selection | — | Unverified | Behind NSP OTR login |

---

### 7. Recommended Next Batch (Batch 4)
1. `mh_minority_professional_dte` (MahaDBT DTE — State Minority Scholarship for Professional Courses, contrasting with NSP MCM)
2. `mh_dhe_panjabrao_hostel` (MahaDBT DTE/DHE comparison — DHE Hostel Maintenance Allowance)
3. `mh_sjsa_freeship_sc` (MahaDBT SJSA — SC Freeship, no income cap vs. GOI Post-Matric)
4. `mh_tdd_freeship_st` (MahaDBT TDD — ST Freeship, no income cap vs. GOI Post-Matric)
