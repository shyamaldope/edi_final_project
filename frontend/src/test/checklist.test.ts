import { describe, expect, it } from "vitest";

import { buildChecklist } from "@/features/documents/checklist";

const check = (type: string, status: string, mandatory = true, issues: string[] = []) => ({
  type,
  mandatory,
  status: status as "ok",
  document_id: null,
  issues: issues.map((code) => ({ code, severity: "fail" as const, field: null })),
});

describe("buildChecklist", () => {
  const results = [
    { scheme_id: "a", status: "ELIGIBLE_BUT_DOCUMENT_ISSUES", document_checks: [check("income_certificate", "invalid", true, ["expired"]), check("aadhaar", "ok")] },
    { scheme_id: "b", status: "ELIGIBLE", document_checks: [check("aadhaar", "ok"), check("hostel_certificate", "not_provided", false)] },
    { scheme_id: "c", status: "NOT_ELIGIBLE", document_checks: [check("domicile_certificate", "missing")] },
  ];

  it("uses only schemes the student may still get, worst status first", () => {
    const rows = buildChecklist(results, [], false);
    expect(rows.map((r) => [r.type, r.status])).toEqual([
      ["income_certificate", "expired"],
      ["hostel_certificate", "not_uploaded"],
      ["aadhaar", "passed"],
    ]);
    expect(rows.find((r) => r.type === "aadhaar")?.mandatoryFor).toEqual(["a", "b"]);
    expect(rows.find((r) => r.type === "hostel_certificate")?.optionalFor).toEqual(["b"]);
  });

  it("can include every scheme, and the student's own uploads override while new", () => {
    const rows = buildChecklist(
      results,
      [
        { id: 1, doc_type: "domicile_certificate", status: "processing", confirmed: false },
        { id: 2, doc_type: "aadhaar", status: "ready", confirmed: false },
      ],
      true,
    );
    expect(rows.find((r) => r.type === "domicile_certificate")).toMatchObject({ status: "reading", documentId: 1 });
    expect(rows.find((r) => r.type === "aadhaar")).toMatchObject({ status: "to_confirm", documentId: 2 });
  });
});
