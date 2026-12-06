/** Display helpers for extracted document values. */
import type { TFunction } from "i18next";

import { ApiError } from "@/api/client";

const MONEY_FIELDS = new Set(["annual_family_income"]);
const PERCENT_FIELDS = new Set(["previous_marks_percentage", "disability_percentage"]);
const ENUM_FIELDS = new Set([
  "gender",
  "course_level",
  "course_stream",
  "institution_type",
  "admission_type",
]);

/** "2005-06-15" -> "15/06/2005" (the order printed on Indian certificates). */
function isoToIndian(value: string): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  return match ? `${match[3]}/${match[2]}/${match[1]}` : value;
}

export function formatFieldValue(name: string, value: unknown, t: TFunction): string {
  if (value === null || value === undefined) return t("documents.notRead");
  if (typeof value === "boolean") return value ? t("common.yes") : t("common.no");
  if (MONEY_FIELDS.has(name) && typeof value === "number") {
    return `₹${value.toLocaleString("en-IN")}`;
  }
  if (PERCENT_FIELDS.has(name)) return `${String(value)}%`;
  if (name === "aadhaar_last4") return `XXXX XXXX ${String(value)}`;
  if (ENUM_FIELDS.has(name)) return t(`values.${name}.${String(value)}`, String(value));
  if (typeof value === "string") return isoToIndian(value);
  return String(value);
}

/** The value to pre-fill when the user edits a field (what they would type). */
export function editText(name: string, value: unknown): string {
  if (value === null || value === undefined) return "";
  if (name === "is_hosteller") return value ? "Yes" : "No";
  if (typeof value === "string") return isoToIndian(value);
  return String(value);
}

/** Error code from our API's {"detail": {"code": ...}} answers, for i18n. */
export function documentErrorCode(error: unknown): string {
  if (error instanceof ApiError && typeof error.detail === "object" && error.detail !== null) {
    const code = (error.detail as { code?: unknown }).code;
    if (typeof code === "string") return code;
  }
  return "generic";
}

export function qualityIssues(error: unknown): { code: string; severity: string }[] {
  if (!(error instanceof ApiError) || typeof error.detail !== "object" || error.detail === null) {
    return [];
  }
  const quality = (error.detail as { quality?: { issues?: { code: string; severity: string }[] } })
    .quality;
  return quality?.issues ?? [];
}
