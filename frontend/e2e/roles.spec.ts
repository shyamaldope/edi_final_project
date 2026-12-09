/**
 * All five roles against the REAL local servers, read-only (creates no data):
 * each seeded demo account logs in through the UI, lands in its own area, cannot
 * open another role's area, and the API refuses another role's endpoints.
 *
 * Needs the seeded demo accounts (`.\scripts\local.ps1 demo` or `seed`). The demo
 * password is the dev value SEED_DEMO_PASSWORD from `.env.example`.
 * Five logins in total, which stays under the login rate limit (10/minute).
 */
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { expect, type Page, test } from "@playwright/test";

const here = path.dirname(fileURLToPath(import.meta.url));
const envExample = readFileSync(path.resolve(here, "../../.env.example"), "utf-8");
const PASSWORD = process.env.SEED_DEMO_PASSWORD ?? /^SEED_DEMO_PASSWORD=(.*)$/m.exec(envExample)?.[1]?.trim() ?? "";
const API = "http://localhost:8000";

interface RoleCase {
  email: string;
  home: string;
  heading: RegExp;
  /** Another role's page: the app must send this user back to `home`. */
  forbiddenPage: string;
  /** API calls this role may make (expect 200) and must not make (expect 403). */
  allowed: string[];
  denied: string[];
}

const ROLES: RoleCase[] = [
  {
    email: "student@demo.test",
    home: "/student",
    heading: /Your documents/,
    forbiddenPage: "/admin",
    allowed: ["/api/results", "/api/documents"],
    denied: ["/api/admin/users", "/api/institute/institutions", "/api/review/tasks"],
  },
  {
    email: "institute@demo.test",
    home: "/institute",
    heading: /College readiness dashboard/,
    forbiddenPage: "/reviewer",
    allowed: ["/api/institute/institutions", "/api/institute/dashboard"],
    denied: ["/api/results", "/api/admin/users", "/api/review/tasks"],
  },
  {
    email: "operator@demo.test",
    home: "/operator",
    heading: /Operator/,
    forbiddenPage: "/institute",
    allowed: [],
    denied: ["/api/admin/users", "/api/institute/institutions", "/api/review/tasks"],
  },
  {
    email: "reviewer@demo.test",
    home: "/reviewer",
    heading: /Scheme rule review/,
    forbiddenPage: "/admin",
    allowed: ["/api/review/tasks"],
    denied: ["/api/admin/users", "/api/institute/dashboard"],
  },
  {
    email: "admin@demo.test",
    home: "/admin",
    heading: /Platform overview/,
    forbiddenPage: "/student",
    allowed: ["/api/admin/users", "/api/admin/institutions", "/api/review/tasks"],
    denied: ["/api/results"],
  },
];

async function logIn(page: Page, email: string): Promise<string> {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  const login = page.waitForResponse((r) => r.url().endsWith("/api/auth/login") && r.request().method() === "POST");
  await page.getByRole("button", { name: "Log in" }).click();
  const response = await login;
  expect(response.status(), `login ${email}`).toBe(200);
  return ((await response.json()) as { access_token: string }).access_token;
}

test.describe.configure({ mode: "serial" });

for (const role of ROLES) {
  test(`${role.email} lands in ${role.home} and stays out of other areas`, async ({ page, request }) => {
    expect(PASSWORD, "SEED_DEMO_PASSWORD not found").not.toBe("");
    const token = await logIn(page, role.email);

    // Lands in its own area, with the disclaimer on screen.
    await expect(page).toHaveURL(new RegExp(`${role.home}$`));
    await expect(page.getByRole("heading", { level: 1, name: role.heading })).toBeVisible();
    await expect(page.getByText("Pre-check only. Final verification by the government authority.").first()).toBeVisible();

    // Another role's page sends the user back home (client guard).
    await page.goto(role.forbiddenPage);
    await expect(page).toHaveURL(new RegExp(`${role.home}$`));

    // The server enforces the same rules (the real guard).
    const headers = { Authorization: `Bearer ${token}` };
    for (const url of role.allowed) {
      expect((await request.get(API + url, { headers })).status(), `${role.email} GET ${url}`).toBe(200);
    }
    for (const url of role.denied) {
      expect((await request.get(API + url, { headers })).status(), `${role.email} GET ${url}`).toBe(403);
    }
    // And nothing works without a token.
    expect((await request.get(API + (role.allowed[0] ?? "/api/admin/users"))).status()).toBe(401);
  });
}
