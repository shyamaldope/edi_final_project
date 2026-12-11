import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ConversationalIntakePanel } from "@/features/intake/ConversationalIntakePanel";
import { PlainSummaryCard } from "@/features/intake/PlainSummaryCard";
import { YourDetailsCard } from "@/features/intake/YourDetailsCard";

import { renderWithProviders } from "./render";

const fetchMock = vi.fn();

describe("ConversationalIntakePanel", () => {
  beforeEach(() => {
    fetchMock.mockReset();
    vi.stubGlobal("fetch", fetchMock);
  });

  it("shows next question, parses input, displays document conflict, and confirms edited value", async () => {
    fetchMock.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.endsWith("/api/intake/next")) {
        return new Response(
          JSON.stringify({
            scheme_id: null,
            scheme_name: null,
            portal: null,
            next_questions: [
              {
                field: "annual_family_income",
                type: "integer",
                values: null,
                unit: "INR",
                min: 0,
                max: 100000000,
                required: false,
                section: "profile",
                reason: "missing_for_profile",
              },
            ],
            answered_count: 2,
            total_needed: 10,
            unconfirmed_documents: [],
            conflicts: [],
            ready_for_draft: false,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/api/intake/parse") && init?.method === "POST") {
        return new Response(
          JSON.stringify({
            text: "1.5 lakh",
            language: "en",
            candidates: [
              {
                field: "annual_family_income",
                value: 150000,
                raw_snippet: "1.5 lakh",
                valid: true,
                error_code: null,
                conflicts_with_document: {
                  document_type: "income_certificate",
                  document_value: 140000,
                },
              },
            ],
            unmatched: false,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/api/intake/confirm") && init?.method === "POST") {
        return new Response(
          JSON.stringify({
            saved_fields: ["annual_family_income"],
            skipped_locked_fields: [],
            plan: {
              scheme_id: null,
              scheme_name: null,
              portal: null,
              next_questions: [],
              answered_count: 3,
              total_needed: 10,
              unconfirmed_documents: [],
              conflicts: [],
              ready_for_draft: true,
            },
            workspace: null,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response("{}", { status: 404 });
    });

    const user = userEvent.setup();
    renderWithProviders(<ConversationalIntakePanel />);

    expect(await screen.findByTestId("intake-current-question")).toHaveTextContent(
      /Annual family income/i,
    );

    const input = screen.getByLabelText(/Type or speak your answer/i);
    await user.type(input, "1.5 lakh");
    await user.click(screen.getByRole("button", { name: /Review answer/i }));

    expect(await screen.findByTestId("intake-candidates")).toBeInTheDocument();
    expect(screen.getByText(/140000/)).toBeInTheDocument();

    const editInput = screen.getByDisplayValue("150000");
    await user.clear(editInput);
    await user.type(editInput, "140000");
    await user.click(screen.getByRole("button", { name: /Confirm & Save/i }));

    await waitFor(() => {
      expect(screen.getByTestId("intake-all-complete")).toBeInTheDocument();
    });
  });

  it("handles voice transcript, microphone denial, and unsupported browser fallback", async () => {
    fetchMock.mockImplementation(async (url: string) => {
      if (url.includes("/api/intake/next")) {
        return new Response(
          JSON.stringify({
            scheme_id: "mh_dte_shahu_fee_ebc",
            scheme_name: { en: "Shahu EBC" },
            portal: "MahaDBT",
            next_questions: [
              {
                field: "domicile_state",
                type: "enum",
                values: ["MH", "OTHER"],
                unit: null,
                min: null,
                max: null,
                required: false,
                section: "profile",
                reason: "missing_for_profile",
              },
            ],
            answered_count: 1,
            total_needed: 5,
            unconfirmed_documents: [
              { document_id: 7, doc_type: "income_certificate", filename: "inc.pdf", fields: { annual_family_income: 120000 } },
            ],
            conflicts: [],
            ready_for_draft: false,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response("{}", { status: 404 });
    });

    // 1. Unsupported browser: no SpeechRecognition -> no mic button, text input works
    delete (window as unknown as Record<string, unknown>).SpeechRecognition;
    delete (window as unknown as Record<string, unknown>).webkitSpeechRecognition;
    const { unmount } = renderWithProviders(<ConversationalIntakePanel schemeId="mh_dte_shahu_fee_ebc" />);
    expect(await screen.findByTestId("intake-unconfirmed-docs")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Start voice input/i })).not.toBeInTheDocument();
    unmount();

    // 2. Supported browser: transcript & mic denial
    const speechRef: {
      current: {
        onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
        onerror: ((e: { error: string }) => void) | null;
      } | null;
    } = { current: null };
    class MockSpeech {
      lang = "en-IN";
      interimResults = false;
      continuous = false;
      onresult = null;
      onerror = null;
      onend = null;
      constructor() {
        speechRef.current = this;
      }
      start() {}
      stop() {}
    }
    vi.stubGlobal("SpeechRecognition", MockSpeech);

    const user = userEvent.setup();
    renderWithProviders(<ConversationalIntakePanel schemeId="mh_dte_shahu_fee_ebc" />);
    const micBtn = await screen.findByRole("button", { name: /Start voice input/i });
    await user.click(micBtn);
    speechRef.current?.onresult?.({ results: [[{ transcript: "Maharashtra" }]] });
    await waitFor(() => {
      expect(screen.getByLabelText(/Type or speak your answer/i)).toHaveValue("Maharashtra");
    });

    // Simulate mic permission denial
    speechRef.current?.onerror?.({ error: "not-allowed" });
    expect(await screen.findByText(/Voice input unavailable or blocked/i)).toBeInTheDocument();
  });

  it("shows field-specific placeholder, red validation error for invalid percentage, and honest scheme totals", async () => {
    fetchMock.mockImplementation(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/intake/next")) {
        return new Response(
          JSON.stringify({
            scheme_id: null,
            scheme_name: null,
            portal: null,
            next_questions: [
              {
                field: "ssc_percentage",
                type: "number",
                values: null,
                unit: "percent",
                min: 0,
                max: 100,
                required: true,
                section: "profile",
                reason: "missing_for_profile",
              },
            ],
            answered_count: 1,
            total_needed: 2,
            unconfirmed_documents: [],
            conflicts: [],
            ready_for_draft: false,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/api/intake/summary")) {
        return new Response(
          JSON.stringify({
            counts: { eligible: 0, eligible_check: 0, need_info: 23, not_eligible: 4 },
            total_schemes: 69,
            not_applicable: 42,
            top: [],
            items: [],
            disclaimer: "Pre-check only.",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response("{}", { status: 404 });
    });

    const user = userEvent.setup();
    renderWithProviders(
      <>
        <ConversationalIntakePanel />
        <PlainSummaryCard />
      </>,
    );

    const input = await screen.findByLabelText(/Type or speak your answer/i);
    expect(input).toHaveAttribute("placeholder", "e.g. 78.5 or 82%");
    expect(input).not.toHaveAttribute("placeholder", expect.stringContaining("1.5 lakh"));

    await user.type(input, "abc");
    await user.click(screen.getByRole("button", { name: /Review answer/i }));

    const err = await screen.findByTestId("intake-field-error");
    expect(err).toHaveTextContent(/valid percentage/i);
    expect(fetchMock.mock.calls.some(([u]) => String(u).includes("/api/intake/parse"))).toBe(false);

    expect(await screen.findByTestId("summary-total-breakdown")).toHaveTextContent(
      "27 matching your profile + 42 for other courses/categories = 69 total schemes",
    );
  });

  it("renders YourDetailsCard with the user's saved answers and Change my answers link", async () => {
    fetchMock.mockImplementation(async (input: RequestInfo | URL) => {
      if (String(input).includes("/api/profile/form")) {
        return new Response(
          JSON.stringify({
            sections: [
              {
                id: "basic",
                fields: [
                  { field: "course_level", value: "ug", source: "typed", type: "enum" },
                  { field: "annual_family_income", value: 150000, source: "typed", type: "integer" },
                ],
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response("{}", { status: 404 });
    });

    renderWithProviders(<YourDetailsCard />);
    expect(await screen.findByTestId("your-details-card")).toBeInTheDocument();
    expect(screen.getByText("Undergraduate")).toBeInTheDocument();
    expect(screen.getByText("₹1,50,000")).toBeInTheDocument();
    expect(screen.getByTestId("change-my-answers")).toHaveAttribute("href", "/student/profile");
  });
});
