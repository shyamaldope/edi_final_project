/**
 * Types + TanStack Query hooks for the student's results (SPEC F6-F9, F13).
 * Mirrors backend/app/results/*.py and backend/app/api/results.py.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiBlobUrl, apiFetch } from "@/api/client";
import type { Status } from "@/components/StatusBadge";
import type { ConsistencyReport } from "@/features/documents/api";

import type { RulesReview } from "./RulesReviewLabel";

export type EligibilityStatus = "ELIGIBLE" | "ELIGIBLE_BUT_DOCUMENT_ISSUES" | "NOT_ELIGIBLE" | "CANNOT_DECIDE";
export type Outcome = "pass" | "fail" | "unknown";

export interface LocalizedText {
  en: string;
  mr?: string | null;
  hi?: string | null;
}

export interface TraceNode {
  id: string | null;
  kind: "condition" | "all" | "any" | "not";
  result: Outcome;
  field: string | null;
  op: string | null;
  expected: unknown;
  found: unknown;
  value_source: {
    method: string;
    trust: "high" | "medium" | "low";
    document_id: string | null;
    document_type: string | null;
    field_id: string | null;
  } | null;
  rule_source: { doc_id: string; page: number | null; quote: string } | null;
  reason: string | null;
  children: TraceNode[];
}

export interface DocumentCheck {
  type: string;
  mandatory: boolean;
  status: "ok" | "warning" | "invalid" | "missing" | "not_provided";
  document_id: string | null;
  issues: { code: string; severity: "warn" | "fail"; field: string | null }[];
  /** The scheme's own wording for this document (official source, not ours). */
  note?: string | null;
  financial_year?: string | null;
}

export interface GuidelineLink {
  doc_id: string;
  title?: string | null;
  url?: string | null;
}

export interface SchemeResult {
  scheme_id: string;
  scheme_version: number;
  scheme_name: LocalizedText;
  synthetic: boolean;
  status: EligibilityStatus;
  trace: TraceNode;
  document_checks: DocumentCheck[];
  unmapped_conditions: { text: string; reason: string }[];
  missing_fields: string[];
  failed_rules: string[];
  unverified_rules: string[];
  benefit_amount: number | null;
  official_link: string | null;
  department?: string | null;
  portal?: string | null;
  application_window?: { start?: string | null; end?: string | null };
  guideline_urls?: GuidelineLink[];
  official_link_is_general?: boolean;
}

export interface GuideText {
  title: string;
  why: string;
  steps: string[];
}

export interface RoadmapItem {
  key: string;
  code: string;
  guide: string;
  severity: "warn" | "fail";
  document_type: string | null;
  field: string | null;
  affected_schemes: string[];
  unlocks: string[];
  unlock_amount: number;
  office: string | null;
  typical_time: string | null;
  text: Partial<Record<"en" | "mr" | "hi", GuideText>>;
  done: boolean;
}

export interface Question {
  field: string;
  type: "integer" | "number" | "boolean" | "enum" | "string" | "date";
  values: string[] | null;
  unit: string | null;
}

export interface StudentResults {
  as_of: string;
  results: SchemeResult[];
  roadmap: RoadmapItem[];
  benefit: { total_verified: number; schemes_with_amount: number; schemes_without_verified_amount: string[] };
  consistency: ConsistencyReport;
  answers: Record<string, unknown>;
  questions: Question[];
  /** Schemes whose official page is for other education levels (catalogue data). */
  other_level?: string[];
  /** Schemes set aside from questions and the checklist (not an eligibility decision). */
  not_relevant?: string[];
  /** Per scheme id: has a person reviewed the rules? (journey v2, J1) */
  rules_review?: Record<string, RulesReview>;
  disclaimer: string;
}

export interface WhatIfRequest {
  values?: Record<string, unknown>;
  add_documents?: string[];
  fix_issues?: string[];
}

export interface WhatIfResult {
  simulation: true;
  changes: { scheme_id: string; before: EligibilityStatus; after: EligibilityStatus; direction: string }[];
  unlocked: string[];
  locked: string[];
  elapsed_ms: number;
}

const RESULTS_KEY = ["results"];

export function useResults() {
  return useQuery({ queryKey: RESULTS_KEY, queryFn: () => apiFetch<StudentResults>("/api/results") });
}

export function useWhatIf() {
  return useMutation({
    mutationFn: (body: WhatIfRequest) =>
      apiFetch<WhatIfResult>("/api/results/what-if", { method: "POST", body: JSON.stringify(body) }),
  });
}

export function useSaveAnswers() {
  const queryClient = useQueryClient();
  return useMutation({
    // `section`: the profile-form section being saved; the server then also checks that
    // its conditionally required questions are answered.
    mutationFn: ({ answers, section }: { answers: Record<string, unknown>; section?: string }) =>
      apiFetch<Record<string, unknown>>(
        `/api/profile/answers${section ? `?section=${encodeURIComponent(section)}` : ""}`,
        { method: "PUT", body: JSON.stringify(answers) },
      ),
    onSuccess: () => {
      // Saved answers are reused everywhere: the voice/text intake and the profile form
      // must not ask them again (["profile-form"] = PROFILE_FORM_KEY in applications/api).
      void queryClient.invalidateQueries({ queryKey: ["intake"] });
      void queryClient.invalidateQueries({ queryKey: ["profile-form"] });
      return queryClient.invalidateQueries({ queryKey: RESULTS_KEY });
    },
  });
}

export function useMarkStep() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: { key: string; done: boolean }) =>
      apiFetch<string[]>("/api/roadmap/steps", { method: "POST", body: JSON.stringify(body) }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: RESULTS_KEY }),
  });
}

/** Download a protected file (needs the access token, so not a plain link). */
export async function download(path: string, filename: string): Promise<void> {
  const url = await apiBlobUrl(path);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** The scheme name in the current language, falling back to English. */
export function schemeName(name: LocalizedText, lang: string): string {
  const local = lang === "mr" ? name.mr : lang === "hi" ? name.hi : name.en;
  return local || name.en;
}

/** Colour of each eligibility status (green / amber / red, always with text). */
export const STATUS_BADGE: Record<EligibilityStatus, Status> = {
  ELIGIBLE: "ok",
  ELIGIBLE_BUT_DOCUMENT_ISSUES: "warn",
  CANNOT_DECIDE: "warn",
  NOT_ELIGIBLE: "fail",
};

export type ResultBucket = "eligible_auto" | "eligible_manual" | "need_info" | "not_eligible";

export function resultBucket(r: SchemeResult): ResultBucket {
  if (r.status === "NOT_ELIGIBLE") return "not_eligible";
  if (r.status === "CANNOT_DECIDE") return "need_info";
  if (
    r.status === "ELIGIBLE" &&
    r.unmapped_conditions.length === 0 &&
    r.unverified_rules.length === 0
  ) {
    return "eligible_auto";
  }
  return "eligible_manual";
}
