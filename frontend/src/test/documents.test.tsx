/** Student documents: consent first, upload errors, highlighted fields, edit, confirm. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setAccessToken } from "@/api/client";
import { type ExtractedField, type StudentDocument, documentStatus, fieldStatus } from "@/features/documents/api";
import { assess, laplacianVariance } from "@/features/documents/imageCheck";
import { changeLanguage } from "@/i18n";
import { StudentDocumentsPage } from "@/pages/StudentDocumentsPage";

import { renderWithProviders } from "./render";

function field(over: Partial<ExtractedField>): ExtractedField {
  return {
    id: 1,
    name: "name",
    value: "Priya Sunil Patil",
    raw_text: "PriyaSunilPatil",
    confidence: 0.9,
    page: 1,
    bbox: [0.1, 0.2, 0.5, 0.25],
    method: "llm",
    user_edited: false,
    original_value: null,
    ...over,
  };
}

const doc: StudentDocument = {
  id: 5,
  status: "ready",
  doc_type: "income_certificate",
  type_confidence: 1,
  type_method: "keywords",
  source: "upload",
  trust: "medium",
  filename: "income.jpg",
  mime: "image/png",
  page_count: 1,
  quality: { ok: true, issues: [{ code: "slightly_blurry", severity: "warn", value: 70 }], metrics: {} },
  preprocess_steps: ["denoised"],
  extract_method: "llm",
  confirmed: false,
  error: null,
  image_available: true,
  created_at: "2026-12-06T10:00:00Z",
  raw_expires_at: "2026-12-07T10:00:00Z",
  pages: [{ page: 1, width: 1000, height: 1300 }],
  fields: [
    field({}),
    field({ id: 2, name: "annual_family_income", value: 240000, raw_text: "Rs.2,40,000/-", confidence: 0.7 }),
    field({ id: 3, name: "issue_date", value: null, raw_text: "09/0712026", confidence: 0.3 }),
  ],
  qr: null,
};

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

let consentGranted = true;
let requests: { url: string; method: string; body: unknown }[] = [];
let uploadResponse: Response | null = null;

beforeEach(() => {
  consentGranted = true;
  requests = [];
  uploadResponse = null;
  setAccessToken("t");
  changeLanguage("en");
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => undefined }));
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = input.toString();
      const method = init?.method ?? "GET";
      const body = typeof init?.body === "string" ? JSON.parse(init.body) : init?.body;
      requests.push({ url, method, body });
      if (url === "/api/consents" && method === "GET") {
        const purposes = ["check", "store_vault", "share_institute", "notifications"];
        return Promise.resolve(
          json(200, purposes.map((p) => ({ purpose: p, granted: consentGranted && p === "check", text_version: "v1", updated_at: null }))),
        );
      }
      if (url === "/api/consents") return Promise.resolve(json(200, { ...(body as object), text_version: "v1", updated_at: null }));
      if (url === "/api/consistency") return Promise.resolve(json(200, { issues: [], profile: { values: {} } }));
      if (url === "/api/documents" && method === "GET") return Promise.resolve(json(200, [doc]));
      if (url === "/api/documents" && method === "POST") return Promise.resolve(uploadResponse ?? json(201, doc));
      if (url === "/api/documents/5/pages/1") return Promise.resolve(new Response(new Blob(["png"]), { status: 200 }));
      if (url.startsWith("/api/documents/5")) return Promise.resolve(json(200, { ...doc, confirmed: true }));
      return Promise.resolve(json(404, {}));
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

describe("image check (browser)", () => {
  it("finds blur and darkness", () => {
    const w = 40;
    const h = 40;
    const sharp = new Float32Array(w * h).map((_, i) => ((i % w) + Math.floor(i / w)) % 2 === 0 ? 255 : 0);
    const flat = new Float32Array(w * h).fill(30);
    expect(laplacianVariance(sharp, w, h)).toBeGreaterThan(1000);
    expect(assess(flat, w, h).issues).toEqual(["too_blurry", "too_dark"]);
    expect(assess(sharp, w, h).issues).toEqual([]);
  });
});

describe("field colours", () => {
  it("green, amber for low confidence, red when not read; user edits count as checked", () => {
    expect(fieldStatus(field({}))).toBe("ok");
    expect(fieldStatus(field({ confidence: 0.5 }))).toBe("warn");
    expect(fieldStatus(field({ value: null }))).toBe("fail");
    expect(fieldStatus(field({ confidence: 0.5, user_edited: true }))).toBe("ok");
    expect(documentStatus(doc)).toBe("fail");
  });
});

describe("student documents page", () => {
  it("asks for consent first and saves every purpose", async () => {
    consentGranted = false;
    const user = userEvent.setup();
    renderWithProviders(<StudentDocumentsPage />);
    await user.click(await screen.findByLabelText(/Check my documents/));
    await user.click(screen.getByRole("button", { name: "Save my choices" }));
    await waitFor(() => expect(requests.filter((r) => r.method === "POST")).toHaveLength(4));
    expect(requests.find((r) => r.method === "POST")?.body).toEqual({ purpose: "check", granted: true });
    expect(requests.some((r) => r.url === "/api/documents")).toBe(false); // no documents before consent
  });

  it("shows values with colours, boxes, readiness and the quality warning", async () => {
    renderWithProviders(<StudentDocumentsPage />);
    expect(await screen.findByRole("heading", { name: "Income certificate" })).toBeInTheDocument();
    expect(screen.getByTestId("readiness")).toHaveTextContent("0 of 1 documents");
    const income = document.querySelector('[data-field="annual_family_income"]') as HTMLElement;
    expect(within(income).getByText("₹2,40,000")).toBeInTheDocument();
    expect(within(income).getByText("70% sure").closest("[data-status]")).toHaveAttribute("data-status", "warn");
    const date = document.querySelector('[data-field="issue_date"]') as HTMLElement;
    expect(within(date).getAllByText("Not read, please type it")[0]).toBeInTheDocument();
    expect(screen.getByText(/A little blurry/)).toBeInTheDocument();
    await waitFor(() => expect(document.querySelectorAll("svg rect")).toHaveLength(3));
  });

  it("edits a value and confirms the document", async () => {
    const user = userEvent.setup();
    renderWithProviders(<StudentDocumentsPage />);
    const date = (await screen.findByText("Date of issue")).closest("[data-field]") as HTMLElement;
    await user.click(within(date).getByRole("button", { name: "Edit Date of issue" }));
    await user.type(within(date).getByLabelText("Date of issue"), "09/07/2026");
    await user.click(within(date).getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(requests).toContainEqual({ url: "/api/documents/5/fields/3", method: "PATCH", body: { value: "09/07/2026" } }),
    );
    await user.click(screen.getByRole("button", { name: "All values are correct" }));
    await waitFor(() => expect(requests.some((r) => r.url === "/api/documents/5/confirm")).toBe(true));
  });

  it("explains a refused blurry upload", async () => {
    uploadResponse = json(422, {
      detail: { code: "quality_failed", quality: { ok: false, issues: [{ code: "too_blurry", severity: "fail", value: 3 }], metrics: {} } },
    });
    const user = userEvent.setup();
    renderWithProviders(<StudentDocumentsPage />);
    await screen.findByRole("heading", { name: "Income certificate" });
    const file = new File(["%PDF-1.4"], "scan.pdf", { type: "application/pdf" });
    await user.upload(screen.getByTestId("file-input"), file);
    expect(await screen.findByText("This photo cannot be read well enough:")).toBeInTheDocument();
    expect(screen.getByText(/Too blurry. Hold the phone steady/)).toBeInTheDocument();
  });
});
