import { describe, expect, it } from "vitest";

import type { FormField } from "@/features/applications/api";
import { buildChecklist, levelHint, schemesInChecklist } from "@/features/documents/checklist";
import { checkSection } from "@/features/profile/validate";

const field = (over: Partial<FormField>): FormField => ({
  field: "x",
  type: "number",
  values: null,
  unit: null,
  value: null,
  source: null,
  document_type: null,
  locked: false,
  needed_by: [],
  min: null,
  max: null,
  required: false,
  profile_only: false,
  ...over,
});

describe("profile validation", () => {
  const pct = field({ field: "previous_marks_percentage", min: 0, max: 100 });
  const income = field({ field: "annual_family_income", type: "integer", min: 0, max: 100000000 });

  it("checks ranges, numbers and required answers", () => {
    expect(checkSection([pct], { previous_marks_percentage: "101" })[0]?.code).toBe("out_of_range");
    expect(checkSection([pct], { previous_marks_percentage: "78.4" })).toEqual([]);
    expect(checkSection([income], { annual_family_income: "-1" })[0]?.code).toBe("out_of_range");
    expect(checkSection([income], { annual_family_income: "1.5" })[0]?.code).toBe("whole_number");
    const req = field({ field: "ssc_percentage", required: true });
    expect(checkSection([req], { ssc_percentage: "" })[0]?.code).toBe("required");
    expect(checkSection([{ ...req, locked: true }], {})).toEqual([]);
  });

  it("checks CGPA against the scale and the semester against the year", () => {
    const cgpa = field({ field: "latest_cgpa", min: 0, max: 10 });
    const scale = field({ field: "cgpa_scale", type: "integer" });
    expect(checkSection([scale, cgpa], { cgpa_scale: "4", latest_cgpa: "8.5" })[0]).toMatchObject({
      field: "latest_cgpa",
      code: "above_scale",
    });
    expect(checkSection([scale, cgpa], { cgpa_scale: "10", latest_cgpa: "8.5" })).toEqual([]);
    const year = field({ field: "course_year", type: "integer" });
    const sem = field({ field: "current_semester", type: "integer" });
    expect(checkSection([year, sem], { course_year: "2", current_semester: "5" })[0]?.code).toBe("semester_mismatch");
    expect(checkSection([year, sem], { course_year: "2", current_semester: "4" })).toEqual([]);
    const passing = field({ field: "last_exam_passing_year", type: "integer", min: 1980, max: 2100 });
    const next = String(new Date().getFullYear() + 1);
    expect(checkSection([passing], { last_exam_passing_year: next })[0]?.code).toBe("future_year");
  });
});

describe("level-specific checklist", () => {
  it("names the latest marksheet for each level", () => {
    expect(levelHint("marksheet", { course_level: "pre_matric", school_class: 5 })).toEqual({ key: "school", params: { cls: 4 } });
    expect(levelHint("marksheet", { course_level: "hsc", course_year: 2 })?.key).toBe("fyjc");
    expect(levelHint("marksheet", { course_level: "ug", course_year: 1 })?.key).toBe("hsc");
    expect(levelHint("marksheet", { course_level: "ug", course_year: 2, current_semester: 4 })).toEqual({
      key: "semester",
      params: { sem: 3 },
    });
    expect(levelHint("marksheet", { course_level: "pg", course_year: 1 })?.key).toBe("degree");
    expect(levelHint("gap_certificate", { gap_years: 0 })?.key).toBe("gapNone");
    // No generic statements about certificates: they did not come from any scheme's rules.
    expect(levelHint("income_certificate", { course_level: "ug" })).toBeNull();
    expect(levelHint("caste_validity_certificate", { course_level: "ug" })).toBeNull();
    expect(levelHint("aadhaar", { course_level: "ug" })).toBeNull();
  });

  it("checks date of birth, academic year, and before_birth", () => {
    const dob = field({ field: "date_of_birth", type: "date" });
    const ay = field({ field: "academic_year", type: "string" });
    const pass = field({ field: "last_exam_passing_year", type: "integer", min: 1980, max: 2100 });
    expect(checkSection([dob], { date_of_birth: "2099-01-01" })[0]?.code).toBe("invalid_dob");
    expect(checkSection([ay], { academic_year: "2026/27" })[0]?.code).toBe("invalid_academic_year");
    expect(checkSection([ay], { academic_year: "2026-27" })).toEqual([]);
    expect(
      checkSection(
        [pass],
        { last_exam_passing_year: "2010" },
        [field({ field: "date_of_birth", type: "date", value: "2008-05-01" }), pass],
      )[0]?.code,
    ).toBe("before_birth");
    expect(checkSection([ay], { academic_year: "2026-25" })[0]?.code).toBe("invalid_academic_year");
    expect(checkSection([ay], { academic_year: "2026-29" })[0]?.code).toBe("invalid_academic_year");
    expect(checkSection([field({ field: "institution_name", type: "string" })], { institution_name: "A".repeat(201) })[0]?.code).toBe("too_long");
    expect(checkSection([field({ field: "previous_marks_percentage", min: 0, max: 100 })], { previous_marks_percentage: "Infinity" })[0]?.code).toBe("not_a_number");
    const scaleField = field({ field: "cgpa_scale", type: "integer" });
    const cgpaField = field({ field: "latest_cgpa", min: 0, max: 10, value: 8.5 });
    expect(checkSection([scaleField, cgpaField], { cgpa_scale: "4" }, [scaleField, cgpaField])[0]?.code).toBe("above_scale");
  });

  it("filters to one scheme and keeps the scheme's own wording", () => {
    const results = [
      {
        scheme_id: "a",
        status: "NOT_ELIGIBLE",
        document_checks: [
          { type: "marksheet", mandatory: true, status: "missing" as const, document_id: null, issues: [], note: "Previous year mark sheet" },
          { type: "income_certificate", mandatory: true, status: "missing" as const, document_id: null, issues: [], financial_year: "current_or_previous" },
        ],
      },
      {
        scheme_id: "b",
        status: "ELIGIBLE",
        document_checks: [{ type: "aadhaar", mandatory: true, status: "missing" as const, document_id: null, issues: [] }],
      },
    ];
    expect(buildChecklist(results, [], false).map((r) => r.type)).toEqual(["aadhaar"]);
    const onlyA = buildChecklist(results, [], false, "a");
    expect(onlyA.map((r) => r.type).sort()).toEqual(["income_certificate", "marksheet"]);
    expect(onlyA.find((r) => r.type === "marksheet")?.notes).toEqual([{ scheme: "a", note: "Previous year mark sheet" }]);
    expect(onlyA.find((r) => r.type === "income_certificate")?.financialYear).toBe("current_or_previous");
  });

  it("lists only schemes relevant to the student, never 0 of 0 for other levels", () => {
    const results = [
      { scheme_id: "school", status: "CANNOT_DECIDE", document_checks: [{ type: "bonafide_certificate", mandatory: true, status: "missing" as const, document_id: null, issues: [] }] },
      { scheme_id: "college", status: "CANNOT_DECIDE", document_checks: [{ type: "cap_allotment_letter", mandatory: true, status: "missing" as const, document_id: null, issues: [] }] },
      { scheme_id: "sc_only", status: "NOT_ELIGIBLE", document_checks: [{ type: "caste_validity_certificate", mandatory: true, status: "missing" as const, document_id: null, issues: [] }] },
    ];
    const rows = buildChecklist(results, [], false, null, ["college", "sc_only"], ["college"]);
    expect(rows.map((r) => r.type)).toEqual(["bonafide_certificate"]);
    // "Also show schemes I do not qualify for" adds not-eligible schemes of the same level only.
    const all = buildChecklist(results, [], true, null, ["college", "sc_only"], ["college"]);
    expect(all.map((r) => r.type).sort()).toEqual(["bonafide_certificate", "caste_validity_certificate"]);
    expect(schemesInChecklist(results, false, null, ["college", "sc_only"], ["college"]).size).toBe(1);
  });
});
