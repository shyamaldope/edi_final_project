/** Phase 8 pages: college dashboard, operator mode, DigiLocker card, join link. */
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { StrictMode } from "react";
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
      if (url === "/api/institute/invites?institution_id=1")
        return json({
          delivery_mode: "console",
          summary: { total_invited: 1, pending: 1, joined: 0, consent_pending: 0, sharing_data: 0, expired_or_failed: 0 },
          invitations: [{ id: 10, email: "pending@example.test", course_stream: "engineering", course_year: 2, category: "OBC", district: "Pune", status: "pending", delivery_status: "sent", delivery_error: null, consent_status: "not_joined", created_at: null, sent_at: null, expires_at: null, used_at: null, revoked_at: null }],
        });
      if (url === "/api/institute/invites/preview?institution_id=1")
        return json({
          total: 1,
          ready: 1,
          invalid: 0,
          duplicate: 0,
          already_member: 0,
          already_invited: 0,
          delivery_mode: "console",
          rows: [{ row_number: 1, email: "new@example.test", course_stream: "engineering", course_year: 1, category: "OBC", district: "Pune", status: "ready", reason: null }],
        });
      if (url === "/api/institute/invites/send?institution_id=1")
        return json({ delivery_mode: "console", sent: 1, failed: 0, skipped: 0, invitations: [] });
      if (url === "/api/institute/invites/10/resend?institution_id=1")
        return json({ delivery_mode: "console", sent: 1, failed: 0 });
      if (url === "/api/institute/invites/10/revoke?institution_id=1")
        return Promise.resolve(new Response(null, { status: 204 }));
      if (url === "/api/operator/dashboard")
        return json({
          today_total: 0,
          today_active: 0,
          today_completed: 0,
          applications_prepared: 0,
          submission_integration_available: false,
          session_ttl_minutes: 60,
          active_sessions: [],
        });
      if (url === "/api/operator/sessions")
        return json({ id: 7, assistance_id: "CSC-20261209-0007", created_at: "2026-12-09T10:00:00Z", expires_at: new Date(Date.now() + 55 * 60_000).toISOString(), minutes_remaining: 55, language: "mr", documents_count: 0 }, 201);
      if (url === "/api/operator/sessions/7/profile-form")
        return json({ sections: [{ key: "basics", fields: [{ field: "domicile_state", type: "string", value: null, locked: false, required: false, needed_by: [] }], answered: 0, total: 1 }], answered: 0, total: 1, percent: 0, update_year_reminder: false });
      if (url === "/api/operator/sessions/7/documents") return json([]);
      if (url === "/api/operator/sessions/7/consistency")
        return json({ issues: [], profile: { values: {}, documents: [] } });
      if (url === "/api/operator/sessions/7/results")
        return json({
          as_of: "2026-12-09",
          results: [
            {
              scheme_id: "mahadbt_post_matric",
              scheme_name: { en: "MahaDBT Post Matric", mr: "महाडीबीटी", hi: "महाडीबीटी" },
              status: "ELIGIBLE",
              department: "Social Justice",
              portal: "MahaDBT",
              synthetic: false,
              benefit_amount: 5000,
              application_window: { start: null, end: null },
              missing_fields: [],
              unmapped_conditions: [],
              unverified_rules: [],
              guideline_urls: [],
              document_checks: [],
              trace: { kind: "condition", id: "c1", field: "domicile_state", op: "eq", expected: "Maharashtra", found: "Maharashtra", result: "pass", value_source: { method: "typed", trust: "low" }, children: [] },
            },
          ],
          roadmap: [],
          benefit: { total_verified: 5000, schemes_with_amount: 1, schemes_without_verified_amount: [] },
          consistency: { issues: [], profile: { values: {}, documents: [] } },
          answers: {},
          questions: [],
          other_level: [],
          not_relevant: [],
          rules_review: {},
          disclaimer: "Pre-check only. Final verification by the government authority.",
        });
      if (url === "/api/operator/sessions/7/applications/mahadbt_post_matric" && method === "GET")
        return json({
          scheme_id: "mahadbt_post_matric",
          scheme_name: { en: "MahaDBT Post Matric", mr: "महाडीबीटी", hi: "महाडीबीटी" },
          stage: "preparing",
          fields: [
            { field: "domicile_state", type: "string", values: null, unit: null, value: "Maharashtra", source: "typed", document_type: null, locked: false, required: true, rule_result: "pass" },
          ],
          missing_fields: [],
          document_checks: [],
          detailed_checklist: [
            {
              key: "marksheet:ssc",
              doc_type: "marksheet",
              qualification_level: "ssc",
              title: "10th / SSC Marksheet",
              qualification_ref: "Class 10 (SSC)",
              reason: "Mark sheet of 10th (S.S.C) & Onwards",
              requirement: "mandatory",
              multiple: false,
              instructions: "Upload your 10th SSC marksheet.",
              supported_formats: ["JPG", "PNG", "PDF"],
              max_size_mb: 5,
              pack_max_kb: 500,
              upload_status: "uploaded",
              extraction_status: "extracted",
              review_status: "confirmed",
              reused: true,
            },
          ],
          qualifications: [
            {
              document_id: 1,
              filename: "ssc.jpg",
              qualification_level: "ssc",
              board_or_university: "MSBSHSE",
              course: null,
              passing_year: 2021,
              percentage: 88.5,
              sgpa: null,
              cgpa: null,
              marks_obtained: null,
              total_marks: null,
              result_status: null,
              confirmed: true,
            },
          ],
          sections: [
            {
              key: "academic",
              fields: [
                { field: "ssc_percentage", type: "number", values: null, unit: "%", value: 88.5, source: "document", document_type: "marksheet", locked: true, required: true, rule_result: "pass" },
              ],
            },
          ],
          official_link: "https://mahadbt.maharashtra.gov.in",
          official_reference: null,
          government_status: "not_reported",
          fill_ready: false,
          disclaimer: "Pre-check only. Final verification by the government authority.",
        });
      if (url === "/api/operator/sessions/7/applications/mahadbt_post_matric" && method === "POST")
        return json({
          workspace: {
            scheme_id: "mahadbt_post_matric",
            scheme_name: { en: "MahaDBT Post Matric", mr: "महाडीबीटी", hi: "महाडीबीटी" },
            stage: "approved",
            fields: [
              { field: "domicile_state", type: "string", values: null, unit: null, value: "Maharashtra", source: "typed", document_type: null, locked: false, required: true, rule_result: "pass" },
            ],
            missing_fields: [],
            document_checks: [],
            official_link: "https://mahadbt.maharashtra.gov.in",
            official_reference: null,
            government_status: "not_reported",
            fill_ready: true,
            disclaimer: "Pre-check only. Final verification by the government authority.",
          },
          official_link: null,
        });
      if (url === "/api/schemes") return json([]);
      if (url.startsWith("/api/operator/sessions/7") && method === "DELETE")
        return Promise.resolve(new Response(null, { status: 204 }));
      if (url === "/api/digilocker/status") return json({ mode: "mock", enabled: true, mock: true });
      if (url === "/api/auth/refresh")
        return json({ access_token: "tok", expires_in: 900, user: { id: 5, email: "student@example.test", full_name: "Student", role: "student", preferred_language: "en" } });
      if (url === "/api/institutions/invite/abc123")
        return json({ status: "valid", institution_name: "Demo College", email: "student@example.test", course_stream: null, course_year: null, category: null, district: null, expires_at: null, account_exists: true, delivery_mode: "console" });
      if (url === "/api/consents") return json([]);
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

  it("previews CSV, sends invitations, and resends or revokes", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    renderWithProviders(<InstitutePage />);
    expect(await screen.findByText("pending@example.test")).toBeInTheDocument();
    const file = new File(["email\nnew@example.test\n"], "invites.csv", { type: "text/csv" });
    await userEvent.upload(screen.getByLabelText("Student list (CSV)"), file);
    expect(await screen.findByText(/1 ready/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Send Invitations (1)" }));
    expect(await screen.findByText(/Sent: 1 · Failed: 0/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Revoke" }));
    expect(calls.some((c) => c.url === "/api/institute/invites/10/revoke?institution_id=1")).toBe(true);
  });
  it("shows batch progress, retries failed invitations, and recovers from tracking error", async () => {
    let failOnce = true;
    const baseFetch = globalThis.fetch;
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const url = input.toString();
        const method = init?.method ?? "GET";
        if (url === "/api/institute/invites?institution_id=1") {
          calls.push({ url, method });
          if (failOnce) {
            failOnce = false;
            return json({ detail: "temporary_error" }, 500);
          }
          return json({
            delivery_mode: "smtp",
            smtp_configured: true,
            smtp_error: null,
            active_batch: {
              id: 9,
              status: "completed_with_errors",
              delivery_mode: "smtp",
              total: 80,
              queued: 0,
              sending: 0,
              smtp_accepted: 79,
              failed: 1,
              retrying: 0,
              skipped: 0,
              error: null,
              started_at: null,
              finished_at: null,
            },
            summary: {
              total_invited: 80,
              pending: 79,
              smtp_accepted: 79,
              failed: 1,
              joined: 0,
              consent_pending: 0,
              sharing_data: 0,
              expired: 0,
              revoked: 0,
              expired_or_failed: 1,
            },
            invitations: [
              {
                id: 50,
                email: "fail50@example.test",
                course_stream: "engineering",
                course_year: 2,
                category: "OBC",
                district: "Pune",
                status: "failed",
                delivery_status: "failed",
                delivery_error: "Recipient refused",
                attempts: 1,
                consent_status: "not_joined",
                created_at: "2026-12-09T10:00:00Z",
                sent_at: null,
                expires_at: "2026-12-16T10:00:00Z",
                used_at: null,
                revoked_at: null,
              },
            ],
          });
        }
        if (url === "/api/institute/invites/retry-failed?institution_id=1" && method === "POST") {
          calls.push({ url, method });
          return json({
            id: 10,
            status: "completed",
            delivery_mode: "smtp",
            total: 1,
            queued: 0,
            sending: 0,
            smtp_accepted: 1,
            failed: 0,
            retrying: 0,
            skipped: 0,
            error: null,
            started_at: null,
            finished_at: null,
          });
        }
        return baseFetch(input, init);
      }),
    );
    renderWithProviders(<InstitutePage />);
    const retryLoad = await screen.findByRole("button", { name: "Retry" });
    await userEvent.click(retryLoad);
    expect(await screen.findByTestId("invite-batch-progress")).toBeInTheDocument();
    expect(screen.getByText(/SMTP Accepted: 79/)).toBeInTheDocument();
    const retryFailedBtn = await screen.findByRole("button", { name: /Retry Failed \(1\)/i });
    await userEvent.click(retryFailedBtn);
    expect(calls.some((c) => c.url.includes("/api/institute/invites/retry-failed") && c.method === "POST")).toBe(true);
  });
});

describe("operator mode", () => {
  it("shows dashboard, needs citizen consent, runs workflow and cleans up session", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    renderWithProviders(<OperatorPage />);
    await userEvent.click(await screen.findByTestId("start-new-assistance"));
    const start = screen.getByRole("button", { name: "Start assistance session" });
    expect(start).toBeDisabled();
    await userEvent.click(
      screen.getByLabelText("The student heard this, understands the helper will see their data on screen, and agreed."),
    );
    await userEvent.click(start);
    expect(await screen.findByText(/CSC-20261209-0007/)).toBeInTheDocument();
    expect(calls.find((c) => c.url === "/api/operator/sessions")?.body).toMatchObject({ citizen_consent: true });
    // Navigate to Eligibility -> click Apply for Scheme -> Documents -> Autofill -> Review -> Portal -> Cleanup
    await userEvent.click(screen.getByRole("button", { name: "3. Eligibility & Scheme" }));
    expect(await screen.findByTestId("eligibility-groups")).toBeInTheDocument();
    await userEvent.click(await screen.findByTestId("apply-mahadbt_post_matric"));
    expect(await screen.findByTestId("detailed-checklist")).toBeInTheDocument();
    expect(screen.getByText("Upload your 10th SSC marksheet.")).toBeInTheDocument();
    expect(screen.getByTestId("qualification-records")).toBeInTheDocument();
    expect(await screen.findByText(/The student—not the helper—must review and confirm/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Proceed to application autofill" }));
    expect(await screen.findByDisplayValue("88.5")).toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: "Save draft & review" }));
    await userEvent.click(await screen.findByRole("checkbox"));
    await userEvent.click(screen.getByRole("button", { name: "Confirm & prepare application" }));
    expect(await screen.findByText(/ClearElig does not automatically submit/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "End session" }));
    expect(await screen.findByText(/not been downloaded or printed yet/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "End assistance & delete temporary data" }));
    expect(await screen.findByTestId("start-new-assistance")).toBeInTheDocument();
    expect(
      calls.some((c) => c.method === "DELETE" && c.url.startsWith("/api/operator/sessions/7") && c.url.includes("steps_done=consent")),
    ).toBe(true);
  });
});

describe("student side", () => {
  it("labels the DigiLocker import as a mock and shows the import result", async () => {
    renderWithProviders(<DigiLockerCard />, { route: "/student?digilocker=imported&count=4" });
    expect(await screen.findByText(/MOCK DigiLocker/)).toBeInTheDocument();
    expect(screen.getByText("Imported 4 documents from DigiLocker")).toBeInTheDocument();
  });

  it("joins a college from an invite link once even in StrictMode and saves consent", async () => {
    renderWithProviders(
      <StrictMode>
        <Routes>
          <Route path="/join/:token" element={<JoinPage />} />
        </Routes>
      </StrictMode>,
      { route: "/join/abc123" },
    );
    expect(await screen.findByText("You joined Demo College.")).toBeInTheDocument();
    expect(screen.getByText(/Your college cannot see anything yet/)).toBeInTheDocument();
    expect(calls.filter((c) => c.url === "/api/institutions/join")).toHaveLength(1);
    expect(calls.find((c) => c.url === "/api/institutions/join")?.body).toEqual({ token: "abc123" });
    await userEvent.click(screen.getByRole("button", { name: "Allow sharing with college" }));
    expect(await screen.findByText(/Sharing enabled/)).toBeInTheDocument();
    expect(calls.find((c) => c.url === "/api/consents" && c.method === "POST")?.body).toEqual({
      purpose: "share_institute",
      granted: true,
    });
  });
});
