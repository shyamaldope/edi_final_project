/** Login page and role routing, with the API mocked by a fake fetch. */
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setAccessToken, type User } from "@/api/client";
import { App } from "@/App";
import { changeLanguage } from "@/i18n";
import { LoginPage } from "@/pages/LoginPage";

import { renderWithProviders } from "./render";

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const reviewer: User = {
  id: 4,
  email: "reviewer@demo.test",
  full_name: "Demo Reviewer",
  role: "reviewer",
  preferred_language: "en",
};

/** Fake API: no session at start; login works only for the reviewer's password. */
function fakeApi(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  const url = input.toString();
  if (url === "/api/auth/refresh") return Promise.resolve(jsonResponse(401, { detail: "invalid_refresh" }));
  if (url === "/api/auth/login") {
    const body = JSON.parse(String(init?.body)) as { password: string };
    return Promise.resolve(
      body.password === "right-password"
        ? jsonResponse(200, { access_token: "t", token_type: "bearer", expires_in: 900, user: reviewer })
        : jsonResponse(401, { detail: "invalid_credentials" }),
    );
  }
  if (url === "/api/review/tasks") return Promise.resolve(jsonResponse(200, []));
  if (url === "/api/reviewer/home")
    return Promise.resolve(jsonResponse(200, { area: "reviewer", role: "reviewer", full_name: reviewer.full_name }));
  return Promise.resolve(jsonResponse(404, {}));
}

beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn(fakeApi));
  setAccessToken(null);
});
afterEach(() => vi.unstubAllGlobals());

describe("LoginPage", () => {
  it.each([
    ["en", "Log in"],
    ["mr", "लॉग इन करा"],
    ["hi", "लॉग इन करें"],
  ] as const)("renders in %s", async (lang, title) => {
    changeLanguage(lang);
    renderWithProviders(<LoginPage />, { route: "/login" });
    expect(await screen.findByRole("heading", { name: title })).toBeInTheDocument();
  });

  it("shows a translated error for wrong credentials", async () => {
    renderWithProviders(<LoginPage />, { route: "/login" });
    await userEvent.type(await screen.findByLabelText("Email"), "reviewer@demo.test");
    await userEvent.type(screen.getByLabelText("Password"), "wrong");
    await userEvent.click(screen.getByRole("button", { name: "Log in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Email or password is wrong.");
  });
});

describe("role routing", () => {
  it("logs in and lands on the user's own area page", async () => {
    renderWithProviders(
      <Routes>
        <Route path="/*" element={<App />} />
      </Routes>,
      { route: "/login" },
    );
    await userEvent.type(await screen.findByLabelText("Email"), "reviewer@demo.test");
    await userEvent.type(screen.getByLabelText("Password"), "right-password");
    await userEvent.click(screen.getByRole("button", { name: "Log in" }));

    // A reviewer's area is the scheme review queue.
    expect(await screen.findByRole("heading", { name: "Scheme rule review" })).toBeInTheDocument();
    expect(await screen.findByText("Nothing to review yet.")).toBeInTheDocument();
    // The disclaimer is on every page.
    expect(screen.getByRole("note")).toHaveTextContent("Pre-check only.");
  });

  it("sends a logged-out visitor of a protected page to login", async () => {
    renderWithProviders(
      <Routes>
        <Route path="/*" element={<App />} />
      </Routes>,
      { route: "/admin" },
    );
    await waitFor(() => expect(screen.getByRole("heading", { name: "Log in" })).toBeInTheDocument());
  });
});
