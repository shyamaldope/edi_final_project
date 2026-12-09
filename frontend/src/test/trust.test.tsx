/** Journey v2 J1: honest rules-review label and the Gemini gate note on the consent card. */
import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setAccessToken } from "@/api/client";
import { ConsentCard } from "@/features/documents/ConsentCard";
import { RulesReviewLabel } from "@/features/results/RulesReviewLabel";
import { changeLanguage } from "@/i18n";

import { renderWithProviders } from "./render";

describe("RulesReviewLabel", () => {
  beforeEach(() => changeLanguage("en"));

  it("says 'not yet reviewed' unless a person signed off with a name and a date", () => {
    const { rerender } = render(<RulesReviewLabel review={undefined} />);
    expect(screen.getByText("Rules not yet reviewed by a person")).toBeInTheDocument();
    rerender(<RulesReviewLabel review={{ reviewed_by: "S. Dope", reviewed_on: null }} />);
    expect(screen.getByText("Rules not yet reviewed by a person")).toBeInTheDocument();
    rerender(<RulesReviewLabel review={{ reviewed_by: "S. Dope", reviewed_on: "2026-12-15" }} />);
    expect(screen.getByText("Rules reviewed by S. Dope on 2026-12-15")).toBeInTheDocument();
  });

  it("is translated", () => {
    changeLanguage("mr");
    render(<RulesReviewLabel review={null} />);
    expect(screen.getByText("नियम अजून कोणत्याही व्यक्तीने तपासलेले नाहीत")).toBeInTheDocument();
  });
});

describe("ConsentCard AI gate note", () => {
  beforeEach(() => {
    changeLanguage("en");
    setAccessToken("t");
  });
  afterEach(() => vi.unstubAllGlobals());

  function stubDocAi(reason: string) {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(
          JSON.stringify({ available: true, vision: true, consented: true, allowed: reason === "ok", reason }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      ),
    );
  }

  it("explains why AI reading stays off for a student under 18", async () => {
    stubDocAi("under_18");
    renderWithProviders(<ConsentCard consents={[]} />);
    expect(await screen.findByText(/only for students aged 18 or older/)).toBeInTheDocument();
    expect(screen.getByText(/only if I am 18 or older/)).toBeInTheDocument();
  });

  it("shows no note when every gate passes", async () => {
    stubDocAi("ok");
    renderWithProviders(<ConsentCard consents={[]} />);
    expect(await screen.findByText(/only if I am 18 or older/)).toBeInTheDocument();
    expect(screen.queryByText(/only for students aged 18 or older/)).not.toBeInTheDocument();
  });
});
