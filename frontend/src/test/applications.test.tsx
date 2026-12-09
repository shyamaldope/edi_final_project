/** Application workspace + guided profile: approval needs the tick, the hand-off opens the
 * official link, and the reference number is only what the student types. */
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setAccessToken } from "@/api/client";
import { changeLanguage } from "@/i18n";
import { ApplyPage } from "@/pages/ApplyPage";
import { ProfilePage } from "@/pages/ProfilePage";

import { renderWithProviders } from "./render";

const base = {
  scheme_id: "mh_obc_fee_freeship",
  scheme_version: 1,
  scheme_name: { en: "OBC Fee Freeship" },
  department: "OBC Welfare",
  official_link: "https://mahadbt.maharashtra.gov.in/x",
  verification_status: "verified",
  last_verified: "2026-12-06",
  application_window: { start: null, end: null },
  eligibility: "ELIGIBLE",
  fields: [{ field: "category", value: "OBC", source: "document", document_type: "caste_certificate", rule_result: "pass" }],
  missing_fields: [],
  documents: [{ type: "caste_certificate", mandatory: true, status: "ok", document_id: "d1", issues: [] }],
  manual_checks: ["Admission through CAP"],
  blockers: [],
  can_approve: true,
  stage: "not_started",
  approved_at: null,
  approval_stale: false,
  handed_off_at: null,
  official_reference: null,
  government_status: "not_reported",
  government_status_note: null,
  government_status_at: null,
  history: [],
  disclaimer: "Pre-check only. Final verification by the government authority.",
};
let state: Record<string, unknown> = { ...base };
let calls: { url: string; method: string; body?: unknown }[] = [];
const json = (data: unknown, status = 200) =>
  Promise.resolve(new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } }));

const form = {
  sections: [
    {
      key: "family",
      answered: 0,
      total: 1,
      fields: [{ field: "annual_family_income", type: "integer", values: null, unit: "INR", value: null, source: null, document_type: null, locked: false, needed_by: ["a"] }],
    },
    {
      key: "category",
      answered: 1,
      total: 1,
      fields: [{ field: "category", type: "enum", values: ["SC", "OBC"], unit: null, value: "OBC", source: "document", document_type: "caste_certificate", locked: true, needed_by: ["a"] }],
    },
  ],
  answered: 1,
  total: 2,
  percent: 50,
};

beforeEach(() => {
  state = { ...base };
  calls = [];
  setAccessToken("t");
  changeLanguage("en");
  vi.stubGlobal("open", vi.fn());
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = input.toString();
      const method = init?.method ?? "GET";
      const body = typeof init?.body === "string" ? (JSON.parse(init.body) as Record<string, unknown>) : undefined;
      calls.push({ url, method, body });
      if (url === "/api/profile/form") return json(form);
      if (url.startsWith("/api/profile/answers")) return json({});
      if (url.startsWith("/api/applications/") && method === "POST") {
        if (body?.action === "approve") state = { ...state, stage: "approved", approved_at: "2026-12-06T10:00:00Z" };
        if (body?.action === "hand_off") state = { ...state, stage: "handed_off", handed_off_at: "2026-12-06T10:05:00Z" };
        if (body?.action === "reference") state = { ...state, official_reference: body.reference };
        return json({ workspace: state, official_link: body?.action === "hand_off" ? base.official_link : null });
      }
      if (url.startsWith("/api/applications/")) return json(state);
      return json([]);
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

describe("application workspace", () => {
  it("needs the tick, hands off to the official portal and stores only the typed ID", async () => {
    renderWithProviders(
      <Routes>
        <Route path="/student/apply/:schemeId" element={<ApplyPage />} />
      </Routes>,
      { route: "/student/apply/mh_obc_fee_freeship" },
    );
    expect(await screen.findByText("Admission through CAP")).toBeInTheDocument();
    expect(screen.getByText("From Caste certificate")).toBeInTheDocument();
    const approve = screen.getByRole("button", { name: "Approve my details" });
    expect(approve).toBeDisabled();
    expect(screen.getByRole("button", { name: /Open the official portal/ })).toBeDisabled();
    await userEvent.click(screen.getByLabelText("I have checked every field above and it is correct."));
    await userEvent.click(approve);
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ action: "approve", confirm: true });
    await userEvent.click(await screen.findByRole("button", { name: /Open the official portal/ }));
    await waitFor(() => expect(window.open).toHaveBeenCalledWith(base.official_link, "_blank", "noopener,noreferrer"));
    // No reference number appears until the student types one.
    expect(screen.queryByText(/Application ID shown by the portal:/)).not.toBeInTheDocument();
    await userEvent.type(await screen.findByLabelText("Application ID shown by the portal"), "MH2026/77");
    await userEvent.click(screen.getByRole("button", { name: "Save application ID" }));
    expect(await screen.findByText("MH2026/77")).toBeInTheDocument();
    expect(screen.getByText("Status on the official portal (reported by you)", { selector: "p" })).toBeInTheDocument();
  });

  it("shows why approval is blocked", async () => {
    state = { ...base, can_approve: false, blockers: ["documents", "missing_fields"] };
    renderWithProviders(
      <Routes>
        <Route path="/student/apply/:schemeId" element={<ApplyPage />} />
      </Routes>,
      { route: "/student/apply/mh_obc_fee_freeship" },
    );
    expect(await screen.findByText("You cannot approve yet:")).toBeInTheDocument();
    expect(screen.getByText("A required document is missing or has a problem.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve my details" })).not.toBeInTheDocument();
  });
});

describe("guided profile", () => {
  it("saves a section, skips locked document values and moves on", async () => {
    renderWithProviders(<ProfilePage />);
    expect(await screen.findByLabelText("Annual family income (₹)")).toBeInTheDocument();
    // No "N of M answered" counters (confusing for students); no per-field scheme counts.
    expect(screen.queryByText(/of 2 answered/)).not.toBeInTheDocument();
    expect(screen.queryByText(/\(\d+\/\d+\)/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Used by \d+ scheme/)).not.toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Annual family income (₹)"), "240000");
    await userEvent.click(screen.getByRole("button", { name: "Save and continue" }));
    await waitFor(() =>
      expect(calls.find((c) => c.url.startsWith("/api/profile/answers"))?.body).toEqual({ annual_family_income: 240000 }),
    );
    expect(await screen.findByText("Step 2 of 2")).toBeInTheDocument();
    expect(screen.getByText("From your Caste certificate")).toBeInTheDocument();
  });
});
