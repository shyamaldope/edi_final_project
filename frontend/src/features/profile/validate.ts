/**
 * Checks on the profile form before it is sent. The same checks run on the server
 * (backend/app/profile/validation.py), which has the final say; its errors come back in the
 * same shape and are shown next to the field. Error codes are translated as
 * `profile.errors.<code>`.
 */
import { ApiError } from "@/api/client";
import type { FormField } from "@/features/applications/api";

export interface AnswerError {
  field: string;
  code: string;
  params: Record<string, unknown>;
}

function num(raw: string | undefined): number | null {
  if (raw === undefined || raw.trim() === "") return null;
  const n = Number(raw);
  return Number.isFinite(n) ? n : Number.NaN;
}

/** Errors in one section. `all` = every visible field (to read values of other sections). */
export function checkSection(
  fields: FormField[],
  draft: Record<string, string>,
  all: FormField[] = fields,
): AnswerError[] {
  const errors: AnswerError[] = [];
  const add = (field: string, code: string, params: Record<string, unknown> = {}) =>
    errors.push({ field, code, params });
  const value = (name: string): string | undefined => {
    if (draft[name] !== undefined) return draft[name];
    const f = all.find((x) => x.field === name);
    return f && f.value !== null && f.value !== undefined ? String(f.value) : undefined;
  };

  for (const f of fields) {
    if (f.locked) continue;
    const raw = draft[f.field] ?? "";
    if (raw.trim() === "") {
      if (f.required) add(f.field, "required");
      continue;
    }
    if (f.type === "integer" || f.type === "number") {
      const n = num(raw);
      if (n === null) continue;
      if (Number.isNaN(n)) add(f.field, "not_a_number");
      else if (f.type === "integer" && !Number.isInteger(n)) add(f.field, "whole_number");
      else if ((f.min !== null && n < f.min) || (f.max !== null && n > f.max))
        add(f.field, "out_of_range", { min: f.min, max: f.max });
    } else if (f.type === "string" && raw.trim().length > 200) {
      add(f.field, "too_long", { max: 200 });
    }
  }
  const names = new Set(fields.map((f) => f.field));

  // CGPA / SGPA cannot be above the university's scale.
  const scale = num(value("cgpa_scale")) ?? 10;
  for (const name of ["latest_sgpa", "latest_cgpa"]) {
    const n = num(value(name));
    if (names.has(name) && n !== null && !Number.isNaN(n) && n > scale)
      add(name, "above_scale", { scale });
  }
  // Semester n belongs to year ceil(n / 2): year 2 = semester 3 or 4.
  const year = num(value("course_year"));
  const semester = num(value("current_semester"));
  if (
    (names.has("current_semester") || names.has("course_year")) &&
    year !== null &&
    semester !== null &&
    !Number.isNaN(year) &&
    !Number.isNaN(semester) &&
    semester !== 2 * year - 1 &&
    semester !== 2 * year
  )
    add("current_semester", "semester_mismatch", { year, allowed: [2 * year - 1, 2 * year] });
  // A passing year cannot be in the future, nor before birth + 8 years.
  const passing = num(draft.last_exam_passing_year);
  const thisYear = new Date().getFullYear();
  if (names.has("last_exam_passing_year") && passing !== null && !Number.isNaN(passing)) {
    if (passing > thisYear && passing <= 2100) {
      add("last_exam_passing_year", "future_year", { year: thisYear });
    } else {
      const dobRaw = value("date_of_birth");
      const bornYear = dobRaw ? Number(dobRaw.slice(0, 4)) : Number.NaN;
      if (Number.isFinite(bornYear) && bornYear > 1900 && passing < bornYear + 8) {
        add("last_exam_passing_year", "before_birth", { year: bornYear });
      }
    }
  }
  // Date of birth must not be in the future or unrealistic (< 3 or > 100 years).
  const dobDraft = draft.date_of_birth?.trim();
  if (names.has("date_of_birth") && dobDraft) {
    const dobDate = new Date(`${dobDraft}T00:00:00`);
    const now = new Date();
    const notYetBirthday =
      now.getMonth() < dobDate.getMonth() ||
      (now.getMonth() === dobDate.getMonth() && now.getDate() < dobDate.getDate());
    const ageYears = now.getFullYear() - dobDate.getFullYear() - (notYetBirthday ? 1 : 0);
    if (Number.isNaN(dobDate.getTime()) || dobDate > now || ageYears < 3 || ageYears > 100) {
      add("date_of_birth", "invalid_dob", { min_age: 3, max_age: 100 });
    }
  }
  // Academic year sanity format and logical span (e.g. 2026-27 or 2026-2027 or 2026).
  const acadYear = draft.academic_year?.trim();
  if (names.has("academic_year") && acadYear) {
    const m = /^(\d{4})(?:-(\d{2,4}))?$/.exec(acadYear);
    if (!m) {
      add("academic_year", "invalid_academic_year");
    } else {
      const startYr = Number(m[1]);
      const endRaw = m[2];
      const validStart = startYr >= 1990 && startYr <= thisYear + 1;
      let validEnd = true;
      if (endRaw !== undefined) {
        if (endRaw.length === 2) validEnd = Number(endRaw) === (startYr + 1) % 100;
        else if (endRaw.length === 4) validEnd = Number(endRaw) === startYr + 1;
        else validEnd = false;
      }
      if (!validStart || !validEnd) add("academic_year", "invalid_academic_year");
    }
  }
  return errors;
}

/** The server's field errors (422 invalid_answers), or [] for any other error. */
export function serverErrors(error: unknown): AnswerError[] {
  if (!(error instanceof ApiError) || error.status !== 422) return [];
  const detail = error.detail as { code?: string; errors?: AnswerError[] } | undefined;
  return detail?.code === "invalid_answers" && Array.isArray(detail.errors) ? detail.errors : [];
}
