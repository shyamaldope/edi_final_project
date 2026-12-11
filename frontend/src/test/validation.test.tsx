import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { NotificationsCard } from "@/features/notifications/NotificationsCard";
import { LoginPage } from "@/pages/LoginPage";
import { renderWithProviders } from "@/test/render";

const MOCK_PREFS = {
  data: {
    email: "student@example.test",
    delivery_mode: "console",
    consent: true,
    kinds: ["deadline"],
  },
};
const MOCK_HISTORY = { data: { items: [] } };
const MOCK_MUTATION = { mutate: vi.fn(), isPending: false, isSuccess: false, error: null };

vi.mock("@/features/notifications/api", () => ({
  NOTIFICATION_KINDS: ["deadline", "readiness", "report"] as const,
  usePrefs: () => MOCK_PREFS,
  useSavePrefs: () => MOCK_MUTATION,
  useUpdateNotificationEmail: () => MOCK_MUTATION,
  useEmailReport: () => MOCK_MUTATION,
  useHistory: () => MOCK_HISTORY,
}));

describe("inline form validations across logins", () => {
  it("LoginPage validates email format and missing password inline", async () => {
    renderWithProviders(<LoginPage />);
    const email = screen.getByLabelText("Email");
    const submit = screen.getByRole("button", { name: "Log in" });

    fireEvent.change(email, { target: { value: "not-an-email" } });
    fireEvent.click(submit);

    expect(await screen.findByText(/valid email/i)).toBeInTheDocument();
    expect(email).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByLabelText("Password")).toHaveAttribute("aria-invalid", "true");
  });

  it("NotificationsCard validates recipient email format inline", async () => {
    renderWithProviders(<NotificationsCard />);
    fireEvent.click(screen.getByRole("button", { name: /change/i }));
    const input = screen.getByLabelText("Send emails to");
    fireEvent.change(input, { target: { value: "bad-email" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(input).toHaveAttribute("aria-invalid", "true");
  });
});
