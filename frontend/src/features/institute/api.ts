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

export interface InstitutionOption {
  id: number;
  name: string;
  code: string;
  district: string | null;
  synthetic: boolean;
}

/** Institutions the user may open (all for a super admin, their own for a college admin). */
export interface InstituteStatus {
  status: "pending" | "approved" | "rejected" | "unlinked";
  institution_name: string | null;
  review_note: string | null;
  registration_number: string | null;
}

export function useInstituteStatus() {
  return useQuery({
    queryKey: ["institute", "status"],
    queryFn: () => apiFetch<InstituteStatus>("/api/institute/status"),
  });
}

export function useInstitutions() {
  return useQuery({
    queryKey: ["institute", "institutions"],
    queryFn: () => apiFetch<InstitutionOption[]>("/api/institute/institutions"),
  });
}

/** Adds ?institution_id= (the API needs it from a super admin; a college admin's own
 * institution is always used for them, whatever is sent). */
export function withInstitution(path: string, institutionId: number | null): string {
  if (institutionId === null) return path;
  return `${path}${path.includes("?") ? "&" : "?"}institution_id=${institutionId}`;
}

export function useDashboard(filters: Filters, institutionId: number | null, enabled = true) {
  return useQuery({
    queryKey: ["institute", "dashboard", institutionId, filters],
    queryFn: () =>
      apiFetch<InstituteDashboard>(withInstitution(`/api/institute/dashboard${filterQuery(filters)}`, institutionId)),
    placeholderData: keepPreviousData, // keep the table on screen while a new filter loads
    enabled,
  });
}

export function useAnalytics(institutionId: number | null, enabled = true) {
  return useQuery({
    queryKey: ["institute", "analytics", institutionId],
    queryFn: () => apiFetch<Analytics>(withInstitution("/api/institute/analytics", institutionId)),
    enabled,
  });
}

export function useReminders(institutionId: number | null) {
  return useMutation({
    mutationFn: (status: ReadinessStatus) =>
      apiFetch<{ sent: number; skipped: number }>(withInstitution("/api/institute/reminders", institutionId), {
        method: "POST",
        body: JSON.stringify({ status }),
      }),
  });
}

export function useRefresh(institutionId: number | null) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiFetch<{ refreshed: number; elapsed_ms: number }>(withInstitution("/api/institute/refresh", institutionId), {
        method: "POST",
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["institute"] }),
  });
}

export function useInvites(institutionId: number | null) {
  return useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return apiFetch<{ email: string; link: string }[]>(withInstitution("/api/institute/invites", institutionId), {
        method: "POST",
        body: form,
      });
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
