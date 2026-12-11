/** Admin API hooks: users (super admin only) and scheme versions (staff). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch, type Role, type User } from "@/api/client";
import type { LocalizedText } from "@/features/results/api";

export interface NewUser {
  full_name: string;
  email: string;
  password: string;
  role: Role;
  preferred_language: "en" | "mr" | "hi";
}

export interface SchemeSummary {
  scheme_id: string;
  version: number;
  name: LocalizedText;
  synthetic: boolean;
  benefit: { amount: number | string | null; amount_verified: boolean };
  official_link: string | null;
  department?: string | null;
  application_window?: { start: string | null; end: string | null };
  verification?: Verification;
  catalogue?: { level: SchemeLevel; portal: string | null; target_groups: string[]; education_levels: string[] };
  document_types?: string[];
}

export type SchemeLevel = "state" | "central" | "centrally_sponsored";

export interface Verification {
  status: string;
  last_verified: string | null;
  source_kind: "gr" | "official_portal" | "guidelines" | "synthetic" | null;
  gr_cross_checked: boolean;
  notes: string | null;
  // How far the rules were checked against the GR itself (backend/data/gr_review.yaml).
  review_level?: "portal_only" | "gr_partial" | "gr_checked" | "gr_unavailable";
  lifecycle?: "active" | "review_due" | "cohort_closed";
  human_reviewed?: boolean;
  // Owner sign-off (backend/data/scheme_signoff.yaml); null = not yet reviewed by a person.
  reviewed_by?: string | null;
  reviewed_on?: string | null;
  gr_refs?: GrReference[];
  open_issues?: string[];
}

export interface GrReference {
  doc_id: string;
  url: string | null;
  pages: string | null;
  effective_from: string | null;
  readability: string | null;
}

export interface SchemeVersionRow {
  version: number;
  status: string;
  created_at: string;
  published_at: string | null;
  notes: string | null;
}

export interface TodoReport {
  scheme_id: string;
  version: number;
  status: string;
  todo_paths: string[];
}

export function useUsers() {
  return useQuery({ queryKey: ["admin", "users"], queryFn: () => apiFetch<User[]>("/api/admin/users") });
}

export function useCreateUser() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: NewUser) => apiFetch<User>("/api/admin/users", { method: "POST", body: JSON.stringify(body) }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["admin", "users"] }),
  });
}

export function useDeleteUser() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (userId: number) => apiFetch<undefined>(`/api/admin/users/${userId}`, { method: "DELETE" }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["admin", "users"] });
      void queryClient.invalidateQueries({ queryKey: ["admin", "institutions"] });
      void queryClient.invalidateQueries({ queryKey: ["admin", "analytics"] });
    },
  });
}

export function useSchemes() {
  return useQuery({ queryKey: ["schemes"], queryFn: () => apiFetch<SchemeSummary[]>("/api/schemes") });
}

export function useDeleteScheme() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (schemeId: string) =>
      apiFetch<undefined>(`/api/admin/schemes/${encodeURIComponent(schemeId)}`, { method: "DELETE" }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["schemes"] });
      void queryClient.invalidateQueries({ queryKey: ["admin", "analytics"] });
      void queryClient.invalidateQueries({ queryKey: ["admin", "todos"] });
      void queryClient.invalidateQueries({ queryKey: ["review"] });
    },
  });
}

export function useTodos() {
  return useQuery({ queryKey: ["admin", "todos"], queryFn: () => apiFetch<TodoReport[]>("/api/admin/todo-verify") });
}

export function useVersions(schemeId: string | null) {
  return useQuery({
    queryKey: ["admin", "versions", schemeId],
    queryFn: () => apiFetch<SchemeVersionRow[]>(`/api/admin/schemes/${schemeId}/versions`),
    enabled: schemeId !== null,
  });
}

export function useRollback(schemeId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (version: number) =>
      apiFetch<SchemeVersionRow>(`/api/admin/schemes/${schemeId}/rollback`, {
        method: "POST",
        body: JSON.stringify({ version }),
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["admin", "versions", schemeId] });
      void queryClient.invalidateQueries({ queryKey: ["schemes"] });
    },
  });
}

// ---------------------------------------------------------------- colleges

export interface College {
  id: number;
  name: string;
  code: string;
  district: string | null;
  synthetic: boolean;
  status?: "pending" | "approved" | "rejected";
  address?: string | null;
  contact_email?: string | null;
  contact_phone?: string | null;
  registration_number?: string | null;
  review_note?: string | null;
  students: number;
  admins: User[];
}

const COLLEGES_KEY = ["admin", "institutions"];

export function useColleges() {
  return useQuery({ queryKey: COLLEGES_KEY, queryFn: () => apiFetch<College[]>("/api/admin/institutions") });
}

export function useCreateCollege() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: { name: string; code: string; district: string | null }) =>
      apiFetch<College>("/api/admin/institutions", { method: "POST", body: JSON.stringify(body) }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: COLLEGES_KEY }),
  });
}

export function useDeleteCollege() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (institutionId: number) =>
      apiFetch<undefined>(`/api/admin/institutions/${institutionId}`, { method: "DELETE" }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: COLLEGES_KEY });
      void queryClient.invalidateQueries({ queryKey: ["admin", "analytics"] });
    },
  });
}

export function useLinkAdmin() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ institutionId, userId, unlink }: { institutionId: number; userId: number; unlink?: boolean }) =>
      unlink
        ? apiFetch<College>(`/api/admin/institutions/${institutionId}/admins/${userId}`, { method: "DELETE" })
        : apiFetch<College>(`/api/admin/institutions/${institutionId}/admins`, {
            method: "POST",
            body: JSON.stringify({ user_id: userId }),
          }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: COLLEGES_KEY }),
  });
}

export function useReviewCollege() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      institutionId,
      decision,
      note,
    }: {
      institutionId: number;
      decision: "approved" | "rejected";
      note?: string;
    }) =>
      apiFetch<College>(`/api/admin/institutions/${institutionId}/review`, {
        method: "POST",
        body: JSON.stringify({ decision, note }),
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: COLLEGES_KEY }),
  });
}

// --- Scheme audit (journey v2, J1): read-only checks over every published real scheme ---

export type AuditSeverity = "high" | "medium" | "info";

export interface AuditFinding {
  code: string;
  severity: AuditSeverity;
  detail: string;
}

export interface SchemeAudit {
  scheme_id: string;
  name: string;
  portal: string | null;
  review_level: string;
  lifecycle: string;
  reviewed_by: string | null;
  reviewed_on: string | null;
  rules: number;
  unmapped: number;
  findings: AuditFinding[];
}

export interface SchemeAuditReport {
  generated_on: string;
  schemes: SchemeAudit[];
  counts: Record<string, number>;
  sources_checked: number;
}

export function useSchemeAudit() {
  return useQuery({
    queryKey: ["admin", "scheme-audit"],
    queryFn: () => apiFetch<SchemeAuditReport>("/api/admin/scheme-audit"),
  });
}
