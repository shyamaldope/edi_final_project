/** Results page: summary, verified-only benefit, trace with sources, roadmap, what-if. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setAccessToken } from "@/api/client";
import type { StudentResults } from "@/features/results/api";
import { changeLanguage } from "@/i18n";
import { StudentResultsPage } from "@/pages/StudentResultsPage";

import { renderWithProviders } from "./render";

const data: StudentResults = {
  as_of: "2026-12-06",
  disclaimer: "Pre-check only. Final verification by the government authority.",
  answers: {},
  questions: [{ field: "admission_type", type: "enum", values: ["cap", "management"], unit: null }],
  benefit: { total_verified: 15000, schemes_with_amount: 1, schemes_without_verified_amount: ["syn_b"] },
  consistency: { issues: [], profile: { values: {} } },
  roadmap: [
    {
      key: "wrong_financial_year:income_certificate:",
      code: "wrong_financial_year",
      guide: "wrong_financial_year",
      severity: "fail",
      document_type: "income_certificate",
      field: null,
      affected_schemes: ["syn_a"],
      unlocks: ["syn_a"],
      unlock_amount: 15000,
      office: "TODO_VERIFY_FROM_GR",
      typical_time: "TODO_VERIFY_FROM_GR",
      text: {
        en: { title: "Get a new {document} for the current financial year", why: "Old ones are not accepted.", steps: ["Apply again."] },
      },
      done: false,
    },
  ],
  results: [
    {
      scheme_id: "syn_a",
      scheme_version: 1,
      scheme_name: { en: "Scheme A", mr: "योजना अ" },
      synthetic: true,
      status: "ELIGIBLE",
      benefit_amount: 15000,
      official_link: null,
      missing_fields: [],
      failed_rules: [],
      unverified_rules: [],
      unmapped_conditions: [],
      document_checks: [{ type: "income_certificate", mandatory: true, status: "ok", document_id: "7", issues: [] }],
      trace: {
        id: "root",
        kind: "all",
        result: "pass",
        field: null,
        op: null,
        expected: null,
        found: null,
        value_source: null,
        rule_source: null,
        reason: null,
        children: [
          {
            id: "r2",
            kind: "condition",
            result: "pass",
            field: "annual_family_income",
            op: "<=",
            expected: 800000,
            found: 240000,
            value_source: { method: "ocr", trust: "medium", document_id: "7", document_type: "income_certificate", field_id: "70" },
            rule_source: { doc_id: "gr_a", page: 2, quote: "Income must be Rs. 8,00,000 or less." },
            reason: null,
            children: [],
          },
        ],
      },
    },
    {
      scheme_id: "syn_b",
      scheme_version: 1,
      scheme_name: { en: "Scheme B" },
      synthetic: true,
      status: "CANNOT_DECIDE",
      benefit_amount: null,
      official_link: null,
      missing_fields: ["admission_type"],
      failed_rules: [],
      unverified_rules: [],
      unmapped_conditions: [{ text: "Must not hold another scholarship.", reason: "not_mappable" }],
      document_checks: [],
      trace: { id: "root", kind: "all", result: "unknown", field: null, op: null, expected: null, found: null, value_source: null, rule_source: null, reason: null, children: [] },
    },
  ],
};

let requests: { url: string; method: string; body: unknown }[] = [];

beforeEach(() => {
  requests = [];
  setAccessToken("t");
  changeLanguage("en");
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = input.toString();
      const method = init?.method ?? "GET";
      requests.push({ url, method, body: typeof init?.body === "string" ? JSON.parse(init.body) : undefined });
      const json = (body: unknown) =>
        Promise.resolve(new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } }));
      if (url === "/api/results") return json(data);
      if (url === "/api/results/what-if") {
        return json({
          simulation: true,
          changes: [{ scheme_id: "syn_a", before: "ELIGIBLE", after: "NOT_ELIGIBLE", direction: "locked" }],
          unlocked: [],
          locked: ["syn_a"],
          elapsed_ms: 1.2,
        });
      }
      return json({});
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

describe("results page", () => {
  it("shows the summary, verified benefit only, disclaimer and the roadmap", async () => {
    renderWithProviders(<StudentResultsPage />);
    expect(await screen.findByTestId("summary")).toHaveTextContent("1 ready, 0 need document fixes, 1 need more information (out of 2 schemes).");
    expect(screen.getByTestId("benefit-total")).toHaveTextContent("₹15,000");
    expect(screen.getByText("Plus 1 scheme(s) whose amount is not available in our data.")).toBeInTheDocument();
    expect(screen.getAllByText("Pre-check only. Final verification by the government authority.").length).toBeGreaterThan(0);
    expect(screen.getByText("Amount not available")).toBeInTheDocument();
    const step = screen.getByTestId("step-wrong_financial_year");
    expect(step).toHaveTextContent("Get a new Income certificate for the current financial year");
    expect(step).toHaveTextContent("Fixing this unlocks 1 scheme(s) (₹15,000)");
    expect(step).toHaveTextContent("confirm with your college");
    expect(screen.getByText("Must not hold another scholarship.")).toBeInTheDocument();
  });

  it("opens the trace with the document link and the GR quote", async () => {
    const user = userEvent.setup();
    renderWithProviders(<StudentResultsPage />);
    const card = await screen.findByTestId("scheme-syn_a");
    await user.click(within(card).getByRole("button", { name: "Why?" }));
    const rule = within(card).getByTestId("rule-r2");
    expect(rule).toHaveTextContent("Annual family income must be at most ₹8,00,000");
    expect(rule).toHaveTextContent("₹2,40,000");
    expect(within(rule).getByRole("link", { name: "from your Income certificate" })).toHaveAttribute("href", "/student?doc=7&field=70");
    expect(rule).toHaveTextContent("Income must be Rs. 8,00,000 or less.");
    expect(within(rule).getByRole("button", { name: "Open the GR at page 2" })).toBeInTheDocument();
  });

  it("marks a roadmap step done and saves typed answers", async () => {
    const user = userEvent.setup();
    renderWithProviders(<StudentResultsPage />);
    await user.click(await screen.findByRole("button", { name: "I have done this" }));
    await user.selectOptions(screen.getByLabelText("Admission type"), "cap");
    await user.click(screen.getByRole("button", { name: "Save answers" }));
    await waitFor(() => {
      expect(requests.find((r) => r.url === "/api/roadmap/steps")?.body).toEqual({ key: "wrong_financial_year:income_certificate:", done: true });
      expect(requests.find((r) => r.url === "/api/profile/answers")?.body).toEqual({ admission_type: "cap" });
    });
  });

  it("runs a labelled what-if simulation", async () => {
    const user = userEvent.setup();
    renderWithProviders(<StudentResultsPage />);
    await user.click(await screen.findByLabelText(/If my income certificate showed/));
    expect(screen.getByTestId("simulation-label")).toHaveTextContent("Simulation, not your current status");
    const result = await screen.findByTestId("whatif-result");
    expect(result).toHaveTextContent("Scheme A:");
    expect(result).toHaveTextContent("Not eligible");
    const call = requests.find((r) => r.url === "/api/results/what-if");
    expect(call?.body).toEqual({ values: { annual_family_income: 300000 }, add_documents: [] });
  });

  it("shows scheme names in Marathi", async () => {
    changeLanguage("mr");
    renderWithProviders(<StudentResultsPage />);
    expect(await screen.findByText("योजना अ")).toBeInTheDocument();
  });
});
