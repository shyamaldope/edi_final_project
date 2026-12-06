/** Assistant page: asks the API, shows the answer, tools used, sources and the disclaimer. */
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setAccessToken } from "@/api/client";
import type { ChatReply } from "@/features/assistant/api";
import { changeLanguage } from "@/i18n";
import { StudentAssistantPage } from "@/pages/StudentAssistantPage";

import { renderWithProviders } from "./render";

const DISCLAIMER = "Pre-check only. Final verification by the government authority.";

const answer: ChatReply = {
  answer: "The GR says:\n• \"The annual family income must not exceed Rs. 6,00,000.\"",
  lang: "en",
  tool_calls: [{ tool: "rag_search", args: { question: "x" }, ok: true }],
  sources: [
    { id: "gr:gr_syn_hostel_allowance#2", kind: "gr", label: "gr_syn_hostel_allowance, page 2", scheme_id: "syn_hostel_allowance", doc_id: "gr_syn_hostel_allowance", page: 2, quote: "The annual family income must not exceed Rs. 6,00,000." },
  ],
  guardrail: null,
  disclaimer: DISCLAIMER,
};
const refusal: ChatReply = {
  answer: "I can only help with government scheme eligibility, your documents and your results.",
  lang: "en",
  tool_calls: [],
  sources: [],
  guardrail: "off_topic",
  disclaimer: DISCLAIMER,
};

let bodies: unknown[] = [];

beforeEach(() => {
  bodies = [];
  setAccessToken("t");
  changeLanguage("en");
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = input.toString();
      const body = typeof init?.body === "string" ? (JSON.parse(init.body) as { message: string }) : undefined;
      if (body) bodies.push(body);
      const json = (data: unknown) =>
        Promise.resolve(new Response(JSON.stringify(data), { status: 200, headers: { "Content-Type": "application/json" } }));
      if (url === "/api/assistant/chat") return json(body?.message.includes("poem") ? refusal : answer);
      return json({});
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

describe("assistant page", () => {
  it("sends the question and shows the answer with tools, sources and disclaimer", async () => {
    renderWithProviders(<StudentAssistantPage />);
    await userEvent.type(screen.getByLabelText(/your question/i), "What is the income limit for the hostel allowance?");
    await userEvent.click(screen.getByRole("button", { name: "Ask" }));
    const card = await screen.findByTestId("answer");
    expect(bodies[0]).toEqual({ message: "What is the income limit for the hostel allowance?" });
    expect(card).toHaveTextContent("must not exceed Rs. 6,00,000");
    expect(card).toHaveTextContent("Checked with: GR search");
    expect(within(card).getByRole("button", { name: "GR gr_syn_hostel_allowance, page 2" })).toBeInTheDocument();
    expect(within(card).getByText(DISCLAIMER)).toBeInTheDocument();
  });

  it("labels a refusal and example buttons send their question", async () => {
    renderWithProviders(<StudentAssistantPage />);
    await userEvent.type(screen.getByLabelText(/your question/i), "Write a poem");
    await userEvent.click(screen.getByRole("button", { name: "Ask" }));
    expect(await screen.findByTestId("guardrail")).toHaveTextContent("Off-topic question.");
    await userEvent.click(screen.getByRole("button", { name: "Why would my scholarship be rejected?" }));
    expect(await screen.findAllByTestId("answer")).toHaveLength(2);
    expect(bodies[1]).toEqual({ message: "Why would my scholarship be rejected?" });
  });

  it("is translated", async () => {
    changeLanguage("mr");
    renderWithProviders(<StudentAssistantPage />);
    expect(screen.getByRole("heading", { name: "सहाय्यकाला विचारा" })).toBeInTheDocument();
  });
});
