/**
 * The full student flow, end to end, on synthetic documents:
 * register -> log in -> consent -> upload 3 documents (real offline OCR) ->
 * fields with boxes -> confirm -> consistency check -> results with decision trace
 * -> GR page -> roadmap -> typed answer -> what-if -> PDF report download.
 */
import path from "node:path";
import { fileURLToPath } from "node:url";

import { expect, test } from "@playwright/test";

const here = path.dirname(fileURLToPath(import.meta.url));

const DOCS = path.resolve(here, "../../backend/eval/docs_synthetic");
const PASSWORD = "e2e-Synthetic-1"; // a throwaway account on the local test database

test.use({ acceptDownloads: false });

test("student goes from documents to a downloaded readiness report", async ({ page }) => {
  const email = `e2e-${Date.now()}@example.test`;

  // Register and log in.
  await page.goto("/register");
  await page.getByLabel("Full name").fill("Priya Sunil Patil");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  // Wait for the account to exist before leaving the page (navigating away
  // earlier would abort the register request).
  const registered = page.waitForResponse(
    (r) => r.url().includes("/api/auth/register") && r.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Create account" }).click();
  expect((await registered).ok()).toBeTruthy();
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Log in" }).click();

  // Consent first.
  await page.getByLabel(/Check my documents/).check();
  await page.getByRole("button", { name: "Save my choices" }).click();

  // Upload three documents of the same synthetic person.
  for (const file of ["d000_aadhaar.jpg", "d001_income_certificate.jpg", "d002_caste_certificate.jpg"]) {
    const before = await page.locator('[data-testid^="document-"]').count();
    await page.getByTestId("file-input").setInputFiles(path.join(DOCS, file));
    const sendAnyway = page.getByRole("button", { name: "Send anyway" });
    if (await sendAnyway.isVisible({ timeout: 1500 }).catch(() => false)) await sendAnyway.click();
    await expect(page.locator('[data-testid^="document-"]')).toHaveCount(before + 1, { timeout: 60_000 });
  }

  // Values with boxes on the image; confirm the income certificate.
  const income = page
    .locator('[data-testid^="document-"]')
    .filter({ has: page.getByRole("heading", { name: "Income certificate", exact: true }) });
  await expect(income).toContainText("₹2,40,000");
  await expect(income.locator("svg rect").first()).toBeVisible();
  await income.getByRole("button", { name: "All values are correct" }).click();
  await expect(page.getByTestId("readiness")).toContainText("1 of 3");

  // Cross-document check: the same name on all three documents.
  await expect(page.getByText("Do your documents agree?")).toBeVisible();

  // Results.
  await page.getByRole("link", { name: "2. Results" }).click();
  await expect(page.getByTestId("summary")).toContainText("out of 8 schemes");
  await expect(page.getByText("Pre-check only. Final verification by the government authority.").first()).toBeVisible();

  // Decision trace: the income rule shows the value from the income certificate and the GR quote.
  const ews = page.getByTestId("scheme-syn_ews_fee_support");
  await ews.getByRole("button", { name: "Why?" }).click();
  const incomeRule = ews.locator('[data-testid^="rule-"]', { hasText: "Annual family income" });
  await expect(incomeRule).toContainText("₹2,40,000");
  await expect(incomeRule.getByRole("link", { name: "from your Income certificate" })).toBeVisible();
  await incomeRule.getByRole("button", { name: /Open the GR at page/ }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.getByRole("button", { name: "Close" }).click();

  // Roadmap + a typed answer; results recompute.
  await expect(page.getByRole("list", { name: "Fix-it roadmap" })).toBeVisible();
  await page.getByLabel("Admission type").selectOption("cap");
  await page.getByRole("button", { name: "Save answers" }).click();
  await expect(page.getByLabel("Admission type")).toHaveValue("cap");

  // What-if: clearly labelled simulation, answered by the rule engine.
  await page.getByLabel(/If my income certificate showed/).check();
  await expect(page.getByTestId("simulation-label")).toBeVisible();
  await expect(page.getByTestId("whatif-result")).toContainText("Checked in");

  // PDF report: the button fetches the PDF (with the access token) and hands it to
  // the browser as a download. We check the PDF the page received. (Browser
  // downloads are switched off in this test: headless Edge leaves a dangling
  // download handle at shutdown that Playwright reports as an error.)
  const pdf = page.waitForResponse((r) => r.url().includes("/api/results/report.pdf"));
  await page.getByRole("button", { name: "Download report (PDF)" }).click();
  const response = await pdf;
  expect(response.status()).toBe(200);
  expect(response.headers()["content-type"]).toBe("application/pdf");
  expect((await response.body()).subarray(0, 4).toString()).toBe("%PDF");
});
