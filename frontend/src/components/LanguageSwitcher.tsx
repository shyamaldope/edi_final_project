/** Language switcher, always visible in the header (SPEC §8). */
import { Languages } from "lucide-react";
import { useTranslation } from "react-i18next";

import { changeLanguage, LANGUAGES, type LanguageCode } from "@/i18n";

export function LanguageSwitcher() {
  const { t, i18n } = useTranslation();
  return (
    <label className="flex items-center gap-2">
      <Languages aria-hidden="true" className="h-5 w-5" />
      <span className="sr-only">{t("language.label")}</span>
      <select
        aria-label={t("language.label")}
        className="min-h-11 rounded-md border border-border bg-background px-2"
        value={i18n.resolvedLanguage}
        onChange={(e) => changeLanguage(e.target.value as LanguageCode)}
      >
        {LANGUAGES.map((lang) => (
          <option key={lang.code} value={lang.code} lang={lang.code}>
            {lang.label}
          </option>
        ))}
      </select>
    </label>
  );
}
