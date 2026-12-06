/**
 * i18n setup (react-i18next). All UI text comes from en/mr/hi JSON files.
 * English is the source of truth; a test checks that mr and hi have every key.
 */
import i18n from "i18next";
import { initReactI18next } from "react-i18next";

import en from "./en.json";
import hi from "./hi.json";
import mr from "./mr.json";

export const LANGUAGES = [
  { code: "en", label: "English" },
  { code: "mr", label: "मराठी" },
  { code: "hi", label: "हिन्दी" },
] as const;

export type LanguageCode = (typeof LANGUAGES)[number]["code"];

const STORAGE_KEY = "lang";

/** Read the saved language. Storage can be blocked (private mode), so never throw. */
function savedLanguage(): LanguageCode {
  try {
    const value = window.localStorage.getItem(STORAGE_KEY);
    if (value === "en" || value === "mr" || value === "hi") return value;
  } catch {
    /* storage unavailable: fall back to English */
  }
  return "en";
}

export function changeLanguage(code: LanguageCode): void {
  void i18n.changeLanguage(code);
  document.documentElement.lang = code;
  try {
    window.localStorage.setItem(STORAGE_KEY, code);
  } catch {
    /* ignore */
  }
}

void i18n.use(initReactI18next).init({
  resources: { en: { translation: en }, mr: { translation: mr }, hi: { translation: hi } },
  lng: savedLanguage(),
  fallbackLng: "en",
  interpolation: { escapeValue: false }, // React already escapes output
});

export default i18n;
