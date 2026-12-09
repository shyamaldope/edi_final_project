/** Final audit: student scheme browser + details, and the admin Colleges panel. */
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setAccessToken } from "@/api/client";
import { CollegesPanel } from "@/features/admin/CollegesPanel";
import { changeLanguage } from "@/i18n";
import { SchemeDetailPage } from "@/pages/SchemeDetailPage";
import { SchemesPage } from "@/pages/SchemesPage";

import { renderWithProviders } from "./render";

const schemes = [
  { scheme_id: "syn_ews", version: 1, name: { en: "Demo EWS Fee Support (SYNTHETIC)" }, synthetic: true, benefit: { amount: 20000, amount_verified: true }, official_link: null },
  { scheme_id: "syn_research", version: 1, name: { en: "Demo Research Fellowship (SYNTHETIC)" }, synthetic: true, benefit: { amount: "TODO_VERIFY_FROM_GR", amount_verified: false }, official_link: null },
];

const detail = {
  scheme_id: "syn_ews",
  version: 1,
  synthetic: true,
  name: { en: "Demo EWS Fee Support (SYNTHETIC)" },
  department: "Demo department",
  state: "MH",
  benefit: { description: { en: "Half the tuition fee." }, amount: 20000, amount_verified: true },
  application_window: { start: null, end: null },
  criteria: {
    all: [
      { id: "r1", field: "annual_family_income", op: "lte", value: 800000, source: { doc_id: "gr1", page: 2, quote: "Income must not exceed Rs. 8,00,000." } },
      { id: "r2", field: "category", op: "in", value: "TODO_VERIFY_FROM_GR", source: null },
    ],
  },
  required_documents: [{ type: "income_certificate", mandatory: true, validity: { financial_year: "current_or_previous", must_not_be_expired: false }, note: null }],
  unmapped_conditions: [],
  sources: [{ doc_id: "gr1", url: null, title: "Synthetic GR" }],
  official_link: null,
  verification: { status: "verified", last_verified: "2026-12-06", source_kind: "synthetic", gr_cross_checked: false, notes: null },
  catalogue: { level: "state", portal: null, target_groups: [], education_levels: ["ug"] },
};
// A real (non-synthetic) scheme after the GR cross-check: closed cohort, one open issue.
const closedScheme = {
  ...detail,
  scheme_id: "real_closed",
  synthetic: false,
  verification: {
    status: "verified",
    last_verified: "2026-12-06",
    source_kind: "official_portal",
    gr_cross_checked: false,
    notes: null,
    review_level: "gr_partial",
    lifecycle: "cohort_closed",
    human_reviewed: false,
    gr_refs: [{ doc_id: "mahadbt_pdf_85", url: "https://mahadbt.maharashtra.gov.in/PDF/85.pdf", pages: "1-3", effective_from: "AY 2019-20", readability: "text" }],
    open_issues: ["Course-duration cap could not be confirmed"],
  },
};
const pending = [
  {
    key: "nsp_csss",
    name: "Central Sector Scheme of Scholarship (CSSS)",
    portal: "NSP",
    department: "Ministry of Education",
    level: "central",
    url: "https://scholarships.gov.in/x.pdf",
    status: "awaiting_source",
    window: null,
  },
];

const results = {
  as_of: "2026-12-06",
  results: [{ scheme_id: "syn_ews", status: "ELIGIBLE_BUT_DOCUMENT_ISSUES" }],
  roadmap: [],
  benefit: { total_verified: 0, schemes_with_amount: 0, schemes_without_verified_amount: [] },
  consistency: { checks: [], issues: [] },
  answers: {},
  questions: [],
  disclaimer: "Pre-check only. Final verification by the government authority.",
};

const colleges = [
  { id: 1, name: "Demo College (SYNTHETIC)", code: "DEMO", district: "Pune", synthetic: true, students: 201, admins: [] },
];
const users = [
  { id: 5, email: "cell@demo.test", full_name: "Cell Admin", role: "institute_admin", preferred_language: "en" },
  { id: 6, email: "s@demo.test", full_name: "A Student", role: "student", preferred_language: "en" },
];

let calls: { url: string; method: string; body?: unknown }[] = [];
const json = (data: unknown, status = 200) =>
  Promise.resolve(new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } }));

beforeEach(() => {
  calls = [];
  setAccessToken("t");
  changeLanguage("en");
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = input.toString();
      const method = init?.method ?? "GET";
      calls.push({ url, method, body: typeof init?.body === "string" ? JSON.parse(init.body) : undefined });
      if (url === "/api/schemes") return json(schemes);
      if (url === "/api/schemes/syn_ews") return json(detail);
      if (url === "/api/schemes/real_closed") return json(closedScheme);
      if (url === "/api/schemes/real_closed/alerts") return json([]);
      if (url === "/api/schemes/syn_ews/alerts") return json([{ title: "changed", detected_at: "2026-12-05T10:00:00" }]);
      if (url === "/api/schemes-pending") return json(pending);
      if (url === "/api/results") return json(results);
      if (url === "/api/admin/institutions" && method === "GET") return json(colleges);
      if (url === "/api/admin/institutions" && method === "POST") return json({ ...colleges[0], id: 2 }, 201);
      if (url === "/api/admin/institutions/1/admins") return json({ ...colleges[0], admins: [users[0]] });
      if (url === "/api/admin/users") return json(users);
      return json({});
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

describe("scheme browser", () => {
  it("lists published schemes with verified amounts only and the student's own status", async () => {
    renderWithProviders(<SchemesPage />);
    expect(await screen.findByText("Demo EWS Fee Support (SYNTHETIC)")).toBeInTheDocument();
    expect(screen.getByText("Benefit: ₹20,000 per year")).toBeInTheDocument();
    // A TODO amount is never shown as a number.
    expect(screen.getByText("Amount not verified")).toBeInTheDocument();
    expect(await screen.findByText(/Your status: Eligible, fix documents/)).toBeInTheDocument();
    await userEvent.type(screen.getByPlaceholderText("Search schemes"), "research");
    expect(screen.queryByText("Demo EWS Fee Support (SYNTHETIC)")).not.toBeInTheDocument();
    expect(screen.getByText("Demo Research Fellowship (SYNTHETIC)")).toBeInTheDocument();
  });

  it("saves, compares and lists unverified official schemes without a result", async () => {
    localStorage.clear();
    renderWithProviders(<SchemesPage />);
    await screen.findByText("Demo EWS Fee Support (SYNTHETIC)");
    await userEvent.click(screen.getByRole("button", { name: "Save: Demo EWS Fee Support (SYNTHETIC)" }));
    expect(JSON.parse(localStorage.getItem("clearelig.savedSchemes") ?? "[]")).toEqual(["syn_ews"]);
    await userEvent.click(screen.getByLabelText("Saved only"));
    expect(screen.queryByText("Demo Research Fellowship (SYNTHETIC)")).not.toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("Saved only"));
    for (const box of screen.getAllByLabelText("Compare")) await userEvent.click(box);
    expect(screen.getByRole("heading", { name: "Compare schemes" })).toBeInTheDocument();
    // Pending schemes: official link only, never an eligibility status.
    expect(screen.getByText(/rules not verified yet \(1\)/)).toBeInTheDocument();
    const official = screen.getByText("Central Sector Scheme of Scholarship (CSSS)").closest("li");
    expect(official?.querySelector("a")?.getAttribute("href")).toBe("https://scholarships.gov.in/x.pdf");
    expect(official?.textContent).not.toMatch(/Eligible/);
  });

  it("shows a scheme's published rules with the GR quote and marks unverified values", async () => {
    renderWithProviders(
      <Routes>
        <Route path="/student/schemes/:schemeId" element={<SchemeDetailPage />} />
      </Routes>,
      { route: "/student/schemes/syn_ews" },
    );
    expect(await screen.findByRole("heading", { level: 1, name: "Demo EWS Fee Support (SYNTHETIC)" })).toBeInTheDocument();
    expect(screen.getByText(/Income must not exceed Rs. 8,00,000./)).toBeInTheDocument();
    expect(screen.getByText("value not verified yet")).toBeInTheDocument();
    expect(screen.getByText("Income certificate")).toBeInTheDocument();
    expect(await screen.findByRole("alert")).toHaveTextContent(/changed on 2026-12-05/);
    expect(screen.getByRole("link", { name: "Prepare application" })).toHaveAttribute("href", "/student/apply/syn_ews");
    expect(screen.getByText("Source and verification")).toBeInTheDocument();
  });

  it("shows the GR review level, a closed-cohort warning, the GR pages read and open issues", async () => {
    renderWithProviders(
      <Routes>
        <Route path="/student/schemes/:schemeId" element={<SchemeDetailPage />} />
      </Routes>,
      { route: "/student/schemes/real_closed" },
    );
    expect(await screen.findByText(/Partly checked against the GR/)).toBeInTheDocument();
    expect(screen.getByText(/Closed group: only a fixed past group/)).toBeInTheDocument();
    // J1: the honest rules-review label replaces the old "sign-off pending" line.
    expect(screen.getByText("Rules not yet reviewed by a person")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "mahadbt_pdf_85" })).toHaveAttribute("href", "https://mahadbt.maharashtra.gov.in/PDF/85.pdf");
    expect(screen.getByText(/pages 1-3/)).toBeInTheDocument();
    expect(screen.getByText("Course-duration cap could not be confirmed")).toBeInTheDocument();
  });
});

describe("admin colleges", () => {
  it("links an unlinked college-admin account to a college", async () => {
    renderWithProviders(<CollegesPanel />);
    expect(await screen.findByText("Demo College (SYNTHETIC)")).toBeInTheDocument();
    expect(screen.getByText(/No admin linked/)).toBeInTheDocument();
    // Only institute_admin accounts are offered.
    const select = await screen.findByLabelText("Link a college-admin account");
    await waitFor(() => expect(screen.getByRole("option", { name: "Cell Admin · cell@demo.test" })).toBeInTheDocument());
    expect(screen.queryByRole("option", { name: /A Student/ })).not.toBeInTheDocument();
    await userEvent.selectOptions(select, "5");
    await userEvent.click(screen.getByRole("button", { name: "Link" }));
    await waitFor(() =>
      expect(calls.find((c) => c.url === "/api/admin/institutions/1/admins")?.body).toEqual({ user_id: 5 }),
    );
  });

  it("validates the new-college form before sending it", async () => {
    renderWithProviders(<CollegesPanel />);
    await userEvent.click(await screen.findByRole("button", { name: "Add college" }));
    expect(screen.getByText("At least 3 characters.")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);
    await userEvent.type(screen.getByLabelText("College name"), "New College (SYNTHETIC)");
    await userEvent.type(screen.getByLabelText("College code"), "new01");
    await userEvent.click(screen.getByRole("button", { name: "Add college" }));
    await waitFor(() =>
      expect(calls.find((c) => c.url === "/api/admin/institutions" && c.method === "POST")?.body).toEqual({
        name: "New College (SYNTHETIC)",
        code: "NEW01",
        district: null,
      }),
    );
  });
});
