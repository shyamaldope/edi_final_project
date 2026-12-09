/** Journey v2, J2: "Tell us about yourself", "I don't know", the plain summary, navigation. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setAccessToken } from "@/api/client";
import { StudentNav } from "@/components/StudentNav";
import { ConversationalIntakePanel } from "@/features/intake/ConversationalIntakePanel";
import { PlainSummaryCard } from "@/features/intake/PlainSummaryCard";
import { TellUsPanel } from "@/features/intake/TellUsPanel";
import { changeLanguage } from "@/i18n";
import { StudentDocumentsPage } from "@/pages/StudentDocumentsPage";

import { renderWithProviders } from "./render";

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

let requests: { url: string; method: string; body: unknown }[] = [];
let routes: Record<string, unknown> = {};

beforeEach(() => {
  requests = [];
  routes = {};
  window.localStorage.clear();
  window.sessionStorage.clear();
  setAccessToken("t");
  changeLanguage("en");
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = input.toString();
      const method = init?.method ?? "GET";
      const body = typeof init?.body === "string" ? JSON.parse(init.body) : init?.body;
      requests.push({ url, method, body });
      const path = url.split("?")[0] ?? url;
      const key = `${method} ${path}`;
      if (key in routes) return Promise.resolve(json(200, routes[key]));
      return Promise.resolve(json(200, []));
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

const chip = (field: string, value: unknown, extra: Record<string, unknown> = {}) => ({
  field,
  value,
  raw_snippet: "",
  valid: true,
  error_code: null,
  conflicts_with_document: null,
  ...extra,
});

const emptyPlan = {
  scheme_id: null,
  scheme_name: null,
  portal: null,
  next_questions: [],
  answered_count: 0,
  total_needed: 0,
  unconfirmed_documents: [],
  conflicts: [],
  ready_for_draft: false,
  skipped: [],
};

describe("Tell us about yourself", () => {
  it("shows chips, says what is not used, and saves only the chips the student keeps", async () => {
    routes["POST /api/intake/parse"] = {
      text: "x",
      language: "en",
      unmatched: false,
      mode: "deterministic",
      candidates: [chip("gender", "female"), chip("course_year", 3), chip("annual_family_income", 200000)],
      clarifications: [],
      notes: ["farmer"],
      stated_age: 20,
    };
    routes["POST /api/intake/confirm"] = { saved_fields: ["annual_family_income", "gender"], skipped_locked_fields: [], plan: emptyPlan, workspace: null };
    const user = userEvent.setup();
    renderWithProviders(<TellUsPanel lang="en" />);
    await user.type(screen.getByLabelText("About you"), "I am a girl, third year BTech, father farmer, income 2 lakh");
    await user.click(screen.getByTestId("tell-us-understand"));

    expect(await screen.findByTestId("chip-gender")).toHaveTextContent("Female");
    expect(screen.getByTestId("chip-annual_family_income")).toHaveTextContent("₹2,00,000");
    expect(screen.getByTestId("tell-us-mode")).toHaveTextContent("Understood on our server");
    expect(screen.getByTestId("tell-us-notes")).toHaveTextContent("a farmer in the family");
    expect(requests.some((r) => r.url.includes("/api/intake/confirm"))).toBe(false); // nothing saved yet

    await user.click(within(screen.getByTestId("chip-course_year")).getByRole("button", { name: /Remove/ }));
    await user.click(screen.getByTestId("tell-us-confirm"));
    await waitFor(() => expect(requests.some((r) => r.url.includes("/api/intake/confirm"))).toBe(true));
    const sent = requests.find((r) => r.url.includes("/api/intake/confirm"))?.body as Record<string, unknown>;
    expect(sent.answers).toEqual({ gender: "female", annual_family_income: 200000 });
    expect(sent.stated_age).toBe(20);
    expect(await screen.findByTestId("tell-us-saved")).toHaveTextContent("Saved 2 answers.");
  });

  it("asks a clarifying question and cannot save an implausible sentence", async () => {
    routes["POST /api/intake/parse"] = {
      text: "x",
      language: "en",
      unmatched: false,
      mode: "deterministic",
      candidates: [
        chip("course_level", "ug", { valid: false, error_code: "needs_clarification" }),
        chip("course_year", 3, { valid: false, error_code: "needs_clarification" }),
      ],
      clarifications: [
        { code: "age_course_mismatch", ask: "date_of_birth", fields: ["course_level", "course_year", "date_of_birth"], params: { age: 13, min_age: 18 } },
      ],
      notes: [],
      stated_age: 13,
    };
    const user = userEvent.setup();
    renderWithProviders(<TellUsPanel lang="en" />);
    await user.type(screen.getByLabelText("About you"), "I am 13 years old, third-year BTech");
    await user.click(screen.getByTestId("tell-us-understand"));

    expect(await screen.findByTestId("clarify-age_course_mismatch")).toHaveTextContent("You said you are 13");
    expect(screen.getByText("Nothing from this sentence has been saved.")).toBeInTheDocument();
    expect(screen.getByTestId("tell-us-confirm")).toBeDisabled();
  });

  it("says when Google Gemini understood the text", async () => {
    routes["POST /api/intake/parse"] = {
      text: "x", language: "en", unmatched: false, mode: "gemini", candidates: [chip("gender", "male")], clarifications: [], notes: [],
    };
    const user = userEvent.setup();
    renderWithProviders(<TellUsPanel lang="mr" />);
    await user.type(screen.getByLabelText("About you"), "मी मुलगा आहे");
    await user.click(screen.getByTestId("tell-us-understand"));
    expect(await screen.findByTestId("tell-us-mode")).toHaveTextContent("Google Gemini");
    expect(requests.find((r) => r.url.includes("/parse"))?.body).toEqual({ text: "मी मुलगा आहे", language: "mr" });
  });
});

describe("one question at a time", () => {
  it("'I don't know' skips the question and says which document will answer it", async () => {
    const income = { field: "annual_family_income", type: "integer", values: null, unit: "INR", min: 0, max: null, required: false, section: "profile", reason: "missing_for_profile", needed_by_count: 7, from_documents: ["income_certificate"] };
    routes["GET /api/intake/next"] = { ...emptyPlan, next_questions: [income] };
    const user = userEvent.setup();
    renderWithProviders(<ConversationalIntakePanel />);
    expect(await screen.findByTestId("intake-needed-by")).toHaveTextContent("Used by 7 schemes");
    routes["GET /api/intake/next"] = { ...emptyPlan, skipped: [income] };
    await user.click(screen.getByTestId("intake-dont-know"));

    await waitFor(() => expect(requests.some((r) => r.url.includes("skip=annual_family_income"))).toBe(true));
    expect(await screen.findByTestId("intake-later")).toHaveTextContent("will come from your Income certificate");
    expect(JSON.parse(window.localStorage.getItem("intake.skipped") ?? "[]")).toEqual(["annual_family_income"]);
  });
});

describe("plain summary", () => {
  it("shows the four groups, the top schemes with reasons and the disclaimer", async () => {
    routes["GET /api/intake/summary"] = {
      counts: { eligible: 2, eligible_check: 1, need_info: 3, not_eligible: 9 },
      top: [
        { scheme_id: "a", scheme_name: { en: "Scheme A" }, group: "eligible", failed: null, missing: [], manual_checks: 0 },
        { scheme_id: "b", scheme_name: { en: "Scheme B" }, group: "need_info", failed: null, missing: ["annual_family_income"], manual_checks: 0 },
      ],
      items: [],
      disclaimer: "Pre-check only. Final verification by the government authority.",
    };
    renderWithProviders(<PlainSummaryCard />);
    expect(await screen.findByTestId("summary-not_eligible")).toHaveTextContent("9 Not eligible");
    expect(screen.getByTestId("summary-eligible_check")).toHaveTextContent("Eligible, one thing to check yourself");
    expect(screen.getByText("Scheme B")).toBeInTheDocument();
    expect(screen.getByText(/Still needed: Annual family income/)).toBeInTheDocument();
    expect(screen.getByTestId("summary-see-all")).toHaveAttribute("href", "/student/results");
    expect(screen.getByText("Pre-check only. Final verification by the government authority.")).toBeInTheDocument();
  });
});

describe("navigation and the front door", () => {
  it("shows About you -> Your schemes -> Your documents -> Your applications, and Ask", async () => {
    renderWithProviders(<StudentNav />);
    const links = await screen.findAllByRole("link");
    const names = links.map((l) => l.textContent ?? "");
    expect(names.filter((n) => /^\d\./.test(n)).map((n) => n.slice(0, 2))).toEqual(["1.", "2.", "3.", "4."]);
    expect(screen.getByText("1. About you").closest("a")).toHaveAttribute("href", "/student/about");
    expect(screen.getByText("4. Your applications").closest("a")).toHaveAttribute("href", "/student/applications");
    expect(screen.getByTestId("nav-ask")).toHaveAttribute("href", "/student/about?mode=ask");
  });

  it("sends a brand-new student to 'Tell us about yourself'", async () => {
    routes["GET /api/consents"] = [];
    routes["GET /api/profile/form"] = { sections: [], answered: 0, total: 5, percent: 0 };
    renderWithProviders(
      <Routes>
        <Route path="/student" element={<StudentDocumentsPage />} />
        <Route path="/student/about" element={<p>front door</p>} />
      </Routes>,
      { route: "/student" },
    );
    expect(await screen.findByText("front door")).toBeInTheDocument();
  });
});
