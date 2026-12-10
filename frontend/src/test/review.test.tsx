/** Reviewer UI: queue, rule cards with validation flags, and the decision request. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setAccessToken } from "@/api/client";
import { type TaskDetail, flattenRules } from "@/features/review/api";
import { parseEdit } from "@/features/review/format";
import { changeLanguage } from "@/i18n";
import { ReviewQueuePage } from "@/pages/ReviewQueuePage";
import { ReviewTaskPage } from "@/pages/ReviewTaskPage";

import { renderWithProviders } from "./render";

const task: TaskDetail = {
  id: 7,
  scheme_id: "syn_hostel_allowance",
  scheme_name: "Hostel (SYNTHETIC)",
  version: 1,
  status: "open",
  confidence: 0.75,
  errors: 1,
  warnings: 0,
  synthetic: true,
  has_changes: false,
  created_at: "2026-12-06T10:00:00Z",
  dsl: {
    scheme_id: "syn_hostel_allowance",
    name: { en: "Hostel (SYNTHETIC)" },
    synthetic: true,
    benefit: { description: { en: "x" }, amount: 10000, amount_verified: false },
    criteria: {
      id: "root",
      all: [
        { id: "r1", field: "is_hosteller", op: "==", value: true, source: { doc_id: "g", page: 2, quote: "The student must be staying in a hostel." } },
        { id: "r2", field: "annual_family_income", op: "<=", value: 650000, source: { doc_id: "g", page: 2, quote: "The annual family income must not exceed Rs. 6,00,000." } },
        { id: "n3", not: { id: "r3", field: "admission_type", op: "==", value: "management" } },
      ],
    },
    required_documents: [{ type: "hostel_certificate" }],
    unmapped_conditions: [{ text: "The student must not be receiving any other scholarship.", reason: "x" }],
  },
  validation: {
    flags: [{ layer: "grounding", rule_id: "r2", severity: "error", message: "value 650000 does not appear in its quote" }],
    rule_confidence: { r1: 1, r2: 0, r3: 1 },
    scheme_confidence: 0,
    passed: false,
  },
  diff: { first_version: true, added: [], removed: [], changed: [], unchanged: 0, documents_added: [], documents_removed: [], benefit: null },
  source_id: 1,
  source_pages: 3,
  source_mime: "text/plain",
  approved_version_id: null,
  comment: null,
};

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

let posted: unknown = null;

beforeEach(() => {
  posted = null;
  setAccessToken("t");
  changeLanguage("en");
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = input.toString();
      if (url === "/api/review/tasks") return Promise.resolve(json(200, [task]));
      if (url === "/api/review/tasks/7") return Promise.resolve(json(200, task));
      if (url === "/api/review/tasks/7/decide") {
        posted = JSON.parse(String(init?.body));
        return Promise.resolve(json(200, { ...task, status: "approved" }));
      }
      return Promise.resolve(json(404, {}));
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

describe("review queue", () => {
  it("lists tasks with status, confidence and flag counts", async () => {
    renderWithProviders(<ReviewQueuePage />, { route: "/admin/review" });
    const link = await screen.findByRole("link", { name: "Hostel (SYNTHETIC)" });
    expect(link).toHaveAttribute("href", "/admin/review/tasks/7");
    expect(screen.getByText(/confidence 75%/)).toBeInTheDocument();
    expect(screen.getByText("1 errors, 0 warnings")).toBeInTheDocument();
    expect(screen.getByText("Waiting for review", { selector: "span" })).toBeInTheDocument();
  });
});

describe("review task page", () => {
  function renderTask() {
    renderWithProviders(
      <Routes>
        <Route path="/admin/review/tasks/:taskId" element={<ReviewTaskPage />} />
      </Routes>,
      { route: "/admin/review/tasks/7" },
    );
  }

  it("shows rules with quotes, flags, negation and unmapped conditions", async () => {
    renderTask();
    expect(await screen.findByText("The annual family income must not exceed Rs. 6,00,000.", { exact: false })).toBeInTheDocument();
    const r2 = document.querySelector('[data-rule="r2"]') as HTMLElement;
    expect(within(r2).getByText(/value 650000 does not appear/)).toBeInTheDocument();
    expect(within(r2).getByText("Confidence 0%").closest("[data-status]")).toHaveAttribute("data-status", "fail");
    expect(screen.getByText("NOT")).toBeInTheDocument();
    expect(screen.getByText("The student must not be receiving any other scholarship.")).toBeInTheDocument();
  });

  it("needs a decision for every rule, then sends decisions and edits", async () => {
    const user = userEvent.setup();
    renderTask();
    const save = await screen.findByRole("button", { name: "Save decisions" });
    expect(save).toBeDisabled();
    const radios = screen.getAllByRole("radio", { name: "Approve" });
    for (const radio of radios) await user.click(radio);
    await user.click(within(document.querySelector('[data-rule="r3"]') as HTMLElement).getByRole("radio", { name: "Reject" }));
    const edit = screen.getByLabelText("Value", { selector: "#edit-r2" });
    await user.clear(edit);
    await user.type(edit, "600000");
    await user.click(screen.getByLabelText("I checked this amount in the GR"));
    await user.click(save);
    await waitFor(() => expect(posted).not.toBeNull());
    expect(posted).toEqual({
      decisions: { r1: "approve", r2: "approve", r3: "reject" },
      edits: { r2: { value: 600000 } },
      benefit_amount: 10000,
      benefit_verified: true,
      comment: null,
    });
  });
});

describe("helpers", () => {
  it("parses edits back to the original type", () => {
    expect(parseEdit("1, 2", [5])).toEqual([1, 2]);
    expect(parseEdit("SC, ST", ["OBC"])).toEqual(["SC", "ST"]);
    expect(parseEdit("true", false)).toBe(true);
    expect(parseEdit("75", 60)).toBe(75);
  });

  it("flattens the rule tree with negation and any-groups", () => {
    const flat = flattenRules({ all: [{ id: "a", field: "x", op: "==", value: 1 }, { any: [{ id: "b", field: "y", op: "==", value: 2 }] }, { not: { id: "c", field: "z", op: "==", value: 3 } }] });
    expect(flat.map((f) => [f.rule.id, f.negated, f.group])).toEqual([
      ["a", false, "all"],
      ["b", false, "any"],
      ["c", true, "all"],
    ]);
  });
});
