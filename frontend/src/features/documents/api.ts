/**
 * Types + TanStack Query hooks for the student's documents and consents.
 * Mirrors backend/app/api/documents.py.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/api/client";
import type { Status } from "@/components/StatusBadge";
import type { LocalizedText } from "@/features/results/api";

export const CONSENT_PURPOSES = [
  "check",
  "store_vault",
  "share_institute",
  "notifications",
  "ai_cloud",
] as const;
export type ConsentPurpose = (typeof CONSENT_PURPOSES)[number];

export interface Consent {
  purpose: ConsentPurpose;
  granted: boolean;
  text_version: string;
  updated_at: string | null;
}

export const DOC_TYPES = [
  "aadhaar",
  "income_certificate",
  "caste_certificate",
  "caste_validity_certificate",
  "domicile_certificate",
  "marksheet",
  "bonafide_certificate",
  "admission_letter",
  "disability_certificate",
  "hostel_certificate",
  "gap_certificate",
  "school_leaving_certificate",
  "birth_certificate",
  // supporting documents asked for by real schemes (presence only)
  "cap_allotment_letter",
  "family_declaration",
  "attendance_certificate",
  "fee_receipt",
  "ration_card",
  "father_death_certificate",
  "guardian_certificate",
  "affidavit",
  "pan_card",
  "non_creamy_layer_certificate",
  "ews_certificate",
  "ex_serviceman_certificate",
  "freedom_fighter_certificate",
  "vidyaniketan_entitlement_card",
] as const;

export interface QualityIssue {
  code: string;
  severity: "fail" | "warn";
  value: number;
}

export interface QualityReport {
  ok: boolean;
  issues: QualityIssue[];
  metrics: Record<string, number>;
}

export interface ExtractedField {
  id: number;
  name: string;
  value: string | number | boolean | null;
  raw_text: string | null;
  confidence: number;
  page: number;
  /** x0, y0, x1, y1 as fractions of the page (0..1). */
  bbox: [number, number, number, number] | null;
  method: string;
  user_edited: boolean;
  original_value: unknown;
}

/** "What changed" after a document is confirmed (backend app/results/changes.py). */
export interface WhatChanged {
  moved: { scheme_id: string; scheme_name: LocalizedText; before: string; after: string }[];
  still_needs: { doc_type: string; schemes: string[] }[];
  questions_open: number;
}

export interface StudentDocument {
  id: number;
  /** An older upload with exactly the same file, if any. */
  duplicate_of?: number | null;
  /** Only in the answer to "confirm": what the re-run rule engine changed (Step 6). */
  what_changed?: WhatChanged | null;
  status: "processing" | "ready" | "failed";
  doc_type: string | null;
  type_confidence: number;
  type_method: string | null;
  source: string;
  trust: string;
  filename: string | null;
  mime: string;
  page_count: number;
  quality: QualityReport | null;
  preprocess_steps: string[] | null;
  extract_method: string | null;
  confirmed: boolean;
  error: string | null;
  image_available: boolean;
  created_at: string;
  raw_expires_at: string | null;
  pages: { page: number; width: number; height: number }[];
  fields: ExtractedField[];
  /** Aadhaar only: result of the Secure QR check (never the decoded data). */
  qr: QrResult | null;
  /** Which reader ran (local OCR or Gemini), and why it fell back to local, if it did. */
  extract_info: ExtractInfo | null;
  /** Values this document type should give that were not read (the student can type them). */
  missing_fields: string[];
}

export interface ExtractInfo {
  reader: "local" | "gemini";
  vision?: boolean;
  /** quota | timeout | auth | server | network | bad_request | blocked | invalid_output | no_fields */
  fallback?: string | null;
  language?: string;
  readable?: boolean;
  /** Gemini is set up on the server but the student did not allow it. */
  ai_skipped?: string;
}

/** Read by the AI from the page image only (no OCR text to point at): check carefully. */
export function isImageOnly(field: ExtractedField): boolean {
  return field.method.endsWith("_image") && !field.user_edited;
}

export interface DocAiStatus {
  available: boolean;
  vision: boolean;
  consented: boolean;
  /** Every Gemini data-use gate passes (tier, current consent, confirmed age 18+). */
  allowed?: boolean;
  /** "ok" or the first gate that failed (backend app/llm/gemini_gate.py). */
  reason?: string;
}

export interface QrResult {
  found: boolean;
  verified: boolean;
  error: string | null;
  matches: Record<string, boolean> | null;
  aadhaar_last4: string | null;
}

// ------------------------------------------------------------ consistency (F4)

/** One document field involved in an issue (for the side-by-side view). */
export interface IssueRef {
  document_id: number;
  doc_type: string | null;
  field: string | null;
  field_id: number | null;
  value: unknown;
  page: number;
  bbox: [number, number, number, number] | null;
  trust: "high" | "medium" | "low" | null;
}

export type DiffSegment = ["equal" | "changed", string];

export interface ConsistencyIssue {
  code: string;
  severity: "warn" | "fail";
  field: string | null;
  reference: IssueRef | null;
  documents: IssueRef[];
  detail: {
    diff_reference?: DiffSegment[];
    diff_document?: DiffSegment[];
    doc_type?: string;
    found?: string;
    allowed?: string[];
    [key: string]: unknown;
  };
}

export interface ConsistencyReport {
  issues: ConsistencyIssue[];
  profile: { values: Record<string, { value: unknown }> };
}

/** Below this confidence a value is shown amber: "please check". */
export const LOW_CONFIDENCE = 0.8;

/** Green / amber / red for one field (SPEC F3). Typed by the user = the user's word. */
export function fieldStatus(field: ExtractedField): Status {
  if (field.value === null) return "fail";
  if (field.user_edited) return "ok";
  return field.confidence < LOW_CONFIDENCE ? "warn" : "ok";
}

export function documentStatus(doc: StudentDocument): Status {
  if (doc.status !== "ready" || !doc.doc_type) return "fail";
  const statuses = doc.fields.map(fieldStatus);
  if (statuses.includes("fail")) return "fail";
  if (!doc.confirmed || statuses.includes("warn")) return "warn";
  return "ok";
}

// ------------------------------------------------------------------ hooks

const DOCS_KEY = ["documents"];

export function useConsents() {
  return useQuery({ queryKey: ["consents"], queryFn: () => apiFetch<Consent[]>("/api/consents") });
}

export function useSetConsents() {
  const queryClient = useQueryClient();
  return useMutation({
    /** Saves the purposes given (in CONSENT_PURPOSES order); others are left unchanged. */
    mutationFn: async (choices: Partial<Record<ConsentPurpose, boolean>>) => {
      for (const purpose of CONSENT_PURPOSES) {
        if (choices[purpose] === undefined) continue;
        await apiFetch<Consent>("/api/consents", {
          method: "POST",
          body: JSON.stringify({ purpose, granted: choices[purpose] }),
        });
      }
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["consents"] }),
  });
}

export function useDocuments(enabled = true) {
  return useQuery({
    queryKey: DOCS_KEY,
    queryFn: () => apiFetch<StudentDocument[]>("/api/documents"),
    enabled,
  });
}

export function useUploadDocument() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ file, source }: { file: File; source: "upload" | "camera" }) => {
      const form = new FormData();
      form.append("file", file);
      form.append("source", source);
      return apiFetch<StudentDocument>("/api/documents", { method: "POST", body: form });
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: DOCS_KEY }),
  });
}

/** Every per-document action returns the updated document; refresh the list after. */
export function useDocumentAction() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (
      action:
        | { kind: "edit"; docId: number; fieldId: number; value: string }
        | { kind: "add"; docId: number; name: string; value: string }
        | { kind: "type"; docId: number; docType: string }
        | { kind: "reread"; docId: number }
        | { kind: "confirm"; docId: number }
        | { kind: "delete"; docId: number },
    ) => {
      const base = `/api/documents/${action.docId}`;
      switch (action.kind) {
        case "edit":
          return apiFetch<StudentDocument>(`${base}/fields/${action.fieldId}`, {
            method: "PATCH",
            body: JSON.stringify({ value: action.value }),
          });
        case "add":
          return apiFetch<StudentDocument>(`${base}/fields`, {
            method: "POST",
            body: JSON.stringify({ name: action.name, value: action.value }),
          });
        case "type":
          return apiFetch<StudentDocument>(base, {
            method: "PATCH",
            body: JSON.stringify({ doc_type: action.docType }),
          });
        case "reread":
          return apiFetch<StudentDocument>(`${base}/reread`, { method: "POST" });
        case "confirm":
          return apiFetch<StudentDocument>(`${base}/confirm`, { method: "POST" });
        case "delete":
          return apiFetch<undefined>(base, { method: "DELETE" });
      }
    },
    onSuccess: async () => {
      // Confirmed values feed the eligibility check: results are recomputed on the server.
      await queryClient.invalidateQueries({ queryKey: DOCS_KEY });
      await queryClient.invalidateQueries({ queryKey: ["results"] });
    },
  });
}

/** Can documents be read by Gemini (server set up + this student's "ai_cloud" consent)? */
export function useDocAi() {
  return useQuery({ queryKey: ["consents", "doc-ai"], queryFn: () => apiFetch<DocAiStatus>("/api/doc-ai") });
}

/** Lives under the documents key, so every document change refreshes it too. */
export function useConsistency(enabled = true) {
  return useQuery({
    queryKey: [...DOCS_KEY, "consistency"],
    queryFn: () => apiFetch<ConsistencyReport>("/api/consistency"),
    enabled,
  });
}

export function useDeleteAllDocuments() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => apiFetch<undefined>("/api/documents", { method: "DELETE" }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: DOCS_KEY }),
  });
}
