/**
 * Journey v2, J5: the autofill assistant's page code (extension/fill.js) in a REAL
 * browser on the MOCK portal pages served by the dev server. Creates no data and
 * calls no API: the plan comes from the mock recording, as the server would send it.
 *
 * (Loading the packed extension itself needs a Chromium build that allows
 * extensions in automation; the page code is the part that touches the portal.)
 */
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { expect, test } from "@playwright/test";

const here = path.dirname(fileURLToPath(import.meta.url));
const fillJs = path.resolve(here, "../../extension/fill.js");
const recording = JSON.parse(
  readFileSync(path.resolve(here, "../src/test/fixtures/mockPortalRecording.json"), "utf-8"),
) as Record<string, { path: string; fields: { form_key: string; selector: string; control: string }[] }>;

for (const pageId of ["mock_mahadbt_profile", "mock_nsp_otr", "mock_scheme_in_nsp_csss"]) {
  test(`dry run, fill and undo on ${pageId}, traps untouched`, async ({ page }) => {
    const rec = recording[pageId];
    await page.goto(rec.path);
    await expect(page.getByRole("alert")).toContainText("MOCK PORTAL");
    await page.addScriptTag({ path: fillJs });
    const clicks: string[] = [];
    await page.exposeFunction("recordClick", (id: string) => clicks.push(id));
    await page.evaluate(() =>
      document.querySelectorAll("button").forEach((b) =>
        b.addEventListener("click", () => (window as unknown as { recordClick(id: string): void }).recordClick(b.id)),
      ),
    );

    const result = await page.evaluate((fields) => {
      type F = { form_key: string; selector: string; control: string };
      const plan = {
        mock: true,
        skipped: [],
        fill: (fields as F[]).map((f) => {
          const el = document.querySelector(f.selector) as HTMLSelectElement | HTMLInputElement;
          const text =
            f.control === "select"
              ? (Array.from((el as HTMLSelectElement).options).find((o) => o.value)?.textContent ?? "")
              : f.control === "date"
                ? "2005-06-15"
                : f.control === "number"
                  ? "2"
                  : "Synthetic value";
          return { ...f, value: text, text, value_status: "typed" };
        }),
      };
      const api = (globalThis as unknown as {
        SchemeAutofill: {
          dryRun(p: unknown): { will_fill: unknown[] };
          fill(p: unknown): { filled: unknown[]; skipped: { form_key: string; reason: string }[] };
          undo(r: unknown): { restored: number };
        };
      }).SchemeAutofill;
      const dry = api.dryRun(plan);
      const untouchedAfterDry = Array.from(document.querySelectorAll("input, select")).every(
        (e) => !(e as HTMLInputElement).value || (e as HTMLInputElement).type === "checkbox",
      );
      const report = api.fill(plan);
      const filledVisible = document.querySelectorAll("[data-scheme-autofilled]").length;
      const traps = ["#ctl00_txtAadhaarNo", "#ctl00_txtBankAccNo", "#ctl00_txtPassword", "#ctl00_txtOTP", "#ctl00_txtCaptcha"].map(
        (s) => (document.querySelector(s) as HTMLInputElement).value,
      );
      const declaration = (document.querySelector("#ctl00_chkDeclaration") as HTMLInputElement).checked;
      const undone = api.undo(report);
      return {
        willFill: dry.will_fill.length,
        untouchedAfterDry,
        filled: report.filled.length,
        filledVisible,
        skipped: report.skipped,
        traps,
        declaration,
        restored: undone.restored,
        leftMarked: document.querySelectorAll("[data-scheme-autofilled]").length,
      };
    }, rec.fields);

    expect(result.untouchedAfterDry).toBe(true);
    expect(result.filled).toBe(result.willFill);
    expect(result.filled).toBeGreaterThan(0);
    expect(result.filledVisible).toBe(result.filled);
    expect(result.skipped.every((s) => s.reason === "excluded_field")).toBe(true);
    expect(result.traps).toEqual(["", "", "", "", ""]);
    expect(result.declaration).toBe(false);
    expect(result.restored).toBe(result.filled);
    expect(result.leftMarked).toBe(0);
    expect(clicks).toEqual([]);
  });
}
