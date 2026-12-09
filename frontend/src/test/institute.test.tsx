/** Phase 8 pages: college dashboard, operator mode, DigiLocker card, join link. */
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setAccessToken } from "@/api/client";
import type { InstituteDashboard } from "@/features/institute/api";
import { DigiLockerCard } from "@/features/notifications/DigiLockerCard";
import { changeLanguage } from "@/i18n";
import { InstitutePage } from "@/pages/InstitutePage";
import { JoinPage } from "@/pages/JoinPage";
import { OperatorPage } from "@/pages/OperatorPage";

import { renderWithProviders } from "./render";

const board: InstituteDashboard = {
  institution: "Demo College of Engineering (SYNTHETIC)",
  elapsed_ms: 9.4,
  total: 3,
  counts: { ready: 1, issues: 1, not_started: 0, not_shared: 1 },
  top_issues: [{ issue: "wrong_financial_year:income_certificate", students: 1, percent: 33.3 }],
  filters: { course_stream: ["engineering"], course_year: ["1", "2"], category: ["OBC", "SC"] },
  rows: [
    { user_id: 1, name: "Aarti Sunil Patil (synthetic)", email: "a@demo-college.test", course_stream: "engineering", course_year: 2, category: "OBC", district: "Pune", status: "issues", eligible: 2, issues: ["wrong_financial_year:income_certificate"], checked_at: null },
    { user_id: 2, name: "Rohan Vijay More (synthetic)", email: "r@demo-college.test", course_stream: "engineering", course_year: 1, category: "SC", district: "Pune", status: "ready", eligible: 3, issues: [], checked_at: null },
    { user_id: 3, name: "Neha Anil Kale (synthetic)", email: "n@demo-college.test", course_stream: "engineering", course_year: 1, category: "OBC", district: "Pune", status: "not_shared", eligible: 0, issues: [], checked_at: null },
  ],
};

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
      if (url === "/api/institute/institutions")
        return json([{ id: 1, name: "Demo College", code: "DEMO", district: null, synthetic: true }]);
      if (url.startsWith("/api/institute/dashboard")) return json(board);
      if (url === "/api/institute/analytics?institution_id=1")
        return json({ min_group: 10, students: 3, by_document: [], by_district: [{ group: "other (small groups)", students: 3, with_issue: null }], by_category: [] });
      if (url === "/api/institute/reminders?institution_id=1") return json({ sent: 1, skipped: 0 });
      if (url === "/api/operator/sessions") return json({ id: 7, expires_at: "2026-12-06T12:00:00Z" }, 201);
      if (url === "/api/operator/sessions/7/documents") return json([]);
      if (url === "/api/operator/sessions/7" && method === "DELETE") return Promise.resolve(new Response(null, { status: 204 }));
      if (url === "/api/digilocker/status") return json({ mode: "mock", enabled: true, mock: true });
      if (url === "/api/institutions/join") return json({ institution_id: 1, name: "Demo College", sharing: false });
      return json({});
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

describe("institute dashboard", () => {
  it("shows counts, readable issues, hides small groups and filters by status", async () => {
    renderWithProviders(<InstitutePage />);
    expect(await screen.findByText("Demo College of Engineering (SYNTHETIC)")).toBeInTheDocument();
    expect(screen.getByTestId("count-ready")).toHaveTextContent("1");
    expect(screen.getByTestId("count-not_shared")).toHaveTextContent("1");
    expect(screen.getAllByText("Old financial year – Income certificate").length).toBeGreaterThan(0);
    expect(await screen.findByText("Other (small groups)")).toBeInTheDocument();
    expect(screen.getByText("hidden")).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("Status"), "ready");
    await waitFor(() => expect(calls.some((c) => c.url === "/api/institute/dashboard?status=ready&institution_id=1")).toBe(true));
  });

  it("sends the bulk reminder after confirmation", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    renderWithProviders(<InstitutePage />);
    await userEvent.click(await screen.findByRole("button", { name: "Email students with issues" }));
    expect(await screen.findByText(/Sent 1, skipped 0/)).toBeInTheDocument();
    expect(calls.find((c) => c.url === "/api/institute/reminders?institution_id=1")?.body).toEqual({ status: "issues" });
  });
});

describe("operator mode", () => {
  it("needs the citizen's consent, then starts and ends a session", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    renderWithProviders(<OperatorPage />);
    const start = screen.getByRole("button", { name: "Start session" });
    expect(start).toBeDisabled();
    await userEvent.click(screen.getByLabelText("The citizen heard this and agreed."));
    await userEvent.click(start);
    expect(await screen.findByText("Session 7")).toBeInTheDocument();
    expect(calls.find((c) => c.url === "/api/operator/sessions")?.body).toMatchObject({ citizen_consent: true });
    await userEvent.click(screen.getByRole("button", { name: "End session and delete data" }));
    expect(await screen.findByRole("button", { name: "Start session" })).toBeInTheDocument();
    expect(calls.some((c) => c.method === "DELETE" && c.url === "/api/operator/sessions/7")).toBe(true);
  });
});

describe("student side", () => {
  it("labels the DigiLocker import as a mock and shows the import result", async () => {
    renderWithProviders(<DigiLockerCard />, { route: "/student?digilocker=imported&count=4" });
    expect(await screen.findByText(/MOCK DigiLocker/)).toBeInTheDocument();
    expect(screen.getByText("Imported 4 documents from DigiLocker")).toBeInTheDocument();
  });

  it("joins a college from an invite link without sharing anything yet", async () => {
    renderWithProviders(
      <Routes>
        <Route path="/join/:token" element={<JoinPage />} />
      </Routes>,
      { route: "/join/abc123" },
    );
    expect(await screen.findByText("You joined Demo College.")).toBeInTheDocument();
    expect(screen.getByText(/Your college cannot see anything yet/)).toBeInTheDocument();
    expect(calls.find((c) => c.url === "/api/institutions/join")?.body).toEqual({ token: "abc123" });
  });
});
