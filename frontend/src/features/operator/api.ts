/**
 * Hooks for CSC Operator Assisted Eligibility Checking Workflow (SPEC F14/F16).
 * Every session is an isolated temporary citizen account deleted on end or expiry.
 * Mirrors backend/app/api/operator.py.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/api/client";
import type { ApplicationSummary, ProfileForm, Workspace } from "@/features/applications/api";
import type { ConsistencyReport, StudentDocument } from "@/features/documents/api";
import type { StudentResults } from "@/features/results/api";

export interface OperatorSession {
  id: number;
  assistance_id: string;
  created_at: string;
  expires_at: string;
  minutes_remaining: number;
  language: string;
  documents_count: number;
}

export interface OperatorDashboard {
  today_total: number;
  today_active: number;
  today_completed: number;
  applications_prepared: number;
  submission_integration_available: boolean;
  session_ttl_minutes: number;
  active_sessions: OperatorSession[];
}

const base = (id: number) => `/api/operator/sessions/${id}`;

export function useOperatorDashboard() {
  return useQuery({
    queryKey: ["operator", "dashboard"],
    queryFn: () => apiFetch<OperatorDashboard>("/api/operator/dashboard"),
  });
}

export function useStartSession() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (language: string) =>
      apiFetch<OperatorSession>("/api/operator/sessions", {
        method: "POST",
        body: JSON.stringify({ citizen_consent: true, language }),
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["operator", "dashboard"] });
    },
  });
}

export function useSessionProfileForm(id: number, enabled = true) {
  return useQuery({
    queryKey: ["operator", id, "profile-form"],
    queryFn: () => apiFetch<ProfileForm>(`${base(id)}/profile-form`),
    enabled,
  });
}

export function useSaveSessionAnswers(id: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ answers, section }: { answers: Record<string, unknown>; section?: string }) => {
      const qs = section ? `?section=${encodeURIComponent(section)}` : "";
      return apiFetch<Record<string, unknown>>(`${base(id)}/profile-answers${qs}`, {
        method: "PUT",
        body: JSON.stringify(answers),
      });
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["operator", id] });
    },
  });
}

export function useSessionDocuments(id: number) {
  return useQuery({
    queryKey: ["operator", id, "documents"],
    queryFn: () => apiFetch<StudentDocument[]>(`${base(id)}/documents`),
  });
}

export function useSessionResults(id: number, enabled: boolean) {
  return useQuery({
    queryKey: ["operator", id, "results"],
    queryFn: () => apiFetch<StudentResults>(`${base(id)}/results`),
    enabled,
  });
}

export function useSessionUpload(id: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return apiFetch<StudentDocument>(`${base(id)}/documents`, { method: "POST", body: form });
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["operator", id] });
      void queryClient.invalidateQueries({ queryKey: ["operator", "dashboard"] });
    },
  });
}

export function useEndSession() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (arg: number | { id: number; stepsDone?: string[] }) => {
      const id = typeof arg === "number" ? arg : arg.id;
      const steps = typeof arg === "number" ? [] : (arg.stepsDone ?? []);
      const params = new URLSearchParams();
      for (const s of steps) params.append("steps_done", s);
      const qs = params.toString();
      return apiFetch<undefined>(qs ? `${base(id)}?${qs}` : base(id), { method: "DELETE" });
    },
    onSuccess: (_data, arg) => {
      const id = typeof arg === "number" ? arg : arg.id;
      queryClient.removeQueries({ queryKey: ["operator", id] });
      void queryClient.invalidateQueries({ queryKey: ["operator", "dashboard"] });
    },
  });
}

export function useSessionEditField(sessionId: number, docId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ fieldId, value }: { fieldId: number; value: string }) =>
      apiFetch<StudentDocument>(`${base(sessionId)}/documents/${docId}/fields/${fieldId}`, {
        method: "PATCH",
        body: JSON.stringify({ value }),
      }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["operator", sessionId] }),
  });
}

export function useSessionAddField(sessionId: number, docId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ name, value }: { name: string; value: string }) =>
      apiFetch<StudentDocument>(`${base(sessionId)}/documents/${docId}/fields`, {
        method: "POST",
        body: JSON.stringify({ name, value }),
      }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["operator", sessionId] }),
  });
}

export function useSessionConfirmDoc(sessionId: number, docId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiFetch<StudentDocument>(`${base(sessionId)}/documents/${docId}/confirm`, { method: "POST" }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["operator", sessionId] }),
  });
}

export function useSessionDeleteDoc(sessionId: number, docId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => apiFetch<undefined>(`${base(sessionId)}/documents/${docId}`, { method: "DELETE" }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["operator", sessionId] });
      void queryClient.invalidateQueries({ queryKey: ["operator", "dashboard"] });
    },
  });
}

export function useSessionConsistency(sessionId: number, enabled = true) {
  return useQuery({
    queryKey: ["operator", sessionId, "consistency"],
    queryFn: () => apiFetch<ConsistencyReport>(`${base(sessionId)}/consistency`),
    enabled,
  });
}

export function useSessionApplications(sessionId: number) {
  return useQuery({
    queryKey: ["operator", sessionId, "applications"],
    queryFn: () => apiFetch<ApplicationSummary[]>(`${base(sessionId)}/applications`),
  });
}

export function useSessionWorkspace(sessionId: number, schemeId: string | null) {
  return useQuery({
    queryKey: ["operator", sessionId, "workspace", schemeId],
    queryFn: () =>
      apiFetch<Workspace>(`${base(sessionId)}/applications/${encodeURIComponent(schemeId ?? "")}`),
    enabled: Boolean(schemeId),
  });
}

export function useSessionApplicationAction(sessionId: number, schemeId: string | null) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: {
      action: "start" | "save_draft" | "approve" | "hand_off" | "reference" | "government_status";
      confirm?: boolean;
      draft?: Record<string, unknown>;
      reference?: string;
      status?: string;
      note?: string;
    }) =>
      apiFetch<{ workspace: Workspace; official_link: string | null }>(
        `${base(sessionId)}/applications/${encodeURIComponent(schemeId ?? "")}`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["operator", sessionId] });
      void queryClient.invalidateQueries({ queryKey: ["operator", "dashboard"] });
    },
  });
}

export function useExtendSession() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: number) =>
      apiFetch<OperatorSession>(`${base(id)}/extend`, {
        method: "POST",
        body: JSON.stringify({ citizen_confirmed: true }),
      }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["operator", "dashboard"] }),
  });
}

export const checklistPath = (id: number, lang: string) => `${base(id)}/checklist.pdf?lang=${lang}`;
export const sessionSheetPath = (id: number, schemeId: string, lang: string) =>
  `${base(id)}/applications/${encodeURIComponent(schemeId)}/sheet.pdf?lang=${lang}`;
export const sessionPackPath = (id: number, schemeId: string) =>
  `${base(id)}/applications/${encodeURIComponent(schemeId)}/pack.zip`;
