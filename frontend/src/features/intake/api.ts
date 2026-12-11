import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/api/client";
import { PROFILE_FORM_KEY, type Workspace } from "@/features/applications/api";

export interface IntakeQuestion {
  field: string;
  type: "integer" | "number" | "boolean" | "enum" | "string" | "date";
  values: string[] | null;
  unit: string | null;
  min: number | null;
  max: number | null;
  required: boolean;
  section: "profile" | "application";
  reason: "missing_for_profile" | "missing_for_scheme";
  /** How many schemes the student can still qualify for use this answer. */
  needed_by_count?: number;
  /** Documents that can supply the answer later ("I don't know"). */
  from_documents?: string[];
}

export interface UnconfirmedDocSummary {
  document_id: number;
  doc_type: string | null;
  filename: string | null;
  fields: Record<string, unknown>;
}

export interface IntakeConflict {
  field: string;
  code: string;
  detail: Record<string, unknown> | string;
}

export interface IntakePlan {
  scheme_id: string | null;
  scheme_name: Record<string, string> | null;
  portal: string | null;
  next_questions: IntakeQuestion[];
  answered_count: number;
  total_needed: number;
  unconfirmed_documents: UnconfirmedDocSummary[];
  conflicts: IntakeConflict[];
  ready_for_draft: boolean;
  /** Questions answered "I don't know / later". */
  skipped?: IntakeQuestion[];
}

export interface ParsedCandidate {
  field: string;
  value: unknown;
  raw_snippet: string;
  valid: boolean;
  error_code: string | null;
  error_params?: Record<string, unknown>;
  conflicts_with_document: { document_type: string | null; document_value: unknown } | null;
  /** e.g. "monthly_x12": a monthly income was multiplied by 12. */
  note?: string | null;
}

export interface Clarification {
  code: "age_course_mismatch" | "several_levels" | "income_no_unit" | "impossible_date" | string;
  ask: string;
  fields: string[];
  params: Record<string, unknown>;
}

export interface ParseResponse {
  text: string;
  language: string;
  candidates: ParsedCandidate[];
  unmatched: boolean;
  mode?: "deterministic" | "gemini";
  ai_reason?: string | null;
  clarifications?: Clarification[];
  notes?: string[];
  stated_age?: number | null;
  dont_know?: boolean;
}

export type SummaryGroup = "eligible" | "eligible_check" | "need_info" | "not_eligible";

export interface SummaryItem {
  scheme_id: string;
  scheme_name: Record<string, string | null>;
  group: SummaryGroup;
  failed: { rule_id: string; field: string; quote: string | null; doc_id: string | null; page: number | null } | null;
  missing: string[];
  manual_checks: number;
}

export interface PlainSummary {
  counts: Record<SummaryGroup, number>;
  total_schemes?: number;
  not_applicable?: number;
  top: SummaryItem[];
  items: SummaryItem[];
  disclaimer: string;
}

export const SUMMARY_KEY = ["intake", "summary"] as const;

export function useIntakeSummary() {
  return useQuery({
    queryKey: SUMMARY_KEY,
    queryFn: () => apiFetch<PlainSummary>("/api/intake/summary"),
  });
}

/** "I don't know / later" answers, kept on this device so they are not asked again. */
const SKIP_STORE = "intake.skipped";

export function loadSkipped(): string[] {
  try {
    const raw = window.localStorage.getItem(SKIP_STORE);
    const parsed: unknown = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed.filter((x): x is string => typeof x === "string") : [];
  } catch {
    return [];
  }
}

export function saveSkipped(fields: string[]): void {
  try {
    window.localStorage.setItem(SKIP_STORE, JSON.stringify(fields));
  } catch {
    // Private mode or storage full: skipping still works for this page.
  }
}

export function useIntakePlan(schemeId?: string, skipped: string[] = []) {
  const params = new URLSearchParams();
  if (schemeId) params.set("scheme_id", schemeId);
  if (skipped.length > 0) params.set("skip", skipped.join(","));
  const qs = params.toString() ? `?${params.toString()}` : "";
  return useQuery({
    queryKey: ["intake", schemeId ?? "profile", skipped.join(",")],
    queryFn: () => apiFetch<IntakePlan>(`/api/intake/next${qs}`),
  });
}

export function useParseIntake() {
  return useMutation({
    mutationFn: (body: {
      text: string;
      language: "en" | "mr" | "hi";
      target_field?: string | null;
      scheme_id?: string | null;
    }) =>
      apiFetch<ParseResponse>("/api/intake/parse", {
        method: "POST",
        body: JSON.stringify(body),
      }),
  });
}

/** What the student confirms. `stated_age`: an age said in the same sentence (the server
 * re-checks age against course). `skipped`: "I don't know" answers, so the returned plan
 * does not ask them again. */
export interface ConfirmInput {
  answers: Record<string, unknown>;
  stated_age?: number | null;
  skipped?: string[];
}

export function useConfirmIntake(schemeId?: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: ConfirmInput) =>
      apiFetch<{
        saved_fields: string[];
        skipped_locked_fields: string[];
        plan: IntakePlan;
        workspace: Workspace | null;
      }>("/api/intake/confirm", {
        method: "POST",
        body: JSON.stringify({ ...input, scheme_id: schemeId ?? null }),
      }),
    onSuccess: (data, input) => {
      // The server returns the new plan for the same "I don't know" list: show it at once.
      queryClient.setQueryData(["intake", schemeId ?? "profile", (input.skipped ?? []).join(",")], data.plan);
      void queryClient.invalidateQueries({
        queryKey: ["intake"],
        predicate: (q) => q.queryKey[1] !== (schemeId ?? "profile") || q.queryKey[2] !== (input.skipped ?? []).join(","),
      });
      void queryClient.invalidateQueries({ queryKey: SUMMARY_KEY });
      if (schemeId && data.workspace) {
        queryClient.setQueryData(["applications", schemeId], data.workspace);
      }
      void queryClient.invalidateQueries({ queryKey: PROFILE_FORM_KEY });
      void queryClient.invalidateQueries({ queryKey: ["results"] });
      void queryClient.invalidateQueries({ queryKey: ["applications"] });
    },
  });
}

