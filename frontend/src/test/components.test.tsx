import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { Disclaimer } from "@/components/Disclaimer";
import { LanguageSwitcher } from "@/components/LanguageSwitcher";
import { StatusBadge } from "@/components/StatusBadge";
import { changeLanguage } from "@/i18n";

import { renderWithProviders } from "./render";

describe("Disclaimer", () => {
  it("renders the required text", () => {
    renderWithProviders(<Disclaimer />);
    expect(screen.getByRole("note")).toHaveTextContent(
      "Pre-check only. Final verification by the government authority.",
    );
  });

  it("is translated", () => {
    changeLanguage("mr");
    renderWithProviders(<Disclaimer />);
    expect(screen.getByRole("note")).toHaveTextContent("पूर्वतपासणी");
  });
});

describe("StatusBadge", () => {
  it.each([
    ["ok", "OK"],
    ["warn", "Check"],
    ["fail", "Problem"],
  ] as const)("%s shows an icon and text, not colour alone", (status, text) => {
    const { container } = renderWithProviders(<StatusBadge status={status} />);
    expect(screen.getByText(text)).toBeInTheDocument();
    expect(container.querySelector("svg")).not.toBeNull();
    expect(container.querySelector(`[data-status="${status}"]`)).not.toBeNull();
  });
});

describe("LanguageSwitcher", () => {
  it("switches the UI language and the <html lang> attribute", async () => {
    renderWithProviders(
      <>
        <LanguageSwitcher />
        <Disclaimer />
      </>,
    );
    const select = screen.getByLabelText("Language");
    await userEvent.selectOptions(select, "hi");
    expect(screen.getByRole("note")).toHaveTextContent("पूर्व-जाँच");
    expect(document.documentElement.lang).toBe("hi");
  });
});
