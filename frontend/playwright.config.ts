/**
 * End-to-end test of the full student flow (SPEC §14 Phase 6 acceptance) against
 * the REAL local servers: FastAPI (SQLite, mock LLM, offline OCR) + Vite.
 *
 * Uses the Microsoft Edge already installed on Windows (channel "msedge"), so no
 * browser download is needed. Other systems: `npx playwright install chromium`
 * and set E2E_CHANNEL=chromium.
 *
 * Needs a seeded database: `.\scripts\local.ps1 seed` (demo schemes published).
 * Run: `npm run e2e` (starts both servers if they are not running yet).
 */
import path from "node:path";
import { fileURLToPath } from "node:url";

import { defineConfig } from "@playwright/test";

const here = path.dirname(fileURLToPath(import.meta.url));

const channel = process.env.E2E_CHANNEL ?? "msedge";

export default defineConfig({
  testDir: "./e2e",
  timeout: 180_000,
  expect: { timeout: 30_000 },
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: "http://localhost:5173",
    channel: channel === "chromium" ? undefined : channel,
    headless: true,
    trace: "retain-on-failure",
  },
  webServer: [
    {
      // Absolute path so it works in cmd.exe and POSIX shells alike.
      command: `"${path.resolve(here, "../backend/.venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python")}" -m uvicorn app.main:app --port 8000`,
      cwd: "../backend",
      url: "http://localhost:8000/health",
      reuseExistingServer: true,
      timeout: 120_000,
    },
    {
      command: "npm run dev",
      url: "http://localhost:5173",
      reuseExistingServer: true,
      timeout: 120_000,
    },
  ],
});
