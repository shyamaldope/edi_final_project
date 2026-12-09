/** Pure logic of the document checklist (see DocumentChecklist.tsx for the meaning of each status). */
import type { StudentDocument } from "@/features/documents/api";
import type { DocumentCheck } from "@/features/results/api";

export type ChecklistStatus =
  | "problem"
  | "expired"
  | "failed"
  | "not_uploaded"
  | "reading"
  | "to_confirm"
  | "check"
  | "passed";

const ORDER: ChecklistStatus[] = ["problem", "expired", "failed", "not_uploaded", "reading", "to_confirm", "check", "passed"];

export interface ChecklistRow {
  type: string;
  mandatoryFor: string[]; // scheme ids
  optionalFor: string[];
  status: ChecklistStatus;
  issues: string[]; // issue codes
  documentId: number | null;
  /** The schemes' own wording for this document (from the official source), per scheme. */
  notes: { scheme: string; note: string }[];
  /** Validity rule of the scheme(s), e.g. "current_or_previous" financial year. */
  financialYear: string | null;
  /** Schemes the student may still get (relevant, not "not eligible") that require it.
   * Journey v2 Step 4: the checklist is ordered by this count, most useful first. */
  stillPossibleFor: string[];
  /** Listed only because the student chose to see other schemes: every scheme that asks
   * for it is one they do not qualify for. Never counted as required. */
  onlyNotEligible: boolean;
}

/** How many not-yet-uploaded documents are asked for at once (Step 4: "a few at a time"). */
export const NEXT_COUNT = 2;

/** 0 = uploaded, needs the student's action; 1 = to upload; 2 = done; 3 = not needed. */
export function checklistGroup(row: Pick<ChecklistRow, "status" | "onlyNotEligible">): number {
  if (row.onlyNotEligible) return 3;
  if (row.status === "passed" || row.status === "check") return 2;
  if (row.status === "not_uploaded") return 1;
  return 0;
}

function checkStatus(check: DocumentCheck): ChecklistStatus {
  if (check.status === "invalid") return check.issues.some((i) => i.code === "expired") ? "expired" : "problem";
  if (check.status === "warning") return "check";
  if (check.status === "ok") return "passed";
  return "not_uploaded";
}

/** Which schemes' documents the checklist lists (pure, so it can be unit-tested).
 * Default: schemes relevant to the student (`notRelevant` from GET /api/results: other
 * education level, or a rule on level / stream / gender / domicile / category fails) that
 * are not "not eligible". `includeAll` adds not-eligible schemes of the student's own
 * level; schemes for other education levels (`otherLevel`) are never listed. */
export function schemesInChecklist(
  results: { scheme_id: string; status: string }[],
  includeAll: boolean,
  onlyScheme: string | null = null,
  notRelevant: string[] = [],
  otherLevel: string[] = [],
): Set<string> {
  const ids = new Set<string>();
  for (const r of results) {
    if (onlyScheme !== null) {
      if (r.scheme_id === onlyScheme) ids.add(r.scheme_id);
    } else if (includeAll ? !otherLevel.includes(r.scheme_id) : r.status !== "NOT_ELIGIBLE" && !notRelevant.includes(r.scheme_id)) {
      ids.add(r.scheme_id);
    }
  }
  return ids;
}

/** Pure function so it can be unit-tested. */
export function buildChecklist(
  results: { scheme_id: string; status: string; document_checks: DocumentCheck[] }[],
  documents: Pick<StudentDocument, "id" | "doc_type" | "status" | "confirmed">[],
  includeAll: boolean,
  onlyScheme: string | null = null,
  notRelevant: string[] = [],
  otherLevel: string[] = [],
): ChecklistRow[] {
  const rows = new Map<string, ChecklistRow>();
  const shown = schemesInChecklist(results, includeAll, onlyScheme, notRelevant, otherLevel);
  const possible = (r: { scheme_id: string; status: string }) =>
    r.status !== "NOT_ELIGIBLE" && !notRelevant.includes(r.scheme_id);
  const anyPossible = new Map<string, boolean>();
  for (const result of results) {
    if (!shown.has(result.scheme_id)) continue;
    for (const check of result.document_checks) {
      const row = rows.get(check.type) ?? {
        type: check.type,
        mandatoryFor: [],
        optionalFor: [],
        status: "passed" as ChecklistStatus,
        issues: [],
        documentId: null,
        notes: [],
        financialYear: null,
        stillPossibleFor: [],
        onlyNotEligible: false,
      };
      (check.mandatory ? row.mandatoryFor : row.optionalFor).push(result.scheme_id);
      if (possible(result)) {
        anyPossible.set(check.type, true);
        if (check.mandatory) row.stillPossibleFor.push(result.scheme_id);
      }
      if (check.note) row.notes.push({ scheme: result.scheme_id, note: check.note });
      if (check.financial_year && check.financial_year !== "any") row.financialYear = check.financial_year;
      const s = checkStatus(check);
      if (ORDER.indexOf(s) < ORDER.indexOf(row.status)) row.status = s;
      for (const issue of check.issues) if (!row.issues.includes(issue.code)) row.issues.push(issue.code);
      rows.set(check.type, row);
    }
  }
  for (const row of rows.values()) row.onlyNotEligible = !anyPossible.get(row.type);
  // The student's own uploads say more than the engine while a document is new.
  for (const row of rows.values()) {
    const mine = documents.filter((d) => d.doc_type === row.type);
    if (mine.length === 0) continue;
    const latest = mine.reduce((a, b) => (b.id > a.id ? b : a));
    row.documentId = latest.id;
    if (latest.status === "processing") row.status = "reading";
    else if (latest.status === "failed" && row.status === "not_uploaded") row.status = "failed";
    else if (latest.status === "ready" && !latest.confirmed) row.status = "to_confirm";
  }
  // Uploaded documents that need the student first, then documents to upload ordered by
  // how many schemes the student may still get need them, then done, then not needed.
  return [...rows.values()].sort(
    (a, b) =>
      checklistGroup(a) - checklistGroup(b) ||
      ORDER.indexOf(a.status) - ORDER.indexOf(b.status) ||
      b.stillPossibleFor.length - a.stillPossibleFor.length ||
      b.mandatoryFor.length - a.mandatoryFor.length ||
      a.type.localeCompare(b.type),
  );
}


/** Profile answers that make the checklist specific (from GET /api/profile/form). */
export interface StudyLevel {
  course_level?: unknown;
  course_year?: unknown;
  current_semester?: unknown;
  school_class?: unknown;
  gap_years?: unknown;
}

/**
 * "For you" line for a document type, worked out from the student's own answers (which
 * marksheet is the latest one, which year the bonafide must be for). It never adds a
 * requirement: the scheme's wording (row.notes) stays the rule. i18n key + params, or null.
 * Generic statements about certificates (issuing office, who must have one) were removed
 * on purpose: they were not taken from any scheme's published rules.
 */
export function levelHint(type: string, p: StudyLevel): { key: string; params: Record<string, number> } | null {
  const n = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? v : null);
  const level = typeof p.course_level === "string" ? p.course_level : null;
  const year = n(p.course_year);
  const sem = n(p.current_semester);
  const cls = n(p.school_class);
  if (type === "marksheet") {
    if (level === "pre_matric" || level === "ssc") return cls && cls > 1 ? { key: "school", params: { cls: cls - 1 } } : null;
    if (level === "hsc") return year === 2 ? { key: "fyjc", params: {} } : year === 1 ? { key: "ssc", params: {} } : null;
    if (sem && sem > 1) return { key: "semester", params: { sem: sem - 1 } };
    if (year && year > 1) return { key: "year", params: { year: year - 1 } };
    if (year === 1 || sem === 1) {
      if (level === "ug") return { key: "hsc", params: {} };
      if (level === "pg" || level === "phd") return { key: "degree", params: {} };
      return { key: "qualifying", params: {} };
    }
    return null;
  }
  if (type === "bonafide_certificate" && level && level !== "pre_matric" && year) return { key: "bonafide", params: { year } };
  if (type === "bonafide_certificate" && (level === "pre_matric" || level === "ssc")) return { key: "bonafideSchool", params: {} };
  if (type === "gap_certificate" && n(p.gap_years) !== null) {
    const gaps = n(p.gap_years) ?? 0;
    return gaps > 0 ? { key: "gapYes", params: { n: gaps } } : { key: "gapNone", params: {} };
  }
  if (type === "fee_receipt") return { key: "feeReceipt", params: { year: year ?? 1 } };
  return null;
}

export const MULTI_PAGE_DOC_TYPES = new Set([
  "marksheet",
  "income_certificate",
  "caste_validity_certificate",
  "admission_letter",
  "bonafide_certificate",
  "fee_receipt",
]);
