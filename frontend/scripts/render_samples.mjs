/**
 * Render the synthetic certificate HTML files (scripts/generate_gemini_samples.py) to PNG
 * and to a "digital" PDF with Microsoft Edge, which shapes Devanagari correctly.
 *   cd frontend; node scripts/render_samples.mjs
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { chromium } from "@playwright/test";

const here = path.dirname(fileURLToPath(import.meta.url));
const dir = path.resolve(here, "../../backend/eval/docs_gemini");
const channel = process.env.E2E_CHANNEL ?? "msedge";

const executablePath = process.env.CHROME_PATH; // optional: a specific Chromium build
const browser = await chromium.launch(
  executablePath ? { executablePath } : { channel: channel === "chromium" ? undefined : channel },
);
const page = await browser.newPage({ deviceScaleFactor: 1.6, viewport: { width: 900, height: 1200 } });
for (const file of fs.readdirSync(dir).filter((f) => f.endsWith(".html"))) {
  const id = file.replace(/\.html$/, "");
  await page.goto(pathToFileURL(path.join(dir, file)).href);
  await page.locator(".page").screenshot({ path: path.join(dir, `${id}.png`) });
  await page.pdf({ path: path.join(dir, `${id}.pdf`), format: "A4", printBackground: true });
  console.log("rendered", id);
}
await browser.close();
