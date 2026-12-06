/**
 * Types + hooks for the college dashboard (SPEC F14, F17).
 * Mirrors backend/app/institutions/dashboard.py and backend/app/api/institute.py.
 */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { TFunction } from "i18next";

import { apiFetch } from "@/api/client";
import type { Status } from "@/components/StatusBadge";

export type ReadinessStatus = "ready" | "issues" | "not_started" | "not_shared";

export interface StudentRow {
  user_id: number;
  name: string;
  email: string;
  course_stream: string | null;
  course_year: number | null;
  category: string | null;
  district: string | null;
  status: ReadinessStatus;
  eligible: number;
  issues: string[];
  checked_at: string | null;
}

export interface IssueCount {
  issue: string; // "code:document_type"
  students: number;
  percent: number;
}

export interface InstituteDashboard {
  institution: string;
  elapsed_ms: number;
  total: number;
  counts: Partial<Record<ReadinessStatus, number>>;
  top_issues: IssueCount[];
  rows: StudentRow[];
  filters: Record<string, string[]>;
}

export interface Filters {
  course_stream?: string;
  course_year?: string;
  category?: string;
  status?: string;
}

export interface GroupCount {
  group: string;
  students: number;
  with_issue: number | null; // null = group smaller than min_group, hidden
}

export interface Analytics {
  min_group: number;
  students: number;
  by_document: IssueCount[];
  by_district: GroupCount[];
  by_category: GroupCount[];
}

export const READINESS_BADGE: Record<ReadinessStatus, Status> = {
  ready: "ok",
  issues: "warn",
  not_started: "fail",
  not_shared: "warn",
};

/** Query string from the filters that are set ("" values are left out). */
export function filterQuery(filters: Filters): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) if (value) params.set(key, value);
  const text = params.toString();
  return text ? `?${text}` : "";
}

/** "wrong_financial_year:income_certificate" -> "Old financial year – Income certificate". */
export function issueLabel(issue: string, t: TFunction): string {
  const [code = issue, doc] = issue.split(":");
  if (!doc) return t(`docTypes.${code}`, t(`institute.issues.${code}`, code.replace(/_/g, " "))); // "income_certificate"
  const what = t(`institute.issues.${code}`, code.replace(/_/g, " "));
  return `${what} – ${t(`docTypes.${doc}`, doc)}`;
}

export function useDashboard(filters: Filters) {
  return useQuery({
    queryKey: ["institute", "dashboard", filters],
    queryFn: () => apiFetch<InstituteDashboard>(`/api/institute/dashboard${filterQuery(filters)}`),
    placeholderData: keepPreviousData, // keep the table on screen while a new filter loads
  });
}

export function useAnalytics() {
  return useQuery({
    queryKey: ["institute", "analytics"],
    queryFn: () => apiFetch<Analytics>("/api/institute/analytics"),
  });
}

export function useReminders() {
  return useMutation({
    mutationFn: (status: ReadinessStatus) =>
      apiFetch<{ sent: number; skipped: number }>("/api/institute/reminders", {
        method: "POST",
        body: JSON.stringify({ status }),
      }),
  });
}

export function useRefresh() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => apiFetch<{ refreshed: number; elapsed_ms: number }>("/api/institute/refresh", { method: "POST" }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["institute"] }),
  });
}

export function useInvites() {
  return useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return apiFetch<{ email: string; link: string }[]>("/api/institute/invites", { method: "POST", body: form });
    },
  });
}

// ---------------------------------------------------------------- student side

export interface Membership {
  institution_id: number;
  name: string;
  sharing: boolean;
}

export function useJoin() {
  return useMutation({
    mutationFn: (token: string) =>
      apiFetch<Membership>("/api/institutions/join", { method: "POST", body: JSON.stringify({ token }) }),
  });
}
