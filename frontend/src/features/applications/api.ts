/**
 * Guided profile form (GET /api/profile/form) and the application workspace
 * (GET/POST /api/applications/{scheme}). Mirrors backend/app/profile/onboarding.py and
 * backend/app/applications/service.py.
 *
 * Local progress ("stage") and the status on the official portal ("government_status",
 * entered by the student) are separate fields on purpose: the app cannot read the portal.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch } from "@/api/client";
import type {
  DocumentCheck,
  EligibilityStatus,
  LocalizedText,
} from "@/features/results/api";

export interface FormField {
  field: string;
  type: "integer" | "number" | "boolean" | "enum" | "string" | "date";
  values: string[] | null;
  unit: string | null;
  value: unknown;
  source: "document" | "typed" | null;
  document_type: string | null;
  locked: boolean;
  needed_by: string[];
  min: number | null;
  max: number | null;
  /** Must be answered before this section can be saved (depends on other answers). */
  required: boolean;
  /** An academic detail no rule uses; it tailors the form and the document checklist. */
  profile_only: boolean;
  /** Shown only while this other answer is one of depends_values ("true"/"false" for yes/no). */
  depends_on?: string | null;
  depends_values?: string[] | null;
}

export interface ProfileForm {
  sections: {
    key: string;
    fields: FormField[];
    answered: number;
    total: number;
  }[];
  answered: number;
  total: number;
  percent: number;
  /** Course year / semester was typed before this academic year began. */
  update_year_reminder: boolean;
}

export const PROFILE_FORM_KEY = ["profile-form"];

export function useProfileForm() {
  return useQuery({
    queryKey: PROFILE_FORM_KEY,
    queryFn: () => apiFetch<ProfileForm>("/api/profile/form"),
  });
}

export type Stage = "not_started" | "preparing" | "approved" | "handed_off";
export const GOVERNMENT_STATUSES = [
  "not_reported",
  "submitted",
  "under_scrutiny",
  "returned_for_correction",
  "approved",
  "rejected",
  "disbursed",
] as const;
export type GovernmentStatus = (typeof GOVERNMENT_STATUSES)[number];

export interface ApplicationField {
  field: string;
  type: "integer" | "number" | "boolean" | "enum" | "string" | "date";
  values: string[] | null;
  unit: string | null;
  value: unknown;
  source: "document" | "typed" | "derived" | "draft" | "account" | null;
  document_type: string | null;
  locked: boolean;
  required: boolean;
  rule_result: "pass" | "fail" | "unknown" | null;
  /** The field on the official form (form map key). */
  form_key?: string | null;
  /** Section 3 status of the value; never "candidate" (unconfirmed values stay out). */
  value_status?: "typed" | "from_document" | "issuer_signed" | "derived" | null;
  /** How sure we are that the official form has this field. */
  verification?: "official_source" | "owner_confirmed_on_portal" | "unknown";
  source_url?: string | null;
  basis?: string | null;
  /** Listed under "You enter this on the portal" (never auto-filled). */
  on_portal?: boolean;
}

/** A field only the student enters on the portal; the app never holds its value. */
export interface PortalOnlyField {
  form_key: string;
  section: string;
  /** true: never stored (Aadhaar number, bank account, OTP...); false: not collected. */
  sensitive: boolean;
}

export interface ApplicationSection {
  key: string;
  fields: ApplicationField[];
}

export interface DetailedDocumentItem {
  key: string;
  doc_type: string;
  qualification_level: string | null;
  title: string;
  qualification_ref: string | null;
  reason: string;
  requirement: "mandatory" | "optional" | "conditional";
  multiple: boolean;
  instructions: string;
  supported_formats: string[];
  max_size_mb: number;
  pack_max_kb: number;
  upload_status: "missing" | "uploaded";
  extraction_status: "not_started" | "processing" | "extracted" | "failed";
  review_status: "pending" | "needs_review" | "confirmed";
  reused: boolean;
}

export interface QualificationRecord {
  document_id: number;
  filename: string | null;
  qualification_level: string;
  board_or_university: string | null;
  course: string | null;
  passing_year: number | null;
  percentage: number | null;
  sgpa: number | null;
  cgpa: number | null;
  marks_obtained: number | null;
  total_marks: number | null;
  result_status: string | null;
  confirmed: boolean;
}

export interface Workspace {
  scheme_id: string;
  scheme_version: number;
  scheme_name: LocalizedText;
  department: string | null;
  portal?: string | null;
  official_link: string | null;
  official_link_is_general?: boolean;
  guideline_urls?: { doc_id: string; title?: string | null; url?: string | null }[];
  verification_status: string;
  last_verified: string | null;
  application_window: { start: string | null; end: string | null };
  eligibility: EligibilityStatus;
  fields: {
    field: string;
    value: unknown;
    source: "document" | "typed" | "derived" | "draft" | "account" | null;
    document_type: string | null;
    rule_result: "pass" | "fail" | "unknown" | null;
  }[];
  sections?: ApplicationSection[];
  detailed_checklist?: DetailedDocumentItem[];
  qualifications?: QualificationRecord[];
  /** Which form maps the form is built from (base map, researched additions, rules). */
  form_maps?: string[];
  portal_only?: PortalOnlyField[];
  draft_data?: Record<string, unknown>;
  missing_fields: string[];
  documents: DocumentCheck[];
  manual_checks: string[];
  blockers: string[];
  can_approve: boolean;
  preparation_status?: string;
  stage: Stage;
  approved_at: string | null;
  approval_stale: boolean;
  /** Approved and unchanged since: the autofill assistant may be used. */
  fill_ready?: boolean;
  handed_off_at: string | null;
  official_reference: string | null;
  government_status: GovernmentStatus;
  government_status_note: string | null;
  government_status_at: string | null;
  history: { at: string; event: string; detail: string | null }[];
  disclaimer: string;
}

export interface ApplicationSummary {
  scheme_id: string;
  stage: Stage;
  official_reference: string | null;
  government_status: GovernmentStatus;
  updated_at: string;
}

export function useApplications() {
  return useQuery({
    queryKey: ["applications"],
    queryFn: () => apiFetch<ApplicationSummary[]>("/api/applications"),
  });
}

export function useWorkspace(schemeId: string) {
  return useQuery({
    queryKey: ["applications", schemeId],
    queryFn: () =>
      apiFetch<Workspace>(`/api/applications/${encodeURIComponent(schemeId)}`),
  });
}

export type WorkspaceAction =
  | { action: "start" }
  | { action: "save_draft"; draft: Record<string, unknown> }
  | { action: "approve"; confirm: boolean }
  | { action: "hand_off" }
  | { action: "reference"; reference: string }
  | { action: "government_status"; status: GovernmentStatus; note?: string };

export function useWorkspaceAction(schemeId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: WorkspaceAction) =>
      apiFetch<{ workspace: Workspace; official_link: string | null }>(
        `/api/applications/${encodeURIComponent(schemeId)}`,
        {
          method: "POST",
          body: JSON.stringify(body),
        },
      ),
    onSuccess: (data) => {
      queryClient.setQueryData(["applications", schemeId], data.workspace);
      void queryClient.invalidateQueries({
        queryKey: ["applications"],
        exact: true,
      });
      void queryClient.invalidateQueries({ queryKey: ["results"] });
      void queryClient.invalidateQueries({ queryKey: PROFILE_FORM_KEY });
    },
  });
}

/** Human date for ISO timestamps (local time). */
export function shortDate(iso: string | null): string {
  return iso
    ? new Date(iso).toLocaleDateString("en-IN", {
        day: "numeric",
        month: "short",
        year: "numeric",
      })
    : "";
}
