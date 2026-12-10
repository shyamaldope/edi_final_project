# Design System & Architecture Blueprint (Inspired by myScheme)

> **Reference analyzed:** `https://www.myscheme.gov.in/` (National e-Governance Division / MeitY citizen scheme discovery portal).  
> **Note on compliance:** `myscheme.gov.in` is an official Government of India portal. Our project (**Scheme Document Pre-Check**) is a final-year academic pre-check tool — it **must never** display official government emblems (Ashoka Lion Capital, Digital India, MahaDBT, or myScheme logos), scrape official portals, or impersonate a government service. All pages must retain the disclaimer: *"Pre-check only. Final verification by the government authority."*

---

## 1. Visual Identity & Color System

`myScheme` uses a **clean, high-contrast, light-first Digital Public Infrastructure (DPI)** palette built for broad citizen readability (including low-end Android phones and first-time applicants):

| Token | Hex | Role | Usage |
|---|---|---|---|
| `--bg-page` | `#F8FAFC` | Page canvas | Soft off-white background reducing glare |
| `--bg-surface` | `#FFFFFF` | Cards, modals, search bar | Clean elevated containers with `1px` `#E2E8F0` border |
| `--brand-navy` | `#0F2942` | Header / Footer / Headings | Authoritative civic navy for primary headings and footer |
| `--brand-green` | `#15803D` | Primary CTA ("Find Schemes" / "Check Eligibility") | High-contrast accessible green (`>= 4.5:1` with white text) |
| `--brand-blue` | `#1D4ED8` | Secondary actions, links, active tabs | Interactive links, category badges, focus rings |
| `--brand-saffron` | `#EA580C` | Subtle top accent / warning highlights | Thin brand stripe and document-issue callouts |
| `--text-primary` | `#0F172A` | Body copy & titles | High-contrast slate |
| `--text-muted` | `#475569` | Helper text & metadata | Secondary descriptions |
| `--border-subtle` | `#E2E8F0` | Dividers & card outlines | Crisp structural separation |

---

## 2. Typography & Accessibility

- **Font Stack:** Clean geometric sans-serif with full Devanagari support (`Noto Sans`, `Noto Sans Devanagari`, `Plus Jakarta Sans`, `system-ui, sans-serif`).
- **Scale & Readability:**
  - Base body: `16px` (`1rem`), line-height `1.6`, max line length `65ch–70ch`.
  - Section headings: `24px–32px`, bold, tight tracking.
  - Hero headline: `36px–48px`.
- **Accessibility Patterns (inspired by myScheme):**
  - Minimum `44px × 44px` tap targets on all buttons, tabs, and category cards.
  - Visible `2px` keyboard focus rings (`:focus-visible`).
  - Multilingual switcher (`English` / `मराठी` / `हिन्दी`) always visible in the top header.
  - Status indicators always pair **color + icon + text label** (never color alone).

---

## 3. Page Structure & Section Blueprint

### A. Sticky Top Header
- **Left:** Project Shield/Document mark + **Scheme Document Pre-Check** title (no government emblem).
- **Center (Desktop):** Clean navigation links (`Schemes`, `How it works`, `About`).
- **Right:** Prominent **Search**, **Language Switcher** (`en`/`mr`/`hi`), and **Sign in / Create Student Account** buttons.
- **Mobile (`< 768px`):** Compact bar with hamburger drawer.

### B. Hero Section (Search + Guided Discovery)
- **Layout:** Clean light/soft-tinted banner (`#F0F7FF` to `#FFFFFF`) with a clear headline, one-line value proposition, and two primary entry points:
  1. **Prominent Primary CTA:** *"Check Your Eligibility / Find Schemes for You"* (routes to `/register` or `/student/about`).
  2. **Unified Search Bar:** Search schemes by keyword, category, or education level (e.g., *Post-Matric*, *EBC*, *Hostel*, *AICTE Pragati*).
- **Trust Metrics Strip:** Grounded factual pills (e.g., *69 Published Schemes*, *3 Languages (EN/MR/HI)*, *Deterministic GR Rules*, *24h Image Auto-Delete*).

### C. Quick Filter Tabs ("Browse by Category / Level")
- Horizontal pill tabs (`All Schemes`, `Post-Matric`, `Merit & EBC`, `Hostel & Maintenance`, `Technical & Disability`) with count badges.
- Clicking a category filters or navigates directly to the scheme browser.

### D. Category Grid (Visual Discovery Cards)
- `4-column` desktop (`2-column` tablet, `1-column` mobile) clean white cards with:
  - Soft tinted icon container (`48px × 48px`)
  - Category title + short 1-line summary
  - Subtle hover border highlight (`hover:border-blue-500/40`)

### E. How Eligibility Check Works (3-Step Horizontal Flow)
- **Step 1 — Enter Details / Upload Documents:** Guided profile questions + OCR document check (blur/glare gate, Aadhaar masked).
- **Step 2 — Deterministic Rule Matching:** Evaluated against published Government Resolution (GR) rules (never AI-decided).
- **Step 3 — Actionable Results & Fix-It Roadmap:** Categorized into *Eligible*, *Fix Documents*, *Not Eligible*, or *Need Information* with exact GR quotes and portal hand-off links.

### F. Scheme Detail View (Structured Tabbed Layout — like myScheme)
When viewing a scheme (`/student/schemes/:schemeId`), organize details into clean tabs:
1. **Overview & Benefits:** Verified benefit amounts and scheme summary.
2. **Eligibility Criteria:** Rule-by-rule breakdown with pass/fail status.
3. **Required Documents:** Checklist with validity/financial-year requirements.
4. **Application Process:** Official portal link + PDF upload pack preparation (no auto-submit).
5. **FAQs:** Common document rejection reasons and rules.

### G. Comprehensive Footer
- **Columns:**
  - *Platform:* About, How it works, Privacy & Consent (24h TTL, Aadhaar masking).
  - *Roles:* Student Registration, College Scholarship Cell, CSC Operator, Admin.
  - *Important Notice:* *"This is a final-year project, not a government service. It does not submit applications and is not connected to MahaDBT or myScheme."*
- **Bottom Bar:** Mandatory disclaimer — *"Pre-check only. Final verification by the government authority."*

---

## 4. Mapping to Existing Codebase (`frontend/src/`)

| myScheme Pattern | Existing File to Enhance | Notes |
|---|---|---|
| Light DPI tokens & contrast | `frontend/src/index.css` | Light `#F8FAFC` canvas, `#0F2942` navy, `#15803D` green, `#1D4ED8` blue |
| Sticky header & footer | `frontend/src/components/Layout.tsx` | Keep existing auth/role routing intact |
| Hero + Categories + 3-Step Flow | `frontend/src/pages/LandingPage.tsx` | Use `en.json` / `mr.json` / `hi.json` keys only |
| Search & Category Filters | `frontend/src/pages/SchemesPage.tsx` | Already connects to `GET /api/schemes` |
| Tabbed Scheme Deep-Dive | `frontend/src/pages/SchemeDetailPage.tsx` | Benefits, Eligibility, Documents, Application tabs |
| Guided Profile & Eligibility | `frontend/src/pages/AboutYouPage.tsx` | Progressive Q&A + document cross-check |
