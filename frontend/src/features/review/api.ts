/**
 * Types + TanStack Query hooks for GR ingestion and the review queue.
 * Mirrors backend/app/api/ingest.py and backend/app/api/review.py.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/api/client";

export type Severity = "error" | "warn";

export interface Flag {
  layer: string;
  rule_id: string;
  severity: Severity;
  message: string;
}

export interface RuleNode {
  id?: string;
  field?: string;
  op?: string;
  value?: unknown;
  source?: { doc_id: string; page: number | null; quote: string };
  description?: string | null;
  all?: RuleNode[];
  any?: RuleNode[];
  not?: RuleNode;
}

export interface SchemeDsl {
  scheme_id: string;
  name: { en: string; mr?: string | null; hi?: string | null };
  synthetic: boolean;
  benefit: { description: { en: string }; amount: number | string | null; amount_verified: boolean };
  criteria: RuleNode;
  required_documents: { type: string }[];
  unmapped_conditions: { text: string; reason: string; source?: { page: number | null; quote: string } }[];
}

export interface DiffRule {
  rule_id: string;
  field: string;
  op: string;
  value: unknown;
  negated: boolean;
  quote: string | null;
  page: number | null;
}

export interface SchemeDiff {
  first_version: boolean;
  added: DiffRule[];
  removed: DiffRule[];
  changed: { field: string; old: DiffRule; new: DiffRule }[];
  unchanged: number;
  documents_added: string[];
  documents_removed: string[];
  benefit: { old: unknown; new: unknown } | null;
}

export type TaskStatus = "open" | "approved" | "published" | "rejected";

export interface TaskSummary {
  id: number;
  scheme_id: string;
  scheme_name: string;
  version: number;
  status: TaskStatus;
  confidence: number;
  errors: number;
  warnings: number;
  synthetic: boolean;
  has_changes: boolean;
  created_at: string;
}

export interface TaskDetail extends TaskSummary {
  dsl: SchemeDsl;
  validation: {
    flags: Flag[];
    rule_confidence: Record<string, number>;
    scheme_confidence: number;
    passed: boolean;
  };
  diff: SchemeDiff;
  source_id: number | null;
  source_pages: number;
  source_mime: string | null;
  approved_version_id: number | null;
  comment: string | null;
}

export interface IngestJob {
  id: number;
  doc_id: string;
  status: "queued" | "running" | "done" | "failed";
  error: string | null;
  scheme_version_id: number | null;
}

export type Decision = "approve" | "reject";

export interface DecisionBody {
  decisions: Record<string, Decision>;
  edits: Record<string, { value: unknown }>;
  benefit_amount: number | null;
  benefit_verified: boolean;
  comment: string | null;
}

/** A rule with its "not" context, in tree order. */
export interface FlatRule {
  rule: RuleNode & { id: string; field: string };
  negated: boolean;
  group: "all" | "any";
}

export function flattenRules(node: RuleNode, negated = false, group: "all" | "any" = "all"): FlatRule[] {
  if (node.field && node.id) return [{ rule: node as FlatRule["rule"], negated, group }];
  if (node.not) return flattenRules(node.not, !negated, group);
  if (node.any) return node.any.flatMap((child) => flattenRules(child, negated, "any"));
  return (node.all ?? []).flatMap((child) => flattenRules(child, negated, group));
}

export const reviewKeys = {
  tasks: ["review", "tasks"] as const,
  task: (id: number) => ["review", "task", id] as const,
};

export function useTasks() {
  return useQuery({
    queryKey: reviewKeys.tasks,
    queryFn: () => apiFetch<TaskSummary[]>("/api/review/tasks"),
  });
}

export function useTask(id: number) {
  return useQuery({
    queryKey: reviewKeys.task(id),
    queryFn: () => apiFetch<TaskDetail>(`/api/review/tasks/${id}`),
  });
}

export interface BulkIngestOut {
  queued: number;
  failed: number;
  job_ids: number[];
  errors: { filename: string; reason: string }[];
}

export function useUploadGr() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (form: FormData) =>
      apiFetch<IngestJob>("/api/ingest/upload", { method: "POST", body: form }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: reviewKeys.tasks });
      void queryClient.invalidateQueries({ queryKey: ["admin", "analytics"] });
    },
  });
}

export function useBulkUploadGrs() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (form: FormData) =>
      apiFetch<BulkIngestOut>("/api/ingest/bulk", { method: "POST", body: form }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: reviewKeys.tasks });
      void queryClient.invalidateQueries({ queryKey: ["admin", "analytics"] });
    },
  });
}

/** decide / reject / publish all return the updated task. */
export function useTaskAction(id: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ action, body }: { action: "decide" | "reject" | "publish"; body?: unknown }) =>
      apiFetch<TaskDetail>(`/api/review/tasks/${id}/${action}`, {
        method: "POST",
        body: JSON.stringify(body ?? {}),
      }),
    onSuccess: (task) => {
      queryClient.setQueryData(reviewKeys.task(id), task);
      void queryClient.invalidateQueries({ queryKey: reviewKeys.tasks });
      void queryClient.invalidateQueries({ queryKey: ["admin", "analytics"] });
      void queryClient.invalidateQueries({ queryKey: ["schemes"] });
    },
  });
}
