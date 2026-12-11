import type { IntakeQuestion } from "./api";

const DONT_KNOW_RE = /^(i\s*don'?t\s*know|dont\s*know|not\s*sure|later|skip|idk|माहित\s*नाही|पता\s*नहीं)$/i;

export function isDontKnowPhrase(raw: string): boolean {
  return DONT_KNOW_RE.test(raw.trim());
}

/**
 * Validate a typed/edited value for a specific field.
 * Returns a plain-English error message if invalid, or null if valid.
 */
export function validateFieldInput(
  field: string,
  raw: string,
  spec?: Pick<IntakeQuestion, "type" | "unit" | "min" | "max" | "values">,
): string | null {
  const trimmed = raw.trim();
  if (!trimmed) {
    return "Please enter a value before saving.";
  }

  const isPercent = spec?.unit === "percent" || field.includes("percentage");
  const isNumeric = spec?.type === "number" || spec?.type === "integer" || isPercent;

  if (isNumeric) {
    // Allow optional % on percentage fields and commas on numbers (e.g. 1,50,000)
    const cleaned = (isPercent ? trimmed.replace(/%$/, "") : trimmed).replace(/,/g, "").trim();
    const num = Number(cleaned);
    if (!cleaned || !Number.isFinite(num)) {
      if (isPercent) {
        return "Enter a valid percentage number between 0 and 100 (e.g. 78.5).";
      }
      return "Enter a valid number (digits only, e.g. 150000).";
    }
    if (spec?.type === "integer" && !Number.isInteger(num)) {
      return "Enter a whole number without decimals.";
    }
    const min = spec?.min ?? (isPercent ? 0 : null);
    const max = spec?.max ?? (isPercent ? 100 : null);
    if (min !== null && min !== undefined && num < min) {
      return `Value must be at least ${min}.`;
    }
    if (max !== null && max !== undefined && num > max) {
      return `Value must be at most ${max}.`;
    }
    return null;
  }

  if (spec?.type === "date") {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(trimmed)) {
      return "Enter a valid date in YYYY-MM-DD format (e.g. 2005-08-15).";
    }
    const parsed = new Date(`${trimmed}T00:00:00Z`);
    if (Number.isNaN(parsed.getTime()) || parsed.toISOString().slice(0, 10) !== trimmed) {
      return "That calendar date does not exist. Please check day and month.";
    }
    if (field === "date_of_birth" && parsed.getTime() > Date.now()) {
      return "Date of birth cannot be in the future.";
    }
    return null;
  }

  if (spec?.type === "boolean") {
    if (!["true", "false", "yes", "no", "हो", "होय", "नाही", "हाँ", "हां", "नहीं"].includes(trimmed.toLowerCase())) {
      return "Please enter Yes or No.";
    }
    return null;
  }

  if (spec?.values && spec.values.length > 0 && !spec.values.includes(trimmed)) {
    return `Please choose one of the listed options.`;
  }

  return null;
}

/** Field-specific placeholder so every question doesn't show "1.5 lakh". */
export function placeholderForQuestion(q?: Pick<IntakeQuestion, "field" | "type" | "unit" | "min" | "max">): string {
  if (!q) return "Type or speak your answer";
  const f = q.field;
  if (f === "course_level") return "e.g. Undergraduate, Diploma, or Class 11";
  if (f === "annual_family_income") return "e.g. 1.5 lakh or 150000";
  if (q.unit === "percent" || f.includes("percentage")) return "e.g. 78.5 or 82%";
  if (f === "category") return "e.g. Open, OBC, SC, ST, VJNT, SBC, EWS";
  if (f === "gender") return "e.g. Female, Male, or Other";
  if (f === "date_of_birth") return "e.g. 2005-08-15 or 15 August 2005";
  if (f === "state") return "e.g. Maharashtra";
  if (f === "district") return "e.g. Pune";
  if (f === "course_stream") return "e.g. Engineering, Science, Commerce, Arts";
  if (f === "course_year") return "e.g. 1, 2, 3, or 4";
  if (f === "current_semester") return "e.g. 1 to 8";
  if (f === "latest_cgpa" || f === "latest_sgpa") return "e.g. 8.4";
  if (q.type === "boolean") return "e.g. Yes or No";
  if (q.type === "integer" || q.type === "number") {
    if (q.min != null && q.max != null) return `Enter a number (${q.min} to ${q.max})`;
    return "Enter a number";
  }
  return "Type or speak your answer";
}
