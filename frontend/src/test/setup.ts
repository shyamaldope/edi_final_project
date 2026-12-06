import "@testing-library/jest-dom/vitest";
import "@/i18n";

import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

import { changeLanguage } from "@/i18n";

afterEach(() => {
  cleanup();
  changeLanguage("en"); // every test starts in English
});
