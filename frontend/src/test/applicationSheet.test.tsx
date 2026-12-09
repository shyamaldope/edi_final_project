/** Journey v2, J4: the application sheet on screen. Fields named on the official page
 * and "You enter this on the portal" are listed apart, every value has a copy button
 * and says where it came from, sensitive fields never show a value, and the PDF and
 * pack downloads go to the scheme's own endpoints. */
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setAccessToken } from "@/api/client";
import { ApplicationSheet } from "@/features/applications/ApplicationSheet";
import type { ApplicationField, Workspace } from "@/features/applications/api";
import { changeLanguage } from "@/i18n";
import en from "@/i18n/en.json";
import hi from "@/i18n/hi.json";
import mr from "@/i18n/mr.json";

import { renderWithProviders } from "./render";

function field(over: Partial<ApplicationField>): ApplicationField {
  return {
    field: "x",
    type: "string",
    values: null,
    unit: null,
    value: null,
    source: null,
    document_type: null,
    locked: false,
    required: false,
    rule_result: null,
    value_status: null,
    verification: "unknown",
    on_portal: true,
    ...over,
  };
}

const ws = {
  scheme_id: "mh_obc_post_matric",
  scheme_name: { en: "Post Matric Scholarship to OBC Students" },
  form_maps: ["mahadbt_base_profile", "mh_obc_post_matric", "rules"],
  sections: [
    {
      key: "personal",
      fields: [
        field({ field: "account.full_name", form_key: "applicant_name", value: "Priya Patil", source: "account", value_status: "typed", locked: true }),
        field({ field: "gender", form_key: "gender", type: "enum", value: "female", source: "typed", value_status: "typed" }),
      ],
    },
    {
      key: "category_income",
      fields: [
        field({
          field: "annual_family_income",
          form_key: "annual_family_income",
          type: "integer",
          value: 240000,
          source: "document",
          value_status: "from_document",
          document_type: "income_certificate",
          locked: true,
          verification: "official_source",
          on_portal: false,
          source_url: "https://mahadbt.maharashtra.gov.in/x",
          basis: "Family income certificate",
        }),
      ],
    },
    { key: "address", fields: [field({ field: "pincode", form_key: "pincode" })] },
    {
      key: "family_special",
      fields: [field({ field: "father_deceased", form_key: "father_deceased", type: "boolean", value: false, source: "draft", value_status: "typed", verification: "official_source", on_portal: false, source_url: "https://mahadbt.maharashtra.gov.in/x", basis: "Father's death certificate if deceased" })],
    },
  ],
  portal_only: [
    { form_key: "mobile", section: "personal", sensitive: false },
    { form_key: "aadhaar_number", section: "personal", sensitive: true },
    { form_key: "bank_account_number", section: "bank", sensitive: true },
    { form_key: "declaration", section: "portal_readiness", sensitive: true },
  ],
} as unknown as Workspace;

const writeText = vi.fn(() => Promise.resolve());
let fetched: string[] = [];

beforeEach(() => {
  setAccessToken("t");
  changeLanguage("en");
  fetched = [];
  writeText.mockClear();
  Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL) => {
      fetched.push(input.toString());
      return Promise.resolve(new Response(new Blob(["%PDF"]), { status: 200 }));
    }),
  );
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => undefined }));
  // jsdom cannot follow the download link; the fetched URLs are what is checked
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("application sheet", () => {
  it("lists official-page fields apart from the ones you enter on the portal", () => {
    renderWithProviders(<ApplicationSheet w={ws} />);
    const official = within(screen.getByTestId("sheet-official"));
    expect(official.getByText("Annual family income")).toBeInTheDocument();
    expect(official.getByText("From your document (Income certificate)")).toBeInTheDocument();
    expect(official.getByText("Official page says: Family income certificate")).toBeInTheDocument();
    expect(official.queryByText("Applicant's name")).not.toBeInTheDocument();

    const portal = within(screen.getByTestId("sheet-on-portal"));
    expect(portal.getByText("You enter this on the portal")).toBeInTheDocument();
    expect(portal.getByText("Applicant's name")).toBeInTheDocument();
    expect(portal.getByText("Priya Patil")).toBeInTheDocument();
    expect(portal.queryByText("Annual family income")).not.toBeInTheDocument();
    // a missing value says so and has nothing to copy
    const pin = within(screen.getByTestId("sheet-pincode"));
    expect(pin.getByText(en.apply.sheet.missing)).toBeInTheDocument();
    expect(pin.queryByRole("button")).not.toBeInTheDocument();

    expect(screen.getByText(/MahaDBT applicant profile, researched fields for this scheme, this scheme's eligibility rules/)).toBeInTheDocument();
  });

  it("shows sensitive fields only as names, never with a value or a copy button", () => {
    renderWithProviders(<ApplicationSheet w={ws} />);
    const onlyYou = within(screen.getByTestId("sheet-only-you"));
    expect(onlyYou.getByText("Full Aadhaar number")).toBeInTheDocument();
    expect(onlyYou.getByText("Bank account number")).toBeInTheDocument();
    expect(onlyYou.getByText(/Declarations and signature/)).toBeInTheDocument();
    expect(onlyYou.getByText(/Mobile number/)).toBeInTheDocument();
    expect(onlyYou.queryAllByRole("button")).toHaveLength(0);
    expect(screen.queryByTestId("sheet-aadhaar_number")).not.toBeInTheDocument();
  });

  it("copies the value as the student should type it", async () => {
    renderWithProviders(<ApplicationSheet w={ws} />);
    await userEvent.click(screen.getByRole("button", { name: "Copy Gender" }));
    expect(writeText).toHaveBeenCalledWith("Female");
    expect(await screen.findByText("Copied")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Copy Father has passed away" }));
    expect(writeText).toHaveBeenLastCalledWith("No");
    await userEvent.click(screen.getByRole("button", { name: "Copy Annual family income" }));
    expect(writeText).toHaveBeenLastCalledWith("240000");
  });

  it("downloads the English and Marathi sheets and the pack for this scheme", async () => {
    renderWithProviders(<ApplicationSheet w={ws} />);
    await userEvent.click(screen.getByRole("button", { name: en.apply.sheet.downloadPdf }));
    await userEvent.click(screen.getByRole("button", { name: en.apply.sheet.downloadPdfMr }));
    await userEvent.click(screen.getByRole("button", { name: en.apply.sheet.downloadPack }));
    expect(fetched).toEqual([
      "/api/applications/mh_obc_post_matric/sheet.pdf?lang=en",
      "/api/applications/mh_obc_post_matric/sheet.pdf?lang=mr",
      "/api/applications/mh_obc_post_matric/pack.zip",
    ]);
  });

  it("is in Marathi when the student reads Marathi", () => {
    changeLanguage("mr");
    renderWithProviders(<ApplicationSheet w={ws} />);
    expect(screen.getByText(mr.apply.sheet.onPortal)).toBeInTheDocument();
    expect(screen.getByText(mr.formKeys.aadhaar_number)).toBeInTheDocument();
    expect(screen.getByText(mr.apply.sheet.official)).toBeInTheDocument();
  });

  it("has every sheet label in all three languages", () => {
    for (const lang of [en, mr, hi]) {
      expect(Object.keys(lang.apply.sheet).sort()).toEqual(Object.keys(en.apply.sheet).sort());
      expect(Object.keys(lang.formKeys).sort()).toEqual(Object.keys(en.formKeys).sort());
    }
  });
});
