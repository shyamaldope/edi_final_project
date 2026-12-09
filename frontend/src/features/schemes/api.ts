/** Published scheme data (GET /api/schemes, /api/schemes/{id}). Students only ever see published versions. */
import { useQuery } from "@tanstack/react-query";

import { apiFetch } from "@/api/client";
import type {
  SchemeLevel,
  SchemeSummary,
  Verification,
} from "@/features/admin/api";
import type { LocalizedText } from "@/features/results/api";

export interface RuleSource {
  doc_id: string;
  page: number | null;
  quote: string;
}

export type CriteriaNode =
  | {
      id: string;
      field: string;
      op: string;
      value: unknown;
      source?: RuleSource | null;
      description?: string | null;
    }
  | { id?: string | null; all: CriteriaNode[] }
  | { id?: string | null; any: CriteriaNode[] }
  | { id?: string | null; not: CriteriaNode };

export interface SchemeDetail {
  scheme_id: string;
  version: number;
  synthetic: boolean;
  name: LocalizedText;
  department: string | null;
  state: string;
  benefit: {
    description: LocalizedText;
    amount: number | string | null;
    amount_verified: boolean;
  };
  application_window: { start: string | null; end: string | null };
  criteria: CriteriaNode;
  required_documents: {
    type: string;
    mandatory: boolean;
    validity: {
      financial_year: string | null;
      must_not_be_expired: boolean;
    } | null;
    note: string | null;
  }[];
  unmapped_conditions: {
    text: string;
    reason: string;
    source: RuleSource | null;
  }[];
  sources: { doc_id: string; url: string | null; title: string | null }[];
  official_link: string | null;
  verification: Verification;
  catalogue: {
    level: SchemeLevel;
    portal: string | null;
    target_groups: string[];
    education_levels: string[];
  };
}

/** A real scheme found on an official portal whose rules are not verified yet. */
export interface PendingScheme {
  key: string;
  name: string;
  portal: string;
  department: string | null;
  level: SchemeLevel | null;
  url: string;
  status: string;
  window: string | null;
}

export function usePendingSchemes() {
  return useQuery({
    queryKey: ["schemes-pending"],
    queryFn: () => apiFetch<PendingScheme[]>("/api/schemes-pending"),
  });
}

export function useSchemeAlerts(schemeId: string) {
  return useQuery({
    queryKey: ["schemes", schemeId, "alerts"],
    queryFn: () =>
      apiFetch<{ title: string; detected_at: string }[]>(
        `/api/schemes/${encodeURIComponent(schemeId)}/alerts`,
      ),
  });
}

/** Saved schemes: kept in this browser only (no account data leaves the device). */
const SAVED_KEY = "clearelig.savedSchemes";
export function readSaved(): string[] {
  try {
    const raw: unknown = JSON.parse(localStorage.getItem(SAVED_KEY) ?? "[]");
    return Array.isArray(raw)
      ? raw.filter((x): x is string => typeof x === "string")
      : [];
  } catch {
    return [];
  }
}
export function writeSaved(ids: string[]): void {
  localStorage.setItem(SAVED_KEY, JSON.stringify(ids));
}

export function usePublishedSchemes() {
  return useQuery({
    queryKey: ["schemes"],
    queryFn: () => apiFetch<SchemeSummary[]>("/api/schemes"),
  });
}

export function useScheme(schemeId: string) {
  return useQuery({
    queryKey: ["schemes", schemeId],
    queryFn: () =>
      apiFetch<SchemeDetail>(`/api/schemes/${encodeURIComponent(schemeId)}`),
  });
}

/** Benefit text only when the amount is verified from the GR (never invented). */
export function verifiedAmount(benefit: {
  amount: number | string | null;
  amount_verified: boolean;
}): number | null {
  return benefit.amount_verified && typeof benefit.amount === "number"
    ? benefit.amount
    : null;
}
