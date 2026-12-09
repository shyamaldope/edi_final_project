/** Cross-document check panel: issues worst first, side-by-side compare with a diff. */
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setAccessToken } from "@/api/client";
import type { ConsistencyReport } from "@/features/documents/api";
import { ConsistencyPanel } from "@/features/documents/ConsistencyPanel";
import { changeLanguage } from "@/i18n";

import { renderWithProviders } from "./render";

const report: ConsistencyReport = {
  issues: [
    {
      code: "name_mismatch",
      severity: "fail",
      field: "name",
      reference: {
        document_id: 1,
        doc_type: "aadhaar",
        field: "name",
        field_id: 11,
        value: "Priya Sunil Patil",
        page: 1,
        bbox: [0.1, 0.2, 0.5, 0.25],
        trust: "high",
      },
      documents: [
        {
          document_id: 2,
          doc_type: "caste_certificate",
          field: "name",
          field_id: 21,
          value: "Priya Sunil Pawar",
          page: 1,
          bbox: [0.1, 0.3, 0.5, 0.35],
          trust: "medium",
        },
      ],
      detail: {
        verdict: "major",
        reason: "different",
        diff_reference: [
          ["equal", "Priya Sunil Pa"],
          ["changed", "til"],
        ],
        diff_document: [
          ["equal", "Priya Sunil Pa"],
          ["changed", "war"],
        ],
      },
    },
    {
      code: "missing_document",
      severity: "fail",
      field: null,
      reference: null,
      documents: [],
      detail: { doc_type: "income_certificate" },
    },
    {
      code: "caste_validity_missing",
      severity: "warn",
      field: "category",
      reference: null,
      documents: [
        {
          document_id: 2,
          doc_type: "caste_certificate",
          field: "category",
          field_id: 22,
          value: "OBC",
          page: 1,
          bbox: null,
          trust: "medium",
        },
      ],
      detail: {},
    },
  ],
  profile: { values: {} },
};

let body: ConsistencyReport = report;
let pages: string[] = [];

beforeEach(() => {
  body = report;
  pages = [];
  setAccessToken("t");
  changeLanguage("en");
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => undefined }));
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      const url = input.toString();
      if (url === "/api/consistency") {
        return Promise.resolve(
          new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } }),
        );
      }
      pages.push(url);
      return Promise.resolve(new Response(new Blob(["png"]), { status: 200 }));
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

describe("consistency panel", () => {
  it("lists the issues with translated text and severity", async () => {
    renderWithProviders(<ConsistencyPanel />);
    const list = await screen.findByRole("list", { name: "Do your documents agree?" });
    const items = within(list).getAllByRole("listitem");
    expect(items).toHaveLength(3);
    expect(items[0]).toHaveTextContent("The name on your Caste certificate is different from your Aadhaar card.");
    expect(items[0]).toHaveTextContent("Problem");
    expect(items[1]).toHaveTextContent("Your Income certificate is missing.");
    expect(items[2]).toHaveTextContent("Please check");
    // Only a mismatch with two documents can be compared side by side.
    expect(within(items[1] as HTMLElement).queryByRole("button")).toBeNull();
  });

  it("opens the side-by-side view with both images and the differing letters", async () => {
    const user = userEvent.setup();
    renderWithProviders(<ConsistencyPanel />);
    await user.click(await screen.findByRole("button", { name: "Compare" }));
    const view = screen.getByTestId("side-by-side");
    expect(view).toHaveTextContent("Most reliable document: Aadhaar card");
    expect(view).toHaveTextContent("Document with the difference: Caste certificate");
    const marks = view.querySelectorAll("mark");
    expect([...marks].map((m) => m.textContent)).toEqual(["til", "war"]);
    expect(await within(view).findAllByRole("img")).toHaveLength(2);
    expect(pages).toEqual(expect.arrayContaining(["/api/documents/1/pages/1", "/api/documents/2/pages/1"]));
    expect(view).toHaveTextContent("Signature checked (DigiLocker or Secure QR)");
  });

  it("says so when everything agrees, in Marathi too", async () => {
    body = { issues: [], profile: { values: {} } };
    changeLanguage("mr");
    renderWithProviders(<ConsistencyPanel />);
    expect(await screen.findByText("तुमच्या कागदपत्रांमध्ये कोणताही फरक आढळला नाही")).toBeInTheDocument();
  });
});
