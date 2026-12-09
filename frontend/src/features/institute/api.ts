/**
 * Types + hooks for the college dashboard (SPEC F14, F17).
 * Mirrors backend/app/institutions/dashboard.py and backend/app/api/institute.py.
 */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { TFunction } from "i18next";

import { apiFetch, setAccessToken, type User } from "@/api/client";
import { SESSION_KEY } from "@/features/auth/hooks";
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

export interface InviteRowInput {
  email: string;
  course_stream: string | null;
  course_year: number | null;
  category: string | null;
  district: string | null;
}

export interface InvitePreviewRow extends InviteRowInput {
  row_number: number;
  status: "ready" | "invalid" | "duplicate" | "already_member" | "already_invited";
  reason: string | null;
}

export interface InvitePreviewOut {
  total: number;
  ready: number;
  invalid: number;
  duplicate: number;
  already_member: number;
  already_invited: number;
  delivery_mode: string;
  smtp_configured?: boolean;
  smtp_error?: string | null;
  rows: InvitePreviewRow[];
}

export interface InviteBatchOut {
  id: number;
  status: "queued" | "running" | "completed" | "completed_with_errors" | "failed";
  delivery_mode: string;
  total: number;
  queued: number;
  sending: number;
  smtp_accepted: number;
  failed: number;
  retrying: number;
  skipped: number;
  error: string | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface SendInvitesResult {
  batch_id?: number | null;
  batch_status?: string;
  delivery_mode: string;
  queued?: number;
  sent: number;
  failed: number;
  skipped: number;
  invitations: {
    email: string;
    link: string;
    delivery_status: string;
    delivery_error: string | null;
  }[];
}

export interface InviteStatusItem {
  id: number;
  email: string;
  course_stream: string | null;
  course_year: number | null;
  category: string | null;
  district: string | null;
  status: "pending" | "accepted" | "expired" | "revoked" | "failed";
  delivery_status: "queued" | "sending" | "smtp_accepted" | "failed" | "simulated" | "pending" | "sent";
  delivery_error: string | null;
  attempts?: number;
  consent_status: "not_joined" | "pending" | "granted";
  created_at: string | null;
  sent_at: string | null;
  expires_at: string | null;
  used_at: string | null;
  revoked_at: string | null;
}

export interface InviteSummary {
  total_invited: number;
  pending: number;
  smtp_accepted?: number;
  failed?: number;
  joined: number;
  consent_pending: number;
  sharing_data: number;
  expired?: number;
  revoked?: number;
  expired_or_failed: number;
}

export interface InviteListOut {
  delivery_mode: string;
  smtp_configured?: boolean;
  smtp_error?: string | null;
  active_batch?: InviteBatchOut | null;
  summary: InviteSummary;
  invitations: InviteStatusItem[];
}

export interface BulkResendResult {
  delivery_mode: string;
  sent: number;
  failed: number;
}

export function usePreviewInvites(institutionId: number | null) {
  return useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return apiFetch<InvitePreviewOut>(withInstitution("/api/institute/invites/preview", institutionId), {
        method: "POST",
        body: form,
      });
    },
  });
}

export function useSendInvites(institutionId: number | null) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (rows: InviteRowInput[]) =>
      apiFetch<SendInvitesResult>(withInstitution("/api/institute/invites/send", institutionId), {
        method: "POST",
        body: JSON.stringify({ rows }),
      }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["institute", "invites"] }),
  });
}

export function useInvitesList(institutionId: number | null, enabled = true) {
  return useQuery({
    queryKey: ["institute", "invites", institutionId],
    queryFn: () => apiFetch<InviteListOut>(withInstitution("/api/institute/invites", institutionId)),
    enabled,
    refetchInterval: (query) => {
      const st = query.state.data?.active_batch?.status;
      return st === "queued" || st === "running" ? 2000 : false;
    },
  });
}

export function useInviteBatch(batchId: number | null, institutionId: number | null) {
  return useQuery({
    queryKey: ["institute", "invite-batch", institutionId, batchId],
    queryFn: () =>
      apiFetch<InviteBatchOut>(
        withInstitution(`/api/institute/invites/batches/${batchId}`, institutionId),
      ),
    enabled: batchId !== null,
    refetchInterval: (query) => {
      const st = query.state.data?.status;
      return st === "queued" || st === "running" ? 1500 : false;
    },
  });
}

export function useRetryFailedInvites(institutionId: number | null) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiFetch<InviteBatchOut>(
        withInstitution("/api/institute/invites/retry-failed", institutionId),
        { method: "POST" },
      ),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["institute", "invites"] }),
  });
}

export function useResendInvite(institutionId: number | null) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (inviteId: number) =>
      apiFetch<BulkResendResult>(withInstitution(`/api/institute/invites/${inviteId}/resend`, institutionId), {
        method: "POST",
      }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["institute", "invites"] }),
  });
}

export function useResendPendingInvites(institutionId: number | null) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiFetch<BulkResendResult>(withInstitution("/api/institute/invites/resend-pending", institutionId), {
        method: "POST",
      }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["institute", "invites"] }),
  });
}

export function useRevokeInvite(institutionId: number | null) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (inviteId: number) =>
      apiFetch<undefined>(withInstitution(`/api/institute/invites/${inviteId}/revoke`, institutionId), {
        method: "POST",
      }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["institute", "invites"] }),
  });
}

export function useInvites(institutionId: number | null) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return apiFetch<{ email: string; link: string }[]>(withInstitution("/api/institute/invites", institutionId), {
        method: "POST",
        body: form,
      });
    },
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["institute", "invites"] }),
  });
}

// ---------------------------------------------------------------- student side

export interface Membership {
  institution_id: number;
  name: string;
  sharing: boolean;
}

export interface InviteInfo {
  status: "valid" | "used" | "expired" | "revoked";
  institution_name: string;
  email: string;
  course_stream: string | null;
  course_year: number | null;
  category: string | null;
  district: string | null;
  expires_at: string | null;
  account_exists: boolean;
  delivery_mode: string;
}

export function useInviteInfo(token: string) {
  return useQuery({
    queryKey: ["institutions", "invite", token],
    queryFn: () => apiFetch<InviteInfo>(`/api/institutions/invite/${encodeURIComponent(token)}`),
    enabled: Boolean(token),
    retry: false,
  });
}

export function useSendInviteCode(token: string) {
  return useMutation({
    mutationFn: () =>
      apiFetch<{ delivery_mode: string; sent_to: string }>(
        `/api/institutions/invite/${encodeURIComponent(token)}/send-code`,
        { method: "POST" },
      ),
  });
}

export function useRegisterAndAcceptInvite(token: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: { full_name: string; password: string; code: string; preferred_language: string }) =>
      apiFetch<{
        token: { access_token: string; user: User };
        membership: Membership;
      }>(`/api/institutions/invite/${encodeURIComponent(token)}/register`, {
        method: "POST",
        body: JSON.stringify(body),
      }),
    onSuccess: (data) => {
      setAccessToken(data.token.access_token);
      queryClient.setQueryData(SESSION_KEY, data.token.user);
    },
  });
}

export function useJoin() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (token: string) =>
      apiFetch<Membership>("/api/institutions/join", { method: "POST", body: JSON.stringify({ token }) }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["institute"] }),
  });
}
