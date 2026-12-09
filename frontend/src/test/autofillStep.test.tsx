/** Journey v2, J5: the autofill step gives a one-time code only after the review gate,
 * and always says it works on the MOCK portal only for now. */
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setAccessToken } from "@/api/client";
import { AutofillStep } from "@/features/applications/AutofillStep";
import type { Workspace } from "@/features/applications/api";
import { changeLanguage } from "@/i18n";
import en from "@/i18n/en.json";

import { renderWithProviders } from "./render";

const ws = (over: Partial<Workspace>) =>
  ({ scheme_id: "mh_obc_post_matric", portal: "MahaDBT", form_maps: ["mahadbt_base_profile", "mh_obc_post_matric", "rules"], fill_ready: false, ...over }) as Workspace;
let calls: { url: string; method: string }[] = [];

beforeEach(() => {
  setAccessToken("t");
  changeLanguage("en");
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ url: input.toString(), method: init?.method ?? "GET" });
      return Promise.resolve(
        new Response(JSON.stringify({ code: "ABCD2345", expires_at: "2026-12-09T10:05:00Z" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      );
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

describe("autofill step", () => {
  it("is locked until the details are approved, and says it is mock-only", () => {
    renderWithProviders(<AutofillStep w={ws({})} />);
    expect(screen.getByTestId("autofill-locked")).toHaveTextContent(en.apply.autofill.locked);
    expect(screen.getByText(en.apply.autofill.mockOnly)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: en.apply.autofill.getCode })).not.toBeInTheDocument();
    expect(calls).toEqual([]);
  });

  it("gives a one-time code after approval and links the mock pages", async () => {
    renderWithProviders(<AutofillStep w={ws({ fill_ready: true })} />);
    await userEvent.click(screen.getByRole("button", { name: en.apply.autofill.getCode }));
    expect(await screen.findByText("ABCD2345")).toBeInTheDocument();
    expect(calls).toEqual([{ url: "/api/applications/mh_obc_post_matric/fill-code", method: "POST" }]);
    expect(screen.getByRole("link", { name: en.apply.autofill.mockProfile })).toHaveAttribute("href", "/mock-portal/mahadbt-profile.html");
    expect(screen.getByRole("link", { name: en.apply.autofill.mockScheme })).toHaveAttribute("href", "/mock-portal/scheme-mh_obc_post_matric.html");
  });

  it("offers no scheme page for a scheme without researched fields", () => {
    renderWithProviders(<AutofillStep w={ws({ scheme_id: "mh_other", portal: "NSP", form_maps: ["nsp_otr_base", "rules"] })} />);
    expect(screen.getByRole("link", { name: en.apply.autofill.mockProfile })).toHaveAttribute("href", "/mock-portal/nsp-otr.html");
    expect(screen.queryByRole("link", { name: en.apply.autofill.mockScheme })).not.toBeInTheDocument();
  });
});
