/**
 * One factual line above the checklist: the current Indian financial year (1 Apr - 31 Mar).
 * Which certificates must be for this year comes from each scheme's own rule and is shown
 * on that document's row in the checklist. Generic advice ("most rejections are...",
 * "NCL is required for ...") was removed: it did not come from any scheme's published rules.
 */
import { CalendarCheck2 } from "lucide-react";
import { useTranslation } from "react-i18next";

function currentIndianFy(now: Date = new Date()): { fy: string; startYear: number; endYear: number } {
  const startYear = now.getMonth() >= 3 ? now.getFullYear() : now.getFullYear() - 1;
  const endYear = startYear + 1;
  return { fy: `${startYear}-${String(endYear).slice(-2)}`, startYear, endYear };
}

export function CertificateValidityHelper() {
  const { t } = useTranslation();
  const { fy, startYear, endYear } = currentIndianFy();
  return (
    <p
      className="flex items-start gap-2 rounded-md border border-primary/25 bg-primary-soft/40 p-3 text-sm"
      data-testid="certificate-validity-helper"
    >
      <CalendarCheck2 aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
      <span>{t("fyHelper.currentFy", { fy, startYear, endYear })}</span>
    </p>
  );
}
