/** Journey v2, J3 (Steps 4 to 6): documents by what they unlock, a few at a time, "What
 * changed" after a confirmation, and the section 3 wording for every value's status. */
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setAccessToken } from "@/api/client";
import { buildChecklist, checklistGroup, NEXT_COUNT } from "@/features/documents/checklist";
import { DocumentChecklist } from "@/features/documents/DocumentChecklist";
import { WhatChangedNote } from "@/features/documents/WhatChangedNote";
import type { TraceNode } from "@/features/results/api";
import { basedOn, SOURCE_METHODS, valueStatus } from "@/features/results/valueStatus";
import { changeLanguage } from "@/i18n";
import en from "@/i18n/en.json";
import hi from "@/i18n/hi.json";
import mr from "@/i18n/mr.json";

import { renderWithProviders } from "./render";

const check = (type: string, status = "missing", mandatory = true) => ({
  type,
  mandatory,
  status: status as "missing",
  document_id: null,
  issues: [],
});

// Three schemes the student may still get, one they cannot.
const RESULTS = [
  { scheme_id: "a", status: "CANNOT_DECIDE", document_checks: [check("income_certificate"), check("caste_certificate"), check("aadhaar", "ok")] },
  { scheme_id: "b", status: "ELIGIBLE_BUT_DOCUMENT_ISSUES", document_checks: [check("income_certificate"), check("caste_certificate"), check("marksheet")] },
  { scheme_id: "c", status: "CANNOT_DECIDE", document_checks: [check("income_certificate"), check("hostel_certificate"), check("bonafide_certificate", "missing", false)] },
  { scheme_id: "x", status: "NOT_ELIGIBLE", document_checks: [check("disability_certificate"), check("income_certificate")] },
];

describe("document checklist (Step 4)", () => {
  it("never asks for a document only a scheme the student cannot get needs", () => {
    const rows = buildChecklist(RESULTS, [], false);
    expect(rows.map((r) => r.type)).not.toContain("disability_certificate");
    for (const row of rows) expect(row.stillPossibleFor).not.toContain("x");
  });

  it("orders documents by how many schemes the student may still get need them", () => {
    const rows = buildChecklist(RESULTS, [], false).filter((r) => checklistGroup(r) === 1);
    expect(rows.map((r) => [r.type, r.stillPossibleFor.length])).toEqual([
      ["income_certificate", 3],
      ["caste_certificate", 2],
      ["hostel_certificate", 1],
      ["marksheet", 1],
      ["bonafide_certificate", 0], // optional only
    ]);
  });

  it("marks a document wanted only by not-eligible schemes as not needed, last", () => {
    const rows = buildChecklist(RESULTS, [], true); // "also show schemes I do not qualify for"
    const disability = rows.find((r) => r.type === "disability_certificate");
    expect(disability).toMatchObject({ onlyNotEligible: true, stillPossibleFor: [] });
    expect(rows.at(-1)?.type).toBe("disability_certificate");
    // The income certificate is still needed by a, b and c; x does not count.
    expect(rows.find((r) => r.type === "income_certificate")?.stillPossibleFor).toEqual(["a", "b", "c"]);
  });

  it("a scheme set aside as not relevant counts as not possible", () => {
    const rows = buildChecklist(RESULTS, [], false, null, ["c"]);
    expect(rows.map((r) => r.type)).not.toContain("hostel_certificate");
    expect(rows.find((r) => r.type === "income_certificate")?.stillPossibleFor).toEqual(["a", "b"]);
  });
});

describe("value status words (section 3)", () => {
  it("maps every source method to one of the section 3 statuses", () => {
    expect(SOURCE_METHODS.map((m) => [m, valueStatus(m)])).toEqual([
      ["digilocker", "issuer_signed"],
      ["qr", "issuer_signed"],
      ["pdf_text", "from_document"],
      ["ocr", "from_document"],
      ["typed", "typed"],
      ["derived", "derived"],
      ["simulated", "simulated"],
    ]);
    expect(valueStatus("something_new")).toBe("candidate"); // never more than "to confirm"
  });

  it("says what a result is based on", () => {
    const leaf = (method: string | null): TraceNode => ({
      id: "r",
      kind: "condition",
      result: "pass",
      field: "f",
      op: "==",
      expected: 1,
      found: 1,
      value_source: method ? { method, trust: "low", document_id: null, document_type: null, field_id: null } : null,
      rule_source: null,
      reason: null,
      children: [],
    });
    const all = (...children: TraceNode[]): TraceNode => ({ ...leaf(null), kind: "all", children });
    expect(basedOn({ trace: all(leaf("typed"), leaf("ocr")) })).toBe("documents");
    expect(basedOn({ trace: all(leaf("typed"), leaf("qr")) })).toBe("documents");
    expect(basedOn({ trace: all(leaf("typed"), leaf("derived")) })).toBe("typed");
    expect(basedOn({ trace: all(leaf(null)) })).toBe("none");
  });

  // Words for "verified" in each language. A value of the student is never called
  // verified: only scheme rules / sources may be "(not) verified", and disclaimers may say
  // "not an official verification".
  const VERIFIED = { en: /verif/i, mr: /पडताळ|सत्यापि/, hi: /सत्यापि/ };
  const ALLOWED = new Set([
    // Disclaimers and "not an official verification" (negations, required wording).
    "disclaimer",
    "documents.ai.notOfficial",
    "checklist.note",
    // Scheme rules, amounts, offices and sources (about scheme data, not student values).
    "trace.reasons.unverified_rule_value",
    "roadmap.officeNotVerified",
    "admin.audit.codes.todo_verify",
    "adminSchemes.amountUnverified",
    "adminSchemes.todoTitle",
    "adminSchemes.todoIntro",
    "adminSchemes.todoNone",
    "schemes.windowUnknown",
    "schemes.notVerified",
    "apply.blockers.rules_not_verified",
    "schemesX.verified",
    "schemesX.pendingTitle",
    "schemesX.pendingIntro",
    "schemesX.verification",
    "schemesX.lastVerified",
    "monitoring.coverageStatus.verified",
    // Email-ownership codes on the college join page (about the email, not a document value).
    "join.newAccountHelp",
    "join.sendCode",
    "join.resendCode",
    "join.codeSentSmtp",
    "join.codeSentConsole",
    "join.verificationCode",
    "join.codeRequired",
    "join.verifyAndJoin",
  ]);

  function strings(obj: unknown, prefix = ""): [string, string][] {
    if (typeof obj === "string") return [[prefix, obj]];
    if (obj && typeof obj === "object")
      return Object.entries(obj).flatMap(([k, v]) => strings(v, prefix ? `${prefix}.${k}` : k));
    return [];
  }

  it.each([
    ["en", en],
    ["mr", mr],
    ["hi", hi],
  ] as const)("no student-facing value is called verified (%s)", (lang, bundle) => {
    const offending = strings(bundle)
      .filter(([, text]) => VERIFIED[lang].test(text))
      .map(([key]) => key)
      .filter((key) => !ALLOWED.has(key));
    expect(offending).toEqual([]);
  });

  it.each([
    ["en", en],
    ["mr", mr],
    ["hi", hi],
  ] as const)("every value-status label exists and never says verified (%s)", (lang, bundle) => {
    const labels = strings(bundle).filter(([key]) =>
      /^(valueStatus|consistency\.trust|results\.basedOn|apply\.source)\./.test(key),
    );
    expect(labels.map(([k]) => k)).toEqual(
      expect.arrayContaining([
        "valueStatus.candidate",
        "valueStatus.typed",
        "valueStatus.from_document",
        "valueStatus.issuer_signed",
        "results.basedOn.documents",
        "results.basedOn.typed",
      ]),
    );
    for (const [, text] of labels) expect(text).not.toMatch(VERIFIED[lang]);
  });
});

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

describe("checklist screen", () => {
  beforeEach(() => {
    setAccessToken("t");
    changeLanguage("en");
    const results = RESULTS.map((r) => ({
      ...r,
      scheme_name: { en: `Scheme ${r.scheme_id}` },
      scheme_version: 1,
      synthetic: false,
      trace: { id: null, kind: "all", result: "unknown", children: [] },
      unmapped_conditions: [],
      missing_fields: [],
      failed_rules: [],
      unverified_rules: [],
      benefit_amount: null,
      official_link: null,
    }));
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url = input.toString();
        if (url.startsWith("/api/results"))
          return Promise.resolve(json(200, { results, not_relevant: [], other_level: [], roadmap: [], questions: [] }));
        if (url.startsWith("/api/profile/form")) return Promise.resolve(json(200, { sections: [] }));
        return Promise.resolve(json(200, []));
      }),
    );
  });
  afterEach(() => vi.unstubAllGlobals());

  it("asks for the most useful documents first, a few at a time, with results not blocked", async () => {
    renderWithProviders(<DocumentChecklist documents={[]} />);
    const start = await screen.findByTestId("checklist-start");
    expect(start).toHaveTextContent("Start with these");
    expect(start).toHaveTextContent("You can see your results without any document.");
    expect(screen.getByTestId("checklist-why-income_certificate")).toHaveTextContent(
      "Needed by 3 schemes you may still get",
    );
    expect(screen.getByTestId("checklist-caste_certificate")).toBeInTheDocument();
    // Only NEXT_COUNT documents to upload are shown at first.
    expect(screen.queryByTestId("checklist-hostel_certificate")).not.toBeInTheDocument();
    const more = screen.getByTestId("checklist-show-more");
    expect(more).toHaveTextContent(`Show ${5 - NEXT_COUNT} more documents`);
    await userEvent.click(more);
    expect(screen.getByTestId("checklist-hostel_certificate")).toBeInTheDocument();
    expect(screen.getByTestId("checklist-marksheet")).toBeInTheDocument();
    // Required documents counted only for schemes the student may still get.
    expect(screen.getByTestId("checklist-progress")).toHaveTextContent("1 of 5 required documents ready") // aadhaar is already ok;
    expect(screen.queryByTestId("checklist-disability_certificate")).not.toBeInTheDocument();
  });
});

describe("What changed (Step 6)", () => {
  beforeEach(() => changeLanguage("en"));

  it("lists the moves, what is still needed and the open questions", () => {
    renderWithProviders(
      <WhatChangedNote
        changed={{
          moved: [
            { scheme_id: "a", scheme_name: { en: "Scheme A" }, before: "CANNOT_DECIDE", after: "ELIGIBLE" },
            { scheme_id: "b", scheme_name: { en: "Scheme B" }, before: "CANNOT_DECIDE", after: "NOT_ELIGIBLE" },
          ],
          still_needs: [{ doc_type: "caste_certificate", schemes: ["a"] }],
          questions_open: 2,
        }}
      />,
    );
    const note = screen.getByTestId("what-changed");
    expect(note).toHaveTextContent("2 schemes changed:");
    expect(within(note).getByTestId("moved-a")).toHaveTextContent("Scheme A: Information missing → Eligible");
    expect(within(note).getByTestId("moved-b")).toHaveTextContent("Scheme B: Information missing → Not eligible");
    expect(note).toHaveTextContent("1 scheme you may still get needs your Caste certificate.");
    expect(note).toHaveTextContent("2 questions are still open for those schemes.");
  });

  it("says plainly when nothing changed", () => {
    renderWithProviders(<WhatChangedNote changed={{ moved: [], still_needs: [], questions_open: 0 }} />);
    expect(screen.getByTestId("what-changed")).toHaveTextContent("No result changed yet.");
  });
});
