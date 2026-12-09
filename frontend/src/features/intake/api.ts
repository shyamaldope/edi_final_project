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
}

export interface ParsedCandidate {
  field: string;
  value: unknown;
  raw_snippet: string;
  valid: boolean;
  error_code: string | null;
  error_params?: Record<string, unknown>;
  conflicts_with_document: { document_type: string | null; document_value: unknown } | null;
}

export interface ParseResponse {
  text: string;
  language: string;
  candidates: ParsedCandidate[];
  unmatched: boolean;
}

export function useIntakePlan(schemeId?: string) {
  const qs = schemeId ? `?scheme_id=${encodeURIComponent(schemeId)}` : "";
  return useQuery({
    queryKey: ["intake", schemeId ?? "profile"],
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

export function useConfirmIntake(schemeId?: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (answers: Record<string, unknown>) =>
      apiFetch<{
        saved_fields: string[];
        skipped_locked_fields: string[];
        plan: IntakePlan;
        workspace: Workspace | null;
      }>("/api/intake/confirm", {
        method: "POST",
        body: JSON.stringify({ answers, scheme_id: schemeId ?? null }),
      }),
    onSuccess: (data) => {
      queryClient.setQueryData(["intake", schemeId ?? "profile"], data.plan);
      if (schemeId && data.workspace) {
        queryClient.setQueryData(["applications", schemeId], data.workspace);
      }
      void queryClient.invalidateQueries({ queryKey: PROFILE_FORM_KEY });
      void queryClient.invalidateQueries({ queryKey: ["results"] });
      void queryClient.invalidateQueries({ queryKey: ["applications"] });
    },
  });
}
