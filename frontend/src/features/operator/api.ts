/**
 * Hooks for operator mode (SPEC F16): a CSC/college operator checks a walk-in
 * citizen. Every call is scoped to one temporary session that is deleted at the end.
 * Mirrors backend/app/api/operator.py.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/api/client";
import type { StudentDocument } from "@/features/documents/api";
import type { StudentResults } from "@/features/results/api";

export interface OperatorSession {
  id: number;
  expires_at: string;
}

const base = (id: number) => `/api/operator/sessions/${id}`;

export function useStartSession() {
  return useMutation({
    mutationFn: (language: string) =>
      apiFetch<OperatorSession>("/api/operator/sessions", {
        method: "POST",
        body: JSON.stringify({ citizen_consent: true, language }),
      }),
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
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["operator", id] }),
  });
}

export function useEndSession() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => apiFetch<undefined>(base(id), { method: "DELETE" }),
    onSuccess: (_data, id) => queryClient.removeQueries({ queryKey: ["operator", id] }),
  });
}

export const checklistPath = (id: number, lang: string) => `${base(id)}/checklist.pdf?lang=${lang}`;
