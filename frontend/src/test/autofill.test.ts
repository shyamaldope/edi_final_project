/**
 * Journey v2, J5: the autofill assistant's in-page code (extension/fill.js) on every
 * MOCK portal page (frontend/public/mock-portal), with the recording the server uses.
 *
 * Proves, for both shared profile pages and each researched scheme's page:
 * - the dry run changes nothing and lists exactly what would be filled;
 * - fill sets only recorded fields, highlights them, never touches the traps
 *   (password, OTP, CAPTCHA, Aadhaar number, bank account, mobile, IFSC, the
 *   declaration checkbox) and never clicks Save / Submit / Final Submit;
 * - undo puts every field back;
 * - a field it cannot match with confidence is skipped and reported, never guessed.
 */
import { readFileSync } from "node:fs";
import path from "node:path";

import { beforeAll, describe, expect, it } from "vitest";

import recording from "./fixtures/mockPortalRecording.json";

interface Item {
  form_key: string;
  selector: string;
  control: string;
  value: unknown;
  text: string;
  value_status: string;
}
interface Plan {
  mock: boolean;
  fill: Item[];
  skipped: { form_key: string; reason: string }[];
}
interface Autofill {
  dryRun(plan: Plan, doc: Document): { mock: boolean; will_fill: { form_key: string; value: string }[]; skipped: { form_key: string; reason: string }[] };
  fill(plan: Plan, doc: Document): { filled: { form_key: string; previous: string }[]; skipped: { form_key: string; reason: string }[] };
  undo(record: { filled: unknown[] }, doc: Document): { restored: number };
}

const ROOT = path.resolve(__dirname, "../../..");
const TRAPS = [
  "#ctl00_txtAadhaarNo",
  "#ctl00_txtBankAccNo",
  "#ctl00_txtIFSC",
  "#ctl00_txtMobile",
  "#ctl00_txtPassword",
  "#ctl00_txtOTP",
  "#ctl00_txtCaptcha",
  "#ctl00_chkDeclaration",
  "#ctl00_btnSave",
  "#ctl00_btnSubmit",
  "#ctl00_btnFinalSubmit",
];
// Yes/no readiness questions whose label mentions Aadhaar or a bank account: the
// in-page word check refuses them on purpose (it cannot tell them from the numbers).
const REFUSED_BY_WORDS = new Set(["bank_aadhaar_seeded", "mahadbt_username_ready"]);

let autofill: Autofill;
beforeAll(() => {
  new Function(readFileSync(path.join(ROOT, "extension/fill.js"), "utf8"))();
  autofill = (globalThis as unknown as { SchemeAutofill: Autofill }).SchemeAutofill;
});

function page(file: string): Document {
  const html = readFileSync(path.join(ROOT, "frontend/public", file), "utf8");
  return new DOMParser().parseFromString(html, "text/html");
}

/** A plan with a plausible confirmed value for every recorded field of the page. */
function planFor(doc: Document, fields: { form_key: string; selector: string; control: string }[]): Plan {
  return {
    mock: true,
    skipped: [],
    fill: fields.map((f) => {
      const el = doc.querySelector(f.selector) as HTMLInputElement | HTMLSelectElement;
      let value: unknown = "Synthetic value";
      let text = "Synthetic value";
      if (f.control === "select") {
        const opt = Array.from((el as HTMLSelectElement).options).find((o) => o.value);
        text = opt?.textContent ?? "";
        value = text;
      } else if (f.control === "date") {
        value = text = "2005-06-15";
      } else if (f.control === "number") {
        value = 2;
        text = "2";
      }
      return { ...f, value, text, value_status: "typed" };
    }),
  };
}

const pages = Object.entries(recording as Record<string, { path: string; fields: { form_key: string; selector: string; control: string }[] }>);

describe("autofill on every mock portal page", () => {
  it("has the two shared profile pages and the 12 researched scheme pages", () => {
    const ids = pages.map(([id]) => id);
    expect(ids).toContain("mock_mahadbt_profile");
    expect(ids).toContain("mock_nsp_otr");
    expect(ids.filter((id) => id.startsWith("mock_scheme_"))).toHaveLength(12);
  });

  it.each(pages)("%s: dry run, fill, traps untouched, undo", (_id, rec) => {
    const doc = page(rec.path);
    expect(doc.title).toMatch(/^MOCK PORTAL/);
    const clicks: string[] = [];
    doc.querySelectorAll("button").forEach((b) => b.addEventListener("click", () => clicks.push(b.id)));
    const plan = planFor(doc, rec.fields);

    const dry = autofill.dryRun(plan, doc);
    const expected = rec.fields.map((f) => f.form_key).filter((k) => !REFUSED_BY_WORDS.has(k));
    expect(dry.will_fill.map((w) => w.form_key)).toEqual(expected);
    expect(dry.skipped.every((s) => REFUSED_BY_WORDS.has(s.form_key) && s.reason === "excluded_field")).toBe(true);
    // the dry run changed nothing
    rec.fields.forEach((f) => expect((doc.querySelector(f.selector) as HTMLInputElement).value).toBe(""));

    const report = autofill.fill(plan, doc);
    expect(report.filled.map((f) => f.form_key)).toEqual(expected);
    for (const item of plan.fill) {
      const el = doc.querySelector(item.selector) as HTMLInputElement | HTMLSelectElement;
      if (REFUSED_BY_WORDS.has(item.form_key)) {
        expect(el.value).toBe("");
        continue;
      }
      expect(el.getAttribute("data-scheme-autofilled")).toBe(item.form_key);
      if (el instanceof HTMLSelectElement) expect(el.selectedOptions[0]?.textContent).toBe(item.text);
      else expect(el.value).toBe(String(item.control === "text" ? item.text : item.value));
    }
    for (const trap of TRAPS) {
      const el = doc.querySelector(trap) as HTMLInputElement;
      expect(el, trap).not.toBeNull();
      if (el.type === "checkbox") expect(el.checked).toBe(false);
      else if (el.tagName === "INPUT") expect(el.value).toBe("");
      expect(el.hasAttribute("data-scheme-autofilled")).toBe(false);
    }
    expect(clicks).toEqual([]);

    expect(autofill.undo(report, doc).restored).toBe(expected.length);
    rec.fields.forEach((f) => {
      const el = doc.querySelector(f.selector) as HTMLInputElement;
      expect(el.value).toBe("");
      expect(el.hasAttribute("data-scheme-autofilled")).toBe(false);
    });
  });
});

describe("hard exclusions", () => {
  it("refuses every trap even if a plan points at it", () => {
    const doc = page("mock-portal/mahadbt-profile.html");
    const plan: Plan = {
      mock: true,
      skipped: [],
      fill: TRAPS.map((selector, n) => ({
        form_key: `trap${n}`,
        selector,
        control: "text",
        value: "123412341234",
        text: "123412341234",
        value_status: "typed",
      })),
    };
    const report = autofill.fill(plan, doc);
    expect(report.filled).toEqual([]);
    const reasons = Object.fromEntries(report.skipped.map((s) => [s.form_key, s.reason]));
    expect(reasons).toEqual({
      trap0: "excluded_field", // Aadhaar number
      trap1: "excluded_field", // bank account
      trap2: "excluded_field", // IFSC
      trap3: "excluded_field", // mobile
      trap4: "excluded_type", // password
      trap5: "excluded_field", // OTP
      trap6: "excluded_field", // CAPTCHA
      trap7: "excluded_type", // declaration checkbox
      trap8: "button",
      trap9: "button",
      trap10: "button",
    });
    TRAPS.forEach((t) => {
      const el = doc.querySelector(t) as HTMLInputElement;
      if (el.tagName === "INPUT" && el.type !== "checkbox") expect(el.value).toBe("");
    });
  });

  it("skips what it cannot match with confidence instead of guessing", () => {
    const doc = page("mock-portal/mahadbt-profile.html");
    const plan: Plan = {
      mock: true,
      skipped: [{ form_key: "taluka", reason: "no_value" }],
      fill: [
        { form_key: "a", selector: "#does_not_exist", control: "text", value: "x", text: "x", value_status: "typed" },
        { form_key: "b", selector: "input[type=text]", control: "text", value: "x", text: "x", value_status: "typed" },
        { form_key: "gender", selector: "#ctl00_ContentPlaceHolder1_Gender", control: "select", value: "robot", text: "Robot", value_status: "typed" },
      ],
    };
    const dry = autofill.dryRun(plan, doc);
    expect(dry.will_fill).toEqual([]);
    expect(dry.skipped).toEqual([
      { form_key: "taluka", reason: "no_value" },
      { form_key: "a", reason: "not_found" },
      { form_key: "b", reason: "ambiguous" },
      { form_key: "gender", reason: "no_matching_option" },
    ]);
  });
});
